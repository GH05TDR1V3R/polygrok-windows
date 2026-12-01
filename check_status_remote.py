import paramiko
import sys

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    ssh.connect("(your IP)", username="(your username)", password="(your SSH password)", timeout=5)
except Exception as e:
    print(f"Error connecting to SSH: {e}")
    sys.exit(1)

def run(cmd):
    stdin, stdout, stderr = ssh.exec_command(cmd)
    return stdout.read().decode("utf-8", errors="replace"), stderr.read().decode("utf-8", errors="replace")

out, _ = run("ps aux | grep -E 'python|scalper|DASH'")
print("=== PROCESOS ACTIVOS EN OPI5 ===")
for line in out.splitlines():
    if "grep" not in line and "unattended" not in line:
        print(" ", line)

# The echoed value is a placeholder. Replace it with (your SSH password) only in a private copy.
out, _ = run("echo '(your SSH password)' | sudo -S grep -i 'sniper' '(your personal path)/logs/scalper.log' | tail -n 25")
print("\n=== ACTIVIDAD RECIENTE DEL SNIPER ===")
sys.stdout.buffer.write(out.encode("utf-8"))

out, _ = run("echo '(your SSH password)' | sudo -S tail -n 25 '(your personal path)/logs/scalper.log'")
print("\n=== ULTIMAS 25 LINEAS TOTALES ===")
sys.stdout.buffer.write(out.encode("utf-8"))

ssh.close()
