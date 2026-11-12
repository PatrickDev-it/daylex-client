<#
Turns Daylex on or off on the shared GPU host from this workstation, touching nothing else there, and gives the
lawyers their access keys:

    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 on|off|status [-HostName gpu] [-Force]
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key add "Studio Rossi"
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key list
    powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key revoke "Studio Rossi"

on      Daylex has priority: every other GPU process is ended and the other GPU queues' workers are
        paused (priority.env) until Daylex is turned off; then the model and the API start.
off     stops them and resumes the paused workers. Refused while runs or evals are in progress,
        unless -Force.
status  services, active runs, GPU memory, other GPU processes, paused workers, the public address.
key     add prints the new key once (send it to the lawyer, who pastes it in the app's Settings); a holder
        keeps their conversations when revoked and given a new key under the same name.
The services do not start at boot. The host side is deploy/daylex.sh (/opt/paperagent/bin/daylex).
#>
param(
    [Parameter(Mandatory, Position = 0)][ValidateSet("on", "off", "status", "key")][string]$Action,
    [Parameter(Position = 1)][ValidateSet("add", "list", "revoke")][string]$KeyAction,
    [Parameter(Position = 2)][string]$Name,
    [string]$HostName = "gpu",
    [switch]$Force
)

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
