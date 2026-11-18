<#
Turns Daylex on or off on the shared GPU host from this workstation, touching nothing else there, and gives the
lawyers their access keys:

    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 on|off|status [-HostName gpu] [-Force]
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key add "Studio Rossi"
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key list
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key revoke "Studio Rossi"
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 backup [-DryRun]

on      Daylex has priority: every other GPU process is ended and the other GPU queues' workers are
        paused (priority.env) until Daylex is turned off; then the model and the API start.
off     stops them and resumes the paused workers. Refused while runs or evals are in progress,
        unless -Force.
status  services, active runs, GPU memory, other GPU processes, paused workers, the public address.
key     add prints the new key once (send it to the lawyer, who pastes it in the app's Settings); a holder
        keeps their conversations when revoked and given a new key under the same name.
backup  downloads the host's newest backup archive (deploy/backup.sh, made every day) into paperagent-backup\ next to
        the repository, checked against the host's sha256 and protected with Windows DPAPI like the data rebuild.ps1
        saves (rfc/006): NAME.tar.gz.dpapi, readable only by this Windows user; Unprotect-State (dpapi.ps1) gives the
        .tar.gz back. An archive already there is never replaced. -DryRun only names the newest archive on the host.
The services do not start at boot. The host side is deploy/daylex.sh (/opt/paperagent/bin/daylex).
#>
param(
    [Parameter(Mandatory, Position = 0)][ValidateSet("on", "off", "status", "key", "backup")][string]$Action,
    [Parameter(Position = 1)][ValidateSet("add", "list", "revoke")][string]$KeyAction,
    [Parameter(Position = 2)][string]$Name,
    [string]$HostName = "gpu",
    [switch]$Force,
    [switch]$DryRun
)

if ($Action -eq "backup") {
    $ErrorActionPreference = "Stop"
    . (Join-Path $PSScriptRoot "dpapi.ps1")
    $lines = & ssh $HostName "sudo /opt/paperagent/bin/daylex backup latest"
    if ($LASTEXITCODE -ne 0) { throw "no backup archive on $HostName (ssh exit $LASTEXITCODE)" }
    $latest = @{}
    foreach ($line in $lines) { $key, $value = $line -split " ", 2; $latest[$key] = $value }
    $name = $latest["archive"]
    if ($name -notmatch '^paperagent-\d{8}T\d{6}Z\.tar\.gz$') { throw "the host named no archive" }
    Write-Host "newest archive on ${HostName}: $name, $($latest['archiveBytes']) bytes, sha256 $($latest['sha256'])"
    if ($DryRun) { exit 0 }
    $target = Join-Path $PaperAgentBackupFolder "$name.dpapi"
    if (Test-Path -LiteralPath $target) { Write-Host "already here: $target"; exit 0 }
    New-Item -ItemType Directory -Force $PaperAgentBackupFolder, $PaperAgentPrivateFolder | Out-Null
    $plain = Join-Path $PaperAgentPrivateFolder "$name.part"
    try {
        # The bytes exactly as ssh writes them: a PowerShell pipeline would take them for text.
        $start = New-Object Diagnostics.ProcessStartInfo "ssh", "$HostName `"sudo /opt/paperagent/bin/daylex backup stream $name`""
        $start.UseShellExecute = $false
        $start.RedirectStandardOutput = $true
        $process = [Diagnostics.Process]::Start($start)
        $file = [IO.File]::Create($plain)
        try { $process.StandardOutput.BaseStream.CopyTo($file) } finally { $file.Dispose() }
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw "download failed (ssh exit $($process.ExitCode))" }
        $sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $plain).Hash.ToLower()
        if ($sha -ne $latest["sha256"]) { throw "the download does not match the host's sha256 ($sha)" }
        Protect-State $plain $target
        Write-Host "saved $target"
    } finally {
        Remove-Item -LiteralPath $plain -Force -ErrorAction SilentlyContinue
    }
    exit 0
}

$command = "sudo /opt/paperagent/bin/daylex $Action"
if ($Action -eq "key") {
    if (-not $KeyAction) { throw "key: add NAME, list or revoke NAME" }
    $command += " $KeyAction"
    # One argument on the host, whatever the name holds.
    if ($Name) { $command += " '" + $Name.Replace("'", "'\''") + "'" }
}
if ($Force) { $command += " --force" }
& ssh $HostName $command
exit $LASTEXITCODE
