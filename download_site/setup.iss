#include "build\release.iss"
#ifndef TestBuild
  #define ProductId "DaylexDesktop"
  #define ProductName "Daylex"
#else
  #define ProductId "DaylexInstallerVerification"
  #define ProductName "Daylex Installer Verification"
#endif
[Setup]
AppId={#ProductId}
AppName={#ProductName}
AppVersion={#ReleaseVersion}
AppVerName=Daylex {#ReleaseVersion} (build {#ReleaseBuild})
AppPublisher=Daylex
AppPublisherURL=https://daylex.it
DefaultDirName={localappdata}\Programs\{#ProductName}
DefaultGroupName={#ProductName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=build\public\downloads
OutputBaseFilename={#SetupFilename}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableWelcomePage=no
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\app\paper_agent.exe
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
InfoBeforeFile=installer-info.txt
[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Crea un collegamento sul desktop"; Flags: unchecked
[Files]
Source: "build\payload\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "tools\vc_redist.x64.exe"; Flags: dontcopy
[Icons]
Name: "{userprograms}\{#ProductName}"; Filename: "{app}\app\paper_agent.exe"; WorkingDir: "{app}\app"
Name: "{userdesktop}\{#ProductName}"; Filename: "{app}\app\paper_agent.exe"; WorkingDir: "{app}\app"; Tasks: desktopicon
[Run]
Filename: "{app}\app\paper_agent.exe"; Description: "Apri Daylex"; Flags: nowait postinstall skipifsilent
[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
[Code]
function RuntimeReady(): Boolean;
var Installed, Major, Minor, Build: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed)
    and (Installed = 1)
    and RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Major', Major)
    and RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Minor', Minor)
    and RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Bld', Build)
    and ((Major > {#RuntimeMajor}) or ((Major = {#RuntimeMajor}) and
      ((Minor > {#RuntimeMinor}) or ((Minor = {#RuntimeMinor}) and (Build >= {#RuntimeBuild})))));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var ExitCode: Integer;
begin
  Result := '';
  if RuntimeReady() then exit;
  ExtractTemporaryFile('vc_redist.x64.exe');
  if not ShellExec('runas', ExpandConstant('{tmp}\vc_redist.x64.exe'), '/install /passive /norestart', '', SW_SHOW, ewWaitUntilTerminated, ExitCode) then
    Result := 'Per installare Daylex, autorizza il componente Microsoft Visual C++ richiesto. Nessun file Daylex è stato installato.'
  else if ExitCode = 3010 then
    NeedsRestart := True
  else if (ExitCode <> 0) or not RuntimeReady() then
    Result := 'Installazione del componente Microsoft Visual C++ non completata. Riprova prima di installare Daylex.';
end;
