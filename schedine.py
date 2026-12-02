"""Motore schedine: dalle stime del modello ricava mercati, MyCombo, scalata, multiple.

Ogni selezione ha una probabilità stimata dal modello e una "quota minima":
è la quota sotto la quale giocarla non conviene (1 / probabilità, più un margine del 3%).
Nessuna schedina è sicura: le probabilità sono stime (vedi backtest.py per l'affidabilità).
"""
import itertools

import numpy as np
from scipy.stats import nbinom

import modello_pronostici as mp

MARGINE = 1.03
DISPERSIONE = {"Corner": 30, "Ammonizioni": 20, "Falli": 40}  # stima iniziale, da verificare col backtest

FAM = {"1": "esito", "X": "esito", "2": "esito", "1X": "esito", "X2": "esito", "12": "esito",
       "Over 1,5": "over", "Over 2,5": "over", "Over 3,5": "over",
       "Under 1,5": "under", "Under 2,5": "under", "Under 3,5": "under", "Under 4,5": "under",
       "Gol": "gol", "NoGol": "gol", "Multigol 1-3": "mg", "Multigol 2-4": "mg"}
LIVELLI = [("Sicura", 0.58, 0.75), ("Equilibrata", 0.38, 0.55), ("Ambiziosa", 0.18, 0.32)]
PRESET_MULTIPLE = [
    ("Sicura", 3, 0.75, 0.90, "Tre selezioni molto probabili, quota bassa"),
    ("Equilibrata", 4, 0.60, 0.80, "Quattro selezioni solide, quota media"),
    ("Colpaccio", 5, 0.50, 0.68, "Cinque selezioni, quota alta e poche probabilità"),
]


_CAL = None


def famiglia_cal(sel):
    """Gruppo di mercati con la stessa curva di correzione."""
    if " + " in sel or sel.startswith(("Multigol Casa", "Multigol Ospite", "Angoli 1X2", "Falli 1X2")):
        return None
    if sel in ("1", "X", "2", "1X", "X2", "12"):
        return "esito"
    if sel.startswith(("Over ", "Under ")):
        return "gol_ou"
    if sel in ("Gol", "NoGol"):
        return "gol"
    if sel.startswith("Multigol"):
        return "mg"
    if sel.startswith("Corner"):
        return "corner"
    if sel.startswith("Ammonizioni"):
        return "amm"
    if sel.startswith("Falli"):
        return "falli"
    if sel.startswith("TiP Totali"):
        return "tip_totali"
    if sel.startswith("TiP"):
        return "tip_squadra"
    return None


def calibra(sel, p):
    """Corregge la probabilità con la curva imparata dal backtest (docs/calibrazione.json)."""
    global _CAL
    if _CAL is None:
        try:
            import json
            from pathlib import Path
            _CAL = json.loads((Path(__file__).parent / "docs" / "calibrazione.json").read_text(encoding="utf-8"))
        except Exception:
            _CAL = {}
    c = _CAL.get(famiglia_cal(sel) or "")
    if not c:
        return p
    return float(np.interp(p, c["x"], c["y"]))


def qmin(p):
    return round(MARGINE / p, 2)


def fmt(x):
    return str(x).replace(".", ",")


def famiglia(nome):
    if nome in FAM:
        return FAM[nome]
    return "_".join(nome.split()[:2]).lower()  # es. corner_over


# ------------------------------------------------------------------ una partita
def analizza(raw):
    """Probabilità di tutti i mercati a partire dai valori attesi del modello."""
    lh, la = raw["gol"]
    m = mp.matrice_finale(lh, la, raw.get("mercato"))
    i, j = np.indices(m.shape)
    t = i + j
    maschere = {
        "1": i > j, "X": i == j, "2": i < j, "1X": i >= j, "X2": i <= j, "12": i != j,
        "Over 1,5": t >= 2, "Over 2,5": t >= 3, "Over 3,5": t >= 4,
        "Under 1,5": t <= 1, "Under 2,5": t <= 2, "Under 3,5": t <= 3, "Under 4,5": t <= 4,
        "Gol": (i >= 1) & (j >= 1), "NoGol": (i == 0) | (j == 0),
        "Multigol 1-3": (t >= 1) & (t <= 3), "Multigol 2-4": (t >= 2) & (t <= 4),
    }
    base_maschere = dict(maschere)
    # mercati composti, come quelli che si giocano davvero: esito/doppia chance + Over/Under, Goal + Over,
    # multigol di squadra
    for e, me in (("1", i > j), ("2", i < j), ("1X", i >= j), ("X2", i <= j)):
        for nome, mo in (("Over 1,5", t >= 2), ("Over 2,5", t >= 3), ("Under 3,5", t <= 3), ("Under 4,5", t <= 4)):
            if e in ("1", "2") and nome == "Under 4,5":
                continue
            maschere[f"{e} + {nome}"] = me & mo
    maschere["Gol + Over 2,5"] = (i >= 1) & (j >= 1) & (t >= 3)
    maschere["NoGol + Under 2,5"] = ((i == 0) | (j == 0)) & (t <= 2)
    maschere["Casa Over 2,5 + Ospite Under 0,5"] = (i >= 3) & (j == 0)
    # solo le fasce che i bookmaker offrono davvero: da soli 1-2, 1-3, 2-4; in coppia anche 0-1 casa e 0-2 ospite
    SOLI = ((1, 2), (1, 3), (2, 4))
    CASA = ((0, 1),) + SOLI
    OSPITE = ((0, 2),) + SOLI
    for a, b in SOLI:
        maschere[f"Multigol Casa {a}-{b}"] = (i >= a) & (i <= b)
        maschere[f"Multigol Ospite {a}-{b}"] = (j >= a) & (j <= b)
    for a, b in CASA:
        for c, d in OSPITE:
            maschere[f"Multigol Casa {a}-{b} + Multigol Ospite {c}-{d}"] = (i >= a) & (i <= b) & (j >= c) & (j <= d)
    p = {k: float(m[v].sum()) for k, v in maschere.items()}
    # angoli e falli: quale squadra ne fa di più (senza pareggio)
    for chiave, etich in (("corner", "Angoli 1X2"), ("falli", "Falli 1X2")):
        if chiave in raw:
            mh, ma = raw[chiave]
            r = DISPERSIONE["Corner" if chiave == "corner" else "Falli"] / 2
            ks = np.arange(0, 80)
            ph = nbinom.pmf(ks, r, r / (r + mh))
            ca = nbinom.cdf(ks - 1, r, r / (r + ma))
            pa = nbinom.pmf(ks, r, r / (r + ma))
            ch = nbinom.cdf(ks - 1, r, r / (r + mh))
            p[f"{etich}: 1"] = float((ph * ca).sum())
            p[f"{etich}: 2"] = float((pa * ch).sum())
    # Corner e Ammonizioni con distribuzione binomiale negativa
    for etichetta, chiave in (("Corner", "corner"), ("Ammonizioni", "ammonizioni"), ("Falli", "falli")):
        if chiave not in raw:
            continue
        mu = float(sum(raw[chiave]))
        r = DISPERSIONE[etichetta]
        base = max(round(mu), 2)
        for linea in (base - 1.5, base - 0.5, base + 0.5, base + 1.5):
            if linea < 0.5:
                continue
            over = float(nbinom.sf(int(linea), r, r / (r + mu)))
            p[f"{etichetta} Over {fmt(linea)}"] = over
            p[f"{etichetta} Under {fmt(linea)}"] = 1 - over
    # Tiri in porta (approssimazione Poisson)
    from scipy.stats import poisson as pois
    if "tiri_porta" not in raw:
        return {"m": m, "maschere": base_maschere, "p": {k: calibra(k, v) for k, v in p.items()}, "raw": raw}
    for squadra, chiave, label in (("Casa", "tiri_porta", "TiP Casa"), ("Ospite", "tiri_porta", "TiP Ospite")):
        mu_h, mu_a = raw["tiri_porta"]
        mu = mu_h if squadra == "Casa" else mu_a
        base = max(round(mu), 1)
        for linea in (base - 0.5, base + 0.5, base + 1.5):
            if linea < 0.5:
                continue
            over = float(1 - pois.cdf(int(linea), mu))
            p[f"{label} Over {fmt(linea)}"] = over
            p[f"{label} Under {fmt(linea)}"] = 1 - over
    # Combo tiri in porta totali
    mu_tot = float(sum(raw["tiri_porta"]))
    base_tot = max(round(mu_tot), 2)
    for linea in (base_tot - 1.5, base_tot - 0.5, base_tot + 0.5, base_tot + 1.5):
        if linea < 0.5:
            continue
        over = float(1 - pois.cdf(int(linea), mu_tot))
        p[f"TiP Totali Over {fmt(linea)}"] = over
        p[f"TiP Totali Under {fmt(linea)}"] = 1 - over
    return {"m": m, "maschere": base_maschere, "p": {k: calibra(k, v) for k, v in p.items()}, "raw": raw}


def voce(sel, p, quote):
    v = {"m": sel, "p": round(p, 3), "qmin": qmin(p)}
    if sel in quote:
        v["q"] = round(quote[sel], 2)
        v["edge"] = round(p * quote[sel] - 1, 3)
    return v


def singole(an, quote, lo=0.5, hi=0.9, n=4):
    """Una selezione per famiglia di mercato (la più probabile nella fascia), le prime n."""
    migliori = {}
    for sel, p in an["p"].items():
        if lo <= p <= hi:
            f = famiglia(sel)
            if f not in migliori or p > migliori[f][0]:
                migliori[f] = (p, sel)
    scelte = sorted(migliori.values(), reverse=True)[:n]
    return [voce(sel, p, quote) for p, sel in scelte]


def combo_per_livello(an):
    """MyCombo: combinazioni di 2-3 mercati della stessa partita, con probabilità congiunta
    calcolata sulla matrice dei punteggi (quindi con la correlazione giusta tra i mercati)."""
    m, mask = an["m"], an["maschere"]
    trovate = []
    for r in (2, 3):
        for legs in itertools.combinations(mask, r):
            if len({FAM[x] for x in legs}) < r:
                continue
            p = float(m[np.logical_and.reduce([mask[x] for x in legs])].sum())
            if p < 0.12:
                continue
            # ogni selezione deve davvero ridurre la probabilità (niente selezioni ridondanti)
            ridondante = False
            for k in range(r):
                resto = [mask[x] for idx, x in enumerate(legs) if idx != k]
                if float(m[np.logical_and.reduce(resto)].sum()) - p < 0.03:
                    ridondante = True
                    break
            if not ridondante:
                trovate.append((p, -len(legs), legs))
    out = []
    for nome, lo, hi in LIVELLI:
        c = [x for x in trovate if lo <= x[0] <= hi]
        if c:
            p, _, legs = max(c)
            out.append({"livello": nome, "legs": list(legs), "p": round(p, 3), "qmin": qmin(p)})
    return out


# ------------------------------------------------------------------ schedine globali
def _gamba(pt, sel, p):
    return {"partita": pt["label"], "lega": pt["lega"], "when": pt["when"], "sel": sel,
            "p": round(p, 3), "qmin": qmin(p)}


def _solo_gol(pt):
    return {k: v for k, v in pt["an"]["p"].items() if k in pt["an"]["maschere"]}


def scalata(pool, passi=5):
    scelte = []
    for pt in pool:
        c = [(p, s) for s, p in _solo_gol(pt).items() if 0.68 <= p <= 0.85]
        if c:
            p, s = max(c)
            scelte.append((p, pt, s))
    scelte = sorted(scelte, key=lambda x: -x[0])[:passi]
    if len(scelte) < 3:
        return None
    scelte.sort(key=lambda x: x[1]["ts"])
    tot, lista = 1.0, []
    for p, pt, s in scelte:
        tot *= p
        lista.append(_gamba(pt, s, p))
    return {"passi": lista, "p_tot": round(tot, 3)}


def multiple(pool):
    out = []
    for nome, k, lo, hi, descr in PRESET_MULTIPLE:
        scelte = []
        for pt in pool:
            c = [(p, s) for s, p in _solo_gol(pt).items() if lo <= p <= hi]
            if c:
                p, s = max(c)
                scelte.append((p, pt, s))
        scelte = sorted(scelte, key=lambda x: -x[0])[:k]
        if len(scelte) < min(k, 3):
            continue
        scelte.sort(key=lambda x: x[1]["ts"])
        tot = float(np.prod([p for p, _, _ in scelte]))
        out.append({"nome": nome, "descr": descr,
                    "legs": [_gamba(pt, s, p) for p, pt, s in scelte],
                    "p_tot": round(tot, 4), "q_fair": round(1 / tot, 2),
                    "qmin_tot": round(float(np.prod([MARGINE / p for p, _, _ in scelte])), 2)})
    return out


GIORNI = {"Lun": "Lunedì", "Mar": "Martedì", "Mer": "Mercoledì", "Gio": "Giovedì",
          "Ven": "Venerdì", "Sab": "Sabato", "Dom": "Domenica"}


def multiple_giorno(pool, k=4, lo=0.62, hi=0.88):
    """Una multipla per ogni giorno, con partite solo di quel giorno."""
    giorni = {}
    for pt in pool:
        giorni.setdefault(pt["ts"][:10], []).append(pt)
    out = []
    for giorno in sorted(giorni)[:7]:
        scelte = []
        for pt in giorni[giorno]:
            c = [(p, s) for s, p in _solo_gol(pt).items() if lo <= p <= hi]
            if c:
                p, s = max(c)
                scelte.append((p, pt, s))
        scelte = sorted(scelte, key=lambda x: -x[0])[:k]
        if len(scelte) < 3:
            continue
        scelte.sort(key=lambda x: x[1]["ts"])
        tot = float(np.prod([p for p, _, _ in scelte]))
        g = scelte[0][1]["when"].split(",")[0]
        g = GIORNI.get(g[:3], g[:3]) + g[3:]
        out.append({"nome": g, "giorno": giorno,
                    "descr": f"{len(scelte)} selezioni, tutte il {g.split(' ', 1)[1]}",
                    "legs": [_gamba(pt, s, p) for p, pt, s in scelte],
                    "p_tot": round(tot, 4), "q_fair": round(1 / tot, 2),
                    "qmin_tot": round(float(np.prod([MARGINE / p for p, _, _ in scelte])), 2)})
    return out


def mycombo_giorno(pool, n=5):
    righe = []
    for pt in pool:
        for c in pt["combo"]:
            if c["livello"] == "Equilibrata":
                righe.append({"partita": pt["label"], "lega": pt["lega"], "when": pt["when"],
                              "legs": c["legs"], "p": c["p"], "qmin": c["qmin"]})
    return sorted(righe, key=lambda x: -x["p"])[:n]


def statistiche(pool, n=6):
    """Le selezioni più probabili su corner e ammonizioni, metà per tipo quando possibile."""
    gruppi = {"Corner": [], "Ammonizioni": []}
    for pt in pool:
        for tipo, righe in gruppi.items():
            c = [(p, s) for s, p in pt["an"]["p"].items() if s.startswith(tipo) and 0.60 <= p <= 0.82]
            if c:
                p, s = max(c)
                righe.append(_gamba(pt, s, p))
    for righe in gruppi.values():
        righe.sort(key=lambda x: -x["p"])
    corner, amm = gruppi["Corner"], gruppi["Ammonizioni"]
    k = min(len(corner), max(n // 2, n - len(amm)))
    return sorted(corner[:k] + amm[:n - k], key=lambda x: -x["p"])


def mercati_speciali(an):
    """Mercati su tiri in porta e ammonizioni con quota minima."""
    p = an["p"]
    out = {"tiri_porta": [], "ammonizioni_extra": []}
    for k, v in sorted(p.items(), key=lambda x: -x[1]):
        if k.startswith("TiP") and 0.35 <= v <= 0.78:
            out["tiri_porta"].append({"m": k, "p": round(v, 3), "qmin": qmin(v)})
        elif k.startswith("Ammonizioni") and 0.35 <= v <= 0.78:
            out["ammonizioni_extra"].append({"m": k, "p": round(v, 3), "qmin": qmin(v)})
    # max 3 per categoria
    out["tiri_porta"] = out["tiri_porta"][:3]
    out["ammonizioni_extra"] = out["ammonizioni_extra"][:3]
    return out


def marcatori_stima(raw, nh, na):
    """Stima grossolana della probabilità che la squadra casa/ospite segni N gol.
    Non ci sono dati per singoli giocatori: restituisce solo proiezioni di squadra."""
    lh, la = raw["gol"]
    from scipy.stats import poisson as pois
    return {
        "casa": {
            "squadra": nh,
            "gol_attesi": round(lh, 2),
            "almeno_1": round(float(1 - pois.pmf(0, lh)), 3),
            "almeno_2": round(float(1 - pois.cdf(1, lh)), 3),
            "nota": "Dati per singoli marcatori non disponibili senza API a pagamento"
        },
        "ospite": {
            "squadra": na,
            "gol_attesi": round(la, 2),
            "almeno_1": round(float(1 - pois.pmf(0, la)), 3),
            "almeno_2": round(float(1 - pois.cdf(1, la)), 3),
            "nota": "Dati per singoli marcatori non disponibili senza API a pagamento"
        }
    }


def arricchisci(partite):
    """Aggiunge i consigli a ogni partita programmata e costruisce le schedine globali."""
    pool = []
    for x in partite:
        if x.get("stato") != "programmata":
            continue
        try:
            an = analizza(x["raw"])
            q = x.get("quote") or {}
            combo = combo_per_livello(an)
            x["consigli"] = {
                "singole": singole(an, q),
                "mycombo": combo,
                "quote": q,
                "mercati": {k: round(v, 3) for k, v in an["p"].items()},
                "mercati_speciali": mercati_speciali(an),
                "marcatori": marcatori_stima(x["raw"], x.get("h", "Casa"), x.get("a", "Ospite")),
            }
        except Exception as e:
            print(f"Consigli non calcolati per {x.get('h')} - {x.get('a')}: {e}")
            continue
        if x.get("storico"):  # le schedine usano solo partite con storico per entrambe le squadre
            pool.append({"label": f"{x['h']} - {x['a']}", "lega": x["lega_nome"], "when": x["when"],
                         "ts": x["ts"], "an": an, "quote": q, "combo": combo})
    return {"scalata": scalata(pool), "multiple": multiple_giorno(pool), "mycombo": mycombo_giorno(pool), "statistiche": statistiche(pool), "partite_usate": len(pool)}
