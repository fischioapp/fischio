"""Bilancio del modello: salva ogni pronostico prima della partita e, quando la partita
è finita, lo confronta col risultato vero. Scrive docs/storico.json, che il sito mostra
nella sezione "Affidabilità". Si tengono gli ultimi 60 giorni."""
import datetime as dt
import json
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
FILE = BASE / "dati" / "storico.json"          # copia di lavoro (resta tra un aggiornamento e l'altro)
PUBBLICO = BASE / "docs" / "storico.json"      # copia letta dal sito
GIORNI_TENUTI = 60

# come verificare le selezioni sui gol a partire dal risultato finale (i = gol casa, j = gol ospite)
VERIFICA = {
    "1": lambda i, j: i > j, "X": lambda i, j: i == j, "2": lambda i, j: i < j,
    "1X": lambda i, j: i >= j, "X2": lambda i, j: i <= j, "12": lambda i, j: i != j,
    "Over 1,5": lambda i, j: i + j >= 2, "Over 2,5": lambda i, j: i + j >= 3, "Over 3,5": lambda i, j: i + j >= 4,
    "Under 1,5": lambda i, j: i + j <= 1, "Under 2,5": lambda i, j: i + j <= 2,
    "Under 3,5": lambda i, j: i + j <= 3, "Under 4,5": lambda i, j: i + j <= 4,
    "Gol": lambda i, j: i >= 1 and j >= 1, "NoGol": lambda i, j: i == 0 or j == 0,
    "Multigol 1-3": lambda i, j: 1 <= i + j <= 3, "Multigol 2-4": lambda i, j: 2 <= i + j <= 4,
}


def carica():
    for f in (FILE, PUBBLICO):
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
    return {"partite": {}}


def _pick(x):
    """La selezione sui gol più probabile tra i consigli della partita."""
    for v in (x.get("consigli") or {}).get("singole", []):
        if v["m"] in VERIFICA:
            return {"m": v["m"], "p": v["p"]}
    return None


def _cerca_risultato(df, rec):
    if df is None or df.empty or not rec.get("csv") or not all(rec["csv"]):
        return None
    giorno = pd.Timestamp(dt.datetime.fromisoformat(rec["ts"]).date())
    r = df[(df.HomeTeam == rec["csv"][0]) & (df.AwayTeam == rec["csv"][1])
           & ((df.Date - giorno).abs() <= pd.Timedelta(days=1))]
    if r.empty:
        return None
    return [int(r.iloc[-1].FTHG), int(r.iloc[-1].FTAG)]


def aggiorna(partite, df_per_lega):
    S = carica()
    P = S.setdefault("partite", {})
    adesso = dt.datetime.now(dt.timezone.utc)
    for x in partite:
        k = str(x["id"])
        if x["stato"] == "programmata":
            P[k] = {"id": x["id"], "lega": x["lega"], "lega_nome": x["lega_nome"], "h": x["h"], "a": x["a"],
                    "ts": x["ts"], "when": x["when"], "p": x["p"], "csv": x.get("csv"), "pick": _pick(x),
                    "gol_attesi": round(sum(x["raw"]["gol"]), 2),
                    "risultato": None}
        elif x.get("risultato") and k in P and P[k].get("risultato") is None:
            P[k]["risultato"] = x["risultato"]
    for rec in P.values():
        if rec.get("risultato") is None and dt.datetime.fromisoformat(rec["ts"]) < adesso - dt.timedelta(hours=3):
            rec["risultato"] = _cerca_risultato(df_per_lega.get(rec["lega"]), rec)
    limite = adesso - dt.timedelta(days=GIORNI_TENUTI)
    P = {k: v for k, v in P.items() if dt.datetime.fromisoformat(v["ts"]) >= limite}
    finite = [v for v in P.values() if v.get("risultato")]
    for v in finite:
        i, j = v["risultato"]
        v["ok_1x2"] = int(max(range(3), key=lambda n: v["p"][n])) == (0 if i > j else 1 if i == j else 2)
        if v.get("pick"):
            v["pick"]["ok"] = bool(VERIFICA[v["pick"]["m"]](i, j))
    con_pick = [v for v in finite if v.get("pick")]
    riepilogo = {
        "partite": len(finite),
        "acc_1x2": round(sum(v["ok_1x2"] for v in finite) / len(finite), 3) if finite else None,
        "consigli": len(con_pick),
        "acc_consigli": round(sum(v["pick"]["ok"] for v in con_pick) / len(con_pick), 3) if con_pick else None,
        "prob_media_consigli": round(sum(v["pick"]["p"] for v in con_pick) / len(con_pick), 3) if con_pick else None,
    }
    S = {"aggiornato": adesso.isoformat(), "riepilogo": riepilogo, "partite": P}
    testo = json.dumps(S, ensure_ascii=False, separators=(",", ":"))
    for f in (FILE, PUBBLICO):
        f.parent.mkdir(exist_ok=True)
        f.write_text(testo, encoding="utf-8")
    return riepilogo
