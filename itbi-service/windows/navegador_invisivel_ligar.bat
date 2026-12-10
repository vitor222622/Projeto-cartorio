@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
echo ligado> navegador_invisivel.ligado
echo.
echo  Navegador INVISIVEL ligado: o robo trabalha sem abrir o Chrome na tela.
echo  (vale a partir do proximo processo; nao precisa reiniciar o robo)
echo.
pause
