$ErrorActionPreference = 'Stop'
$siteRoot = $PSScriptRoot
$testRoot = Join-Path $siteRoot 'build/installer-smoke'
$registryKey = 'HKCU:/Software/Microsoft/Windows/CurrentVersion/Uninstall/DaylexDesktop_is1'
if ((Test-Path $testRoot) -or (Test-Path $registryKey)) { throw 'Existing install/test state: refusing to overwrite' }
$release = Get-Content (Join-Path $siteRoot 'build/public/release.json') -Raw | ConvertFrom-Json
$setup = Join-Path $siteRoot ('build/public/' + $release.windows.url)
$log = Join-Path $siteRoot 'build/install-smoke.log'
$install = Start-Process -FilePath $setup -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOICONS',('/DIR="'+$testRoot+'"'),('/LOG="'+$log+'"')) -WindowStyle Hidden -Wait -PassThru
if ($install.ExitCode -ne 0) { throw "Setup exit $($install.ExitCode)" }
$payload = (Resolve-Path (Join-Path $siteRoot 'build/payload')).Path
$count = 0
Get-ChildItem -LiteralPath $payload -Recurse -File | ForEach-Object {
    $relative = [IO.Path]::GetRelativePath($payload, $_.FullName)
    $installed = Join-Path $testRoot ('app/' + $relative)
    if (!(Test-Path -LiteralPath $installed)) { throw "Missing $relative" }
    if ((Get-FileHash -LiteralPath $_.FullName).Hash -ne (Get-FileHash -LiteralPath $installed).Hash) { throw "Mismatch $relative" }
    $count++
}
$uninstaller = Join-Path $testRoot 'unins000.exe'
if (!(Test-Path $uninstaller)) { throw 'Uninstaller missing' }
$uninstallerHash = (Get-FileHash $uninstaller).Hash
# The existing updater mirrors only the executable directory. Setup metadata must survive.
Set-Content (Join-Path $testRoot 'app/obsolete-update-fixture.txt') 'obsolete'
robocopy $payload (Join-Path $testRoot 'app') /MIR /R:0 /W:0 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw 'Update mirror failed' }
if ((Test-Path (Join-Path $testRoot 'app/obsolete-update-fixture.txt')) -or ((Get-FileHash $uninstaller).Hash -ne $uninstallerHash)) { throw 'Update topology failed' }
$uninstall = Start-Process -FilePath $uninstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -WindowStyle Hidden -Wait -PassThru
if ($uninstall.ExitCode -ne 0) { throw "Uninstall exit $($uninstall.ExitCode)" }
Start-Sleep -Seconds 3
if ((Test-Path (Join-Path $testRoot 'app')) -or (Test-Path $registryKey)) { throw 'Uninstall left app or registry entry' }
@{result='PASS'; filesVerified=$count; installerExit=$install.ExitCode; uninstallExit=$uninstall.ExitCode; updatePreservesUninstaller=$true; cleanMachineTest=$false} | ConvertTo-Json | Tee-Object (Join-Path $siteRoot 'build/installer-verification.json')
