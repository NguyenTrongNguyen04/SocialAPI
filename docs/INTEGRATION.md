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

## Ma trận hỗ trợ theo nền tảng

`Có` nghĩa là parser hiện lấy được khi trang có dữ liệu. `Thường thiếu` nghĩa là field hay trả `null`. `Chưa kiểm chứng live` nghĩa là code có hỗ trợ nhưng chưa xác nhận trên production.

| Field | Facebook | TikTok | Instagram | Threads | LinkedIn |
|---|---|---|---|---|---|
| `content` | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng một phần |
| `metrics.reactions` | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng một phần |
| `metrics.comments` | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng | Có, đã kiểm chứng một phần |
| `metrics.shares` | Có, đã kiểm chứng | Có, đã kiểm chứng | Thường `null` | Có, đã kiểm chứng | Thường `null` |
| `metrics.views` | Thường `null` | Có, đã kiểm chứng | Chỉ khi trang có view/play count | Thường `null` | Thường `null` |
| `post_id` | Có khi parse được story | Có, đã kiểm chứng | Có shortcode | Có shortcode | Có khi URL/trang chứa activity id |
| `published_at` | Thường `null` | Có nếu có `createTime` | Có nếu có `taken_at` | Có nếu có `taken_at` | Thường `null` |
| `content_type` | Thường `unknown` | Có với video/ảnh | Có nếu có `media_type` | Thường `text` hoặc `unknown` | Thường `unknown` |
| `video_duration_seconds` | Thường `null` | Có với video | Có nếu có `video_duration` | Thường `null` | Thường `null` |
| `image_count` | Thường `null` | Có với bài ảnh | Có nếu đếm được ảnh | Thường `null` | Thường `null` |
| `author.*` | Thường `null` | Có nếu có author | Có nếu có user | Có nếu có user | Thường `null` |
| `visibility` | `public` khi đọc được bài | `public`/`private` khi có bằng chứng | `public` khi đọc được bài | `public` khi đọc được bài | `public` khi đọc được bài |

Ghi chú kiểm chứng:
- TikTok, Facebook, Instagram, Threads đã gọi live thành công trên local và/hoặc production.
- LinkedIn lấy được một số bài công khai, nhưng fetch có thể lỗi `UPSTREAM_ERROR` khi kết nối SSL bị ngắt.
- Field `null` phải được hệ thống tích hợp chấp nhận. Không suy ra giá trị mặc định.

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

Khi đang chờ hoặc đang chạy:

```json
{
  "ok": false,
  "job_id": "abc",
  "status": "running"
}
```

Khi thành công, `result` dùng cùng schema với `/v1/posts/metrics`:

```json
{
  "ok": true,
  "job_id": "abc",
  "status": "succeeded",
  "result": {
    "ok": true,
    "platform": "tiktok",
    "url": "https://www.tiktok.com/@tiktok/video/7106594312292453675",
    "canonical_url": "https://www.tiktok.com/@tiktok/video/7106594312292453675",
    "post_id": "7106594312292453675",
    "content": "...",
    "metrics": {
      "reactions": 99100,
      "comments": 1277,
      "shares": 753,
      "views": 607100
    },
    "meta": {
      "cached": false,
      "partial": true,
      "missing_fields": ["author.avatar_url"]
    }
  }
}
```

Khi thất bại, lỗi nằm ở `error` cấp job, không nằm trong `result`:

```json
{
  "ok": false,
  "job_id": "abc",
  "status": "failed",
  "error": {
    "code": "POST_NOT_FOUND",
    "message": "Không tìm thấy bài viết"
  }
}
```

`queued` và `running` cũng trả `ok: false` vì chưa có kết quả cuối. Client phải nhìn `status`, không chỉ nhìn `ok`.

### Ngân sách timeout và retry

Các mốc hiện tại là **theo từng lần thử**, không phải tổng thời gian của cả job.

- Fetch trang thường: timeout 20 giây mỗi request HTTP.
- LinkedIn: timeout 30 giây mỗi request HTTP, có retry nội bộ khi lỗi kết nối.
- TikTok: có retry nội bộ khi bị chặn tạm thời.
- Job timeout: 180 giây **cho mỗi lần thử job**. Mốc này được kiểm tra sau khi lần thử kết thúc, không cắt ngang request đang chạy.
- Job tối đa 3 lần thử nếu lỗi là `UPSTREAM_ERROR` hoặc `PARSE_FAILED`.
- Tổng thời gian xấu nhất có thể vượt 180 giây vì gồm nhiều lần thử và retry fetch bên trong.
- Client nên poll tối đa khoảng 10 phút rồi coi job là quá hạn phía client. Job vẫn có thể tiếp tục phía server cho đến khi thành công, thất bại, hoặc hết hạn lưu 24 giờ.

### Giới hạn tải hiện tại

Hiện API **chưa có** rate limit theo API key.

| Hạng mục | Giới hạn hiện tại |
|---|---|
| Worker job | 1 job chạy tại một thời điểm |
| Hàng chờ job | Không giới hạn cứng |
| Request đồng bộ | Không giới hạn concurrency phía server |
| Rate limit | Chưa có |
| Giới hạn `refresh` | Chưa có |
| Độ dài hàng chờ / số job tối đa | Chưa có |

Khuyến nghị cho hệ thống tích hợp:
- Không gửi quá 1 request đồng bộ cùng lúc cho mỗi nền tảng dễ bị chặn như TikTok và LinkedIn.
- Dùng job async cho batch.
- Poll mỗi 2 giây.
- Không refresh hàng loạt nếu cache còn hạn.

### Độ bền SQLite

- File dữ liệu: `data/socialapi.db`.
- Restart process trên cùng instance: cache và job còn, nếu file không bị xóa.
- Redeploy từ GitHub trên Altare: **không được cam kết** giữ `data/socialapi.db`. Mỗi lần deploy build lại từ commit, file runtime có thể mất.
- Vì vậy cache và job chỉ nên xem là tối ưu trong một lần chạy, không phải kho dữ liệu lâu dài.
- Hệ thống tích hợp phải lưu `job_id` và kết quả đã lấy. Nếu poll gặp `JOB_NOT_FOUND` sau redeploy, hãy submit lại.
- Muốn bền qua redeploy thì cần ổ đĩa bền hoặc database ngoài. Bản hiện tại chưa có.

### Hành vi job

- Job timeout và retry như mục ngân sách ở trên.
- Kết quả job giữ 24 giờ, nếu file SQLite còn.
- `Idempotency-Key` giúp client retry submit mà không tạo job trùng, trong phạm vi cùng API key và chỉ khi job cũ còn trong store.
- `job_id` không thay cho xác thực. Poll phải gửi `X-API-Key`, và chỉ đọc được job của key đó.
- Restart process: job `running` được đưa lại `queued` nếu chưa hết số lần thử và file SQLite còn.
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
- Hiện không có giới hạn riêng cho số lần `refresh`. Client không nên refresh hàng loạt.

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
