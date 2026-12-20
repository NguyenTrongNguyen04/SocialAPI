# Social Metrics API Implementation Plan

> Thực thi inline trong session này theo yêu cầu triển khai của người dùng.

**Goal:** API local nhận URL Facebook/TikTok/Instagram, tự nhận diện nền tảng, trả về nội dung bài và số react/comment/share.

**Architecture:** FastAPI nhận request, detector nhận diện nền tảng, fetcher tải HTML bằng curl_cffi, parser đọc JSON nhúng, service map kết quả sang JSON thống nhất.

**Tech Stack:** Python 3.14, FastAPI, uvicorn, curl_cffi, python-dotenv, pytest, httpx

## Global Constraints

- Chỉ chạy local tại `127.0.0.1:8000`
- Bắt buộc header `X-API-Key`
- Chỉ fetch URL `https` thuộc Facebook, TikTok, Instagram
- Cookie và API key chỉ nằm trong `.env`
- Test tự động không gọi mạng xã hội thật
- Không commit trừ khi người dùng yêu cầu

## File map

- `app/errors.py`: mã lỗi và HTTP status
- `app/config.py`: đọc `.env`
- `app/schemas.py`: request/response
- `app/detector.py`: validate URL, nhận diện nền tảng
- `app/htmlutil.py`: lấy JSON/meta từ HTML, parse số
- `app/parsers/*.py`: parser từng nền tảng
- `app/fetchers/*.py`: tải HTML, follow redirect trong allowlist
- `app/service.py`: điều phối detect -> fetch -> parse
- `app/main.py`: routes, API key
- `tests/`: detector, parsers, API
- `.env.example`, `requirements.txt`, `README.md`, `.gitignore`

## Task 1: Detector và lỗi URL

Viết test detector trước, rồi implement `detect_platform(url) -> DetectedUrl`.

Case: facebook/tiktok/instagram và subdomain, link rút gọn, URL không https, host lạ, localhost, URL có userinfo.

## Task 2: Parser 3 nền tảng

Fixture HTML/JSON mẫu. Parser trả `ParsedPost(content, reactions, comments, shares, login_required, not_found)`.

- TikTok: `#__UNIVERSAL_DATA_FOR_REHYDRATION__` -> `itemStruct.desc/stats`
- Instagram: JSON `like_count`/`comment_count`/`caption`, fallback `og:description`
- Facebook: JSON `reaction_count`/`comment_count`/`share_count`, fallback `og:description`

## Task 3: Fetcher, service, API

Fetcher dùng curl_cffi, timeout 20s, redirect chỉ trong allowlist cùng nền tảng.

`POST /v1/posts/metrics` kiểm tra API key, gọi service, trả JSON spec.

`GET /health` không cần key.

## Task 4: Docs và kiểm thử

README tiếng Việt, `.env.example`, cài dependency, chạy `pytest`, chạy server local và gọi `/health`.
