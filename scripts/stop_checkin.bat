@echo off
cd /d "%~dp0.."
echo 正在停止打卡进程（NapCat 不受影响）...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('python.exe','pythonw.exe') -and $_.CommandLine -like '*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" 2>nul
echo 已停止。
echo.
pause
