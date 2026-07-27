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

    Cach lam (giong compute_checksum nhung vua gui vua bam):
    1. Mo file "rb" (nhi phan).
    2. Lap: doc chunk_size byte (f.read) -> gui send_framed(chunk) ->
       cap nhat sha256. KHONG doc ca file 1 luc (R1.2).
    3. Khi f.read tra ve b"" (het file): gui them 1 goi RONG
       (send_framed(sock, b"")) de bao "het file" cho receive_file().
    4. Tra ve sha.hexdigest() (R1.3).
    """
    sha = hashlib.sha256()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(chunk_size)   # doc tung khuc, khong load het vao RAM
            if not chunk:                # b"" -> het file
                break
            send_framed(sock, chunk)     # gui 1 khung cho khuc nay
            sha.update(chunk)            # vua gui vua bam checksum
    send_framed(sock, b"")               # goi rong = dau hieu het file
    return sha.hexdigest()


def receive_file(sock, filepath: str) -> str:
    """Nhan file qua sock, ghi ra filepath theo tung chunk.

    Tra ve checksum SHA-256 (hex string) cua toan bo file da nhan.

    Cach lam:
    1. Mo file "wb" (ghi nhi phan).
    2. Lap: recv_framed(sock) lay 1 khuc.
       - Neu la b"" (goi rong) -> het file (khop buoc 3 cua send_file),
         dung vong lap.
       - Nguoc lai: f.write(chunk) + cap nhat sha256.
    3. Tra ve sha.hexdigest() (R1.3).

    Luu y: neu ket noi dut giua chung, recv_framed() raise ConnectionError -
    ham nay KHONG bat loi do, de noi goi (server.py/client.py) xu ly (R1.5).
    """
    sha = hashlib.sha256()
    with open(filepath, "wb") as f:
        while True:
            chunk = recv_framed(sock)    # lay 1 khung
            if chunk == b"":             # goi rong -> het file
                break
            f.write(chunk)               # ghi thang xuong dia
            sha.update(chunk)            # vua ghi vua bam checksum
    return sha.hexdigest()
