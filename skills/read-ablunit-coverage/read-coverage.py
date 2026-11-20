#!/usr/bin/env python3
# Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Read ABLUnit Test Runner coverage data for one ABL source file."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


HEADER_RE = re.compile(r'^\d+ \d{2}/\d{2}/\d{4} "([^"]*)"')
MODULE_RE = re.compile(r'^(\d+) "([^"]*)" "([^"]*)" (\d+)(?: (\d+) "([^"]*)")?$')
LINE_SUMMARY_RE = re.compile(r'^(-?\d+) (-?\d+) (\d+) \d+\.\d+ \d+\.\d+$')
COVERAGE_HEADER_RE = re.compile(r'^(\d+) "([^"]*)" (\d+)$')
INCLUDE_RE = re.compile(r'^(\S+)\s+(\S+)\s+(\d+)\s+INCLUDE\s+"(.*)"$')


def canonical(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def normalized_lines(path: Path, include_file: bool = False) -> list[str]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if include_file:
        if lines[-1] != "":
            lines.append("")
    elif lines and lines[-1] == "":
        lines.pop()
    return lines


def project_config(project_root: Path) -> dict[str, Any]:
    config_path = project_root / "openedge-project.json"
    if not config_path.exists():
        return {}
    return json.loads(config_path.read_text(encoding="utf-8-sig"))


def source_context(
    source: Path,
    project_root: Path,
) -> tuple[set[str], Path | None, Path | None, list[Path]]:
    config = project_config(project_root)
    source_roots: list[Path] = []
    xref_path: Path | None = None
    rcode_path: Path | None = None
    relative_path: Path | None = None

    for entry in config.get("buildPath", []):
        if not isinstance(entry, dict) or entry.get("type") != "source" or not entry.get("path"):
            continue
        root = (project_root / entry["path"]).resolve()
        source_roots.append(root)
        try:
            candidate = source.resolve().relative_to(root)
        except ValueError:
            continue
        relative_path = candidate
        if entry.get("xref"):
            xref_path = (project_root / entry["xref"] / candidate.parent /
                         f"{candidate.name}.xref").resolve()
        if entry.get("build"):
            rcode_path = (project_root / entry["build"] / candidate).with_suffix(".r").resolve()

    if relative_path is None:
        try:
            relative_path = source.resolve().relative_to(project_root.resolve())
        except ValueError:
            relative_path = Path(source.name)

    slash_path = relative_path.as_posix()
    identifiers = {
        slash_path.casefold(),
        slash_path.rsplit(".", 1)[0].casefold(),
        source.name.casefold(),
        source.stem.casefold(),
    }
    if source.suffix.casefold() == ".cls":
        identifiers.add(slash_path[:-4].replace("/", ".").casefold())

    if xref_path is None or not xref_path.exists():
        matches = list(project_root.glob(f"**/{source.name}.xref"))
        if matches:
            xref_path = max(matches, key=lambda item: item.stat().st_mtime)

    return identifiers, xref_path, rcode_path, source_roots


def module_source_name(module_name: str) -> str:
    parts = module_name.split()
    return parts[0] if len(parts) == 1 else parts[1]


def module_matches(source_name: str, identifiers: set[str]) -> bool:
    value = source_name.replace("\\", "/").casefold()
    candidates = {
        value,
        value.rsplit(".", 1)[0] if "/" in value else value,
    }
    return bool(candidates & identifiers)


def split_profile_sections(lines: list[str]) -> list[list[str]]:
    sections: list[list[str]] = [[]]
    current = 0
    for index, line in enumerate(lines):
        next_line = lines[index + 1] if index + 1 < len(lines) else None
        if line == "." and (current != 5 or next_line == "."):
            current += 1
            sections.append([])
        else:
            sections[current].append(line)
    return sections


def profile_test_name(profile_path: Path) -> str:
    try:
        first_line = profile_path.open(encoding="utf-8-sig", errors="replace").readline().rstrip()
    except OSError:
        return profile_path.stem
    match = HEADER_RE.match(first_line)
    if not match:
        return profile_path.stem
    description = match.group(1)
    if "|" not in description:
        return profile_path.stem
    test_info = description.split("|", 1)[1].strip()
    return test_info or profile_path.stem


def resolve_include(name: str, project_root: Path, source_roots: list[Path]) -> Path | None:
    include_name = name.replace('""', '"').split()[0].replace("\\", "/")
    for root in [*source_roots, project_root]:
        candidate = (root / include_name).resolve()
        if candidate.exists():
            return candidate
    return None


def build_debug_map(
    source: Path,
    xref_path: Path | None,
    project_root: Path,
    source_roots: list[Path],
) -> tuple[dict[int, tuple[str, int]], list[str]]:
    warnings: list[str] = []
    includes: dict[tuple[str, int], list[Path]] = defaultdict(list)

    if xref_path and xref_path.exists():
        for raw_line in xref_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            match = INCLUDE_RE.match(raw_line)
            if not match:
                continue
            parent_raw = match.group(2).replace("\\", "/")
            parent = (project_root / parent_raw).resolve()
            include = resolve_include(match.group(4), project_root, source_roots)
            if include:
                includes[(canonical(parent), int(match.group(3)))].append(include)
            else:
                warnings.append(f"Could not resolve include from xref: {match.group(4)}")
    elif any(line.lstrip().startswith("{") for line in normalized_lines(source)):
        raise RuntimeError(
            f"No xref found for {source}; raw profiler lines cannot be mapped safely across includes"
        )

    mapping: dict[int, tuple[str, int]] = {}
    debug_line = 0
    active: set[str] = set()

    def append_file(path: Path, is_include: bool) -> None:
        nonlocal debug_line
        key = canonical(path)
        if key in active:
            raise RuntimeError(f"Recursive include detected while mapping {path}")
        active.add(key)
        for line_number, _ in enumerate(normalized_lines(path, include_file=is_include), start=1):
            debug_line += 1
            mapping[debug_line] = (key, line_number)
            for include_path in includes.get((key, line_number), []):
                append_file(include_path, True)
        active.remove(key)

    append_file(source, False)
    return mapping, warnings


def build_rcode_debug_map(
    rcode_path: Path,
    project_root: Path,
) -> tuple[dict[int, tuple[str, int]], set[int]]:
    """Port the extension's r-code debugger-segment source-map parser."""
    raw = rcode_path.read_bytes()
    if len(raw) < 68:
        raise RuntimeError(f"Invalid r-code header: {rcode_path}")

    def uint16(data: bytes, offset: int) -> int:
        return int.from_bytes(data[offset:offset + 2], "little")

    def uint32(data: bytes, offset: int) -> int:
        return int.from_bytes(data[offset:offset + 4], "little")

    segment_table_size = uint16(raw, 30)
    signature_table_size = uint16(raw, 56)
    segment_table_offset = 68 + signature_table_size + 16
    segment_table = raw[
        segment_table_offset:segment_table_offset + segment_table_size
    ]
    if len(segment_table) < 32:
        raise RuntimeError(f"Invalid r-code segment table: {rcode_path}")

    segment_data_offset = segment_table_offset + len(segment_table)
    debug_offset = uint32(segment_table, 12) + segment_data_offset
    debug_size = uint32(segment_table, 28)
    debug_bytes = raw[debug_offset:debug_offset + debug_size]
    if not debug_bytes:
        raise RuntimeError(f"R-code has no debugger segment: {rcode_path}")
    if len(debug_bytes) % 4:
        raise RuntimeError(f"Unaligned r-code debugger segment: {rcode_path}")

    words = [
        int.from_bytes(debug_bytes[index:index + 4], "little")
        for index in range(0, len(debug_bytes), 4)
    ]
    declarations: list[list[int]] = []
    sources: list[tuple[int, str, Path]] = []
    include_map: list[tuple[int, int, int]] = []

    def next_delimiter(position: int, count: int) -> int:
        index = position // 4
        while index < len(words):
            if words[index] == 0 and all(
                index + offset < len(words) and words[index + offset] == 0
                for offset in range(count)
            ):
                return index
            index += 1
        raise RuntimeError(f"R-code delimiter not found at byte {position}: {rcode_path}")

    def parse_procedures(position: int) -> None:
        end = next_delimiter(position + 20, 4)
        start = position // 4
        child = words[start:end]
        line_count = 0
        for pointer in reversed(child[1:]):
            if pointer > 0:
                count_index = pointer // 4 - 2
                if 0 <= count_index < len(words):
                    line_count = words[count_index]
                break

        lines: list[int] = []
        if len(child) > 1 and child[1] > 0 and line_count > 0:
            line_start = child[1] // 4
            for value in words[line_start:line_start + line_count]:
                lines.append(value)
                if value <= 0:
                    break
        declarations.append(lines)
        if child and child[0] > 0:
            parse_procedures(child[0])

    def parse_sources(position: int) -> None:
        end = next_delimiter(position + 4, 1)
        start = position // 4
        child = words[start:end]
        if len(child) < 3:
            raise RuntimeError(f"Invalid source record in r-code: {rcode_path}")
        source_number = child[2] & 0xFFFF
        source_bytes = bytearray(debug_bytes[start * 4:end * 4])
        source_bytes[8:12] = (child[2] & 0xFF000000).to_bytes(4, "little")
        source_name = source_bytes[8:].decode("utf-8", errors="replace")
        source_name = source_name.replace("\0", "").replace("\\", "/")
        source_path = Path(source_name)
        if not source_path.is_absolute():
            source_path = project_root / source_path
        sources.append((source_number, source_name, source_path.resolve()))
        if child[0] > 0:
            parse_sources(child[0])

    def parse_include_map(position: int) -> None:
        start = position // 4
        child = words[start:start + 4]
        if len(child) < 4:
            raise RuntimeError(f"Invalid include map in r-code: {rcode_path}")
        include_map.append((child[1], child[2], child[3]))
        if child[0] > 0:
            parse_include_map(child[0])

    children = words[:5]
    if children[0]:
        parse_procedures(children[0])
    if children[1]:
        parse_sources(children[1])
    if children[3]:
        parse_include_map(children[3])

    def source_path_for(number: int) -> Path:
        for source_number, source_name, source_path in sources:
            if source_number == number and not source_name.endswith(".dbg"):
                return source_path
        if number == 0:
            return rcode_path.resolve()
        raise RuntimeError(f"Source number {number} not found in r-code: {rcode_path}")

    mapping: dict[int, tuple[str, int]] = {}
    executable_debug_lines: set[int] = set()
    for declaration in declarations:
        for debug_line in declaration:
            if debug_line <= 0:
                continue
            executable_debug_lines.add(debug_line)
            if include_map:
                if include_map[0][1] > debug_line:
                    source_line = debug_line
                    source_path = source_path_for(0)
                else:
                    selected = include_map[0]
                    for item in include_map[1:]:
                        if item[1] > debug_line:
                            break
                        selected = item
                    source_line = selected[0] + (debug_line - selected[1])
                    source_path = source_path_for(selected[2])
            else:
                source_line = debug_line
                source_path = source_path_for(0)
            mapping[debug_line] = (canonical(source_path), source_line)

    return mapping, executable_debug_lines


def recent_files(coverage_dir: Path, suffix: str) -> list[Path]:
    files = sorted(coverage_dir.glob(f"prof*{suffix}"))
    config_file = coverage_dir / "ablunit.json"
    if config_file.exists():
        cutoff = config_file.stat().st_mtime - 2
        files = [item for item in files if item.stat().st_mtime >= cutoff]
    return files


def iter_modules(modules: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for module in modules:
        yield module
        yield from iter_modules(module.get("childModules", []))


def read_json_coverage(
    json_files: list[Path],
    source: Path,
) -> tuple[set[int], dict[int, int], dict[int, set[str]], list[str]]:
    target = canonical(source)
    executable: set[int] = set()
    counts: dict[int, int] = defaultdict(int)
    tests: dict[int, set[str]] = defaultdict(set)
    warnings: list[str] = []

    for json_path in json_files:
        data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        local_counts: dict[int, int] = defaultdict(int)
        local_executable: set[int] = set()
        for module in iter_modules(data.get("modules", [])):
            for line in module.get("lines", []):
                uri = line.get("incUri") or line.get("srcUri")
                source_line = line.get("incLine") or line.get("srcLine")
                if not uri or not source_line or canonical(Path(uri)) != target:
                    continue
                source_line = int(source_line)
                if line.get("Executable", True):
                    local_executable.add(source_line)
                local_counts[source_line] += int(line.get("ExecCount", 0))

        executable.update(local_executable)
        out_path = json_path.with_suffix(".out")
        test_name = profile_test_name(out_path) if out_path.exists() else json_path.stem
        for line_number, count in local_counts.items():
            counts[line_number] += count
            if count > 0 and "TEST_ROOT" not in test_name:
                tests[line_number].add(test_name)

    if not executable:
        warnings.append("No mapped executable lines were found in profiler JSON")
    return executable, counts, tests, warnings


def read_raw_coverage(
    out_files: list[Path],
    source: Path,
    identifiers: set[str],
    debug_map: dict[int, tuple[str, int]],
    rcode_executable_debug: set[int] | None = None,
) -> tuple[set[int], dict[int, int], dict[int, set[str]], list[str]]:
    target = canonical(source)
    executable: set[int] = set()
    counts: dict[int, int] = defaultdict(int)
    tests: dict[int, set[str]] = defaultdict(set)
    warnings: list[str] = []

    for out_path in out_files:
        sections = split_profile_sections(
            out_path.read_text(encoding="utf-8-sig", errors="replace")
            .replace("\r\n", "\n").replace("\r", "\n").split("\n")
        )
        if len(sections) <= 5:
            warnings.append(f"No coverage section in {out_path.name}")
            continue

        target_ids: set[int] = set()
        for raw_module in sections[1]:
            match = MODULE_RE.match(raw_module)
            if match and module_matches(module_source_name(match.group(2)), identifiers):
                target_ids.add(int(match.group(1)))

        local_debug_counts: dict[int, int] = defaultdict(int)
        for summary in sections[3]:
            match = LINE_SUMMARY_RE.match(summary)
            if not match or int(match.group(1)) not in target_ids:
                continue
            debug_line = int(match.group(2))
            if debug_line > 0:
                local_debug_counts[debug_line] += int(match.group(3))

        if rcode_executable_debug is not None:
            local_executable_debug = rcode_executable_debug
        else:
            local_executable_debug: set[int] = set()
            current_target = False
            for coverage_line in sections[5]:
                header = COVERAGE_HEADER_RE.match(coverage_line)
                if header:
                    current_target = int(header.group(1)) in target_ids
                    continue
                if coverage_line == ".":
                    current_target = False
                    continue
                if current_target and coverage_line.isdigit():
                    local_executable_debug.add(int(coverage_line))

        local_source_counts: dict[int, int] = defaultdict(int)
        for debug_line, count in local_debug_counts.items():
            mapped = debug_map.get(debug_line)
            if mapped and mapped[0] == target:
                local_source_counts[mapped[1]] += count

        for debug_line in local_executable_debug:
            mapped = debug_map.get(debug_line)
            if mapped and mapped[0] == target:
                executable.add(mapped[1])

        test_name = profile_test_name(out_path)
        for line_number, count in local_source_counts.items():
            counts[line_number] += count
            if count > 0 and "TEST_ROOT" not in test_name:
                tests[line_number].add(test_name)

    if not executable:
        raise RuntimeError(
            "No executable lines found. Run tests with profiler coverage enabled "
            "(`profiler.coverage: true` or `runtest.ps1 ... --coverage`)."
        )
    return executable, counts, tests, warnings


def build_report(
    source: Path,
    coverage_dir: Path,
    data_format: str,
    executable: set[int],
    counts: dict[int, int],
    tests: dict[int, set[str]],
    warnings: list[str],
    extension_json_comparison: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_lines = normalized_lines(source)
    covered = sorted(line for line in executable if counts.get(line, 0) > 0)
    uncovered = sorted(executable - set(covered))
    details = []
    for line_number in sorted(executable):
        details.append({
            "line": line_number,
            "covered": counts.get(line_number, 0) > 0,
            "executionCount": counts.get(line_number, 0),
            "tests": sorted(tests.get(line_number, set())),
            "source": source_lines[line_number - 1].strip()
            if 0 < line_number <= len(source_lines) else "",
        })

    total = len(executable)
    report = {
        "source": str(source.resolve()),
        "coverageDirectory": str(coverage_dir.resolve()),
        "dataFormat": data_format,
        "executableLineCount": total,
        "coveredLineCount": len(covered),
        "uncoveredLineCount": len(uncovered),
        "coveragePercent": round((len(covered) * 100 / total), 2) if total else 0,
        "coveredLines": covered,
        "uncoveredLines": uncovered,
        "lines": details,
        "warnings": warnings,
    }
    if extension_json_comparison is not None:
        report["extensionJsonComparison"] = extension_json_comparison
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, help="ABL source file to report")
    parser.add_argument("--coverage-dir", default=".ablunit", help="Directory containing prof*.out/json")
    parser.add_argument("--project-root", default=".", help="Workspace root")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON")
    args = parser.parse_args()

    project_root = Path(args.project_root).resolve()
    source = Path(args.source)
    if not source.is_absolute():
        source = project_root / source
    source = source.resolve()
    coverage_dir = Path(args.coverage_dir)
    if not coverage_dir.is_absolute():
        coverage_dir = project_root / coverage_dir
    coverage_dir = coverage_dir.resolve()

    if not source.exists():
        raise FileNotFoundError(f"Source file not found: {source}")
    if not coverage_dir.exists():
        raise FileNotFoundError(f"Coverage directory not found: {coverage_dir}")

    identifiers, xref_path, rcode_path, source_roots = source_context(source, project_root)
    json_files = recent_files(coverage_dir, ".json")
    out_files = recent_files(coverage_dir, ".out")
    extension_json_comparison: dict[str, Any] | None = None

    if out_files:
        rcode_executable_debug: set[int] | None = None
        if rcode_path and rcode_path.exists():
            debug_map, rcode_executable_debug = build_rcode_debug_map(
                rcode_path, project_root
            )
            warnings = []
            if rcode_path.stat().st_mtime < source.stat().st_mtime:
                warnings.append(f"R-code is older than source: {rcode_path}")
        else:
            debug_map, warnings = build_debug_map(
                source, xref_path, project_root, source_roots
            )
        executable, counts, tests, raw_warnings = read_raw_coverage(
            out_files, source, identifiers, debug_map, rcode_executable_debug
        )
        warnings.extend(raw_warnings)
        data_format = (
            "profiler-v3+rcode" if rcode_executable_debug is not None
            else "profiler-v3+xref"
        )
        if json_files:
            json_executable, json_counts, _, json_warnings = read_json_coverage(
                json_files, source
            )
            json_covered = {
                line for line in json_executable if json_counts.get(line, 0) > 0
            }
            raw_covered = {
                line for line in executable if counts.get(line, 0) > 0
            }
            agrees = (
                json_executable == executable
                and json_covered == raw_covered
            )
            extension_json_comparison = {
                "dataFormat": "extension-json",
                "executableLineCount": len(json_executable),
                "coveredLineCount": len(json_covered),
                "uncoveredLineCount": len(json_executable - json_covered),
                "coveragePercent": round(
                    len(json_covered) * 100 / len(json_executable), 2
                ) if json_executable else 0,
                "uncoveredLines": sorted(json_executable - json_covered),
                "agreesWithProfiler": agrees,
                "profilerCoveredButJsonUncoveredLines": sorted(
                    raw_covered - json_covered
                ),
                "jsonOnlyExecutableLines": sorted(json_executable - executable),
                "warnings": json_warnings,
            }
            if not agrees:
                warnings.append(
                    "Extension JSON disagrees with raw profiler source mapping "
                    f"(JSON {len(json_covered)}/{len(json_executable)} covered; "
                    f"{data_format} {len(raw_covered)}/{len(executable)} covered). "
                    f"Using {data_format}; the JSON marks "
                    f"{len(raw_covered - json_covered)} profiler-covered lines as uncovered."
                )
    elif json_files:
        executable, counts, tests, warnings = read_json_coverage(json_files, source)
        data_format = "extension-json"
    else:
        raise FileNotFoundError(f"No prof*.out or prof*.json files found in {coverage_dir}")

    report = build_report(
        source,
        coverage_dir,
        data_format,
        executable,
        counts,
        tests,
        warnings,
        extension_json_comparison,
    )
    print(json.dumps(report, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
