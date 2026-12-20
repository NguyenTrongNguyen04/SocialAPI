# Social Metrics API — Bản thiết kế

Ngày: 2026-12-20  
Trạng thái: Đã duyệt, đang triển khai

## Mục tiêu

Xây API HTTP chạy local. API nhận URL bài viết công khai trên Facebook, TikTok hoặc Instagram, tự nhận diện nền tảng, rồi trả về nội dung bài cùng số liệu tương tác: react, comment và share.

## Phạm vi

Trong phạm vi bản 1:

- Nền tảng: Facebook, TikTok, Instagram
- Đầu vào: mỗi request một URL bài viết hoặc video công khai
- Đầu ra: nền tảng, URL gốc, URL chuẩn, nội dung bài, react, comment, share
- Cách chạy: chỉ local trên máy Windows của người dùng
- Xác thực: bắt buộc API key
- Cách lấy dữ liệu: gửi HTTP request rồi parse JSON/HTML nhúng trong trang
- Cookie: dùng cookie tài khoản của chính người dùng, lưu trong file `.env` local. Facebook và Instagram nên cấu hình cookie để lấy số liệu ổn định hơn. Cookie TikTok là tùy chọn.

Ngoài phạm vi bản 1:

- VPS, public ra internet, Cloudflare Tunnel, ngrok, truy cập từ LAN
- Playwright hoặc trình duyệt ẩn khác
- API scrape trả phí của bên thứ ba
- API chính thức của Meta/TikTok
- YouTube, X/Twitter, Threads và nền tảng khác
- Lượt xem, chi tiết từng loại react, thông tin tác giả, thumbnail
- Giới hạn số request
- Bài riêng tư mà cookie đã cấu hình không mở được
- Vượt captcha, checkpoint hoặc 2FA

## Ràng buộc

- Chỉ fetch URL `https` có host thuộc danh sách nền tảng hỗ trợ.
- API không fetch localhost, IP nội bộ, `file://`, hoặc domain không liên quan.
- Cookie và API key chỉ nằm trong `.env`. Không ghi log, không trả về cho client.
- Nếu không đọc được một số liệu, trường đó là `null`. API không tự bịa số.
- Facebook và Instagram thường ẩn số liệu khi chưa đăng nhập. Fetcher sẽ gửi `FACEBOOK_COOKIE` và `INSTAGRAM_COOKIE` nếu đã cấu hình.
- TikTok được fetch công khai trước. Chỉ gửi `TIKTOK_COOKIE` nếu đã cấu hình.
- Nếu trang bắt đăng nhập thì trả `LOGIN_REQUIRED`, kể cả khi cookie bị thiếu, hết hạn hoặc bị từ chối.
- Dùng cookie tài khoản để gửi request tự động có thể vi phạm điều khoản nền tảng và làm nick bị khóa. Người dùng chấp nhận rủi ro này vì đây là tool nội bộ.

## Kiến trúc

```
Client
  -> POST /v1/posts/metrics  (X-API-Key)
    -> kiểm tra API key
    -> kiểm tra và chuẩn hóa URL
    -> nhận diện nền tảng
    -> fetcher của nền tảng đó (HTTP, gửi cookie nếu đã cấu hình)
    -> parser của nền tảng đó
    -> trả JSON thống nhất
```

Các phần:

- `app/main.py`: ứng dụng FastAPI, route, kiểm tra API key
- `app/config.py`: đọc `.env`
- `app/schemas.py`: model request/response
- `app/detector.py`: kiểm tra URL và nhận diện nền tảng
- `app/fetchers/*.py`: tải HTML trang của một nền tảng
- `app/parsers/*.py`: lấy nội dung và số liệu từ HTML/JSON đã tải

Mỗi cặp fetcher/parser phụ trách một nền tảng. `main.py` chỉ điều hướng theo nền tảng đã nhận diện và map lỗi sang HTTP response.

## Hợp đồng API

### `GET /health`

Không cần API key. Trả về:

```json
{ "ok": true }
```

### `POST /v1/posts/metrics`

Bắt buộc header: `X-API-Key`

Request:

```json
{ "url": "https://www.tiktok.com/@user/video/123" }
```

Thành công `200`:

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

Quy tắc từng trường:

- `platform` là một trong `facebook`, `tiktok`, `instagram`
- `url` là URL client gửi lên, sau khi cắt khoảng trắng
- `canonical_url` là URL bài viết sau khi đi theo redirect
- `content` là nội dung/caption của bài; chuỗi rỗng nếu bài không có chữ; `null` nếu không đọc được nội dung
- `metrics.reactions` là tổng react trên Facebook, hoặc lượt like/tim trên TikTok và Instagram
- `metrics.comments` là số bình luận
- `metrics.shares` là số chia sẻ; `null` khi trang nền tảng không hiện số này
- Số liệu nào không đọc được thì để `null`

Body lỗi:

```json
{
  "ok": false,
  "error": {
    "code": "UNSUPPORTED_URL",
    "message": "URL không thuộc Facebook, TikTok hoặc Instagram"
  }
}
```

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `UNAUTHORIZED` | 401 | Thiếu hoặc sai API key |
| `INVALID_URL` | 200 | URL sai định dạng, không phải https, hoặc host bị chặn |
| `UNSUPPORTED_URL` | 200 | Host không thuộc Facebook, TikTok hoặc Instagram |
| `POST_NOT_FOUND` | 200 | Bài không tồn tại, đã bị xóa, hoặc cookie hiện tại không xem được |
| `LOGIN_REQUIRED` | 200 | Trang yêu cầu đăng nhập và chưa có cookie dùng được |
| `PARSE_FAILED` | 200 | Tải được trang nhưng không đọc được nội dung/số liệu |
| `UPSTREAM_ERROR` | 200 | Timeout, lỗi mạng, hoặc nền tảng chặn request |

Mọi lỗi nghiệp vụ của `/v1/posts/metrics` đều trả HTTP 200 kèm `"ok": false`, để hệ thống tích hợp luôn đọc được JSON. Chỉ lỗi API key mới trả HTTP 401.

## Nhận diện nền tảng

Host hỗ trợ, kể cả subdomain:

- Facebook: `facebook.com`, `fb.com`, `fb.watch`
- TikTok: `tiktok.com`
- Instagram: `instagram.com`, `instagr.am`

Link rút gọn như `vm.tiktok.com`, `vt.tiktok.com`, `fb.watch`, và `facebook.com/share/...` vẫn được nhận. API đi theo redirect HTTPS nếu URL tiếp theo vẫn thuộc allowlist của cùng nền tảng, rồi lấy `canonical_url`.

## Fetch và parse

Quy tắc fetch chung:

- Timeout: 20 giây
- Chỉ follow redirect khi URL tiếp theo vẫn thuộc allowlist của nền tảng
- Gửi User-Agent của trình duyệt desktop
- Gắn header cookie của nền tảng nếu cookie đó đã được cấu hình

Facebook:

- Dùng `FACEBOOK_COOKIE` nếu đã cấu hình
- Parse nội dung bài và số liệu từ JSON nhúng trong HTML
- `reactions` = tổng số react
- `comments` = số bình luận
- `shares` = số chia sẻ

TikTok:

- Fetch không cookie trước
- Nếu có `TIKTOK_COOKIE` thì gửi kèm
- Parse caption và số liệu từ JSON nhúng, ví dụ dữ liệu rehydration/state
- `reactions` = số like/tim
- `comments` = số bình luận
- `shares` = số chia sẻ

Instagram:

- Dùng `INSTAGRAM_COOKIE` nếu đã cấu hình
- Parse caption và số liệu từ JSON nhúng trong HTML
- `reactions` = số like
- `comments` = số bình luận
- `shares` = số chia sẻ nếu có, không thì `null`

Điều kiện parse thành công: trang được xác định đúng là bài đã request, và đọc được ít nhất `content` hoặc một số liệu. Nếu trang là tường đăng nhập thì trả `LOGIN_REQUIRED`. Nếu trang báo bài không tồn tại thì trả `POST_NOT_FOUND`. Nếu tải được HTML nhưng không đọc được nội dung lẫn số liệu thì trả `PARSE_FAILED`.

## Cấu trúc project

```
SocialAPI/
  app/
    main.py
    config.py
    schemas.py
    detector.py
    fetchers/
      facebook.py
      tiktok.py
      instagram.py
    parsers/
      facebook.py
      tiktok.py
      instagram.py
  tests/
    fixtures/
    test_detector.py
    test_parsers.py
    test_api.py
  docs/superpowers/specs/
  .env.example
  requirements.txt
  README.md
```

Các key trong `.env`:

- `API_KEY` bắt buộc
- `FACEBOOK_COOKIE` tùy chọn, nên điền để lấy số liệu Facebook ổn định
- `INSTAGRAM_COOKIE` tùy chọn, nên điền để lấy số liệu Instagram ổn định
- `TIKTOK_COOKIE` tùy chọn

Chạy local:

```
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Server bind vào `127.0.0.1` để máy khác không gọi được trong bản 1.

## Bảo mật

- `/v1/posts/metrics` bắt buộc `X-API-Key` khớp với `API_KEY`
- So sánh API key theo cách constant-time
- Từ chối URL không phải https và host ngoài allowlist trước khi gửi request ra ngoài
- Không log cookie, API key, hoặc toàn bộ header `Cookie`
- Không trả HTML gốc của nền tảng về cho client
- `.env` được đưa vào gitignore

## Kiểm thử

Test tự động không gọi Facebook, TikTok hoặc Instagram thật.

- Test detector: host hỗ trợ, host link rút gọn, host không hỗ trợ, không phải https, host local/nội bộ
- Test parser: HTML/JSON mẫu đã lưu cho từng nền tảng, gồm case thiếu số share và trang không đọc được
- Test API: thiếu key, sai key, URL không hợp lệ, URL không hỗ trợ, case thành công với fetcher/parser giả

Kiểm tra tay sau khi điền cookie: mỗi nền tảng một URL công khai thật.

## Tiêu chí hoàn thành

- API key hợp lệ kèm URL bài công khai Facebook, TikTok hoặc Instagram sẽ trả về nền tảng, nội dung và 3 trường số liệu. Giá trị không đọc được có thể là `null`, nhưng các trường luôn có mặt.
- Nền tảng được nhận diện từ URL, client không cần tự ghi tên nền tảng.
- Thiếu key hoặc URL không hỗ trợ sẽ trả JSON lỗi như đã mô tả.
- API chạy local trên Windows tại `http://127.0.0.1:8000`
