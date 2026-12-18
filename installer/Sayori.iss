#define AppName "Sayori Launcher"
#define Project "https://github.com/sayori-corp/sayori-launcher"

[Setup]
AppId={{ABE95D18-08BE-4E36-B7D6-419B8E3AEA06}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=sayori-corp
AppPublisherURL={#Project}
AppSupportURL={#Project}/issues
AppUpdatesURL={#Project}/releases
AppMutex=Local\SayoriLauncher
SetupMutex=Local\SayoriLauncherSetup
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription={#AppName} Setup
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}.0
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableDirPage=no
DisableProgramGroupPage=yes
AllowNoIcons=yes
DisableWelcomePage=no
DisableReadyPage=yes
UninstallDisplayIcon={app}\Sayori.exe
UninstallDisplayName={#AppName}
OutputDir=..
OutputBaseFilename=Sayori-Setup
Compression=lzma2/fast
SetupIconFile=..\assets\sayori.ico
WizardStyle=modern dark hidebevels
WizardBackColor=#211F2D
WizardImageFile=..\build\wizard.png
WizardSmallImageFile=..\assets\flower.png
WizardSmallImageBackColor=#211F2D
ShowLanguageDialog=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
ru.WelcomeLabel1=Установка {#AppName}
ru.WelcomeLabel2=Версия {#AppVersion} для Windows x64%n%nМастер установит Sayori и при необходимости загрузит WebView2 и Java 21 через интернет.%n%nВаши сборки, миры и настройки сохранятся при обновлении.
en.WelcomeLabel1=Install {#AppName}
en.WelcomeLabel2=Version {#AppVersion} for Windows x64%n%nSetup will install Sayori and download WebView2 and Java 21 if needed. An internet connection may be required.%n%nUpdating Sayori keeps your instances, worlds and preferences.

[CustomMessages]
ru.JavaTitle=Подготовка Java 21
ru.JavaText=Проверка и загрузка Java для Minecraft 1.21.4. Это может занять несколько минут.
ru.JavaError=Не удалось подготовить Java 21. Проверьте подключение к интернету и свободное место на диске, затем повторите установку.
en.JavaTitle=Preparing Java 21
en.JavaText=Checking and downloading Java for Minecraft 1.21.4. This may take a few minutes.
en.JavaError=Could not prepare Java 21. Check your internet connection and free disk space, then retry setup.
ru.WebViewTitle=Подготовка Microsoft Edge WebView2
ru.WebViewDownload=Загрузка установщика с сайта Microsoft…
ru.WebViewInstall=Установка среды выполнения…
ru.WebViewError=Не удалось установить WebView2. Установите среду с сайта Microsoft и повторите попытку:
en.WebViewTitle=Preparing Microsoft Edge WebView2
en.WebViewDownload=Downloading the installer from Microsoft…
en.WebViewInstall=Installing the runtime…
en.WebViewError=WebView2 setup failed. Install the runtime from Microsoft and try again:

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\Sayori.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\NOTICE"; DestDir: "{app}"; DestName: "NOTICE.txt"; Flags: ignoreversion
Source: "..\build\licenses.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\Sayori.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Sayori.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Sayori.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Sayori.exe"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent; Check: RestartAfterUpdate

[Code]
const
  WebViewKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebViewURL = 'https://msedge.sf.dl.delivery.mp.microsoft.com/filestreamingservice/files/6bc1cc9e-830a-4e02-b84e-12837808139d/MicrosoftEdgeWebview2Setup.exe';
  WebViewSHA256 = 'aa0d34bc63ae42c4f6164c2ee6ecfdf573004a2d073234ef23394a8d8ada2577';

function SetProcessVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function RestartAfterUpdate(): Boolean;
begin
  Result := ExpandConstant('{param:SAYORIUPDATE|0}') = '1';
end;

function HasWebView(Root: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, WebViewKey, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

function PrepareWebView(): String;
var
  Progress: TOutputProgressWizardPage;
  ExitCode: Integer;
begin
  Result := '';
  if HasWebView(HKLM32) or HasWebView(HKCU) then
    Exit;
  Progress := CreateOutputProgressPage(CustomMessage('WebViewTitle'), '');
  Progress.SetText(CustomMessage('WebViewDownload'), '');
  Progress.Show;
  try
    try
      DownloadTemporaryFile(WebViewURL, 'WebView2Setup.exe', WebViewSHA256, nil);
      Progress.SetText(CustomMessage('WebViewInstall'), '');
      Progress.SetProgress(1, 2);
      if Exec(ExpandConstant('{tmp}\WebView2Setup.exe'), '/silent /install', '',
              SW_HIDE, ewWaitUntilTerminated, ExitCode) and
         (HasWebView(HKLM32) or HasWebView(HKCU)) then
        Exit;
      Log(Format('WebView2 setup returned %d', [ExitCode]));
    except
      Log(GetExceptionMessage);
    end;
    Result := CustomMessage('WebViewError') + #13#10 + 'https://go.microsoft.com/fwlink/p/?LinkId=2124703';
  finally
    Progress.Hide;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Progress: TOutputProgressWizardPage;
  ExitCode: Integer;
begin
  { Older launchers pass their temporary PyInstaller directory to Setup.
    Both the Java helper and the restarted launcher must unpack independently. }
  if not SetProcessVariable('PYINSTALLER_RESET_ENVIRONMENT', '1') then
  begin
    Result := SysErrorMessage(DLLGetLastError);
    Exit;
  end;
  Result := PrepareWebView();
  if Result <> '' then Exit;
  Progress := CreateOutputProgressPage(CustomMessage('JavaTitle'), '');
  Progress.SetText(CustomMessage('JavaText'), '');
  Progress.Show;
  try
    try
      ExtractTemporaryFile('Sayori.exe');
      if Exec(ExpandConstant('{tmp}\Sayori.exe'), '--prepare-java', ExpandConstant('{tmp}'),
              SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0) then
      begin
        Log('Java 21 ready');
        Exit;
      end;
      Log(Format('Java preparation returned %d', [ExitCode]));
    except
      Log(GetExceptionMessage);
    end;
    Result := CustomMessage('JavaError');
  finally
    Progress.Hide;
  end;
end;
