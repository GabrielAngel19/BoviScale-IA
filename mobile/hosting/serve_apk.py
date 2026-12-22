#!/usr/bin/env python3
"""Descarga local de BoviScale Campo para una Wi-Fi configurada en NetworkManager."""
import argparse
import hashlib
import ipaddress
import os
import re
import stat
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


APK = "BoviScale-Campo.apk"
PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
POLL_SECONDS = 5


def read_regular(directory_fd, name, limit):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            raise ValueError(f"Archivo inválido: {name}")
        data = source.read(info.st_size)
        if len(data) != info.st_size or source.read(1):
            raise ValueError(f"Archivo modificado durante la lectura: {name}")
        return data


def landing(digest, size):
    return f"""<!doctype html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BoviScale Campo · Android</title>
<style>
* {{box-sizing:border-box}}
body {{background:#f6f7f1;color:#143e33;font:1rem/1.55 system-ui,sans-serif;margin:0;padding:6vh 5vw}}
main {{margin:auto;max-width:29rem}}
article {{padding:1.45rem;background:white;border:1px solid #dfe6dd;border-radius:1.5rem}}
h1 {{letter-spacing:-.05em;font-size:2rem;margin:.5rem 0 1rem}}
strong {{background:#f9e9c6;color:#704100;border-radius:1rem;font-size:.75rem;letter-spacing:.08em;padding:.3rem .75rem}}
p {{margin:0 0 1.35rem}}
a {{color:#126149}}
.button {{display:block;background:#126149;color:white;border-radius:.9rem;padding:1rem;
          font-size:1.1rem;text-align:center;font-weight:bold;text-decoration:none}}
small {{display:block;margin:.6rem 0;text-align:center}}
details {{margin:1.5rem 0 0;border-top:1px solid #dfe6dd;padding-top:1rem}}
summary {{cursor:pointer;font-weight:600}}
code {{overflow-wrap:anywhere;display:block;margin:.8rem 0}}
</style></head><body><main>
<strong>ANDROID · PRUEBAS</strong><h1>BoviScale Campo</h1>
<article><p>Registra tus bovinos, compara las estimaciones con la báscula y entrena
un ajuste para tu rancho. Una vez instalada, la app funciona sin conexión.</p>
<a class="button" href="/{APK}" download>Descargar APK</a>
<small>Android 8.0 o superior · {size / 1_000_000:.1f} MB</small>
<details><summary>Verificar la descarga</summary><code>{digest}</code>
<a href="/SHA256SUMS" download>Descargar suma SHA-256</a></details></article>
<small>Descarga desde tu computadora en la red local.</small>
</main></body></html>""".encode("utf-8")


def verified_routes(directory):
    # Una única copia verificada en memoria. Al actualizar ambos archivos, reiniciar el servicio.
    folder = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        checksum = read_regular(folder, "SHA256SUMS", 256)
        apk = read_regular(folder, APK, 100 * 1024 * 1024)
    finally:
        os.close(folder)
    digest = hashlib.sha256(apk).hexdigest()
    if checksum.rstrip(b"\r\n") != f"{digest}  {APK}".encode("ascii"):
        raise ValueError("El APK no coincide con SHA256SUMS.")
    return {
        "/": ("text/html; charset=utf-8", landing(digest, len(apk))),
        "/" + APK: ("application/vnd.android.package-archive", apk),
        "/SHA256SUMS": ("text/plain; charset=us-ascii", checksum),
    }


def current_address(interface, connection_uuid):
    """Falla en modo cerrado si falta NetworkManager, el perfil o una IP privada."""
    try:
        result = subprocess.run(
            ["/usr/bin/nmcli", "--wait", "3", "-g", "GENERAL.TYPE,GENERAL.CON-UUID,IP4.ADDRESS",
             "device", "show", interface],
            check=True, capture_output=True, text=True, timeout=4, env={"LC_ALL": "C"},
        )
        rows = result.stdout.splitlines()
        if rows[:2] != ["wifi", connection_uuid]:
            return None
        for value in rows[2:]:
            address = ipaddress.IPv4Interface(value)
            if any(address.network.subnet_of(lan) for lan in PRIVATE):
                return address
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


class Download(BaseHTTPRequestHandler):
    timeout = 12
    server_version = "BoviScale"
    sys_version = ""

    def log_message(self, *args):
        pass  # No registrar direcciones de visitantes.

    def do_HEAD(self):
        route = self.server.routes.get(self.path)
        if route is None or self.requestline.split()[1] != self.path:
            self.send_error(404)
            return
        if self.server.lookup() != self.server.address:
            self.send_error(503)
            return
        content_type, body = route
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        if self.path != "/":
            self.send_header("Content-Disposition", f'attachment; filename="{self.path[1:]}"')
        self.end_headers()
        if self.command == "GET":
            try:
                self.wfile.write(body)
            except (ConnectionError, TimeoutError):
                pass

    do_GET = do_HEAD


class Server(ThreadingHTTPServer):
    def __init__(self, address, port, routes, lookup):
        self.address, self.routes, self.lookup = address, routes, lookup
        self.slots = threading.BoundedSemaphore(6)
        super().__init__((str(address.ip), port), Download)

    def verify_request(self, request, client_address):
        return ipaddress.IPv4Address(client_address[0]) in self.address.network

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--interface", required=True)
    parser.add_argument("--connection-uuid", type=uuid.UUID, required=True)
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}", args.interface) or not 1024 <= args.port <= 65535:
        parser.error("Revisa el nombre de la interfaz y el puerto (1024 a 65535).")
    try:
        routes = verified_routes(args.directory)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    def lookup():
        return current_address(args.interface, str(args.connection_uuid))

    while True:
        address = lookup()
        if address is None:
            time.sleep(POLL_SECONDS)
            continue
        try:
            with Server(address, args.port, routes, lookup) as server:
                print(f"BoviScale Campo en http://{address.ip}:{args.port}/", flush=True)
                server.timeout = 1
                deadline = time.monotonic() + POLL_SECONDS
                while True:
                    server.handle_request()
                    if time.monotonic() >= deadline:
                        if lookup() != address:
                            print("Cambió la red. Descargas suspendidas.", flush=True)
                            break
                        deadline = time.monotonic() + POLL_SECONDS
        except OSError as error:
            print(f"No se pudo escuchar en la red local. {error}", flush=True)
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
