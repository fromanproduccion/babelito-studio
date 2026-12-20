; Instalador de Babelito Studio para Windows (incluye complemento VLC en tiempo real)
#define MyAppName "Babelito Studio"
#define MyAppVersion "1.3.2"
#define MyAppPublisher "fromanproduccion"
#define MyAppExeName "Babelito Studio.exe"

[Setup]
AppId={{C94B72D1-4D83-4B08-A1E7-4A2C9F0B8102}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\BabelitoStudio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BabelitoStudio-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "..\dist\Babelito Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vlc_extension\babelito_studio.lua"; DestDir: "{userappdata}\vlc\lua\extensions"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir Babelito Studio ahora"; Flags: nowait postinstall skipifsilent
