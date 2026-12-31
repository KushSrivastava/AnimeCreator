# Runs the fast tests when Claude Code wants to stop. Exit code 2 sends it back to work with the reason.
$said = [Console]::In.ReadToEnd()
if ($said -match '"stop_hook_active"\s*:\s*true') { exit 0 }
$root = Split-Path (Split-Path $PSScriptRoot)
$python = "$root\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { exit 0 }
$env:PATH = "$root\tools\ffmpeg\bin;$env:PATH"; $env:PYTHONUTF8 = '1'
Push-Location $root
$out = & $python -m pytest -x -q -n 4 --dist loadfile -m 'not blender and not models and not e2e' 2>$null
$code = $LASTEXITCODE
Pop-Location
if ($code -eq 0 -or $code -eq 5) { exit 0 }
[Console]::Error.WriteLine("The fast tests fail. Fix them before you stop:`n" + (($out | Select-Object -Last 15) -join "`n"))
exit 2
