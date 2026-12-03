; Installateur Inno Setup de Transcript V13 (à compiler par scripts\build_v13.ps1 -Installateur).
; Prérequis : https://jrsoftware.org/isinfo.php (iscc dans le PATH).

#define AppName "Transcript"
; Version fournie par scripts\build_v13.ps1 (/DAppVersion=…), lue dans pyproject.toml.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppPublisher "Patrick"
#define AppExe "Transcript.exe"

[Setup]
AppId={{6F2B7C1E-5A4D-4E7B-9C3A-1D2E3F4A5B6C}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=Transcript-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
DiskSpanning=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
LicenseFile=..\packaging\CLUF.txt
UninstallDisplayIcon={app}\{#AppExe}

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Transcript\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Licences et mentions"; Filename: "{app}\THIRD_PARTY_NOTICES.md"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
