# Build standalone Windows portable executable and Release ZIP for DocLite PDF
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "[1/4] Generating built-in demo PDF samples..." -ForegroundColor Cyan
python scripts/generate_samples.py

Write-Host "[2/4] Cleaning previous build artifacts..." -ForegroundColor Cyan
if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }
if (Test-Path "release") { Remove-Item -Recurse -Force "release" }

Write-Host "[3/4] Building standalone executable with PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onefile `
    --name "轻页PDF" `
    --collect-data customtkinter `
    --exclude-module onnxruntime `
    --exclude-module numpy `
    --exclude-module networkx `
    --exclude-module pymupdf_layout `
    --exclude-module pymupdf4llm `
    --exclude-module pytest `
    main.py

Write-Host "[4/4] Assembling Release package ZIP..." -ForegroundColor Cyan
$PkgName = "DocLitePDF-v1.0.0-win64"
$PkgDir = Join-Path "release" $PkgName
New-Item -ItemType Directory -Force -Path $PkgDir | Out-Null

Copy-Item "dist\轻页PDF.exe" (Join-Path $PkgDir "轻页PDF.exe")
Copy-Item "docs\运行说明.txt" (Join-Path $PkgDir "运行说明.txt")
Copy-Item -Recurse "samples" (Join-Path $PkgDir "samples")

$ZipPath = Join-Path "release" "$PkgName.zip"
Compress-Archive -Path "$PkgDir\*" -DestinationPath $ZipPath -Force

$ZipSizeMB = [Math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host "Build succeeded: $ZipPath ($ZipSizeMB MB)" -ForegroundColor Green
