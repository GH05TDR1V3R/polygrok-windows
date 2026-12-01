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
print(f"DESPLEGANDO DASHBOARD CYBERPUNK (8056) A ORANGE PI 5 ({HOST})...")
print("="*60)

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASS, timeout=10)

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

# 1. Matar proceso previo de DASH_CYBER_QUANT si existiera
print("[1/4] Limpiando procesos previos de puerto 8056...")
run_cmd("pkill -9 -f DASH_CYBER_QUANT.py", sudo=True)
time.sleep(1)

# 2. SFTP subir DASH_CYBER_QUANT.py
print("[2/4] Subiendo DASH_CYBER_QUANT.py...")
sftp = ssh.open_sftp()
sftp.put(os.path.join(LOCAL_DIR, "DASH_CYBER_QUANT.py"), f"{REMOTE_DIR}/DASH_CYBER_QUANT.py")
sftp.close()

# 3. Compilación
print("[3/4] Verificando compilación en Orange Pi 5...")
out, err = run_cmd(f"{REMOTE_DIR}/.venv/bin/python3 -m py_compile {REMOTE_DIR}/DASH_CYBER_QUANT.py")
if err and "error" in err.lower():
    print(f"  [ERROR] {err}")
    ssh.close()
    sys.exit(1)
print("  [OK] Compilado con éxito.")

print("[4/4] Lanzando DASH_CYBER_QUANT en puerto 8056...")
start_cmd = f"cd {REMOTE_DIR} && nohup {REMOTE_DIR}/.venv/bin/python3 DASH_CYBER_QUANT.py </dev/null >> logs/cyber_dash.log 2>&1 &"
ssh.exec_command(f"echo {PASS} | sudo -S bash -c '{start_cmd}'")
time.sleep(3)


# Comprobar estado
out, _ = run_cmd("ps aux | grep -E 'DASH_CYBER_QUANT|DASH_X_BOARD|run_scalper'")
print("\nPROCESOS ACTIVOS EN ORANGE PI 5:")
for l in out.splitlines():
    if "grep" not in l and ("DASH" in l or "run_scalper" in l):
        print("  *", l)

ssh.close()
print("\n" + "="*60)
print(f"¡DASHBOARD CYBERPUNK ACTIVO EN http://{HOST}:8056 !")
print(f"Dashboard original preservado en http://{HOST}:8055")
print("="*60)
