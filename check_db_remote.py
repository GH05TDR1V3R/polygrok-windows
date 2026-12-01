import paramiko
import sys

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect("(your IP)", username="(your username)", password="(your SSH password)", timeout=5)

def run(cmd):
    stdin, stdout, stderr = ssh.exec_command(cmd)
    return stdout.read().decode("utf-8", errors="replace"), stderr.read().decode("utf-8", errors="replace")

out, err = run("cd '(your personal path)' && .venv/bin/python3 check_pnl.py")
print("=== PNL SCRIPT OUTPUT ===")
print(out)
if err:
    print("ERR:", err)

ssh.close()
