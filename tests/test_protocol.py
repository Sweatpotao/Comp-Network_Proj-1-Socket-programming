"""
Test framing bang socket.socketpair() - khong can server/client that.

Chay:
    python -m unittest tests.test_protocol -v
(chay tu thu muc goc cua project)
"""
import socket
import sys
import os
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from common.protocol import send_framed, recv_framed  # noqa: E402


class TestFraming(unittest.TestCase):
    def setUp(self):
        self.sock_a, self.sock_b = socket.socketpair()

    def tearDown(self):
        self.sock_a.close()
        self.sock_b.close()

    def test_roundtrip_simple(self):
        send_framed(self.sock_a, b"hello world")
        self.assertEqual(recv_framed(self.sock_b), b"hello world")

    def test_roundtrip_empty(self):
        send_framed(self.sock_a, b"")
        self.assertEqual(recv_framed(self.sock_b), b"")

    def test_multiple_messages_in_sequence(self):
        # Day chinh la test case chung minh framing giai quyet dung
        # van de "TCP khong giu ranh gioi goi tin" (R1.2) - 2 message
        # gui lien tiep khong bi tron vao nhau khi nhan.
        send_framed(self.sock_a, b"first")
        send_framed(self.sock_a, b"second")
        self.assertEqual(recv_framed(self.sock_b), b"first")
        self.assertEqual(recv_framed(self.sock_b), b"second")

    def test_large_payload(self):
        # Mo phong 1 chunk file lon (~1MB) de chac chan read_exact()
        # xu ly dung truong hop can nhieu lan recv() moi du du lieu.
        #
        # Luu y ky thuat: voi payload lon hon buffer kernel cua socket,
        # sendall() se BLOCK cho toi khi co nguoi doc lay bot du lieu ra.
        # Vi vay phai nhan tren 1 thread rieng chay SONG SONG voi luc gui -
        # neu goi send_framed() roi moi goi recv_framed() tuan tu (khong
        # thread) se bi treo (deadlock) khi payload du lon. Day cung chinh
        # la ly do server/client that su can threading/concurrency (R2.1),
        # khong chi rieng test nay.
        payload = os.urandom(1_000_000)
        received = {}

        def receiver():
            received["data"] = recv_framed(self.sock_b)

        t = threading.Thread(target=receiver)
        t.start()
        send_framed(self.sock_a, payload)
        t.join(timeout=5)

        self.assertEqual(received.get("data"), payload)


if __name__ == "__main__":
    unittest.main()
