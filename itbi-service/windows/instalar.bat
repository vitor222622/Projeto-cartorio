@echo off
chcp 65001 >nul
title Instalar o robô do ITBI
cd /d "%~dp0\.."
echo.
echo  ===  Instalando o robô do ITBI neste computador  ===
echo  (pode levar 5 a 15 minutos na primeira vez; deixe a janela aberta)
echo.

set "PY="
set "PYDIR=%LOCALAPPDATA%\Programs\Python\Python312"
if exist "%PYDIR%\python.exe" set "PY=%PYDIR%\python.exe"
if not defined PY ( py -3 -c "import sys" >nul 2>nul && set "PY=py -3" )
if not defined PY ( python -c "import sys" >nul 2>nul && set "PY=python" )
if not defined PY (
  echo [1/5] Instalando o Python...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%PYDIR%\python.exe" set "PY=%PYDIR%\python.exe"
)
if not defined PY (
  echo.
  echo  Nao achei o Python. FECHE esta janela e rode o instalar.bat de novo.
  pause
  exit /b
)
echo [1/5] Python encontrado.

if not exist "C:\Program Files\Tesseract-OCR\tesseract.exe" (
  echo [2/5] Instalando o leitor de PDF escaneado - Tesseract...
  winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
) else (
  echo [2/5] Tesseract encontrado.
)

echo [3/5] Baixando o português para o leitor de PDF escaneado...
if not exist "%LOCALAPPDATA%\ITBI\tessdata" mkdir "%LOCALAPPDATA%\ITBI\tessdata"
powershell -NoProfile -Command "foreach($l in 'por','osd'){ $d=$env:LOCALAPPDATA+'\ITBI\tessdata\'+$l+'.traineddata'; if(-not (Test-Path $d)){ Invoke-WebRequest -UseBasicParsing ('https://github.com/tesseract-ocr/tessdata_fast/raw/main/'+$l+'.traineddata') -OutFile $d } }"

echo [4/5] Instalando as bibliotecas do robô...
if not exist .venv %PY% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt
if errorlevel 1 ( echo ERRO ao instalar as bibliotecas. Mande um print desta janela. & pause & exit /b )

echo [5/5] Instalando o navegador do robô (Chromium)...
python -m playwright install chromium

if not exist .env copy windows\config.exemplo.env .env >nul

echo.
echo  ===  Pronto!  ===
echo  1) Abra o arquivo .env (nesta pasta) no Bloco de Notas e preencha PORTAL_USUARIO e PORTAL_SENHA.
echo  2) Depois, dê dois cliques em windows\iniciar.bat.
echo.
pause
