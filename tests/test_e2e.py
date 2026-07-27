"""
Test end-to-end KHONG can 2 terminal that: dung server that chay trong 1
luong rieng, cho client that upload/download file, roi so checksum ca 3 ban
(goc / tren server / tai ve).

Bao trum: R1.1 (3 lenh chay), R1.2 (chunk + framing, file nhieu chunk),
R1.3 (checksum khop 2 dau).

Chay (tu thu muc goc project):
    python -m unittest tests.test_e2e -v
"""
import os
import socket
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from common.fileops import compute_checksum  # noqa: E402
from server import server as srv  # noqa: E402
from client import client as cli  # noqa: E402


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self._old_cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp()
        os.chdir(self.tmp)  # client luu download vao ./downloads theo cwd
        # Tro storage + log vao thu muc tam (duong dan tuyet doi -> khong dua cwd)
        srv.STORAGE_DIR = os.path.join(self.tmp, "storage")
        srv.LOG_FILE = os.path.join(self.tmp, "server.log")
        os.makedirs(srv.STORAGE_DIR, exist_ok=True)

        self.srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv_sock.bind(("127.0.0.1", 0))
        self.port = self.srv_sock.getsockname()[1]
        self.srv_sock.listen(1)

        def serve():
            conn, addr = self.srv_sock.accept()
            srv.handle_client(conn, addr)

        self.t = threading.Thread(target=serve, daemon=True)
        self.t.start()

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect(("127.0.0.1", self.port))

    def tearDown(self):
        try:
            self.sock.close()
        except OSError:
            pass
        self.srv_sock.close()
        os.chdir(self._old_cwd)

    def _make_file(self, name, size):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(os.urandom(size))
        return path

    def test_upload_download_roundtrip(self):
        # 2 kich thuoc: nho (<1KB) va vua (~2MB -> di qua NHIEU chunk 64KB)
        small = self._make_file("small.bin", 500)
        medium = self._make_file("medium.bin", 2_000_000)

        for f in (small, medium):
            cli.cmd_upload(self.sock, f)
        for f in (small, medium):
            cli.cmd_download(self.sock, os.path.basename(f))

        for f in (small, medium):
            name = os.path.basename(f)
            orig = compute_checksum(f)
            on_server = compute_checksum(os.path.join(srv.STORAGE_DIR, name))
            downloaded = compute_checksum(os.path.join(self.tmp, "downloads", name))
            self.assertEqual(orig, on_server, f"{name}: file tren server khong khop goc")
            self.assertEqual(orig, downloaded, f"{name}: file tai ve khong khop goc")


if __name__ == "__main__":
    unittest.main()
