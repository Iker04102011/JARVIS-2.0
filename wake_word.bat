@echo off
chcp 65001 > nul
title Wake Word - JARVIS
echo.
echo Iniciando Wake Word Detector...
echo Di "Jarvis" o aplaude fuerte cerca del micrófono.
echo.
python wake_word.py
pause