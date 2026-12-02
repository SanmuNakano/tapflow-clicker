param(
    [string]$AppDir = "dist\TapFlow",
    [string]$OutputMsix = "dist\TapFlow-Windows-x64.msix",
    [string]$IdentityName = "TapFlowContributors.TapFlowClicker",
    [string]$Publisher = "CN=TapFlowContributors",
    [string]$PublisherDisplayName = "TapFlow Contributors",
    [string]$Version = "1.1.0.0"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$ResolvedAppDir = Join-Path $RepoRoot $AppDir
$ResolvedOut = Join-Path $RepoRoot $OutputMsix

if (-not (Test-Path (Join-Path $ResolvedAppDir "TapFlow.exe"))) {
    throw "TapFlow.exe not found in '$ResolvedAppDir'. Run PyInstaller --onedir first."
}

$MakeAppx = Get-Command makeappx.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $MakeAppx) {
    $SdkRoot = "${env:ProgramFiles(x86)}\Windows Kits\10\bin"
    $MakeAppx = Get-ChildItem -Path $SdkRoot -Filter makeappx.exe -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match "\\x64\\" } |
        Sort-Object FullName -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $MakeAppx) {
    throw "makeappx.exe not found. Install Windows 10/11 SDK."
}

$StageDir = Join-Path $RepoRoot "build\msix_stage"
if (Test-Path $StageDir) {
    Remove-Item -Recurse -Force $StageDir
}
New-Item -ItemType Directory -Path (Join-Path $StageDir "TapFlow") | Out-Null
New-Item -ItemType Directory -Path (Join-Path $StageDir "Assets") | Out-Null

Copy-Item -Recurse -Force (Join-Path $ResolvedAppDir "*") (Join-Path $StageDir "TapFlow")
Copy-Item -Recurse -Force (Join-Path $PSScriptRoot "Assets\*") (Join-Path $StageDir "Assets")

$ManifestTemplate = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot "AppxManifest.xml")
$ManifestXml = $ManifestTemplate `
    -replace "__IDENTITY_NAME__", $IdentityName `
    -replace "__PUBLISHER__", $Publisher `
    -replace "__PUBLISHER_DISPLAY_NAME__", $PublisherDisplayName `
    -replace "__VERSION__", $Version
[System.IO.File]::WriteAllText((Join-Path $StageDir "AppxManifest.xml"), $ManifestXml, (New-Object System.Text.UTF8Encoding($false)))

$OutDir = Split-Path -Parent $ResolvedOut
if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir | Out-Null
}
if (Test-Path $ResolvedOut) {
    Remove-Item -Force $ResolvedOut
}

& $MakeAppx pack /d $StageDir /p $ResolvedOut /o
if ($LASTEXITCODE -ne 0) {
    throw "makeappx pack failed with exit code $LASTEXITCODE"
}

Write-Host "Built MSIX package: $ResolvedOut"
