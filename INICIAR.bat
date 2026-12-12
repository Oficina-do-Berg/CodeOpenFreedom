@echo off
setlocal
title CodeOpen - by OFICINA-DO-BERG
cd /d "%~dp0"

rem Use an isolated environment so the launcher has its required packages.
if not exist "venv\Scripts\python.exe" (
    echo Preparando el entorno de Python...
    python -m venv venv
    if errorlevel 1 goto :python_error
)

set "PYTHON_EXEC=venv\Scripts\python.exe"
"%PYTHON_EXEC%" -c "import psutil, requests" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias necesarias...
    "%PYTHON_EXEC%" -m pip install -r requirements.txt
    if errorlevel 1 goto :dependency_error
)

"%PYTHON_EXEC%" select_language.py
set "EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %EXIT_CODE%

:python_error
echo [ERROR] No se pudo crear el entorno virtual. Comprueba que Python 3 este instalado y disponible como "python".
pause
exit /b 1

:dependency_error
echo [ERROR] No se pudieron instalar las dependencias. Revisa tu conexion e intenta de nuevo.
pause
exit /b 1
