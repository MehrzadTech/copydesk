; Inno Setup script for CopyDesk (https://jrsoftware.org/isinfo.php)
; 1. Build the app first:  pyinstaller installer\copydesk.spec --noconfirm
; 2. Compile this file in Inno Setup 6 (or: iscc installer\copydesk.iss)
; Silent install for AnyDesk sessions:  CopyDesk-Setup-0.1.0.exe /VERYSILENT /NORESTART

#define AppName "CopyDesk"
#define AppVersion "0.3.0"
#define Publisher "Mehrzad Technologies"

[Setup]
AppId={{6C4E2B7A-3D1F-4B8C-9A55-0D2C6E9F1A21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#Publisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\dist
OutputBaseFilename=CopyDesk-Setup-{#AppVersion}
SetupIconFile=..\assets\icons\copydesk.ico
UninstallDisplayIcon={app}\CopyDesk.exe
Compression=lzma2/ultra
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=admin
WizardStyle=modern
LicenseFile=..\LICENSES.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\CopyDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\CopyDesk.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\CopyDesk.exe"; Tasks: desktopicon

[Run]
; Let phones on the shop Wi-Fi reach the capture page (private networks only).
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""CopyDesk phone capture"" dir=in action=allow program=""{app}\CopyDesk.exe"" profile=private,public remoteip=localsubnet enable=yes"; Flags: runhidden
Filename: "{app}\CopyDesk.exe"; Description: "Start CopyDesk"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""CopyDesk phone capture"""; Flags: runhidden; RunOnceId: "fw"

; Shop data in %LOCALAPPDATA%\CopyDesk (ledger, backups, licence) is kept on uninstall on purpose.
