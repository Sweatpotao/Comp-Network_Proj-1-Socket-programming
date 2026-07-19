# Kế hoạch triển khai — Hệ thống truyền/nhận file qua Socket TCP

> Đồ án Mạng Máy Tính. Python (chỉ thư viện chuẩn: `socket`, `threading`,
> `hashlib`, `struct`, `selectors` nếu cần). TCP. Hai giai đoạn, GĐ2 **kế
> thừa** GĐ1 (không viết lại). Tài liệu này là bản đồ thi công — sửa gì,
> trong file nào, theo thứ tự nào, và test ra sao cho từng mã điểm.

## 0. Trạng thái hiện tại (scaffold đã có)

| File | Trạng thái | Việc còn lại |
|---|---|---|
| `common/protocol.py` | ✅ Xong, test pass | Framing 8-byte GĐ1 — giữ nguyên |
| `common/fileops.py` | ⛔ `send_file`/`receive_file` là `NotImplementedError` | **Chặn đường — làm trước tiên** |
| `server/server.py` | 🟡 LIST chạy; UPLOAD/DOWNLOAD chờ fileops; log chỉ `print`; `safe_join` sơ sài | Nhiều |
| `client/client.py` | 🟡 LIST chạy; DOWNLOAD chờ checksum server chưa gửi | Sửa lệch checksum |
| `tests/test_protocol.py` | ✅ 4 test pass | Thêm test e2e |

**Hai wire-format khác nhau — nhớ kỹ:**
- **GĐ1**: `[8-byte length][data]` (`!Q`) — kênh lệnh + truyền file tuần tự.
- **GĐ2**: `LENGTH(4) + OPCODE(2) + USER_ID(2) + PAYLOAD` (`!I` + `!HH`) — Hình 3.
  GĐ2 **dùng lại logic** (`read_exact`, đọc file theo chunk, checksum) nhưng
  **thay khung gói**; `FILE_CHUNK` mang `offset` 8-byte theo *mỗi* chunk. Tức là
  phần truyền file GĐ2 là **giao thức chunk mới**, KHÔNG gọi lại `send_file()` cũ.

---

## 1. Đường găng (làm theo đúng thứ tự phụ thuộc)

```
[A] fileops.py: send_file + receive_file        ← mở khóa UPLOAD/DOWNLOAD
      │
[B] Sửa bug checksum DOWNLOAD (server+client)    ← R1.3 cho chiều download
      │
[C] Test e2e 3 mốc file (<1KB / ~10MB / >100MB)  ← chốt GĐ1 "chạy được"
      │
[D] Log ra file (R1.4) + safe_join cứng (R1.5) + báo lỗi (R1.1)
      │
[E] Báo cáo GĐ1 (R1.6)  ── HẾT GIAI ĐOẠN 1 ──  tag v1.0-stage1
      │
[F] Tầng giao thức GĐ2: proto2.py (LOP + opcode + codec payload) + PROTOCOL.md
      │
[G] Server đa luồng + login + storage/<user>/ (R2.1, R2.3)
      │
[H] Resume offset-based (R2.4)  ← phần khó nhất
      │
[I] Progress (R2.5) + Throttle (R2.6) + Edge cases (R2.7)
      │
[J] Script tải 10+ client + báo cáo GĐ2
```

Nguyên tắc: **không nhảy sang GĐ2 khi [C] chưa qua** — đề ghi rõ GĐ1 không đạt
LIST/UPLOAD/DOWNLOAD thì GĐ2 không được chấm.

---

## 2. Giai đoạn 1 — chi tiết theo file

### 2.1 `common/fileops.py` — [A] (chặn đường)

Hoàn thiện đúng docstring đã có. Bản phác:

```python
def send_file(sock, filepath, chunk_size=DEFAULT_CHUNK_SIZE) -> tuple[str, int]:
    sha = hashlib.sha256(); total = 0
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(chunk_size)      # KHÔNG f.read() cả file (R1.2)
            if not chunk:
                break
            send_framed(sock, chunk)        # mỗi chunk 1 frame 8-byte
            sha.update(chunk); total += len(chunk)
    send_framed(sock, b"")                  # frame rỗng = báo hết file
    return sha.hexdigest(), total

def receive_file(sock, filepath) -> tuple[str, int]:
    sha = hashlib.sha256(); total = 0
    with open(filepath, "wb") as f:
        while True:
            chunk = recv_framed(sock)       # ConnectionError nếu đứt giữa chừng
            if chunk == b"":
                break
            f.write(chunk); sha.update(chunk); total += len(chunk)
    return sha.hexdigest(), total
```

> Đổi return thành `(checksum, size)` để `log_session` có đủ số byte tính tốc độ
> (R1.4). Cập nhật lại chỗ gọi ở server/client cho khớp tuple này.

### 2.2 `server/server.py`

- **[B] `handle_download`** — sau `send_file()`, **gửi thêm checksum** để client đối chiếu:
  ```python
  send_framed(conn, b"OK")
  checksum, size = send_file(conn, filepath)
  send_framed(conn, checksum.encode())        # <-- thêm dòng này (bug đã biết)
  return size
  ```
- **[B] `handle_upload`** — trả về `size` để log; giữ nguyên gửi checksum về client.
- **[D] `safe_join` (R1.5)** — chặn tên rỗng/toàn khoảng trắng/không hợp lệ:
  ```python
  def safe_join(filename):
      name = os.path.basename((filename or "").strip())
      if not name or name in (".", ".."):
          raise ValueError("Tên file không hợp lệ")
      return os.path.join(STORAGE_DIR, name)
  ```
  Bắt `ValueError` trong handler → `send_framed(conn, b"ERROR:BAD_NAME")`, không sập.
- **[D] `log_session` (R1.4)** — ghi ra **file thật** (vd `server.log`) theo dòng
  dễ parse, ngoài `print`. Cho `handler` trả về `size` để tính KB/s:
  ```
  2026-07-16 14:03:12 | 127.0.0.1 | UPLOAD report.pdf | 1.234s | 8123.5 KB/s | OK
  ```
  Dùng `logging` module hoặc mở file append thủ công (khóa `Lock` khi lên GĐ2).
- **[D] Báo lỗi (R1.1)** — nhánh `else` đã trả `ERROR:UNKNOWN_COMMAND`; bổ sung
  trường hợp thiếu tham số (`UPLOAD` không có tên) trả `ERROR:MISSING_ARG`.
- Accept loop **giữ nguyên** — đã quay lại `accept()` sau mỗi client (R1.1 ✓).

### 2.3 `client/client.py`

- **[B] `cmd_download`** — nhận checksum server gửi và so sánh (giống `cmd_upload`):
  ```python
  local_checksum, _ = receive_file(sock, local_path)
  server_checksum = recv_framed(sock).decode()
  print("checksum khớp." if local_checksum == server_checksum
        else "CẢNH BÁO: checksum KHÔNG khớp!")
  ```
- `cmd_upload` — cập nhật cho khớp return tuple `(checksum, size)`.

### 2.4 Cấu hình & test

- Cấu hình cổng: `--host/--port` (argparse) đã đủ ý "tham số dòng lệnh". Có thể
  thêm `config.ini` tùy chọn nhưng không bắt buộc cho GĐ1.
- **[C] Test e2e** — tạo file 3 kích cỡ rồi upload↔download, so checksum:
  ```
  fsutil file createnew big.bin 120000000   # Windows: tạo file >100MB
  ```
  Theo dõi RAM tiến trình server khi truyền file lớn (Task Manager) để chứng minh
  không load cả file vào bộ nhớ (R1.2 – 0,2đ).

---

## 3. Giai đoạn 2 — chi tiết theo file

### 3.1 `common/proto2.py` (MỚI) — [F] tầng Length–Opcode–Payload

```python
from common.protocol import read_exact       # kế thừa hàm cũ

LOGIN, LOGOUT = 0x01, 0x02
FILE_LIST, FILE_LIST_RESP = 0x10, 0x11
FILE_UPLOAD, FILE_DOWNLOAD, FILE_CHUNK, FILE_DELETE = 0x12, 0x13, 0x14, 0x15
ACK, ERROR = 0x20, 0xFF

def pack_frame(opcode, user_id, payload=b""):
    body = struct.pack("!HH", opcode, user_id) + payload
    return struct.pack("!I", len(body)) + body

def recv_frame(sock):
    (length,) = struct.unpack("!I", read_exact(sock, 4))
    body = read_exact(sock, length)
    opcode, user_id = struct.unpack("!HH", body[:4])
    return opcode, user_id, body[4:]
```

**Codec payload từng loại** (byte thô — KHÔNG dùng hàm chuỗi dừng ở `0x00`):
- `FILE_UPLOAD`: `filename_len(2) + filename + total_size(8) + offset(8)`.
- `FILE_CHUNK`: `offset(8) + data`.
- `ACK`: `acked_opcode(2) + next_offset(8)`.
- `ERROR`: `code(2) + message(UTF-8)`.
- `FILE_LIST_RESP`: lặp `name_len(2)+name+size(8)`.
- `LOGIN`: `username(UTF-8)`.

### 3.2 `common/PROTOCOL.md` (MỚI) — [F] R2.2 (chấm điểm trực tiếp)

Bảng opcode + định dạng payload từng loại + **ví dụ hex dump** (mượn nguyên ví dụ
upload `data.bin` và ca resume trong phụ lục đề). Đây là tài liệu, không phải code.

### 3.3 `server/server.py` (nâng cấp) — [G][H][I]

- **[G] Đa client (R2.1)** — `thread-per-client`:
  ```python
  conn, addr = s.accept()
  threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
  ```
  - State chung (registry user đang online, khóa file đang ghi) bọc bằng `Lock`.
  - **Giới hạn số client (R2.7)**: `threading.Semaphore(MAX_CLIENTS)`; nếu đầy →
    gửi `ERROR(code=SERVER_FULL)` rồi đóng, **không** để tràn.
- **[G] Login + namespace (R2.3)** — nhận `LOGIN username` → `storage/<username>/`
  (`os.makedirs(..., exist_ok=True)`). Mọi thao tác file `safe_join` **trong thư
  mục của user đó**; `os.path.basename` chặn ghép đường dẫn đọc chéo user khác.
- **[H] Resume (R2.4)** — nhận `FILE_UPLOAD`:
  1. Ghi vào file tạm `<name>.part`. Đọc `os.path.getsize(part)` nếu đã tồn tại.
  2. Trả `ACK(acked_opcode=FILE_UPLOAD, next_offset=size_part)`.
  3. Nhận `FILE_CHUNK`, dùng `f.seek(offset); f.write(data)` (offset đi kèm chunk).
  4. Khi `next_offset == total_size` → `os.replace(part, final)` → `ACK` chốt.
  - Download resume: client gửi `FILE_DOWNLOAD name, offset`; server `seek(offset)`
    rồi phát `FILE_CHUNK` từ đó.
- **[I] Throttle (R2.6)** — lớp dùng chung cho bên gửi:
  ```python
  class Throttle:
      def __init__(self, rate_bps): self.rate=rate_bps; self.sent=0; self.t0=time.monotonic()
      def consume(self, n):
          self.sent += n
          target = self.sent / self.rate
          delay = target - (time.monotonic() - self.t0)
          if delay > 0: time.sleep(delay)
  ```
  `rate` cấu hình được (mặc định 500KB/s). Áp cho chiều server→client (download).

### 3.4 `client/client.py` (nâng cấp) — [I]

- Gửi `LOGIN` đầu phiên; encode/parse frame qua `proto2`.
- **[H] Resume upload** — gửi `FILE_UPLOAD` (name, total_size, offset=0), đọc
  `ACK.next_offset`, `open(local,"rb"); f.seek(next_offset)` rồi gửi tiếp phần thiếu.
- **[I] Progress (R2.5)** — sau mỗi chunk: `print(f"\r{sent/total*100:.1f}%", end="")`.
- **[I] Throttle upload** — client dùng `Throttle` cho chiều gửi lên.

### 3.5 `tests/load_test.py` (MỚI) — [J] R2.1

Spawn ≥10 luồng/tiến trình client cùng upload/download file khác nhau tới
`127.0.0.1`, kiểm tra tất cả checksum khớp và server không chết. Chạy vòng
connect/disconnect lặp để kiểm rò rỉ tài nguyên (0,4đ).

---

## 4. Kế hoạch test theo mã điểm

| Mã | Cách kiểm chứng |
|---|---|
| R1.1 | Kết nối/ngắt liên tục 5 lần; 3 lệnh chạy; gửi lệnh rác + thiếu tham số → nhận ERROR |
| R1.2 | Upload↔download file <1KB, ~10MB, >100MB; theo dõi RAM server khi file lớn |
| R1.3 | Checksum khớp mọi mốc; sửa cố ý 1 byte file trên server → client báo lệch |
| R1.4 | Mở `server.log`: có đủ thời điểm/IP/lệnh/thời gian/tốc độ, format nhất quán |
| R1.5 | Xóa file rồi DOWNLOAD; UPLOAD tên rỗng; Ctrl-C client giữa chừng → server vẫn sống |
| R2.1 | `load_test.py` 10+ client song song; vòng connect/disconnect; không deadlock |
| R2.2 | `PROTOCOL.md` đủ bảng opcode + payload + hex dump |
| R2.3 | 2 user upload trùng tên file → 2 bản trong 2 thư mục, không đè nhau |
| R2.4 | Kill client khi truyền file lớn → reconnect → checksum vẫn khớp bản gốc |
| R2.5 | % tăng đều tới 100% |
| R2.6 | Đặt 500KB/s; đo tốc độ thực ≤ 550KB/s (sai số ≤10%) |
| R2.7 | Upload trùng tên (chính sách đã nêu); vượt MAX_CLIENTS → ERROR, không crash |

---

## 5. Rủi ro & điểm dễ mất

- **Load cả file vào RAM** → mất R1.2 (0,2đ). Luôn `f.read(chunk_size)` trong vòng lặp.
- **Xử lý byte thô bằng hàm chuỗi** (dừng ở `0x00`) → hỏng file binary GĐ2. Chỉ thao
  tác `bytes`, không `.decode()` phần `data`.
- **Race condition GĐ2** (R2.1 chấm thẳng) → `Lock` cho log, registry, và ghi cùng file.
- **Offset không đi kèm chunk** → sai sau resume. Mỗi `FILE_CHUNK` phải tự mang offset.
- **Quên `os.replace` file .part** → file resume dở dang bị tính là hoàn tất.
- **`safe_join` hở** → user A đọc file user B (mất 0,5đ R2.3). Luôn `basename` + kẹp
  trong thư mục user.

---

## 6. Chia việc (gợi ý, linh hoạt)

- **Người A — Server**: accept/thread loop, registry, storage/<user>, logging,
  resume phía server, throttle download, giới hạn client.
- **Người B — Lõi chung**: `fileops.py`, `proto2.py` + codec payload, `PROTOCOL.md`,
  logic resume/offset (hợp đồng chung 2 phía).
- **Người C — Client**: encode/parse frame, resume phía client, progress, throttle
  upload, `load_test.py` + test e2e 3 mốc file.

> `proto2.py` + `PROTOCOL.md` là **hợp đồng chung** — cả nhóm chốt trước khi ai code
> tiếp, vì client/server phải khớp tuyệt đối từng byte.
