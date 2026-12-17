<#
  K! Hacks Monitor - build and test on Windows, from a copy OUTSIDE OneDrive.

  Why a copy: node_modules (~300 MB, thousands of files) and build output must
  not be synced by OneDrive. The project folder stays the source of truth;
  this script copies it (without raw data, secrets or .vercel) to
  %USERPROFILE%\khacks-build\khacks-final and builds there.
  Nothing is deleted: robocopy runs without /MIR or /PURGE.

  Usage (PowerShell, from the project folder):
    powershell -ExecutionPolicy Bypass -File desktop\tools\build-desktop.ps1            # install, test, package
    powershell -ExecutionPolicy Bypass -File desktop\tools\build-desktop.ps1 -SkipTests
#>
param([switch]$SkipTests, [switch]$SkipPackage)
$ErrorActionPreference = "Stop"
$src = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$dst = Join-Path $env:USERPROFILE "khacks-build\khacks-final"
Write-Host "Source: $src"
Write-Host "Build copy: $dst"
New-Item -ItemType Directory -Force $dst | Out-Null
robocopy $src $dst /E /XD node_modules dist .vercel __pycache__ test-results /XF .env .env.local "*.log" /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
Set-Location (Join-Path $dst "desktop")
npm ci --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
npm run sync
if (-not $SkipTests) {
  npm run test:unit
  if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }
  npx playwright test --config tests/e2e/playwright.config.mjs
  if ($LASTEXITCODE -ne 0) { throw "end-to-end tests failed" }
}
if (-not $SkipPackage) {
  npx electron-builder --win nsis portable --publish never
  if ($LASTEXITCODE -ne 0) { throw "packaging failed" }
  Get-ChildItem dist -File | Select-Object Name, Length
}
