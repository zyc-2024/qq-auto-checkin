@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 结束正在运行的QQ进程…
taskkill /f /im qq.exe
powershell -NoProfile -Command "if (Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'node.exe' -and $_.CommandLine -like '*napcat-node*' }) { exit 0 } else { exit 1 }"
if errorlevel 1 (
    echo 启动 NapCat（首次使用或登录失效时，请在弹出的窗口用手机QQ扫码）...
    start "NapCat" cmd.exe /k "%~dp0scripts\start_napcat.bat"
) else (
    echo 检测到 NapCat Node 已在运行，直接启动打卡程序。
)
echo 启动 QQ 群打卡（前台运行，关闭窗口即停止）...
echo 日志同时写入 logs\qqcheck.log
echo.
python main.py
echo.
echo 程序已退出（代码 %ERRORLEVEL%）。
pause
