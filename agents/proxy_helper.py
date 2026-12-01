"""
Helper para gestión de proxies en entornos mixtos (Windows / Linux / DPI bypass).
Detecta automáticamente si hay un proxy local SOCKS5 activo (127.0.0.1:1080)
o una variable de entorno HTTP_PROXY válida.
"""
import os
import socket

def get_proxies():
    proxy_url = os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY") or os.getenv("ALL_PROXY")

    # Comprobar si 127.0.0.1:1080 está escuchando
    if not proxy_url:
        try:
            s = socket.create_connection(("127.0.0.1", 1080), timeout=0.2)
            s.close()
            proxy_url = "socks5h://127.0.0.1:1080"
        except Exception:
            proxy_url = None

    if proxy_url:
        return {"http": proxy_url, "https": proxy_url}
    return None
