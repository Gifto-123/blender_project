# Project Progress

Use this file to track phase completion. Mark finished items with `[x]` or `✅`. Symbols: `[ ]` not started, `[~]` in progress, `[x]` complete, `[!]` blocked.

## Current phase

- [~] Phase 0 - Analysis and plan
- Status: Drafted and statically verified (T0). Waiting for the user to run the script (T1) and approve.
- Approval: awaiting

## Phase checklist

- [~] Phase 0 - Analysis and plan (JSON analyzed, plan written into CLAUDE.md section 14)
  - [x] `Voiceovers/sam.json` fully read and analyzed
  - [x] Plan written into `CLAUDE.md` section 14
  - [x] `tools/analyze_narration.py` written and T0-checked (compile, synthetic fixture, failure cases)
  - [ ] Script run by the user on the real `sam.json` + `sam.mp3` (T1) with `PHASE0: PASS`
  - [ ] Real figures compared with section 14 (about 119 words, 13 sentences, `frame_end` 1099)
  - [ ] User approval
- [ ] Phase 1 - Inputs validated
- [ ] Phase 2 - Storyboard and asset plan approved
- [ ] Phase 3A - Timing, captions, audio
- [ ] Phase 3B - World, characters, actions, custom assets
- [ ] Phase 3C - Camera and lighting
- [ ] Phase 4 - Render readiness checks passed
- [ ] Phase 5 - Preview rendered and reviewed
- [ ] Phase 5 - Final delivery completed

## Phase 0 - Analysis and plan   [~]

- Status / date: Drafted, statically verified.
- Files changed: `CLAUDE.md` (section 14 filled), `PROGRESS.md`, `tools/analyze_narration.py` (new).
- Script handoff path: `tools/analyze_narration.py`
- Blender 5.x test command/steps:
  - Blender: `blender --background --python tools/analyze_narration.py -- --slug sam` (run from the repo root)
  - Plain Python: `python tools/analyze_narration.py --slug sam`
  - Expected: a report ending in `PHASE0: PASS`; files `build/sam_words.json` and `build/sam_analysis.json`; about 119 words, 13 sentences, `frame_end` 1099, 4 low-confidence words, 3 zero-duration words, decoder restart at 28440 ms.
- Validation tier reached: T0. `py_compile` passed; a synthetic fixture exercised special-token filtering, multi-token words, contractions, zero-duration words, the caption override, decoder restarts, min-duration clamping and the MP3 duration walk (400 frames gave 10.449 s as expected); backwards-time input and a missing JSON both fail with `PHASE0: FAIL` and exit code 1. Not run on the real data (the files are not available to Claude here).
- Known issues:
  - Real-data figures in section 14 come from a manual read; the script confirms them.
  - GitHub write access was not available (branch creation was not approved), so changes are delivered as files and not committed.
  - `codebase-memory-mcp` is not connected in this session; Phase 1 will read `master_city.py` and `roblox_characters.py` directly.
  - City, character and camera-rig details in section 14.4 are **[RECONCILE]** items for Phase 1.
- Next phase: Phase 1 - Inputs
- Approval state: awaiting

## Approval log

| Phase | Date | What was approved |
|-------|------|-------------------|
| - | - | - |