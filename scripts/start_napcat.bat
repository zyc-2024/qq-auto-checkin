@echo off
chcp 65001 >nul
cd /d "%~dp0.."

rem 隔离内置 QQ 的数据目录，避免与桌面版 QQ 共用数据导致内核卡在初始化（NapCat #2135）
for %%I in ("%~dp0..\napcat-node\qqdata") do set "NAPCAT_QQ_DATA_DIR=%%~fI"

if not exist "napcat-node\napcat.bat" (
    echo [错误] 找不到 napcat-node\napcat.bat，NapCat Node 运行时不完整。
    pause
    exit /b 1
)

echo ============================================================
echo  启动 NapCat（自包含 Node 版，不注入、不修改已安装的 QQ）
echo.
echo  QQ 9.9.36 自动下载更新后，旧的注入式启动会被 QQ 拦截并闪退。
echo  这里改用 NapCat.Shell.Windows.Node，免注入启动。
echo  首次启动或登录记录失效时会在本窗口显示二维码，用手机 QQ 扫码。
echo ============================================================
echo.
set "ACCOUNT=61992011"
set "NAPCAT_QUICK_PASSWORD=Qa11235813"
set "QQ=61992011"
if exist "napcat-node\napcat\config\quick_login.txt" set /p QQ=<"napcat-node\napcat\config\quick_login.txt"

set "QARGS="
if defined QQ set "QARGS=-q %QQ%"

call "%~dp0..\napcat-node\napcat.bat" %QARGS%
