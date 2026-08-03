"""
Test giao thuc LOP Giai doan 2 (common/proto2.py).

Chay: python -m unittest tests.test_2_1 -v
"""
import os
import socket
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from common import proto2  # noqa: E402


class TestProto2(unittest.TestCase):
    def test_frame_roundtrip_qua_socket(self):
        a, b = socket.socketpair()
        try:
            payload = proto2.enc_file_chunk(4096, os.urandom(32))
            a.sendall(proto2.pack_frame(proto2.FILE_CHUNK, 7, payload))
            op, uid, pl = proto2.recv_frame(b)
            self.assertEqual(op, proto2.FILE_CHUNK)
            self.assertEqual(uid, 7)
            self.assertEqual(pl, payload)
        finally:
            a.close(); b.close()

    def test_khop_vi_du_data_bin_trong_de(self):
        # De bai: upload "data.bin", total=10_000_000, offset=0, USER_ID=0x0007
        # -> LENGTH phai = 0x0000001E = 30
        payload = proto2.enc_file_upload("data.bin", 10_000_000, 0)
        frame = proto2.pack_frame(proto2.FILE_UPLOAD, 0x0007, payload)
        (length,) = struct.unpack("!I", frame[:4])
        self.assertEqual(length, 30)
        # ACK vi du: LENGTH = 0x0E = 14
        ack = proto2.pack_frame(proto2.ACK, 0x0007, proto2.enc_ack(proto2.FILE_UPLOAD, 0))
        (ack_len,) = struct.unpack("!I", ack[:4])
        self.assertEqual(ack_len, 14)
        # FILE_CHUNK 4096 byte: LENGTH = 0x100C = 4108
        chunk = proto2.pack_frame(proto2.FILE_CHUNK, 0x0007, proto2.enc_file_chunk(0, b"\x00" * 4096))
        (chunk_len,) = struct.unpack("!I", chunk[:4])
        self.assertEqual(chunk_len, 4108)

    def test_upload_codec(self):
        name, total, off = proto2.dec_file_upload(proto2.enc_file_upload("bao cao.pdf", 123456, 4096))
        self.assertEqual((name, total, off), ("bao cao.pdf", 123456, 4096))

    def test_download_codec(self):
        self.assertEqual(proto2.dec_file_download(proto2.enc_file_download("a.bin", 999)), ("a.bin", 999))

    def test_ack_error_login_codec(self):
        self.assertEqual(proto2.dec_ack(proto2.enc_ack(proto2.FILE_CHUNK, 6_000_000)), (proto2.FILE_CHUNK, 6_000_000))
        self.assertEqual(proto2.dec_error(proto2.enc_error(proto2.ERR_NOT_FOUND, "khong thay")), (proto2.ERR_NOT_FOUND, "khong thay"))
        self.assertEqual(proto2.dec_login(proto2.enc_login("khanh")), "khanh")

    def test_list_resp_codec(self):
        items = [("a.txt", 10), ("anh dep.jpg", 2_000_000)]
        self.assertEqual(proto2.dec_file_list_resp(proto2.enc_file_list_resp(items)), items)

    def test_chunk_an_toan_voi_byte_0x00(self):
        # Diem then chot cua de: du lieu nhi phan chua 0x00 KHONG duoc dut som
        data = b"\x00\x01\x00\xffAB\x00"
        off, out = proto2.dec_file_chunk(proto2.enc_file_chunk(8192, data))
        self.assertEqual(off, 8192)
        self.assertEqual(out, data)


if __name__ == "__main__":
    unittest.main()
