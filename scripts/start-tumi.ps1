<#
  Starts Tumi (Mock mode) and ngrok together, so Retell and your browser can reach
  Tumi at your fixed ngrok address. Close this window, or press Ctrl+C, to stop both.

  Normally started by double-clicking start-tumi.cmd in the Tumi folder.
    -NoBrowser   don't open the public address in your browser
    -Stop        stop a copy of this script started earlier (and everything it started)
#>
param([switch]$NoBrowser, [switch]$Stop)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$EnvFile = Join-Path $Backend ".env"
$LogDir = Join-Path $Backend "data\logs"
$PidFile = Join-Path $env:TEMP "tumi-start.pid"
$Port = 8000

function Say($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }
function Fail($text) { Say ""; Say "  $text" "Red"; Say ""; if (-not $NoBrowser) { Read-Host "  Press Enter to close" }; exit 1 }

# --- Stop mode: end a running copy of this script (its job then ends Tumi and ngrok) ---------
if ($Stop) {
    if (Test-Path $PidFile) {
        $old = Get-Content $PidFile | Select-Object -First 1
        $proc = Get-Process -Id $old -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -match "powershell|pwsh") { taskkill /PID $old /T /F | Out-Null; Say "Stopped Tumi and ngrok." "Green" }
        else { Say "Tumi isn't running." }
        Remove-Item $PidFile -ErrorAction SilentlyContinue
    } else { Say "Tumi isn't running." }
    exit 0
}

# --- Everything this script starts lives in a Windows job that ends when this window closes ---
Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
public static class TumiJob {
  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr attrs, string name);
  [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr job, int infoClass, IntPtr info, uint length);
  [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
  [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
  [StructLayout(LayoutKind.Sequential)] struct Basic { public long A, B; public uint LimitFlags; public UIntPtr C, D; public uint E; public UIntPtr F; public uint G, H; }
  [StructLayout(LayoutKind.Sequential)] struct Io { public ulong A, B, C, D, E, F; }
  [StructLayout(LayoutKind.Sequential)] struct Extended { public Basic Basic; public Io Io; public UIntPtr P, Q, R, S; }
  public static bool Enter() {
    IntPtr job = CreateJobObject(IntPtr.Zero, null);
    if (job == IntPtr.Zero) return false;
    var info = new Extended(); info.Basic.LimitFlags = 0x2000; // kill everything when the job closes
    int len = Marshal.SizeOf(typeof(Extended)); IntPtr ptr = Marshal.AllocHGlobal(len);
    Marshal.StructureToPtr(info, ptr, false);
    return SetInformationJobObject(job, 9, ptr, (uint)len) && AssignProcessToJobObject(job, GetCurrentProcess());
  }
}
"@
$inJob = [TumiJob]::Enter()
Set-Content -Path $PidFile -Value $PID

$Host.UI.RawUI.WindowTitle = "Tumi + ngrok (close this window to stop)"
Say ""
Say "  Starting Tumi..." "Cyan"

# --- Checks ------------------------------------------------------------------------------------
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { Fail "The backend isn't set up yet (backend\.venv is missing). See SETUP.md, section 1." }
if (-not (Test-Path $EnvFile)) { Fail "backend\.env is missing. See SETUP.md, section 6." }
$ngrokCmd = Get-Command ngrok -ErrorAction SilentlyContinue
if (-not $ngrokCmd) { Fail "ngrok isn't installed. In PowerShell run: winget install ngrok -s msstore" }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Fail "Port $Port is already in use. Tumi may already be running in another window: close that window and try again."
}

$settings = @{}
foreach ($line in Get-Content $EnvFile) {
    if ($line -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$') { $settings[$Matches[1]] = $Matches[2].Trim().Trim('"').Trim("'") }
}
$publicUrl = $settings["TUMI_PUBLIC_URL"]
$retellOn = [bool]($env:RETELL_API_KEY -or $settings["RETELL_API_KEY"])

# --- Rebuild the web app if its code changed since the last build ------------------------------
$built = Join-Path $Frontend "dist\index.html"
$newest = Get-ChildItem (Join-Path $Frontend "src"), (Join-Path $Frontend "index.html") -Recurse -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not (Test-Path $built) -or ($newest -and $newest.LastWriteTime -gt (Get-Item $built).LastWriteTime)) {
    Say "  Building the web app (about a minute)..."
    Push-Location $Frontend
    cmd /c "npm run build >nul 2>&1"
    $ok = $LASTEXITCODE -eq 0
    Pop-Location
    if (-not $ok) { Fail "The web app didn't build. In the frontend folder run: npm install, then npm run build" }
}

# --- Start Tumi, then ngrok ---------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$tumi = Start-Process -FilePath $Python -WorkingDirectory $Backend -NoNewWindow -PassThru `
    -ArgumentList "-m", "uvicorn", "tumi.app:create_app", "--factory", "--host", "127.0.0.1", "--port", "$Port" `
    -RedirectStandardOutput (Join-Path $LogDir "tumi.log") -RedirectStandardError (Join-Path $LogDir "tumi-errors.log")

$ready = $false
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 1
    if ($tumi.HasExited) { break }
    try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 2).ok) { $ready = $true; break } } catch { }
}
if (-not $ready) { Fail "Tumi didn't start. Details are in backend\data\logs\tumi-errors.log" }

$ngrokArgs = @("http", "$Port", "--log", "stdout", "--log-format", "logfmt")
if ($publicUrl) { $ngrokArgs += @("--url", $publicUrl) }
$ngrok = Start-Process -FilePath $ngrokCmd.Source -NoNewWindow -PassThru -ArgumentList $ngrokArgs `
    -RedirectStandardOutput (Join-Path $LogDir "ngrok.log") -RedirectStandardError (Join-Path $LogDir "ngrok-errors.log")

$tunnel = $null
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    if ($ngrok.HasExited) { break }
    try { $tunnel = (Invoke-RestMethod "http://127.0.0.1:4040/api/tunnels" -TimeoutSec 2).tunnels | Where-Object { $_.public_url -like "https://*" } | Select-Object -First 1 } catch { }
    if ($tunnel) { break }
}
if (-not $tunnel) {
    $why = (Get-Content (Join-Path $LogDir "ngrok.log") -ErrorAction SilentlyContinue | Select-String "err=" | Select-Object -Last 1)
    if ("$why" -match "authtoken|4018") { Fail "ngrok needs your authtoken. In PowerShell run: ngrok config add-authtoken <your token>" }
    Fail "ngrok didn't start. Details are in backend\data\logs\ngrok.log"
}
$address = $tunnel.public_url

# --- Ready -------------------------------------------------------------------------------------
Say ""
Say "  Tumi is running  (Mock mode: made-up demo data)" "Green"
Say ""
Say "  Public address   $address" "White"
Say "  Staff sign-in    admin@northside.test     plumbing receptionist demo"
Say "                   admin@lusakasolar.test   solar demo"
Say "  Password         TUMI_DEMO_PASSWORD in backend\.env"
Say "  Retell webhook   $address/retell/webhook"
if ($retellOn) { Say "  Retell           API key is set" "Green" } else { Say "  Retell           not connected: RETELL_API_KEY is empty in backend\.env" "Yellow" }
if ($publicUrl -and $publicUrl.TrimEnd("/") -ne $address.TrimEnd("/")) { Say "  Note: TUMI_PUBLIC_URL in backend\.env ($publicUrl) differs from the address above." "Yellow" }
if (-not $inJob) { Say "  Note: couldn't link Tumi to this window; if it keeps running after you close it, run start-tumi.cmd stop." "Yellow" }
Say ""
Say "  Logs are in backend\data\logs. Close this window to stop Tumi and ngrok." "Cyan"
Say ""
if (-not $NoBrowser) { Start-Process $address }

try {
    while ($true) {
        Start-Sleep -Seconds 2
        if ($tumi.HasExited) { Say "  Tumi stopped unexpectedly. See backend\data\logs\tumi-errors.log" "Red"; break }
        if ($ngrok.HasExited) { Say "  ngrok stopped unexpectedly. See backend\data\logs\ngrok.log" "Red"; break }
    }
} finally {
    foreach ($p in @($ngrok, $tumi)) { if ($p -and -not $p.HasExited) { taskkill /PID $p.Id /T /F 2>$null | Out-Null } }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
}
