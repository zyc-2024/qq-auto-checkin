@echo off
cd /d "%~dp0.."

if not exist "napcat\launcher-user.bat" (
    echo [错误] 找不到 napcat\launcher-user.bat，NapCat 目录不完整。
    pause
    exit /b 1
)

echo ============================================================
echo  启动 NapCat（QQ 机器人协议端）
echo.
echo  注意：启动前请先完全退出正在使用的 QQ，
echo        否则 NapCat 可能无法注入（右下角托盘也要退出）。
echo  首次启动需要手机 QQ 扫码登录。
echo ============================================================
echo.
pause

call "napcat\launcher-user.bat" -q 61992011
