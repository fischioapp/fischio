"""Assenze e dubbi di formazione della Premier League, dall'API pubblica di Fantasy Premier League.
Dati gratuiti e senza chiave. Per le altre leghe non c'è una fonte strutturata: qui non si inventa nulla."""
import datetime as dt
import difflib
import json
import re
import urllib.request

import nomi

URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
_cache = {}

TRAD = [("Expected back", "rientro previsto"), ("Unknown return date", "rientro non noto"),
        ("Hamstring injury", "infortunio al flessore"), ("Muscle injury", "infortunio muscolare"),
        ("Knee injury", "infortunio al ginocchio"), ("Ankle injury", "infortunio alla caviglia"),
        ("Thigh injury", "infortunio alla coscia"), ("Calf injury", "infortunio al polpaccio"),
        ("Groin injury", "infortunio all'inguine"), ("Back injury", "infortunio alla schiena"),
        ("Foot injury", "infortunio al piede"), ("Hip injury", "infortunio all'anca"),
        ("Shoulder injury", "infortunio alla spalla"), ("Head injury", "trauma cranico"),
        ("Knock", "colpo subito"), ("Illness", "malattia"), ("Suspended", "squalificato"),
        ("Red card suspension", "squalificato per espulsione"), ("injury", "infortunio"),
        ("Jan", "gen"), ("Feb", "feb"), ("Mar", "mar"), ("Apr", "apr"), ("May", "mag"), ("Jun", "giu"),
        ("Jul", "lug"), ("Aug", "ago"), ("Sep", "set"), ("Oct", "ott"), ("Nov", "nov"), ("Dec", "dic"),
        (" - ", ", ")]


def _it(testo):
    for a, b in TRAD:
        testo = testo.replace(a, b)
    return testo


def _scarica():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (pronostici-app)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def costruisci(dati):
    """dati: risposta di bootstrap-static -> {nome squadra FPL: {'out': [...], 'dubbi': [...]}}"""
    squadre = {t["id"]: t for t in dati["teams"]}
    out = {}
    for e in dati["elements"]:
        st = e.get("status")
        if st not in ("i", "s", "d"):
            continue
        ch = e.get("chance_of_playing_next_round")
        peso = float(e.get("total_points") or 0)
        if peso < 20 and (e.get("minutes") or 0) < 450:   # solo chi gioca davvero
            continue
        t = squadre[e["team"]]
        voce = {"n": e["web_name"], "t": _it(e.get("news") or "").strip(), "w": peso}
        gruppo = out.setdefault(t["name"], {"out": [], "dubbi": [], "_sh": t.get("short_name")})
        if st == "d" or (ch is not None and ch >= 50):
            gruppo["dubbi"].append(voce)
        else:
            gruppo["out"].append(voce)
    for g in out.values():
        for k in ("out", "dubbi"):
            g[k] = sorted(g[k], key=lambda v: -v["w"])[:6]
            for v in g[k]:
                v.pop("w", None)
    return out


def carica():
    if "d" not in _cache:
        try:
            _cache["d"] = costruisci(_scarica())
            _cache["agg"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
        except Exception as e:
            print(f"Assenze Premier non disponibili ({e})")
            _cache["d"] = {}
    return _cache["d"]


def _pulito(g):
    return {"out": g["out"], "dubbi": g["dubbi"]}


def per_squadra(nome):
    """Assenze della squadra (nome come mostrato nell'app) oppure None."""
    d = carica()
    if not d:
        return None
    n = nomi.norm(nome)
    mappa = {nomi.norm(k): k for k in d}
    # alias più comuni di FPL: nome FPL normalizzato -> pezzi del nome mostrato nell'app
    for a, bs in (("spurs", ("tottenham",)), ("man utd", ("man united", "manchester united")),
                  ("man city", ("manchester city", "man city")), ("nott m forest", ("nottingham forest",)),
                  ("wolves", ("wolverhampton", "wolves"))):
        if a in mappa and any(b in n for b in bs):
            return _pulito(d[mappa[a]])
    if n in mappa:
        return _pulito(d[mappa[n]])
    m = difflib.get_close_matches(n, list(mappa), n=1, cutoff=0.6)
    if m:
        return _pulito(d[mappa[m[0]]])
    for k, v in mappa.items():
        if k and (k in n or n in k):
            return _pulito(d[v])
    return None


def aggiornamento():
    return _cache.get("agg")
