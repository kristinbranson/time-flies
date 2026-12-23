; Inno Setup script for the Windows installer. build_windows.py runs it and defines AppFolder, IconFile and AppVersion.

[Setup]
; identifies the clock to later versions of the installer, so it must not change
AppId={{7C0E5B0A-52F1-4C53-9B0B-3D6A0F1E8C27}
AppName=Time flies
AppVersion={#AppVersion}
AppPublisher=Kristin Branson
AppPublisherURL=https://github.com/kristinbranson/time-flies
; installs for the current user only, which needs no administrator
PrivilegesRequired=lowest
DefaultDirName={autopf}\Time flies
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\flyclock.exe
OutputBaseFilename=flyclock-windows-x86_64-setup
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: desktopicon; Description: "Add a shortcut to the desktop"; Flags: unchecked
Name: startup; Description: "Start the clock when I sign in"; Flags: unchecked

[InstallDelete]
; files of an earlier version that this one may not have
Type: filesandordirs; Name: "{app}\_internal"
; shortcuts of version 1.0, which was called Fly clock
Type: files; Name: "{autoprograms}\Fly clock.lnk"
Type: files; Name: "{autodesktop}\Fly clock.lnk"
Type: files; Name: "{userstartup}\Fly clock.lnk"

[Files]
Source: "{#AppFolder}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
; AppUserModelID is the same as WINDOWS_APP_ID in app.py, so that a pinned clock and its window share a taskbar button
Name: "{autoprograms}\Time flies"; Filename: "{app}\flyclock.exe"; AppUserModelID: "KristinBranson.FlyClock"
Name: "{autodesktop}\Time flies"; Filename: "{app}\flyclock.exe"; AppUserModelID: "KristinBranson.FlyClock"; Tasks: desktopicon
Name: "{userstartup}\Time flies"; Filename: "{app}\flyclock.exe"; AppUserModelID: "KristinBranson.FlyClock"; Tasks: startup

[Run]
Filename: "{app}\flyclock.exe"; Description: "Start the clock"; Flags: nowait postinstall skipifsilent
