# Social Metrics API — Tài liệu tích hợp

Tài liệu này dành cho hệ thống khác gọi API để lấy nội dung và số liệu tương tác từ link mạng xã hội.

## Base URL

Production:

```text
https://socialapi.go.altare.global
```

Health check:

```text
GET https://socialapi.go.altare.global/health
```

Response:

```json
{ "ok": true }
```

## Xác thực

Mọi request lấy số liệu phải gửi header:

```text
X-API-Key: <API_KEY>
Content-Type: application/json
```

Không đưa `API_KEY` vào URL, log công khai, hoặc source code phía frontend.

## Lấy số liệu bài viết

```text
POST /v1/posts/metrics
```

Request:

```json
{
  "url": "https://www.tiktok.com/@tiktok/video/7106594312292453675"
}
```

API tự nhận diện nền tảng từ URL. Client không cần gửi tên nền tảng.

### Nền tảng hỗ trợ

| Platform | Host chấp nhận | Ghi chú |
|---|---|---|
| `facebook` | `facebook.com`, `fb.com`, `fb.watch` | Hỗ trợ post, reel, share link |
| `tiktok` | `tiktok.com` | Hỗ trợ video, photo, link rút gọn `vt.tiktok.com` |
| `instagram` | `instagram.com`, `instagr.am` | `shares` thường là `null` |
| `threads` | `threads.com`, `threads.net` | Hỗ trợ `/post/...`, `/t/...`, `/share/...` |
| `linkedin` | `linkedin.com`, `lnkd.in` | `shares` có thể là `null` |

Chỉ nhận URL `https`.

## Response thành công

HTTP `200`

```json
{
  "ok": true,
  "platform": "tiktok",
  "url": "https://www.tiktok.com/@tiktok/video/7106594312292453675",
  "canonical_url": "https://www.tiktok.com/@tiktok/video/7106594312292453675",
  "content": "how many frogs did you find?",
  "metrics": {
    "reactions": 99100,
    "comments": 1277,
    "shares": 753
  }
}
```

### Ý nghĩa field

| Field | Ý nghĩa |
|---|---|
| `ok` | `true` nếu lấy được dữ liệu |
| `platform` | Nền tảng đã nhận diện |
| `url` | URL client gửi lên, đã chuẩn hóa |
| `canonical_url` | URL sau redirect |
| `content` | Nội dung bài hoặc caption |
| `metrics.reactions` | Facebook: tổng react. TikTok/Instagram/Threads/LinkedIn: like |
| `metrics.comments` | Số bình luận. Threads: số reply |
| `metrics.shares` | Số share/repost. Có thể `null` nếu nền tảng không hiện số này |

`null` nghĩa là không đọc được số liệu, không phải bằng 0.

## Response lỗi

Sai API key: HTTP `401`

```json
{
  "ok": false,
  "error": {
    "code": "UNAUTHORIZED",
    "message": "Thiếu hoặc sai API key"
  }
}
```

Các lỗi còn lại: HTTP `200`, nhưng `ok` là `false`.

```json
{
  "ok": false,
  "error": {
    "code": "POST_NOT_FOUND",
    "message": "Không tìm thấy bài viết"
  }
}
```

Hệ thống tích hợp phải kiểm tra `ok`, không chỉ nhìn HTTP status.

### Mã lỗi

| Code | HTTP | Khi nào | Có nên gọi lại |
|---|---|---|---|
| `UNAUTHORIZED` | 401 | Thiếu hoặc sai API key | Không |
| `INVALID_URL` | 200 | URL sai định dạng hoặc không phải https | Không |
| `UNSUPPORTED_URL` | 200 | Link không thuộc nền tảng hỗ trợ | Không |
| `POST_NOT_FOUND` | 200 | Bài đã xóa, không tồn tại, hoặc không xem công khai được | Không |
| `LOGIN_REQUIRED` | 200 | Nền tảng bắt đăng nhập | Không, trừ khi phía API đã cập nhật cookie |
| `PARSE_FAILED` | 200 | Tải được trang nhưng không đọc được dữ liệu | Có thể thử lại 1 lần |
| `UPSTREAM_ERROR` | 200 | Timeout, mạng lỗi, hoặc nền tảng chặn tạm thời | Có |

## Cách tích hợp ổn định

1. Gọi tuần tự hoặc giới hạn số request song song. Không bắn hàng loạt link cùng lúc.
2. Timeout client nên từ 120 đến 180 giây.
3. Chỉ retry `UPSTREAM_ERROR` và timeout. Nên retry tối đa 3 lần, chờ tăng dần: 3s, 8s, 15s.
4. Cache kết quả `ok: true`. Chỉ gọi lại link mới hoặc link lỗi tạm thời.
5. Lưu `error.code` cho bài xóa hoặc không có link, không bắt buộc mọi dòng đều có số liệu.

## Ví dụ gọi API

### PowerShell

```powershell
Invoke-RestMethod `
  -Method POST `
  -Uri "https://socialapi.go.altare.global/v1/posts/metrics" `
  -Headers @{ "X-API-Key" = "<API_KEY>" } `
  -ContentType "application/json" `
  -Body '{"url":"https://www.tiktok.com/@tiktok/video/7106594312292453675"}'
```

### curl

```bash
curl -X POST "https://socialapi.go.altare.global/v1/posts/metrics" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <API_KEY>" \
  -d "{\"url\":\"https://www.tiktok.com/@tiktok/video/7106594312292453675\"}"
```

### Python

```python
import requests

response = requests.post(
    "https://socialapi.go.altare.global/v1/posts/metrics",
    headers={"X-API-Key": "<API_KEY>"},
    json={"url": "https://www.tiktok.com/@tiktok/video/7106594312292453675"},
    timeout=180,
)
data = response.json()

if data.get("ok"):
    print(data["platform"], data["metrics"], data["content"])
else:
    print(data["error"]["code"], data["error"]["message"])
```

### JavaScript

```javascript
const response = await fetch("https://socialapi.go.altare.global/v1/posts/metrics", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-API-Key": "<API_KEY>",
  },
  body: JSON.stringify({
    url: "https://www.tiktok.com/@tiktok/video/7106594312292453675",
  }),
});

const data = await response.json();
if (data.ok) {
  console.log(data.platform, data.metrics, data.content);
} else {
  console.log(data.error.code, data.error.message);
}
```

## Checklist cho hệ thống tích hợp

- Gửi đúng `X-API-Key`
- Gửi URL `https` của bài viết, không gửi link trang cá nhân
- Đọc `ok` trước khi lấy `metrics`
- Coi `null` là thiếu dữ liệu, không đổi thành `0`
- Retry có giới hạn với lỗi tạm thời
- Không public `API_KEY`
