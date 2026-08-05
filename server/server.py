"""
server/server.py - Server truyen file: GD1 co ban -> GD2 da client + giao thuc LOP (proto2).

KE THUA GD1: dung lai read_exact (qua proto2.recv_frame), y tuong chunk +
checksum, mo hinh accept loop. MO RONG:
  - R2.1: thread-per-client, Lock cho state chung, Semaphore gioi han so client,
          giai phong tai nguyen khi client ngat.
  - R2.3: moi user co thu muc rieng storage/<username>/, chan truy cap cheo.
  - R2.4: nhan/gui chunk theo offset (nen tang cho resume).
  - R2.7: vuot MAX_CLIENTS -> tra ERROR SERVER_FULL; trung ten file -> ERROR.

Nguoi phu trach: Nguoi A. Giao thuc: docs/PROTOCOL.md.
"""
import argparse
import os
import socket
import threading
import time

from common import proto2 as p
from common.throttle import Throttle
from common.fileops import compute_checksum  # tai dung ham bam GD1 (R1.3)

STORAGE_ROOT = "storage"
LOG_FILE = os.path.join("docs", "server.log")
CHUNK_SIZE = 65536
MAX_CLIENTS = 10  # R2.7: gioi han so client dong thoi
RATE_LIMIT = 0    # R2.6: gioi han toc do gui download (byte/giay), 0 = khong gioi han

_client_slots = threading.Semaphore(MAX_CLIENTS)
_state_lock = threading.Lock()   # bao ve _next_user_id + _file_locks (R2.1)
_log_lock = threading.Lock()     # bao ve ghi file log
_next_user_id = 1
_file_locks = {}                 # filepath -> Lock (chan 2 luong ghi cung 1 file)


def _log(line):
    print(line)
    with _log_lock:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def _get_file_lock(path):
    with _state_lock:
        lk = _file_locks.get(path)
        if lk is None:
            lk = threading.Lock()
            _file_locks[path] = lk
        return lk


def _user_dir(username):
    d = os.path.join(STORAGE_ROOT, username)
    os.makedirs(d, exist_ok=True)
    return d


def _safe_path(username, filename):
    """Chan path traversal + ghep TRONG thu muc rieng cua user (R2.3)."""
    name = os.path.basename((filename or "").strip())
    if not name or name in (".", ".."):
        raise ValueError("ten file khong hop le")
    return os.path.join(_user_dir(username), name)


def _send(conn, opcode, uid, payload=b""):
    conn.sendall(p.pack_frame(opcode, uid, payload))


def _err(conn, uid, code, msg=""):
    _send(conn, p.ERROR, uid, p.enc_error(code, msg))


# --------------------------- Xu ly tung opcode ---------------------------

def handle_login(conn, payload):
    global _next_user_id
    username = p.dec_login(payload).strip()
    if not username:
        _err(conn, 0, p.ERR_BAD_NAME, "username rong")
        return None
    with _state_lock:
        uid = _next_user_id
        _next_user_id += 1
    _user_dir(username)  # tao storage/<username>/
    _send(conn, p.ACK, uid, p.enc_ack(p.LOGIN, uid))  # next_offset = user_id cap phat
    return username, uid


def handle_file_list(conn, uid, username):
    d = _user_dir(username)
    items = [(n, os.path.getsize(os.path.join(d, n)))
             for n in os.listdir(d)
             if os.path.isfile(os.path.join(d, n)) and not n.endswith(".part")]
    _send(conn, p.FILE_LIST_RESP, uid, p.enc_file_list_resp(items))
    return 0


def handle_upload(conn, uid, username, payload):
    name, total_size, _off = p.dec_file_upload(payload)
    final = _safe_path(username, name)
    part = final + ".part"
    lk = _get_file_lock(final)
    with lk:  # serialize ghi cung 1 file (R2.3: khong hong du lieu)
        have = os.path.getsize(part) if os.path.exists(part) else 0
        # Trung ten: file hoan chinh da co va client bat dau moi -> tu choi (R2.7)
        if have == 0 and os.path.exists(final):
            _err(conn, uid, p.ERR_FILE_EXISTS, "file da ton tai")
            return 0
        _send(conn, p.ACK, uid, p.enc_ack(p.FILE_UPLOAD, have))  # bao offset da co (R2.4)
        received = have
        mode = "r+b" if os.path.exists(part) else "wb"
        with open(part, mode) as f:
            while received < total_size:
                op, _u, pl = p.recv_frame(conn)
                if op != p.FILE_CHUNK:
                    _err(conn, uid, p.ERR_BAD_NAME, "mong doi FILE_CHUNK")
                    return received - have
                offset, data = p.dec_file_chunk(pl)
                f.seek(offset)          # offset di kem moi chunk -> ghi dung vi tri
                f.write(data)
                received = max(received, offset + len(data))
        os.replace(part, final)  # du byte -> doi ten thanh file that (chot resume)
    _send(conn, p.ACK, uid, p.enc_ack(p.FILE_CHUNK, total_size))  # next_offset==total => xong
    _send(conn, p.FILE_CHECKSUM, uid, p.enc_checksum(compute_checksum(final)))  # R1.3
    return total_size - have


def handle_download(conn, uid, username, payload):
    name, offset = p.dec_file_download(payload)
    fp = _safe_path(username, name)
    if not os.path.isfile(fp):
        _err(conn, uid, p.ERR_NOT_FOUND, "khong thay file")
        return 0
    total = os.path.getsize(fp)
    _send(conn, p.ACK, uid, p.enc_ack(p.FILE_DOWNLOAD, total))  # bao tong kich thuoc truoc
    sent = 0
    th = Throttle(RATE_LIMIT)        # R2.6: gioi han toc do gui phia server
    with open(fp, "rb") as f:
        f.seek(offset)               # resume: bat dau tu offset client yeu cau
        pos = offset
        while True:
            data = f.read(CHUNK_SIZE)
            if not data:
                break
            _send(conn, p.FILE_CHUNK, uid, p.enc_file_chunk(pos, data))
            th.consume(len(data))
            pos += len(data)
            sent += len(data)
    _send(conn, p.ACK, uid, p.enc_ack(p.FILE_CHUNK, total))  # chot da gui xong
    _send(conn, p.FILE_CHECKSUM, uid, p.enc_checksum(compute_checksum(fp)))  # R1.3
    return sent


def handle_delete(conn, uid, username, payload):
    fp = _safe_path(username, p.dec_filename(payload))
    if os.path.isfile(fp):
        os.remove(fp)
        _send(conn, p.ACK, uid, p.enc_ack(p.FILE_DELETE, 0))
    else:
        _err(conn, uid, p.ERR_NOT_FOUND, "khong thay file")
    return 0


def handle_client(conn, addr):
    username, uid = None, 0
    try:
        while True:
            opcode, _fuid, payload = p.recv_frame(conn)
            start = time.time()
            size = 0
            try:
                if opcode == p.LOGIN:
                    res = handle_login(conn, payload)
                    if res:
                        username, uid = res
                elif opcode == p.LOGOUT:
                    break
                elif username is None:
                    _err(conn, 0, p.ERR_NOT_LOGGED, "can LOGIN truoc")
                elif opcode == p.FILE_LIST:
                    size = handle_file_list(conn, uid, username)
                elif opcode == p.FILE_UPLOAD:
                    size = handle_upload(conn, uid, username, payload)
                elif opcode == p.FILE_DOWNLOAD:
                    size = handle_download(conn, uid, username, payload)
                elif opcode == p.FILE_DELETE:
                    size = handle_delete(conn, uid, username, payload)
                else:
                    _err(conn, uid, p.ERR_BAD_NAME, "opcode la")
            except ValueError:
                _err(conn, uid, p.ERR_BAD_NAME, "ten file khong hop le")
            elapsed = time.time() - start
            speed = (size / elapsed / 1024) if elapsed > 0 and size else 0
            _log(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {addr[0]} | user={username} "
                 f"| op=0x{opcode:02X} | {elapsed:.3f}s | {speed:.1f} KB/s")
    except ConnectionError:
        print(f"{addr} ngat ket noi")
    except Exception as e:
        print(f"Loi phuc vu {addr}: {e!r}")
    finally:
        conn.close()


def _serve_then_release(conn, addr):
    try:
        handle_client(conn, addr)
    finally:
        _client_slots.release()  # R2.1: giai phong slot khi client roi di


def serve_forever(sock):
    """Vong accept + gioi han so client (dung cho ca main lan test)."""
    while True:
        try:
            conn, addr = sock.accept()
        except OSError:
            break  # sock da dong -> dung server
        if not _client_slots.acquire(blocking=False):
            # R2.7: vuot MAX_CLIENTS -> tu choi kem ma loi, KHONG crash
            try:
                _err(conn, 0, p.ERR_SERVER_FULL, "server day")
            finally:
                conn.close()
            continue
        threading.Thread(target=_serve_then_release, args=(conn, addr), daemon=True).start()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=65000)
    args = parser.parse_args()
    os.makedirs(STORAGE_ROOT, exist_ok=True)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((args.host, args.port))
        s.listen(16)
        print(f"[GD2] Server da luong lang nghe {args.host}:{args.port} (toi da {MAX_CLIENTS} client)")
        serve_forever(s)


if __name__ == "__main__":
    main()
