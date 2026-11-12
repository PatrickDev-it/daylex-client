<#
Rebuilds the PaperAgent GPU host from this workstation, in one command:

    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\rebuild.ps1 [-HostName gpu] [-FreshLegal] [-Force]

On a freshly installed Ubuntu 26.04 it installs the NVIDIA driver (rebooting once), CUDA, llama.cpp,
the model, the legal library, the language bias and the services. On a running host it redoes only
what deploy/ changed, then restarts the services and runs a smoke test. Idempotent: run it again at will.

The host needs an ssh alias (~/.ssh/config) and a user with sudo. Kept on this workstation, never only
on the server:
  ..\paperagent-backup\legal.sqlite   the legal library; restored when the host has none, refreshed after
                                      every rebuild (-FreshLegal downloads and rebuilds it instead)
  %LOCALAPPDATA%\PaperAgent\backup\state.tgz.dpapi  encrypted host data; recoverable by this Windows user
  ~\.paperagent\server.json           the app's token, pushed so the app keeps working
#>
param(
    [string]$HostName = "gpu",
    [switch]$FreshLegal,
    [switch]$Force
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Security

$deploy = $PSScriptRoot
$src = Split-Path -Parent $deploy
$root = Split-Path -Parent $src
$backup = Join-Path $root "paperagent-backup"
$savedLegal = Join-Path $backup "legal.sqlite"
$legacyState = Join-Path $backup "state.tgz"
$privateBackup = Join-Path $env:LOCALAPPDATA "PaperAgent\backup"
$savedState = Join-Path $privateBackup "state.tgz.dpapi"
$stage = Join-Path $env:TEMP "paperagent-rebuild"
$remote = "/tmp/paperagent-rebuild-$PID"

function Assert-Ok([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

function Protect-State([string]$plain, [string]$encrypted) {
    $bytes = [IO.File]::ReadAllBytes($plain)
    $cipher = [Security.Cryptography.ProtectedData]::Protect(
        $bytes, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    $check = [Security.Cryptography.ProtectedData]::Unprotect(
        $cipher, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    if ([Convert]::ToBase64String($bytes) -ne [Convert]::ToBase64String($check)) {
        throw "backup encryption did not roundtrip"
    }
    $temporary = "$encrypted.part"
    try {
        [IO.File]::WriteAllBytes($temporary, $cipher)
        $written = [IO.File]::ReadAllBytes($temporary)
        $restored = [Security.Cryptography.ProtectedData]::Unprotect(
            $written, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ([Convert]::ToBase64String($bytes) -ne [Convert]::ToBase64String($restored)) {
            throw "backup file verification failed"
        }
        Move-Item -Force $temporary $encrypted
    } finally {
        Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue
    }
}

function Unprotect-State([string]$encrypted, [string]$plain) {
    $cipher = [IO.File]::ReadAllBytes($encrypted)
    $bytes = [Security.Cryptography.ProtectedData]::Unprotect(
        $cipher, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    [IO.File]::WriteAllBytes($plain, $bytes)
}

function Send-Tree {
    # /tmp is a tmpfs on the host: everything goes up again after a reboot.
    & ssh $HostName "mkdir -p -m 700 $remote"
    Assert-Ok "ssh $HostName"
    $files = @(Join-Path $stage "src.tgz")
    $token = Join-Path $stage "token.env"
    if (Test-Path $token) { $files += $token }
    & ssh $HostName "test -s /opt/paperagent/legal/legal.sqlite"
    if ($LASTEXITCODE -ne 0 -and -not $FreshLegal -and (Test-Path $savedLegal)) { $files += $savedLegal }
    & ssh $HostName "sudo test -d /var/lib/private/paperagent"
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
New-Item -ItemType Directory -Force $privateBackup | Out-Null
if (Test-Path $legacyState) {
    if (Test-Path $savedState) {
        $original = [IO.File]::ReadAllBytes($legacyState)
        $restored = [Security.Cryptography.ProtectedData]::Unprotect(
            [IO.File]::ReadAllBytes($savedState), $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ([Convert]::ToBase64String($original) -ne [Convert]::ToBase64String($restored)) {
            throw "plaintext and encrypted state backups differ; resolve before rebuilding"
        }
    } else {
        Protect-State $legacyState $savedState
    }
    Remove-Item -LiteralPath $legacyState -Force
}
Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage | Out-Null
try {
    Write-Host "== package $src"
    & tar.exe -czf (Join-Path $stage "src.tgz") -C $root `
        --exclude "paper_agent_server/contract" --exclude "paper_agent_server/tests" `
        --exclude "paper_agent_server/evals/out" --exclude "__pycache__" --exclude ".pytest_cache" `
        --exclude ".mypy_cache" --exclude ".ruff_cache" --exclude ".context-worker" paper_agent_server
    Assert-Ok "tar"

    $serverJson = Join-Path $env:USERPROFILE ".paperagent\server.json"
    if (Test-Path $serverJson) {
        $appToken = (Get-Content -Raw $serverJson | ConvertFrom-Json).token
        # A lawyer's access key (dlx_..., entered in the app) is not the host's token: never pushed as it.
        if ($appToken -and -not $appToken.StartsWith("dlx_")) {
            [IO.File]::WriteAllText((Join-Path $stage "token.env"), "API_TOKEN=$appToken`n")
        }
    }

    # The host's data before anything changes: case files, run log, eval reports.
    # Written through the redirect, by this user: root cannot reopen a file of another user in the sticky /tmp.
    $stateCmd = 'if sudo test -d /var/lib/private/paperagent; then sudo tar -czf - -C / ' +
        '--ignore-failed-read var/lib/private/paperagent var/log/private/paperagent ' +
        "opt/paperagent/src/paper_agent_server/evals/out > $remote/state.tgz; " +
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
    $run = "cd $remote && tar -xzf src.tgz && sudo $($vars -join ' ') bash paper_agent_server/deploy/bootstrap.sh $remote"
    for ($attempt = 1; ; $attempt++) {
        Write-Host "== upload to $HostName"
        Send-Tree
        Write-Host "== bootstrap on $HostName"
        & ssh -t $HostName $run
        if ($LASTEXITCODE -eq 0) { break }
        # 75: bootstrap.sh installed the NVIDIA driver and asks for a reboot.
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
    $remoteSha = ((& ssh $HostName "sha256sum /opt/paperagent/legal/legal.sqlite") -split " ")[0]
    Assert-Ok "sha256sum"
    $localSha = ""
    if (Test-Path $savedLegal) { $localSha = (Get-FileHash -Algorithm SHA256 $savedLegal).Hash.ToLower() }
    if ($localSha -ne $remoteSha) {
        & scp -q "${HostName}:/opt/paperagent/legal/legal.sqlite" $savedLegal
        Assert-Ok "download of legal.sqlite"
    }
    Write-Host "PaperAgent rebuilt on $HostName"
}
finally {
    # The upload holds the token: it never stays behind, here or there.
    & ssh $HostName "rm -rf $remote"
    Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
}
