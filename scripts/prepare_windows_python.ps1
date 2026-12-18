$ErrorActionPreference = "Stop"

$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$sourceRoot = $env:pythonLocation
if (-not $sourceRoot -or -not (Test-Path (Join-Path $sourceRoot "python.exe"))) {
    throw "Python setup did not provide a valid pythonLocation."
}

$resourceRoot = Join-Path $repoRoot "src-tauri\resources"
$runtimeRoot = Join-Path $resourceRoot "python"
if (Test-Path $runtimeRoot) {
    Remove-Item -LiteralPath $runtimeRoot -Recurse -Force
}
New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null

Get-ChildItem -LiteralPath $sourceRoot -Force |
    Copy-Item -Destination $runtimeRoot -Recurse -Force

$python = Join-Path $runtimeRoot "python.exe"
$sitePackages = Join-Path $runtimeRoot "Lib\site-packages"
New-Item -ItemType Directory -Path $sitePackages -Force | Out-Null
& $python -m pip install `
    --disable-pip-version-check `
    --no-warn-script-location `
    --target $sitePackages `
    -r (Join-Path $repoRoot "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) {
    throw "Could not install the backend dependencies into the bundled Python runtime."
}

$env:PYTHONPATH = Join-Path $repoRoot "backend"
& $python -c "import PIL, mutagen, send2trash; import dorwy.cli"
if ($LASTEXITCODE -ne 0) {
    throw "The bundled Windows Python runtime failed its import check."
}
