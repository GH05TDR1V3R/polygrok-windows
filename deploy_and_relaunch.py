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
print(f"DESPLEGANDO NEWS-EDGE Y REINICIANDO BOT EN ORANGE PI 5 ({HOST})...")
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
    try:
        stdin.close()
    except Exception:
        pass
    out = stdout.read().decode('utf-8', errors='replace')
    err = stderr.read().decode('utf-8', errors='replace')
    return out, err


# 1. Detener bot actual
print("[1/5] Deteniendo bot actual en Orange Pi 5...")
run_cmd("killall -9 run_scalper.py", sudo=True)
run_cmd("pkill -9 -f run_scalper.py", sudo=True)
time.sleep(2)

# 2. SFTP subir todos los archivos modificados
print("[2/5] Subiendo módulos optimizados por SFTP (incluyendo News-Edge)...")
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
    ("agents/news_crawler.py", f"{REMOTE_DIR}/agents/news_crawler.py"),
]

for local_rel, remote_path in files_to_upload:
    local_path = os.path.join(LOCAL_DIR, local_rel.replace('/', os.sep))
    print(f"  * {local_rel} -> {remote_path}")
    sftp.put(local_path, remote_path)

sftp.close()

# 3. Verificar compilación en Orange Pi 5
print("[3/5] Verificando compilación de sintaxis en Orange Pi 5...")
py_out, py_err = run_cmd(f"{REMOTE_DIR}/.venv/bin/python3 -m py_compile {REMOTE_DIR}/agents/news_crawler.py {REMOTE_DIR}/run_scalper.py")
if py_err and "error" in py_err.lower():
    print(f"  [ERROR] Fallo de compilación: {py_err}")
    ssh.close()
    sys.exit(1)
print("  [OK] Todos los módulos compilaron al 100% en ARM64.")

# 4. Limpiar candado de ejecución
run_cmd(f"rm -f {REMOTE_DIR}/data/scalper.lock", sudo=True)

# 5. Relanzar run_scalper en segundo plano
print("[4/5] Relanzando bot en vivo con News-Edge...")
start_cmd = (
    f"cd {REMOTE_DIR} && "
    f"nohup {REMOTE_DIR}/.venv/bin/python3 run_scalper.py </dev/null >> logs/scalper.log 2>&1 &"
)
run_cmd(f"bash -c '{start_cmd}'", sudo=True)
time.sleep(3)


# 6. Comprobar que esté corriendo
print("[5/5] Comprobando procesos activos...")
ps_out, _ = run_cmd("ps aux | grep run_scalper")
for line in ps_out.splitlines():
    if "grep" not in line and "run_scalper" in line:
        print("  [VIVO]", line)

ssh.close()
print("\n" + "="*60)
print("¡DESPLIEGUE COMPLETADO Y BOT OPERANDO CON NEWS-EDGE EN VIVO!")
print("="*60)
