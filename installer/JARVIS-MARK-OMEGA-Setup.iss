; Inno Setup script for J.A.R.V.I.S. MARK OMEGA
; Build the application first:  powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1
; Then compile this file with Inno Setup 6:  ISCC.exe /DMyAppVersion=1.0.4 installer\JARVIS-MARK-OMEGA-Setup.iss
; The installer is per-user (no admin prompt) and installs into %LOCALAPPDATA%\Programs so the
; in-app updater can replace the files later.

#define MyAppName "J.A.R.V.I.S. MARK OMEGA"
#ifndef MyAppVersion
  #define MyAppVersion "1.2.1"
#endif
#ifndef SourceRoot
  #define SourceRoot "..\dist\JARVIS-MARK-OMEGA"
#endif
#define MyAppExeName "JARVIS-MARK-OMEGA.exe"
#define MyAppPublisher "JARVIS MARK OMEGA"

[Setup]
AppId={{8E4B1A52-6D2C-4D8E-9E36-7C1F1B0A9D01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\JARVIS MARK OMEGA
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
VersionInfoDescription=J.A.R.V.I.S. MARK OMEGA Setup
OutputDir=Output
OutputBaseFilename=JARVIS-MARK-OMEGA-Setup
Compression=lzma2
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=6
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "startup"; Description: "Start JARVIS when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#SourceRoot}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
function JarvisRunning(): Boolean;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{cmd}'), '/C tasklist /FI "IMAGENAME eq JARVIS-MARK-OMEGA.exe" 2>nul | find /I "JARVIS-MARK-OMEGA.exe" >nul', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := (ResultCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode, I: Integer;
begin
  Result := '';
  if JarvisRunning() then
  begin
    { Ask the running JARVIS window to close first. }
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM JARVIS-MARK-OMEGA.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    for I := 1 to 16 do
    begin
      Sleep(250);
      if not JarvisRunning() then
        Break;
    end;
    if JarvisRunning() then
    begin
      { Still open: close JARVIS and its WebEngine helper processes. }
      Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM JARVIS-MARK-OMEGA.exe /T /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
      Sleep(1000);
    end;
  end;
end;
