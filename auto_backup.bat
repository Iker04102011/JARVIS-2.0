@echo off
chcp 65001 > nul
title Backup de Memoria - MARK XXXV
echo.
echo Creando copia de seguridad de la memoria...
python backup_manager.py
echo.
pause