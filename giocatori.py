"""Statistiche dei singoli giocatori: tiri in porta e ammonizioni.

Fonte: il sito pubblico di ESPN, che per ogni partita giocata pubblica titolari, sostituzioni,
tiri, tiri in porta, falli e cartellini di ogni giocatore (nessun token).

Come funziona:
  1. storico: per i campionati principali e le coppe europee si scaricano i dettagli delle
     partite degli ultimi mesi (solo quelle nuove a ogni giro) e si salvano in dati/giocatori.json,
     tenendo le ultime ULTIME partite di ogni squadra;
  2. per ogni partita in programma si stimano i minuti che ogni giocatore giocherà (media delle
     ultime 5 partite della squadra) e la sua frequenza di tiri in porta e cartellini ogni 90';
  3. la frequenza viene corretta con i tiri in porta e i cartellini attesi in QUELLA partita
     (dal modello di squadra) e trasformata in probabilità con una Poisson;
  4. quando la partita è giocata si confronta la previsione con quello che è successo
     (bilancio mostrato nella sezione Affidabilità).
"""
import datetime as dt
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from nomi import Abbinatore

BASE = Path(__file__).parent
FILE = BASE / "dati" / "giocatori.json"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/{}"
UA = {"User-Agent": "Mozilla/5.0 (pronostici-app)"}

# da dove si impara (storico) ...
# per quali competizioni dell'app si mostrano giocatori e statistiche (codice app -> slug ESPN)
COMPETIZIONI = {"SA": "ita.1", "PL": "eng.1", "PD": "esp.1", "BL1": "ger.1", "FL1": "fra.1",
                "DED": "ned.1", "PPL": "por.1", "ELC": "eng.2", "T1": "tur.1", "SC0": "sco.1", "B1": "bel.1",
                "CL": "uefa.champions", "EL": "uefa.europa", "ECL": "uefa.europa.conf",
                "CI": "ita.coppa_italia", "SCI": "ita.super_cup", "FAC": "eng.fa", "EFL": "eng.league_cup",
                "CDR": "esp.copa_del_rey", "SCE": "esp.super_cup", "DFB": "ger.dfb_pokal",
                "CDF": "fra.coupe_de_france", "KNV": "ned.cup", "TDP": "por.taca.portugal",
                "SFA": "sco.tennents",
                "I2": "ita.2", "SP2": "esp.2", "D2": "ger.2", "F2": "fra.2", "E2": "eng.3", "E3": "eng.4", "SC1": "sco.2"}
# da dove si impara: tutte le competizioni sopra (le partite di coppa contano per le squadre)
STORICO = sorted(set(COMPETIZIONI.values()))
VERSIONE_DB = 2            # cambia quando cambia cosa si salva: lo storico si riscarica
# statistiche di squadra ESPN mostrate nella scheda partita: chiave, nome, decimali
STAT_SQUADRA = [("possessionPct", "Possesso palla", "%"), ("totalShots", "Tiri totali", 1),
                ("shotsOnTarget", "Tiri in porta", 1), ("saves", "Parate del portiere", 1),
                ("wonCorners", "Calci d'angolo", 1), ("foulsCommitted", "Falli", 1),
                ("punizioni", "Calci di punizione", 1), ("offsides", "Fuorigioco", 1),
                ("totalPasses", "Passaggi", 0), ("passPct", "Precisione passaggi", "%"),
                ("totalCrosses", "Cross", 1), ("totalTackles", "Contrasti", 1),
                ("interceptions", "Intercetti", 1), ("totalClearance", "Respinte", 1),
                ("yellowCards", "Cartellini gialli", 1)]
CHIAVI_ESPN = ["possessionPct", "totalShots", "shotsOnTarget", "saves", "wonCorners", "foulsCommitted",
               "offsides", "totalPasses", "accuratePasses", "totalCrosses", "totalTackles",
               "interceptions", "totalClearance", "yellowCards"]
MESI_INDIETRO = 2          # quanto storico scaricare la prima volta
ULTIME = 10                # partite tenute per squadra
FORMA = 5                  # partite usate per stimare i minuti
K_SOT = 5.0                # "partite virtuali" di media di ruolo per i tiri in porta
K_GIALLI = 20.0            # per i gialli molto di più: il dato del singolo giocatore è poco stabile
# media di ruolo ogni 90': tiri in porta, gialli
RUOLO = {"A": (0.85, 0.12), "C": (0.40, 0.20), "D": (0.15, 0.20), "P": (0.0, 0.05)}
TIENI_PREVISIONI = 21      # giorni


# ------------------------------------------------------------------ utilità
def _get(slug, cosa, params):
    try:
        r = requests.get(ESPN.format(slug, cosa), params=params, headers=UA, timeout=25)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def ruolo(abbr):
    a = (abbr or "").upper()
    if a in ("SUB", ""):
        return "?"          # entrato dalla panchina: il ruolo si ricava dalle altre partite
    if a in ("G", "GK"):
        return "P"
    if a.startswith(("CF", "F", "ST", "LW", "RW", "W", "S")):
        return "A"
    if a.startswith(("CD", "LB", "RB", "D", "SW", "LWB", "RWB", "CB")):
        return "D"
    return "C"


def qmin(p):
    return round(1 / max(p, 0.01) * 1.08, 2)


def carica():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"eventi": [], "squadre": {}, "previsioni": {}, "esiti": []}


def salva(db):
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ------------------------------------------------------------------ storico
def leggi_partita(s):
    """Dal dettaglio ESPN di una partita giocata: per ogni squadra la lista dei giocatori scesi in campo
    [id, nome, ruolo, minuti, tiri in porta, tiri, gialli, rossi, falli, titolare]."""
    comp = s["header"]["competitions"][0]
    data = comp["date"][:10]
    minuto = {}   # id giocatore -> (entrato al minuto, uscito al minuto)
    for k in s.get("keyEvents") or []:
        if "sub" not in (k.get("type") or {}).get("text", "").lower():
            continue
        m = min(90, round(((k.get("clock") or {}).get("value") or 0) / 60))
        part = [p["athlete"]["id"] for p in k.get("participants") or [] if p.get("athlete")]
        if len(part) >= 2:
            minuto.setdefault(part[0], [None, None])[0] = m   # entra
            minuto.setdefault(part[1], [None, None])[1] = m   # esce
    out = {}
    for r in s.get("rosters") or []:
        righe = []
        for p in r.get("roster") or []:
            st = {x["name"]: x.get("value") or 0 for x in p.get("stats") or []}
            if not (p.get("starter") or p.get("subbedIn")):
                continue   # rimasto in panchina
            pid = p["athlete"]["id"]
            dentro, fuori = minuto.get(pid, [None, None])
            inizio = 0 if p.get("starter") else (dentro if dentro is not None else 70)
            fine = (fuori if fuori is not None else 65) if p.get("subbedOut") else 90
            minuti = max(1, fine - inizio)
            righe.append([pid, p["athlete"].get("displayName"), ruolo((p.get("position") or {}).get("abbreviation")),
                          minuti, int(st.get("shotsOnTarget", 0)), int(st.get("totalShots", 0)),
                          int(st.get("yellowCards", 0)), int(st.get("redCards", 0)),
                          int(st.get("foulsCommitted", 0)), bool(p.get("starter"))])
        out[r["team"]["id"]] = {"nome": r["team"].get("displayName"), "righe": righe}
    # statistiche di squadra (possesso, tiri, passaggi...) e quelle subite dall'avversario
    tot = {}
    for t in (s.get("boxscore") or {}).get("teams") or []:
        v = {}
        for x in t.get("statistics") or []:
            if x.get("name") in CHIAVI_ESPN:
                try:
                    v[x["name"]] = float(x.get("displayValue"))
                except (TypeError, ValueError):
                    pass
        if len(v) >= 6:
            tot[t["team"]["id"]] = v
    if len(tot) == 2:
        a, b = list(tot)
        for x, y in ((a, b), (b, a)):
            if x in out:
                out[x]["t"], out[x]["c"] = tot[x], tot[y]
    return s["header"]["id"], data, out


def aggiorna_storico(db, oggi):
    mesi = sorted({(oggi - dt.timedelta(days=30 * i)).strftime("%Y%m") for i in range(MESI_INDIETRO + 1)})
    elenchi = [(slug, m) for slug in STORICO for m in mesi]
    if db.get("versione") != VERSIONE_DB:   # formato vecchio: si riscarica lo storico
        db["eventi"], db["squadre"], db["versione"] = [], {}, VERSIONE_DB
    with ThreadPoolExecutor(max_workers=10) as ex:
        tabelloni = list(ex.map(lambda x: _get(x[0], "scoreboard", {"dates": x[1]}), elenchi))
    fatti = set(db["eventi"])
    da_fare = []
    for (slug, _), t in zip(elenchi, tabelloni):
        for e in (t or {}).get("events", []):
            if e["id"] not in fatti and ((e.get("status") or {}).get("type") or {}).get("state") == "post":
                da_fare.append((slug, e["id"]))
    da_fare = list(dict.fromkeys(da_fare))

    def scarica(x):
        s = _get(x[0], "summary", {"event": x[1]})
        try:
            return leggi_partita(s) if s and s.get("rosters") else None
        except Exception:
            return None

    nuove = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        for ris in ex.map(scarica, da_fare):
            if not ris:
                continue
            eid, data, squadre = ris
            fatti.add(eid)
            nuove += 1
            for tid, v in squadre.items():
                sq = db["squadre"].setdefault(tid, {"nome": v["nome"], "partite": []})
                sq["nome"] = v["nome"]
                if not any(p["id"] == eid for p in sq["partite"]):
                    voce = {"id": eid, "data": data, "g": v["righe"]}
                    if v.get("t"):
                        voce["t"], voce["c"] = v["t"], v["c"]
                    sq["partite"].append(voce)
                sq["partite"] = sorted(sq["partite"], key=lambda p: p["data"])[-ULTIME:]
            controlla_previsioni(db, eid, squadre)
    db["eventi"] = sorted(fatti)[-6000:]
    return nuove


# ------------------------------------------------------------------ previsioni
def profilo(sq):
    """Per ogni giocatore della squadra: minuti attesi, tiri in porta e gialli ogni 90'."""
    partite = sq["partite"]
    if len(partite) < 3:
        return {}, None, None
    recenti = partite[-FORMA:]
    tot = {}
    for p in partite:
        for pid, nome, r, mi, sot, tiri, gi, ro, fa, tit in p["g"]:
            t = tot.setdefault(pid, {"nome": nome, "ruoli": {}, "min": 0, "sot": 0, "gialli": 0, "tiri": 0})
            t["min"] += mi
            t["sot"] += sot
            t["gialli"] += gi
            t["tiri"] += tiri
            t["nome"] = nome
            if r != "?":
                t["ruoli"][r] = t["ruoli"].get(r, 0) + 1
    for t in tot.values():
        t["ruolo"] = max(t["ruoli"], key=t["ruoli"].get) if t["ruoli"] else "C"
    for pid, t in tot.items():
        t["min_attesi"] = sum(next((r[3] for r in p["g"] if r[0] == pid), 0) for p in recenti) / len(recenti)
        t["titolare"] = sum(any(r[0] == pid and r[9] for r in p["g"]) for p in recenti)
        sot0, gi0 = RUOLO[t["ruolo"]]
        n90 = t["min"] / 90
        t["sot90"] = (t["sot"] + sot0 * K_SOT) / (n90 + K_SOT)
        t["gialli90"] = (t["gialli"] + gi0 * K_GIALLI) / (n90 + K_GIALLI)
    sot_media = sum(r[4] for p in partite for r in p["g"]) / len(partite)
    gialli_media = sum(r[6] for p in partite for r in p["g"]) / len(partite)
    return tot, sot_media, gialli_media


def stima(sq, sot_attesi=None, gialli_attesi=None):
    tot, sot_media, gialli_media = profilo(sq)
    if not tot:
        return None
    f_sot = min(1.6, max(0.6, sot_attesi / sot_media)) if sot_attesi and sot_media else 1.0
    f_gi = min(1.6, max(0.6, gialli_attesi / gialli_media)) if gialli_attesi and gialli_media else 1.0
    out = []
    for pid, t in tot.items():
        if t["min_attesi"] < 25 or t["ruolo"] == "P":
            continue
        quota = t["min_attesi"] / 90
        l_sot = t["sot90"] * quota * f_sot
        l_gi = t["gialli90"] * quota * f_gi
        out.append({"id": pid, "n": t["nome"], "r": t["ruolo"], "min": round(t["min_attesi"]),
                    "tit": t["titolare"],
                    "tip1": round(1 - math.exp(-l_sot), 3),
                    "tip2": round(1 - math.exp(-l_sot) * (1 + l_sot), 3),
                    "amm": round(1 - math.exp(-l_gi), 3),
                    "sot_tot": t["sot"], "gialli_tot": t["gialli"], "min_tot": t["min"]})
    return out


def _valori(t, c):
    """Da statistiche ESPN grezze a quelle mostrate (aggiunge punizioni e precisione passaggi)."""
    v = dict(t)
    v["punizioni"] = c.get("foulsCommitted", 0) + c.get("offsides", 0)
    if t.get("totalPasses"):
        v["passPct"] = 100 * t.get("accuratePasses", 0) / t["totalPasses"]
    return v


def _media(partite, chi):
    L = [_valori(p["t"], p["c"]) if chi == "t" else _valori(p["c"], p["t"]) for p in partite if p.get("t")]
    if len(L) < 3:
        return None
    return {k: sum(x.get(k, 0) for x in L) / len(L) for k, _, _ in STAT_SQUADRA}


def _righe(h, a):
    out = []
    for k, nome, dec in STAT_SQUADRA:
        if k not in h or k not in a or (h[k] == 0 and a[k] == 0):
            continue
        out.append([nome, round(h[k], 1), round(a[k], 1), dec])
    return out


def statistiche_attese(sh, sa):
    """Media tra quello che una squadra fa e quello che l'altra concede (ultime partite)."""
    fh, ch = _media(sh["partite"], "t"), _media(sh["partite"], "c")
    fa, ca = _media(sa["partite"], "t"), _media(sa["partite"], "c")
    if not (fh and fa and ch and ca):
        return None
    h = {k: (fh[k] + ca[k]) / 2 for k in fh}
    a = {k: (fa[k] + ch[k]) / 2 for k in fa}
    tot = h["possessionPct"] + a["possessionPct"]
    if tot:
        h["possessionPct"], a["possessionPct"] = 100 * h["possessionPct"] / tot, 100 * a["possessionPct"] / tot
    return _righe(h, a)


def statistiche_reali(sh, sa, eid):
    p = next((p for p in sh["partite"] if p["id"] == eid and p.get("t")), None)
    if not p:
        return None
    return _righe(_valori(p["t"], p["c"]), _valori(p["c"], p["t"]))


def controlla_previsioni(db, eid, squadre):
    """Partita appena giocata: confronta le previsioni salvate con quello che è successo."""
    prev = db["previsioni"].pop(eid, None)
    if not prev:
        return
    reale = {}
    for v in squadre.values():
        for pid, _, _, mi, sot, _, gi, ro, *_ in v["righe"]:
            reale[pid] = (sot, gi + ro)
    for pid, tip1, amm in prev["g"]:
        if pid not in reale:
            continue   # non è sceso in campo: la giocata di solito viene annullata
        sot, cart = reale[pid]
        db["esiti"].append([prev["data"], tip1, int(sot >= 1), amm, int(cart >= 1)])
    db["esiti"] = db["esiti"][-5000:]


def hash_squadra(tid):
    return sum(map(ord, str(tid))) % 2


def prova_sul_passato(db):
    """Per ogni squadra, ogni partita dalla sesta in poi viene 'prevista' usando solo le partite
    precedenti e confrontata con quello che è successo (solo giocatori scesi in campo)."""
    righe = []
    for tid, sq in db["squadre"].items():
        P = sq["partite"]
        for i in range(5, len(P)):
            stime = stima({"partite": P[:i]})
            if not stime:
                continue
            reale = {r[0]: (r[4], r[6] + r[7]) for r in P[i]["g"]}
            for x in stime:
                if x["id"] in reale:
                    righe.append([P[i]["data"], x["tip1"], int(reale[x["id"]][0] >= 1),
                                  x["amm"], int(reale[x["id"]][1] >= 1), tid])
    return righe


def _mappa(righe, i_p, i_r, gruppi=10):
    """Ricalibrazione monotona (isotonica a gruppi): probabilità del modello -> frequenza reale."""
    r = sorted((x[i_p], x[i_r]) for x in righe)
    if len(r) < 200:
        return None
    n = len(r)
    blocchi = []
    for k in range(gruppi):
        b = r[k * n // gruppi:(k + 1) * n // gruppi]
        blocchi.append([sum(x[0] for x in b), sum(x[1] for x in b), len(b)])
    i = 0
    while i < len(blocchi) - 1:   # unisce i gruppi adiacenti finché le frequenze crescono
        if blocchi[i][1] / blocchi[i][2] > blocchi[i + 1][1] / blocchi[i + 1][2]:
            a, b = blocchi[i], blocchi.pop(i + 1)
            blocchi[i] = [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
            i = max(i - 1, 0)
        else:
            i += 1
    return [[round(b[0] / b[2], 4), round(b[1] / b[2], 4)] for b in blocchi]


def ricalibra(p, mappa):
    if not mappa:
        return p
    if p <= mappa[0][0]:
        return p * mappa[0][1] / mappa[0][0] if mappa[0][0] > 0 else mappa[0][1]
    for (x0, y0), (x1, y1) in zip(mappa, mappa[1:]):
        if p <= x1:
            return y0 + (y1 - y0) * (p - x0) / (x1 - x0) if x1 > x0 else y1
    # oltre l'ultimo gruppo si prosegue con la pendenza dell'ultimo tratto (mai più di 1)
    (x0, y0), (x1, y1) = mappa[-2], mappa[-1]
    pend = min(1.0, max(0.0, (y1 - y0) / (x1 - x0))) if x1 > x0 else 0.0
    return y1 + pend * (p - x1)


def calibratori(righe):
    return {"sot": _mappa(righe, 1, 2), "amm": _mappa(righe, 3, 4)}


def applica(stime, cal):
    for g in stime:
        p1 = min(ricalibra(g["tip1"], cal.get("sot")), 0.95)
        l = -math.log(1 - p1)
        g["tip1"] = round(p1, 3)
        g["tip2"] = round(1 - math.exp(-l) * (1 + l), 3)
        g["amm"] = round(ricalibra(g["amm"], cal.get("amm")), 3)
    return stime


def bilancio(db, passato=None):
    """Quanto erano giuste le probabilità: media prevista vs frequenza reale, per fasce.
    Finché le previsioni vere sono poche si usa la prova sul passato."""
    e = db.get("esiti") or []
    fonte = "partite vere"
    if len(e) < 200:
        fonte = "prova sul passato"
        # ricalibrazione incrociata: ogni metà delle squadre viene corretta con la mappa
        # imparata sull'altra metà, così il controllo non è truccato
        passato = passato if passato is not None else prova_sul_passato(db)
        e = []
        for meta in (0, 1):
            A = [x for x in passato if hash_squadra(x[5]) != meta]
            B = [x for x in passato if hash_squadra(x[5]) == meta]
            cal = calibratori(A)
            e += [[x[0], ricalibra(x[1], cal["sot"]), x[2], ricalibra(x[3], cal["amm"]), x[4]] for x in B]
    if len(e) < 30:
        return {"giocatori": len(e)}
    def fasce(i_p, i_r, limiti):
        out = []
        for lo, hi in limiti:
            sel = [x for x in e if lo <= x[i_p] < hi]
            if len(sel) >= 10:
                out.append({"da": lo, "a": hi, "n": len(sel), "prevista": round(sum(x[i_p] for x in sel) / len(sel), 3),
                            "reale": round(sum(x[i_r] for x in sel) / len(sel), 3)})
        return out
    return {"giocatori": len(e), "fonte": fonte,
            "tiri_porta": fasce(1, 2, [(0, .3), (.3, .45), (.45, .6), (.6, .75), (.75, 1.01)]),
            "ammoniti": fasce(3, 4, [(0, .1), (.1, .15), (.15, .2), (.2, .25), (.25, 1.01)])}


# ------------------------------------------------------------------ collegamento alle partite dell'app
def eventi_in_programma(oggi, giorni):
    slug_usati = sorted(set(COMPETIZIONI.values()))
    lavori = [(s, (oggi + dt.timedelta(days=d)).strftime("%Y%m%d")) for s in slug_usati for d in range(-2, giorni + 1)]
    with ThreadPoolExecutor(max_workers=10) as ex:
        risposte = list(ex.map(lambda x: _get(x[0], "scoreboard", {"dates": x[1]}), lavori))
    eventi = {}
    for (slug, _), t in zip(lavori, risposte):
        for e in (t or {}).get("events", []):
            try:
                sq = {c["homeAway"]: c["team"] for c in e["competitions"][0]["competitors"]}
                eventi[e["id"]] = {"slug": slug, "utc": dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")),
                                   "h": sq["home"], "a": sq["away"]}
            except Exception:
                continue
    return [dict(v, id=k) for k, v in eventi.items()]


def arricchisci(partite, oggi, giorni=7):
    """Aggiunge a ogni partita importante la sezione 'giocatori'. Restituisce il bilancio."""
    db = carica()
    try:
        nuove = aggiorna_storico(db, oggi)
        print(f"Giocatori: {nuove} partite nuove nello storico, {len(db['squadre'])} squadre")
    except Exception as e:
        print(f"Giocatori: storico non aggiornato ({e})")
    try:
        eventi = eventi_in_programma(oggi, giorni)
    except Exception as e:
        print(f"Giocatori: calendario ESPN non disponibile ({e})")
        eventi = []
    passato = prova_sul_passato(db)
    cal = calibratori(passato)
    adesso = dt.datetime.now(dt.timezone.utc)
    per_slug = {}
    for e in eventi:
        per_slug.setdefault(e["slug"], []).append(e)
    fatte = 0
    for m in partite:
        slug = COMPETIZIONI.get(m["lega"])
        if not slug:
            continue
        quando = dt.datetime.fromisoformat(m["ts"]).astimezone(dt.timezone.utc)
        candidati = [e for e in per_slug.get(slug, []) if abs((e["utc"] - quando).total_seconds()) < 6 * 3600]
        if not candidati:
            continue
        ev = _abbina(m, candidati)
        if not ev:
            continue
        sh, sa = db["squadre"].get(ev["h"]["id"]), db["squadre"].get(ev["a"]["id"])
        if not sh or not sa:
            continue
        if m.get("stato") != "programmata":
            reali = statistiche_reali(sh, sa, ev["id"])
            if reali:
                m["s_reali"] = reali
            continue
        attese = statistiche_attese(sh, sa)
        if attese:
            gol = [r for r in m.get("s") or [] if r[0] == "Gol attesi"]
            m["s"] = gol + [r for r in attese]
        raw = m.get("raw") or {}
        tp, am = raw.get("tiri_porta"), raw.get("ammonizioni")
        casa = stima(sh, tp[0] if tp else None, am[0] if am else None)
        ospite = stima(sa, tp[1] if tp else None, am[1] if am else None)
        if not casa or not ospite:
            continue
        applica(casa, cal)
        applica(ospite, cal)
        m["giocatori"] = {"casa": _top(casa), "ospite": _top(ospite)}
        fatte += 1
        if quando > adesso:   # salva la previsione per il bilancio
            db["previsioni"][ev["id"]] = {"data": quando.date().isoformat(),
                                         "g": [[g["id"], g["tip1"], g["amm"]] for g in casa + ospite]}
    limite = (oggi - dt.timedelta(days=TIENI_PREVISIONI)).isoformat()
    db["previsioni"] = {k: v for k, v in db["previsioni"].items() if v["data"] >= limite}
    salva(db)
    print(f"Giocatori: statistiche aggiunte a {fatte} partite")
    return bilancio(db, passato)


def _abbina(m, candidati):
    """L'evento ESPN che corrisponde alla partita dell'app (stesse squadre; se non torna,
    l'unico evento della stessa ora con almeno una delle due squadre)."""
    esatto = _abbina_esatto(m, candidati)
    if esatto:
        return esatto
    meta = []
    for e in candidati:
        if abs((e["utc"] - dt.datetime.fromisoformat(m["ts"]).astimezone(dt.timezone.utc)).total_seconds()) > 900:
            continue
        for nomi_app in ((m["h"], m["a"]), tuple(x for x in m.get("csv") or [] if x)):
            if len(nomi_app) == 2:
                ab = Abbinatore(list(nomi_app), cutoff=0.85)
                if ab.trova(e["h"].get("displayName", "")) == nomi_app[0] or ab.trova(e["a"].get("displayName", "")) == nomi_app[1]:
                    meta.append(e)
                    break
    return meta[0] if len(meta) == 1 else None


def _abbina_esatto(m, candidati):
    for e in candidati:
        for nomi_app in ((m["h"], m["a"]), tuple(x for x in m.get("csv") or [] if x)):
            if len(nomi_app) < 2:
                continue
            ab = Abbinatore(list(nomi_app), cutoff=0.8)
            if ab.trova(e["h"].get("displayName", "")) == nomi_app[0] and ab.trova(e["a"].get("displayName", "")) == nomi_app[1]:
                return e
            if ab.trova(e["h"].get("shortDisplayName", "") or "") == nomi_app[0] and \
               ab.trova(e["a"].get("shortDisplayName", "") or "") == nomi_app[1]:
                return e
    return None


def _top(lista):
    tiri = sorted(lista, key=lambda g: -g["tip1"])[:8]
    gialli = sorted(lista, key=lambda g: -g["amm"])[:6]
    pulisci = lambda g: {k: g[k] for k in ("n", "r", "min", "tit", "tip1", "tip2", "amm", "sot_tot", "gialli_tot", "min_tot")}
    return {"tiri": [pulisci(g) for g in tiri], "gialli": [pulisci(g) for g in gialli]}


def schedina(partite, n=8):
    """Le selezioni sui giocatori più probabili della settimana (una per giocatore)."""
    tiri, gialli = [], []
    for m in partite:
        G = m.get("giocatori")
        if not G:
            continue
        for lato, squadra in (("casa", m["h"]), ("ospite", m["a"])):
            for x in G[lato]["tiri"]:
                if x["tit"] >= 3 and 0.5 <= x["tip1"] <= 0.88:
                    tiri.append({"sel": f"{x['n']} 1+ tiri in porta", "squadra": squadra, "partita": f"{m['h']} - {m['a']}",
                                 "lega": m["lega_nome"], "when": m["when"], "id": m["id"], "p": x["tip1"], "qmin": qmin(x["tip1"])})
            for x in G[lato]["gialli"]:
                if x["tit"] >= 3 and x["amm"] >= 0.17:
                    gialli.append({"sel": f"{x['n']} ammonito", "squadra": squadra, "partita": f"{m['h']} - {m['a']}",
                                   "lega": m["lega_nome"], "when": m["when"], "id": m["id"], "p": x["amm"], "qmin": qmin(x["amm"])})
    return {"tiri": sorted(tiri, key=lambda x: -x["p"])[:n], "gialli": sorted(gialli, key=lambda x: -x["p"])[:n]}
