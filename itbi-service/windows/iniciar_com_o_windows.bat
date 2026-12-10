@echo off
chcp 65001 >nul
rem Cria um atalho para o robô abrir sozinho quando o computador ligar.
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Robô do ITBI.lnk'); $s.TargetPath='%~dp0iniciar.bat'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.Save()"
echo Pronto: o robô vai abrir sozinho (minimizado) quando o Windows iniciar.
pause
