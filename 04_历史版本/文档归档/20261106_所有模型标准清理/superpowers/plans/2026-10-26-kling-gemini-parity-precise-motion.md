# Kling Gemini-Parity Precise Motion Implementation Plan

> 历史实施计划（2026-10-26）。当前要求以 [`docs/当前需求与审查口径.md`](../../当前需求与审查口径.md) 为准；本文中的固定时长、固定画幅或旧分工仅保留作实施历史。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (\`- [ ]\`) syntax for tracking.

**Goal:** Make the Kling project expose the same material, version, review, approval and output flow as \`01图生视频\`, while adding precise reference-video motion reconstruction and source-image aspect-ratio preservation.

**Architecture:** Treat \`01图生视频\` as the behavioral oracle for user-visible folders and version transitions. Keep Kling-specific upload and generation behind the existing client boundary. Extend local video analysis and prompt review evidence without allowing tests or analysis to perform real paid or credentialed network calls.

**Tech Stack:** Python 3, pytest, Pillow, OpenCV, PowerShell wrappers.

**Spec:** \`docs/superpowers/specs/2026-10-26-kling-gemini-parity-precise-motion-design.md\`

## Global Constraints

- Preserve every existing uncommitted file and all historical runs.
- No real network, credential read, upload or paid generation in tests.
- Use red-green-refactor and record the failing and passing commands.
- Do not commit, push, merge, reset or clean; the user did not authorize Git history changes.
- The only intended backend difference from \`01图生视频\` is Kling instead of Gemini.

---

### Task 1: Implement full Gemini-flow parity and precise motion prompts

**Files:**
- Reference only: \`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频\AGENTS.md\`
- Reference only: \`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频\项目运行说明.md\`
- Reference only: \`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频\05_系统配置\video_factory.py\`
- Reference only: \`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频\05_系统配置\audit_video.py\`
- Modify: the smallest necessary files under \`src/kling_workflow/\`, \`04系统配置/\`, project workflow skill, and user-facing documentation.
- Test: the corresponding focused files under \`tests/\`.

**Interfaces:**
- Consumes: the exact Gemini project folder and version behavior plus the current Kling client/generation boundary.
- Produces: identical user-visible folder flow with Kling generation; dense local reference evidence; exact motion timeline fields; source-image ratio propagation and validation.

- [ ] **Step 1: Establish the behavioral inventory**

Read the four reference-only files and the live directory tree. Write an inventory in the task report covering input classification, required text files, version allocation, waiting-review output, explicit approval copy, historical preservation, modification-from-version behavior and final \`成片\` handling.

- [ ] **Step 2: Write failing directory-parity tests**

Add tests that create a temporary project with the Gemini directory names and assert that a Kling run discovers one SKU folder without nested reference subfolders, validates the same material roles, allocates a non-overwriting \`vNNN\` under \`02_待审核\`, and only copies to \`03_审核通过\` after an explicit approval action. Run the focused tests and record the expected failures.

- [ ] **Step 3: Implement the smallest directory-parity change**

Change only the path/configuration and workflow code required for those tests. Preserve Kling client calls behind dependency injection and keep all existing historical layouts readable if tests already guarantee compatibility.

- [ ] **Step 4: Write failing precise-analysis tests**

Add a synthetic video test with frames encoding: back-to-front turn, left-to-right prop transfer, full rotation, right-to-left transfer, arm opening, leg lift, garment adjustment, hand-in-pocket pose, side/back return and final head/arm pose. Assert that retained evidence is at most 0.25 seconds apart for a short clip, includes true scene cuts, and exports semantic-review slots for body orientation, left/right hand and prop state, steps, head/gaze, camera and shot continuity. Verify the test fails before implementation.

- [ ] **Step 5: Implement dense evidence and exact-review contract**

Update local analysis to retain deterministic 0.25-second evidence within a bounded memory budget. Update the review schema and project skill so the reviewing agent must inspect all dense sheets, emit a time-coded action timeline, preserve every visible action, record camera/shot continuity, and explicitly report conflicts instead of simplifying them.

- [ ] **Step 6: Write failing native-aspect tests**

Use a 1792×2400 primary image fixture and assert that the prepared first image preserves that aspect ratio without 9:16 padding, prompt markdown reports the source ratio rather than fixed 9:16, request construction accepts the prepared dimensions, and output validation compares the result with the primary-image ratio. Verify all tests fail for the current hard-coded behavior.

- [ ] **Step 7: Implement native-aspect propagation**

Remove the 1080×1920 canvas requirement and all fixed-9:16 prompt/validation text. Keep image size within current provider constraints using proportional resize only. Reject before paid submission when the selected Kling model cannot express or inherit the source ratio.

- [ ] **Step 8: Align wrappers and documentation**

Expose the same everyday actions and naming flow as \`01图生视频\`, changing only the provider wording and Kling-specific authorization gate. Document that prompt-authoring may consult official public Kling material online, while source analysis remains local unless the user explicitly authorizes an upload.

- [ ] **Step 9: Verify**

Run focused tests after each green step, then run the complete local suite. Confirm no test opens a real socket, reads real credentials, creates a Kling task or modifies either project’s real material/output folders. Write the commands, counts and any remaining concerns to the report.
