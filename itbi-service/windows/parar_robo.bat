@echo off
chcp 65001 >nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*app.local*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Robô do ITBI parado.
pause
