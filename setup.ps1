# Prepares AnimeCreator inside this folder. No admin rights. Safe to run again: finished parts are kept.
#   .\setup.ps1           tools and Python packages
#   .\setup.ps1 -Models   also the models listed in models\manifest.json
param([switch]$Models, [string]$ToolsFrom = 'C:\Users\ASUS\VVVV\tools')
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot; $tools = "$root\tools"
New-Item -ItemType Directory -Force $tools, "$root\models\files" | Out-Null

foreach ($part in @(@{ name = 'uv'; need = 'uv.exe'; from = 'uv' }, @{ name = 'ffmpeg'; need = 'bin\ffmpeg.exe'; from = 'ffmpeg' })) {
  $to = "$tools\$($part.name)"
  if (Test-Path -LiteralPath "$to\$($part.need)") { continue }
  $from = "$ToolsFrom\$($part.from)"
  if (-not (Test-Path -LiteralPath "$from\$($part.need)")) { throw "$($part.name) was not found in $from. Give the folder that holds it: .\setup.ps1 -ToolsFrom <folder>" }
  foreach ($old in $to, "$to.part") { if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force } }   # half a copy of a stopped run
  Copy-Item -LiteralPath $from "$to.part" -Recurse -Force
  Move-Item -LiteralPath "$to.part" $to
  "copied $($part.name)"
}

# Everything Python stays in this folder too.
$env:UV_PYTHON_INSTALL_DIR = "$tools\python"; $env:UV_CACHE_DIR = "$tools\uv-cache"; $env:UV_PYTHON_PREFERENCE = 'only-managed'
Push-Location -LiteralPath $root
try {
  & "$tools\uv\uv.exe" sync --quiet
  if ($LASTEXITCODE) { throw "The Python packages could not be installed. Check the internet connection and run setup again." }
  if (-not (Test-Path -LiteralPath "$tools\voice\Scripts\python.exe")) { & "$tools\uv\uv.exe" venv --quiet --python 3.12 "$tools\voice" }
  & "$tools\uv\uv.exe" pip install --quiet --python "$tools\voice\Scripts\python.exe" -r "$root\config\voice-packages.txt"
  if ($LASTEXITCODE) { throw "The voice programs could not be installed. Check the internet connection and run setup again." }
  "Python packages are ready"
} finally { Pop-Location }

if ($Models) {
  $list = (Get-Content -LiteralPath "$root\models\manifest.json" -Raw -Encoding utf8 | ConvertFrom-Json).models
  $wanted = @($list | Where-Object { $f = "$root\models\files\$($_.file)"; -not (Test-Path -LiteralPath $f) -or (Get-Item -LiteralPath $f).Length -ne $_.bytes })
  $get = @('-L', '-Z', '--parallel-max', '3', '--retry', '3', '--fail', '-sS')
  foreach ($m in $wanted) {
    $f = "$root\models\files\$($m.file)"; New-Item -ItemType Directory -Force (Split-Path $f) | Out-Null
    if ($m.copy_from -and (Test-Path -LiteralPath $m.copy_from)) { Copy-Item -LiteralPath $m.copy_from $f -Force } elseif ($m.url) { $get += @('-C', '-', '-o', $f, $m.url) }
  }
  if ($get -contains '-o') { & curl.exe @get; if ($LASTEXITCODE) { throw "A model could not be downloaded. Run setup again: it continues where it stopped." } }
  foreach ($m in $list) {
    $f = "$root\models\files\$($m.file)"
    if ($m.sha256 -and (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash -ne $m.sha256) { Remove-Item -LiteralPath $f; throw "$($m.file) was damaged on the way and has been removed. Run setup again." }
  }
  "$($list.Count) model files are ready"
}
