; Inno Setup script for J.A.R.V.I.S. MARK OMEGA
; Build the application first:  powershell -ExecutionPolicy Bypass -File installer\build_exe.ps1
; Then compile this file with Inno Setup 6:  ISCC.exe /DMyAppVersion=1.0.4 installer\JARVIS-MARK-OMEGA-Setup.iss
; The installer is per-user (no admin prompt) and installs into %LOCALAPPDATA%\Programs so the
; in-app updater can replace the files later.

#define MyAppName "J.A.R.V.I.S. MARK OMEGA"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.4"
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
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#MyAppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "startup"; Description: "Start JARVIS when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\JARVIS-MARK-OMEGA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
