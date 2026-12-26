#ifndef BuildDir
  #define BuildDir AddBackslash(SourcePath) + "..\dist\MeaTabularBP"
#endif
#ifndef BackupTool
  #define BackupTool "..\dist\installer-tools\MeaTabulaBackup.exe"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif
#ifndef AppId
  #define AppId "MeaTabula.Personal.Beta"
#endif
#ifdef AppVersion
  #error AppVersion is read from the application build and must not be overridden.
#endif
#define VersionFile FileOpen(AddBackslash(BuildDir) + "_internal\bp_app\assets\app_version.txt")
#if !VersionFile
  #error The application build is missing its version file. Rebuild the application first.
#endif
#define AppVersion Trim(FileRead(VersionFile))
#call FileClose(VersionFile)
#if AppVersion == ""
  #error The application build version file is empty.
#endif

[Setup]
AppId={#AppId}
AppName=Mea Tabula Beta
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Mea Tabula Beta
DefaultGroupName=Mea Tabula Beta
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=MeaTabula-Beta-Setup-{#AppVersion}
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
Name: "{group}\Mea Tabula Beta"; Filename: "{app}\MeaTabularBP.exe"
Name: "{autodesktop}\Mea Tabula Beta"; Filename: "{app}\MeaTabularBP.exe"; Tasks: desktopicon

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
