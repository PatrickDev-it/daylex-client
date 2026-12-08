<#
Rebuilds the Daylex GPU host from this workstation, in one command:

    powershell -ExecutionPolicy Bypass -File deploy\rebuild.ps1 [-HostName gpu] [-FreshLegal] [-Force] [-PackageOnly]

(the path from the server's own folder; the script finds everything else from where it is).
On a freshly installed Ubuntu 26.04 it installs the NVIDIA driver (rebooting once), CUDA, llama.cpp,
the model, the legal library, the language bias and the services. On a running host it redoes only
what deploy/ changed, then restarts the services and runs a smoke test. Idempotent: run it again at will.
-PackageOnly builds the source archive the host would get, names it, and stops: nothing leaves this machine.

The host needs an ssh alias (~/.ssh/config) and a user with sudo. Kept on this workstation, never only
on the server:
  %LOCALAPPDATA%\Daylex\backup\legal.sqlite     the legal library (dpapi.ps1); restored when the host has none,
                                                refreshed after every rebuild (-FreshLegal downloads and rebuilds it)
  %LOCALAPPDATA%\Daylex\backup\state.tgz.dpapi  encrypted host data; recoverable by this Windows user
  ~\.daylex\server.json           the app's token, pushed so the app keeps working
#>
param(
    [string]$HostName = "gpu",
    [switch]$FreshLegal,
    [switch]$Force,
    [switch]$PackageOnly
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "dpapi.ps1")

$deploy = $PSScriptRoot
$src = Split-Path -Parent $deploy
$hostTree = "server"
$backup = $DaylexBackupFolder
$savedLegal = Join-Path $backup "legal.sqlite"
$savedState = Join-Path $backup "state.tgz.dpapi"
$stage = Join-Path $env:TEMP "daylex-rebuild"
$remote = "/tmp/daylex-rebuild-$PID"
# The repository root: the server is src/<name>, the reusable modules are linked beside src/ in modules/ (rfc/075,
# rfc/112).
$root = Split-Path -Parent (Split-Path -Parent $src)
if (-not (Test-Path -LiteralPath (Join-Path $root "modules/README.md") -PathType Leaf)) {
    throw "The rebuild requires the Daylex repository, with modules/ at its root beside src/."
}

function Assert-Ok([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

function Send-Tree {
    & ssh $HostName "mkdir -p -m 700 $remote"
    Assert-Ok "ssh $HostName"
    $files = @(Join-Path $stage "src.tgz")
    $token = Join-Path $stage "token.env"
    if (Test-Path $token) { $files += $token }
    & ssh $HostName "test -s /opt/daylex/legal/legal.sqlite"
    if ($LASTEXITCODE -ne 0 -and -not $FreshLegal -and (Test-Path $savedLegal)) { $files += $savedLegal }
    & ssh $HostName "sudo test -d /var/lib/private/daylex"
    $restore = Join-Path $stage "state.tgz"
    if ($LASTEXITCODE -ne 0 -and (Test-Path $savedState)) {
        Unprotect-State $savedState $restore
        $files += $restore
    }
    & scp -q @files "${HostName}:$remote/"
    Assert-Ok "upload"
    Remove-Item -LiteralPath $restore -Force -ErrorAction SilentlyContinue
}

New-Item -ItemType Directory -Force $backup | Out-Null
Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage | Out-Null
Write-Host "== package $src"
$name = Split-Path -Leaf $src
# The modules ship as the lock pins them (rfc/112): the shelf's export from the pinned commits, never what the links
# show of its working tree, and only once the links lead to that release and the modules keep the shelf's rules.
$pins = @((Get-Content -Raw -LiteralPath (Join-Path $root "modules/lock.json") | ConvertFrom-Json).PSObject.Properties.Name)
$link = Get-Item -LiteralPath (Join-Path $root "modules/$($pins[0])")
if (-not $link.Target) { throw "modules/$($pins[0]) is not a link: run python -I <shelf>/vendorable.py link ." }
$vendorable = Join-Path (Split-Path -Parent @($link.Target)[0]) "vendorable.py"
& python -I $vendorable link $root
Assert-Ok "modules link"
& python -I $vendorable check --quick @pins
Assert-Ok "modules check"
$modulesTar = Join-Path $stage "modules.tar"
# Through cmd: Windows PowerShell's redirection would rewrite the archive's bytes as text.
& cmd /c "python -I `"$vendorable`" export `"$root`" > `"$modulesTar`""
Assert-Ok "modules export"
& tar.exe -czf (Join-Path $stage "src.tgz") -C $root `
    --exclude "src/$name/.git" --exclude "src/$name/.venv" --exclude "src/$name/contract" --exclude "src/$name/tests" `
    --exclude "src/$name/evals/out" --exclude "__pycache__" --exclude ".pytest_cache" `
    --exclude ".mypy_cache" --exclude ".ruff_cache" --exclude ".context-worker" --exclude "*.egg-info" `
    "src/$name" "@$modulesTar"
Assert-Ok "tar"
if ($PackageOnly) {
    Write-Host "packaged $(Join-Path $stage 'src.tgz'); nothing sent"
    return
}
try {
    $serverJson = Join-Path $env:USERPROFILE ".daylex\server.json"
    if (Test-Path $serverJson) {
        $appToken = (Get-Content -Raw $serverJson | ConvertFrom-Json).token
        if ($appToken -and -not $appToken.StartsWith("dlx_")) {
            [IO.File]::WriteAllText((Join-Path $stage "token.env"), "API_TOKEN=$appToken`n")
        }
    }

    $stateCmd = 'if sudo test -d /var/lib/private/daylex; then sudo tar -czf - -C / ' +
        '--ignore-failed-read var/lib/private/daylex var/log/private/daylex ' +
        "opt/daylex/src/$hostTree/evals/out > $remote/state.tgz; " +
        "else rm -f $remote/state.tgz; fi"
    & ssh $HostName "mkdir -p -m 700 $remote"
    Assert-Ok "private backup directory"
    & ssh $HostName $stateCmd
    Assert-Ok "backup of the host's data"
    & ssh $HostName "test -s $remote/state.tgz"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "== backup of the host's data"
        $partial = Join-Path $stage "state.tgz"
        & scp -q "${HostName}:$remote/state.tgz" $partial
        Assert-Ok "download of the host's data"
        Protect-State $partial $savedState
        Remove-Item -LiteralPath $partial -Force
        & ssh $HostName "rm -f $remote/state.tgz"
    }

    $vars = @()
    if ($FreshLegal) { $vars += "LEGAL_FRESH=1" }
    if ($Force) { $vars += "FORCE=1" }
    $run = "cd $remote && tar -xzf src.tgz && sudo $($vars -join ' ') bash 'src/$name/deploy/bootstrap.sh' $remote"
    for ($attempt = 1; ; $attempt++) {
        Write-Host "== upload to $HostName"
        Send-Tree
        Write-Host "== bootstrap on $HostName"
        & ssh -t $HostName $run
        if ($LASTEXITCODE -eq 0) { break }
        if ($LASTEXITCODE -ne 75 -or $attempt -ge 2) { throw "bootstrap failed (exit $LASTEXITCODE)" }
        Write-Host "== reboot $HostName (NVIDIA driver installed)"
        & ssh $HostName "sudo systemctl reboot"
        Start-Sleep -Seconds 30
        do {
            Start-Sleep -Seconds 10
            & ssh -o ConnectTimeout=5 $HostName true
        } while ($LASTEXITCODE -ne 0)
    }

    Write-Host "== backup of the legal library"
    $remoteSha = ((& ssh $HostName "sha256sum /opt/daylex/legal/legal.sqlite") -split " ")[0]
    Assert-Ok "sha256sum"
    $localSha = ""
    if (Test-Path $savedLegal) { $localSha = (Get-FileHash -Algorithm SHA256 $savedLegal).Hash.ToLower() }
    if ($localSha -ne $remoteSha) {
        & scp -q "${HostName}:/opt/daylex/legal/legal.sqlite" $savedLegal
        Assert-Ok "download of legal.sqlite"
    }
    Write-Host "Daylex rebuilt on $HostName"
}
finally {
    & ssh $HostName "rm -rf $remote"
    Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
}
