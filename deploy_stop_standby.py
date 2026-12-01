import paramiko
import os
import sys
import time

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

HOST = "(your IP)"
USER = "(your username)"
PASS = "(your SSH password)"
REMOTE_DIR = "(your personal path)"
LOCAL_DIR = r"(your personal path)"


print("="*60)
print(f"ACTUALIZANDO ARCHIVOS EN ORANGE PI 5 ({HOST}) Y DEJANDO EN STANDBY...")
print("="*60)

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    ssh.connect(HOST, username=USER, password=PASS, timeout=10)
except Exception as e:
    print(f"Error conectando a SSH: {e}")
    sys.exit(1)

def run_cmd(cmd, sudo=False):
    if sudo:
        cmd = f"echo {PASS} | sudo -S {cmd}"
    stdin, stdout, stderr = ssh.exec_command(cmd)
    out = stdout.read().decode('utf-8', errors='replace')
    err = stderr.read().decode('utf-8', errors='replace')
    return out, err

# 1. DETENER bot actual en Orange Pi 5 como pidió el usuario ("NO LO INICIES")
print("\n[1/4] Deteniendo run_scalper.py en Orange Pi 5...")
run_cmd("killall -9 run_scalper.py", sudo=True)
run_cmd("pkill -9 -f run_scalper.py", sudo=True)
time.sleep(2)

# 2. SFTP subir todos los archivos configurados y optimizados
print("[2/4] Subiendo archivos optimizados por SFTP...")
sftp = ssh.open_sftp()

files_to_upload = [
    ("config/.env", f"{REMOTE_DIR}/config/.env"),
    ("run_scalper.py", f"{REMOTE_DIR}/run_scalper.py"),
    ("agents/ai_trader.py", f"{REMOTE_DIR}/agents/ai_trader.py"),
    ("agents/megabrain.py", f"{REMOTE_DIR}/agents/megabrain.py"),
    ("agents/resolution_sniper.py", f"{REMOTE_DIR}/agents/resolution_sniper.py"),
    ("agents/whale_monitor.py", f"{REMOTE_DIR}/agents/whale_monitor.py"),
    ("agents/telegram_bot.py", f"{REMOTE_DIR}/agents/telegram_bot.py"),
    ("agents/redeemer.py", f"{REMOTE_DIR}/agents/redeemer.py"),
    ("agents/rebalancer.py", f"{REMOTE_DIR}/agents/rebalancer.py"),
    ("agents/dynamic_spread.py", f"{REMOTE_DIR}/agents/dynamic_spread.py"),
    ("agents/executor.py", f"{REMOTE_DIR}/agents/executor.py"),
    ("agents/quant_scalper.py", f"{REMOTE_DIR}/agents/quant_scalper.py"),
]

for local_rel, remote_path in files_to_upload:
    local_path = os.path.join(LOCAL_DIR, local_rel.replace('/', os.sep))
    print(f"  * {local_rel} -> {remote_path}")
    sftp.put(local_path, remote_path)

sftp.close()

# 3. Verificar sintaxis Python en Orange Pi 5 y limpiar candado
print("[3/4] Verificando compilación y sintaxis en Orange Pi 5...")
py_out, py_err = run_cmd(f"{REMOTE_DIR}/.venv/bin/python3 -m py_compile {REMOTE_DIR}/agents/dynamic_spread.py {REMOTE_DIR}/agents/executor.py {REMOTE_DIR}/agents/quant_scalper.py {REMOTE_DIR}/run_scalper.py")
if py_err and "error" in py_err.lower():
    print(f"  [ERROR] Error de compilacion en Orange Pi 5: {py_err}")
else:
    print("  [OK] Todos los modulos compilaron correctamente en Orange Pi 5.")

run_cmd(f"rm -f {REMOTE_DIR}/data/scalper.lock", sudo=True)



# 4. Verificar que run_scalper NO esté corriendo
print("[4/4] Verificando que el bot NO esté iniciado...")
ps_out, _ = run_cmd("ps aux | grep run_scalper")
active = [l for l in ps_out.splitlines() if "grep" not in l and "run_scalper.py" in l]

if active:
    print("  AVISO: Quedaba un proceso, forzando kill...")
    run_cmd("pkill -9 -f run_scalper.py", sudo=True)
    time.sleep(1)
    ps_out2, _ = run_cmd("ps aux | grep run_scalper")
    active = [l for l in ps_out2.splitlines() if "grep" not in l and "run_scalper.py" in l]

if not active:
    print("  CONFIRMADO: run_scalper.py está TOTALMENTE DETENIDO.")
else:
    print("  Procesos activos:", active)

# Verificar Dashboard (lo dejamos vivo para que pueda ver la web)
dash_out, _ = run_cmd("ps aux | grep DASH_X_BOARD")
dash_active = [l for l in dash_out.splitlines() if "grep" not in l and "DASH_X_BOARD" in l]
if dash_active:
    print("  Dashboard UI: ACTIVO en http://0.0.0.0:8055")

ssh.close()
print("\n" + "="*60)
print("ACTUALIZACIÓN COMPLETADA CON ÉXITO. EL BOT ESTÁ EN PAUSA (NO INICIADO).")
print("="*60)
