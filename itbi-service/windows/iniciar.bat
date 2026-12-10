@echo off
chcp 65001 >nul
title Robô do ITBI (deixe esta janela aberta)
cd /d "%~dp0\.."
if not exist .venv ( echo Rode primeiro o windows\instalar.bat & pause & exit /b )
call .venv\Scripts\activate.bat
set TESSDATA_PREFIX=%LOCALAPPDATA%\ITBI\tessdata
rem navegador do robô invisível: assim o Chrome não abre a janela "Selecione um certificado" (o robô entra com usuário e senha)
set PORTAL_HEADLESS=true
python -m app.local
echo.
echo O robô parou. Se apareceu erro acima, mande um print.
pause
