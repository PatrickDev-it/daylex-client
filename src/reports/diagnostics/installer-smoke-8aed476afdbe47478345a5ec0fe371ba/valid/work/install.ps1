param([int]$AppPid, [string]$Archive, [string]$InstallDir, [string]$Exe, [string]$Work, [string]$Log, [string]$ExpectedSha256, [string]$ReadyFile)
$ErrorActionPreference = 'Stop'
# A parent PowerShell 7 can pass incompatible module paths to Windows PowerShell 5.
$env:PSModulePath = Join-Path $PSHOME 'Modules'
function Note([string]$m) { Add-Content -LiteralPath $Log -Value "$(Get-Date -Format o) installer: $m" }
$copy = @('/MIR', '/R:5', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP')
try {
  Note "waiting for the app ($AppPid) to quit"
  if ($ReadyFile) { [IO.File]::WriteAllText($ReadyFile, 'ready') }
  try { Wait-Process -Id $AppPid -Timeout 60 } catch {}
  if (Get-Process -Id $AppPid -ErrorAction SilentlyContinue) { Note 'the app did not quit: nothing changed'; exit 1 }
  if ($ExpectedSha256 -notmatch '^[0-9a-f]{64}$' -or (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $ExpectedSha256) { throw 'archive integrity check failed' }
  $Work = [IO.Path]::GetFullPath($Work).TrimEnd('\')
  $InstallDir = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
  if ($Work.Length -lt 10 -or $InstallDir.Length -lt 10 -or $Work.StartsWith($InstallDir + '\', [StringComparison]::OrdinalIgnoreCase) -or $InstallDir.StartsWith($Work + '\', [StringComparison]::OrdinalIgnoreCase) -or $Work -eq $InstallDir) { throw 'unsafe update paths' }
  $new = Join-Path $Work 'new'
  $backup = Join-Path $Work 'backup'
  foreach ($target in @($new, $backup)) {
    if (-not [IO.Path]::GetFullPath($target).StartsWith($Work + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'unsafe cleanup path' }
  }
  Remove-Item -LiteralPath $new, $backup -Recurse -Force -ErrorAction SilentlyContinue
  Expand-Archive -LiteralPath $Archive -DestinationPath $new -Force
  if (-not (Test-Path -LiteralPath (Join-Path $new $Exe))) { throw "the archive has no $Exe" }
  robocopy $InstallDir $backup @copy | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "could not back up $InstallDir (robocopy $LASTEXITCODE)" }
  robocopy $new $InstallDir @copy | Out-Null
  if ($LASTEXITCODE -ge 8) {
    $code = $LASTEXITCODE
    robocopy $backup $InstallDir @copy | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "update AND rollback failed; recover from $backup" }
    throw "could not copy the new version (robocopy $code): the previous one is back"
  }
  Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue
  Note "installed $Archive into $InstallDir"
} catch {
  Note "failed: $_"
}
Start-Process -FilePath (Join-Path $InstallDir $Exe) -WorkingDirectory $InstallDir
