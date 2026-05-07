"""
SysCtrl Monitor - Backend para Windows 10/11
Requisitos: pip install flask flask-cors psutil
Ejecutar:   python monitor_windows.py   (como Administrador para kill/stop)
Acceder:    Abrir monitor.html en el navegador
"""

import subprocess
import socket
import platform
import os
import json
import time
import psutil
import winreg
from flask import Flask, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ─── UTILIDADES ──────────────────────────────────

def run(cmd, powershell=False):
    try:
        if powershell:
            full = ["powershell", "-NoProfile", "-Command", cmd]
        else:
            full = cmd
        result = subprocess.run(full, capture_output=True, text=True, timeout=8,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        return result.stdout.strip()
    except Exception:
        return ""

def bytes_to_mb(b):
    return round(b / 1024 / 1024, 1)

# ─── SISTEMA ─────────────────────────────────────

@app.route('/api/system')
def get_system():
    uname = platform.uname()
    boot_time = psutil.boot_time()
    uptime_secs = int(time.time() - boot_time)
    days = uptime_secs // 86400
    hours = (uptime_secs % 86400) // 3600
    mins = (uptime_secs % 3600) // 60

    # Versión detallada de Windows
    win_ver = run("(Get-WmiObject Win32_OperatingSystem).Caption", powershell=True)
    build = run("(Get-WmiObject Win32_OperatingSystem).BuildNumber", powershell=True)

    return jsonify({
        "os": win_ver or f"Windows {platform.version()}",
        "kernel": f"Build {build}" if build else uname.release,
        "arch": uname.machine,
        "hostname": uname.node,
        "uptime": f"{days}d {hours}h {mins}m",
        "platform": "windows"
    })

# ─── CONEXIONES ──────────────────────────────────

@app.route('/api/connections')
def get_connections():
    conns = []
    try:
        for c in psutil.net_connections(kind='inet'):
            try:
                proc_name = psutil.Process(c.pid).name() if c.pid else "–"
            except Exception:
                proc_name = "–"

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
        return jsonify({"error": str(e), "hint": "Ejecuta como Administrador"}), 500

    return jsonify(sorted(conns, key=lambda x: x["app"]))

# ─── PROCESOS ────────────────────────────────────

@app.route('/api/processes')
def get_processes():
    procs = []
    for p in psutil.process_iter(['pid', 'name', 'username', 'cpu_percent', 'memory_percent', 'status', 'create_time', 'cmdline']):
        try:
            info = p.info
            uptime_secs = int(time.time() - (info['create_time'] or time.time()))
            h = uptime_secs // 3600
            m = (uptime_secs % 3600) // 60
            s = uptime_secs % 60
            procs.append({
                "pid": info['pid'],
                "name": info['name'],
                "user": (info['username'] or "–").split("\\")[-1],  # Quitar dominio Windows
                "cpu": round(info['cpu_percent'] or 0, 1),
                "mem": round(info['memory_percent'] or 0, 1),
                "status": info['status'],
                "time": f"{h:02d}:{m:02d}:{s:02d}",
                "cmd": " ".join((info['cmdline'] or [])[:2]) or info['name'],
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
        return jsonify({"ok": False, "msg": "Permiso denegado. Ejecuta como Administrador"}), 403
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)}), 500

# ─── SERVICIOS (Windows Services) ────────────────

@app.route('/api/services')
def get_services():
    services = []
    ps_cmd = """
    Get-Service | Select-Object Name, DisplayName, Status, StartType |
    ConvertTo-Json -Compress
    """
    raw = run(ps_cmd, powershell=True)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        for s in data:
            status = str(s.get("Status", "")).lower()
            # Mapear estado numérico si viene así
            status_map = {"4": "active", "1": "stopped", "2": "starting", "3": "stopping", "running": "active", "stopped": "inactive"}
            active = status_map.get(status, status)

            # PID del servicio si está activo
            pid = None
            mem = "–"
            if active == "active":
                pid_raw = run(f"(Get-WmiObject Win32_Service -Filter \"Name='{s['Name']}'\").ProcessId", powershell=True)
                try:
                    pid = int(pid_raw)
                    if pid and pid > 0:
                        try:
                            proc = psutil.Process(pid)
                            mem = f"{bytes_to_mb(proc.memory_info().rss)} MB"
                        except Exception:
                            mem = "–"
                except Exception:
                    pid = None

            services.append({
                "name": s.get("Name", "–"),
                "desc": s.get("DisplayName", "–"),
                "active": active,
                "sub": s.get("StartType", "–"),
                "pid": pid,
                "memory": mem,
            })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    return jsonify(sorted(services, key=lambda x: x["name"].lower()))

# ─── PARAR / INICIAR SERVICIO ────────────────────

@app.route('/api/service/stop/<name>', methods=['POST'])
def stop_service(name):
    result = subprocess.run(["sc", "stop", name], capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode == 0 or "STOP_PENDING" in result.stdout:
        return jsonify({"ok": True, "msg": f"Servicio {name} detenido"})
    else:
        return jsonify({"ok": False, "msg": f"Error: {result.stderr or result.stdout}. ¿Ejecutas como Administrador?"}), 403

@app.route('/api/service/start/<name>', methods=['POST'])
def start_service(name):
    result = subprocess.run(["sc", "start", name], capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode == 0 or "START_PENDING" in result.stdout:
        return jsonify({"ok": True, "msg": f"Servicio {name} iniciado"})
    else:
        return jsonify({"ok": False, "msg": f"Error: {result.stderr or result.stdout}"}), 403

# ─── HARDWARE ────────────────────────────────────

@app.route('/api/hardware')
def get_hardware():
    cpu = psutil.cpu_percent(interval=1)
    cpu_freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()

    # CPU modelo
    cpu_model = run("(Get-WmiObject Win32_Processor).Name", powershell=True)
    cpu_cores_phys = psutil.cpu_count(logical=False)
    cpu_cores_logic = psutil.cpu_count(logical=True)

    # Discos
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

    # Red
    net_io = psutil.net_io_counters()
    net_if = psutil.net_if_addrs()
    interfaces = {}
    for iface, addrs in net_if.items():
        for addr in addrs:
            if addr.family == socket.AF_INET:
                interfaces[iface] = addr.address

    # GPU (nvidia)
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

    # GPU (DirectX si no hay nvidia-smi)
    if not gpu_info:
        gpu_name = run("(Get-WmiObject Win32_VideoController).Name", powershell=True)
        gpu_ram = run("(Get-WmiObject Win32_VideoController).AdapterRAM", powershell=True)
        if gpu_name:
            try:
                ram_mb = int(gpu_ram) // (1024*1024)
            except Exception:
                ram_mb = 0
            gpu_info = {
                "name": gpu_name.split("\n")[0],
                "mem_total": f"{ram_mb} MB",
                "mem_used": "–",
                "temp": "–",
                "load": "–",
            }

    # Audio
    audio_raw = run("(Get-WmiObject Win32_SoundDevice).Name", powershell=True)
    audio_cards = audio_raw if audio_raw else "No detectado"

    # RAM slots
    ram_speed = run("(Get-WmiObject Win32_PhysicalMemory).Speed", powershell=True)
    ram_type_num = run("(Get-WmiObject Win32_PhysicalMemory).MemoryType", powershell=True)
    ram_types = {"20":"DDR","21":"DDR2","24":"DDR3","26":"DDR4","34":"DDR5"}
    ram_type = ram_types.get(ram_type_num.strip(), "DDR4")

    # Temperatura (WMI — requiere permisos)
    cpu_temp = "–"
    temp_raw = run("(Get-WmiObject MSAcpi_ThermalZoneTemperature -Namespace 'root/wmi').CurrentTemperature", powershell=True)
    try:
        cpu_temp = str(round(int(temp_raw.split()[0]) / 10 - 273.15, 1)) + "°C"
    except Exception:
        cpu_temp = "–"

    return jsonify({
        "cpu": {
            "model": cpu_model or "Intel/AMD",
            "cores_physical": cpu_cores_phys,
            "cores_logical": cpu_cores_logic,
            "usage_percent": cpu,
            "freq_current_mhz": round(cpu_freq.current) if cpu_freq else 0,
            "freq_max_mhz": round(cpu_freq.max) if cpu_freq else 0,
            "temperatures": {"cpu": [{"label": "CPU Package", "current": cpu_temp}]},
        },
        "ram": {
            "total_mb": bytes_to_mb(mem.total),
            "used_mb": bytes_to_mb(mem.used),
            "available_mb": bytes_to_mb(mem.available),
            "percent": mem.percent,
            "type": ram_type,
            "speed_mhz": ram_speed.split()[0] if ram_speed else "–",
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
    print("=" * 55)
    print("  SysCtrl Monitor — Backend Windows")
    print("=" * 55)
    print("  Instalacion: pip install flask flask-cors psutil")
    print("  Servidor en: http://localhost:5000")
    print("  Abre monitor.html en tu navegador")
    print("  Para matar procesos: ejecuta como Administrador")
    print("=" * 55)
    app.run(host='127.0.0.1', port=5000, debug=False)
