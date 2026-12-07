# Packages drive_sync into drive_sync.zip for Lambda (run from this folder in PowerShell).
# boto3 is already in the Lambda Python runtime, so only the Google auth libraries are bundled.
$ErrorActionPreference = "Stop"
Remove-Item -Recurse -Force package, drive_sync.zip -ErrorAction SilentlyContinue
python -m pip install --target package -r requirements.txt --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.12 --upgrade
Copy-Item lambda_function.py, copier.py, contracts.json package\
if (Test-Path wif-config.json) { Copy-Item wif-config.json package\ }
Compress-Archive -Path package\* -DestinationPath drive_sync.zip
Write-Host "Built drive_sync.zip ($([math]::Round((Get-Item drive_sync.zip).Length / 1MB, 1)) MB)"
