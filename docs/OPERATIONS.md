# Vận hành SocialAPI

## Mô hình triển khai được hỗ trợ

- Một instance ứng dụng.
- SQLite trên persistent volume.
- Không dùng Redis, Celery hay Postgres trong bản này.
- Nhiều replica với ổ đĩa riêng không chia sẻ hàng đợi. Không chạy nhiều replica rồi coi job là nhất quán.

## Volume

Gắn volume bền vào thư mục `DATA_DIR`, mặc định `data/`.

File quan trọng: `socialapi.db`, cùng các file WAL `socialapi.db-wal` và `socialapi.db-shm` nếu SQLite đang mở.

Nếu deploy lại mà không giữ volume, cache, job và idempotency mất.

## Restart

1. Process mới mở cùng file SQLite.
2. Worker chỉ phục hồi job `running` đã hết lease.
3. Job còn lease hợp lệ không bị requeue.
4. Client tiếp tục poll `job_id` đã lưu.

## Backup

1. Dừng ghi nếu có thể, hoặc dùng SQLite backup khi process đang chạy.
2. Copy `socialapi.db` và các file WAL/SHM cùng thời điểm.
3. Không copy mỗi file ở thời điểm khác nhau.

Ví dụ:

```powershell
sqlite3 data/socialapi.db ".backup data/socialapi.backup.db"
```

## Restore

1. Dừng app.
2. Thay `socialapi.db` bằng bản backup.
3. Xóa `socialapi.db-wal` và `socialapi.db-shm` cũ nếu restore từ file backup đơn.
4. Khởi động lại và kiểm tra `/health/ready`.

## Migration

Migration hiện tại là additive:

- Thêm cột lease, `next_attempt_at`, `processing_started_at`, `queue_wait_ms`, `payload_hash`.
- Thêm index claim/lease/cleanup.
- Không xóa cột cũ.

Rollback code về bản trước vẫn đọc được các cột cũ. Cột mới bị bỏ qua. Nếu cần rollback schema, dừng app, backup, rồi restore file DB trước khi nâng cấp.

## Readiness

- `GET /health`: process còn sống.
- `GET /health/ready`: database ping được và worker đang chạy. Worker chết thì HTTP 503.

## Log

Log job gồm `job_id`, platform, attempt, queue wait, processing time, cache hit/miss, error code.

Không log API key, cookie, header xác thực, signed avatar URL, caption đầy đủ hoặc HTML.

## Shutdown

Khi process dừng, worker ngừng nhận job mới. Request HTTP đang chạy bị giới hạn bởi timeout còn lại của deadline, không dùng thread timeout rồi bỏ mặc luồng.
