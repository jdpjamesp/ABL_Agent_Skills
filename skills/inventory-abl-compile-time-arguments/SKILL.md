---
name: inventory-abl-compile-time-arguments
description: 'Find executable ABL programs containing positional compile-time argument references such as {1} and {2}. Use to inventory programs requiring source deployment or identify precompilation exclusions. Writes one filename-only text list; does not scan include files or modify build configuration.'
license: Apache-2.0
---

<!--
inventory-abl-compile-time-arguments: Find executable ABL programs containing positional compile-time argument references.

Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
SPDX-License-Identifier: Apache-2.0
-->

# Inventory ABL compile-time arguments

## Inputs

Ask one question at a time, using the question tool:

1. Which file extensions are executable programs? Offer `.p, .w` as the default.
   Do not assume every ABL-looking file is executable. Nonstandard extensions
   such as `.y` may be includes.
2. Are there known include files among those executable extensions? Accept
   explicit repository-relative paths to omit, or no exceptions. Do not hunt
   for includes or scan their contents. Files used both as includes and as
   executable programs should remain in the inventory.
3. Suggest `devops/compile-time-argument-files.txt` as the output path, allowing
   an override. Confirm replacement if that file already exists unless the
   user has explicitly requested regeneration.

Use the current workspace, not a hardcoded project location.

## Scope and meaning

- Read `openedge-project.json`, selecting `source` and `propath` buildPath entries.
- Scan only roots inside the workspace. Skip external roots such as `${DLC}`;
  they contain installed software, not project deliverables.
- Respect source `includes` and `excludes` patterns. Source filters take precedence
  when a broader propath entry overlaps a source root.
- Deduplicate overlapping roots and scan only the selected executable extensions.
- Match positive positional references, including `{2}` without `{1}` and
  references inside strings or include-argument forwarding expressions.
- Ignore comments, escaped opening braces, and `{0}` (the current filename).
- Do not scan `.i` files, follow include dependencies, compile programs, or
  inspect build failure reports.
- Do not subtract existing compilation exclusions: the inventory describes source
  content independently of the current build configuration.

The user's extension choices and explicit exceptions define executable files.
The scanner does not infer executability or prove that a program fails compilation.
Missing arguments can leave valid syntax. Other argument forms, such as `{*}`,
are outside this numeric-reference inventory.

OpenEdge's `{ } Argument reference` and `RUN statement` documentation establish
that `{n}` substitutes argument n, missing arguments expand to empty text, and
RUN compile-time arguments require call-time compilation. Include arguments use
similar syntax but resolve at the include reference. Use the OpenEdge MCP
connector if language details need checking; do not broaden the scan to includes.

## Run the bundled scanner

Run from the workspace root using Python 3.9 or later (standard library only):

```powershell
python ".github\skills\inventory-abl-compile-time-arguments\scripts\scan.py" --extensions .p .w --output "devops\compile-time-argument-files.txt"
```

For known includes with executable-looking extensions, repeat `--exclude-file`:

```powershell
python ".github\skills\inventory-abl-compile-time-arguments\scripts\scan.py" --extensions .p .w --exclude-file "src\example\layout.w" --output "devops\compile-time-argument-files.txt"
```

The script also accepts `--workspace` when launched from another directory.
Run the existing script rather than reconstructing the scan with ad hoc searches.
No database connections, OpenEdge installation, or additional packages are needed.

## Output and verification

The only generated report is the requested text file:

- One repository-relative path per line, using `/` separators.
- Sorted, deduplicated; no headings, comments, quotes, or blank lines.
- UTF-8 without BOM; an empty file when there are no matches.

The terminal reports the scanned and matched counts, explicit omissions, and
external roots skipped. Missing local roots, unsupported path variables,
unreadable files, binary/encrypted selected files, or invalid configuration cause
failure before the output is replaced. Do not report a partial scan as complete.

Report just the match count and a link to the output, plus any actual errors.
Do not create CSVs, supplementary inventories, or build changes.

To validate changes to this skill's scanner:

```powershell
python -m unittest discover -s ".github\skills\inventory-abl-compile-time-arguments\scripts" -p "test_scan.py"
```

## Script integrity

Verify the bundled script(s) before first use: `Get-FileHash <file> -Algorithm SHA256` and compare to the values below. If a hash does not match, stop and review the file before executing. Hashes are regenerated whenever a bundled script changes (see the skills README).

| File | SHA-256 |
|---|---|
| `scripts/scan.py` | `1B560FD23CEEE71E14FA531BB01655067DDF6558D5840A10FA7724101139087D` |
| `scripts/test_scan.py` | `13D2D7220FB83732B0DC7C8EF63351F1DD2C3A75E62D47548AF4A94F0AB56BE8` |
