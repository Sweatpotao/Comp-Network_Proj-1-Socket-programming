"""
Server file transfer - Giai doan 1 (don luong, TCP, 1 client/luc).
Nguoi phu trach: Nguoi A (Tuan 1).

Quan trong (R1.1): vong lap accept() phai QUAY LAI cho client tiep
theo sau khi 1 client ngat ket noi - khong duoc chi accept() mot lan
roi thoi (day la loi thuc su gap trong code mau ban dau, xem lai
phan trao doi truoc trong hoi thoai).
"""
import argparse
import os
import socket
import time

from common.protocol import send_framed, recv_framed
from common.fileops import send_file, receive_file

STORAGE_DIR = "storage"
LOG_FILE = os.path.join("docs", "server.log")


def log_session(addr, command, elapsed, size_bytes=0):
    speed_kbps = (size_bytes / elapsed / 1024) if elapsed > 0 and size_bytes else 0
    line = (f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {addr[0]} | {command} "
            f"| {elapsed:.3f}s | {speed_kbps:.1f} KB/s")
    print(line)
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def handle_list(conn):
    files = os.listdir(STORAGE_DIR)
    send_framed(conn, "\n".join(files).encode("utf-8"))
    return 0  # LIST khong truyen file -> 0 byte (cho log toc do R1.4)


def safe_join(filename: str) -> str:
    # Chan path traversal (../../) bang os.path.basename, roi kiem tra
    # ten khong rong / khong phai "." hoac ".." (R1.5: ten file rong/
    # khong hop le duoc xu ly gon gang). Neu khong hop le -> ValueError,
    # noi goi bat lai va tra ve ERROR:BAD_NAME cho client.
    name = os.path.basename((filename or "").strip())
    if not name or name in (".", ".."):
        raise ValueError("Ten file khong hop le")
    return os.path.join(STORAGE_DIR, name)


def handle_upload(conn, filename):
    filepath = safe_join(filename)
    checksum = receive_file(conn, filepath)
    send_framed(conn, checksum.encode("utf-8"))
    return os.path.getsize(filepath)  # so byte da nhan (cho log toc do R1.4)


def handle_download(conn, filename):
    filepath = safe_join(filename)
    if not os.path.isfile(filepath):
        send_framed(conn, b"ERROR:NOT_FOUND")
        return 0
    send_framed(conn, b"OK")
    checksum = send_file(conn, filepath)
    send_framed(conn, checksum.encode("utf-8"))
    return os.path.getsize(filepath)  # so byte da gui (cho log toc do R1.4)


def handle_client(conn, addr):
    print("Connected by", addr)
    try:
        while True:
            command = recv_framed(conn).decode("utf-8")
            start = time.time()

            parts = command.split(maxsplit=1)
            cmd = parts[0] if parts else ""

            size = 0
            try:
                if cmd == "LIST":
                    size = handle_list(conn)
                elif cmd == "UPLOAD" and len(parts) > 1:
                    size = handle_upload(conn, parts[1])
                elif cmd == "DOWNLOAD" and len(parts) > 1:
                    size = handle_download(conn, parts[1])
                elif cmd in ("UPLOAD", "DOWNLOAD"):
                    # Co lenh nhung THIEU ten file (R1.1: bao loi khi thieu tham so)
                    send_framed(conn, b"ERROR:MISSING_ARG")
                else:
                    send_framed(conn, b"ERROR:UNKNOWN_COMMAND")
            except ValueError:
                # safe_join tu choi ten file rong/khong hop le (R1.5)
                send_framed(conn, b"ERROR:BAD_NAME")

            log_session(addr, command, time.time() - start, size)  # co so byte -> tinh KB/s
    except ConnectionError:
        # Client dong ket noi giua chung (R1.5) - khong de exception
        # nay lam sap ca chuong trinh server, chi dong ket noi nay va
        # quay lai accept() client tiep theo.
        print(f"{addr} da ngat ket noi")
    except Exception as e:
        # Bat MOI loi con lai (vd du lieu gui len khong phai UTF-8) de mot
        # client loi khong lam sap ca server (R1.5). Van dong ket noi nay
        # roi quay lai accept() client tiep theo.
        print(f"Loi khi phuc vu {addr}: {e!r}")
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=65000)
    args = parser.parse_args()

    os.makedirs(STORAGE_DIR, exist_ok=True)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((args.host, args.port))
        s.listen(1)
        print(f"Server dang lang nghe {args.host}:{args.port}")
        while True:  # <- quan trong: quay lai accept() sau moi client (R1.1)
            conn, addr = s.accept()
            handle_client(conn, addr)  # Giai doan 1: xu ly tuan tu, 1 client/lan


if __name__ == "__main__":
    main()
