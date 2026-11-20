---
name: generate-st-from-df
description: Generate a minimal OpenEdge database structure file (.st) from the storage areas referenced in a .df schema definition file.
license: Apache-2.0
allowed-tools: Read, Grep, Glob, Write, PowerShell
compatibility: Windows, PowerShell 5.1+
---

<!--
generate-st-from-df: Generate a minimal OpenEdge database structure file (.st) from a .df schema definition file.

Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
SPDX-License-Identifier: Apache-2.0
-->

## Objective

Take a `.df` database definitions file and derive a new, minimal `.st` structure
file that defines one variable-length extent per storage area referenced in the
`.df` (via `AREA "name"` on `ADD TABLE`, `ADD INDEX`, or LOB field statements).

This is the inverse of `simplify-st-file`: that skill shrinks an existing `.st`;
this skill creates one from scratch when only a `.df` is available (e.g. before
first ever creating the database, or when the original `.st` was lost).

## Important limitation

A `.df` file carries **no block-size or records-per-block information** — those
values live only in an existing `.st` or in the live database. This skill assigns
reasonable defaults (see Parameters) rather than deriving them. Always review the
generated `.st` before using it against anything beyond a throwaway/dev database,
and prefer the real production `.st` (simplified via `simplify-st-file`) whenever
one is available.

## Quick Start

Run `Generate-StructureFile.ps1` from this skill's own folder:

Resolve the script **only** from `<skill-dir>` and fail closed if it is missing — never search PATH or the current directory for a same-named script:

```powershell
$scriptPath = Join-Path "<skill-dir>" "Generate-StructureFile.ps1"
if (-not (Test-Path $scriptPath)) {
    throw "Generate-StructureFile.ps1 not found in the generate-st-from-df skill directory - refusing to run an unverified script."
}
powershell.exe -NoProfile -File $scriptPath -DfPath "C:\databases\mydb.df" -DbName "mydb"
```

`<skill-dir>` below means the folder that contains this `SKILL.md`. Agents mount skills under different roots (`.claude/skills`, `.github/skills`, `.devin/skills`, ...), so resolve `<skill-dir>` from where the skill was loaded.

## What It Does

1. Streams the `.df` file (which can be very large) line-by-line looking for `AREA "name"` references.
2. Collects the **unique** area names in first-appearance order.
3. Always places `"Schema Area"` first, pinned to area 6 (OpenEdge convention), regardless of where — or whether — it appears in the `.df`. Schema Area always gets cluster size 1 (the only value OpenEdge accepts for it — error 12671 otherwise) and its extent is named `<DbName>.d1` with **no area-number suffix** (OpenEdge rejects `<DbName>_6.d1` — error 12841).
4. Numbers every other area sequentially starting at `-StartAreaNumber` (default 7), in the order first encountered in the `.df`. Any area whose name contains "index" (case-insensitive, e.g. "Indexes", "Repl Index") gets the smaller index records-per-block; everything else gets the data default.
5. Emits one `d` line per area with a single variable-length extent (`<DbName>_<area#>.d1` for non-schema areas), plus a `b` line for the before-image file (`<DbName>.b1`).

## Step-by-Step Process

1. Resolve the skill base directory (`<skill-dir>`).
2. Confirm the `.df` path exists and has a `.df` extension.
3. Run `Generate-StructureFile.ps1` with `-DfPath` and `-DbName`.
4. Review the generated `.st` with the user — call out the area count and that sizing is default/estimated, not derived from the `.df`.
5. If the user wants to proceed, the resulting `.st` can be fed into the `create-openedge-database` skill.

## Parameters

```powershell
powershell.exe -NoProfile -File $scriptPath `
    -DfPath "C:\databases\mydb.df" `
    -DbName "mydb" `
    -OutputFile "C:\databases\mydb.st" `
    -StartAreaNumber 7 `
    -SchemaAreaNumber 6 `
    -RecordsPerBlock 256 `
    -IndexRecordsPerBlock 32 `
    -SchemaRecordsPerBlock 64 `
    -ClusterSize 8
```

| Parameter | Default | Notes |
|-----------|---------|-------|
| `DfPath` | *(required)* | Path to the source `.df` file. |
| `DbName` | *(required)* | Used to derive extent/before-image file names. Must match `^[A-Za-z][A-Za-z0-9_-]*$`. |
| `OutputFile` | `<DbName>.st` in the current directory | Path to write the generated `.st`. |
| `StartAreaNumber` | `7` | First area number assigned to the earliest non-schema area. |
| `SchemaAreaNumber` | `6` | Area number reserved for `Schema Area`. |
| `RecordsPerBlock` | `256` | Records-per-block for generated non-schema, non-index areas (matches the conventional Data Area value). |
| `IndexRecordsPerBlock` | `32` | Records-per-block for areas whose name contains "index" (case-insensitive). |
| `SchemaRecordsPerBlock` | `64` | Records-per-block for the Schema Area line. |
| `ClusterSize` | `8` | Cluster size (`1`/`8`/`64`/`512`) applied to every area except Schema Area, which is always `1` (not overridable — OpenEdge requirement). |

## Security & execution requirements

- **Execution capability**: This skill executes the bundled PowerShell script `Generate-StructureFile.ps1` (an unsigned local script). It only reads the input `.df` and writes the single output `.st` file — no other filesystem or network access.
- **Execution policy**: The invocation does not bypass PowerShell execution policy. The environment must permit local scripts (e.g. `RemoteSigned`, the Windows default). If execution is blocked by policy, stop and ask the user to adjust their policy consciously — never bypass it silently.
- **Safeguards**:
  - The script is resolved only from the canonical skill directory (`<skill-dir>`) and verified with `Test-Path` before execution — missing script = stop.
  - No PATH or current-directory fallback resolution of same-named scripts.
  - `DbName` is validated against `^[A-Za-z][A-Za-z0-9_-]*$` before being used to build file names.
  - `-DfPath` must resolve to an existing file with a `.df` extension; `-OutputFile` is resolved to a full path before writing.

## Reporting Results

The script returns an object with `OutputFile`, `AreaCount`, `SchemaAreaId`, `FirstDataId`, and `LastDataId`. When running for the user:

- Confirm the output path and the number of areas discovered.
- Explicitly flag that records-per-block/block-size are defaults, not derived from the `.df`, and recommend review before real use.
- If `Schema Area` was not referenced in the `.df`, mention that it was still emitted (the script prints a warning for this case).

## Script integrity

Verify the bundled script(s) before first use: `Get-FileHash <file> -Algorithm SHA256` and compare to the values below. If a hash does not match, stop and review the file before executing. Hashes are regenerated whenever a bundled script changes (see the skills README).

| File | SHA-256 |
|---|---|
| `Generate-StructureFile.ps1` | `B45B3535CA7CE6CC3AE3D0B9067118E71DE64AB68673D632B4863A4A4AA74005` |
