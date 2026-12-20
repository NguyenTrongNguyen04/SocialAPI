# Benchmark

## Synthetic

Không gọi nền tảng thật.

```powershell
python scripts/benchmark_sim.py
```

Đo cache hit và cold fetch trên fixture, cùng queue wait và processing time của job giả lập.

## Live

Chỉ chạy khi có danh sách link thật:

```powershell
$env:SOCIALAPI_LIVE_URLS="D:\path\urls.txt"
$env:SOCIALAPI_LIVE_EXPECTATIONS="D:\path\expect.json"
python scripts/benchmark_live.py
```

Nếu thiếu file link, script in `LIVE BENCHMARK CHƯA CHẠY`.

`ok: true` không chứng minh đúng bài. Cần `SOCIALAPI_LIVE_EXPECTATIONS` với dữ liệu kiểm tra độc lập.

Không dùng kết quả fixture để tuyên bố đủ 73 bài/giờ trên Facebook, TikTok hay LinkedIn thật.

## API-path benchmark

The live script now runs real sync, cache-hit and async API routes. Without `SOCIALAPI_BENCH_BASE_URL`, it creates a temporary database and uses the local production fetcher, including process isolation. It does not use an old server on port8000. With an HTTPS base URL it measures that deployed API instead.

- `SOCIALAPI_LIVE_ROUNDS`: cold rounds (default3; set1 for a smoke run).
- `SOCIALAPI_BENCH_OUTPUT`: private JSON artifact path; prefer `data/benchmarks/report.json`.
- `API_KEY`: read from environment or the local ignored `.env`; never put it on the command line.
- Each cold/async call sets `refresh:true`. Successful cold calls are followed by a normal cache read checking `cached` and unchanged `fetched_at`.
- One async round follows the cold rounds. Polling ceiling600seconds;1second polling adds quantization to end-to-end timing. Poll timeout does not cancel the job.
- Nearest-rank percentiles are calculated separately for cold/cache/async modes. Results retain each individual latency and error.
- Local cache-hit timings do not measure the network from Vercel.

Example independent expectation file (keys are input URLs):

```json
{
  "https://www.facebook.com/reel/111": {
    "source": "manual",
    "checked_at": "2026-12-20T12:00:00Z",
    "object_ids": {"video": ["111"]},
    "metrics": {"reactions": 50, "comments": 12, "shares": 1}
  }
}
```

Allowed sources: `manual`, `official_api`, `independent_provider`. A previous SocialAPI batch or its own canonical URL is not independent ground truth. Without a supplied expectation, `correct_post` stays null. Metric comparisons are exact and reported separately; social counts may change after `checked_at`. Reports include commit SHA, dirty-working-tree status and cookie-presence booleans, but never cookie values, avatars, captions or raw HTML. Treat URL/ID artifacts as private program data.
