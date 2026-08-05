"""
client/client.py - Client truyen file: GD1 co ban -> GD2 giao thuc LOP (proto2), da tinh nang.

KE THUA GD1: mo hinh CLI, doc/ghi file theo chunk. MO RONG:
  - LOGIN bang username (moi user 1 khong gian rieng tren server).
  - R2.4: resume upload/download tu offset (khong truyen lai tu dau).
  - R2.5: hien % tien trinh thoi gian thuc.
  - R2.6: gioi han bang thong phia gui (throttle), cau hinh qua --limit.

Nguoi phu trach: Nguoi C. Giao thuc: docs/PROTOCOL.md.
"""
import argparse
import os
import socket
import sys

from common import proto2 as p
from common.throttle import Throttle
from common.fileops import compute_checksum  # tai dung ham bam GD1 (R1.3)

CHUNK_SIZE = 65536
DOWNLOAD_DIR = "downloads"


def _progress(done, total, prefix):
    """R2.5: in % de len 1 dong (dung \\r), khong xuong dong lien tuc."""
    pct = (done / total * 100) if total else 100.0
    sys.stdout.write(f"\r{prefix}: {pct:6.2f}%  ({done}/{total} byte)")
    sys.stdout.flush()
    if done >= total:
        sys.stdout.write("\n")


def cmd_login(sock, username):
    sock.sendall(p.pack_frame(p.LOGIN, 0, p.enc_login(username)))
    op, uid, pl = p.recv_frame(sock)
    if op == p.ERROR:
        print(f"LOGIN loi: {p.dec_error(pl)[1]}")
        return None
    return p.dec_ack(pl)[1]  # user_id server cap


def cmd_list(sock, uid):
    sock.sendall(p.pack_frame(p.FILE_LIST, uid, b""))
    op, _u, pl = p.recv_frame(sock)
    items = p.dec_file_list_resp(pl)
    if not items:
        print("(khong co file nao)")
    for name, size in items:
        print(f"  {name}\t{size} byte")


def cmd_upload(sock, uid, filepath, limit=0):
    if not os.path.isfile(filepath):
        print(f"Khong tim thay file: {filepath}")
        return
    name = os.path.basename(filepath)
    total = os.path.getsize(filepath)
    sock.sendall(p.pack_frame(p.FILE_UPLOAD, uid, p.enc_file_upload(name, total, 0)))
    op, _u, pl = p.recv_frame(sock)
    if op == p.ERROR:
        print(f"Server tu choi: {p.dec_error(pl)[1]}")
        return
    start = p.dec_ack(pl)[1]  # R2.4: server bao da co bao nhieu byte -> gui tiep tu do
    if start:
        print(f"(resume: server da co {start} byte)")
    th = Throttle(limit)
    with open(filepath, "rb") as f:
        f.seek(start)
        pos = start
        _progress(pos, total, "Upload")
        while pos < total:
            data = f.read(CHUNK_SIZE)
            sock.sendall(p.pack_frame(p.FILE_CHUNK, uid, p.enc_file_chunk(pos, data)))
            pos += len(data)
            th.consume(len(data))   # R2.6
            _progress(pos, total, "Upload")
    p.recv_frame(sock)  # ACK cuoi (server da nhan du)
    _op, _u, pl = p.recv_frame(sock)  # FILE_CHECKSUM tu server (R1.3)
    server_sum = p.dec_checksum(pl)
    local_sum = compute_checksum(filepath)  # SHA-256 ca file goc
    if server_sum == local_sum:
        print("Upload xong, checksum KHOP.")
        return True
    print("CANH BAO: checksum KHONG khop - file co the hong khi truyen!")
    return False


def cmd_download(sock, uid, name, limit=0):
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    local = os.path.join(DOWNLOAD_DIR, name)
    resume_from = os.path.getsize(local) if os.path.exists(local) else 0
    sock.sendall(p.pack_frame(p.FILE_DOWNLOAD, uid, p.enc_file_download(name, resume_from)))
    op, _u, pl = p.recv_frame(sock)
    if op == p.ERROR:
        print(f"Server bao loi: {p.dec_error(pl)[1]}")
        return
    total = p.dec_ack(pl)[1]
    if resume_from:
        print(f"(resume: da co {resume_from} byte)")
    th = Throttle(limit)
    done = resume_from
    _progress(done, total, "Download")
    mode = "r+b" if os.path.exists(local) else "wb"
    with open(local, mode) as f:
        while True:
            op, _u, pl = p.recv_frame(sock)
            if op == p.FILE_CHUNK:
                off, data = p.dec_file_chunk(pl)
                f.seek(off)
                f.write(data)
                done = max(done, off + len(data))
                th.consume(len(data))   # R2.6
                _progress(done, total, "Download")
            else:  # ACK cuoi -> xong
                break
    _op, _u, pl = p.recv_frame(sock)  # FILE_CHECKSUM tu server (R1.3)
    server_sum = p.dec_checksum(pl)
    local_sum = compute_checksum(local)  # SHA-256 file vua tai ve
    if server_sum == local_sum:
        print(f"Download xong: {local} (checksum KHOP).")
        return True
    print(f"Download xong: {local} - CANH BAO: checksum KHONG khop!")
    return False


def cmd_delete(sock, uid, name):
    sock.sendall(p.pack_frame(p.FILE_DELETE, uid, p.enc_filename(name)))
    op, _u, pl = p.recv_frame(sock)
    print("Da xoa." if op == p.ACK else f"Loi: {p.dec_error(pl)[1]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=65000)
    ap.add_argument("--limit", type=int, default=0,
                    help="gioi han toc do gui (byte/giay), 0=khong. Vd 512000 = 500KB/s")
    args = ap.parse_args()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.connect((args.host, args.port))
        username = input("Username: ").strip()
        uid = cmd_login(sock, username)
        if uid is None:
            return
        print(f"Da dang nhap (user_id={uid}). Lenh: "
              f"LIST | UPLOAD <file> | DOWNLOAD <ten> | DELETE <ten> | QUIT")
        while True:
            raw = input("> ").strip()
            if not raw:
                continue
            parts = raw.split(maxsplit=1)
            cmd = parts[0].upper()
            arg = parts[1] if len(parts) > 1 else ""
            if cmd == "QUIT":
                sock.sendall(p.pack_frame(p.LOGOUT, uid, b""))
                break
            elif cmd == "LIST":
                cmd_list(sock, uid)
            elif cmd == "UPLOAD" and arg:
                cmd_upload(sock, uid, arg, args.limit)
            elif cmd == "DOWNLOAD" and arg:
                cmd_download(sock, uid, arg, args.limit)
            elif cmd == "DELETE" and arg:
                cmd_delete(sock, uid, arg)
            else:
                print("Lenh khong hop le. Dung: LIST | UPLOAD <file> | DOWNLOAD <ten> | DELETE <ten> | QUIT")


if __name__ == "__main__":
    main()
