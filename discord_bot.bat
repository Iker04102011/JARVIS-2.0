@echo off
chcp 65001 > nul
title J.A.R.V.I.S - MARK XXXV
color 0b
cls

echo.
echo =====================================================
echo       J.A.R.V.I.S (VERSION DC)   [START]
echo =====================================================
echo.

python --version > nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python no encontrado.
    echo Por favor instala Python 3.11 o superior.
    pause
    exit
)

echo [✓] Python OK

echo [i] Iniciando J.A.R.V.I.S...
echo.

:: Ejecuta con pausa incluso si hay error
python extras/discord_bot.py

echo.
echo =====================================================
echo.
echo [FIN] J.A.R.V.I.S se cerró o tuvo un error.
echo.
pause