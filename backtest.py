"""Backtest: il modello prevede le partite passate usando SOLO i dati precedenti a ogni partita,
poi si confrontano le previsioni con i risultati veri (e con le quote dei bookmaker).
Uso:  python backtest.py            (tutti i campionati con dati classici già scaricati)
      python backtest.py SA PL      (solo alcuni)
Scrive docs/backtest.json, che il sito mostra nella sezione "Affidabilità"."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import modello_pronostici as mp
from leghe import LEGHE, nome_completo

PASSO_GIORNI = 14          # il modello si riaddestra ogni due settimane
INIZIO = pd.Timestamp("2025-08-01")


def valuta(cod, rho=-0.06):
    info = LEGHE[cod]
    df = mp.carica_dati(info)
    df = df[df.Date >= df.Date.max() - pd.Timedelta(days=3 * 365)]
    test = df[df.Date >= INIZIO]
    righe = []
    t = INIZIO
    while t <= df.Date.max():
        blocco = test[(test.Date >= t) & (test.Date < t + pd.Timedelta(days=PASSO_GIORNI))]
        if len(blocco):
            storia = df[df.Date < t]
            if len(storia) >= 150:
                mod = mp.ModelloPoisson(*(("GH_mix", "GA_mix"))).fit(storia, fino_a=t)
                for _, r in blocco.iterrows():
                    lh, la = mod.attesi(r.HomeTeam, r.AwayTeam)
                    m = mp.matrice_gol(lh, la, rho=rho)
                    i, j = np.indices(m.shape)
                    p = [m[i > j].sum(), m[i == j].sum(), m[i < j].sum()]
                    po = m[i + j >= 3].sum()
                    esito = 0 if r.FTHG > r.FTAG else 1 if r.FTHG == r.FTAG else 2
                    q = [r.get(c) for c in ("AvgH", "AvgD", "AvgA")]
                    pb = None
                    if all(pd.notna(x) and x > 1 for x in q):
                        inv = [1 / x for x in q]
                        pb = [x / sum(inv) for x in inv]
                    righe.append({"p": p, "po": po, "esito": esito, "over": r.FTHG + r.FTAG >= 3,
                                  "pb": pb, "q": q})
        t += pd.Timedelta(days=PASSO_GIORNI)
    return righe


def riassumi(righe):
    if not righe:
        return None
    n = len(righe)
    acc = np.mean([np.argmax(r["p"]) == r["esito"] for r in righe])
    ll = -np.mean([np.log(max(r["p"][r["esito"]], 1e-9)) for r in righe])
    acc_ou = np.mean([(r["po"] >= 0.5) == r["over"] for r in righe])
    conb = [r for r in righe if r["pb"]]
    acc_b = np.mean([np.argmax(r["pb"]) == r["esito"] for r in conb]) if conb else None
    ll_b = -np.mean([np.log(r["pb"][r["esito"]]) for r in conb]) if conb else None
    # partite in cui il modello è molto sicuro (favorita >= 60%)
    sicure = [r for r in righe if max(r["p"]) >= 0.60]
    acc_s = np.mean([np.argmax(r["p"]) == r["esito"] for r in sicure]) if sicure else None
    # rendimento teorico puntando 1 € dove il modello vede almeno il 5% di valore sulla quota media
    giocate, saldo = 0, 0.0
    for r in conb:
        for k in range(3):
            if r["p"][k] * r["q"][k] - 1 >= 0.05:
                giocate += 1
                saldo += (r["q"][k] - 1) if r["esito"] == k else -1
    return {"partite": n, "acc_1x2": round(float(acc), 3), "logloss": round(float(ll), 4),
            "acc_ou25": round(float(acc_ou), 3),
            "acc_book": round(float(acc_b), 3) if acc_b is not None else None,
            "logloss_book": round(float(ll_b), 4) if ll_b is not None else None,
            "sicure": len(sicure), "acc_sicure": round(float(acc_s), 3) if acc_s is not None else None,
            "giocate_valore": giocate, "roi_valore": round(saldo / giocate, 3) if giocate else None}


if __name__ == "__main__":
    codici = sys.argv[1:] or [k for k, v in LEGHE.items() if v.get("co")]
    out, tutte = {}, []
    for cod in codici:
        try:
            r = valuta(cod)
        except Exception as e:
            print(cod, "saltato:", e)
            continue
        s = riassumi(r)
        if s:
            out[cod] = {"nome": nome_completo(cod), **s}
            tutte += r
            print(cod, s)
    tot = riassumi(tutte)
    print("TOTALE", tot)
    dest = Path(__file__).parent / "docs" / "backtest.json"
    dest.write_text(json.dumps({"dal": str(INIZIO.date()), "totale": tot, "campionati": out},
                               ensure_ascii=False), encoding="utf-8")
