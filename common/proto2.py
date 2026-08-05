"""
common/proto2.py - Giao thuc tuy chinh Giai doan 2 (Length-Opcode-Payload).

KE THUA Giai doan 1: dung lai read_exact() cua common/protocol.py de doc du
byte tren TCP stream (van la bai toan message boundary da giai o GD1). Chi
khac o KHUNG GOI TIN: GD1 dung [8-byte length][data], GD2 dung cau truc:

    +----------+----------+-----------+---------------------------+
    | LENGTH   | OPCODE   | USER_ID   | PAYLOAD                   |
    | 4 bytes  | 2 bytes  | 2 bytes   | do dai bien doi           |
    +----------+----------+-----------+---------------------------+
    LENGTH = so byte cua (OPCODE + USER_ID + PAYLOAD), KHONG tinh 4 byte LENGTH.

Nguoi phu trach: Nguoi B (hop dong chung - server.py va client.py deu import
tu day, phai khop tuyet doi ca 2 phia). Dac ta day du: docs/PROTOCOL.md.

LUU Y QUAN TRONG (theo de bai): payload co the chua du lieu file nhi phan, nen
MOI ham o day xu ly o muc BYTE THO - tuyet doi khong dung ham chuoi C-style
dung som o byte 0x00.
"""
import struct

from common.protocol import read_exact  # <- ke thua GD1

# --- Bang opcode (dung theo de bai) ---
LOGIN          = 0x01
LOGOUT         = 0x02
FILE_LIST      = 0x10
FILE_LIST_RESP = 0x11
FILE_UPLOAD    = 0x12
FILE_DOWNLOAD  = 0x13
FILE_CHUNK     = 0x14
FILE_DELETE    = 0x15
ACK            = 0x20
FILE_CHECKSUM  = 0x21  # Server -> Client: SHA-256 (hex) de doi chieu toan ven (R1.3)
ERROR          = 0xFF

# --- Ma loi (2 byte dau cua payload ERROR) ---
ERR_NOT_FOUND    = 0x0001  # file khong ton tai
ERR_BAD_NAME     = 0x0002  # ten file rong / khong hop le
ERR_SERVER_FULL  = 0x0003  # vuot so client toi da
ERR_NOT_LOGGED   = 0x0004  # chua LOGIN ma da thao tac file
ERR_FILE_EXISTS  = 0x0005  # upload trung ten (theo chinh sach tu choi)

_LEN_FMT = "!I"    # LENGTH: 4 byte, network byte order
_OPU_FMT = "!HH"   # OPCODE(2) + USER_ID(2)


def pack_frame(opcode: int, user_id: int, payload: bytes = b"") -> bytes:
    """Dong goi 1 khung LOP hoan chinh (bytes) san sang de sendall()."""
    body = struct.pack(_OPU_FMT, opcode, user_id) + payload
    return struct.pack(_LEN_FMT, len(body)) + body


def recv_frame(sock):
    """Nhan dung 1 khung LOP. Tra ve tuple (opcode, user_id, payload).

    Raise ConnectionError neu peer dong ket noi giua chung (nho read_exact) -
    de noi goi xu ly viec client ngat (R1.5/R2.1).
    """
    (length,) = struct.unpack(_LEN_FMT, read_exact(sock, 4))
    body = read_exact(sock, length)
    opcode, user_id = struct.unpack(_OPU_FMT, body[:4])
    return opcode, user_id, body[4:]


# ===========================================================================
# Codec payload cho tung loai goi. Moi loai co enc_* (dong goi) va dec_*
# (giai ma) doi xung nhau. Tat ca thao tac o muc byte tho.
# ===========================================================================

def enc_login(username: str) -> bytes:
    """LOGIN: payload = username (UTF-8, do dai bien doi)."""
    return username.encode("utf-8")


def dec_login(payload: bytes) -> str:
    return payload.decode("utf-8")


def enc_filename(filename: str) -> bytes:
    """FILE_DELETE: payload = ten file (UTF-8)."""
    return filename.encode("utf-8")


def dec_filename(payload: bytes) -> str:
    return payload.decode("utf-8")


def enc_file_list_resp(items) -> bytes:
    """FILE_LIST_RESP: lap cac muc [name_len(2) + name + size(8)].

    items: danh sach cac (ten_file: str, kich_thuoc: int).
    """
    out = bytearray()
    for name, size in items:
        nb = name.encode("utf-8")
        out += struct.pack("!H", len(nb)) + nb + struct.pack("!Q", size)
    return bytes(out)


def dec_file_list_resp(payload: bytes):
    items, i = [], 0
    while i < len(payload):
        (nlen,) = struct.unpack("!H", payload[i:i + 2]); i += 2
        name = payload[i:i + nlen].decode("utf-8"); i += nlen
        (size,) = struct.unpack("!Q", payload[i:i + 8]); i += 8
        items.append((name, size))
    return items


def enc_file_upload(filename: str, total_size: int, offset: int) -> bytes:
    """FILE_UPLOAD (goi mo dau): filename_len(2) + filename + total_size(8) + offset(8)."""
    nb = filename.encode("utf-8")
    return struct.pack("!H", len(nb)) + nb + struct.pack("!QQ", total_size, offset)


def dec_file_upload(payload: bytes):
    (nlen,) = struct.unpack("!H", payload[:2])
    name = payload[2:2 + nlen].decode("utf-8")
    total_size, offset = struct.unpack("!QQ", payload[2 + nlen:2 + nlen + 16])
    return name, total_size, offset


def enc_file_download(filename: str, offset: int) -> bytes:
    """FILE_DOWNLOAD: filename_len(2) + filename + offset(8) (offset de resume)."""
    nb = filename.encode("utf-8")
    return struct.pack("!H", len(nb)) + nb + struct.pack("!Q", offset)


def dec_file_download(payload: bytes):
    (nlen,) = struct.unpack("!H", payload[:2])
    name = payload[2:2 + nlen].decode("utf-8")
    (offset,) = struct.unpack("!Q", payload[2 + nlen:2 + nlen + 8])
    return name, offset


def enc_file_chunk(offset: int, data: bytes) -> bytes:
    """FILE_CHUNK: offset(8) + data (byte nhi phan tho). offset di kem MOI chunk
    la chia khoa de resume + ghi dung vi tri."""
    return struct.pack("!Q", offset) + data


def dec_file_chunk(payload: bytes):
    (offset,) = struct.unpack("!Q", payload[:8])
    return offset, payload[8:]


def enc_ack(acked_opcode: int, next_offset: int) -> bytes:
    """ACK: acked_opcode(2) + next_offset(8)."""
    return struct.pack("!HQ", acked_opcode, next_offset)


def dec_ack(payload: bytes):
    return struct.unpack("!HQ", payload[:10])  # (acked_opcode, next_offset)


def enc_error(code: int, message: str = "") -> bytes:
    """ERROR: code(2) + message (UTF-8)."""
    return struct.pack("!H", code) + message.encode("utf-8")


def dec_error(payload: bytes):
    (code,) = struct.unpack("!H", payload[:2])
    return code, payload[2:].decode("utf-8")


def enc_checksum(hex_sha: str) -> bytes:
    """FILE_CHECKSUM: payload = chuoi hex SHA-256 (64 ky tu) cua ca file."""
    return hex_sha.encode("utf-8")


def dec_checksum(payload: bytes) -> str:
    return payload.decode("utf-8")
