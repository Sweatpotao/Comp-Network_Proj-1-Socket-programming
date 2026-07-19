"""
Client CLI cho file transfer - Giai doan 1.
Nguoi phu trach: Nguoi C (Tuan 1).
3 lenh bat buoc theo de bai: LIST, UPLOAD <filename>, DOWNLOAD <filename>.
"""
import argparse
import os
import socket

from common.protocol import send_framed, recv_framed
from common.fileops import send_file, receive_file


def cmd_list(sock):
    send_framed(sock, b"LIST")
    result = recv_framed(sock).decode("utf-8")
    print(result if result else "(khong co file nao tren server)")


def cmd_upload(sock, filepath):
    if not os.path.isfile(filepath):
        print(f"Khong tim thay file local: {filepath}")
        return
    filename = os.path.basename(filepath)
    send_framed(sock, f"UPLOAD {filename}".encode("utf-8"))
    local_checksum = send_file(sock, filepath)  # cho toi khi Nguoi B xong fileops.py
    server_checksum = recv_framed(sock).decode("utf-8")
    if local_checksum == server_checksum:
        print("Upload xong, checksum khop.")
    else:
        print("CANH BAO: checksum khong khop giua client va server!")


def cmd_download(sock, filename):
    send_framed(sock, f"DOWNLOAD {filename}".encode("utf-8"))
    status = recv_framed(sock)
    if status != b"OK":
        print(f"Server bao loi: {status.decode('utf-8')}")
        return
    local_path = os.path.join("downloads", filename)
    os.makedirs("downloads", exist_ok=True)
    received_checksum = receive_file(sock, local_path)  # cho Nguoi B
    # TODO (Nguoi C, phoi hop Nguoi A ben server.py): hien server CHUA
    # gui checksum goc sau khi truyen file xong (xem TODO trong
    # handle_download() o server.py) nen khong co gi de doi chieu voi
    # received_checksum o day. Ca nhom can thong nhat: server gui them
    # 1 send_framed(checksum) ngay sau send_file(), roi client doc va
    # so sanh o day - dung mo hinh giong cmd_upload() ben tren (R1.3).
    print(f"Download xong: {local_path} (checksum cuc bo: {received_checksum[:12]}...)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=65000)
    args = parser.parse_args()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.connect((args.host, args.port))
        print(f"Da ket noi {args.host}:{args.port}. "
              f"Go: LIST | UPLOAD <file> | DOWNLOAD <file> | QUIT")
        while True:
            raw = input("> ").strip()
            if not raw or raw.upper() == "QUIT":
                break
            parts = raw.split(maxsplit=1)
            cmd = parts[0].upper()
            if cmd == "LIST":
                cmd_list(sock)
            elif cmd == "UPLOAD" and len(parts) > 1:
                cmd_upload(sock, parts[1])
            elif cmd == "DOWNLOAD" and len(parts) > 1:
                cmd_download(sock, parts[1])
            else:
                print("Lenh khong hop le. Dung: LIST | UPLOAD <file> | DOWNLOAD <file>")


if __name__ == "__main__":
    main()
