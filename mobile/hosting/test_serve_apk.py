"""Pruebas locales. Ejecutar python3 -B -m unittest discover -s mobile/hosting -v."""
import hashlib
import io
import ipaddress
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import serve_apk as host


ADDRESS = ipaddress.IPv4Interface("192.168.22.18/24")
PROFILE = "246ddfb4-5e73-45ac-9c81-e2e6803c693e"


class MemorySocket:
    """Alimenta el manejador HTTP de Python sin abrir sockets en el equipo."""
    def __init__(self, request):
        self.request = request
        self.out = io.BytesIO()

    def settimeout(self, timeout):
        pass

    def makefile(self, *args):
        return io.BytesIO(self.request)

    def sendall(self, body):
        self.out.write(body)


class DownloadTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / host.APK
        self.file.write_bytes(b"APK simulado")
        self.digest = hashlib.sha256(self.file.read_bytes()).hexdigest()
        self.checksum = self.root / "SHA256SUMS"
        self.checksum.write_text(f"{self.digest}  {host.APK}\n")
        self.routes = host.verified_routes(self.root)

    def request(self, path, method="GET", current=ADDRESS):
        sock = MemorySocket(f"{method} {path} HTTP/1.0\r\n\r\n".encode())
        server = Mock(address=ADDRESS, routes=self.routes, lookup=lambda: current)
        host.Download(sock, ("192.168.22.2", 1400), server)
        return sock.out.getvalue().split(b"\r\n\r\n", 1)

    def test_apk_home_and_checksum(self):
        headers, body = self.request("/" + host.APK)
        self.assertIn(b"200 OK", headers)
        self.assertIn(b"application/vnd.android.package-archive", headers)
        self.assertIn(b"attachment", headers)
        self.assertEqual(self.file.read_bytes(), body)
        self.assertEqual(self.request("/" + host.APK, "HEAD"), [headers, b""])
        self.assertEqual(self.request("/SHA256SUMS")[1], self.checksum.read_bytes())
        self.assertIn(self.digest.encode(), self.request("/")[1])

    def test_reject_altered_files(self):
        self.file.write_bytes(b"APK nuevo sin verificar")
        with self.assertRaises(ValueError):
            host.verified_routes(self.root)
        self.assertEqual(self.request("/" + host.APK)[1], b"APK simulado")

    def test_reject_symlinks(self):
        for path in [self.file, self.checksum]:
            with self.subTest(path=path):
                real = path.rename(path.with_suffix(".real"))
                path.symlink_to(real)
                with self.assertRaises(OSError):
                    host.verified_routes(self.root)
                path.unlink()
                real.rename(path)

    def test_only_exact_routes(self):
        (self.root / "privado.txt").write_bytes(b"privado")
        for path in ("/privado.txt", "/../", "/%2e%2e", "//SHA256SUMS", "/SHA256SUMS?x=1"):
            self.assertIn(b"404", self.request(path)[0])
        self.assertIn(b"501", self.request("/" + host.APK, "POST")[0])

    def test_network_change_blocks_requests(self):
        for current in (None, ipaddress.IPv4Interface("192.168.22.77/24")):
            self.assertIn(b"503", self.request("/" + host.APK, current=current)[0])

    def test_subnet_filter(self):
        server = Mock(address=ADDRESS)
        self.assertTrue(host.Server.verify_request(server, None, ("192.168.22.200", 80)))
        self.assertFalse(host.Server.verify_request(server, None, ("192.168.23.1", 80)))

    @patch("serve_apk.subprocess.run")
    def test_private_wifi_only(self, run):
        for output in ("", "ethernet\n" + PROFILE + "\n" + str(ADDRESS),
                       "wifi\notro\n" + str(ADDRESS), "wifi\n" + PROFILE + "\n8.8.8.8/24",
                       "wifi\n" + PROFILE + "\n10.1.0.1/0"):
            run.return_value.stdout = output
            self.assertIsNone(host.current_address("wlan0", PROFILE))
        run.return_value.stdout = f"wifi\n{PROFILE}\n{ADDRESS}\n"
        self.assertEqual(host.current_address("wlan0", PROFILE), ADDRESS)
        run.side_effect = subprocess.TimeoutExpired("nmcli", 4)
        self.assertIsNone(host.current_address("wlan0", PROFILE))


if __name__ == "__main__":
    unittest.main()
