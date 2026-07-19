# Socket File Transfer — Giai đoạn 1 (khung sườn Tuần 1)

Đây là **khung sườn để bắt đầu**, không phải bài làm hoàn chỉnh — vẫn còn
nhiều việc thật sự cần làm, đánh dấu bằng comment `TODO` trong từng file.

## Trạng thái từng file

| File | Trạng thái | Ai làm |
|---|---|---|
| `common/protocol.py` | ✅ Hoàn thiện, đã test pass | Người A (chỉ cần đọc hiểu) |
| `tests/test_protocol.py` | ✅ Hoàn thiện, 4/4 test pass | — |
| `common/fileops.py` | 🔲 2 hàm cốt lõi còn `NotImplementedError` | **Người B** |
| `server/server.py` | 🟡 Khung + LIST chạy được, UPLOAD/DOWNLOAD cần fileops.py | **Người A** |
| `client/client.py` | 🟡 Khung + LIST chạy được, UPLOAD/DOWNLOAD cần fileops.py | **Người C** |

## Chạy thử ngay (LIST đã chạy được)

```bash
# Terminal 1 — từ thư mục gốc project
python -m server.server

# Terminal 2
python -m client.client
> LIST
```

## Chạy test protocol.py

```bash
python -m unittest tests.test_protocol -v
```

## Việc cần làm trong tuần (ngoài các TODO trong code)

1. **Người B**: hoàn thiện `send_file()`/`receive_file()` trong `common/fileops.py`
   — có ví dụ mẫu hoàn chỉnh ngay trong file (`compute_checksum()`) để tham khảo cách đọc file theo chunk.
2. **Người A + Người C cần thống nhất với nhau**: cơ chế checksum cho DOWNLOAD hiện
   đang **lệch giữa server và client** — `server.py` chưa gửi checksum sau khi
   truyền file xong, nhưng `client.py` đã sẵn chỗ để nhận nó. Đọc TODO trong cả 2 file
   (`handle_download()` và `cmd_download()`) rồi thống nhất cách khớp lại — nên làm
   theo đúng mô hình `UPLOAD` đã có sẵn (server tính checksum, gửi về, client so sánh).
3. **Người A**: ghi log ra file thật trong `log_session()` (R1.4), không chỉ `print()`.
4. **Người A**: rà lại `safe_join()` — mới chặn path traversal cơ bản, chưa xử lý
   tên file rỗng/không hợp lệ (R1.5).
5. **Người C**: sau khi tích hợp xong, viết thêm test end-to-end (2 terminal thật)
   cho đủ 3 mốc kích thước file: <1KB, ~10MB, >100MB.

## Một lưu ý kỹ thuật rút ra khi làm khung này

`tests/test_protocol.py` ban đầu bị treo (deadlock) khi test payload 1MB — vì
`sendall()` sẽ chặn (block) nếu payload lớn hơn buffer kernel của socket mà
không có ai đang đọc để giải phóng buffer song song. Phải nhận trên 1 thread
riêng chạy đồng thời với lúc gửi mới đúng — xem comment trong test đó.
Đây chính xác là lý do R2.1 (Giai đoạn 2) yêu cầu concurrency: **kể cả
khi chỉ có 1 client**, việc gửi và nhận vẫn cần xử lý đồng thời chứ
không thể hoàn toàn tuần tự.
