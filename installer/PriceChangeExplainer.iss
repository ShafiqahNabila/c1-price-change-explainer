; Inno Setup script: builds PriceChangeExplainer-Setup-<version>.exe from the PyInstaller folder.
; Build:  iscc /DAppVersion=1.0.0 installer\PriceChangeExplainer.iss
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B0C7E2A-5C1E-4C8E-9B9F-2E4A3F0C1D55}
AppName=Price Change Explainer
AppVersion={#AppVersion}
AppPublisher=Price Change Explainer (capstone project)
DefaultDirName={autopf}\PriceChangeExplainer
DefaultGroupName=Price Change Explainer
OutputDir=Output
OutputBaseFilename=PriceChangeExplainer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\LICENSE
UninstallDisplayName=Price Change Explainer
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"
Name: "{group}\Uninstall Price Change Explainer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PriceChangeExplainer.exe"; Description: "Start Price Change Explainer now"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\PriceChangeExplainer');
    if DirExists(DataDir) then
      if MsgBox('Also remove my data (settings, saved key and AI run log)?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
