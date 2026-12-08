; ============================================================
;  帮帮农智慧农业平台 安装包构建脚本
;  用法：C:\InnoSetup\ISCC.exe installer.iss
; ============================================================

#define MyAppName "帮帮农智慧农业平台"
#define MyAppVersion "1.0.35"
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
; 默认装 D 盘；无 D 盘或 D 盘空间不足时回退系统盘。
; 不沿用旧安装目录，否则老用户升级会被 Inno 自动带回 C:\AgriSmartPlatform。
DefaultDirName={code:GetDefaultInstallDir}
UsePreviousAppDir=no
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
; 兜底：若还有被占用的文件，安装引擎自动关闭本软件相关进程，不弹「拒绝访问」。
; 主逻辑在 [Code].StopOldServices，按安装目录精确结束，不误杀无关程序。
CloseApplications=yes
CloseApplicationsFilter=pythonw.exe,python.exe,java.exe,mysqld.exe,QtWebEngineProcess.exe,*.dll,*.pyd,*.jar
RestartApplications=no

; 中文语言包是 Inno 的"非官方翻译"，官方安装程序默认不带。
; 本机曾因重装 Inno Setup 丢掉这个文件导致编译失败，所以这里做回退：
; 仓库内 assets\inno\ChineseSimplified.isl 存在就用中文，
; 否则退回官方 Default.isl（英文界面），保证每日安装包一定能编出来。
#if FileExists(AddBackslash(SourcePath) + "assets\inno\ChineseSimplified.isl")
#define LangFile "assets\inno\ChineseSimplified.isl"
#else
#define LangFile "compiler:Default.isl"
#endif

[Languages]
Name: "chs"; MessagesFile: "{#LangFile}"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："
Name: "autostart"; Description: "开机自动启动服务（后台静默，不弹窗）"; GroupDescription: "附加任务："

[Files]
; 整个运行目录一次性铺开：运行时 + 应用 + 预置数据库
; 关键：data 与 logs 必须排除，否则升级安装会用包内 149MB 的预置库
; 覆盖用户现网 584MB 的真实业务库（ignoreversion = 无条件覆盖），
; 表现为「升级一次，历史数据回到出厂」。这两个目录单独按 onlyifdoesntexist 铺。
Source: "dist_build\*"; DestDir: "{app}"; Excludes: "data\*,logs\*,data,logs"; Flags: ignoreversion recursesubdirs createallsubdirs
; 预置数据库：只补缺失文件，已存在的绝不覆盖 → 升级不丢数据，首装仍有出厂库
Source: "dist_build\data\*"; DestDir: "{app}\data"; Flags: onlyifdoesntexist recursesubdirs createallsubdirs uninsneveruninstall skipifsourcedoesntexist

[Dirs]
; 允许普通用户读写数据与日志（管理员安装、普通账号使用时不会被拦）
Name: "{app}\data"; Permissions: users-modify
Name: "{app}\logs"; Permissions: users-modify
; 数据库文件不随卸载删除，避免误删业务数据
Name: "{app}\data\mysql"; Permissions: users-modify; Flags: uninsneveruninstall

[Icons]
; 开机自启：任务 autostart  previously 只声明没人引用 → 勾了也不生效，现绑定到启动文件夹
Name: "{commonstartup}\开机静默启动智慧农业平台"; Filename: "{app}\scripts\silent_autostart.vbs"; Tasks: autostart; WorkingDir: "{app}"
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

{ 默认安装目录：优先 D 盘；没有 D 盘或 D 盘不足 2GB 时回退系统盘。 }
function GetDefaultInstallDir(Param: String): String;
var
  FreeMB, TotalMB: Cardinal;
begin
  Result := ExpandConstant('{sd}\AgriSmartPlatform');
  if DirExists('D:\') then
  begin
    if GetSpaceOnDisk('D:\', True, FreeMB, TotalMB) and (FreeMB >= 2048) then
      Result := 'D:\AgriSmartPlatform';
  end;
end;

{ 升级安装前停掉旧版进程。
  1) 旧目录里的停止脚本先停 Java / Python / MariaDB；
  2) 再按「可执行文件在 AgriSmartPlatform 安装目录内」精确结束残留进程，
     覆盖 pythonw.exe / QtWebEngineProcess.exe 这类锁住 libssl-3.dll 的桌面端；
  3) 最后兜底结束命令行带 backend.jar 的 Java。
  只处理 C/D 盘的安装目录和本次目标目录，不动用户其它软件。 }
procedure StopOldServices();
var
  ResultCode: Integer;
  StopBat, TmpBat, Ps1: String;
  BatScript, PsScript: String;
begin
  StopBat := ExpandConstant('{app}\停止智慧农业平台.bat');
  if FileExists(StopBat) then
  begin
    Exec(ExpandConstant('{cmd}'), '/c ""' + StopBat + '""', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(1200);
  end;

  Ps1 := ExpandConstant('{tmp}\agri_stop_running.ps1');
  PsScript := '$ErrorActionPreference = ''SilentlyContinue''' + #13#10 +
    '$roots = @(''C:\AgriSmartPlatform\'', ''D:\AgriSmartPlatform\'')' + #13#10 +
    '$appRoot = ''' + ExpandConstant('{app}') + '\' + '''' + #13#10 +
    'if (-not ($roots -contains $appRoot)) { $roots += $appRoot }' + #13#10 +
    '$procs = Get-CimInstance Win32_Process | Where-Object {' + #13#10 +
    '  $p = $_; $exe = $p.ExecutablePath; $cl = $p.CommandLine' + #13#10 +
    '  $byPath = $false' + #13#10 +
    '  foreach ($root in $roots) { if ($exe -and $exe.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) { $byPath = $true; break } }' + #13#10 +
    '  $byCmd = $false' + #13#10 +
    '  if ($cl) {' + #13#10 +
    '    $normalized = $cl.Replace(''/'', ''\'')' + #13#10 +
    '    foreach ($root in $roots) { if ($normalized.IndexOf($root, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) { $byCmd = $true; break } }' + #13#10 +
    '  }' + #13#10 +
    '  $byPath -or $byCmd' + #13#10 +
    '}' + #13#10 +
    'foreach ($p in $procs) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }' + #13#10 +
    'Get-CimInstance Win32_Process -Filter "Name=''java.exe''" | Where-Object { $_.CommandLine -like ''*backend.jar*'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }' + #13#10;

  if not SaveStringToFile(Ps1, PsScript, False) then
    Exit;

  TmpBat := ExpandConstant('{tmp}\agri_stop_running.bat');
  BatScript := '@echo off' + #13#10 +
    'powershell -NoProfile -ExecutionPolicy Bypass -File "' + Ps1 + '" >nul 2>&1' + #13#10;
  if SaveStringToFile(TmpBat, BatScript, False) then
  begin
    Exec(ExpandConstant('{cmd}'), '/c ""' + TmpBat + '""', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(2500);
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
             '④ 升级安装会自动关闭旧版窗口，不再出现 libssl-3.dll 被占用' + #13#10 +
             '⑤ 默认安装到 D:\AgriSmartPlatform；旧版 C 盘数据不会被删除' + #13#10 +
             '⑥ 左侧菜单进入「作物诊断」，先选作物再上传叶片照片' + #13#10#13#10 +
             '详细说明见安装目录下的 docs\使用说明.txt',
             mbInformation, MB_OK);
  end;
end;
