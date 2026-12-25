@echo off
chcp 65001 >nul
echo 正在停止打卡程序...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('python.exe','pythonw.exe') -and $_.CommandLine -like '*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" 2>nul
echo 正在停止 NapCat（Node 版）...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'node.exe' -and $_.CommandLine -like '*napcat-node*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" 2>nul
echo 已停止。重新启动请双击 start_checkin.bat 或运行 scripts\start_napcat.bat。
pause
