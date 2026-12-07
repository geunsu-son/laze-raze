#Requires -Version 5.1
<#
.SYNOPSIS
  Run the trash-lifecycle TLA+ model with a pinned tla2tools.jar.

.NOTES
  Tool: tla2tools 1.8.0 (TLC). Java 17+ required.
  Do not copy /statechart command lines here; read results with /statechart.
#>
param(
  [string]$SpecName = "TrashLifecycle",
  [string]$ToolsJar = ""
)

$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $Here "..\..")
$DefaultJar = Join-Path $RepoRoot "formal\tools\tla2tools.jar"
$Jar = if ($ToolsJar) { $ToolsJar } else { $DefaultJar }
$PinnedUrl = "https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"

function Get-Java {
  $cmd = Get-Command java -ErrorAction SilentlyContinue
  if (-not $cmd) {
    throw "Java not found on PATH. Install JDK 17+ (OpenJDK is fine)."
  }
  return $cmd.Source
}

if (-not (Test-Path $Jar)) {
  New-Item -ItemType Directory -Force -Path (Split-Path $Jar) | Out-Null
  Write-Host "Downloading pinned tla2tools.jar to $Jar"
  Invoke-WebRequest -Uri $PinnedUrl -OutFile $Jar -UseBasicParsing
}

$java = Get-Java
$cfg = Join-Path $Here "$SpecName.cfg"
$tla = Join-Path $Here "$SpecName.tla"
if (-not (Test-Path $tla)) { throw "Missing spec: $tla" }
if (-not (Test-Path $cfg)) { throw "Missing config: $cfg" }

Write-Host "java=$java"
Write-Host "jar=$Jar"
Write-Host "Running TLC on $SpecName ..."
& $java -cp $Jar tlc2.TLC -config $cfg $tla
exit $LASTEXITCODE
