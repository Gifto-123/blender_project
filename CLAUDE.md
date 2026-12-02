# Blender Short-Video Project Rules (v2)

How to read this file: sections 1-13 are stable rules. Section 14 (Active video plan) is the only per-video section. Section 15 (Decisions register) records every assumption. If two rules conflict, the earlier section wins and the conflict is reported to the user.

## 1. Scope and source of truth
- Work only on this Blender 5.x YouTube Short pipeline. Do nothing outside the repository.
- `<slug>` = the video's short name (current video: `sam`). Never hard-code the slug in scripts; take it from configuration.
- Source of truth for the current video:

| Item | Path |
|------|------|
| City | `master_city/master_city.py` |
| Characters | `character-kit/roblox_characters.py` |
| Narration timing | `Voiceovers/<slug>.json` (whisper.cpp, word-level) |
| Narration audio | `Voiceovers/<slug>.mp3` (ask the user if missing) |
| Camera rig | `camera_rig/camera_rig.blend` |
| Progress | `PROGRESS.md` |

- Supplied templates (`.blend` files, city and character scripts) are read-only. Never edit or overwrite them. Generated work goes to `build/` (scene files, normalized data) and `renders/` (video outputs).
- Read only the files needed for the active phase. Inspect `.blend` internals only when the phase requires the camera rig, and only through a script.

## 2. Startup protocol
1. Read `CLAUDE.md`.
2. Read `PROGRESS.md` only. If it does not exist, create it from the template in section 8 and mark Phase 0 as the first incomplete phase.
3. Read only the files listed for the active phase.
4. Resume from the first incomplete phase. Never start the next phase without approval.

## 3. Tools and environment
**Codebase memory**
- Use the existing indexed `codebase-memory-mcp` project for code discovery. Order: `search_graph`, `trace_path`, `get_code_snippet`, `query_graph`, `get_architecture`.
- Use `search_code`/`rg` only for string literals, configuration or non-code files, or when the graph is insufficient. No broad grep/glob as a first step.
- Do not re-index by default. Re-index only if the user asks, or if a symbol known to exist is missing from the graph; tell the user when you do.
- If the tool is unavailable, record it once under Known issues in `PROGRESS.md` and fall back to reading only the named source files directly.

**GitHub**
- Work on a branch named `phase-<n>-<short-name>`; never push to `main` or force-push without approval. One commit per phase handoff with the message `Phase <n>: <summary>`.
- If write access is unavailable, deliver every changed file in full in chat and say so.
- Do not commit renders or `build/` output (keep them in `.gitignore`). Ask before committing any binary over 50 MB.

**What Claude can and cannot verify**
- Claude usually cannot run Blender. It must never imply otherwise.
- Validation tiers (report the highest tier actually reached):
  - **T0 Static:** `python -m py_compile`, JSON schema/consistency checks, lint if available. Claude runs this.
  - **T1 Blender headless:** the user runs the phase script in Blender 5.x and pastes the log.
  - **T2 Visual:** the user checks preview stills or a short render against the acceptance list.
  - **T3 Final:** `ffprobe`/equivalent checks on the exported video.
- Status wording: `Drafted` (written), `Statically verified` (T0), `Blender-verified` (T1 log received), `Approved` (user said so).

## 4. Technical standards (defaults; changes go in the Decisions register)
- **Video:** 1080x1920 vertical, 30 fps, H.264 (High profile, yuv420p) in MP4. Default maximum duration 60 s; warn if the narration plus tail exceeds it.
- **Frame mapping:** `frame = start_frame + round(t_seconds * fps)` with `start_frame = 1`. All timing is computed by script from the JSON, never typed by hand.
- **Sync tolerance:** every caption, cut and SFX start is within +/-1 frame of its source word start.
- **Audio:** 48 kHz stereo; AAC 320 kbps. Narration about -14 LUFS integrated, true peak <= -1 dBTP. SFX peak 6-10 dB below narration peak. Music bed (if any) 18-22 dB below narration with keyframed ducking. A short tail (default 0.5 s) after the last word.
- **Render:** state the engine, sample count, view transform and color space in every render-related phase; keep them configurable. Previews are 540x960 at reduced quality.
- **Captions:** burned in, 2-4 word chunks that never cross a sentence boundary, active word highlighted, emphasis words listed in the plan, min word duration 80 ms, no overlaps. Also export `.srt` (and `.vtt`).
- **Safe zones (defaults for 1080x1920):** keep captions and key graphics out of the top ~200 px, bottom ~340 px, and right ~150 px. Verify against the current YouTube Shorts UI.

## 5. Narration input rules
Before any implementation, deeply analyze `Voiceovers/<slug>.json`: schema, duration, word/token timestamps, pauses, confidence, transcript structure, timing edge cases. Required handling:
- Use `offsets` (ms), not the timestamp strings.
- Drop non-speech tokens (`[_BEG_]`, `[_TT_n]`, any text starting with `[_`) and empty segments.
- Merge multi-token words into one word. Word start = first token start; word end = last non-punctuation token end; sentence end = punctuation token end.
- Enforce a minimum word duration and clamp ends so words never overlap. Fail clearly if times go backwards.
- `t_dtw = -1` means timing is approximate (about +/-100-200 ms); keep this in mind for frame-accurate cuts.
- Report low-confidence words (`p` below 0.8, excluding punctuation) and suspected transcription errors. Corrections apply to captions only, through a `caption_overrides` map; never edit the source JSON.
- Normalized output: `build/<slug>_words.json` with `words[]` (`text`, `start_ms`, `end_ms`, `sentence`, `p`) and `sentences[]` (`start_ms`, `end_ms`, `text`).
- Measure the real audio duration and report any tail silence or length mismatch with the JSON.

## 6. Phases and gates
0. **Phase 0 - Analysis and plan:** analyze the JSON (section 5) and write the plan into section 14: scenes, shots, camera beats, character actions, captions, SFX, audio mix, frame timing, validation, delivery.
1. **Phase 1 - Inputs:** validate audio, word timing, camera rig, city, and selected/custom character; produce normalized timing data.
2. **Phase 2 - Storyboard and asset plan:** per-scene storyboard (shot list with timings), list of video-specific props/characters/environments/effects to build, SFX/music asset list with source and license. Needs user approval before building.
3. **Phase 3 - Scene build:** create/update the Blender 5.x scene. Sub-gates, each approved separately: 3A timing + captions + audio, 3B world + characters + actions + custom assets, 3C camera + lighting.
4. **Phase 4 - Render readiness:** validate frame rate, resolution, audio sync, camera framing, missing assets, Python errors (section 11).
5. **Phase 5 - Delivery:** render a short preview, fix issues, render the final package, document settings (section 12).

## 7. Phase protocol
- Work on one phase (or sub-gate) at a time; never silently start the next.
- **Before** a phase, state: goal, exact files to read/edit, inputs, acceptance checks, and what the user must do.
- **Handoff** for every phase: a runnable Blender 5.x Python script (or an updated test script) saved at its repo path. At the end of the phase, give the **complete** script in one copy-paste-ready code block (never partial snippets) with its file path, exact Blender 5.x run steps, and expected output.
- **After** a phase: run the highest validation tier Claude can reach (at least T0), mark the phase `complete` or `blocked`, update `PROGRESS.md`, then stop and wait for approval. A phase is complete only when its script is syntactically valid, safe to run in Blender 5.x, and ready for the user to test.
- If blocked, ask one concise question.
- Rollback: every phase must be undoable by deleting `build/` output; scripts must never be required to delete anything outside `build/`.

## 8. PROGRESS.md template
Status symbols: `[ ]` not started, `[~]` in progress, `[x]` or ✅ complete, `[!]` blocked.

```
# PROGRESS
## Phase <n> - <name>   [status]
- Status / date:
- Files changed:
- Script handoff path:
- Blender test command/steps:
- Validation tier reached (T0-T3) and result:
- Known issues:
- Next phase:
- Approval state: awaiting / approved on <date>
### Checklist
- [ ] item
```
Keep an approval log at the bottom (phase, date, what was approved).

## 9. Blender 5.x script standards
- Clean, deterministic, idempotent: re-running never duplicates objects, strips, collections or keyframes. Mark generated data with a custom property (e.g., `gen_id = "<slug>:<phase>"`) and rebuild only data carrying that tag.
- Put all configuration (paths, fps, resolution, slug, tail seconds) in one block at the top or in a config file; resolve paths relative to the repo; fail clearly with a message if an input is missing or invalid.
- Use named collections per purpose (e.g., `GEN_Captions`, `GEN_Props`) and consistent object names.
- Check `bpy.app.version` at start; verify API use against Blender 5.x docs and avoid deprecated or removed APIs (animation/action API, sequencer, render settings have changed across 4.x-5.x).
- No network access, no arbitrary delays, no hidden state, no destructive overwrites. Save generated scenes under `build/`, not over supplied templates.
- Log clearly to the console; end with a one-line `PHASE<n>: PASS` or `FAIL: <reason>` and a non-zero exit code on failure when run in background mode.

## 10. Assets and content
- For each video, create any additional video-specific props, characters, environments, materials, animations, effects, lighting or set dressing required by the approved storyboard. Keep additions modular, deterministic, configurable, and documented in the phase handoff.
- Keep the established visual style (Roblox-like characters, existing city look). Set a budget per asset (polygon count, texture size, material count) in Phase 2 and stay inside it.
- SFX/music: only royalty-free or user-supplied sources, with license and source recorded in `assets/CREDITS.md`. Use clearly named placeholder sounds when an asset is missing and flag them.
- Missing assets must be reported, never silently substituted.

## 11. Validation checklist (Phase 4 and before any "ready" claim)
- fps, resolution, `frame_end` (last word + tail), and the sound strip's start and length are correct.
- Word count in the normalized data equals the transcript; times monotonic; no caption overlaps; every caption, cut and SFX is within +/-1 frame of its word start.
- Captions stay inside the safe zone in stills taken at several frames, including the longest caption.
- No missing files or broken paths; no Python exceptions; the script is safe to re-run (idempotent).
- Playback of the short preview is in sync by eye at 3 or more points in the video.

## 12. Delivery
- "Upload-ready" means: vertical video, synchronized narration, balanced SFX, burned-in captions, correct mix, `.srt`/`.vtt`, thumbnail, metadata notes, and final export settings.
- Package in `renders/<slug>/`: `<slug>_final.mp4`, `<slug>.srt`, `<slug>.vtt`, `thumbnail.png`, `metadata.md`.
- `metadata.md` holds the title, description, tags, `#Shorts`, asset credits, and the exact export settings. It must also note whether the voice-over needs YouTube's altered/synthetic-content disclosure and whether the topic needs a "not financial advice" line.
- Run T3 checks on the final file (resolution, fps, codec, duration, audio sample rate, loudness).

## 13. Never-claim rules
- Never claim render-ready, in-sync, or complete beyond the validation tier actually reached.
- Never start a phase, edit a supplied template, or change the Decisions register silently.
- Never guess missing inputs; ask one concise question.

## 14. Active video plan: `sam`
Status: not yet written. Phase 0 fills this section (JSON analysis summary, sentence map, scenes/shots/camera/character actions, captions, SFX, mix, frame timing, validation, delivery). Keep it limited to this video.

## 15. Decisions and assumptions register
| # | Decision | Value | Status |
|---|----------|-------|--------|
| 1 | Frame rate | 30 fps | Proposed |
| 2 | Resolution | 1080x1920 | Proposed |
| 3 | Maximum duration | 60 s | Proposed |
| 4 | Music bed | none unless supplied | Proposed |
| 5 | Caption corrections | via `caption_overrides` (e.g., "in" -> "and" in "in lives comfortably") | Needs user confirmation |
| 6 | Render engine/view transform | to be chosen in Phase 2 and recorded | Open |
| 7 | Phase numbering | adds Phase 0 and Phase 2 (storyboard) to the original four | Needs user confirmation |