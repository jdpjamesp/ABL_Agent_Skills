# Copyright © 2026 Progress Software Corporation and/or its subsidiaries or affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

#requires -Version 5.1
<#
.SYNOPSIS
    Generates a minimal OpenEdge database structure file (.st) from the storage
    areas referenced in a database definitions file (.df).

.DESCRIPTION
    Scans a .df file for every `AREA "name"` reference (on ADD TABLE, ADD INDEX,
    and LOB field statements) and emits one variable-extent "d" line per unique
    area, using sequential area numbers. "Schema Area" (if present, case-insensitive)
    is always placed first and pinned to area 6, matching OpenEdge convention.
    The .df carries no block-size/records-per-block information, so those values
    are assigned from defaults/parameters, not derived from the file - review
    before using the output against a real workload.

.PARAMETER DfPath
    Path to the source .df file to scan.

.PARAMETER DbName
    Database name used to derive extent file names (DbName_areaNumber.d1)
    and the before-image file name (DbName.b1).

.PARAMETER OutputFile
    Path to write the generated .st file. Defaults to "DbName.st" in the
    current directory.

.PARAMETER StartAreaNumber
    First area number assigned to the earliest non-schema area encountered.
    Defaults to 7 (the conventional first user-data area number).

.PARAMETER SchemaAreaNumber
    Area number reserved for "Schema Area". Defaults to 6.

.PARAMETER RecordsPerBlock
    Records-per-block value used for generated non-schema, non-index areas.
    Defaults to 256 (the conventional Data Area value).

.PARAMETER IndexRecordsPerBlock
    Records-per-block value used for areas whose name contains "index"
    (case-insensitive, e.g. "Indexes", "Repl Index"). Defaults to 32.

.PARAMETER SchemaRecordsPerBlock
    Records-per-block value used for the Schema Area line. Defaults to 64.

.PARAMETER ClusterSize
    Cluster size (1, 8, 64, or 512) used for every generated area except Schema
    Area. Defaults to 8. Schema Area always uses cluster size 1 - OpenEdge
    rejects any other value for it (error 12671) - so it is not parameterized.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$DfPath,

    [Parameter(Mandatory = $true, Position = 1)]
    [string]$DbName,

    [Parameter()]
    [string]$OutputFile,

    [Parameter()]
    [int]$StartAreaNumber = 7,

    [Parameter()]
    [int]$SchemaAreaNumber = 6,

    [Parameter()]
    [int]$RecordsPerBlock = 256,

    [Parameter()]
    [int]$IndexRecordsPerBlock = 32,

    [Parameter()]
    [int]$SchemaRecordsPerBlock = 64,

    [Parameter()]
    [ValidateSet(1, 8, 64, 512)]
    [int]$ClusterSize = 8
)

$ErrorActionPreference = "Stop"

# Validate DbName: used to build file names, must not enable path/shell injection.
if ($DbName -notmatch '^[A-Za-z][A-Za-z0-9_-]*$') {
    throw "DbName '$DbName' is invalid. It must start with a letter and contain only letters, digits, underscore, or hyphen."
}

$resolvedDf = Resolve-Path -LiteralPath $DfPath -ErrorAction Stop
if ((Get-Item -LiteralPath $resolvedDf).Extension -ne ".df") {
    throw "'$DfPath' does not have a .df extension - refusing to treat it as a database definitions file."
}

if (-not $OutputFile) {
    $OutputFile = Join-Path (Get-Location) "$DbName.st"
}
$outputFull = [System.IO.Path]::GetFullPath($OutputFile)

# Stream the .df line-by-line (files can be huge) and collect unique area names in first-seen order.
$areaOrder = New-Object System.Collections.Generic.List[string]
$seen = New-Object System.Collections.Generic.HashSet[string]([System.StringComparer]::OrdinalIgnoreCase)
$schemaAreaName = "Schema Area"
$foundSchemaArea = $false

Select-String -LiteralPath $resolvedDf -Pattern '^\s*AREA\s+"([^"]+)"' | ForEach-Object {
    $name = $_.Matches[0].Groups[1].Value
    if ($name -ieq $schemaAreaName) {
        $foundSchemaArea = $true
        return
    }
    if ($seen.Add($name)) {
        $areaOrder.Add($name)
    }
}

# Build the ordered area list: Schema Area always first (area 6, cluster size 1 -
# OpenEdge hard requirement), then discovery order. Areas with "index" in the
# name get the smaller index records-per-block; everything else gets the data default.
$areas = New-Object System.Collections.Generic.List[object]
$areas.Add([PSCustomObject]@{ Name = $schemaAreaName; Number = $SchemaAreaNumber; RecordsPerBlock = $SchemaRecordsPerBlock; ClusterSize = 1 })

$nextNumber = $StartAreaNumber
foreach ($name in $areaOrder) {
    # Note: local variable name must not collide (case-insensitively) with the $RecordsPerBlock parameter.
    $areaRecordsPerBlock = if ($name -match 'index') { $IndexRecordsPerBlock } else { $RecordsPerBlock }
    $areas.Add([PSCustomObject]@{ Name = $name; Number = $nextNumber; RecordsPerBlock = $areaRecordsPerBlock; ClusterSize = $ClusterSize })
    $nextNumber++
}

# Emit the .st content. Schema Area's extent must follow the "<DbName>.d1" naming
# convention (no area-number suffix) - OpenEdge rejects "<DbName>_6.d1" (error 12841).
$lines = New-Object System.Collections.Generic.List[string]
$lines.Add("# Generated from $(Split-Path -Leaf $resolvedDf) - review sizing before production use")
$lines.Add("b $DbName.b1")
foreach ($area in $areas) {
    if ($area.Number -eq $SchemaAreaNumber) {
        $extentName = "{0}.d1" -f $DbName
    } else {
        $extentName = "{0}_{1}.d1" -f $DbName, $area.Number
    }
    $lines.Add(('d "{0}":{1},{2};{3} {4}' -f $area.Name, $area.Number, $area.RecordsPerBlock, $area.ClusterSize, $extentName))
}

Set-Content -LiteralPath $outputFull -Value $lines -Encoding ascii -NoNewline:$false

if (-not $foundSchemaArea) {
    Write-Warning "'$schemaAreaName' was not referenced in the .df; it was still emitted as area $SchemaAreaNumber per OpenEdge convention."
}

[PSCustomObject]@{
    OutputFile   = $outputFull
    AreaCount    = $areas.Count
    SchemaAreaId = $SchemaAreaNumber
    FirstDataId  = $StartAreaNumber
    LastDataId   = $nextNumber - 1
}
