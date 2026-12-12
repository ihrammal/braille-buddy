#define AppVersion "1.0.1"
[Setup]
AppId={{9BC3EA70-C01D-4B7C-87B5-A6AD77FAEC50}
AppName=BrailleBuddy
AppVersion={#AppVersion}
AppPublisher=Iman Rammal
AppVerName=BrailleBuddy {#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoCompany=Iman Rammal
VersionInfoDescription=BrailleBuddy Setup
VersionInfoProductName=BrailleBuddy
VersionInfoProductVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\BrailleBuddy
DefaultGroupName=BrailleBuddy
; Like TextBridge and Media Transcriber: no Start menu folder page, and the
; options page lists both shortcuts, so it is never a page with one unticked box.
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=BrailleBuddy-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\BrailleBuddy.exe
CloseApplications=yes
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
[CustomMessages]
english.Shortcuts=Shortcuts:
english.StartShortcut=Create a Start menu shortcut
arabic.Shortcuts=الاختصارات:
arabic.StartShortcut=إنشاء اختصار في قائمة ابدأ
[Tasks]
Name: "startmenuicon"; Description: "{cm:StartShortcut}"; GroupDescription: "{cm:Shortcuts}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:Shortcuts}"
[Files]
Source: "..\dist\BrailleBuddy\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\BrailleBuddy"; Filename: "{app}\BrailleBuddy.exe"; Tasks: startmenuicon
Name: "{autodesktop}\BrailleBuddy"; Filename: "{app}\BrailleBuddy.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\BrailleBuddy.exe"; Description: "{cm:LaunchProgram,BrailleBuddy}"; Flags: nowait postinstall skipifsilent
