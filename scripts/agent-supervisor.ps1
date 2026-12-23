[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('status', 'start', 'stop', 'pause', 'resume')]
    [string]$Command = 'status',
    [ValidateSet('global', 'claude', 'codex1', 'codex2', 'codex3')]
    [string]$Agent = 'global'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $projectRoot '.local/agent-supervisor.json'
$pythonPath = Join-Path $projectRoot '.venv/Scripts/python.exe'
$previousPythonPath = $env:PYTHONPATH
Push-Location -LiteralPath $projectRoot
try {
    $env:PYTHONPATH = Join-Path $projectRoot 'sdk/python'
    & $pythonPath -m integrations.agent_supervisor $Command --config $configPath --agent $Agent
    if ($LASTEXITCODE -ne 0) { throw "Agent Supervisor a renvoyé le code $LASTEXITCODE." }
} finally {
    $env:PYTHONPATH = $previousPythonPath
    Pop-Location
}
