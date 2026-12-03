"""Quick checks for name cleaning and set planning. Run: python3 tests/test_core.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from setbuilder import library, planner  # noqa: E402


def test_null_chars_in_tags():
    assert library.clean_text("Bad Bunny\x00J Balvin\x00") == "Bad Bunny, J Balvin"
    assert "\x00" not in library.safe_filename("a\x00b - c")


def test_split_name():
    assert library.split_name("01. Bad Bunny - DtMF (Official Video) [Free Download]") == ("Bad Bunny", "DtMF")
    assert library.split_name("03_karol_g_-_tusa_320kbps") == ("karol g", "tusa")
    assert library.nice_case("el farsante (dj x remix)") == "El Farsante (DJ x Remix)"
    assert library.nice_case("NUEVAYoL") == "NUEVAYoL"
    assert library.looks_junky("Track 03") and library.looks_junky("audio_7741".replace("_", " "))


def test_is_remix():
    assert library.is_remix("Dákiti (HÄWK VIP Edit)")
    assert library.is_remix("La Falda (Kowski Edit)")
    assert not library.is_remix("Pa Lante (Extended Mix)")
    assert not library.is_remix("Conga (Clean Radio Edit)")
    assert not library.is_remix("A Tu Vera (feat. Ruben Hernandez Trumpet) (Original Mix)")


def test_key_cost():
    assert planner.key_cost("8A", "8A") == 0
    assert planner.key_cost("8A", "9A") < planner.key_cost("8A", "10A") < planner.key_cost("8A", "3B")
    assert planner.key_cost("12A", "1A") == planner.key_cost("1A", "12A")


def _tracks(n=40):
    keys = [f"{(i % 12) + 1}A" for i in range(n)]
    return [{"id": str(i), "bpm": 122 + (i % 9), "camelot": keys[i], "energy": (i % 9) / 4 - 1, "score": i % 5,
             "play": 210.0, "family": str(i), "known": i % 10, "short": False} for i in range(n)]


def test_build_set_duration_and_tempo():
    ids = planner.build_set(_tracks(), duration_min=30, bpm_start=122, bpm_end=129)
    by = {t["id"]: t for t in _tracks()}
    minutes = sum(by[i]["play"] for i in ids) / 60
    assert 28 <= minutes <= 33, minutes
    assert len(set(ids)) == len(ids)
    assert by[ids[0]]["bpm"] <= by[ids[-1]]["bpm"]


def test_extended_contains_everything_once():
    ts = _tracks()
    set_ids = planner.build_set(ts, duration_min=30)
    blocks = planner.build_extended(ts, set_ids)
    flat = [i for b in blocks for i in b["ids"]]
    assert sorted(flat) == sorted(t["id"] for t in ts)
    assert blocks[0]["ids"] == set_ids


def test_rekordbox_pdb_roundtrip():
    from setbuilder import rekordbox_usb as R
    tracks = [R.track_row({"id": i, "title": f"Titre {i} é", "path": f"/Contents/x/{i}.mp3", "filename": f"{i}.mp3",
                           "anlz": f"/PIONEER/USBANLZ/P000/{i:08X}/ANLZ0000.DAT", "date": "2026-11-02",
                           "comment": "", "artist_id": 1, "album_id": 1, "genre_id": 1, "key_id": 1, "tempo": 12600,
                           "duration": 240, "sample_rate": 44100, "bitrate": 320, "size": 1, "year": 0,
                           "file_type": 1}) for i in range(1, 120)]
    entries = [R.entry_row(k, k, 1) for k in range(1, 120)]
    db = R.build_pdb({R.TRACKS: tracks, R.PL_ENTRIES: entries, R.ARTISTS: [R.artist_row(1, "HUGEL")],
                      R.PL_TREE: [R.playlist_row(1, "Set")]})
    back = R.read_pdb(db)
    assert len(back[R.TRACKS]) == 119 and len(back[R.PL_ENTRIES]) == 119
    assert R.track_paths(back[R.TRACKS][5])[0] == "/Contents/x/6.mp3"
    assert R.dstring("Bad Bunny")[0] == (9 + 1) * 2 + 1 and R.dstring("Dákiti")[0] == 0x90


def test_beat_grid_keeps_first_beat_on_one():
    import struct
    from setbuilder import rekordbox_usb as R
    sec = R._beat_grid(120.0, 1.25, 10.0)      # 0.5 s beats, detected beat at 1.25 s
    beats = [struct.unpack_from(">HHI", sec, 24 + 8 * i) for i in range((len(sec) - 24) // 8)]
    first = next(b for b in beats if b[2] == 1250)
    assert first[0] == 1 and beats[0][2] == 250 and beats[0][1] == 12000


def test_librosa_backend():
    """Forces the librosa backend on a real file (skipped when none is available) and compares with Essentia."""
    import glob, importlib
    files = sorted(glob.glob("/Users/borettialexander/Music/Latine/Tracks/**/*.mp3", recursive=True))
    if not files:
        return
    from setbuilder import analysis
    analysis.FORCE_LIBROSA = True
    lib = analysis.analyze_file(files[0])
    analysis.FORCE_LIBROSA = False
    assert 100 <= lib["bpm"] <= 150 and lib["camelot"] in analysis.CAMELOT.values(), lib
    try:
        import essentia  # noqa: F401
        ess = analysis.analyze_file(files[0])
        print("  essentia:", ess["bpm"], ess["camelot"], round(ess["key_strength"], 2), "| librosa:", lib["bpm"], lib["camelot"],
              round(lib["key_strength"], 2), "|", Path(files[0]).name)
    except ImportError:
        print("  librosa:", lib["bpm"], lib["camelot"])


def test_analysis_on_generated_track():
    """Decode + analyse a generated 124 BPM bass line with both backends (runs anywhere ffmpeg exists)."""
    import shutil, subprocess, tempfile
    from setbuilder import analysis
    if not shutil.which("ffmpeg"):
        return
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "beat.wav"
        expr = "0.7*sin(2*PI*110*t)*exp(-12*mod(t,60/124))+0.2*sin(2*PI*220*t)*exp(-12*mod(t,60/124))"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':d=40:s=44100",
                        str(f)], check=True)
        for force in (False, True):
            analysis.FORCE_LIBROSA = force
            try:
                r = analysis.analyze_file(f)
            finally:
                analysis.FORCE_LIBROSA = False
            assert 120 <= r["bpm"] <= 128, (force, r["bpm"])
            assert r["camelot"] in analysis.CAMELOT.values() and r["duration"] > 39


def test_discover_pure():
    from setbuilder import discover as d
    assert d.guess_kind("Bad Bunny - Una Velita (Jesus Fernandez Remix)") == "remix"
    assert d.guess_kind("Rompe (Juos Bootleg)") == "bootleg"
    assert d.guess_kind("Song (Kowski Edit)") == "edit" and d.guess_kind("Song (Radio Edit)") == "original"
    assert d.guess_kind("Song (Dj X Flip)") == "flip" and d.guess_kind("Song (X VIP)") == "edit"
    assert d.guess_kind("Latin House Mix 2026 live set") == "mix" and d.guess_kind("Song", 2000) == "mix"
    hot, cold = d.trend_score(50000, 3000, 200, 20), d.trend_score(500, 5, 0, 900)
    assert 0 <= cold < hot <= 100 and d.trend_score(0, 0, 0, None) >= 0
    assert d.trend_score(5000, 300, 20, 30) > d.trend_score(5000, 300, 20, 600)
    assert d.is_rising(10000, 10) and not d.is_rising(100, 400)
    seeds = [{"title": "Dákiti", "url": "https://soundcloud.com/a/seed"}]
    known = {(library.core_title("Tusa"), d.version_of("Tusa (Foo Edit)"))}
    mk = lambda **k: {"url": "https://soundcloud.com/x/y", "title": "Artist - Song (Z Remix)", "duration": 200} | k
    assert d.keep_candidate(mk(), seeds, known, set())
    assert not d.keep_candidate(mk(duration=60), seeds, known, set())
    assert not d.keep_candidate(mk(duration=2400), seeds, known, set())
    assert not d.keep_candidate(mk(title="Song (Z Remix) preview"), seeds, known, set())
    assert not d.keep_candidate(mk(), seeds, known, {"https://soundcloud.com/x/y"})
    assert not d.keep_candidate(mk(url="https://soundcloud.com/a/seed?si=1"), seeds, known, set())
    assert not d.keep_candidate(mk(title="Karol G - Tusa (Foo Edit)"), seeds, known, set())
    assert d.keep_candidate(mk(title="Karol G - Tusa (Bar Edit)"), seeds, known, set())
    assert len(d.dedupe([mk(), mk(url="https://soundcloud.com/x/y2")])) == 1
    c = {"kind": "edit", "unofficial": True, "free_download": True, "plays": 9000, "age_days": 10}
    assert d.make_badges(c) == ["Remix non officiel", "Edit", "Téléchargement gratuit", "En hausse", "Récent"]

def test_discover_filters_and_mashup():
    from setbuilder import discover as d
    assert d.guess_kind("A - B (X Mashup)") == "mashup" and d.guess_kind("A - B (X Remix)") == "remix"
    c = lambda **k: {"kind": "remix", "age_days": 10, "orig_year": 2005, "orig_pop": "hit"} | k
    cs = [c(), c(orig_year=1995), c(orig_year=0, orig_pop=None), c(kind="mashup", age_days=400), c(orig_pop="niche")]
    assert len(d.apply_filters(cs, {}, True)[0]) == 5
    assert len(d.apply_filters(cs, {"era": "2000s"}, True)[0]) == 3
    assert d.apply_filters(cs, {"era": "2000s", "original": "hits"}, True)[0] == [cs[0], cs[3]]
    assert d.apply_filters(cs, {"original": "niche"}, True)[0] == [cs[4]]
    assert len(d.apply_filters(cs, {"uploaded": 30}, True)[0]) == 4
    assert len(d.apply_filters(cs, {"kinds": ["mashup"]}, True)[0]) == 1
    assert len(d.apply_filters([c(orig_year=2025)], {"era": "recent"}, True, 2026)[0]) == 1
    out, skipped = d.apply_filters(cs, {"era": "2000s", "original": "hits"}, False)
    assert len(out) == 5 and skipped == ["era", "original"]
    assert "2000s remix" in d.det_queries([{"title": "Tusa", "artist": "Karol G"}], {"era": "2000s"})


def test_deezer_official_and_cache():
    import tempfile, time
    from setbuilder import discover as d, deezer
    deezer.CACHE_FILE = Path(tempfile.mkdtemp()) / "official-cache.json"
    deezer._cache = None
    it = lambda title, art: {"title": title, "artist": {"name": art}}
    items = [it("Tusa (Foo Remix)", "Karol G"), it("Tusa", "Karol G")]
    ok = lambda a, t, rows=items: deezer.official(a, t, search=lambda q: rows)
    assert ok("Karol G", "Tusa (Foo Remix)") is True
    assert ok("Karol G", "Tusa (Bar Remix)") is False   # another remix is not the same version
    assert ok("Karol G", "Tusa") is True
    assert ok("Karol G", "Tusa (Foo Remix)", [it("Tusa - Foo Remix", "Someone Else")]) is False
    assert ok("Karol G", "Tusa (Foo Remix)", []) is False
    assert deezer.official("Karol G", "Tusa", search=lambda q: None) is None
    # request shape + error handling
    class R:
        def __init__(self, code, js): self.status_code, self.js = code, js
        def json(self): return self.js
    class C:
        def __init__(self, r): self.r, self.params = r, []
        def get(self, url, params): self.params.append(params); return self.r
    c = C(R(200, {"data": items}))
    assert deezer.official("Karol G", "Tusa (Foo Remix)", c) is True and c.params[0]["q"] == "Karol G Tusa"
    for bad in (R(429, {}), R(200, {"error": {"code": 4, "message": "Quota limit exceeded"}})):
        try:
            deezer.official("a", "b", C(bad)); assert False
        except deezer.Quota:
            pass
    assert deezer.official("a", "b", C(R(200, {"error": {"code": 800}}))) is None
    # cache
    deezer.cache_get("a", "b")
    deezer.cache_put("A", "b", True)
    deezer.cache_save()
    deezer._cache = None
    assert deezer.cache_get("a", "B") is True and deezer.cache_get("a", "c") is None
    deezer._cache["a|old"] = [True, 0]
    assert deezer.cache_get("a", "old") is None
    # quota: one short back-off, then the rest stays unknown
    seen = []
    def limited(q):
        seen.append(q)
        raise deezer.Quota()
    cands = [{"title": f"X - Song{i} (Z Remix)", "uploader": "x", "on_spotify": False} for i in range(40)]
    t0 = time.time()
    assert d.official_check(cands, budget=5, search=limited) == 0
    assert len(seen) <= 10 and not any(c["on_spotify"] for c in cands) and time.time() - t0 < 3
    # answers set both keys
    cands = [{"title": "X - Song1 (Z Remix)", "uploader": "x"}, {"title": "X - Song2 (Z Remix)", "uploader": "x"}]
    rows = lambda q: [it("Song1 (Z Remix)", "X")] if "Song1" in q else []
    assert d.official_check(cands, budget=5, search=rows) == 2
    assert cands[0]["official"] is True and cands[0]["on_spotify"] is True and cands[1]["official"] is False
    # split: official remixes go to their own list, filtered candidates only, both sorted by score
    pool = [{"title": f"X - Song{i} (Z Remix)", "uploader": "x", "score": 100 - i} for i in range(6)]
    got = {"Song1", "Song3", "Song4"}
    d.official_check(pool, budget=5, search=lambda q: [it(f"{n} (Z Remix)", "X") for n in got if n in q])
    main, off = d.split_official(pool, 2, True, True)
    assert [c["score"] for c in main] == [100, 98] and [c["score"] for c in off] == [99, 97]
    assert all(c["official"] for c in off) and not any(c["official"] for c in main)
    main, off = d.split_official(pool, 10, True, False)
    assert len(main) == 3 and off == []
    main, off = d.split_official(pool, 10, False, False)
    assert len(main) == 6 and main[-1]["official"] and off == []


def test_discover_budget_many_seeds():
    from setbuilder import discover as d, ai
    seeds = [{"title": f"Song{i}", "artist": f"Artist{i}", "genre": "house"} for i in range(10)]
    qs = d.det_queries(seeds, {"era": "2000s"})
    assert len(qs) <= d.MAX_DET and {f"song{i} remix" for i in range(10)} <= set(qs)   # every seed represented
    assert len(d.det_queries(seeds[:1])) == 9 and d.spread(list(range(10)), 6) == [0, 2, 4, 5, 7, 9] and d.spread([1, 2], 6) == [1, 2]
    calls = []
    def fake(url, flat=True):
        calls.append(url)
        if "soundcloud.com/" in url and "/recommended" not in url:
            n = url.rsplit("/", 1)[1]
            return [{"webpage_url": url, "title": f"A{n} - T{n}", "uploader": f"A{n}", "duration": 200}]
        return []
    old = (d._entries, ai.discover_queries)
    d._entries, ai.discover_queries = fake, lambda *a, **k: [f"ai query {i}" for i in range(15)]
    try:
        d.discover([{"url": f"https://soundcloud.com/a/s{i}"} for i in range(10)], use_ai=True, search=lambda q: [])
    finally:
        d._entries, ai.discover_queries = old
    assert sum(c.startswith("scsearch20:") for c in calls) <= d.MAX_QUERIES
    assert sum(c.endswith("/recommended") for c in calls) <= d.MAX_RELATED


def test_alternatives_filtering():
    from setbuilder import discover as d, deezer
    def e(u, t, dur):
        return {"webpage_url": f"https://soundcloud.com/x/{u}", "title": t, "uploader": "up", "duration": dur}
    fake = lambda q: [e("a", "Bad Bunny - Tusa (Remix)", 200), e("b", "Bad Bunny - Tusa", 60), e("c", "Other - Song", 200),
                      e("d", "Bad Bunny - Tusa", 900), {"webpage_url": "https://x.com/y", "title": "Tusa", "duration": 200}]
    r = d.alternatives("Bad Bunny", "Tusa", entries=fake)
    assert [c["url"].rsplit("/", 1)[1] for c in r] == ["a"] and r[0]["artist"] == "Bad Bunny"
    item = {"title": "Tusa", "artist": {"name": "Bad Bunny"}, "link": "https://deezer.com/t/1"}
    assert deezer.find("Bad Bunny", "Tusa", search=lambda q: [item])["url"] == "https://deezer.com/t/1"
    assert deezer.find("Bad Bunny", "Tusa", search=lambda q: []) is None


def test_gain_for():
    from setbuilder import fix
    assert fix.gain_for(-14, -6, -9) == 5.0
    assert fix.gain_for(-14, -2, -9) == 1.0          # true peak cap: -2 + 1 = -1 dBTP
    assert fix.gain_for(-9.2, -3, -9) == 0           # under 0.5 dB: leave the file alone
    assert fix.gain_for(-6, -0.5, -9) == -3.0        # lowering is never capped


def _tone(path, db, ext_args=(), dur=3):
    import subprocess
    from setbuilder.config import which
    subprocess.run([which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:d={dur}",
                    "-af", f"volume={db}dB", *ext_args, str(path)], check=True)


def test_normalize_and_repair(tmp_path=None):
    import tempfile
    from setbuilder import fix, quality
    d = Path(tmp_path or tempfile.mkdtemp())
    wav, bk = d / "a.wav", d / "Originaux"
    _tone(wav, -30, ["-c:a", "pcm_s24le"])
    r = fix.normalize(wav, -20, bk)
    assert abs(fix.measure(wav)["lufs"] + 20) <= 1 and r["gain"] > 5
    assert (bk / "a.wav").exists() and quality._probe(wav)["audio"]["codec_name"] == "pcm_s24le"
    # mp3 content under a .wav name: remux gives it the right extension, the original is kept
    mp3 = d / "b.mp3"
    _tone(mp3, -10, ["-c:a", "libmp3lame", "-b:a", "320k"])
    bad = d / "b2.wav"
    mp3.rename(bad)
    out = fix.repair(bad, bk)
    assert out["method"] == "remux" and out["path"].endswith("b2.mp3") and (bk / "b2.wav").exists()
    assert not any("extension" in t for _, t in out["after"])


def test_fold_bpm():
    from setbuilder.analysis import fold_bpm
    assert fold_bpm(86.96) == 174 and fold_bpm(172.27) == 172.27 and fold_bpm(64.0) == 128
    assert fold_bpm(95.0) == 95 and fold_bpm(128.04) == 128 and fold_bpm(256.1) == 128 and fold_bpm(140) == 140


def test_auto_params():
    n = [0]
    def mk(bpm, key, **kw):
        n[0] += 1
        return {"id": f"t{n[0]}", "bpm": bpm, "camelot": key, "play": 300, "analysed": True, **kw}
    dnb = [mk(170 + i % 5, ["8A", "9A", "8B", "7A"][i % 4]) for i in range(16)]
    house = [mk(128, "8A"), mk(128, "9A")]
    iso, forced = mk(172, "3B"), mk(128, "11A", forced=True)
    short = mk(172, "8A", short=True)
    r = planner.auto_params(dnb + house + [iso, forced, short])
    sk = r["skip"]
    assert all(h["id"] in sk and "tempo" in sk[h["id"]] for h in house)
    assert "clé isolée" in sk[iso["id"]] and forced["id"] not in sk and "court" in sk[short["id"]]
    p = r["params"]
    assert 170 <= p["bpm_start"] <= p["bpm_end"] <= 174 and p["duration"] >= 20 and r["summary"]["kept"] == 17


def test_transition_info():
    from setbuilder.planner import transition_info
    mk = lambda i, k, b: {"id": i, "title": i, "camelot": k, "bpm": b, "analysed": True}
    c = transition_info(mk("a", "8A", 124), mk("b", "3B", 124), [mk("x", "8A", 124)])
    assert c["level"] == "clash" and c["key_shift"] is not None and any("crans" in w for w in c["why"])
    o = transition_info(mk("a", "8A", 124), mk("b", "9A", 125), [])
    assert o["level"] == "ok" and o["key_shift"] is None and o["tips"]


def test_rekordbox_xml_multi():
    import tempfile, types, xml.etree.ElementTree as ET
    from pathlib import Path
    from setbuilder.export import rekordbox_xml_multi
    d = Path(tempfile.mkdtemp()); entries = []
    for name in ("A", "B"):
        (d / name).mkdir(); (d / name / "x.mp3").write_bytes(b"0")
        p = types.SimpleNamespace(root=d / name, data={"name": name})
        entries.append((p, [{"id": "t1", "file": "x.mp3", "title": "x", "artist": ""}], [("01 - SET", ["t1"])]))
    rekordbox_xml_multi(entries, d / "c.xml")
    x = ET.parse(d / "c.xml").getroot()
    assert [t.get("TrackID") for t in x.iter("TRACK") if t.get("TrackID")] == ["1", "2"]
    assert [[k.get("Key") for k in f.iter("TRACK")] for f in x.find("PLAYLISTS/NODE")] == [["1"], ["2"]]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
