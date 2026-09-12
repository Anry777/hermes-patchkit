# 084 — dormant Ilnur owner-client raw collector

**PatchKit source of truth for the Ilnur-only collector.** The live Ilnur profile was already enabled before the 2026-09-12 stability fix. No config, credential, registry policy, or Telegram test publication was made by that fix; the existing collector continued its normal intake delivery. A watchdog restart at 17:23:41 MSK naturally loaded the index/batch fix. After the final active-source fairness regression passed, a scoped manual restart of Ilnur only at 17:34:14 loaded the complete fix. Registry/backend contract remains unchanged (`collector_implemented=false` is still the server's static field, not a live status).

## Files / integration

- Canonical patch: `patches/v2026.8.31/084-telegram-source-collector.patch`.
- Optional/default-false manifest entry `telegram-source-collector`, depends on 083.
- `plugins/platforms/telegram_userbot/source_collector.py`, existing adapter lifecycle seams, and `tests/plugins/test_telegram_source_collector.py` only.
- No core hooks/model tools, second Telethon client, session copying, login or lock bypass.
- NewMessage and MessageEdited handlers use explicit marked chat IDs; history/get_entity/get_messages are restricted to the intersection of the local allowlist and enabled + available registry groups/channels. Peer identity/type is independently checked before reading history. No private dialogs or unrestricted iter_dialogs.

## Durability and semantics

`$HERMES_HOME/source-collector/outbox.sqlite3`, directory 0700, DB 0600, SQLite WAL + FULL synchronous. Backup with SQLite backup API or after an approved clean stop (do not copy just the live main file and omit WAL). Raw rows and downloaded original bytes are retained even after delivery. No automatic purge or quota eviction.

- Raw snapshot commit happens before network. Exact snapshot SHA-256 deduplicates retries. Author IDs/cached names, source metadata, entities, album ID, edit time, reply IDs, forward IDs/names/date, media metadata are projected explicitly. Safe explicit recursive public-content schema now retains service actions, polls/answers/results, geo/venue/contact and rich document attributes; no semantic eligibility filter. Unknown fields/types are not promised lossless coverage. No full TLObject/User serialization, access_hash, file_reference, credentials, phones from cached sender User objects.
- Source title/author cache enrichment can change a snapshot fingerprint; this is a new evidence snapshot, not guaranteed semantic dedupe. Contact text in approved sources is intentionally preserved in protected raw storage; diagnostic errors contain only exception class.
- First activation (including first-ever catch_up) persists the current latest-message ID as boundary: **no pre-activation historical import**. `from_now` policy timestamp change resets boundary + scan cursor to latest ID; edits at/below boundary are excluded. This is an ID boundary observed via Telegram, with local activation timestamp, not the server policy timestamp.
- `catch_up` resumes sequential scan from durable watermark, never before boundary. 100 messages/source/cycle, oldest first. Raw commit precedes watermark advance; live event arrivals do not advance the sequential cursor and cannot skip gaps.
- Registry refresh fails closed on failure; successful refresh preserves the prior active snapshot under its ORIGINAL lease until replacement. New lease starts at registry receipt, not peer completion; peer RPCs are bounded by 15s and the remaining 60s lease. Every collector-level new external operation rechecks eligibility after preceding awaits; no new operation starts after expiry. Policy refresh, history/reconciliation, raw/media delivery, and photo recovery run as independent tasks. Slow Telegram history or photo download therefore cannot prevent the durable outbox from draining while the policy lease remains valid. Refresh interval 30s. Pauses/access loss stop new capture and delivery once observed; queued evidence remains. Already in-flight idempotent HTTP calls can finish. This is not instantaneous server-side revocation.
- Message POST uses natural-key Idempotency-Key. Returned revision must equal the exact submitted JSON fingerprint before acknowledgement is persisted. Server has no raw GET endpoint; message acceptance is checked through its fingerprint acknowledgement. Offline integration additionally reads server SQLite counts.
- Photos: independent spool starts immediately after live raw commit using the observed message object; a separate recovery task downloads pending originals irrespective of API availability/backoff. New live photos bypass the historical queue. Historical recovery filters to currently active source chats before applying its 25-row batch limit, so an inactive backlog cannot starve active recovery. Recovery and API upload are each bounded to 25 rows per cycle; failed historical refetches wait five minutes before retry instead of being retried every five seconds. Refetch fallback requires exact original photo ID. Bytes and SHA-256 are durable before upload; only acknowledged raw revisions can upload; GET readback must match. Separate photo error/retry state never blocks later raw edits. A replaced/deleted photo cannot accidentally fill the old slot with a new image. JPEG/PNG magic supported, full validation delegated to API. Album posts retain grouped ID; each Telegram message has its own original photo index zero.
- Hot gap, raw-delivery, photo-recovery, and photo-upload predicates have partial SQLite indexes. Existing evidence rows are retained unchanged; startup creates missing indexes idempotently.
- Raw retry backoff 30s to 1h, no raw deletion. FIFO is enforced per (chat, message ID), including backed-off predecessors; only a durable raw fingerprint acknowledgement releases the next revision. Photo retry/status is independent. HTTP failures/invalid acknowledgement/conflicting media remain pending. A crash after HTTP success and before local ack replays idempotently. Stored photo BLOB survives restart.
- HTTPS verified, proxy environment ignored, redirects forbidden. Explicit internal HTTP permits only literal loopback/RFC1918/ULA. Secret comes only from `INTAKE_SOURCES_TOKEN`; configured `api_url` preferred, `INTAKE_SOURCES_URL` accepted for compatibility with existing CLI. No `.env` parsing or credential fallback.

## Verification completed OFFLINE

```
PYTHONPATH=/root/.hermes/hermes-agent:/root/.hermes/hermes-agent/venv/lib/python3.11/site-packages \
  uv run --offline --no-project --with pytest --with pytest-asyncio python -m pytest -q \
  tests/plugins/test_telegram_source_collector.py \
  tests/plugins/test_telegram_source_discovery.py \
  tests/plugins/test_telegram_userbot_platform_plugin.py \
  tests/gateway/test_control_socket.py -o addopts=
# Historical integrated run: 120 passed in 24.01s (22 collector tests + adjacent discovery/adapter/control tests).
# Offline cached environment; no owner runtime installs.
```

The final 2026-09-12 stability regression run used the repository venv and passed all 30 collector tests in 37.385s, including inactive-photo-backlog fairness, per-source failure isolation, bounded round-robin history, the 10-message history page, and policy freshness measured from completed refresh. `compileall`, both repository `git diff --check` checks, clean-upstream dependency apply, byte comparison, and `git apply --reverse --check` passed. A SQLite backup rehearsal against the live-size database (38,392 outbox rows, 9,252 photos, 23,895 gaps) completed in 4.936s; four indexes built in 0.471s; `PRAGMA quick_check` returned `ok`. The open-gap lookup used `idx_gaps_open_chat` with a measured median of 0.012ms; the bounded pending-photo lookup measured 0.700ms median on that copy.

Includes independent policy/history/delivery task regression with blocked history, inactive-backlog starvation regression, refresh-window edit preservation, receipt-time lease expiry, expiry during photo refetch/download/raw ack/upload, per-key FIFO with backed-off unknown-to-server old revisions, independent durable photos during API outage, persistent restart gap reconciliation, safe service/poll/geo serialization; actual Telethon objects/fake client, actual loopback IntakeHandler and migrated temp DB, raw/API-crash replay, edit revision, exact PNG slot/readback, replaced-photo fail closed, pause/from_now/catch_up, private-peer exclusion, default-off/strict-boolean/profile gating, lifecycle cleanup, SQLite integrity, and injected crash between raw commit and cursor update. HTTP test explicitly uses `/root/workspace/domryadom-analytics` source (not a deployed backend). Existing discovery/adapter/control tests remain green.

Canonical collector/tests were byte-compared to runtime sources; dependency-chain apply and `git apply --reverse --check` passed for regenerated 084. Adapter hunk is unchanged. Manifest remains optional/default-false with dependency 083; the existing profile-local opt-in is not made a global default.

## Current live state and activation gates

As observed on 2026-09-12, Ilnur's profile has `source_collector.enabled: true`, 32 explicitly allowed external source IDs, and three native-forward monitors. The prior unbounded pending-photo scan repeatedly called `mark_gap()` against 23,895 gap rows and starved the shared owner event loop; the gateway watchdog reached 17 restarts. The later history warning was identified safely as `PermissionError`: serial 100-message scans used a lease whose 60 seconds started before the 32-peer refresh completed, so reconciliation could expire its own policy lease, abort the full pass, and synthesize one gap per active source. Source failures are now isolated, collector-wide failures no longer create per-source gaps, history/reconciliation use fair one-source round-robin with ten messages per phase, and a successfully validated refresh starts a fresh 60-second lease. Backup `backups/source-collector-history-20260912T175629+0300` contains 38,682 raw rows, mode-0600 files, and `quick_check=ok`. After the final scoped restart at 18:20:34, PID 754739 remained active with `NRestarts=0`; during the four-minute sample outbox total grew from 40,452 to 40,600 while pending decreased from 4,656 to 4,502, open gaps decreased after restart evidence, and total gaps stayed fixed at 24,282. No history/PermissionError/watchdog/CRITICAL warning appeared. DB `quick_check=ok`; native-forward `kazanarenda116-to-5593702912` advanced naturally from 100071 to 100075 with zero failure files and no artificial Telegram publication.

1. Parent review of patch, operational limitations below, and all offline tests. Confirm current 083 + 084 bytes; do not reset the shared dirty repository.
2. Reconcile **all 32 selected external marked IDs** against the imported registry; explicitly exclude the owner's/internal four sources. This implementation does not guess that list and does not create/enable registry records. The parallel provisioning/import task owns the reviewed manifest and credentials.
3. On Ilnur only, merge this config mapping after approval (do not replace other extra keys):
   ```yaml
   platforms:
     telegram_userbot:
       extra:
         source_collector:
           enabled: false
           api_url: https://YOUR-REVIEWED-INTAKE-ORIGIN
           allow_internal_http: false
           allowed_source_chat_ids: []  # exactly the reviewed 32 negative marked IDs
   ```
   For a fresh deployment, keep false until rollout approval. Pilot requires literal true AND home basename `telegram-userbot-ilnur` AND a nonempty negative-int64 allowlist AND explicit endpoint/token. The existing live opt-in predates the 2026-09-12 stability fix; no profile file or secret was modified by that fix.
4. Verify API origin/credential via read-only registry CLI; inspect each selected source's explicit enabled/resume_policy/access fields. Server `collector_implemented=false` must not be misrepresented as live telemetry. Agree catch_up/from_now policy; no all-history promise.
5. Canary first: approve a scoped enable + external-shell restart of Ilnur only; verify fresh PID, existing native forward monitors unaffected, handlers/task, protected outbox created, source boundary persisted, raw count and API observation/revision/byte hashes. No outbound Telegram test publication.
6. Pause canary in registry, wait for refresh, verify no new reads/submissions while raw retained. Resume with explicit policy, verify watermark/gap semantics. Monitor errors/disk/lag. Only then approve expansion to the full verified 32-ID allowlist and scoped restart if config changed.

## Known limits / rollout blockers requiring acceptance or follow-up

- Durable `gaps` rows record restart/offline, pause/unavailability, expired policy and interrupted collection, with boundary-to-watermark range and reconciliation cursor. On resume, bounded current-state scans revisit messages behind watermark and retain newly observed edits. Completed scans are `current_state_reconciled`, NEVER historical-complete: the permanent limitation explicitly records that unseen revisions and deleted messages cannot be reconstructed. from_now boundaries remain authoritative; deletion events are not captured. No pre-activation history.
- Originals replaced/deleted before download cannot be reconstructed because secret download handles are intentionally not serialized. They remain pending/error; do not claim full permanent media coverage. Documents/videos/other media retain bounded metadata only, not bytes. Photo downloads no longer depend on API acceptance. A process crash before bytes are committed, Telegram failures, or policy expiry can still prevent preservation.
- Telegram peer refresh and each history scan remain serial within their own tasks; history work is therefore intentionally limited to one round-robin source and ten messages per reconciliation/catch-up phase. This favors owner-loop responsiveness and raw/photo drainage over rapid historical catch-up. Raw/API delivery is independent, and the final live sample showed a decreasing pending slope under concurrent history arrivals; longer-term backlog and disk monitoring remain required. SQLite commits still run on the owner event loop, although hot predicates are indexed and photo work is bounded.
- No automatic disk quota/retention/heartbeat dashboard; errors live in SQLite plus sanitized logs. Disk full can prevent raw commit and must alert operationally; new-message gap scan can recover only messages still retrievable. Do not promise capture during unavailable local storage.
- No credential-role separation beyond existing shared intake bearer, no hostile same-UID filesystem sandbox. HTTP in-flight thread cancellation does not abort an already sent request; replay is safe, but pause is not a hard revocation barrier.
- Full repository suite not run (dirty unrelated work); targeted suite results below only. Server source-revision ordering across independent writers remains a separate backend requirement: this collector enforces observed FIFO but cannot constrain other intake clients.

## Rollback

Pause sources/disable collector and perform only an approved Ilnur restart. Preserve outbox DB/WAL and raw originals. Check `git apply --reverse --check` for 084, then reverse only 084 if removal is desired. Never revert 079/082/083 or unrelated work. Because the live profile is currently opted in, code rollback without first disabling the collector would restore the event-loop starvation defect.
