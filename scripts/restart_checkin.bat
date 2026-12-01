@echo off
cd /d "%~dp0.."
echo Restarting check-in process (NapCat / QQ untouched)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('python.exe','pythonw.exe') -and $_.CommandLine -like '*main.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" 2>nul
ping -n 2 127.0.0.1 >nul
wscript "scripts\start_checkin_hidden.vbs"
echo Done. Log: logs\qqcheck.log
ping -n 3 127.0.0.1 >nul
