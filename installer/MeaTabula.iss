#ifndef BuildDir
  #define BuildDir "..\dist\MeaTabularBP"
#endif
#ifndef BackupTool
  #define BackupTool "..\dist\installer-tools\MeaTabulaBackup.exe"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif
#ifndef AppId
  #define AppId "MeaTabula.Personal"
#endif
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={#AppId}
AppName=Mea Tabula
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Mea Tabula
DefaultGroupName=Mea Tabula
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=MeaTabula-Setup
SetupIconFile=..\bp_app\assets\mea_tabula_application_icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\MeaTabularBP.exe
#ifdef SignedBuild
SignTool=MeaTabulaSign
SignedUninstaller=yes
#endif

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Excludes: "*.sqlite*,*.db,*.db-*,*.db3,*.db3-*,*.s3db,*.s3db-*,*.csv,ubpm.json,device.json,appearance.json,.primary-database-required"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#BackupTool}"; Flags: dontcopy

[Icons]
Name: "{group}\Mea Tabula"; Filename: "{app}\MeaTabularBP.exe"
Name: "{autodesktop}\Mea Tabula"; Filename: "{app}\MeaTabularBP.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MeaTabularBP.exe"; Description: "Launch Mea Tabula"; Flags: nowait postinstall skipifsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
  ErrorFile: String;
  Lines: TArrayOfString;
begin
  Result := '';
  if FindWindowByWindowName('MeaTabularBP') <> 0 then begin
    Result := 'Close all copies of Mea Tabula before installing, then try again.';
    exit;
  end;
  ErrorFile := ExpandConstant('{tmp}\backup-error.txt');
  ExtractTemporaryFile('MeaTabulaBackup.exe');
  if not Exec(ExpandConstant('{tmp}\MeaTabulaBackup.exe'),
      '--error-file "' + ErrorFile + '"', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then begin
    Result := 'Could not start the database backup. No application files were installed.';
  end else if ExitCode <> 0 then begin
    Result := 'The database backup failed. No application files were installed.';
    if LoadStringsFromFile(ErrorFile, Lines) and (GetArrayLength(Lines) > 0) then
      Result := Result + #13#10#13#10 + Lines[0];
  end;
end;
