# Muse Video Bridge Implementation Plan

> **For agentic workers:** Implement task-by-task with tests at each boundary.

**Goal:** Add an isolated Muse Video Pro bridge with offline preflight, safe credential selection, durable task state, and review-gated candidate handling.

**Architecture:** Keep all Muse behavior in new `muse_*` modules and a dedicated PowerShell launcher. Reuse the installed Muse parameter contract and existing safe download/upload primitives without changing Omni, Seedance, shared workflow files, or task records.

**Tech Stack:** Python 3.12, pytest, httpx, keyring, Tkinter, PowerShell, installed `muse_video.py`/`video_duration.py` contracts.

**Spec:** `docs/Muse接入与验收标准.md` (supervisor-owned; read-only).

## Global Constraints

- Default image path is exactly three originals, in role order, 10 seconds, 9:16.
- Send the original image bytes as Base64 in `images`; never use the default compressing uploader.
- `seconds` is a JSON string and `mute_voice` is a JSON boolean.
- Video-reference mode is continuation only: target duration is at least 20 seconds and source duration is strictly shorter; never auto-adjust user input.
- No live credential access, network call, upload, or generation during this integration work.
- Persist `creation_unknown` before a create POST; persist a returned task ID before any GET; never auto-retry an unknown creation.
- Model catalog parsing recognizes both dictionary keys and array values. A public listing does not verify credentials or generation permission.
- Logs and visible records omit secrets, raw responses, auth headers, prompts, Base64 payloads, and signed media URLs.
- Validated candidates remain in `02_待审核`; no automatic promotion to `03_审核通过`.

## Files

- Create `src/kling_workflow/muse_bridge.py` for local preflight, model-list parsing, version locks, durable task state, query classification, and candidate gates.
- Create `src/kling_workflow/muse_client.py` for fixed Muse endpoints, non-compressing video upload, and safe candidate download transport.
- Create `src/kling_workflow/muse_credentials.py` for Muse-first credential lookup, read-only fallback to the existing Aimaxhug store, and a masked Muse-only input dialog.
- Create `tests/test_muse_bridge.py`, `tests/test_muse_client.py`, and `tests/test_muse_credentials.py` using fakes only.
- Create `04系统配置/运行Muse工作流.ps1` and `docs/Muse直连接入说明.md`.
- Do not edit existing Omni/Seedance/shared modules, the supervisor-owned acceptance spec, or task history.

## Tasks

### Task 1: Lock down Muse input, prompt, catalog, and state behavior

- [x] Write targeted failing tests for exact three-image role order, original Base64 bytes, fixed image defaults, composed-prompt hash binding, continuation guards, and both model-catalog shapes.
- [x] Add fake-client tests for pre-POST unknown intent, one create attempt per version, no-ID recovery blocking, durable task-ID ordering, HTTP/transport/remote-state separation, and echo-mismatch gating.
- [x] Add fake-media tests requiring full local validation before a candidate is published under `02_待审核` and proving no promotion path exists.
- [x] Run only the new Muse test file and confirm failures are for missing Muse behavior.

### Task 2: Implement independent credentials and transport

- [x] Add a Muse-only keyring namespace, read-only fallback, and injected masked-dialog function; cancellation writes nothing and never prints a secret.
- [x] Add fixed-endpoint client methods for public model listing, exact-byte video upload, create/query, and candidate download with safe errors and no raw response logging.
- [x] Add fake-transport tests proving image paths never upload, video upload bytes are unmodified, redirects are rejected, and secrets/URLs/raw payloads never appear in logs.

### Task 3: Implement bridge, durable task state, launcher, and docs

- [x] Implement offline image and continuation preflights; bind role hashes and the exact composed prompt hash to a separate `.muse_bridge` version record.
- [x] Implement explicit submit switches, per-version exclusive lock, durable `creation_unknown`, single-attempt create, and task-ID persistence before status lookup.
- [x] Implement state-aware query and candidate validation into `02_待审核`, without changing approval folders.
- [x] Add the standalone launcher and document verified/unverified facts and exact commands.
- [x] Run all Muse-only tests; run static launcher parsing and one offline preflight with synthetic temporary media. Do not invoke any network or production credential path.

