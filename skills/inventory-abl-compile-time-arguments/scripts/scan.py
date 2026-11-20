# Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Inventory numeric argument references in user-selected executable extensions."""

import argparse
import json
import os
import re
from pathlib import Path


POSITION = re.compile(r"\{\s*0*[1-9][0-9]*\s*\}")


def has_positional_reference(text):
    """Keep string contents, but ignore nested comments and tilde escapes."""
    i = 0
    depth = 0
    quote = None
    while i < len(text):
        pair = text[i:i + 2]
        if depth:
            if pair == "/*":
                depth += 1
                i += 2
            elif pair == "*/":
                depth -= 1
                i += 2
            else:
                i += 1
            continue
        if text[i] == "~":
            i += 2
            continue
        if not quote and pair == "/*":
            depth = 1
            i += 2
            continue
        if not quote and pair == "//":
            end = text.find("\n", i)
            i = len(text) if end < 0 else end + 1
            continue
        if text[i] == "{" and POSITION.match(text, i):
            return True
        if quote:
            if text[i] == quote:
                if i + 1 < len(text) and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
        elif text[i] in "\"'":
            quote = text[i]
        i += 1
    return False


def glob_regex(pattern):
    pattern = pattern.replace("\\", "/").strip()
    result = ""
    i = 0
    while i < len(pattern):
        if pattern[i:i + 3] == "**/":
            result += "(?:.*/)?"
            i += 3
        elif pattern[i:i + 2] == "**":
            result += ".*"
            i += 2
        elif pattern[i] == "*":
            result += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            result += "[^/]"
            i += 1
        else:
            result += re.escape(pattern[i])
            i += 1
    return re.compile(result)


def patterns(entry, key):
    value = entry.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"buildPath {key} must be a comma-separated string")
    return [glob_regex(p) for p in value.split(",") if p.strip()]


def local_path(workspace, value):
    path = Path(value.replace("\\", os.sep).replace("/", os.sep))
    return (workspace / path).resolve()


def configured_roots(workspace):
    project = json.loads((workspace / "openedge-project.json").read_text(encoding="utf-8-sig"))
    entries = []
    skipped = 0
    for entry in project["buildPath"]:
        if entry["type"] not in ("source", "propath"):
            continue
        value = entry["path"].replace("${WORKSPACE}", str(workspace))
        if value == "${DLC}" or value.startswith(("${DLC}/", "${DLC}\\")):
            skipped += 1
            continue
        if "${" in value:
            raise ValueError(f"Unresolved buildPath variable: {value}")
        path = local_path(workspace, value)
        if not path.is_relative_to(workspace):
            skipped += 1
            continue
        if not path.is_dir():
            raise FileNotFoundError(f"Configured local root does not exist: {path}")
        entries.append((path, entry["type"], patterns(entry, "includes"), patterns(entry, "excludes")))
    if not entries:
        raise ValueError("No project-local source or propath directories configured")
    return entries, skipped


def source_allows(path, entries):
    for base, kind, includes, excludes in entries:
        if kind != "source" or not path.is_relative_to(base):
            continue
        relative = path.relative_to(base).as_posix()
        if includes and not any(p.fullmatch(relative) for p in includes):
            return False
        if any(p.fullmatch(relative) for p in excludes):
            return False
    return True


def scan(workspace, extensions, excluded):
    workspace = workspace.resolve()
    extensions = {("." + e.lstrip(".")).lower() for e in extensions}
    if not extensions or ".i" in extensions or any(
        not re.fullmatch(r"\.[a-z0-9_-]+", e) for e in extensions
    ):
        raise ValueError("Supply executable extensions (for example .p .w), not .i or globs")
    entries, skipped = configured_roots(workspace)
    omitted = {local_path(workspace, p) for p in excluded}
    for path in omitted:
        if not path.is_relative_to(workspace) or not path.is_file():
            raise ValueError(f"Excluded file must exist inside the workspace: {path}")
    roots = set(e[0] for e in entries)
    roots = sorted(p for p in roots if not any(p != q and p.is_relative_to(q) for q in roots))
    files = set()

    def walk_error(error):
        raise error

    for base in roots:
        for directory, _, names in os.walk(base, onerror=walk_error, followlinks=False):
            for name in names:
                if Path(name).suffix.lower() not in extensions:
                    continue
                path = (Path(directory) / name).resolve()
                if not path.is_relative_to(workspace):
                    raise ValueError(f"Selected file resolves outside workspace: {path}")
                if path not in omitted and source_allows(path, entries):
                    files.add(path)
    matches = []
    for path in sorted(files):
        data = path.read_bytes()
        if data.startswith(b"\x13") or b"\0" in data:
            raise ValueError(f"Cannot inspect encrypted or binary selected file: {path}")
        # ASCII ABL delimiters are preserved by both UTF-8 and legacy single-byte encodings.
        if has_positional_reference(data.decode("latin-1")):
            matches.append(path.relative_to(workspace).as_posix())
    return sorted(matches), len(files), skipped, len(omitted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--extensions", nargs="+", default=[".p", ".w"])
    parser.add_argument("--exclude-file", action="append", default=[])
    parser.add_argument("--output", default="devops/compile-time-argument-files.txt")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    try:
        output = local_path(workspace, args.output)
        if not output.is_relative_to(workspace) or output == workspace:
            raise ValueError("Output must be a file inside the workspace")
        if output.suffix.lower() != ".txt":
            raise ValueError("Output must have a .txt extension")
        matches, scanned, skipped, omitted = scan(workspace, args.extensions, args.exclude_file)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes("".join(p + "\n" for p in matches).encode("utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Inventory failed: {error}\n")
    print(f"Scanned {scanned} files; found {len(matches)} with positional arguments.")
    print(f"Explicit omissions: {omitted}; external buildPath entries skipped: {skipped}.")
    print(f"Output: {output}")


if __name__ == "__main__":
    main()
