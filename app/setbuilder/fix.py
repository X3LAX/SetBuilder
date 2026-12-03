"""Per-track fixes: repair a damaged file, or even out its volume (linear gain only, dynamics untouched).

Every fix writes a temp file next to the original, then moves the original to a backup folder and puts the
new file in its place: the original is never lost, even if something fails half-way.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import quality
from .config import which

CEILING = -1.0   # dBTP


def _ffmpeg(*args):
    r = subprocess.run([which("ffmpeg") or "ffmpeg", "-hide_banner", "-nostats", "-y", *map(str, args)],
                       capture_output=True, text=True, timeout=1800)
    return r


def measure(path):
    """{"lufs": integrated loudness, "tp": true peak dBTP} (loudnorm first pass, nothing is written)."""
    r = _ffmpeg("-i", path, "-map", "0:a:0", "-af", "loudnorm=print_format=json", "-f", "null", "-")
    m = re.findall(r"\{[^{}]*\}", r.stderr)
    if r.returncode != 0 or not m:
        raise RuntimeError("mesure impossible")
    d = json.loads(m[-1])
    return {"lufs": float(d["input_i"]), "tp": float(d["input_tp"])}


def gain_for(lufs, tp, target, ceiling=CEILING):
    """dB to add to reach `target` LUFS without the true peak going above `ceiling`; 0 if under 0.5 dB."""
    gain = min(target - lufs, ceiling - tp)
    return 0.0 if abs(gain) < 0.5 else round(gain, 2)


def _codec_args(probe):
    """Encoder settings that keep the codec family (lossless stays lossless at the same bit depth)."""
    a = probe["audio"]
    codec = a["codec_name"]
    bits = int(a.get("bits_per_raw_sample") or 0) or (24 if "24" in codec else 16)
    if codec in ("flac", "alac"):
        fmt = ("s16" if bits <= 16 else "s32") + ("p" if codec == "alac" else "")
        return ["-c:a", codec, "-sample_fmt", fmt, "-bits_per_raw_sample", str(bits)]
    if codec in quality.LOSSLESS:
        return ["-c:a", codec]
    return ["-c:a", "libmp3lame" if codec == "mp3" else "aac", "-b:a", "320k"]


def _ext_for(codec, current):
    """Extension matching the real codec (the current one when it already matches)."""
    if codec in quality.EXT_CODECS.get(current, ()):
        return current
    if codec == "mp3": return ".mp3"
    if codec == "flac": return ".flac"
    if codec in ("aac", "alac"): return ".m4a"
    if codec.startswith("pcm") and codec.endswith("be"): return ".aiff"
    if codec.startswith("pcm"): return ".wav"
    return current


def _tmp_for(path, ext):
    return path.with_name(f".{path.stem}.fixtmp{ext}")


def _swap(path, new, final, backup_dir):
    """Original -> backup_dir, new -> final. Rolls back if the second move fails."""
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest, n = backup_dir / path.name, 1
    while dest.exists():
        dest = backup_dir / f"{path.stem}.{n}{path.suffix}"; n += 1
    shutil.move(str(path), dest)
    try:
        os.replace(new, final)
    except Exception:
        shutil.move(str(dest), path)
        raise


def _convert(src, dst, pre, mid):
    """ffmpeg [pre] -i src -map audio+cover -map_metadata 0 [mid] dst; raises on failure."""
    r = _ffmpeg(*pre, "-i", src, "-map", "0:a:0", "-map", "0:v?", "-c:v", "copy", "-map_metadata", "0", *mid, dst)
    if r.returncode != 0:
        Path(dst).unlink(missing_ok=True)
        raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "ffmpeg a échoué")


def normalize(path, target, backup_dir, m=None):
    """Apply a linear gain to reach `target` LUFS. Returns {"path", "gain", "lufs"}; gain 0 = untouched."""
    path = Path(path)
    m = m or measure(path)
    gain = gain_for(m["lufs"], m["tp"], target)
    if not gain:
        return {"path": str(path), "gain": 0.0, "lufs": m["lufs"]}
    probe = quality._probe(path)
    tmp = _tmp_for(path, path.suffix)
    try:
        _convert(path, tmp, [], ["-af", f"volume={gain}dB", *_codec_args(probe)])
        _swap(path, tmp, path, backup_dir)
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": str(path), "gain": gain, "lufs": round(m["lufs"] + gain, 1)}


def _rank(r):
    return ({"ok": 0, "warn": 1, "bad": 2}[r["status"]], len(r["issues"]))


def repair(path, backup_dir):
    """Remux (lossless), then re-encode if decode errors remain. Only swaps in a strictly better file."""
    path = Path(path)
    before = quality.check_file(path)
    out = {"path": str(path), "method": "none", "before": before["issues"], "after": before["issues"],
           "status": before["status"]}
    probe = quality._probe(path)
    if before["status"] == "ok" or not probe or "impossible à décoder" in str(before["issues"]):
        return out
    codec = probe["audio"]["codec_name"]
    final = path.with_suffix(_ext_for(codec, path.suffix.lower()))
    best, best_r, method = None, before, "none"
    for step, pre, mid in (("remux", [], ["-c", "copy"]),
                           ("reencode", ["-err_detect", "ignore_err"], _codec_args(probe))):
        if step == "reencode" and not any("décodage" in t for _, t in best_r["issues"]):
            break
        tmp = _tmp_for(path, final.suffix)
        try:
            _convert(path, tmp, pre, mid)
        except RuntimeError:
            continue
        r = quality.check_file(tmp)
        if _rank(r) < _rank(best_r):
            if best:
                best.unlink(missing_ok=True)
            best, best_r, method = tmp, r, step
        else:
            tmp.unlink(missing_ok=True)
    if best:
        try:
            _swap(path, best, final, backup_dir)
        finally:
            best.unlink(missing_ok=True)
        out.update(path=str(final), method=method, after=quality.check_file(final)["issues"])
        out["status"] = "bad" if any(l == "bad" for l, _ in out["after"]) else "warn" if out["after"] else "ok"
    return out
