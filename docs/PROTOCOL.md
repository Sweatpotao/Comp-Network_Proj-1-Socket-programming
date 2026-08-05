# Đặc tả giao thức Giai đoạn 2 (mini-RFC)

Giao thức tầng ứng dụng tự thiết kế, chạy trên **TCP**. Cấu trúc
**Length–Opcode–Payload**, có tiền tố độ dài (length-prefixed) để tự giải quyết
vấn đề *message boundary* của TCP (đã gặp ở Giai đoạn 1).

Cài đặt tham chiếu: [`common/proto2.py`](../common/proto2.py) — dùng chung cho cả
server và client (một nguồn sự thật duy nhất).

---

## 1. Cấu trúc khung gói tin (frame)

```
 byte:  0        4         6          8                         4+LENGTH
        +--------+---------+----------+--------------------------+
        | LENGTH | OPCODE  | USER_ID  | PAYLOAD                  |
        | 4 byte | 2 byte  | 2 byte   | do dai bien doi          |
        +--------+---------+----------+--------------------------+
```

- Mọi trường số nguyên dùng **big-endian (network byte order)**.
- **`LENGTH`** = số byte của `OPCODE + USER_ID + PAYLOAD` — **không** tính 4 byte của chính LENGTH.
- **`USER_ID`** = mã định danh server cấp cho user sau khi `LOGIN` (bằng `0x0000` khi chưa đăng nhập).
- **`PAYLOAD`** là **byte thô**. Với dữ liệu file nhị phân, tuyệt đối không xử lý bằng hàm chuỗi dừng sớm ở byte `0x00`.

---

## 2. Bảng Opcode

| Tên | Hex | Chiều | Payload |
|---|---|---|---|
| `LOGIN` | `0x01` | Client → Server | `username` (UTF-8) |
| `LOGOUT` | `0x02` | Client → Server | rỗng |
| `FILE_LIST` | `0x10` | Client → Server | rỗng |
| `FILE_LIST_RESP` | `0x11` | Server → Client | lặp `{ name_len(2) + name + size(8) }` |
| `FILE_UPLOAD` | `0x12` | Client → Server | `name_len(2) + name + total_size(8) + offset(8)` |
| `FILE_DOWNLOAD` | `0x13` | Client → Server | `name_len(2) + name + offset(8)` |
| `FILE_CHUNK` | `0x14` | Client ↔ Server | `offset(8) + data` |
| `FILE_DELETE` | `0x15` | Client → Server | `name` (UTF-8) |
| `ACK` | `0x20` | Server → Client | `acked_opcode(2) + next_offset(8)` |
| `FILE_CHECKSUM` | `0x21` | Server → Client | SHA-256 (chuỗi hex 64 byte) của cả file — để đối chiếu toàn vẹn (R1.3) |
| `ERROR` | `0xFF` | Server → Client | `code(2) + message` (UTF-8) |

## 3. Mã lỗi (2 byte đầu của payload `ERROR`)

| Mã | Tên | Ý nghĩa |
|---|---|---|
| `0x0001` | `NOT_FOUND` | File không tồn tại |
| `0x0002` | `BAD_NAME` | Tên file rỗng / không hợp lệ |
| `0x0003` | `SERVER_FULL` | Vượt số client tối đa |
| `0x0004` | `NOT_LOGGED` | Chưa `LOGIN` mà đã thao tác file |
| `0x0005` | `FILE_EXISTS` | Upload trùng tên (theo chính sách từ chối) |

---

## 4. Định dạng payload từng loại (chi tiết byte)

| Opcode | Trường | Kích thước | Ý nghĩa |
|---|---|---|---|
| `FILE_UPLOAD` | `name_len` | 2 | độ dài tên file |
| | `name` | `name_len` | tên file (UTF-8) |
| | `total_size` | 8 | tổng kích thước file |
| | `offset` | 8 | vị trí byte bắt đầu gửi (0 nếu từ đầu) |
| `FILE_DOWNLOAD` | `name_len` + `name` | 2 + n | tên file |
| | `offset` | 8 | byte yêu cầu tải tiếp (resume) |
| `FILE_CHUNK` | `offset` | 8 | vị trí byte đầu của chunk trong file |
| | `data` | biến đổi | dữ liệu nhị phân thô |
| `ACK` | `acked_opcode` | 2 | opcode được xác nhận |
| | `next_offset` | 8 | byte tiếp theo server cần / đã có |
| `FILE_LIST_RESP` | (lặp) `name_len`+`name`+`size` | 2+n+8 | mỗi file một mục |

---

## 5. Luồng UPLOAD — chia làm 2 loại gói

Để không lặp lại tên file trong mỗi gói, upload tách:
1. **`FILE_UPLOAD`** — gói *mở đầu*, mang metadata: tên, tổng kích thước, offset.
2. **`FILE_CHUNK`** — các gói *dữ liệu*, chỉ mang `offset + data`. Nhờ offset đi
   kèm mỗi chunk, server ghi đúng vị trí — đây cũng là chìa khóa của resume.

```
Client                          Server
  | --- FILE_UPLOAD(name,size,0) --->  | (kiem tra file do dang)
  | <-- ACK(FILE_UPLOAD, next_off) --- |
  | --- FILE_CHUNK(off, data) ------->  | ghi tai off
  | --- FILE_CHUNK(off, data) ------->  | ...
  | --- FILE_CHUNK(off, data) ------->  |
  | <-- ACK(FILE_CHUNK, total_size) --- | (next_offset==total => hoan tat)
```

### Ví dụ hex dump — gói `FILE_UPLOAD` mở đầu

Upload `data.bin`, `total_size = 10_000_000 (0x989680)`, `offset = 0`, `USER_ID = 0x0007`.

```
00 00 00 1E   LENGTH  = 30  (= 2 opcode + 2 user + 26 payload)
00 12         OPCODE  = 0x0012 (FILE_UPLOAD)
00 07         USER_ID = 0x0007
00 08         name_len = 8
64 61 74 61 2E 62 69 6E                "data.bin"
00 00 00 00 00 98 96 80                total_size = 10,000,000
00 00 00 00 00 00 00 00                offset = 0
```

Server đáp `ACK`:
```
00 00 00 0E   LENGTH  = 14
00 20         OPCODE  = 0x0020 (ACK)
00 07         USER_ID = 0x0007
00 12         acked_opcode = 0x0012 (FILE_UPLOAD)
00 00 00 00 00 00 00 00                next_offset = 0  (server chua co byte nao)
```

Một gói `FILE_CHUNK` 4 KB: `LENGTH = 2 + 2 + (8 + 4096) = 4108 = 0x100C`.

### 5b. Đăng nhập (LOGIN)

`LOGIN(username)` → server tạo `storage/<username>/`, cấp một `USER_ID` và trả về
qua `ACK(acked_opcode=LOGIN, next_offset=USER_ID)`. Client dùng `USER_ID` này cho
các gói sau. Thao tác file **trước khi** LOGIN → `ERROR(NOT_LOGGED)`.

### 5c. Luồng DOWNLOAD

```
Client                             Server
  | --- FILE_DOWNLOAD(name, off) --->  | khong co file -> ERROR(NOT_FOUND)
  | <-- ACK(FILE_DOWNLOAD, total) ---  | bao tong kich thuoc file
  | <-- FILE_CHUNK(off, data) -------  | doc tu off, gui tung chunk
  | <-- FILE_CHUNK(off, data) -------  | ...
  | <-- ACK(FILE_CHUNK, total) ------  | chot da gui xong
```

Client dùng `total` (từ ACK đầu) để hiện % tiến trình, và đọc `FILE_CHUNK` tới khi
gặp `ACK` cuối thì dừng. `off` trong `FILE_DOWNLOAD` > 0 dùng để **resume tải về**.

---

## 6. Resume (đứt kết nối giữa chừng)

Giả sử server đã nhận 6,000,000 byte thì rớt mạng. Client kết nối lại, gửi lại
`FILE_UPLOAD` mở đầu. Server kiểm tra file dở dang, trả `next_offset` đã có:

```
ACK: acked_opcode = 0x0012, next_offset = 0x00000000005B8D80  (6,000,000)
```

Client `seek(6,000,000)` và gửi tiếp `FILE_CHUNK` từ offset đó — **không** truyền
lại 6 MB đầu.

---

## 7. Ba nguyên tắc then chốt

1. **`offset` đi kèm MỌI `FILE_CHUNK`** — không dựa vào thứ tự đến (vì có thể ghi lại sau resume).
2. Trường **`data` là byte thô** — không dùng hàm chuỗi dừng ở `0x00`.
3. Server chốt bằng **`ACK` cuối có `next_offset == total_size`** để hai bên biết đã
   truyền xong **trước khi** so khớp checksum.
