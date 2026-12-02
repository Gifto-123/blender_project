"""Phase 0 - narration analysis and normalization (Blender 5.x or plain Python 3).

Reads a whisper.cpp word-level JSON, applies the rules in CLAUDE.md section 5,
prints an analysis report, and writes build/<slug>_words.json and
build/<slug>_analysis.json. Does not import bpy, so it runs in either
Blender's Python or a normal Python 3 install. Never modifies the source JSON.

Run in Blender 5.x (background):
    blender --background --python tools/analyze_narration.py -- --slug sam
Run in plain Python:
    python tools/analyze_narration.py --slug sam

Ends with "PHASE0: PASS" (exit 0) or "PHASE0: FAIL: <reason>" (exit 1).
"""
import argparse
import json
import math
import os
import shutil
import string
import sys

# ----------------------------- CONFIG ---------------------------------------
CONFIG = {
    "slug": "sam",
    "fps": 30,
    "start_frame": 1,
    "tail_seconds": 0.5,
    "min_word_ms": 80,
    "low_confidence": 0.8,
    "max_duration_s": 60.0,
    # Caption-only corrections (CLAUDE.md section 5). The source text is kept.
    # Decision #5 in CLAUDE.md is still "Needs user confirmation".
    "caption_overrides": [
        {"match": "in", "start_ms": 6590, "text": "and"},
    ],
}
# -----------------------------------------------------------------------------

PUNCT = set(string.punctuation)


class PhaseError(Exception):
    pass


def repo_root():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        return os.path.dirname(here)
    except NameError:  # e.g. run from a Blender text editor
        return os.getcwd()


def to_frame(t_ms, fps, start_frame):
    """frame = start_frame + round(t_seconds * fps), rounding half up."""
    return start_frame + int(math.floor(t_ms / 1000.0 * fps + 0.5))


def is_special(text):
    return text.strip().startswith("[_")


def is_punct_only(text):
    s = text.strip()
    return bool(s) and all(c in PUNCT for c in s)


def parse_words(data):
    """Return (words, notes). Implements CLAUDE.md section 5 handling."""
    if "transcription" not in data or not isinstance(data["transcription"], list):
        raise PhaseError("JSON has no 'transcription' list")
    notes = {"decoder_restarts_ms": [], "segment_start_mismatch": []}
    words = []
    cur = None

    def close():
        nonlocal cur
        if cur is not None:
            words.append(cur)
            cur = None

    for idx, seg in enumerate(data["transcription"]):
        toks = seg.get("tokens", [])
        real = [t for t in toks if not is_special(t["text"])]
        if not real:
            if idx > 0 and any(t["text"].strip() == "[_BEG_]" for t in toks):
                notes["decoder_restarts_ms"].append(seg["offsets"]["from"])
            continue
        first_new_word = True
        for t in real:
            txt = t["text"]
            a, b = t["offsets"]["from"], t["offsets"]["to"]
            if b < a:
                raise PhaseError("token end before start at %d ms (%r)" % (a, txt))
            starts_word = txt.startswith(" ") or cur is None
            if starts_word:
                close()
                cur = {"text": "", "start_ms": a, "end_ms": a, "p": 1.0,
                       "tokens": [], "sentence_end_ms": None, "seg_from": seg["offsets"]["from"]}
                if first_new_word and a != seg["offsets"]["from"]:
                    notes["segment_start_mismatch"].append(
                        {"word": txt.strip(), "segment_ms": seg["offsets"]["from"], "token_ms": a})
            first_new_word = False
            cur["text"] += txt.strip() if starts_word else txt
            cur["tokens"].append({"text": txt, "from": a, "to": b, "p": t["p"]})
            core = starts_word or not is_punct_only(txt)
            if core:
                cur["end_ms"] = max(cur["end_ms"], b)
                cur["p"] = min(cur["p"], t["p"])
            if is_punct_only(txt) and txt.strip()[-1] in ".?!":
                cur["sentence_end_ms"] = b
    close()
    if not words:
        raise PhaseError("no spoken words found")
    return words, notes


def normalize(words, cfg):
    """Min duration, no overlaps, monotonic check, sentence assignment."""
    for i in range(1, len(words)):
        if words[i]["start_ms"] < words[i - 1]["start_ms"]:
            raise PhaseError("times go backwards at word %d (%r)" % (i, words[i]["text"]))
    zero = []
    for i, w in enumerate(words):
        if w["end_ms"] <= w["start_ms"]:
            zero.append({"word": w["text"], "start_ms": w["start_ms"]})
        w["end_ms"] = max(w["end_ms"], w["start_ms"] + cfg["min_word_ms"])
        if i + 1 < len(words):
            nxt = words[i + 1]["start_ms"]
            if nxt > w["start_ms"]:
                w["end_ms"] = min(w["end_ms"], nxt)
    sentences, cur, s_idx = [], [], 0
    for w in words:
        w["sentence"] = s_idx
        cur.append(w)
        if w["sentence_end_ms"] is not None or w is words[-1]:
            end = w["sentence_end_ms"] if w["sentence_end_ms"] is not None else w["end_ms"]
            sentences.append({
                "index": s_idx,
                "start_ms": cur[0]["start_ms"],
                "end_ms": end,
                "text": " ".join(x["text"] for x in cur),
                "word_count": len(cur),
                "pause_after_ms": max(0, end - cur[-1]["end_ms"]),
            })
            cur, s_idx = [], s_idx + 1
    for w in words:
        w["caption_text"] = w["text"]
        for o in cfg["caption_overrides"]:
            if w["text"].strip(string.punctuation) == o["match"] and w["start_ms"] == o["start_ms"]:
                w["caption_text"] = w["text"].replace(o["match"], o["text"], 1)
    return sentences, zero


# ---- audio duration (pure-Python MP3 frame walk; no dependencies) -----------
_BR_V1_L3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_BR_V2_L3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def mp3_duration_seconds(path):
    with open(path, "rb") as f:
        buf = f.read()
    pos = 0
    if buf[:3] == b"ID3" and len(buf) >= 10:
        size = (buf[6] << 21) | (buf[7] << 14) | (buf[8] << 7) | buf[9]
        pos = 10 + size
    total, frames = 0.0, 0
    while pos + 4 <= len(buf):
        h = buf[pos:pos + 4]
        if h[0] == 0xFF and (h[1] & 0xE0) == 0xE0:
            ver, layer = (h[1] >> 3) & 3, (h[1] >> 1) & 3
            br_i, sr_i, pad = (h[2] >> 4) & 15, (h[2] >> 2) & 3, (h[2] >> 1) & 1
            if ver != 1 and layer == 1 and 0 < br_i < 15 and sr_i < 3:
                sr = _SR[ver][sr_i]
                if ver == 3:
                    br, spf, flen = _BR_V1_L3[br_i] * 1000, 1152, 144 * _BR_V1_L3[br_i] * 1000 // sr + pad
                else:
                    br, spf, flen = _BR_V2_L3[br_i] * 1000, 576, 72 * _BR_V2_L3[br_i] * 1000 // sr + pad
                total += spf / float(sr)
                frames += 1
                pos += max(flen, 4)
                continue
        pos += 1
    if frames == 0:
        raise PhaseError("no MP3 frames found in %s" % path)
    return total


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", default=CONFIG["slug"])
    ap.add_argument("--json")
    ap.add_argument("--audio")
    ap.add_argument("--out-dir")
    ap.add_argument("--fps", type=int, default=CONFIG["fps"])
    a = ap.parse_args(argv)
    cfg = dict(CONFIG)
    cfg["fps"] = a.fps
    root = repo_root()
    json_path = a.json or os.path.join(root, "Voiceovers", a.slug + ".json")
    audio_path = a.audio or os.path.join(root, "Voiceovers", a.slug + ".mp3")
    out_dir = a.out_dir or os.path.join(root, "build")
    if not os.path.isfile(json_path):
        raise PhaseError("narration JSON not found: %s" % json_path)
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    words, notes = parse_words(data)
    sentences, zero = normalize(words, cfg)
    last_token_ms = max(t["to"] for w in words for t in w["tokens"])
    dur_s = last_token_ms / 1000.0
    frame_end = to_frame(last_token_ms + cfg["tail_seconds"] * 1000, cfg["fps"], cfg["start_frame"])
    low = [{"word": w["text"], "start_ms": w["start_ms"], "min_p": round(w["p"], 3)}
           for w in words if w["p"] < cfg["low_confidence"]]

    audio_s, audio_note = None, None
    if os.path.isfile(audio_path):
        audio_s = mp3_duration_seconds(audio_path)
        if audio_s + 0.05 < dur_s:
            raise PhaseError("audio (%.2fs) shorter than narration JSON (%.2fs)" % (audio_s, dur_s))
        audio_note = "tail after last token: %.2fs" % (audio_s - dur_s)
    else:
        audio_note = "audio file not found (%s); duration unmeasured" % audio_path
    if max(dur_s, audio_s or 0) + cfg["tail_seconds"] > cfg["max_duration_s"]:
        raise PhaseError("duration exceeds %.0fs limit" % cfg["max_duration_s"])

    for s in sentences:
        s["start_frame"] = to_frame(s["start_ms"], cfg["fps"], cfg["start_frame"])
        s["end_frame"] = to_frame(s["end_ms"], cfg["fps"], cfg["start_frame"])
    for w in words:
        w["start_frame"] = to_frame(w["start_ms"], cfg["fps"], cfg["start_frame"])
        w["end_frame"] = to_frame(w["end_ms"], cfg["fps"], cfg["start_frame"])
        del w["tokens"], w["seg_from"]

    report = {
        "slug": a.slug, "source_json": os.path.relpath(json_path, root),
        "model": data.get("model", {}).get("type"), "language": data.get("result", {}).get("language"),
        "word_count": len(words), "sentence_count": len(sentences),
        "narration_end_s": dur_s, "audio_duration_s": audio_s, "audio_note": audio_note,
        "words_per_second": round(len(words) / dur_s, 2),
        "fps": cfg["fps"], "frame_end": frame_end,
        "video_duration_s": round((frame_end - cfg["start_frame"]) / float(cfg["fps"]), 3),
        "low_confidence_words": low, "zero_duration_words": zero,
        "decoder_restarts_ms": notes["decoder_restarts_ms"],
        "segment_start_mismatch": notes["segment_start_mismatch"],
    }
    os.makedirs(out_dir, exist_ok=True)
    out_words = os.path.join(out_dir, a.slug + "_words.json")
    with open(out_words, "w", encoding="utf-8") as f:
        json.dump({"words": words, "sentences": sentences,
                   "config": {k: cfg[k] for k in ("fps", "start_frame", "tail_seconds", "min_word_ms")}},
                  f, indent=2)
    with open(os.path.join(out_dir, a.slug + "_analysis.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("== Narration analysis: %s ==" % a.slug)
    for k in ("word_count", "sentence_count", "narration_end_s", "audio_duration_s", "audio_note",
              "words_per_second", "fps", "frame_end", "video_duration_s"):
        print("%-20s %s" % (k, report[k]))
    print("decoder restarts at ms:", report["decoder_restarts_ms"])
    print("segment/token start mismatches:", report["segment_start_mismatch"])
    print("zero-duration words:", [(z["word"], z["start_ms"]) for z in zero])
    print("low-confidence words (p < %.2f):" % cfg["low_confidence"])
    for item in low:
        print("   %-12s %6d ms  p=%.3f" % (item["word"], item["start_ms"], item["min_p"]))
    print("sentences (start-end s, frames, pause after):")
    for s in sentences:
        print("  %2d  %6.2f-%6.2f  f%4d-%4d  pause %4d ms  %s" % (
            s["index"] + 1, s["start_ms"] / 1000.0, s["end_ms"] / 1000.0,
            s["start_frame"], s["end_frame"], s["pause_after_ms"], s["text"]))
    print("wrote", out_words)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    try:
        main(args)
    except PhaseError as exc:
        print("PHASE0: FAIL: %s" % exc)
        sys.exit(1)
    except Exception as exc:  # unexpected: still fail loudly
        print("PHASE0: FAIL: unexpected %s: %s" % (type(exc).__name__, exc))
        sys.exit(1)
    print("PHASE0: PASS")