# Blender Short-Video Project Rules

## Scope and minimal reading
- Work only on this Blender 5.x YouTube Short pipeline.
- Read only the files needed for the current phase; do not load the whole project.
- Existing source of truth: `master_city/master_city.py`, `character-kit/roblox_characters.py`, `Voiceovers/sam.json`, and `camera_rig/camera_rig.blend`.
- Before any implementation, deeply analyze `Voiceovers/.json file`: schema, duration, word/token timestamps, pauses, confidence, transcript structure, and timing edge cases.
- Write the complete execution plan derived from that JSON analysis into `CLAUDE.md` before editing scripts or the Blender scene; include scenes, shots, camera beats, character actions, captions, SFX, audio mix, frame timing, validation, and delivery steps.
- Treat `Voiceovers/.json file` as word-level narration timing. Ask for the audio path if it is not supplied.
- Do not inspect `.blend` internals unless the current phase requires the camera rig.

## Codebase-memory rule
- Use the existing indexed `codebase-memory-mcp` project for code discovery and understanding; do not re-index the repository by default.
- Prefer this order: `search_graph` for symbols, `trace_path` for callers/callees and impact, `get_code_snippet` for source, `query_graph` for complex relationships, and `get_architecture` for project structure.
- Use `search_code` or `rg` only for string literals, configuration/non-code files, or when the graph does not provide enough information.
- Do not use broad grep/glob searches as the first step when looking for code definitions or relationships.

## Project plan
1. **Inputs:** validate narration audio, word timestamps, camera rig, city, and selected/custom character.
2. **Scene build:** create/update the Blender 5.x scene, materials, characters, actions, camera, lighting, and timing.
3. **Render readiness:** validate frame rate, vertical resolution, audio sync, camera framing, missing assets, and Python errors.
4. **Delivery:** render a short preview, fix issues, then render the final upload-ready package and document settings.

- For each video, create any additional video-specific props, characters, environments, materials, animations, effects, lighting, or set dressing required by the approved storyboard. Keep additions modular, deterministic, configurable, and documented in the phase handoff.

## Phased execution and approvals
- Work on one phase at a time; never silently start the next phase.
- Before each phase, state its goal, exact files to read/edit, inputs, and acceptance checks.
- Every phase must hand over a runnable Blender 5.x Python script or a clearly updated test script, with exact Blender run steps and expected results.
- At the end of every phase, provide the complete phase script in a copy-paste-ready code block; do not provide only partial snippets. Include its file path, Blender 5.x run steps, and expected result.
- After each phase, run the smallest relevant validation, mark the phase complete (or blocked), and update `PROGRESS.md` before stopping.
- `PROGRESS.md` must record: phase, status, files changed, script handoff path, Blender test command/steps, validation result, known issues, next phase, and approval state.
- Use checkbox tracking in `PROGRESS.md`: mark completed items with `[x]` or `✅`, and leave incomplete items as `[ ]`.
- Stop after recording a completed phase and wait for user approval before continuing; if blocked, ask one concise question.
- On startup, read `CLAUDE.md` and only `PROGRESS.md` plus files listed for the active phase; resume from the first incomplete phase.

## Implementation quality
- Produce clean, deterministic, idempotent Blender 5.x Python; avoid hidden state, arbitrary delays, and destructive overwrites.
- Keep paths configurable, preserve supplied templates, and fail clearly when an input is missing or invalid.
- Do not mark a phase complete unless its handoff script is syntactically valid, safe to run in Blender 5.x, and ready for the user to test.
- “Upload-ready” includes the vertical video, synchronized narration, balanced SFX, burned-in or separately exported captions/subtitles, correct audio mix, thumbnail/metadata notes, and final export settings.
- The final scene must open, play, render, and export as a vertical YouTube Short with narration synchronized to word timestamps.
- Never claim render-ready until the script has been run in Blender 5.x and the required checks pass.
