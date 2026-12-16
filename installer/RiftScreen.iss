; RiftScreen installer (Inno Setup 6). Built by tools\build.ps1:
;   ISCC /DAppVersion=2.0.0 /DAppURL=https://github.com/you/RiftScreen installer\RiftScreen.iss
; Input: dist\RiftScreen (PyInstaller folder with driver\files) and build\vc_redist.x64.exe.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppURL
  #define AppURL "https://github.com"
#endif
#define AppName "RiftScreen"
#define AppExe "RiftScreen.exe"
#define SrcDir "..\dist\RiftScreen"
; Chinese messages: newer Inno Setup has them; otherwise tools\build.ps1 downloads them to installer\lang
#if FileExists(CompilerPath + "Languages\ChineseSimplified.isl")
  #define ZhMessages "compiler:Languages\ChineseSimplified.isl"
#elif FileExists(SourcePath + "lang\ChineseSimplified.isl")
  #define ZhMessages "lang\ChineseSimplified.isl"
#endif

[Setup]
; never change AppId: Windows uses it to find the installed copy on upgrades
AppId={{4878FD5F-98D7-46DC-83D4-56BCC21CD17B}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=RiftScreen contributors
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename={#AppName}-{#AppVersion}-setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
VersionInfoVersion={#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
PrivilegesRequired=admin
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
#ifdef ZhMessages
Name: "zh"; MessagesFile: "{#ZhMessages}"
#endif
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
en.TaskDriver=Install the virtual display driver (needed for a second screen)
en.TaskFirewall=Allow RiftScreen in Windows Firewall (private networks)
en.Extra=Extra:
en.StatusRedist=Installing Microsoft Visual C++ Redistributable...
en.StatusDriver=Installing the virtual display driver...
en.StatusFirewall=Adding the firewall rule...
en.DriverFailed=The virtual display driver could not be installed. You can install it later with the "Driver..." button in RiftScreen.
en.AskRemoveDriver=Also remove the virtual display driver (Virtual Display Driver)?%n%nChoose No if another program uses it.
ru.TaskDriver=Установить драйвер виртуального монитора (нужен для второго экрана)
ru.TaskFirewall=Разрешить RiftScreen в брандмауэре Windows (частные сети)
ru.Extra=Дополнительно:
ru.StatusRedist=Установка Microsoft Visual C++ Redistributable...
ru.StatusDriver=Установка драйвера виртуального монитора...
ru.StatusFirewall=Добавление правила брандмауэра...
ru.DriverFailed=Не удалось установить драйвер виртуального монитора. Его можно установить позже кнопкой «Драйвер…» в RiftScreen.
ru.AskRemoveDriver=Удалить и драйвер виртуального монитора (Virtual Display Driver)?%n%nВыберите «Нет», если им пользуется другая программа.
#ifdef ZhMessages
zh.TaskDriver=安装虚拟显示器驱动（第二块屏幕需要它）
zh.TaskFirewall=在 Windows 防火墙中允许 RiftScreen（专用网络）
zh.Extra=其他：
zh.StatusRedist=正在安装 Microsoft Visual C++ Redistributable...
zh.StatusDriver=正在安装虚拟显示器驱动...
zh.StatusFirewall=正在添加防火墙规则...
zh.DriverFailed=无法安装虚拟显示器驱动。稍后可以在 RiftScreen 中点击“驱动程序…”安装。
zh.AskRemoveDriver=同时删除虚拟显示器驱动（Virtual Display Driver）吗？%n%n如果其他程序在使用它，请选择“否”。
#endif
de.TaskDriver=Treiber für den virtuellen Bildschirm installieren (für den zweiten Bildschirm nötig)
de.TaskFirewall=RiftScreen in der Windows-Firewall zulassen (private Netzwerke)
de.Extra=Zusätzlich:
de.StatusRedist=Microsoft Visual C++ Redistributable wird installiert...
de.StatusDriver=Treiber für den virtuellen Bildschirm wird installiert...
de.StatusFirewall=Firewall-Regel wird hinzugefügt...
de.DriverFailed=Der Treiber für den virtuellen Bildschirm konnte nicht installiert werden. Sie können ihn später mit der Schaltfläche „Treiber…“ in RiftScreen installieren.
de.AskRemoveDriver=Auch den Treiber für den virtuellen Bildschirm (Virtual Display Driver) entfernen?%n%nWählen Sie Nein, wenn ein anderes Programm ihn nutzt.
fr.TaskDriver=Installer le pilote d’écran virtuel (nécessaire pour un second écran)
fr.TaskFirewall=Autoriser RiftScreen dans le pare-feu Windows (réseaux privés)
fr.Extra=Options :
fr.StatusRedist=Installation de Microsoft Visual C++ Redistributable...
fr.StatusDriver=Installation du pilote d’écran virtuel...
fr.StatusFirewall=Ajout de la règle de pare-feu...
fr.DriverFailed=Le pilote d’écran virtuel n’a pas pu être installé. Vous pourrez l’installer plus tard avec le bouton « Pilote… » de RiftScreen.
fr.AskRemoveDriver=Supprimer aussi le pilote d’écran virtuel (Virtual Display Driver) ?%n%nChoisissez Non si un autre programme l’utilise.
it.TaskDriver=Installa il driver dello schermo virtuale (serve per un secondo schermo)
it.TaskFirewall=Consenti RiftScreen in Windows Firewall (reti private)
it.Extra=Altro:
it.StatusRedist=Installazione di Microsoft Visual C++ Redistributable...
it.StatusDriver=Installazione del driver dello schermo virtuale...
it.StatusFirewall=Aggiunta della regola del firewall...
it.DriverFailed=Impossibile installare il driver dello schermo virtuale. Potrai installarlo più tardi con il pulsante «Driver…» di RiftScreen.
it.AskRemoveDriver=Rimuovere anche il driver dello schermo virtuale (Virtual Display Driver)?%n%nScegli No se lo usa un altro programma.
ja.TaskDriver=仮想ディスプレイのドライバーをインストールする（セカンドスクリーンに必要）
ja.TaskFirewall=Windows ファイアウォールで RiftScreen を許可する（プライベートネットワーク）
ja.Extra=その他：
ja.StatusRedist=Microsoft Visual C++ Redistributable をインストールしています...
ja.StatusDriver=仮想ディスプレイのドライバーをインストールしています...
ja.StatusFirewall=ファイアウォールの規則を追加しています...
ja.DriverFailed=仮想ディスプレイのドライバーをインストールできませんでした。後で RiftScreen の「ドライバー…」ボタンからインストールできます。
ja.AskRemoveDriver=仮想ディスプレイのドライバー（Virtual Display Driver）も削除しますか？%n%n他のプログラムが使っている場合は「いいえ」を選んでください。
es.TaskDriver=Instalar el controlador de pantalla virtual (necesario para una segunda pantalla)
es.TaskFirewall=Permitir RiftScreen en el Firewall de Windows (redes privadas)
es.Extra=Adicional:
es.StatusRedist=Instalando Microsoft Visual C++ Redistributable...
es.StatusDriver=Instalando el controlador de pantalla virtual...
es.StatusFirewall=Añadiendo la regla del firewall...
es.DriverFailed=No se pudo instalar el controlador de pantalla virtual. Puedes instalarlo más tarde con el botón «Controlador…» de RiftScreen.
es.AskRemoveDriver=¿Eliminar también el controlador de pantalla virtual (Virtual Display Driver)?%n%nElige No si otro programa lo usa.

[Tasks]
Name: "driver"; Description: "{cm:TaskDriver}"
Name: "firewall"; Description: "{cm:TaskFirewall}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:Extra}"

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Tasks: driver

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--first-lang {language}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""RiftScreen"""; Flags: runhidden; RunOnceId: "DelFirewallRule"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\driver\files"

[Code]
function VcRedistInstalled: Boolean;
var
  Installed: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) and (Installed = 1);
end;

procedure SetStatus(const Text: String);
begin
  WizardForm.StatusLabel.Caption := Text;
  WizardForm.Refresh;
end;

function RunHidden(const FileName, Params: String): Integer;
var
  Code: Integer;
begin
  if not Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := -1;
  Result := Code;
end;

function PowerShellScript(const Args: String): String;
begin
  Result := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\driver\vdd.ps1') + '" ' + Args;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then
    Exit;
  if WizardIsTaskSelected('driver') then
  begin
    if not VcRedistInstalled then
    begin
      SetStatus(CustomMessage('StatusRedist'));
      RunHidden(ExpandConstant('{tmp}\vc_redist.x64.exe'), '/install /quiet /norestart');
    end;
    SetStatus(CustomMessage('StatusDriver'));
    Code := RunHidden('powershell.exe', PowerShellScript('install -Quiet'));
    if (Code <> 0) and not WizardSilent then
      MsgBox(CustomMessage('DriverFailed'), mbError, MB_OK);
  end;
  if WizardIsTaskSelected('firewall') then
  begin
    SetStatus(CustomMessage('StatusFirewall'));
    RunHidden(ExpandConstant('{sys}\netsh.exe'), 'advfirewall firewall delete rule name="RiftScreen"');
    RunHidden(ExpandConstant('{sys}\netsh.exe'),
      'advfirewall firewall add rule name="RiftScreen" dir=in action=allow enable=yes profile=private,domain program="' +
      ExpandConstant('{app}\{#AppExe}') + '"');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { before the files are removed: offer to remove the driver too }
  if (CurUninstallStep = usUninstall) and
     (RunHidden('powershell.exe', PowerShellScript('status')) = 0) then
  begin
    if not UninstallSilent and (MsgBox(CustomMessage('AskRemoveDriver'), mbConfirmation, MB_YESNO) = IDYES) then
      RunHidden('powershell.exe', PowerShellScript('uninstall -Quiet'));
  end;
end;
