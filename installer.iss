; ============================================================
;  帮帮农智慧农业平台 安装包构建脚本
;  用法：C:\InnoSetup\ISCC.exe installer.iss
; ============================================================

#define MyAppName "帮帮农智慧农业平台"
#define MyAppVersion "1.0.4"
#define MyAppPublisher "帮帮农智慧农业平台"
#define MyAppDesc "作物生长状态与病虫害智能诊断系统"

[Setup]
AppId={{8F3A2B14-1C9D-4E6A-9F21-5B7C3D8E4A60}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppComments={#MyAppDesc}
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} 安装程序

; 装到 C:\AgriSmartPlatform：数据库需要可写的 data 目录，
; 放在 Program Files 下会被 UAC 拦住，导致数据库起不来。
DefaultDirName={sd}\AgriSmartPlatform
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes

; 需要管理员权限：要在系统盘根目录创建目录并给 data/logs 授权
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

OutputDir=installer
OutputBaseFilename=AgriSmartPlatform-Setup-{#MyAppVersion}
SetupIconFile=dist_build\favicon.ico
UninstallDisplayIcon={app}\favicon.ico
UninstallDisplayName={#MyAppName}

; 本次安装内容约 750MB，启用固实压缩可压到 300MB 左右
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=no

[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："
Name: "autostart"; Description: "开机自动启动服务（后台静默，不弹窗）"; GroupDescription: "附加任务："

[Files]
; 整个运行目录一次性铺开：运行时 + 应用 + 预置数据库
Source: "dist_build\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; 允许普通用户读写数据与日志（管理员安装、普通账号使用时不会被拦）
Name: "{app}\data"; Permissions: users-modify
Name: "{app}\logs"; Permissions: users-modify
; 数据库文件不随卸载删除，避免误删业务数据
Name: "{app}\data\mysql"; Permissions: users-modify; Flags: uninsneveruninstall

[Icons]
Name: "{autodesktop}\启动智慧农业平台"; Filename: "{app}\启动智慧农业平台.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autodesktop}\停止智慧农业平台"; Filename: "{app}\停止智慧农业平台.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"; Tasks: desktopicon
; 手机 App 安装包：桌面上给个直达入口，拷到手机就能装
Name: "{autodesktop}\手机 App 安装包（安卓）"; Filename: "{app}\mobile"; Tasks: desktopicon
Name: "{group}\启动智慧农业平台（桌面控制台）"; Filename: "{app}\启动智慧农业平台.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"
Name: "{group}\停止智慧农业平台"; Filename: "{app}\停止智慧农业平台.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"
Name: "{group}\命令行启动（备用）"; Filename: "{app}\命令行启动-备用.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"
Name: "{group}\公网分享（临时链接）"; Filename: "{app}\公网分享-临时链接.bat"; IconFilename: "{app}\favicon.ico"; WorkingDir: "{app}"
Name: "{group}\使用说明"; Filename: "{app}\docs\使用说明.txt"
Name: "{group}\手机 App 安装包（安卓）"; Filename: "{app}\mobile"
Name: "{group}\手机 App 安装说明"; Filename: "{app}\mobile\装到手机.txt"
Name: "{group}\运行日志目录"; Filename: "{app}\logs"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\启动智慧农业平台.bat"; Description: "立即启动系统（打开桌面应用窗口，约 30 秒进入登录界面）"; Flags: postinstall nowait shellexec

[UninstallRun]
; 卸载前先按序停掉三个服务，否则 java.exe / mysqld.exe 会锁住文件导致卸载失败
Filename: "{app}\停止智慧农业平台.bat"; Flags: runhidden waituntilterminated; RunOnceId: "StopAllServices"

[UninstallDelete]
; 只清运行期产生的日志，数据目录保留
Type: filesandordirs; Name: "{app}\logs\*"

[Code]
function InitializeSetup(): Boolean;
var
  FreeMB: Cardinal;
  Drive: String;
begin
  Result := True;
  Drive := ExtractFileDrive(ExpandConstant('{sd}\'));
  if GetSpaceOnDisk(Drive, True, FreeMB, FreeMB) then
  begin
    if FreeMB < 2048 then
    begin
      MsgBox('安装需要至少 2 GB 可用空间，当前系统盘剩余 ' + IntToStr(FreeMB) + ' MB。' + #13#10 +
             '请清理磁盘后重试。', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

{ 升级安装前先停掉旧版服务。
  否则 java.exe 会锁住 backend.jar、mysqld.exe 会锁住 data\mysql，
  覆盖文件时直接失败，用户看到的是「安装中途报错」。 }
procedure StopOldServices();
var
  ResultCode: Integer;
  StopBat: String;
  TmpBat: String;
  Script: String;
begin
  // 首选：旧版自带的停止脚本（会按序停 Java / Python / MariaDB）
  StopBat := ExpandConstant('{app}\停止智慧农业平台.bat');
  if FileExists(StopBat) then
  begin
    // .bat 必须经 cmd.exe 启动，Inno 的 Exec 不能直接执行批处理
    Exec(ExpandConstant('{cmd}'), '/c ""' + StopBat + '""', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(2000);
    Exit;
  end;

  // 兜底：老版本没有停止脚本时，先用临时批处理精确结束占用文件的进程。
  // 只匹配命令行里带 backend.jar 的 java，不动用户其它 Java 程序。
  TmpBat := ExpandConstant('{tmp}\agri_stop_old.bat');
  Script := '@echo off' + #13#10 +
            'powershell -NoProfile -ExecutionPolicy Bypass -Command "' +
            'Get-CimInstance Win32_Process -Filter \"Name=''java.exe''\" | ' +
            'Where-Object { $_.CommandLine -like ''*backend.jar*'' } | ' +
            'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"' + #13#10 +
            'taskkill /F /IM mysqld.exe /T >nul 2>&1' + #13#10;
  if SaveStringToFile(TmpBat, Script, False) then
  begin
    Exec(ExpandConstant('{cmd}'), '/c ""' + TmpBat + '""', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(1800);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    StopOldServices();
  end;

  if CurStep = ssPostInstall then
  begin
    // 静默安装（/VERYSILENT）时不打扰，供自动化部署使用
    if not WizardSilent then
      MsgBox('安装完成。' + #13#10#13#10 +
             '① 双击桌面「启动智慧农业平台」，直接打开桌面应用窗口' + #13#10 +
             '② 无需浏览器，窗口内直接登录使用' + #13#10 +
             '③ 默认账号：admin    密码：admin123' + #13#10 +
             '④ 账号已与云端打通：手机/其它电脑注册的账号，这里直接能登录' + #13#10 +
             '⑤ 左侧菜单进入「作物诊断」，先选作物再上传叶片照片' + #13#10#13#10 +
             '详细说明见安装目录下的 docs\使用说明.txt',
             mbInformation, MB_OK);
  end;
end;
