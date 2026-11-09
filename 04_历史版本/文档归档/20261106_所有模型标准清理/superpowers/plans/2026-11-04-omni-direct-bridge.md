# Omni Direct Bridge Implementation Plan

> **For agentic workers:** Execute inline in this session. This plan documents the current authorized local implementation; it does not authorize private-media upload or paid generation.

**Goal:** Add a small project entry for Omni offline preflight, documented read-only checks, explicitly authorized submission, and exact-task resume using the existing Windows credential store.

**Architecture:** Keep Seedance and Kling paths unchanged. A project module will adapt the installed `omni_video.py` request builder and `AimaxhugClient(api_key=...)`, validate a strict three-image manifest, and persist a task receipt before polling. The current project launcher will pass only operation/manifest selectors; safe logs exclude prompt bodies, local media payloads, credentials, and provider URLs.

**Tech Stack:** Python 3.12 project venv, argparse, Pillow, Requests, installed Aimaxhug `omni_video.py` and `AimaxhugClient`, existing `SeedanceCredentialStore`, project `ProcessingLog`, PowerShell launcher.

**Spec:** `docs/Omni飞书图片职责规则.md`, `docs/Omni固定10秒规则.md`, `docs/Seedance接口接入说明.md`, installed `aimaxhug-generation/references/omni_video.md`.

## Global Constraints

- Preserve existing uncommitted files; modify only the new Omni module/tests and the smallest launcher/CLI seam required.
- Use exactly model image + one reverse flat + action storyboard; never accept or infer a raw action-video reference.
- Require `aspect_ratio=9:16`, duration 10, a hash-bound reviewed prompt, and an explicit paid-request flag before POST.
- Persist a pre-submit unknown marker before POST; persist any returned task ID immediately; never auto-retry a missing ID.
- Never log credentials, prompt text/hash, image Base64, or response/media URLs. Do not upload or generate during this task.
- Download only for a known task ID, into a unique `02_待审核` location; validate before exposing the file and never overwrite an existing output.

---

### Task 1: Add red tests for strict manifest and offline preview

**Files:**
- Create: `tests/test_omni_bridge.py`
- Create: `src/kling_workflow/omni_bridge.py`

- [x] Test the exact three image roles and reject extra video/front/fabric inputs.
- [x] Test local file, aspect, duration, prompt-role, and review-hash checks without revealing Base64 or prompt content in preview output.
- [x] Run the focused tests and confirm expected failures before implementation.

### Task 2: Add the in-memory client adapter and fail-closed submission ledger

**Files:**
- Modify: `src/kling_workflow/omni_bridge.py`
- Reuse: `src/kling_workflow/seedance_credentials.py`, installed `scripts/omni_video.py`

- [x] Test credential-state ABSENT prevents client/network construction; PRESENT constructs the existing client with the key in memory.
- [x] Test a task receipt is written before the one POST, an ID is atomically persisted before GET, and an ID-less response remains `creation_unknown` and blocks another POST.
- [x] Test the explicit paid-request flag is mandatory.

### Task 3: Add documented read-only operations and safe resume/download

**Files:**
- Modify: `src/kling_workflow/omni_bridge.py`

- [x] Test model/status checks use GET only and retain only safe status/model fields.
- [x] Test resume uses the exact persisted model/task ID and never calls create.
- [x] Test completed output downloads to a collision-free `02_待审核` location; reject unsafe URLs, invalid video, or non-10-second/non-vertical output; keep candidates pending human review.

### Task 4: Wire a clear existing-project command and review entry

**Files:**
- Modify: `04系统配置/运行可灵工作流.ps1`
- Modify only if needed: `src/kling_workflow/cli.py`
- Test: `tests/test_omni_bridge.py`

- [x] Add one thin launcher route to `python -m kling_workflow.omni_bridge`; do not change existing Seedance/Kling commands.
- [x] Verify CLI help, Python compilation, PowerShell parsing, focused fake-client contracts, and safe log fields.
- [x] Send the module, tests, and exact verification commands to the supervisor for code review before any credential dialog or authenticated request.

## Review gate

No credential dialog, authenticated query, private-media upload, or creation POST was run in this implementation turn. The read-only GET is authorized by the user but remains behind the supervisor's code review gate; the request has been sent and will not be polled. Do not claim live Omni authentication/model capability or generation-contract verification until that GET is run and its actual response supports the claim.
