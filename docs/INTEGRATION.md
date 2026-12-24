# Social Metrics API — Tài liệu tích hợp

Tài liệu này dành cho hệ thống quản lý AI Ambassador và các client khác.

## Base URL

```text
https://socialapi.go.altare.global
```

```text
GET /health
GET /health/ready
```

`/health` là liveness. `/health/ready` là readiness: database mở được và worker job đang chạy. Nếu worker chết, readiness trả HTTP 503.

Release 2026.12.24.1 returns `{"ok":true,"release":"2026.12.24.1"}` from /health.
Use this marker to verify the running deployment after an update.
LinkedIn reads counters from the matching SocialMediaPosting JSON-LD object.
An ugcPost route may reference an activity only when its canonical link,
og:url and that JSON-LD object's @id agree. Comment and author counters are excluded.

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
| `post_id` | Có khi parse được story khớp ID | Có, đã kiểm chứng | Có shortcode | Có shortcode | Có khi URL chứa activity/ugcPost/share id và JSON gắn đúng bài |
| `published_at` | Thường `null` | Có nếu có `createTime` | Có nếu có `taken_at` | Có nếu có `taken_at` | Thường `null` |
| `content_type` | Thường `unknown` | Có với video/ảnh | Có nếu có `media_type` | Thường `text` hoặc `unknown` | Thường `unknown` |
| `video_duration_seconds` | Thường `null` | Có với video | Có nếu có `video_duration` | Thường `null` | Thường `null` |
| `image_count` | Thường `null` | Có với bài ảnh | Có nếu đếm được ảnh | Thường `null` | Thường `null` |
| `author.*` | Thường `null` | Có nếu có author | Có nếu có user | Có nếu có user | Thường `null` |
| `visibility` | `public` khi đọc được bài | `public`/`private` khi có bằng chứng | `public` khi đọc được bài | `public` khi đọc được bài | `public` khi đọc được bài |

Ghi chú kiểm chứng:
- Các lần gọi live trước đó từng lấy được TikTok, Facebook, Instagram, Threads và một phần LinkedIn.
- Đợt nâng độ ổn định này **chưa** chạy lại live benchmark. Không dùng `ok: true` để kết luận đúng bài trên nền tảng thật.
- LinkedIn fetch vẫn có thể lỗi `UPSTREAM_ERROR` khi kết nối SSL bị ngắt.
- Field `null` phải được hệ thống tích hợp chấp nhận. Không suy ra giá trị mặc định.
- Count rút gọn như `1.2K` trả `null`. Không mở rộng thành số chính xác.

## Đối chiếu đúng bài

- Link share và link rút gọn được resolve trước khi parse.
- API đối chiếu ID/shortcode của bài yêu cầu với dữ liệu parse được.
- Facebook phân biệt post ID, `pfbid`, Reel/video ID và feedback ID.
- Alias/share URL chỉ được chấp nhận khi chuỗi redirect hoặc metadata gắn được với đúng đối tượng.
- Không lấy bài share kèm, bài gợi ý, bài ghim, bình luận hoặc bài đầu profile/nhóm nếu không khớp.
- Caption và metrics phải thuộc cùng bài đã xác minh. Không trộn caption bài này với số liệu bài khác.
- `parsed.matched` không phải bằng chứng độc lập nếu chỉ vì HTML có một `post_id` bất kỳ.
- Nếu không đủ bằng chứng khớp bài, trả `POST_MISMATCH` và không xuất số liệu bài khác.
- `canonical_url` là URL sau khi resolve/fetch. Không tin `canonical_url` vô điều kiện.
- LinkedIn nhận `/posts/<slug>-activity-<id>-<suffix>`, `/feed/update/urn:li:activity:<id>/`, dạng percent-encoded, cùng `ugcPost`/`share` khi URL chứa URN đó. ID chỉ xuất hiện trong HTML/navigation thì chưa đủ để xác minh.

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

- Ngân sách xử lý mặc định của một job là **180 giây**, tính từ lần bắt đầu xử lý đầu tiên.
- Ngân sách gồm fetch, redirect, retry, backoff, chờ coalescing và parse.
- Thời gian nằm chờ hàng đợi được đo riêng bằng `queue_wait_ms`, không tính vào 180 giây xử lý.
- Mỗi request mạng chỉ dùng phần ngân sách còn lại. Hết deadline thì không gọi upstream tiếp.
- Mỗi job tối đa 3 lần thử. Trong một lần thử, fetcher không còn vòng retry lồng nhau. TikTok và LinkedIn đổi kiểu giả lập trình duyệt theo số lần thử của job, không retry ngay trong cùng lần thử.
- Retry chỉ áp dụng cho lỗi tạm thời `UPSTREAM_ERROR` và `PARSE_FAILED`, với exponential backoff và jitter.
- Không retry `POST_MISMATCH`, `LOGIN_REQUIRED`, `POST_NOT_FOUND`, `UNSUPPORTED_URL`, `INVALID_URL`, `UNAUTHORIZED`.
- Worker không ngủ trong lúc backoff. Job được trả về `queued` với `next_attempt_at`, worker xử lý job khác.
- Response được đọc theo stream và dừng khi vượt 8 MiB sau giải nén.
- Client Vercel nên submit job, lưu `job_id`, rồi poll ở invocation sau. Không giữ một request đồng bộ chờ hết 180 giây nếu nền tảng chậm.

### Concurrency

SocialAPI **không** áp rate limit, quota theo API key, hay HTTP 429.

Có giới hạn concurrency nội bộ để bảo vệ tài nguyên. Request vượt số slot sẽ **chờ**, không bị từ chối vì quota.

| Hạng mục | Mặc định | Lý do |
|---|---|---|
| Global concurrency | 4 | Đủ cho batch nội bộ, tránh mở quá nhiều phiên giả lập trình duyệt cùng lúc |
| Facebook | 2 | Trang nặng, nhưng thường ổn định hơn TikTok/LinkedIn |
| TikTok | 1 | Dễ bị WAF nếu gọi song song |
| Instagram | 2 | |
| Threads | 2 | |
| LinkedIn | 1 | Kết nối dễ bị ngắt nếu gọi dày |
| Hàng chờ job | Không giới hạn cứng | |
| Rate limit / 429 | Không có | |

Không giới hạn rate không có nghĩa là năng lực xử lý vô hạn. Throughput thực tế phụ thuộc nền tảng, cookie, concurrency và độ trễ upstream.

Endpoint đồng bộ và async dùng chung coordinator concurrency.

### Độ bền SQLite

- File dữ liệu: `DATA_DIR/socialapi.db`, mặc định `data/socialapi.db`.
- SQLite phù hợp **một instance** gắn persistent volume.
- Nhiều replica với ổ đĩa riêng **không** chia sẻ hàng đợi, cache hay idempotency. Không tuyên bố an toàn phân tán.
- Restart process trên cùng volume: cache, job và idempotency còn.
- Redeploy không có persistent volume: file runtime có thể mất. Client phải lưu `job_id` và kết quả; nếu `JOB_NOT_FOUND` thì submit lại.
- Chi tiết volume, backup, restore, rollback: [docs/OPERATIONS.md](OPERATIONS.md).

### Hành vi job

- Vòng đời: `queued` → `running` → `succeeded` hoặc `failed`. Lỗi tạm thời có thể quay lại `queued` để retry.
- Claim dùng lease, owner token và heartbeat. Chỉ một worker/process được giữ một job tại một thời điểm.
- Worker mất lease không được ghi đè kết quả.
- Khởi động thêm worker chỉ phục hồi job hết lease, không requeue job đang chạy hợp lệ.
- Kết quả job giữ 24 giờ nếu file SQLite còn.
- `Idempotency-Key` tạo job và liên kết idempotency trong một transaction.
- Cùng API key + cùng key + cùng payload trả đúng một job.
- Cùng key nhưng payload khác trả `IDEMPOTENCY_CONFLICT`.
- Nếu job gắn với key đã hết hạn 24 giờ, key được dùng lại cho job mới.
- `job_id` không thay cho xác thực. Poll phải gửi `X-API-Key`.
- Client ngắt kết nối không hủy job đã submit.
- Endpoint đồng bộ vẫn chạy trực tiếp, không bắt buộc dùng job.

## Cache

- Cache thành công giữ 24 giờ, nhưng chỉ trả cache nếu còn trong `max_age_seconds`.
- Mặc định `max_age_seconds = 3600`, phù hợp cập nhật tương tác mỗi giờ.
- `fetched_at` là thời điểm lấy dữ liệu gốc. Trả cache không đổi `fetched_at` thành thời gian hiện tại.
- `cached` và `cache_age_seconds` cho biết dữ liệu có lấy từ cache hay không.
- Negative cache được đọc khi còn TTL.
- TTL lỗi tạm thời (`UPSTREAM_ERROR`, `PARSE_FAILED`): 60 giây.
- TTL bài không truy cập được (`POST_NOT_FOUND`, `LOGIN_REQUIRED`, `POST_MISMATCH`): 10 phút.
- `refresh: true` hoặc `max_age_seconds=0` bỏ qua cả cache thành công lẫn negative cache.
- Request đồng thời trong **cùng một process** cho cùng một bài được gộp. Waiter nhận cùng kết quả hoặc cùng lỗi với tác vụ chủ, không gọi upstream lại cùng lúc.
- Coalescing **không** được bảo đảm xuyên process hoặc xuyên replica.
- Nếu cache thành công còn hạn theo `max_age_seconds` sau khi chờ, waiter nhận cache đó. Không trả cache quá cũ chỉ vì đã chờ tác vụ khác.
- Upstream lỗi không ghi đè bản ghi thành công bằng số 0 hoặc bằng lỗi.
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
| `IDEMPOTENCY_CONFLICT` | 200 | Không, trừ khi đổi key hoặc payload |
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

if not submit.get('ok') or not submit.get('job_id'):
    raise RuntimeError(submit.get('error', {}).get('code', 'SUBMIT_FAILED'))

deadline = time.monotonic() + 600
while time.monotonic() < deadline:
    job = requests.get(
        f"https://socialapi.go.altare.global/v1/jobs/{submit['job_id']}",
        headers=headers,
        timeout=30,
    ).json()
    if job.get('error') and not job.get('status'):
        raise RuntimeError(job['error']['code'])
    if job.get("status") in {"succeeded", "failed"}:
        break
    time.sleep(2)
else:
    raise TimeoutError('Client stopped polling; the server job may still exist')
```

Client Vercel:

1. Invocation nộp bài: `POST /v1/jobs/posts/metrics`, lưu `job_id` vào DB của Ambassador.
2. Kết thúc invocation, không chờ job xong.
3. Invocation sau: `GET /v1/jobs/{job_id}` đến khi `succeeded` hoặc `failed`.
4. Nếu gặp `JOB_NOT_FOUND` sau redeploy mất volume, submit lại với cùng `Idempotency-Key` chỉ khi chắc payload không đổi và job cũ đã hết hạn.

## Reliability follow-up contract

- Production fetch and parse run in a spawned child process. The parent enforces the remaining monotonic deadline, terminates an overdue/cancelled child, and reaps it. Cleanup may add up to two seconds after the processing deadline. Child processes never open the application database.
- Injected custom `fetch_page` callbacks are an in-process extension point and must cooperate with `current_deadline()`; arbitrary callbacks cannot be preempted. The default application fetcher always uses process isolation.
- Platform admission is nonblocking for async workers. A busy source requeues the job briefly without consuming an execution attempt or starting its processing budget. Sync requests wait using their remaining budget.
- Each claim has a unique owner token. Heartbeat and completion require an unexpired lease; cache writes for jobs validate that same lease in the cache transaction. Lost owners cannot publish cache results.
- Scheduled retries bypass negative cache so they perform an actual new attempt. Ordinary incoming requests still use the documented error TTL. Coalesced waiters keep their own generation's outcome.
- `GET /v1/jobs/{id}` adds `timing`: `queue_wait_ms`, `processing_elapsed_ms` (terminal jobs; includes retry/backoff after the first admission), and `attempts`.

### Identity metadata

`post_id` remains backward compatible. On Facebook it may be a story ID even when the URL names a Reel. Use typed `meta.identity.objects` for comparison:

```json
{
  "post_id": "999",
  "meta": {
    "identity": {
      "verified": true,
      "matched_on": "resolved",
      "matched_id": "111",
      "matched_kind": "video",
      "post_id_kind": "post",
      "objects": {"post": ["999"], "video": ["111"]}
    }
  }
}
```

The metadata records evidence used by this parser; it is not independent proof that counts equal the live UI. Actor IDs and route-only pfbid values cannot establish an ID alias. Exact matches retain `verified:true`. The share/p page-evidence fallback below does not establish an ID alias and returns `verified:false`.

`meta.metric_sources` is currently populated for structured Instagram counts, e.g. `{"shares":"media.share_count"}`. An explicit source zero remains zero; an absent source remains null. Other parsers may return an empty source map; an empty map does not imply a verified provenance path.

### Broader Facebook share/p recognition

For an input `/share/p/<token>/` that resolves to a post pfbid wrapper, the parser can use page evidence when direct ID matching fails. It requires a unique primary `__bbox.result.data.node_v2.comet_sections.content.story`, a numeric story ID, keyed feedback, and at least40 normalized caption characters matching the page title. Counts remain attached to that story's feedback; suggested feed items and matching captions alone are insufficient.

The success response explicitly returns `meta.identity.verified:false`, `confidence:"inferred"`, `matched_on:"share_page_content"`, and the evidence list. `post_id` names the selected story; `canonical_url` retains the actual redirect URL. The wrapper pfbid is not added to the story's aliases. This inference is more permissive than exact ID matching and may be reviewed separately by clients. Direct post URLs, numeric post redirects, and share/r/Reel links retain strict identity checks. Missing or ambiguous page evidence still returns `POST_MISMATCH`.
