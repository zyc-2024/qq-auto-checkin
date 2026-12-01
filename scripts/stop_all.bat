@echo off
echo 正在停止打卡程序...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('python.exe','pythonw.exe') -and $_.CommandLine -like '*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" 2>nul
echo 正在停止 NapCat（QQ 进程）...
taskkill /f /im QQ.exe >nul 2>&1
echo 已停止。重新启动请运行 scripts\start_napcat.bat 或重新登录 Windows。
pause
