# Numbered Reference-Group Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `开始生成 + 款号` select every direct numbered reference subfolder under that SKU, while `开始生成 + 款号 数字` selects only the exact numbered subfolder and stops when it is missing.

**Architecture:** Add a pure local resolver that validates one SKU parent and its direct `款号 数字` children without scanning other SKUs. Expose the resolver through the workflow/CLI selection path and document the batch-versus-explicit semantics; paid submission remains behind the existing prompt-SHA and current-message confirmation gate.

**Tech Stack:** Python 3.12, pathlib, pytest, PowerShell wrapper, Markdown rules.

**Spec:** `docs/当前需求与审查口径.md`

## Global Constraints

- Only direct child folders of `01_素材库/<SKU>` matching `<SKU> <digits>` are numbered reference groups.
- An unqualified SKU command selects all matching numbered groups; it never silently falls back to another SKU or an unrequested group.
- An explicitly numbered command selects exactly `<SKU> <digits>`; if absent, stop and request confirmation.
- Each selected group keeps its own analysis, prompt, asset fingerprint, MCP cache scope, task, output, and processing log.
- Do not call a paid Kling endpoint in tests; all selection tests are local and use temporary directories.

### Task 1: Add failing selection tests

**Files:**
- Modify: `tests/test_importer.py`
- Test: `tests/test_importer.py`

**Interfaces:**
- Planned resolver: `select_numbered_reference_groups(materials_root, sku, requested_number=None) -> dict[str, object]`.

- [ ] **Step 1: Write tests for batch selection, exact selection, and missing explicit selection.**
- [ ] **Step 2: Run the focused tests and verify they fail because the resolver is absent.**

### Task 2: Implement the local numbered-group resolver

**Files:**
- Create: `src/kling_workflow/reference_groups.py`
- Modify: `src/kling_workflow/importer.py`
- Test: `tests/test_importer.py`

**Interfaces:**
- `select_numbered_reference_groups(materials_root: str | Path, sku: str, requested_number: str | int | None = None) -> dict[str, object]` returns `mode`, `sku`, `parent`, `groups`, and `missing` using only direct children.
- Group records contain only safe local names/paths and a numeric `number`; no credentials, URLs, or prompt content.

- [ ] **Step 1: Implement safe direct-child enumeration and numeric ordering.**
- [ ] **Step 2: Implement exact-number selection and a fail-closed missing result.**
- [ ] **Step 3: Run the focused tests and verify all resolver cases pass.**

### Task 3: Wire selection into the workflow command path

**Files:**
- Modify: `src/kling_workflow/cli.py`
- Modify: `04系统配置/运行可灵工作流.ps1`
- Test: `tests/test_cli.py`

**Interfaces:**
- Add optional `--reference-number` to the local batch-selection/submit path; retain the existing single-SKU behavior for legacy flat folders.
- Return a structured missing-group result without creating a paid task.

- [ ] **Step 1: Add failing CLI tests for omitted number and explicit number.**
- [ ] **Step 2: Add the resolver call before any paid submission and preserve the existing prompt-SHA gate per selected group.**
- [ ] **Step 3: Run focused CLI tests.**

### Task 4: Update live rules and operator instructions

**Files:**
- Modify: `docs/当前需求与审查口径.md`
- Modify: `项目运行说明.md`
- Modify: `.agents/skills/kling-image-to-video/SKILL.md`
- Modify: `04系统配置/全局固定规则.md`
- Modify: `04系统配置/图生视频规则.md`

- [ ] **Step 1: Document the exact command semantics and missing-folder pause condition.**
- [ ] **Step 2: State that each child group is isolated and no other SKU is read.**
- [ ] **Step 3: Scan for contradictory wording and run the skill-contract tests.**

### Task 5: Verify the change

- [ ] **Step 1:** Run resolver and CLI focused tests.
- [ ] **Step 2:** Run the real-directory structure test without calling Kling.
- [ ] **Step 3:** Run the full suite once after code freeze and record the exact result in the processing log.

