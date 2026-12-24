# SocialAPI reliability follow-up

Goal: preserve Cursor's local 82-test implementation and close correctness and runtime gaps before a staging comparison. Existing API routes remain compatible; no rate limiting, visibility-policy redesign, production deployment or Ambassador changes.

Architecture: SQLite remains single-instance persistent storage. Atomic leases guard jobs; process-local coordination controls resource use. Production fetch/parse work gets an isolated, cancellable process; database writes remain in the parent. Explicit object identities and metric provenance are additive response metadata. Unknown aliases remain mismatches.

Baseline: GitHub 41b7003 plus the uncommitted source snapshot from the user's local SocialAPI checkout, copied without secrets/runtime files. Baseline verification: 82 tests passed.

## Tasks

- [ ] Preserve imported source as its own commit, with provenance.
- [ ] Add failing regression tests for old-schema migration, expired-owner writes, legacy running jobs, cache/coalescing generation races, and concurrency starvation. Implement minimal fixes and verify the suite.
- [ ] Add failing tests for job lease renewal during blocking work, admission without consuming retries, worker readiness after database failures, and deadline expiry before cache writes. Fix queue lifecycle and cooperative checks.
- [ ] Add process-isolation timeout/crash/cancellation tests. Isolate production fetch and parse using spawn-safe callables, with bounded cleanup. Do not claim arbitrary injected callbacks are preemptible.
- [ ] Add identity tests for Reel/story distinctions, query-ID URLs, no metric mixing, and structured alias evidence. Preserve post_id, add identity metadata. Keep unproved wrapper pfbid as POST_MISMATCH.
- [ ] Add Instagram explicit-zero/missing provenance and zero-view regression tests. Do not invent counts.
- [ ] Improve benchmark to use production API paths, record cold/cache/async timings, explicit independent expectations and reproducible artifacts without secrets. Add contract tests.
- [ ] Update integration/operations docs, verify pinned CI dependencies in a clean environment, run tests and synthetic benchmark, inspect whole diff and open a PR.

## Review focus

- A waiter must retain its original coalesced result even after a new generation starts.
- A leased job cannot publish stale cache after losing ownership or exceeding deadline.
- Migrating a real pre-lease database must preserve jobs/cache and not create indexes before columns.
- A saturated platform must not occupy all global slots or consume retry attempts just by waiting.
- Facebook story and video IDs must be kept distinct, with no count borrowing based on matching caption alone.

## Ledger

- User approved improving the repository, excluding visibility changes and rate limits. Work is isolated in a clone on codex/socialapi-reliability; the original Cursor checkout is untouched.
- No live success or Monid replacement claim will be made from fixture tests. Shared production remains unchanged.
- Follow-up review: reproduced and fixed stale SQLite lease timestamps after lock waits, coalesced-waiter shutdown cancellation, and conflicting Facebook path/query ID sources. Full suite reached119passing tests.
- User then requested broader Facebook share/p recognition. The source HTML showed a primary node_v2 story with a different pfbid but a matching page-title caption. Added an explicitly inferred, share/p-only fallback; exact direct-post/Reel matching remains unchanged. New synthetic tests cover success, duplicate fragments, ambiguity, suggested stories and scope exclusions. No visibility-policy or rate-limit changes.
