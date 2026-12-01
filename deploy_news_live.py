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
print(f"DESPLEGANDO NEWS-EDGE (CRAWLER + JEV + GROK) A ORANGE PI 5 ({HOST})...")
print("="*60)

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASS, timeout=10)

def run_cmd(cmd, sudo=False):
    if sudo:
        cmd = f"echo {PASS} | sudo -S {cmd}"
    stdin, stdout, stderr = ssh.exec_command(cmd)
    out = stdout.read().decode('utf-8', errors='replace')
    err = stderr.read().decode('utf-8', errors='replace')
    return out, err

# 1. Detener bot actual
print("[1/5] Deteniendo proceso previo...")
run_cmd("pkill -9 -f run_scalper.py", sudo=True)
time.sleep(1)

# 2. SFTP subir archivos
print("[2/5] Subiendo archivos optimizados...")
sftp = ssh.open_sftp()
files = [
    ("config/.env", f"{REMOTE_DIR}/config/.env"),
    ("run_scalper.py", f"{REMOTE_DIR}/run_scalper.py"),
    ("agents/news_crawler.py", f"{REMOTE_DIR}/agents/news_crawler.py"),
    ("agents/dynamic_spread.py", f"{REMOTE_DIR}/agents/dynamic_spread.py"),
    ("agents/executor.py", f"{REMOTE_DIR}/agents/executor.py"),
    ("agents/quant_scalper.py", f"{REMOTE_DIR}/agents/quant_scalper.py"),
]

for local_rel, remote_path in files:
    local_path = os.path.join(LOCAL_DIR, local_rel.replace('/', os.sep))
    print(f"  * {local_rel}")
    sftp.put(local_path, remote_path)

sftp.close()

# 3. Compilación
print("[3/5] Verificando compilación en Orange Pi 5...")
out, err = run_cmd(f"{REMOTE_DIR}/.venv/bin/python3 -m py_compile {REMOTE_DIR}/agents/news_crawler.py {REMOTE_DIR}/run_scalper.py")
if err and "error" in err.lower():
    print(f"  [ERROR] {err}")
    ssh.close()
    sys.exit(1)
print("  [OK] Compilación exitosa en ARM64.")

# 4. Limpiar candado
run_cmd(f"rm -f {REMOTE_DIR}/data/scalper.lock", sudo=True)

# 5. Iniciar en background con nohup desacoplado
print("[4/5] Arrancando bot con News-Edge...")
# Al desacoplar con </dev/null y setsid o nohup, ssh no se bloquea
start_script = f"cd {REMOTE_DIR} && nohup {REMOTE_DIR}/.venv/bin/python3 run_scalper.py </dev/null >> logs/scalper.log 2>&1 &"
ssh.exec_command(f"echo {PASS} | sudo -S bash -c '{start_script}'")
time.sleep(2)

# 6. Comprobar que corre
print("[5/5] Comprobando procesos...")
out, _ = run_cmd("ps aux | grep run_scalper")
for l in out.splitlines():
    if "grep" not in l and "run_scalper" in l:
        print("  [VIVO]", l)

ssh.close()
print("\n" + "="*60)
print("¡DESPLIEGUE FINALIZADO CON ÉXITO! EL BOT OPERA CON NEWS-EDGE.")
print("="*60)
