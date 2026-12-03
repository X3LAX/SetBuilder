"""Set building: pick and order tracks for a target duration, rising tempo/energy, harmonic mixing."""
import numpy as np

# ------------------------------------------------------------ Camelot

KEYS = [f"{n}{l}" for n in range(1, 13) for l in "AB"]
KIDX = {k: i for i, k in enumerate(KEYS)}


def key_cost(a, b):
    if a not in KIDX or b not in KIDX:
        return 3.0
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    dn = (nb - na) % 12
    if na == nb and la == lb: return 0.0
    if la == lb and dn in (1, 11): return 0.6       # +-1 on the wheel
    if na == nb: return 0.8                         # relative major/minor
    if la == lb and dn == 2: return 2.0             # energy boost
    if la != lb and dn in (1, 11): return 2.8       # diagonal
    if la == lb and dn == 7: return 3.5
    return 9.0


KC = np.array([[key_cost(a, b) for b in KEYS + ["?"]] for a in KEYS + ["?"]])


def transition_level(a, b):
    """'ok' / 'moyen' / 'clash' for the UI."""
    k = key_cost(a["camelot"], b["camelot"])
    db = b["bpm"] - a["bpm"]
    if k >= 9 or db < -2.5 or db > 4:
        return "clash"
    if k >= 2 or db < -0.6 or db > 2.1:
        return "moyen"
    return "ok"


def _fr(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def _shift_key(k, s):
    n = (int(k[:-1]) - 1 + 7 * s) % 12 + 1
    return f"{n}{k[-1]}"


def transition_info(a, b, pool=()):
    """Explain a transition: level, why, tips, Key Shift on B and bridge tracks from `pool`."""
    level = transition_level(a, b)
    ka, kb, why, tips = a["camelot"], b["camelot"], [], []
    kc = key_cost(ka, kb)
    known = ka in KIDX and kb in KIDX
    shift = None
    if not known:
        why.append("Tonalité inconnue pour l'un des deux morceaux : impossible de juger l'harmonie.")
    else:
        dn = (int(kb[:-1]) - int(ka[:-1])) % 12
        same_l = ka[-1] == kb[-1]
        if kc == 0: why.append(f"Même tonalité ({ka}) : fondu parfait.")
        elif same_l and dn in (1, 11): why.append(f"{ka} → {kb} : voisines sur la roue ({'+' if dn == 1 else '-'}1), mélange fluide.")
        elif dn == 0: why.append(f"{ka} → {kb} : relatif majeur/mineur, très compatible.")
        elif same_l and dn == 2: why.append(f"{ka} → {kb} : +2 sur la roue, boost d'énergie.")
        elif dn in (1, 11): why.append(f"{ka} → {kb} : diagonale, acceptable si les mélodies restent discrètes.")
        elif same_l and dn == 7: why.append(f"{ka} → {kb} : +7 sur la roue, accord tendu mais jouable.")
        else:
            d = min(dn, 12 - dn) + (0 if same_l else 1)
            why.append(f"Clés éloignées sur la roue ({ka} → {kb}, {d} crans).")
        if kc >= 2:
            for s in sorted((-2, -1, 1, 2), key=lambda v: (abs(v), -v)):
                if key_cost(ka, _shift_key(kb, s)) <= 0.8:
                    shift = s
                    tips.append(f"Key Shift de {s:+d} sur « {b['title']} » → {_shift_key(kb, s)}, compatible.")
                    break
            if kc >= 9:
                tips += ["Mixe sur les drums / l'intro sans mélodie, et coupe les médiums et les basses du morceau sortant.",
                         "Fais une transition courte, ou un echo-out / cut à la fin d'une phrase."]
            else:
                tips.append("Garde le mélange court et baisse les médiums du morceau sortant pour éviter que les mélodies se frottent.")
    db = b["bpm"] - a["bpm"]
    pct = -db / b["bpm"] * 100 if b["bpm"] else 0
    ratio = max(a["bpm"], b["bpm"]) / max(1e-9, min(a["bpm"], b["bpm"]))
    if abs(pct) > 8:
        t = f"{db:+.1f} BPM".replace(".", ",") + " : un mix en pitch n'est pas réaliste."
        if abs(ratio - 2) < 0.15:
            lo, hi = sorted((a["bpm"], b["bpm"]))
            t += f" Mais {_fr(hi, 0)} ≈ 2 × {_fr(lo, 0)} : tu peux enchaîner en half-time."
        why.append(t)
        tips.append("Enchaîne par une coupure, un break ou un effet (echo, reverb) plutôt qu'un fondu.")
    else:
        why.append(f"{db:+.1f} BPM".replace(".", ",") + (f" : il faut pitcher de {pct:+.1f} %".replace(".", ",") + " sur le morceau entrant." if abs(db) >= 0.05 else " : tempos identiques."))
        if db < -0.6:
            tips.append("Baisse de tempo : fais-la pendant un break, ou baisse le pitch progressivement sur la fin du morceau précédent.")
        if db > 2.1:
            tips.append("Montée de tempo importante : mix rapide ou cut sur le temps 1 d'une phrase.")
    if level == "ok":
        tips.append("Pourquoi ça marche : tonalités compatibles et tempos proches, tu peux faire un long fondu sur 16 à 32 temps.")
    bridges = []
    ids = {a.get("id"), b.get("id")}
    lo, hi = min(a["bpm"], b["bpm"]) - 1, max(a["bpm"], b["bpm"]) + 2
    for x in pool:
        if x.get("id") in ids or x.get("excluded") or not x.get("analysed", True) or not lo <= x["bpm"] <= hi:
            continue
        k1, k2 = key_cost(ka, x["camelot"]), key_cost(x["camelot"], kb)
        if k1 <= 2 and k2 <= 2:
            bridges.append((k1 + k2 + abs(x["bpm"] - a["bpm"]) / 4 + abs(x["bpm"] - b["bpm"]) / 4, x["id"]))
    return {"level": level, "why": why, "tips": tips, "key_shift": shift, "bridges": [i for _, i in sorted(bridges)[:3]]}


STRICTNESS = {"stricte": 3.5, "normale": 2.2, "souple": 1.0}


# ------------------------------------------------------------ curves

def bpm_curve(start, end, shape):
    d = end - start
    if shape == "plateau":
        pts = [(0, start), (0.25, start + 0.5 * d), (0.85, start + 0.8 * d), (1, end)]
    elif shape == "lineaire":
        pts = [(0, start), (1, end)]
    else:  # progressive: soft warm-up, steady climb, peak at the end
        pts = [(0, start), (0.2, start + 0.25 * d), (0.45, start + 0.55 * d), (0.72, start + 0.75 * d), (1, end)]
    xs, ys = zip(*pts)
    return lambda f: float(np.interp(f, xs, ys))


def energy_curve(f):
    return float(np.interp(f, [0, 0.17, 0.5, 0.83, 1], [-1.0, -0.4, 0.2, 0.7, 0.9]))


# ------------------------------------------------------------ data prep

class Pool:
    def __init__(self, tracks):
        self.t = tracks
        self.ids = [t["id"] for t in tracks]
        self.pos = {t["id"]: i for i, t in enumerate(tracks)}
        self.bpm = np.array([t["bpm"] for t in tracks], dtype=float)
        self.energy = np.array([t["energy"] for t in tracks], dtype=float)
        self.score = np.array([t["score"] for t in tracks], dtype=float)
        self.play = np.array([t["play"] for t in tracks], dtype=float) / 60.0
        self.key = np.array([KIDX.get(t["camelot"], 24) for t in tracks])
        fams = {}
        self.fam = np.array([fams.setdefault(t["family"], len(fams)) for t in tracks])
        self.nfam = len(fams)


def play_minutes(duration_s):
    """Time a track is heard alone in a mix: its length minus the blend with the next one."""
    return duration_s - min(60.0, max(25.0, 0.15 * duration_s))


# ------------------------------------------------------------ set generation

def build_set(tracks, duration_min=90, bpm_start=122, bpm_end=129, shape="progressive", strictness="normale",
              prefix=(), beam=2500):
    """Beam search over candidate sequences. `prefix` ids are kept as the fixed start of the set."""
    pool = Pool([t for t in tracks if not t.get("excluded")])
    n = len(pool.ids)
    if n == 0:
        return []
    kw = STRICTNESS.get(strictness, 2.2)
    tb = bpm_curve(bpm_start, bpm_end, shape)
    # make the beam narrower on big libraries so generation stays a few seconds
    beam = int(max(300, min(beam, 1_500_000 / max(1, n * max(8, duration_min / 3.5)))))

    used0 = np.zeros(n, bool)
    fam0 = np.zeros(pool.nfam, bool)
    m0 = cost0 = 0.0
    last0 = -1
    seq0 = []
    for tid in prefix:
        if tid in pool.pos:
            i = pool.pos[tid]
            used0[i] = True; fam0[pool.fam[i]] = True
            m0 += pool.play[i]; seq0.append(i); last0 = i
    forced = np.array([bool(t.get("forced")) for t in pool.t])

    beams = [(cost0, seq0, used0, fam0, m0, last0)]
    done = []
    lo, hi = duration_min - 1.5, duration_min + 3
    if m0 >= lo:
        return [pool.ids[i] for i in seq0]
    while beams:
        cand = []
        for bi, (c, seq, used, fam, m, last) in enumerate(beams):
            f = min(1.0, m / duration_min)
            cost = 1.5 * np.abs(pool.bpm - tb(f)) + 0.8 * np.abs(pool.energy - energy_curve(f)) - pool.score
            if last >= 0:
                cost = cost + kw * KC[pool.key[last], pool.key]
                db = pool.bpm - pool.bpm[last]
                cost = cost + np.where(db < -0.6, 6 + 4 * np.abs(db), 0) + np.where(db > 2.1, 3 * (db - 2), 0)
            elif not seq:
                cost = cost + np.where(pool.energy > -0.2, 4.0, 0.0)   # open soft
            # forced tracks: pull them in before the set fills up
            cost = cost - np.where(forced, 25.0, 0.0)
            cost = np.where(used | fam[pool.fam], np.inf, cost)
            k = min(len(cost), 60)
            best = np.argpartition(cost, k - 1)[:k]
            for i in best:
                if np.isfinite(cost[i]):
                    cand.append((c + float(cost[i]), bi, int(i)))
        if not cand:
            break
        cand.sort(key=lambda x: x[0])
        nxt = []
        for c, bi, i in cand:
            _, seq, used, fam, m, _ = beams[bi]
            nm = m + pool.play[i]
            if nm >= lo:
                if nm <= hi:
                    done.append((c, seq + [i]))
                continue
            if len(nxt) < beam:
                u = used.copy(); u[i] = True
                fm = fam.copy(); fm[pool.fam[i]] = True
                nxt.append((c, seq + [i], u, fm, nm, i))
        beams = nxt
        if len(done) > beam * 4:
            break
    if not done:  # library shorter than the target: take the longest path found
        return [pool.ids[i] for i in (beams[0][1] if beams else seq0)]
    return [pool.ids[i] for i in min(done, key=lambda x: x[0])[1]]


# ------------------------------------------------------------ automatic set

def auto_params(tracks, known_min=4):
    """Pick set parameters from the tracks themselves and list what to leave out, with a French reason each."""
    skip = {}
    cand = []
    for t in tracks:
        if not t.get("analysed", True) or t.get("excluded"):
            continue
        why = ("extrait trop court" if t.get("short") else "doublon d'un autre morceau" if t.get("duplicate_in_set")
               else "fichier abîmé" if t.get("health") == "bad" else None)
        if why and not t.get("forced"):
            skip[t["id"]] = why
        else:
            cand.append(t)
    if not cand:
        return {"params": {}, "skip": skip, "summary": {"kept": 0, "skipped": len(skip), "bpm": [0, 0], "duration": 0}}
    # tempo group: the [lo, lo*1.08] window (at least 6 BPM wide) holding the most playing time
    best = max(((sum(u["play"] for u in cand if t["bpm"] <= u["bpm"] <= max(t["bpm"] * 1.08, t["bpm"] + 6)), t["bpm"])
                for t in cand), key=lambda x: (x[0], -x[1]))[1]
    lo, hi = best, max(best * 1.08, best + 6)
    kept = []
    for t in cand:
        if lo <= t["bpm"] <= hi or t.get("forced"):
            kept.append(t)
        else:
            skip[t["id"]] = f"tempo hors du groupe ({t['bpm']:.0f} BPM, le set est à {lo:.0f}–{hi:.0f})"
    # key isolates (unknown keys are left alone)
    ok = [t for t in kept if t.get("forced") or t["camelot"] not in KIDX
          or any(u is not t and key_cost(t["camelot"], u["camelot"]) <= 2.0 for u in kept)]
    for t in kept:
        if t not in ok:
            skip[t["id"]] = f"clé isolée ({t['camelot']}), rien de compatible"
    kept = ok
    b = sorted(t["bpm"] for t in kept)
    r = lambda x: round(x * 2) / 2
    start, end = r(float(np.percentile(b, 10))), r(float(np.percentile(b, 90)))
    mins = sum(t["play"] for t in kept) / 60
    dur = max(20, int(mins // 5) * 5)
    return {"params": {"duration": dur, "bpm_start": start, "bpm_end": end,
                       "shape": "plateau" if end - start < 2 else "progressive", "strictness": "normale",
                       "known_min": known_min},
            "skip": skip, "summary": {"kept": len(kept), "skipped": len(skip), "bpm": [b[0], b[-1]], "duration": dur}}


# ------------------------------------------------------------ ordering every track (extended set)

def order_all(tracks, after=None, beam=1200):
    """Order every given track as one harmonic, rising wave (no track dropped)."""
    if not tracks:
        return []
    pool = Pool(tracks)
    n = len(pool.ids)
    beam = int(max(150, min(beam, 400_000 / max(1, n * n / 4))))
    prev_key = KIDX.get(after["camelot"], 24) if after else 24
    beams = [(0.0, [], np.zeros(n, bool), -1)]
    for _ in range(n):
        cand = []
        for bi, (c, seq, used, last) in enumerate(beams):
            floor = pool.bpm[~used].min()
            if last < 0:
                cost = 2.2 * KC[prev_key, pool.key] + 0.8 * (pool.bpm - floor)   # each wave restarts low
            else:
                db = pool.bpm - pool.bpm[last]
                cost = (2.2 * KC[pool.key[last], pool.key] + np.where(db < -0.6, 25 + 10 * np.abs(db), 0)
                        + np.where(db > 2.1, 3 * (db - 2), 0))
            cost = cost + 1.5 * np.maximum(0, pool.bpm - floor - 1.5)  # don't leave slow tracks behind
            cost = np.where(used, np.inf, cost)
            k = min(n, 30)
            for i in np.argpartition(cost, k - 1)[:k]:
                if np.isfinite(cost[i]):
                    cand.append((c + float(cost[i]), bi, int(i)))
        cand.sort(key=lambda x: x[0])
        nxt = []
        for c, bi, i in cand[:beam]:
            _, seq, used, _ = beams[bi]
            u = used.copy(); u[i] = True
            nxt.append((c, seq + [i], u, i))
        beams = nxt
    return [pool.ids[i] for i in beams[0][1]]


def build_extended(tracks, set_ids, known_min=4, wave_min=90):
    """Set first, then remaining well-known tracks, then the rest in rising waves, then tracks to avoid."""
    by = {t["id"]: t for t in tracks}
    rest = [t for t in tracks if t["id"] not in set(set_ids)]
    avoid = [t for t in rest if t.get("excluded") or t.get("short") or t.get("duplicate_in_set")
             or t.get("health") == "bad"]
    rest = [t for t in rest if t not in avoid]
    known = [t for t in rest if t["known"] >= known_min]
    others = sorted([t for t in rest if t["known"] < known_min], key=lambda t: t["bpm"])
    blocks = [{"name": "Set", "ids": list(set_ids)}]
    last = by[set_ids[-1]] if set_ids else None
    if known:
        ids = order_all(known, last)
        blocks.append({"name": "Suite – titres connus", "ids": ids})
        last = by[ids[-1]]
    total = sum(t["play"] for t in others) / 60
    waves = max(1, round(total / wave_min))
    for w in range(waves):
        part = others[w::waves]  # interleave by tempo so every wave spans the full BPM range
        if part:
            ids = order_all(part, last)
            blocks.append({"name": f"Reste – vague {w + 1}" if waves > 1 else "Reste", "ids": ids})
            last = by[ids[-1]]
    if avoid:
        blocks.append({"name": "À éviter (extraits, doublons, fichiers abîmés, exclus)",
                       "ids": [t["id"] for t in sorted(avoid, key=lambda t: t["bpm"])]})
    return blocks


# ------------------------------------------------------------ editing helpers

def suggestions(tracks, set_ids, position, limit=8):
    """Tracks that would fit at `position` between its neighbours."""
    by = {t["id"]: t for t in tracks}
    prev = by.get(set_ids[position - 1]) if position > 0 else None
    nxt = by.get(set_ids[position + 1]) if position + 1 < len(set_ids) else None
    cur = by.get(set_ids[position])
    used = set(set_ids)
    target = np.mean([x["bpm"] for x in (prev, nxt) if x] or [cur["bpm"]])
    out = []
    for t in tracks:
        if t["id"] in used or t.get("excluded"):
            continue
        c = 1.2 * abs(t["bpm"] - target) - t["score"]
        if prev: c += 2.2 * key_cost(prev["camelot"], t["camelot"])
        if nxt: c += 2.2 * key_cost(t["camelot"], nxt["camelot"])
        out.append((c, t["id"]))
    out.sort()
    return [i for _, i in out[:limit]]
