# Social Metrics API

API nhận URL Facebook, TikTok, Instagram, Threads hoặc LinkedIn, tự nhận diện nền tảng, rồi trả về nội dung bài cùng số react, comment và share.

Tài liệu tích hợp cho hệ thống khác: [docs/INTEGRATION.md](docs/INTEGRATION.md)

Ngoài `POST /v1/posts/metrics`, API còn hỗ trợ job async:
- `POST /v1/jobs/posts/metrics`
- `GET /v1/jobs/{job_id}`

Local chạy tại `http://127.0.0.1:8000`. Khi deploy, app lắng nghe `0.0.0.0` và cổng `PORT`.

## Cài đặt

```powershell
cd "D:\Tổng hợp Tool\SocialAPI"
python -m pip install -r requirements.txt
copy .env.example .env
```

Mở file `.env` và điền:

- `API_KEY`: khóa bí mật để gọi API
- `FACEBOOK_COOKIE`: cookie tài khoản Facebook của bạn, cần điền để lấy react/comment/share
- `INSTAGRAM_COOKIE`: cookie tài khoản Instagram của bạn, nên điền nếu bài bị bắt đăng nhập
- `TIKTOK_COOKIE`: tùy chọn
- `THREADS_COOKIE`: tùy chọn, chỉ cần nếu Threads bắt đăng nhập
- `LINKEDIN_COOKIE`: tùy chọn, chỉ cần nếu LinkedIn bắt đăng nhập

Nếu bạn đã có cookie Facebook trong tool tải ảnh, có thể dán cùng giá trị đó vào `FACEBOOK_COOKIE`.

Không chia sẻ file `.env`. Dùng cookie để gửi request tự động có thể làm nick bị khóa.

## Chạy API

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Kiểm tra server:

```powershell
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/health/ready
```

Vận hành, volume và backup: [docs/OPERATIONS.md](docs/OPERATIONS.md)

Benchmark giả lập:

```powershell
python scripts/benchmark_sim.py
```

Benchmark link thật chỉ chạy khi có `SOCIALAPI_LIVE_URLS`. Xem [docs/BENCHMARK.md](docs/BENCHMARK.md).

## Gọi lấy số liệu

```powershell
curl -X POST http://127.0.0.1:8000/v1/posts/metrics `
  -H "Content-Type: application/json" `
  -H "X-API-Key: doi-api-key-nay" `
  -d "{\"url\":\"https://www.tiktok.com/@user/video/123\"}"
```

Ví dụ response thành công:

```json
{
  "ok": true,
  "platform": "tiktok",
  "url": "https://www.tiktok.com/@user/video/123",
  "canonical_url": "https://www.tiktok.com/@user/video/123",
  "content": "Nội dung bài viết hoặc caption",
  "metrics": {
    "reactions": 1200,
    "comments": 34,
    "shares": 12
  }
}
```

## Test

```powershell
python -m pytest tests -q
```

Test tự động không gọi Facebook, TikTok hay Instagram thật. Sau khi điền cookie, hãy thử tay một link công khai của mỗi nền tảng.

API không giới hạn rate theo API key. Điều đó không có nghĩa là năng lực xử lý vô hạn. Concurrency nội bộ chỉ làm request chờ slot, không trả HTTP 429.
