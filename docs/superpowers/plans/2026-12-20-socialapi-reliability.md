# SocialAPI Reliability Implementation Plan

Baseline: commit `41b7003d84e822783121ef5461d92bbc35140608`, `44 passed`.

Visibility logic is out of scope and must remain unchanged.

## Constraints

- No SocialAPI rate limit, quota, HTTP 429, or hard queue cap.
- Internal concurrency limits are allowed and must wait, not reject.
- Keep existing endpoints and response fields.
- Do not deploy production.
- Do not log secrets, cookies, auth headers, signed avatar URLs, captions, or HTML.

## Tasks

1. Wrong-post protection: remove Facebook alias acceptance based only on redirect + `parsed.matched`; bind caption and metrics to the verified object; add regression tests.
2. LinkedIn identity: parse activity/ugcPost/share IDs from URL forms only; bind metrics to the target post.
3. Deadline and retry: 180s processing budget, remaining-time network calls, max 3 attempts, backoff without blocking the worker, streamed 8 MiB cap.
4. Atomic idempotency and lease-based claim across Store instances.
5. Negative cache, coalesced waiters, refresh/max_age bypass.
6. Exact `parse_count`; abbreviated counts return null; duration parsed separately.
7. Liveness/readiness, cleanup, indexes, operational docs.
8. CI, pinned dependencies, benchmarks, docs, full test run.

## Verification

- Reproduce each bug with a failing test before the fix.
- Run `python -m pytest tests -q`.
- Live benchmark remains unrun unless real links and credentials are provided.
