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

`ok: true` không chứng minh đúng bài. Cần `SOCIALAPI_LIVE_EXPECTATIONS` với `post_id` đối chiếu.

Không dùng kết quả fixture để tuyên bố đủ 73 bài/giờ trên Facebook, TikTok hay LinkedIn thật.
