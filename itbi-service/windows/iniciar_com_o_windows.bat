@echo off
chcp 65001 >nul
rem Cria um atalho para o robô abrir sozinho quando o computador ligar.
cd /d "%~dp0"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\Robô do ITBI.lnk'); $s.TargetPath='wscript.exe'; $s.Arguments='""%~dp0iniciar_escondido.vbs""'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo Pronto: o robô vai abrir sozinho, sem a janela preta, quando o Windows iniciar.
echo Para parar: parar_robo.bat. Para ver a janela (procurar erro): iniciar.bat.
pause
