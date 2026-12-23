<#
.SYNOPSIS
  Local Agent Sync service for the agent team: start, stop, restart, status.

.DESCRIPTION
  start    Launches the supervisor (integrations/agent_team/service/supervisor.py) as a process of
           the current user that does not belong to the calling terminal or AI session (created
           through WMI), then waits until /v1/health answers on 127.0.0.1.
  stop     Asks the supervisor to stop the API and exit; kills them after 30 s if needed.
  restart  stop, then start.
  status   Supervisor and API processes, listening address, health, restarts.
  install-autostart / uninstall-autostart
           Register or remove a per-user scheduled task that starts the supervisor at logon and
           restarts it if it fails. This is a persistent change to Windows: run it only with the
           owner's approval. No administrator right is used.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File integrations/agent_team/service/agent-sync.ps1 status
#>
param(
  [Parameter(Position = 0)]
  [ValidateSet('start', 'stop', 'restart', 'status', 'install-autostart', 'uninstall-autostart')]
  [string]$Command = 'status'
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$State = Join-Path $Root '.local\agent-sync'
$Pythonw = Join-Path $Root '.venv\Scripts\pythonw.exe'
$Supervisor = Join-Path $PSScriptRoot 'supervisor.py'
$TaskName = 'AgentSyncSupervisor'

function Read-Status {
  $file = Join-Path $State 'status.json'
  if (Test-Path $file) { return Get-Content $file -Raw | ConvertFrom-Json }
  return $null
}

function Test-Alive([object]$ProcessId) {
  if (-not $ProcessId) { return $false }
  return [bool](Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)
}

function Get-HealthBase([int]$Port) {
  $configPath = Join-Path $State 'service.json'
  if (Test-Path -LiteralPath $configPath) {
    $cfg = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    if ($cfg.host -eq '::1') { return "http://[::1]:$Port" }
  }
  return "http://127.0.0.1:$Port"
}

function Test-Health([int]$Port) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "$(Get-HealthBase $Port)/v1/health"
    return $r.StatusCode -eq 200
  } catch { return $false }
}

function Get-Port {
  $cfg = Join-Path $State 'service.json'
  if (Test-Path $cfg) { $p = (Get-Content $cfg -Raw | ConvertFrom-Json).port; if ($p) { return [int]$p } }
  return 8790
}

function Show-Status {
  $s = Read-Status
  $port = Get-Port
  $listen = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty LocalAddress -Unique
  [pscustomobject]@{
    supervisor   = if ($s -and (Test-Alive $s.supervisor_pid)) { "running ($($s.supervisor_pid))" } else { 'stopped' }
    api          = if ($s -and (Test-Alive $s.api_pid)) { "running ($($s.api_pid))" } else { 'stopped' }
    listening_on = if ($listen) { ($listen -join ', ') + ":$port" } else { 'nothing' }
    healthy      = Test-Health $port
    restarts     = if ($s) { $s.restarts } else { 0 }
    started_at   = if ($s) { $s.started_at } else { $null }
    autostart    = [bool](Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)
  }
}

function Start-AgentSync {
  $s = Read-Status
  if ($s -and (Test-Alive $s.supervisor_pid)) { Write-Output "already running ($($s.supervisor_pid))"; return }
  New-Item -ItemType Directory -Force $State | Out-Null
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    # The scheduled task owns the supervisor, so its restart-on-failure setting applies.
    Start-ScheduledTask -TaskName $TaskName
    $how = "scheduled task $TaskName"
  } else {
    $cmd = "`"$Pythonw`" `"$Supervisor`""
    $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
      CommandLine = $cmd; CurrentDirectory = $Root
    }
    if ($r.ReturnValue -ne 0) { throw "process creation failed ($($r.ReturnValue))" }
    $how = "process $($r.ProcessId)"
  }
  $port = Get-Port
  for ($i = 0; $i -lt 90; $i++) {
    if (Test-Health $port) { Write-Output "started by $how, $(Get-HealthBase $port)"; return }
    Start-Sleep -Seconds 1
  }
  throw "API not healthy after 90 s: see $State\supervisor.log and api.log"
}

function Stop-AgentSync {
  $s = Read-Status
  if (-not $s -or -not (Test-Alive $s.supervisor_pid)) { Write-Output 'not running'; return }
  New-Item -ItemType File -Force (Join-Path $State 'stop.request') | Out-Null
  for ($i = 0; $i -lt 30; $i++) {
    if (-not (Test-Alive $s.supervisor_pid)) { Write-Output 'stopped'; return }
    Start-Sleep -Seconds 1
  }
  foreach ($id in @($s.api_pid, $s.supervisor_pid)) {
    if (Test-Alive $id) { Stop-Process -Id $id -Force }
  }
  Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $State 'stop.request')
  Write-Output 'stopped (forced)'
}

switch ($Command) {
  'start' { Start-AgentSync }
  'stop' { Stop-AgentSync }
  'restart' { Stop-AgentSync; Start-AgentSync }
  'status' { Show-Status | Format-List }
  'install-autostart' {
    $action = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"$Supervisor`"" -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
      -Principal $principal -Description 'Agent Sync local API supervisor (agent-infrastructure-suite)' | Out-Null
    Write-Output "scheduled task $TaskName registered (at logon, current user, no elevation)"
  }
  'uninstall-autostart' {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "scheduled task $TaskName removed"
  }
}
