[CmdletBinding()]
param([string]$Destination='C:\MSUO\WebsiteAdmin',[int]$Port=8767)
$ErrorActionPreference='Stop'
$taskName='MSUO-WebsiteAdmin'
$python=(& py -3 -c "import sys; print(sys.executable)").Trim()
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $python)) { throw 'Python 3 is required' }
$existing=Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if (!$existing -and (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) { throw "Port $Port already in use" }
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
$venv=Join-Path $Destination 'venv'
$exe=Join-Path $venv 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $exe)) { & $python -m venv $venv; if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' } }
& $exe -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
$env:PLAYWRIGHT_BROWSERS_PATH=Join-Path $Destination 'browsers'
& $exe -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed' }
Push-Location $PSScriptRoot
try { & $exe -m unittest -v test_server; if ($LASTEXITCODE -ne 0) { throw 'Admin tests failed' } } finally { Pop-Location }
if ($existing) { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
$files=@('server.py','index.html','app.js','app.css','requirements.txt')
foreach($file in $files){Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $Destination -Force}
$launcher=Join-Path $Destination 'start.ps1'
@"
`$env:PLAYWRIGHT_BROWSERS_PATH = '$($env:PLAYWRIGHT_BROWSERS_PATH)'
& '$exe' '$Destination\server.py' --port $Port
exit `$LASTEXITCODE
"@ | Set-Content -LiteralPath $launcher -Encoding UTF8
# Use a least-privilege built-in service account; its private temp directory is managed by Windows.
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $launcher) -WorkingDirectory $Destination
$trigger=New-ScheduledTaskTrigger -AtStartup
$principal=New-ScheduledTaskPrincipal -UserId 'NT AUTHORITY\LOCAL SERVICE' -LogonType ServiceAccount
$settings=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
$healthy=$false
for($i=0;$i -lt 25;$i++){
 try {
  $result=Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 3
  $http=Invoke-WebRequest "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 3
  $denied=& curl.exe -sS -o NUL -w '%{http_code}' "http://127.0.0.1:$Port/api/catalog"
  if($result.status -eq 'ok' -and $http.Content -match 'MSUO Website Admin' -and $denied -eq '401'){$healthy=$true;break}
 } catch {}
 Start-Sleep -Seconds 2
}
if(!$healthy){throw 'Admin health/authentication check failed'}
Write-Host "MSUO Website Admin verified at http://127.0.0.1:$Port/ (protected API, unauthenticated request rejected)"
