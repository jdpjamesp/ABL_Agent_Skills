---
name: inventory-abl-xref-includes
description: 'Use when listing direct, nested, or conditional ABL include dependencies, including when a source file fails compilation. Prefer compiler XREF for successful compiles; recursively trace source include references as a fallback and report evidence and uncertainty. Save a list only when requested.'
license: Apache-2.0
---

<!--
inventory-abl-xref-includes: List direct, nested, or conditional ABL include dependencies for a source file.

Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
SPDX-License-Identifier: Apache-2.0
-->

# Inventory includes from ABL XREF

## Purpose

For one ABL source file, identify direct, nested, conditional, and
database-validation include dependencies. Use compiler XREF records for
successful compilations and recursively trace source references when XREF is
unavailable or partial. Save the list to a text file only when requested.

Prefer compiler XREF as the strongest evidence for successfully compiled
sources. A failed compilation produces only a partial XREF: it cannot establish
that later source has no includes. In that case, recursively inspect the source
and each discovered include for include references. Includes are not restricted
to `.i`: extensionless files and other extensions are valid.
Do not run the target program or change build exclusions.

## Inputs

- **Source file:** use the explicitly requested file or attached source. If
  ambiguous, ask which file to analyze.
- **Output:** display the list in the response by default. Do not ask for a
  filename or create a list file unless the user requests saving it. When saving
  without a specified path, suggest `devops/<source-stem>-includes.txt`.
  Confirm replacement of an existing file unless regeneration was requested.
- **Compilation context:** use the project's PROPATH, database connections and
  aliases, compiler mode, and any supplied argument/preprocessor configuration.
  Never invent argument values to make a compilation succeed.

Ask questions one at a time using the question tool when available.

## 1. Locate or generate XREF

Invoke the existing [compile-xref skill](../compile-xref/SKILL.md) and follow its
procedure for finding an existing XREF or generating a new one. Use
[get-workspace-propath](../get-workspace-propath/SKILL.md),
[get-project-dlc](../get-project-dlc/SKILL.md), and
[determine-oe-params](../determine-oe-params/SKILL.md) where needed.

Additional requirements for a dependency inventory:

- Use the actual path returned by the generating tool. Inspect the script when
  necessary: the current command-line implementation writes `<stem>.xref`,
  while extension-generated files can use `<filename>.xref` under `.pct`.
  Do not assume one naming convention.
- An existing file or a zero process exit code does not establish a successful
  compilation. Check compiler diagnostics and the explicit success result.
- A timestamp newer than the main program alone does not establish freshness.
  Changes to includes, schema, aliases, PROPATH, arguments, or preprocessor
  configuration can invalidate the XREF. If its provenance is unknown, regenerate
  it or report it as unverified, not as a complete current dependency inventory.
- Ensure an appended XREF does not mix different programs or compile contexts.
  Filter records to the requested top-level compilation unit.
- Do not silently use the command-line helper's PROPATH if it differs from the
  requested context. In particular, verify source buildPath entries are present
  as well as propath entries, and configured database aliases are established.
  Correct the invocation context or stop and explain the mismatch; do not modify
  the shared helper as an incidental part of this inventory.

If compilation fails, preserve any newly generated XREF as partial evidence.
Treat it as incomplete and do not use a missing INCLUDE record as evidence that
the source has no dependency. Continue with the source-tracing fallback in
Section 2, starting from the main source and unioning useful XREF records with
source-discovered dependencies. Do not assume preprocessing reached the end of
the source.

## 2. Read INCLUDE records

Use the OpenEdge MCP connector to consult the `COMPILE statement` XREF
documentation if the record format needs clarification.

For plain-text XREF, records contain the top-level source, referenced source,
line number, record type, and record-specific payload. Select records whose
**record type is `INCLUDE`**, rather than matching the word anywhere in a line.
Filenames can be quoted and contain spaces. Do not split the entire record on
whitespace without respecting quoting.

Example records:

```text
main.p main.p 17 INCLUDE ap/ctrledtb
main.p main.p 18 INCLUDE pt/shared
main.p main.p 241 INCLUDE "val/canfind ptdb.entity entity-code ap-entity"
```

The last record demonstrates that the quoted payload can contain the include
name **and arguments**, not just a filename. Preserve the raw payload while
extracting the include name. Do not put arguments into the output path.
If the boundary between a filename containing spaces and arguments is ambiguous,
inspect the originating reference/compiler listing or resolve it with the
compiler; do not choose a guessed prefix because it happens to exist.

XREF from a successful top-level compilation records nested includes encountered
by the compiler. Collect all its INCLUDE records, not just records attributed to
the main source. Do not separately compile includes: that loses their argument
and preprocessor context. Deduplicate repeated references after resolving paths.

### Source-tracing fallback for failed or unavailable XREF

When compilation fails, its XREF is partial and cannot be trusted as the
complete dependency set. When no verified successful XREF is available,
recursively trace include references in the main source and in every discovered
include:

1. Inspect ABL include references in source order. Distinguish actual include
   directives from comments, strings, macro references such as `{&NAME}`, and
   positional argument references such as `{1}`; those forms are not filenames
   by themselves.
2. Follow each resolved include into its source and continue tracing nested
   references. Keep the including file and source location for each finding.
3. Include references in all preprocessor branches and other conditional code.
   For deployment, conservatively union all possible branches; do not exclude an
   include merely because its condition is false in the current environment or
   compile configuration.
4. Preserve include arguments while resolving the reference, but emit only the
   resolved file path. Resolve macro-generated or parameterized names when
   definitions and arguments make the target unambiguous. If not, report the
   unresolved reference and its context; do not guess or silently omit it.
5. Resolve filenames using the same ordered PROPATH and working directory as
   the compilation context. Do not search the whole repository and select an
   arbitrary same-named file.

Source-traced references are candidate dependencies, not compiler-confirmed
records. Label their evidence as source-traced in the result. A failed compile
must never be reported as having "no includes" solely because its XREF contains
no INCLUDE records. If tracing cannot establish a full closure (for example,
because an include name is generated by an unresolved macro), report known
candidates and the exact gap as partial.

For XML XREF, inspect its actual structure and use an XML parser to obtain the
equivalent include records. Do not apply plain-text record parsing to XML.

## 3. Resolve filenames

Resolve each include name against the **same ordered PROPATH and working
directory used to generate the XREF**:

1. Honor an absolute include path directly.
2. Resolve a relative name using OpenEdge's lookup rules, preferably `SEARCH`
   in an AVM configured with that compilation context.
3. Use the first match in that context. Do not choose a same-named file from
   another source tree, prefer the source program's directory automatically,
   or combine all matching PROPATH copies.
4. Verify the resolved file exists and normalize it to a repository-relative
   path. Keep filename case from the filesystem for Linux deployment.

Use the XREF's compile context, not necessarily today's workspace configuration,
when analyzing an existing artifact.

An unresolved include, unknown argument boundary, missing file, or unknown
compile context prevents a complete result. Surface it explicitly. Never silently
drop an INCLUDE record.

If an include resolves outside the workspace (for example into DLC), report it
and ask whether it is a production runtime prerequisite or must be packaged.
Do not silently omit it or fabricate a repository-relative path. Agree on an
external-file representation before including it in a deployment list.

## 4. Completeness gate and output

Only describe the compiler-confirmed result as complete for a stated compile
context when:

- XREF comes from a verified successful compilation of this source.
- Its compilation context and freshness are established.
- Every INCLUDE record has been resolved.

Even then, completeness means **the includes selected by that compilation**.
Other argument values, platforms, compiler modes, or conditional branches can
select different dependencies. For multiple known configurations, repeat the
process and take the union; do not claim one XREF covers every possible call.

For source-traced results, state separately whether the recursive reference
trace is complete or partial. A complete source trace includes every
statically-resolvable include found in all branches of the main source's
transitive include closure; it is source evidence, not compiler confirmation.
Any unresolved include name or uninspected dependency prevents claiming a
complete source trace.

If compilation failed, perform the source-tracing fallback before deciding the
dependency result is partial. Explain which dependencies are compiler-confirmed
and which are source-traced. If the recursive trace has unresolved references or
gaps, report those and obtain approval before saving or replacing a deployment
manifest with that partial result. Do not replace an existing manifest without
explicit approval.

By default, display the sorted, deduplicated list in the response. Link each
include to its resolved workspace file, using the repository-relative path as
the link text. Do not truncate the list or substitute a file for the response
without the user's agreement. If there are no includes, state that explicitly.

Only when the user requests a saved list, write one text file:

- One resolved repository-relative include path per line, using `/`.
- Sorted, deduplicated, UTF-8 without BOM.
- No headings, counts, comments, quotes, arguments, or blank lines.
- Include all recorded file extensions, not just `.i`.
- Exclude the main program itself unless the user asks for a source deployment
  manifest containing both the program and its includes.
- A zero-byte file is valid only when the verified compilation has no includes,
  or when the user explicitly accepts a partial empty result.

Build and validate the list before displaying it or saving the output. Verify each path exists
and each selected INCLUDE record maps to an output entry or an explicitly agreed
external prerequisite.

Report the unique include count and distinguish compiler-confirmed records from
source-traced candidates. State whether each result is complete for the stated
compile context or explicitly partial. When a file was requested, also provide
its output link. Mention external prerequisites, unresolved references, and
alternate-configuration limitations when applicable. Do not create additional
CSVs or reports unless requested.
