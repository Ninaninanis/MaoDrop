@echo off
chcp 65001 >nul
title Instalar MaoDrop
cd /d "%~dp0"

echo.
echo   ==========================================
echo     MaoDrop - Instalador Automatico
echo   ==========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERRO] Python nao encontrado!
    echo Baixe e instale o Python 3.10+ em https://www.python.org/downloads/
    echo (Marque a opcao "Add Python to PATH" durante a instalacao.)
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Criando ambiente virtual (.venv)...
    python -m venv .venv
)

echo [2/3] Instalando dependencias (yt-dlp, gallery-dl, FFmpeg, pywebview)...
.venv\Scripts\python.exe -m pip install --upgrade pip >nul
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar dependencias. Verifique sua conexao com a internet.
    pause
    exit /b 1
)

echo [3/3] Gerando MaoDrop.exe...
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --noconsole --name MaoDrop --icon assets\maomao_icon.ico --distpath . exe_entry.py >nul
rmdir /s /q build 2>nul
del /q MaoDrop.spec 2>nul

echo.
echo   Prontinho! Agora voce pode abrir sempre pelo MaoDrop.exe!
echo   Abrindo o MaoDrop...
start "" "MaoDrop.exe"
timeout /t 2 >nul
