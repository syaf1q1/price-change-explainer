; Inno Setup script: packs dist\PriceChangeExplainer into one installer.
; Build (after PyInstaller):  iscc /DAppVersion=1.0.0 installer\setup.iss
; Output: dist\PriceChangeExplainer-Setup-<version>.exe
; Installs per user (no admin needed). User data stays in %APPDATA%\PriceChangeExplainer.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{5C8E2F4B-7A1D-4E3B-9C55-2B7F7E0A6D11}
AppName=Price Change Explainer
AppVersion={#AppVersion}
AppPublisher=Price Change Explainer (capstone project)
DefaultDirName={localappdata}\Programs\PriceChangeExplainer
DefaultGroupName=Price Change Explainer
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PriceChangeExplainer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
UninstallDisplayName=Price Change Explainer

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"
Name: "{group}\Uninstall Price Change Explainer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PriceChangeExplainer.exe"; Description: "Start Price Change Explainer now"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\PriceChangeExplainer');
    { A silent uninstall (scripts, IT tools, updates) never deletes the user's data. }
    if DirExists(DataDir) and not UninstallSilent() then
      if SuppressibleMsgBox('Also remove my data (settings with the AI key, logs and exported files) in ' + DataDir + '?',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
