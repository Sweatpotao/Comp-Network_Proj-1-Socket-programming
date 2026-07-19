"""
Lop framing dung chung cho ca server va client.

Giai quyet van de "message boundary" cua TCP (R1.2 trong de bai):
TCP la giao thuc stream, 1 lan send() KHONG dam bao tuong ung dung 1
lan recv() ben nhan - co the nhan duoc nua goi, hoac nhieu goi gop lai.

Giai phap: length-prefix framing - gui truoc 8 byte bieu dien do dai
noi dung that su, ben nhan doc du 8 byte do truoc, roi doc dung so
byte noi dung da duoc khai bao.

Nguoi phu trach tuan 1: Nguoi A (da hoan thien - doc hieu + chay test
la du, khong can sua gi them tru khi ban muon doi co che framing).
"""
import struct

_HEADER_FMT = "!Q"  # unsigned long long, network byte order = 8 byte
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)


def read_exact(sock, n: int) -> bytes:
    """Doc chinh xac n byte tu socket, du phai goi recv() nhieu lan.

    TCP recv() co the tra ve it hon so byte yeu cau (short read) -
    day la ham xu ly dung truong hop do, khong duoc thay bang 1 lan
    recv(n) duy nhat.
    """
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError(
                "Peer da dong ket noi truoc khi du du lieu mong doi"
            )
        buf.extend(chunk)
    return bytes(buf)


def send_framed(sock, data: bytes) -> None:
    """Gui data kem 8-byte length prefix phia truoc."""
    sock.sendall(struct.pack(_HEADER_FMT, len(data)) + data)


def recv_framed(sock) -> bytes:
    """Nhan dung 1 'goi' da duoc gui bang send_framed().

    Raise ConnectionError neu peer dong ket noi giua chung (dung de
    server/client phat hien dung luc client ngat - R1.5).
    """
    header = read_exact(sock, _HEADER_SIZE)
    (length,) = struct.unpack(_HEADER_FMT, header)
    return read_exact(sock, length)
