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
Status: Phase 0 written (JSON analysis done by full manual read of `Voiceovers/sam.json`; `tools/analyze_narration.py` prints the confirmed figures). Items marked **[RECONCILE]** must be matched to `master_city.py` / `roblox_characters.py` / the camera rig in Phase 1; they were not read for this plan. Frame numbers use `frame = 1 + round(t * 30)` and are the expected values; the script's output is authoritative.

### 14.1 JSON analysis
- whisper.cpp, `ggml-medium.en`, English. One `transcription[]` entry per word; times in `offsets` (ms). Token `p` is the only confidence signal; `t_dtw` is always -1, so token timing is approximate (+/-100-200 ms).
- About 119 words, 13 sentences. Last spoken token ends at 36,110 ms (36,160 ms including the final segment marker); last word "more" ends at 35,960 ms. Pace is about 3.3 words/s (~198 wpm), which is brisk.
- `sam.mp3` is 958,193 bytes (at most ~212 kbps for 36 s). Real duration is measured by the Phase 0 script; any tail silence is reported.
- Decoder window restart at 28,440 ms (empty `[_BEG_]` entry): filtered; there is no real pause between sentences 10 and 11.
- Word start differs from segment start for " He" (5,160 vs 5,200 ms) and " Because" (33,120 vs 33,160 ms): use token times for captions, first-word start for scene cuts.
- Zero-duration words: "it" (28,240), "of" (30,450), "it" (30,540). Very short words (" a" 20 ms, " he" 10 ms) get the 80 ms minimum, clamped to the next word start.
- Low-confidence words (p < 0.8): first "$1,000" (p 0.70/0.73, 850 ms), "in" (0.55, 6,590 ms), first "lifestyle" (0.63, 22,580 ms), second "paycheck" (0.76, 20,900 ms).
- Suspected transcription error: "in lives comfortably" is probably "and lives comfortably". Caption-only override `in` -> `and` at 6,590 ms (Decision #5 pending).
- Multi-token words: `$1,000`, `$3,000` (4 tokens each), "Bigger", contractions. Each is one caption word; the pop animation triggers on the `$` token start.

### 14.2 Sentence map and pauses (pause = gap from last word end to the sentence's final punctuation, approx.)
| # | Start-end (s) | Pause | Text |
|---|---------------|-------|------|
| 1 | 0.04-4.16 | 0.52 | Imagine getting a $1,000 raise, but somehow having less money than before. |
| 2 | 4.16-5.15 | 0.45 | Meet Sam. |
| 3 | 5.20-8.76 | 0.40 | He earns $3,000 a month in lives comfortably, then he gets promoted. |
| 4 | 8.76-11.74 | 0.46 | Instead of saving the extra money, he upgrades everything. |
| 5 | 11.74-14.20 | 0.36 | Bigger house, newer car, expensive restaurants. |
| 6 | 14.20-17.96 | 0.48 | His income increased by $1,000, but so did his monthly spending. |
| 7 | 17.96-21.86 | 0.59 | Six months later, he's earning more than ever, but he's still living paycheck to paycheck. |
| 8 | 21.86-23.86 | 0.39 | This is called lifestyle inflation. |
| 9 | 23.86-25.24 | 0.35 | And here's the dangerous part. |
| 10 | 25.24-28.44 | 0.20 | Every time your income increases, your expectations can increase with it. |
| 11 | 28.46-30.80 | 0.26 | The trick, when you get a raise, don't spend all of it. |
| 12 | 30.80-33.12 | 0.20 | Increase your savings before increasing your lifestyle. |
| 13 | 33.16-36.11 | 0.15 | Because getting richer isn't just about earning more, it's about keeping more. |

### 14.3 Frame timing
- 1080x1920, 30 fps, `start_frame` 1, tail 0.5 s after the last token. Expected `frame_end` = 1099 (video about 36.6 s, under the 60 s limit).
- Audio: `Voiceovers/sam.mp3` as a sound strip at frame 1, no offset, 48 kHz project rate.
- All cut, caption and SFX frames come from `build/sam_words.json`; nothing is typed by hand.

### 14.4 Scenes, shots, camera beats, character actions
Frame ranges are first-word start to next scene start. Times are word starts in seconds. Locations and animation names are **[RECONCILE]**.
1. **Hook, f1-126 (0.04-4.16 s).** 1A (to 2.07): close-up of an empty hand/desk; "$1,000" (0.85) pops as 3D text; slow push-in. 1B (2.07-4.16): cut on "but" (2.07) to a shrinking wallet; dolly-out on "less money" (2.72); hold through the 0.5 s pause.
2. **Meet Sam, f126-157 (4.16-5.20 s).** Hard cut to Sam, full body, city street. Whip-pan to him at 4.16; name tag pops on "Sam" (4.56). Wave or idle.
3. **The raise, f157-264 (5.20-8.76 s).** Sam at an office/cafe desk. "$3,000" (5.55): counter ticks up. "comfortably" (7.02): relaxed idle, slow orbit. "promoted" (8.12): celebration action on the word start.
4. **The upgrades, f264-427 (8.76-14.20 s).** "upgrades" (10.53): Sam walks forward, short push. Montage cuts on word starts: house at 11.74 ("Bigger"), car at 12.42 ("newer"), restaurant at 12.95 ("expensive"); slow push or truck in each.
5. **Income vs spending, f427-540 (14.20-17.96 s).** Split frame or two shots: green "+$1,000" bar rises at 15.33; red spending bar rises to match at "monthly" (16.90). Static camera with slight push; Sam shrugs at 17.48.
6. **Paycheck to paycheck, f540-657 (17.96-21.86 s).** "Six months later" (17.96): time-skip title card/wipe. "earning more than ever" (18.80-19.67): Sam confident in a nicer setting. "but" (19.67): mood drop, dolly-out. "paycheck to paycheck" (20.40-21.86): Sam checks an empty wallet; slow push-in on his face.
7. **Lifestyle inflation, f657-758 (21.86-25.24 s).** "lifestyle inflation" (22.58): large title text on an inflating balloon/scale. "dangerous part" (24.42): red-tinted warning, 3-4 frame low-amplitude camera shake.
8. **Expectations, f758-855 (25.24-28.44 s).** Up-arrow rises on "income increases" (25.86); a higher "expectations" bar rises on "expectations can increase" (26.86); camera tilts up.
9. **The trick, f855-996 (28.46-33.16 s).** "trick" (28.58): Sam turns to camera. "raise" (29.42): coin/chime. "don't spend all of it" (29.75-30.80): Sam pushes a stack of cash away. "Increase your savings" (30.80): coins drop into a jar (fill animation). "before increasing your lifestyle" (31.68): slow pull-back from the jar.
10. **Takeaway, f996-1084 (33.16-36.11 s), hold to f1099.** "richer" (33.72): Sam stands next to a full jar. "keeping more" (35.49): push-in on Sam smiling with the jar; hold the final frame through the tail.

### 14.5 Captions
- Burned in from `sam_words.json` per section 4; emphasis words: `$1,000`, `$3,000`, `raise`, `less`, `promoted`, `everything`, `spending`, `paycheck`, `lifestyle inflation`, `dangerous`, `expectations`, `savings`, `keeping more`.
- Safe-zone box for 1080x1920: x 60-900 px, y 700-1450 px (top ~200 px, bottom ~340 px, right ~150 px reserved).
- Also export `sam.srt` and `sam.vtt` using the same chunks and overrides.

### 14.6 SFX (placeholders; assets to be supplied or sourced royalty-free, credits in `assets/CREDITS.md`)
| Time (s) | Cue |
|----------|-----|
| 0.85 | soft cash register ("$1,000") |
| 2.07 | downward swoosh / record scratch ("but") |
| 4.56 | pop ("Sam") |
| 5.55 | cash register ("$3,000") |
| 8.12 | level-up chime ("promoted") |
| 10.53, 11.74, 12.42, 12.95 | whooshes (walk and cuts) |
| 15.33 | cash register (+$1,000) |
| 16.90 | negative buzz (spending) |
| 17.96 | clock tick / time whoosh |
| 19.67 | mood-drop thud |
| 20.90 | single coin / empty-wallet flutter |
| 22.58 | impact hit ("lifestyle") |
| 24.42 | warning sting ("dangerous") |
| 26.18 | short riser ("increases") |
| 29.42 | chime ("raise") |
| 30.80-31.68 | three coin drops into the jar |
| 35.49 | success chime ("keeping more") |

### 14.7 Audio mix
Per section 4: narration about -14 LUFS, true peak <= -1 dBTP; SFX 6-10 dB below narration peak and not masking any word's first 100 ms; no music bed unless supplied (Decision #4); 0.5 s tail; stereo 48 kHz.

### 14.8 Validation and delivery
- Validation: section 11, plus the Phase 0 script's `PHASE0: PASS` on the real `sam.json` and `sam.mp3` (word count about 119, 13 sentences, audio at least as long as the narration).
- Delivery: section 12 package in `renders/sam/`; preview 540x960 first.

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