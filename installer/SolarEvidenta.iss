; Inno Setup — face SolarEvidenta-Setup-<versiune>.exe din dist\SolarEvidenta
; Rulează:  iscc /DAppVersion=0.1.0 installer\SolarEvidenta.iss

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6E0B5E52-6A1D-4E8B-9F0B-5C1A6B7D2E31}
AppName=Evidență Panouri Solare
AppVersion={#AppVersion}
AppPublisher=Mihail Crivoi
DefaultDirName={localappdata}\Programs\SolarEvidenta
DefaultGroupName=Evidență Panouri Solare
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=SolarEvidenta-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\SolarEvidenta.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; la actualizare: închide aplicația dacă e deschisă (Restart Manager)
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Scurtătură pe Desktop"; Flags: checkedonce

[Files]
Source: "..\dist\SolarEvidenta\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Evidență Panouri Solare"; Filename: "{app}\SolarEvidenta.exe"
Name: "{userdesktop}\Evidență Panouri Solare"; Filename: "{app}\SolarEvidenta.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SolarEvidenta.exe"; Description: "Pornește aplicația"; Flags: nowait postinstall skipifsilent
; actualizare automată (installer pornit din aplicație cu /SILENT): repornește aplicația
Filename: "{app}\SolarEvidenta.exe"; Flags: nowait; Check: WizardSilent

; Datele (%APPDATA%\SolarEvidenta\date.db) NU se șterg la dezinstalare.
