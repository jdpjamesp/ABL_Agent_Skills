---
name: read-ablunit-coverage
description: Read ABLUnit Test Runner line coverage, uncovered executable lines, execution counts, and per-test attribution for an OpenEdge ABL source file.
license: Apache-2.0
allowed-tools: Read, Grep, Glob, Bash, PowerShell
compatibility: Windows, Python 3, ABLUnit Test Runner extension
---

<!--
read-ablunit-coverage: Read ABLUnit Test Runner line coverage and per-test attribution for an ABL source file.

Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
SPDX-License-Identifier: Apache-2.0
-->

## Use When

- Writing or improving ABLUnit tests and deciding which executable paths remain uncovered.
- Verifying coverage after a coverage-enabled test run.
- Reading the same profiler data that the ABLUnit Test Runner extension displays in the
  Explorer and editor gutters.

## Data Sources

The ABLUnit Test Runner writes coverage artifacts under the configured `tempDir`
(normally `.ablunit`):

- `results.xml` / `results.json`: pass, failure, error, and duration results.
- `updates.log`: test IDs and lifecycle events.
- `prof.out`, `prof_<id>.out`: OpenEdge PROFILER v3 data, including per-test runs.
- `prof.json`, `prof_<id>.json`: extension-parsed, source-mapped profiler data when
  `profiler.writeJson` is `true`.

Two similarly named directories may exist and are intentionally separate:

- `.ablunit/`: the extension's configured `tempDir`. Its contents belong to IDE test
  runs; do not add, merge, or copy files into it.
- `ablunit/`: output produced by the `test-with-ablunit` skill, including
  `coverage-<timestamp>` directories from `--coverage` runs.

The reader prefers raw PROFILER v3 data and maps it with the current r-code debugger
segment. This avoids known false-uncovered results when older extension versions
misassociate overloaded method module IDs. It compares extension JSON when both formats
exist and reports disagreements under `extensionJsonComparison`. It falls back to
extension JSON when raw profiler data is unavailable, and to xref mapping when r-code is
unavailable.

## Run

Resolve the script only from this skill's directory and verify its hash before first use:

```powershell
$script = Join-Path "<skill-dir>" "read-coverage.py"
python $script `
    --source "src/system/SchemaHelper.cls" `
    --coverage-dir ".ablunit" `
    --project-root "." `
    --pretty
```

For coverage produced by `test-with-ablunit`, use the directory printed as
`ABLUNIT_COVERAGE_DIR`:

```powershell
$runner = Join-Path "<test-with-ablunit-skill-dir>" "runtest.ps1"
powershell.exe -NoProfile -File $runner `
    "test/system/test_SchemaHelper.cls" `
    "-pf dbconn.pf -basekey ini" `
    "--coverage"
```

## Interpret The Result

- `coveragePercent` is line coverage: covered executable lines divided by all executable
  lines for the requested source file.
- `uncoveredLines` is the primary input when designing the next tests.
- Each `lines` entry includes source text, aggregate execution count, and the tests that
  executed that line when per-test profiler files are available.
- `dataFormat: extension-json` is used only when raw profiler files are unavailable.
- `dataFormat: profiler-v3+rcode` maps profiler debug lines with the r-code debugger segment.
- `dataFormat: profiler-v3+xref` is the last-resort fallback; inspect `warnings` and ensure
  the xref is current.
- `extensionJsonComparison` shows the extension-parsed result beside the raw profiler
  result. `agreesWithProfiler: false` can explain stale red gutters or a misleading
  Explorer percentage, especially for overloaded methods.

Always compare source, r-code, xref, and coverage timestamps. A coverage percentage from
stale r-code is not evidence for the current source. The extension warns on CRC mismatch;
the standalone fallback cannot perform that CRC check.

## Workflow

1. Run the narrowest relevant test class with coverage.
2. Read `results.xml` first; do not optimize coverage while tests are failing.
3. Read coverage for the production source, not only the test class.
4. Group adjacent uncovered lines by branch or method and add behavior-focused tests.
5. Run the same test class again and compare uncovered lines, not just the percentage.
6. Keep tests that assert behavior; never execute lines solely to inflate coverage.

## Security

The script only reads local source, xref, and coverage files and writes JSON to stdout. It
does not access databases or the network and does not modify files.

## Cleanup

This skill creates no files itself. If you copy or merge profiler artifacts into a
scratch directory to compare formats, delete that directory when finished. Coverage
directories under `ablunit/coverage-*` are disposable once read - remove them unless the
run is still needed for comparison.

## Script Integrity

| File | SHA-256 |
|---|---|
| `read-coverage.py` | `2103FD76D7F4BB6E778914688E2BF47AFF0EE2EB54EB7F5C7AA5146564273148` |
