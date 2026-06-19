param(
    [int]$Port = 9000,
    [string]$HostAddr = '127.0.0.1'
)

$ErrorActionPreference = 'Stop'

# Ensure we run from repo root even if invoked from elsewhere.
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot '..')
Set-Location $repoRoot

# Defensive: sometimes a copy/paste or shell glitch can append extra tokens to
# the HostAddr argument (e.g. "127.0.0.1python"). Keep only the first token.
try {
    $HostAddr = ($HostAddr -split '\s+')[0]
} catch { }
$HostAddr = ($HostAddr | ForEach-Object { "$_".Trim() })

# Basic validation: allow ipv4/ipv6/hostname characters only.
if ($HostAddr -and ($HostAddr -notmatch '^[0-9A-Za-z\.:\-]+$')) {
    throw "Invalid HostAddr: '$HostAddr'. Expected something like 127.0.0.1, localhost, 0.0.0.0, or ::"
}

$python = Join-Path $repoRoot 'a\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "Virtualenv python not found at: $python"
}

function Stop-ListeningPort([int]$p) {
    try {
        $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
        if ($null -eq $conns) { return }
        $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($pid in $pids) {
            try { Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue } catch { }
        }
    } catch {
        # Get-NetTCPConnection may not be available in some environments; ignore.
    }
}

function Stop-UvicornByCmdLine() {
    try {
        Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -and $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match 'app\.main:app' } |
            ForEach-Object {
                try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch { }
            }
    } catch {
        # Ignore.
    }
}

function Try-HttpStatus([string]$url) {
    try {
        $resp = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $url
        return [int]$resp.StatusCode
    } catch {
        return $null
    }
}

# Best-effort cleanup of any old dev server.
Stop-UvicornByCmdLine
Stop-ListeningPort -p $Port

# Keep runtime artifacts out of repo root.
$runtimeDir = Join-Path $repoRoot '.runtime'
New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null

# Start the server in a separate process and log to files.
$outLog = Join-Path $runtimeDir 'server.out.log'
$errLog = Join-Path $runtimeDir 'server.err.log'

$p = Start-Process -FilePath $python -ArgumentList @(
        '-m','uvicorn','app.main:app',
        '--host',$HostAddr,
        '--port',"$Port",
        '--log-level','info'
    ) -WindowStyle Minimized -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru

$pidFile = Join-Path $runtimeDir 'uvicorn_pid.txt'
$p.Id | Out-File -Encoding ascii $pidFile

# Poll for readiness.
# If binding to all interfaces, probe via loopback (0.0.0.0 is not a routable target).
$probeHost = $HostAddr
if ($probeHost -in @('0.0.0.0', '::', '::0')) {
    $probeHost = '127.0.0.1'
}

$rootUrl = "http://$probeHost`:$Port/"
$docsUrl = "http://$probeHost`:$Port/docs"

$root = $null
$docs = $null
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    $root = Try-HttpStatus $rootUrl
    if ($null -ne $root) {
        $docs = Try-HttpStatus $docsUrl
        break
    }
}

if ($null -eq $root) {
    "FAILED: server did not respond on $rootUrl" | Out-File -Encoding utf8 (Join-Path $runtimeDir 'run_status.txt')
    exit 1
}

"BIND $HostAddr`:$Port`nOPEN $rootUrl`nROOT HTTP $root`nDOCS HTTP $docs" | Out-File -Encoding utf8 (Join-Path $runtimeDir 'run_status.txt')
Get-Content (Join-Path $runtimeDir 'run_status.txt')
