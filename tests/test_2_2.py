"""
Test server Giai doan 2 (server/server2.py) - drive truc tiep bang proto2,
khong can client2.py. Bao trum:
  R2.1 - >=10 client dong thoi, khong hong du lieu, giai phong tai nguyen
  R2.3 - namespace rieng /storage/<user>/, khong truy cap cheo
  R2.7 - vuot MAX_CLIENTS -> SERVER_FULL; upload trung ten -> FILE_EXISTS

Chay: python -m unittest tests.test_2_2 -v
"""
import hashlib
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from common import proto2 as p  # noqa: E402
from server import server as srv2  # noqa: E402

CHUNK = 65536


def _sha(b):
    return hashlib.sha256(b).hexdigest()


class ServerHarness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        srv2.STORAGE_ROOT = os.path.join(self.tmp, "storage")
        srv2.LOG_FILE = os.path.join(self.tmp, "server.log")
        srv2._client_slots = threading.Semaphore(srv2.MAX_CLIENTS)
        srv2._next_user_id = 1
        srv2._file_locks = {}
        os.makedirs(srv2.STORAGE_ROOT, exist_ok=True)

        self.srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv_sock.bind(("127.0.0.1", 0))
        self.port = self.srv_sock.getsockname()[1]
        self.srv_sock.listen(32)
        threading.Thread(target=srv2.serve_forever, args=(self.srv_sock,), daemon=True).start()

    def tearDown(self):
        self.srv_sock.close()

    # --- helper: 1 client noi proto2 ---
    def _conn(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect(("127.0.0.1", self.port))
        return s

    def _login(self, s, username):
        s.sendall(p.pack_frame(p.LOGIN, 0, p.enc_login(username)))
        op, uid, pl = p.recv_frame(s)
        self.assertEqual(op, p.ACK)
        return p.dec_ack(pl)[1]  # user_id

    def _upload(self, s, uid, name, data):
        total = len(data)
        s.sendall(p.pack_frame(p.FILE_UPLOAD, uid, p.enc_file_upload(name, total, 0)))
        op, _u, pl = p.recv_frame(s)  # ACK next_offset
        if op == p.ERROR:
            return p.dec_error(pl)
        pos = p.dec_ack(pl)[1]
        while pos < total:
            chunk = data[pos:pos + CHUNK]
            s.sendall(p.pack_frame(p.FILE_CHUNK, uid, p.enc_file_chunk(pos, chunk)))
            pos += len(chunk)
        op, _u, pl = p.recv_frame(s)  # ACK cuoi
        p.recv_frame(s)  # FILE_CHECKSUM (tieu thu de khung khong lech)
        return p.dec_ack(pl)[1]  # next_offset == total

    def _download(self, s, uid, name):
        s.sendall(p.pack_frame(p.FILE_DOWNLOAD, uid, p.enc_file_download(name, 0)))
        op, _u, pl = p.recv_frame(s)
        if op == p.ERROR:
            return None
        total = p.dec_ack(pl)[1]
        buf = bytearray(total)
        while True:
            op, _u, pl = p.recv_frame(s)
            if op == p.FILE_CHUNK:
                off, d = p.dec_file_chunk(pl)
                buf[off:off + len(d)] = d
            else:  # ACK cuoi
                break
        p.recv_frame(s)  # FILE_CHECKSUM (tieu thu)
        return bytes(buf)

    def _list(self, s, uid):
        s.sendall(p.pack_frame(p.FILE_LIST, uid, b""))
        op, _u, pl = p.recv_frame(s)
        self.assertEqual(op, p.FILE_LIST_RESP)
        return {name for name, _size in p.dec_file_list_resp(pl)}


class TestServer2(ServerHarness):
    def test_single_roundtrip(self):
        data = os.urandom(300_000)  # > nhieu chunk 64KB
        s = self._conn()
        uid = self._login(s, "khanh")
        self._upload(s, uid, "a.bin", data)
        self.assertIn("a.bin", self._list(s, uid))
        got = self._download(s, uid, "a.bin")
        self.assertEqual(_sha(got), _sha(data))
        s.close()

    def test_10_client_dong_thoi(self):
        # R2.1: >=10 client cung upload+download file rieng, khong hong du lieu
        results = {}
        def worker(i):
            data = os.urandom(200_000)
            s = self._conn()
            try:
                uid = self._login(s, f"user{i}")
                self._upload(s, uid, f"f{i}.bin", data)
                got = self._download(s, uid, f"f{i}.bin")
                results[i] = (_sha(got) == _sha(data))
            finally:
                s.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(len(results), 10)
        self.assertTrue(all(results.values()), f"co client hong du lieu: {results}")

    def test_namespace_rieng_khong_truy_cap_cheo(self):
        # R2.3: user B khong thay / khong tai duoc file cua user A
        sa = self._conn(); ua = self._login(sa, "alice")
        self._upload(sa, ua, "secret.txt", b"cua alice")
        sb = self._conn(); ub = self._login(sb, "bob")
        self.assertNotIn("secret.txt", self._list(sb, ub))      # B khong thay file cua A
        self.assertIsNone(self._download(sb, ub, "secret.txt"))  # B tai -> NOT_FOUND
        sa.close(); sb.close()

    def test_upload_trung_ten_bi_tu_choi(self):
        # R2.7: upload trung ten -> ERROR FILE_EXISTS
        s = self._conn(); uid = self._login(s, "khanh")
        self._upload(s, uid, "dup.bin", b"lan 1")
        res = self._upload(s, uid, "dup.bin", b"lan 2")
        self.assertEqual(res[0], p.ERR_FILE_EXISTS)  # tra ve (code, msg)
        s.close()

    def test_vuot_so_client_toi_da(self):
        # R2.7: vuot MAX_CLIENTS -> SERVER_FULL, khong crash
        srv2._client_slots = threading.Semaphore(2)  # ha xuong 2 cho de test
        a = self._conn(); self._login(a, "u1")  # giu slot 1
        b = self._conn(); self._login(b, "u2")  # giu slot 2
        c = self._conn()                          # client thu 3 -> bi tu choi
        op, _u, pl = p.recv_frame(c)
        self.assertEqual(op, p.ERROR)
        self.assertEqual(p.dec_error(pl)[0], p.ERR_SERVER_FULL)
        a.close(); b.close(); c.close()

    def test_resume_upload(self):
        # R2.4: upload dut giua chung -> reconnect -> tiep tu offset, checksum khop
        data = os.urandom(300_000)
        s = self._conn(); uid = self._login(s, "khanh")
        s.sendall(p.pack_frame(p.FILE_UPLOAD, uid, p.enc_file_upload("big.bin", len(data), 0)))
        self.assertEqual(p.dec_ack(p.recv_frame(s)[2])[1], 0)   # lan dau chua co byte nao
        s.sendall(p.pack_frame(p.FILE_CHUNK, uid, p.enc_file_chunk(0, data[:CHUNK])))
        s.close()                    # mo phong dut mang sau 1 chunk
        time.sleep(0.3)              # cho server ghi .part + giai phong lock
        s2 = self._conn(); uid2 = self._login(s2, "khanh")
        s2.sendall(p.pack_frame(p.FILE_UPLOAD, uid2, p.enc_file_upload("big.bin", len(data), 0)))
        resume_at = p.dec_ack(p.recv_frame(s2)[2])[1]
        self.assertEqual(resume_at, CHUNK)   # server da co dung 1 chunk
        pos = resume_at
        while pos < len(data):
            chunk = data[pos:pos + CHUNK]
            s2.sendall(p.pack_frame(p.FILE_CHUNK, uid2, p.enc_file_chunk(pos, chunk)))
            pos += len(chunk)
        p.recv_frame(s2)             # ACK cuoi
        p.recv_frame(s2)             # FILE_CHECKSUM
        got = self._download(s2, uid2, "big.bin")
        self.assertEqual(_sha(got), _sha(data))
        s2.close()

    def test_client_functions_e2e(self):
        # Kiem tra code client that (client.py) chay dung voi server
        from client import client as cli
        cli.DOWNLOAD_DIR = os.path.join(self.tmp, "cli_dl")
        src = os.path.join(self.tmp, "src.bin")
        data = os.urandom(250_000)
        with open(src, "wb") as f:
            f.write(data)
        s = self._conn()
        uid = cli.cmd_login(s, "nguoiC")
        self.assertIsNotNone(uid)
        self.assertTrue(cli.cmd_upload(s, uid, src, 0))       # checksum khop
        self.assertTrue(cli.cmd_download(s, uid, "src.bin", 0))
        with open(os.path.join(cli.DOWNLOAD_DIR, "src.bin"), "rb") as f:
            got = f.read()
        self.assertEqual(_sha(got), _sha(data))
        s.close()

    def test_canh_bao_checksum_lech(self):
        # R1.3: checksum khong khop -> client tra ve False (co canh bao)
        from client import client as cli
        cli.DOWNLOAD_DIR = os.path.join(self.tmp, "cli_dl2")
        src = os.path.join(self.tmp, "s2.bin")
        with open(src, "wb") as f:
            f.write(os.urandom(50_000))
        s = self._conn()
        uid = cli.cmd_login(s, "userX")
        self.assertTrue(cli.cmd_upload(s, uid, src, 0))
        real = cli.compute_checksum
        cli.compute_checksum = lambda *a, **k: "0" * 64   # mo phong file hong
        try:
            ok = cli.cmd_download(s, uid, "s2.bin", 0)
        finally:
            cli.compute_checksum = real
        self.assertFalse(ok)   # phai canh bao lech
        s.close()


if __name__ == "__main__":
    unittest.main()
