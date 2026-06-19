$ErrorActionPreference = 'SilentlyContinue'

param(
    [int]$Port = 9000
)

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $repoRoot

$runtimeDir = Join-Path $repoRoot '.runtime'
$pidFile = Join-Path $runtimeDir 'uvicorn_pid.txt'

if (Test-Path $pidFile) {
    try {
        $pid = (Get-Content $pidFile | Select-Object -First 1)
        if ($pid) {
            Stop-Process -Id ([int]$pid) -Force
        }
    } catch { }
}

try {
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($conns) {
        $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($pid in $pids) {
            try { Stop-Process -Id $pid -Force } catch { }
        }
    }
} catch { }

New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
"Stopped (best-effort)." | Out-File -Encoding utf8 (Join-Path $runtimeDir 'stop_status.txt')
Get-Content (Join-Path $runtimeDir 'stop_status.txt')
