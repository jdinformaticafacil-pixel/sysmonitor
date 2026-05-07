#!/usr/bin/env python3
"""
SysCtrl Monitor - Backend para Linux (Void Linux, Ubuntu, Debian, etc.)
Requisitos: pip install flask flask-cors psutil
Ejecutar:   python3 monitor_linux.py
Acceder:    Abrir monitor.html en el navegador
"""

import subprocess
import socket
import platform
import os
import json
import time
import signal
import psutil
from flask import Flask, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)  # Permite que el HTML acceda desde el navegador

# ─── UTILIDADES ──────────────────────────────────

def run(cmd):
    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=5)
        return result.stdout.strip()
    except Exception:
        return ""

def bytes_to_mb(b):
    return round(b / 1024 / 1024, 1)

# ─── SISTEMA OPERATIVO ───────────────────────────

@app.route('/api/system')
def get_system():
    uname = platform.uname()
    boot_time = psutil.boot_time()
    uptime_secs = int(time.time() - boot_time)
    days = uptime_secs // 86400
    hours = (uptime_secs % 86400) // 3600
    mins = (uptime_secs % 3600) // 60

    # Detectar distro
    distro = run("cat /etc/os-release | grep PRETTY_NAME | cut -d= -f2 | tr -d '\"'") or platform.system()

    return jsonify({
        "os": distro,
        "kernel": uname.release,
        "arch": uname.machine,
        "hostname": uname.node,
        "uptime": f"{days}d {hours}h {mins}m",
        "platform": "linux"
    })

# ─── CONEXIONES DE RED ───────────────────────────

@app.route('/api/connections')
def get_connections():
    conns = []
    try:
        for c in psutil.net_connections(kind='inet'):
            try:
                proc_name = psutil.Process(c.pid).name() if c.pid else "–"
            except Exception:
                proc_name = "–"

            laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "–"
            raddr = f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "*"

            conns.append({
                "pid": c.pid or 0,
                "app": proc_name,
                "proto": "TCP" if c.type == socket.SOCK_STREAM else "UDP",
                "local_ip": c.laddr.ip if c.laddr else "–",
                "local_port": c.laddr.port if c.laddr else 0,
                "remote_ip": c.raddr.ip if c.raddr else "*",
                "remote_port": c.raddr.port if c.raddr else "*",
                "state": c.status or "–",
            })
    except Exception as e:
        return jsonify({"error": str(e), "hint": "Ejecuta con sudo para ver todas las conexiones"}), 500

    return jsonify(sorted(conns, key=lambda x: x["app"]))

# ─── PROCESOS ────────────────────────────────────

@app.route('/api/processes')
def get_processes():
    procs = []
    for p in psutil.process_iter(['pid', 'name', 'username', 'cpu_percent', 'memory_percent', 'status', 'create_time', 'cmdline']):
        try:
            info = p.info
            uptime_secs = int(time.time() - info['create_time'])
            h = uptime_secs // 3600
            m = (uptime_secs % 3600) // 60
            s = uptime_secs % 60
            procs.append({
                "pid": info['pid'],
                "name": info['name'],
                "user": info['username'] or "–",
                "cpu": round(info['cpu_percent'] or 0, 1),
                "mem": round(info['memory_percent'] or 0, 1),
                "status": info['status'],
                "time": f"{h:02d}:{m:02d}:{s:02d}",
                "cmd": " ".join(info['cmdline'][:3]) if info['cmdline'] else info['name'],
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return jsonify(sorted(procs, key=lambda x: -x['cpu']))

# ─── MATAR PROCESO ───────────────────────────────

@app.route('/api/kill/<int:pid>', methods=['POST'])
def kill_process(pid):
    try:
        p = psutil.Process(pid)
        name = p.name()
        p.kill()
        return jsonify({"ok": True, "msg": f"Proceso {name} ({pid}) terminado"})
    except psutil.NoSuchProcess:
        return jsonify({"ok": False, "msg": "Proceso no encontrado"}), 404
    except psutil.AccessDenied:
        return jsonify({"ok": False, "msg": "Permiso denegado. Ejecuta con sudo"}), 403
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500

# ─── SERVICIOS (systemd) ──────────────────────────

@app.route('/api/services')
def get_services():
    raw = run("systemctl list-units --type=service --all --no-pager --no-legend")
    services = []
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        name = parts[0].replace(".service", "")
        load = parts[1]
        active = parts[2]
        sub = parts[3]
        desc = " ".join(parts[4:]) if len(parts) > 4 else "–"

        # Obtener PID si está activo
        pid = None
        mem = "–"
        if active == "active":
            pid_raw = run(f"systemctl show {name}.service --property=MainPID --value")
            try:
                pid = int(pid_raw)
                if pid == 0:
                    pid = None
                else:
                    mem_raw = run(f"systemctl show {name}.service --property=MemoryCurrent --value")
                    try:
                        mem_bytes = int(mem_raw)
                        mem = f"{bytes_to_mb(mem_bytes)} MB" if mem_bytes > 0 else "–"
                    except Exception:
                        mem = "–"
            except Exception:
                pid = None

        services.append({
            "name": name,
            "load": load,
            "active": active,
            "sub": sub,
            "desc": desc,
            "pid": pid,
            "memory": mem,
        })

    return jsonify(services)

# ─── PARAR SERVICIO ──────────────────────────────

@app.route('/api/service/stop/<name>', methods=['POST'])
def stop_service(name):
    result = run(f"systemctl stop {name}.service")
    code = subprocess.run(f"systemctl stop {name}.service", shell=True).returncode
    if code == 0:
        return jsonify({"ok": True, "msg": f"Servicio {name} detenido"})
    else:
        return jsonify({"ok": False, "msg": f"Error al detener {name}. ¿Ejecutas con sudo?"}), 403

@app.route('/api/service/start/<name>', methods=['POST'])
def start_service(name):
    code = subprocess.run(f"systemctl start {name}.service", shell=True).returncode
    if code == 0:
        return jsonify({"ok": True, "msg": f"Servicio {name} iniciado"})
    else:
        return jsonify({"ok": False, "msg": f"Error al iniciar {name}"}), 403

# ─── HARDWARE ────────────────────────────────────

@app.route('/api/hardware')
def get_hardware():
    cpu = psutil.cpu_percent(interval=1, percpu=False)
    cpu_freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disks = []
    for part in psutil.disk_partitions():
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                "device": part.device,
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "total_gb": round(usage.total / 1e9, 1),
                "used_gb": round(usage.used / 1e9, 1),
                "percent": usage.percent,
            })
        except Exception:
            continue

    net_io = psutil.net_io_counters()
    net_if = psutil.net_if_addrs()

    # CPU info
    cpu_model = run("grep 'model name' /proc/cpuinfo | head -1 | cut -d: -f2").strip()
    cpu_cores_phys = psutil.cpu_count(logical=False)
    cpu_cores_logic = psutil.cpu_count(logical=True)

    # Temperatura CPU (si está disponible)
    temps = {}
    try:
        raw_temps = psutil.sensors_temperatures()
        for name, entries in raw_temps.items():
            temps[name] = [{"label": e.label or name, "current": e.current, "high": e.high} for e in entries]
    except Exception:
        temps = {}

    # Audio
    audio_cards = run("cat /proc/asound/cards").strip()

    # GPU (nvidia si está disponible)
    gpu_info = {}
    nvidia = run("nvidia-smi --query-gpu=name,memory.total,memory.used,temperature.gpu,utilization.gpu --format=csv,noheader,nounits")
    if nvidia:
        parts = nvidia.split(",")
        if len(parts) >= 5:
            gpu_info = {
                "name": parts[0].strip(),
                "mem_total": parts[1].strip() + " MB",
                "mem_used": parts[2].strip() + " MB",
                "temp": parts[3].strip() + "°C",
                "load": parts[4].strip() + "%",
            }

    # Interfaces de red
    interfaces = {}
    for iface, addrs in net_if.items():
        for addr in addrs:
            if addr.family == socket.AF_INET:
                interfaces[iface] = addr.address

    return jsonify({
        "cpu": {
            "model": cpu_model or "Desconocido",
            "cores_physical": cpu_cores_phys,
            "cores_logical": cpu_cores_logic,
            "usage_percent": cpu,
            "freq_current_mhz": round(cpu_freq.current) if cpu_freq else 0,
            "freq_max_mhz": round(cpu_freq.max) if cpu_freq else 0,
            "temperatures": temps,
        },
        "ram": {
            "total_mb": bytes_to_mb(mem.total),
            "used_mb": bytes_to_mb(mem.used),
            "available_mb": bytes_to_mb(mem.available),
            "percent": mem.percent,
        },
        "swap": {
            "total_mb": bytes_to_mb(swap.total),
            "used_mb": bytes_to_mb(swap.used),
            "percent": swap.percent,
        },
        "disks": disks,
        "network": {
            "bytes_sent_mb": bytes_to_mb(net_io.bytes_sent),
            "bytes_recv_mb": bytes_to_mb(net_io.bytes_recv),
            "interfaces": interfaces,
        },
        "gpu": gpu_info,
        "audio": audio_cards,
    })

# ─── INICIO ──────────────────────────────────────

if __name__ == '__main__':
    print("=" * 50)
    print("  SysCtrl Monitor — Backend Linux")
    print("=" * 50)
    print("  Instalación: pip install flask flask-cors psutil")
    print("  Servidor en: http://localhost:5000")
    print("  Abre monitor.html en tu navegador")
    print("  Para ver todos los procesos: sudo python3 monitor_linux.py")
    print("=" * 50)
    app.run(host='127.0.0.1', port=5000, debug=False)
