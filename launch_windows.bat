@echo off
chcp 65001 >nul
title SysCtrl Monitor — Lanzador Windows

echo.
echo  ╔══════════════════════════════════════════════╗
echo  ║       SysCtrl Monitor — Lanzador Windows     ║
echo  ╚══════════════════════════════════════════════╝
echo.

:: ── Comprobar Python ─────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python no encontrado.
    echo.
    echo  Descarga Python desde: https://www.python.org/downloads/
    echo  Asegurate de marcar "Add Python to PATH" durante la instalacion.
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%i in ('python --version 2^>^&1') do set PYVER=%%i
echo  [OK] %PYVER% detectado
echo.

:: ── Instalar dependencias ────────────────────────
echo  Instalando dependencias (flask flask-cors psutil)...
echo  (Solo es necesario la primera vez)
echo.
python -m pip install --quiet flask flask-cors psutil

if errorlevel 1 (
    echo.
    echo  [ERROR] Fallo al instalar dependencias.
    echo  Prueba ejecutar este script como Administrador.
    pause
    exit /b 1
)
echo  [OK] Dependencias instaladas correctamente
echo.

:: ── Comprobar que monitor_windows.py existe ──────
if not exist "%~dp0monitor_windows.py" (
    echo  [ERROR] No se encuentra monitor_windows.py
    echo  Asegurate de que este .bat esta en la misma carpeta que monitor_windows.py
    pause
    exit /b 1
)

:: ── Abrir monitor.html en el navegador ───────────
if exist "%~dp0monitor.html" (
    echo  Abriendo monitor.html en el navegador...
    start "" "%~dp0monitor.html"
    timeout /t 2 >nul
)

:: ── Lanzar backend ───────────────────────────────
echo  Iniciando backend en http://localhost:5000
echo  (Cierra esta ventana para detener el servidor)
echo.
echo  ════════════════════════════════════════════════
echo.

:: Intentar con privilegios de administrador para poder matar procesos
net session >nul 2>&1
if errorlevel 1 (
    echo  AVISO: No se esta ejecutando como Administrador.
    echo  Algunas funciones (kill, stop service) pueden fallar.
    echo  Cierra y vuelve a abrir haciendo clic derecho → "Ejecutar como administrador"
    echo.
)

python "%~dp0monitor_windows.py"

echo.
echo  El servidor se ha detenido.
pause
