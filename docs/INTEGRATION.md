# Social Metrics API — Tài liệu tích hợp

Tài liệu này dành cho hệ thống quản lý AI Ambassador và các client khác.

## Base URL

```text
https://socialapi.go.altare.global
```

```text
GET /health
```

## Xác thực

```text
X-API-Key: <API_KEY>
Content-Type: application/json
```

## Endpoint đồng bộ

Giữ nguyên cho client cũ:

```text
POST /v1/posts/metrics
```

```json
{
  "url": "https://www.tiktok.com/@tiktok/video/7106594312292453675",
  "max_age_seconds": 3600,
  "refresh": false
}
```

- `url` bắt buộc.
- `max_age_seconds` tùy chọn. Mặc định `3600`. Gửi `0` để bỏ qua cache.
- `refresh: true` bỏ qua cache và lấy mới.

Các field cũ vẫn còn: `ok`, `platform`, `url`, `canonical_url`, `content`, `metrics.reactions`, `metrics.comments`, `metrics.shares`.

## Response thành công

```json
{
  "ok": true,
  "platform": "facebook",
  "url": "https://www.facebook.com/...",
  "canonical_url": "https://www.facebook.com/...",
  "post_id": "123",
  "content": "...",
  "published_at": "2026-12-16T15:44:20Z",
  "content_type": "video",
  "video_duration_seconds": 254,
  "image_count": null,
  "visibility": "public",
  "author": {
    "id": "...",
    "name": "...",
    "profile_url": "...",
    "avatar_url": "..."
  },
  "metrics": {
    "reactions": 41,
    "comments": 7,
    "shares": 2,
    "views": null
  },
  "meta": {
    "request_id": "...",
    "fetched_at": "2026-12-20T11:00:00Z",
    "served_at": "2026-12-20T11:05:00Z",
    "cached": true,
    "cache_age_seconds": 300,
    "partial": true,
    "missing_fields": ["metrics.views"]
  }
}
```

### Quy tắc dữ liệu

- Thiếu hoặc chưa xác minh được thì `null`. Không đổi thành `0`.
- `0` chỉ khi đọc được giá trị bằng 0.
- Thời gian là ISO 8601 UTC, ví dụ `2026-12-16T15:44:20Z`.
- `published_at` chỉ lấy từ metadata bài viết, không lấy từ thời gian request hay cache.
- `video_duration_seconds` tính bằng giây.
- `content_type`: `text`, `image`, `carousel`, `video`, `mixed`, `unknown`.
- `image_count` chỉ đếm ảnh. Thumbnail video không được tính là ảnh.
- `visibility`: `public`, `private`, `deleted`, `unknown`.
- Chỉ kết luận `private`/`deleted` khi có bằng chứng của chính bài được yêu cầu.
- Lỗi mạng, 403/404 chung, trang login, parser lỗi hoặc response rỗng không đủ để kết luận bài đã bị gỡ.
- `author.avatar_url` chỉ là ảnh đại diện tác giả.

### `ok` và `partial`

- `ok: true` khi đã khớp đúng bài và đọc được nội dung hoặc ít nhất một số liệu.
- `meta.partial: true` khi còn field chưa xác minh được.
- `meta.missing_fields` liệt kê các field đó.
- Field cũ vẫn dùng được như trước. Field mới có thể `null`.

## Đối chiếu đúng bài

- Link share và link rút gọn được resolve trước khi parse.
- API đối chiếu ID/shortcode của bài yêu cầu với dữ liệu parse được.
- Facebook phân biệt post ID/`pfbid` và Reel/video ID.
- Không lấy bài share kèm, bài gợi ý hoặc bài đầu profile/nhóm nếu không khớp.
- Nếu không đủ bằng chứng khớp bài, trả `POST_MISMATCH` và không xuất số liệu bài khác.
- `canonical_url` là URL sau khi resolve/fetch, không chỉ echo URL đầu vào khi chưa xác định được bài.

## Endpoint async

Dùng khi client bị giới hạn thời gian, ví dụ Vercel 300 giây.

### Submit

```text
POST /v1/jobs/posts/metrics
Idempotency-Key: optional
```

HTTP `202`:

```json
{
  "ok": true,
  "job_id": "abc",
  "status": "queued"
}
```

### Poll

```text
GET /v1/jobs/{job_id}
```

`status`: `queued`, `running`, `succeeded`, `failed`.

Khi `succeeded`, `result` dùng cùng schema với `/v1/posts/metrics`.

### Hành vi job

- Job và cache lưu SQLite trên đĩa, sống qua restart của cùng một instance Altare.
- Free plan hiện là 1 instance. Nếu chạy nhiều instance, cần ổ đĩa dùng chung.
- Job timeout: 180 giây.
- Tối đa 3 lần thử với lỗi tạm thời.
- Kết quả job giữ 24 giờ.
- `Idempotency-Key` giúp client retry submit mà không tạo job trùng, trong phạm vi cùng API key.
- `job_id` không thay cho xác thực. Poll phải gửi `X-API-Key`, và chỉ đọc được job của key đó.
- Restart: job `running` được đưa lại `queued` nếu chưa hết số lần thử.
- Client ngắt kết nối không hủy job đã submit. Client poll lại bằng `job_id`.
- Endpoint đồng bộ vẫn chạy trực tiếp, không bắt buộc dùng job.

## Cache

- Cache thành công giữ 24 giờ, nhưng chỉ trả cache nếu còn trong `max_age_seconds`.
- Mặc định `max_age_seconds = 3600`, phù hợp cập nhật tương tác mỗi giờ.
- `fetched_at` là thời điểm lấy dữ liệu gốc. Trả cache không đổi `fetched_at` thành thời gian hiện tại.
- `cached` và `cache_age_seconds` cho biết dữ liệu có lấy từ cache hay không.
- Request đồng thời cho cùng một bài được gộp, chỉ fetch một lần.
- TTL lỗi tạm thời (`UPSTREAM_ERROR`, `PARSE_FAILED`): 60 giây.
- TTL bài không truy cập được (`POST_NOT_FOUND`, `LOGIN_REQUIRED`, `POST_MISMATCH`): 10 phút.
- `refresh: true` bỏ qua cache.

## Mã lỗi

| Code | HTTP | Gọi lại |
|---|---|---|
| `UNAUTHORIZED` | 401 | Không |
| `INVALID_URL` | 200 | Không |
| `UNSUPPORTED_URL` | 200 | Không |
| `POST_NOT_FOUND` | 200 | Không |
| `POST_MISMATCH` | 200 | Không |
| `LOGIN_REQUIRED` | 200 | Không |
| `JOB_NOT_FOUND` | 200 | Không |
| `PARSE_FAILED` | 200 | Có thể 1 lần |
| `UPSTREAM_ERROR` | 200 | Có |

## Ví dụ async

```python
import time
import requests

headers = {"X-API-Key": "<API_KEY>"}
submit = requests.post(
    "https://socialapi.go.altare.global/v1/jobs/posts/metrics",
    headers={**headers, "Idempotency-Key": "sub-001"},
    json={"url": "https://www.tiktok.com/@tiktok/video/7106594312292453675"},
    timeout=30,
).json()

while True:
    job = requests.get(
        f"https://socialapi.go.altare.global/v1/jobs/{submit['job_id']}",
        headers=headers,
        timeout=30,
    ).json()
    if job["status"] in {"succeeded", "failed"}:
        break
    time.sleep(2)
```
