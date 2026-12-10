@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
if exist navegador_invisivel.ligado del navegador_invisivel.ligado
echo.
echo  Navegador VISIVEL: o Chrome do robo aparece na tela enquanto ele trabalha.
echo  (vale a partir do proximo processo; nao precisa reiniciar o robo)
echo.
pause
