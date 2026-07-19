"""
Xu ly truyen file theo chunk + tinh checksum.
Nguoi phu trach: Nguoi B (Tuan 1).

Yeu cau bat buoc tu de bai:
- R1.2: KHONG duoc doc toan bo file vao RAM - dung f.read(chunk_size)
  trong vong lap, khong dung f.read() khong tham so.
- R1.2: phai test dung du 3 moc kich thuoc: <1KB, ~10MB, >100MB.
- R1.3: checksum SHA-256, tinh o ca 2 dau, phai khop 100%.

send_file()/receive_file() con thieu phan than ham (raise
NotImplementedError) - day la phan Nguoi B can hoan thien. Ham
compute_checksum() da lam mau hoan chinh, dung lam vi du cho cach
doc file theo chunk.
"""
import hashlib

from common.protocol import send_framed, recv_framed

DEFAULT_CHUNK_SIZE = 65536  # 64KB - nam trong khoang de nghi 4KB-64KB


def compute_checksum(filepath: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Tinh checksum SHA-256 cua 1 file da co san tren dia.

    Dung de nguoi nhan tu doi chieu lai file da ghi ra dia, doc lap voi
    checksum tinh duoc trong luc dang nhan tung chunk (kiem tra cheo).
    Day la vi du hoan chinh cho cach doc file theo chunk khong load het
    vao RAM - dung lam mau cho send_file() ben duoi.
    """
    sha = hashlib.sha256()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            sha.update(chunk)
    return sha.hexdigest()


def send_file(sock, filepath: str, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    """Gui file qua sock theo tung chunk, dung send_framed() cho moi chunk.

    Tra ve checksum SHA-256 (hex string) cua toan bo file da gui.

    TODO (Nguoi B) - cac buoc can lam, tuong tu compute_checksum() o tren
    nhung vua gui vua tinh checksum:
    1. Mo file o che do doc nhi phan ("rb").
    2. Vong lap: doc chunk_size byte mot lan bang f.read(chunk_size),
       gui bang send_framed(sock, chunk), cap nhat sha256 voi tung chunk.
    3. Khi doc duoc chunk rong (b"") -> het file. Gui them 1 goi rong
       (send_framed(sock, b"")) de bao hieu ket thuc cho ben nhan biet
       dung luc dung vong lap nhan (xem receive_file() ben duoi).
    4. Return sha.hexdigest().
    """
    raise NotImplementedError("Nguoi B trien khai - xem TODO trong docstring")


def receive_file(sock, filepath: str) -> str:
    """Nhan file qua sock, ghi ra filepath theo tung chunk.

    Tra ve checksum SHA-256 (hex string) cua toan bo file da nhan.

    TODO (Nguoi B):
    1. Mo file o che do ghi nhi phan ("wb").
    2. Vong lap: goi recv_framed(sock) de lay 1 chunk.
       - Neu chunk rong (b"") -> het file (dung hieu voi buoc 3 cua
         send_file() o tren), dung vong lap.
       - Nguoc lai: ghi chunk vao file (f.write(chunk)), cap nhat sha256.
    3. Return sha.hexdigest().

    Luu y: neu ket noi bi dut giua chung, recv_framed() se raise
    ConnectionError - ham nay KHONG can tu bat loi do, de loi truyen
    len cho noi goi (server.py/client.py) xu ly theo R1.5.
    """
    raise NotImplementedError("Nguoi B trien khai - xem TODO trong docstring")
