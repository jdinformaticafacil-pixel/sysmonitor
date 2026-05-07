#!/usr/bin/env bash
# ─────────────────────────────────────────────────
#  SysCtrl Monitor — Lanzador Linux
#  Uso: bash launch_linux.sh [--sudo]
# ─────────────────────────────────────────────────

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USE_SUDO=false

# Parsear argumentos
for arg in "$@"; do
    case $arg in
        --sudo) USE_SUDO=true ;;
    esac
done

echo ""
echo " ╔══════════════════════════════════════════════╗"
echo " ║       SysCtrl Monitor — Lanzador Linux       ║"
echo " ╚══════════════════════════════════════════════╝"
echo ""

# ── Comprobar Python ──────────────────────────────
if command -v python3 &>/dev/null; then
    PYTHON=python3
elif command -v python &>/dev/null; then
    PYTHON=python
else
    echo " [ERROR] Python no encontrado."
    echo ""
    echo " Instálalo con tu gestor de paquetes:"
    echo "   Ubuntu/Debian:  sudo apt install python3 python3-pip"
    echo "   Void Linux:     sudo xbps-install python3 python3-pip"
    echo "   Arch:           sudo pacman -S python python-pip"
    echo "   Fedora:         sudo dnf install python3 python3-pip"
    exit 1
fi

PYVER=$($PYTHON --version 2>&1)
echo " [OK] $PYVER detectado"
echo ""

# ── Instalar dependencias ─────────────────────────
echo " Instalando dependencias (flask flask-cors psutil)..."
echo " (Solo es necesario la primera vez)"
echo ""

# Intentar pip normal, luego pip3, luego con --break-system-packages
install_deps() {
    $PYTHON -m pip install --quiet flask flask-cors psutil 2>/dev/null && return 0
    $PYTHON -m pip install --quiet --break-system-packages flask flask-cors psutil 2>/dev/null && return 0
    # Fallback: pip3
    pip3 install --quiet flask flask-cors psutil 2>/dev/null && return 0
    pip3 install --quiet --break-system-packages flask flask-cors psutil 2>/dev/null && return 0
    return 1
}

if install_deps; then
    echo " [OK] Dependencias instaladas correctamente"
else
    echo " [ERROR] No se pudieron instalar las dependencias."
    echo ""
    echo " Prueba manualmente:"
    echo "   pip3 install flask flask-cors psutil"
    echo "   # o en sistemas con PEP 668:"
    echo "   pip3 install --break-system-packages flask flask-cors psutil"
    exit 1
fi
echo ""

# ── Comprobar que monitor_linux.py existe ─────────
if [ ! -f "$SCRIPT_DIR/monitor_linux.py" ]; then
    echo " [ERROR] No se encuentra monitor_linux.py"
    echo " Asegúrate de que este script está en la misma carpeta."
    exit 1
fi

# ── Abrir monitor.html en el navegador ───────────
HTML="$SCRIPT_DIR/monitor.html"
if [ -f "$HTML" ]; then
    echo " Abriendo monitor.html en el navegador..."
    if command -v xdg-open &>/dev/null; then
        xdg-open "$HTML" &
    elif command -v open &>/dev/null; then
        open "$HTML" &
    fi
    sleep 1
fi

# ── Lanzar backend ────────────────────────────────
echo " Iniciando backend en http://localhost:5000"
echo " (Ctrl+C para detener el servidor)"
echo ""
echo " ════════════════════════════════════════════════"

if [ "$USE_SUDO" = true ]; then
    echo " Modo SUDO activado — podrás ver todos los procesos y matar cualquiera"
    echo ""
    sudo $PYTHON "$SCRIPT_DIR/monitor_linux.py"
else
    echo " AVISO: Ejecutando sin sudo. Para ver todos los procesos:"
    echo "   bash launch_linux.sh --sudo"
    echo ""
    $PYTHON "$SCRIPT_DIR/monitor_linux.py"
fi
