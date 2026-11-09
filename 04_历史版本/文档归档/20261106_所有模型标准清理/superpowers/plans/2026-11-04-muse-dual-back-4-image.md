# Muse Dual-Back Four-Image Compatibility Implementation Plan

> **For agentic workers:** Execute inline with TDD and report the isolated patch for supervisor review. Do not submit a paid request during implementation.

**Goal:** Add a separate Muse dual-back four-image mode for group 3 while preserving the existing three-image and front-detail four-image contracts, and safely extend POST-only write timeout handling.

**Architecture:** Preserve the current production source unchanged. Snapshot the current `muse_bridge.py` and `muse_client.py` into `.muse_bridge/snapshots/muse-dual-back-20261104/`; implement and test in the isolated copy. Add `image_dual_back_roles` with exact role order `model_image`, `reverse_flat`, `action_storyboard`, `reverse_worn`; reject the fifth-image combination. Use POST-only timeout `(connect=20, read=180, write=300, pool=20)` and fixed exception categories. Keep GET, upload, retries, and existing front-detail behavior unchanged.

**Tech Stack:** Python 3.12, httpx, Pillow, pytest.

**Spec:** `04_历史版本/JF96463785/muse-group03-dualback-20261104/主管四图素材核验与本次授权.json` plus the direct supervisor instruction in this conversation.

## Global Constraints

- One POST maximum, and only after supervisor review and release; no POST during this plan.
- Keep group 2 `creation_unknown` untouched; do not query or retry it.
- Do not upload the source video or compress, crop, resize, or re-encode any approved input.
- Use group 3's cached color storyboard and source window 3.5–13.5 seconds; do not reanalyze or borrow group 2 actions.
- The new fourth role is only `reverse_worn`; never map it to `front_detail`. Reject both optional fourth-image flags together.
- Preserve current production `muse_bridge.py` SHA `486ac4c798bda5386fac0d1f5fef7d5acca0fc87ce04cf9a50cffd7c24ecde55` and current `muse_client.py` SHA `bb8d65435d1cfaeb995b0bedb146ec809d2946c36a30f91b1cc072a4ee5f229f`.
- A POST timeout remains `creation_unknown`; do not retry. Log only `write_timeout`, `connect_timeout`, `read_timeout`, or `transport_other`.

---

### Task 1: Freeze source and write failing role/timeout tests

**Files:**
- Snapshot current `src/kling_workflow/*.py` under `.muse_bridge/snapshots/muse-dual-back-20261104/baseline/src/kling_workflow/` and make a separate working copy under `implementation/src/kling_workflow/`.
- Create `.muse_bridge/snapshots/muse-dual-back-20261104/implementation/tests/test_dual_back.py`.

**Interfaces:**
- Existing `prepare_image_request(..., front_detail=...)` retains the `image_four_roles` behavior.
- New optional `reverse_worn` input selects `image_dual_back_roles`; its only valid roles are `(model_image, reverse_flat, action_storyboard, reverse_worn)`.
- Supplying both optional fourth-image inputs is rejected before preview or submit.

- [ ] Write tests for raw-byte order/role binding, original three-image behavior, unchanged front-detail mode, fifth-image rejection, changed-input rejection for each role, single-call POST timeout classification, and `creation_unknown` no-resubmit.
- [ ] Run the isolated target test file against the frozen baseline and confirm the new-mode and timeout tests fail for the missing behavior.

### Task 2: Implement minimal dual-back mode in the isolated bridge

**Files:**
- Modify `.muse_bridge/snapshots/muse-dual-back-20261104/implementation/src/kling_workflow/muse_bridge.py` only.
- Test with `.muse_bridge/snapshots/muse-dual-back-20261104/implementation/tests/test_dual_back.py`.

**Interfaces:**
- Add `reverse_worn` as a separate optional keyword; do not alter the existing `front_detail` role or rule text.
- Add CLI flag `--reverse-worn` and bind it to role 4. Reject simultaneous `--front-detail` and `--reverse-worn`.
- Add `image_dual_back_roles` validation for exactly four roles and four images at fixed 10 seconds / 9:16 / mute voice.
- Compose fixed role text: scene image controls model/scene/front appearance and existing bag; flat reverse controls back construction/details; storyboard controls only action/camera; worn-back image supplements only the back's worn position/proportion and cannot contribute identity, hair, glasses, bag, clothing colors, or background.

- [ ] Run the isolated target tests; verify existing three-image/front-detail cases remain unchanged and all four role slots use the exact original bytes.

### Task 3: Implement POST-only timeout and safe unknown evidence

**Files:**
- Modify `.muse_bridge/snapshots/muse-dual-back-20261104/implementation/src/kling_workflow/muse_client.py` only.
- If needed, modify the isolated `muse_bridge.py` processing-log adapter only to store the fixed safe category.
- Test using `httpx.MockTransport`; no real network calls.

**Interfaces:**
- POST uses connect 20s, read 180s, write 300s, pool 20s.
- GET and upload retain existing timeout behavior.
- Map write/connect/read timeouts to their fixed safe category and all other transport exceptions to `transport_other`; expose no raw exception text.
- The bridge records one `creation_unknown`, one POST attempt, and no automatic retry or receipt when response identity is unknown.

- [ ] Run timeout tests; assert the POST timeout settings, unchanged GET settings, one transport invocation, fixed category, and no resubmission.

### Task 4: Prepare review artifacts and checkpoint

**Files:**
- Create a new group-3 preview, prompt, and manifest in the task-specific history folder only after all four frozen input fingerprints match `主管四图素材核验与本次授权.json`.

- [ ] Verify the group-3 action storyboard and timeline hashes and use source 3.5–13.5 seconds mapped to output 0–10.
- [ ] Write a complete concise prompt with reference responsibilities, action timeline, no-dialogue behavior, 9:16/10-second limits, and same-source 3.5–13.5-second audio post window.
- [ ] Compute prompt and request-body SHA from the isolated bridge; save a preview and four-image manifest. Make no network call.
- [ ] Report isolated source/test hashes, exact preview parameters, four-role binding, action/audio windows, and prompt/body hashes to the supervisor for independent review. Wait for release before any POST.
