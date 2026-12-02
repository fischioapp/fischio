"""Controlla quanto il modello ha ragione, mercato per mercato, sulle partite già giocate,
e impara una curva di correzione per ogni gruppo di mercati.

Per ogni partita giocata dal 1 agosto 2025 il modello prevede usando SOLO i dati precedenti
(si riaddestra ogni 14 giorni, con le quote dei bookmaker come nell'app). Poi si confronta
la probabilità di ogni mercato (gol, over/under, gol/nogol, multigol, corner, falli,
ammonizioni, tiri in porta) con quello che è successo davvero.

Uso:  python calibra_mercati.py
Scrive docs/calibrazione.json (curve di correzione, usate da schedine.py) e
docs/affidabilita_mercati.json (tabelle che il sito mostra in "Affidabilità")."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import modello_pronostici as mp
import schedine as sc
from leghe import LEGHE

sc._CAL = {}   # il backtest misura il modello grezzo, senza correzioni

PASSO_GIORNI = 14
INIZIO = pd.Timestamp("2025-08-01")
STAT = {"tiri_porta": ("HST", "AST"), "falli": ("HF", "AF"), "corner": ("HC", "AC"),
        "ammonizioni": ("HY", "AY")}
NOMI = {"esito": "Esiti 1X2 e doppia chance", "gol_ou": "Over/Under gol", "gol": "Gol / NoGol",
        "mg": "Multigol", "corner": "Angoli totali", "amm": "Cartellini totali", "falli": "Falli totali",
        "tip_totali": "Tiri in porta totali", "tip_squadra": "Tiri in porta di una squadra"}


def esito_mercato(sel, r):
    """True/False: la selezione è andata a segno nella partita r (riga del CSV)?"""
    h, a = int(r.FTHG), int(r.FTAG)
    t = h + a
    f = sc.famiglia_cal(sel)
    if f == "esito":
        return {"1": h > a, "X": h == a, "2": h < a, "1X": h >= a, "X2": h <= a, "12": h != a}[sel]
    if sel == "Gol":
        return h >= 1 and a >= 1
    if sel == "NoGol":
        return h == 0 or a == 0
    if f == "mg":
        lo, hi = map(int, sel.split()[1].split("-"))
        return lo <= t <= hi
    base = None
    if f == "gol_ou":
        base = t
    elif f == "corner":
        base = (r.HC + r.AC) if pd.notna(r.HC) and pd.notna(r.AC) else None
    elif f == "amm":
        base = (r.HY + r.AY) if pd.notna(r.HY) and pd.notna(r.AY) else None
    elif f == "falli":
        base = (r.HF + r.AF) if pd.notna(r.HF) and pd.notna(r.AF) else None
    elif f == "tip_totali":
        base = (r.HST + r.AST) if pd.notna(r.HST) and pd.notna(r.AST) else None
    elif f == "tip_squadra":
        v = r.HST if sel.startswith("TiP Casa") else r.AST
        base = v if pd.notna(v) else None
    if base is None:
        return None
    m = re.search(r"(Over|Under) ([\d,]+)", sel)
    linea = float(m.group(2).replace(",", "."))
    return base > linea if m.group(1) == "Over" else base < linea


def carica(cod):
    df = mp.carica_dati(LEGHE[cod])
    df = df[df.Date >= df.Date.max() - pd.Timedelta(days=3 * 365)]
    return df


def valuta(cod):
    df = carica(cod)
    test = df[df.Date >= INIZIO]
    recs = []
    t = INIZIO
    while t <= df.Date.max():
        blocco = test[(test.Date >= t) & (test.Date < t + pd.Timedelta(days=PASSO_GIORNI))]
        storia = df[df.Date < t]
        if len(blocco) and len(storia) >= 150:
            mod = {"gol": mp.ModelloPoisson("GH_mix", "GA_mix").fit(storia, fino_a=t)}
            for k, (cc, ct) in STAT.items():
                if cc in storia and ct in storia and storia[cc].notna().sum() >= 150:
                    mod[k] = mp.ModelloPoisson(cc, ct).fit(storia, fino_a=t)
            for _, r in blocco.iterrows():
                raw = {}
                for k, m in mod.items():
                    raw[k if k != "gol" else "gol"] = list(m.attesi(r.HomeTeam, r.AwayTeam))
                q = [r.get(c) for c in ("AvgH", "AvgD", "AvgA")]
                if all(pd.notna(x) and x > 1 for x in q):
                    inv = [1 / x for x in q]
                    raw["mercato"] = [x / sum(inv) for x in inv]
                an = sc.analizza(raw)
                for sel, p in an["p"].items():
                    f = sc.famiglia_cal(sel)
                    if not f:
                        continue
                    o = esito_mercato(sel, r)
                    if o is None:
                        continue
                    recs.append((f, sel, float(p), int(bool(o))))
        t += pd.Timedelta(days=PASSO_GIORNI)
    return recs


def pav(x, y, w=None):
    """Regressione isotonica (pool adjacent violators)."""
    o = np.argsort(x)
    x, y = np.asarray(x)[o], np.asarray(y, float)[o]
    w = np.ones_like(y) if w is None else np.asarray(w, float)[o]
    blocchi = [[y[i], w[i], x[i], x[i]] for i in range(len(y))]
    out = []
    for b in blocchi:
        out.append(b)
        while len(out) > 1 and out[-2][0] > out[-1][0]:
            b2 = out.pop()
            b1 = out.pop()
            ws = b1[1] + b2[1]
            out.append([(b1[0] * b1[1] + b2[0] * b2[1]) / ws, ws, b1[2], b2[3]])
    return out


def curva(p, o):
    """Curva di correzione: bin da ~150 casi, poi isotonica, poi interpolazione."""
    p, o = np.asarray(p), np.asarray(o, float)
    ordine = np.argsort(p)
    p, o = p[ordine], o[ordine]
    n_bin = max(5, min(20, len(p) // 150))
    xs, ys, ws = [], [], []
    for idx in np.array_split(np.arange(len(p)), n_bin):
        if len(idx):
            xs.append(p[idx].mean())
            ys.append(o[idx].mean())
            ws.append(len(idx))
    blocchi = pav(xs, ys, ws)
    X, Y = [0.0], [0.0]
    for b in blocchi:
        X += [b[2], b[3]]
        Y += [b[0], b[0]]
    X.append(1.0)
    Y.append(1.0)
    # punti distinti, monotoni
    X, Y = np.array(X), np.array(Y)
    Y = np.maximum.accumulate(np.clip(Y, 0.001, 0.999))
    return X.round(4).tolist(), Y.round(4).tolist()


def brier(p, o):
    return float(np.mean((np.asarray(p) - np.asarray(o)) ** 2))


if __name__ == "__main__":
    codici = sys.argv[1:] or [k for k, v in LEGHE.items() if v.get("co")]
    tutte = []
    for cod in codici:
        try:
            r = valuta(cod)
        except Exception as e:
            print(cod, "saltato:", e)
            continue
        print(cod, len(r), "valutazioni", flush=True)
        tutte += r
    df = pd.DataFrame(tutte, columns=["fam", "sel", "p", "o"])
    # un mercato e il suo contrario (Over/Under) danno la stessa informazione: si tengono entrambi
    cal, rapporto = {}, {}
    for f, g in df.groupby("fam"):
        # metà dei dati per imparare, metà per verificare: la correzione deve davvero migliorare
        g = g.sample(frac=1, random_state=7)
        meta = len(g) // 2
        tr, te = g.iloc[:meta], g.iloc[meta:]
        X, Y = curva(tr.p, tr.o)
        pc = np.interp(te.p, X, Y)
        b0, b1 = brier(te.p, te.o), brier(pc, te.o)
        usa = b1 < b0
        X, Y = curva(g.p, g.o)
        if usa:
            cal[f] = {"x": X, "y": Y}
        fasce = []
        for lo, hi in ((0.15, 0.3), (0.3, 0.45), (0.45, 0.6), (0.6, 0.75), (0.75, 0.9)):
            s = g[(g.p >= lo) & (g.p < hi)]
            if len(s) >= 30:
                fasce.append({"da": lo, "a": hi, "casi": int(len(s)), "previsto": round(float(s.p.mean()), 3),
                              "reale": round(float(s.o.mean()), 3),
                              "corretto": round(float(np.interp(s.p, X, Y).mean()), 3)})
        base = float(np.mean([gg.o.mean() * (1 - gg.o.mean()) for _, gg in g.groupby("sel") for _ in range(1)] ))
        base = float(sum(len(gg) * gg.o.mean() * (1 - gg.o.mean()) for _, gg in g.groupby("sel")) / len(g))
        skill = 1 - b1 / base if base else 0.0
        print(f, "abilità rispetto a indovinare la media:", round(skill, 3), flush=True)
        rapporto[f] = {"nome": NOMI.get(f, f), "casi": int(len(g)), "abilita": round(skill, 3), "brier_prima": round(b0, 4),
                       "brier_dopo": round(b1, 4), "corretto": bool(usa), "fasce": fasce}
        print(f, len(g), "brier", round(b0, 4), "->", round(b1, 4), "corretto" if usa else "lasciato com'è", flush=True)
        for r in fasce:
            print("   ", r)
    dest = Path(__file__).parent / "docs"
    (dest / "calibrazione.json").write_text(json.dumps(cal), encoding="utf-8")
    (dest / "affidabilita_mercati.json").write_text(
        json.dumps({"dal": str(INIZIO.date()), "mercati": rapporto}, ensure_ascii=False), encoding="utf-8")
    print("scritto docs/calibrazione.json")
