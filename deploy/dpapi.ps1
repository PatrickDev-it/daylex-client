<#
The host's data kept on this workstation, protected with Windows DPAPI (rfc/006): readable only by this Windows user,
never as a plain file. Dot-sourced by rebuild.ps1 (the data it saves before a rebuild) and by daylex.ps1 (backup):
where that data lives, and the two functions that protect and unprotect a file.
#>
Add-Type -AssemblyName System.Security

function Get-RepositoryRoot {
    # The repository holding this script, from its main checkout or from a worktree alike: found by git, never by
    # counting folders up from here, which changes with every move.
    $gitDir = git -C $PSScriptRoot rev-parse --path-format=absolute --git-common-dir
    if ($LASTEXITCODE -ne 0 -or -not $gitDir) { throw "$PSScriptRoot is not in a git repository" }
    return Split-Path -Parent ([IO.Path]::GetFullPath($gitDir))
}

# paperagent-backup at the repository's root: the legal library (public text) and the protected archives. The plain
# copy of an archive is only ever a temporary file in the private folder, which is the user's own.
$PaperAgentBackupFolder = Join-Path (Get-RepositoryRoot) "paperagent-backup"
$PaperAgentPrivateFolder = Join-Path $env:LOCALAPPDATA "PaperAgent\backup"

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
