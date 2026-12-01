"""
Modello di previsione calcistica - versione 3
Dati: CSV gratuiti di football-data.co.uk (classici con statistiche, "extra" solo gol).
Novità v3: stagioni calcolate in automatico, xG nel modello dei gol quando presenti,
campionati senza statistiche (solo gol), forza delle squadre tra campionati diversi
per le coppe europee.
Uso da terminale:  python modello_pronostici.py "Inter" "Napoli" SA
"""
import datetime as dt
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.optimize import minimize
from scipy.stats import poisson

from leghe import LEGHE

URL_CO = "https://www.football-data.co.uk/mmz4281/{s}/{c}.csv"
URL_NEW = "https://www.football-data.co.uk/new/{c}.csv"
CARTELLA_DATI = Path(__file__).parent / "dati"
EMIVITA_GIORNI = 240   # le partite vecchie pesano meno
PESO_XG = 0.5          # nel modello dei gol: 50% gol reali, 50% xG (quando gli xG ci sono)
MIN_PARTITE = 60       # sotto questa soglia una statistica non viene stimata
FRESCHEZZA_ORE = 6     # i dati della stagione in corso si riscaricano dopo 6 ore
UA = {"User-Agent": "Mozilla/5.0 (pronostici-app)"}

# statistica -> (colonna casa, colonna trasferta)
STATS = {
    "gol": ("FTHG", "FTAG"),
    "tiri": ("HS", "AS"),
    "tiri_porta": ("HST", "AST"),
    "falli": ("HF", "AF"),
    "corner": ("HC", "AC"),
    "ammonizioni": ("HY", "AY"),
}


def stagioni(n=4, oggi=None):
    """Le ultime n stagioni nel formato di football-data.co.uk ('2627' = 2026/27).
    La stagione nuova parte a luglio."""
    oggi = oggi or dt.date.today()
    inizio = oggi.year if oggi.month >= 7 else oggi.year - 1
    return [f"{(y) % 100:02d}{(y + 1) % 100:02d}" for y in range(inizio - n + 1, inizio + 1)]


def _scarica(url, f, in_corso):
    """Scarica un CSV (o usa la copia salvata se è fresca o se la rete non risponde)."""
    CARTELLA_DATI.mkdir(exist_ok=True)
    if f.exists() and (not in_corso or time.time() - f.stat().st_mtime < FRESCHEZZA_ORE * 3600):
        return f
    try:
        r = requests.get(url, timeout=40, headers=UA)
        r.raise_for_status()
        if len(r.content) < 200:
            raise RuntimeError("file vuoto")
        f.write_bytes(r.content)
        return f
    except Exception as e:
        print(f"{f.name}: download non riuscito ({e})")
        return f if f.exists() else None


def _leggi(f):
    d = pd.read_csv(f, encoding="latin-1", on_bad_lines="skip")
    d.columns = [c.strip().lstrip("﻿").lstrip("ï»¿") for c in d.columns]
    return d


def carica_dati(info):
    """DataFrame storico di un campionato, con colonne uniformi:
    Date, HomeTeam, AwayTeam, FTHG, FTAG (+ statistiche se disponibili).
    Per le coppe (nessuno storico) restituisce un DataFrame vuoto."""
    vuoto = pd.DataFrame(columns=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"])
    if isinstance(info, str):  # compatibilità: carica_dati("I1")
        info = {"co": info}
    if info.get("co"):
        dfs, elenco = [], stagioni()
        for s in elenco:
            f = _scarica(URL_CO.format(s=s, c=info["co"]), CARTELLA_DATI / f"{s}_{info['co']}.csv",
                         in_corso=(s == elenco[-1]))
            if not f:
                continue
            try:
                d = _leggi(f)
                d["Date"] = pd.to_datetime(d["Date"], dayfirst=True, errors="coerce")
                dfs.append(d)
            except Exception as e:
                print(f"File {f.name} illeggibile: {e}")
        if not dfs:
            raise RuntimeError(f"Nessun dato disponibile per {info['co']}")
        df = pd.concat(dfs, ignore_index=True)
    elif info.get("new"):
        f = _scarica(URL_NEW.format(c=info["new"]), CARTELLA_DATI / f"new_{info['new']}.csv", in_corso=True)
        if not f:
            raise RuntimeError(f"Nessun dato disponibile per {info['new']}")
        df = _leggi(f).rename(columns={"Home": "HomeTeam", "Away": "AwayTeam", "HG": "FTHG", "AG": "FTAG"})
        df["Date"] = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
        df = df[df.Date >= pd.Timestamp.now() - pd.Timedelta(days=4 * 365)]
    else:
        return vuoto
    df = df.dropna(subset=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]).copy()
    df["HomeTeam"] = df.HomeTeam.astype(str).str.strip()
    df["AwayTeam"] = df.AwayTeam.astype(str).str.strip()
    # gol "misti": metà gol reali e metà xG, quando gli xG ci sono (riduce il peso della fortuna)
    df["GH_mix"], df["GA_mix"] = df.FTHG.astype(float), df.FTAG.astype(float)
    if "HxG" in df and "AxG" in df:
        ok = df.HxG.notna() & df.AxG.notna()
        df.loc[ok, "GH_mix"] = (1 - PESO_XG) * df.loc[ok, "FTHG"] + PESO_XG * df.loc[ok, "HxG"]
        df.loc[ok, "GA_mix"] = (1 - PESO_XG) * df.loc[ok, "FTAG"] + PESO_XG * df.loc[ok, "AxG"]
    return df.sort_values("Date").reset_index(drop=True)


class ModelloPoisson:
    """Per ogni squadra: forza in attacco e in difesa; più un fattore campo.
    attesi_casa = exp(base + att[casa] - dif[trasf] + campo)
    attesi_trasf = exp(base + att[trasf] - dif[casa])
    Una squadra senza storico (neopromossa) riceve la forza media del campionato.
    """

    def __init__(self, col_casa, col_trasf):
        self.cc, self.ct = col_casa, col_trasf

    def _problema(self, df, fino_a=None):
        d = df.dropna(subset=[self.cc, self.ct]).copy()
        self.squadre = sorted(set(d.HomeTeam) | set(d.AwayTeam))
        idx = {t: i for i, t in enumerate(self.squadre)}
        n = len(self.squadre)
        h = d.HomeTeam.map(idx).values
        a = d.AwayTeam.map(idx).values
        yh, ya = d[self.cc].values.astype(float), d[self.ct].values.astype(float)
        rif = fino_a if fino_a is not None else d.Date.max()
        eta = (rif - d.Date).dt.days.values
        w = 0.5 ** (eta / EMIVITA_GIORNI)

        def f(p):
            base, campo = p[0], p[1]
            att, dif = p[2:2 + n], p[2 + n:]
            lh = np.exp(base + att[h] - dif[a] + campo)
            la = np.exp(base + att[a] - dif[h])
            ll = w * (yh * np.log(lh) - lh + ya * np.log(la) - la)
            val = -ll.sum() + 0.5 * (att @ att + dif @ dif)  # regolarizzazione
            rh, ra = w * (yh - lh), w * (ya - la)
            g = np.zeros_like(p)
            g[0] = -(rh.sum() + ra.sum())
            g[1] = -rh.sum()
            g[2:2 + n] = -(np.bincount(h, rh, n) + np.bincount(a, ra, n)) + att
            g[2 + n:] = (np.bincount(a, rh, n) + np.bincount(h, ra, n)) + dif
            return val, g

        p0 = np.zeros(2 + 2 * n)
        p0[0] = np.log(max(yh.mean(), 0.1))
        return f, p0, n

    def fit(self, df, fino_a=None):
        f, p0, n = self._problema(df, fino_a)
        r = minimize(f, p0, jac=True, method="L-BFGS-B")
        self.base, self.campo = r.x[0], r.x[1]
        self.att = dict(zip(self.squadre, r.x[2:2 + n]))
        self.dif = dict(zip(self.squadre, r.x[2 + n:]))
        return self

    def attesi(self, casa, trasf):
        ac, dc = self.att.get(casa, 0.0), self.dif.get(casa, 0.0)
        at, dt_ = self.att.get(trasf, 0.0), self.dif.get(trasf, 0.0)
        lh = np.exp(self.base + ac - dt_ + self.campo)
        la = np.exp(self.base + at - dc)
        return float(lh), float(la)


def matrice_gol(lh, la, max_gol=10, rho=-0.06):
    """Matrice dei punteggi. Correzione Dixon-Coles (rho) sui risultati bassi:
    0-0 e 1-1 un po' più probabili, 1-0 e 0-1 un po' meno, come succede nella realtà."""
    g = np.arange(max_gol + 1)
    m = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    m[0, 0] *= 1 - lh * la * rho
    m[0, 1] *= 1 + lh * rho
    m[1, 0] *= 1 + la * rho
    m[1, 1] *= 1 - rho
    m = np.clip(m, 0, None)
    return m / m.sum()


PESO_MODELLO = 0.35   # quando ci sono le quote: 35% modello, 65% mercato (migliore nel backtest)


def matrice_finale(lh, la, mercato=None, max_gol=10):
    """Matrice dei punteggi; se ci sono le probabilità del mercato [p1, pX, p2] le zone
    'vince casa', 'pari', 'vince ospite' vengono riscalate verso la media modello/mercato,
    così tutti i mercati (1X, Over, Gol...) restano coerenti tra loro."""
    m = matrice_gol(lh, la, max_gol)
    if not mercato:
        return m
    i, j = np.indices(m.shape)
    zone = (i > j, i == j, i < j)
    for z, pm in zip(zone, mercato):
        pmod = m[z].sum()
        if pmod > 0:
            m[z] *= (PESO_MODELLO * pmod + (1 - PESO_MODELLO) * pm) / pmod
    return m / m.sum()


def esiti_da_gol(lh, la, max_gol=10, mercato=None):
    """Matrice dei punteggi -> 1X2, Over/Under 2.5, Gol/NoGol."""
    m = matrice_finale(lh, la, mercato, max_gol)
    g = np.arange(max_gol + 1)
    tot = np.add.outer(g, g)
    return {
        "1": float(np.tril(m, -1).sum()),
        "X": float(np.trace(m)),
        "2": float(np.triu(m, 1).sum()),
        "over_2_5": float(m[tot > 2.5].sum()),
        "gol_gol": float(m[1:, 1:].sum()),
        "punteggio_piu_probabile": tuple(int(x) for x in np.unravel_index(m.argmax(), m.shape)),
    }


class ModelloVuoto:
    """Fallback per competizioni senza storico: medie europee per ogni statistica."""
    MEDI = {"gol": (1.55, 1.10), "tiri": (13.0, 10.0), "tiri_porta": (4.8, 3.5),
            "falli": (11.5, 12.5), "corner": (5.5, 4.5), "ammonizioni": (1.8, 2.0)}

    def __init__(self, nome):
        self.nome = nome
        self.squadre = []
        self.att, self.dif = {}, {}
        lh, la = self.MEDI.get(nome, (1.5, 1.1))
        self.base = np.log(la)
        self.campo = np.log(lh / la)

    def attesi(self, casa, trasf):
        return self.MEDI.get(self.nome, (1.5, 1.1))


class ModelloCoppa:
    """Coppe (europee e nazionali): usa la forza che ogni squadra ha nel suo campionato, corretta
    per il livello del campionato (LEGHE[...]['forza']). Squadre sconosciute = media."""
    BASE, CAMPO = np.log(1.25), 0.18

    def __init__(self, indice, ignota=-0.1):
        self.indice = indice            # nome CSV -> (att, dif, forza campionato)
        self.ignota = ignota            # squadre senza dati (dilettanti, serie minori)
        self.squadre = list(indice)
        self.att = {k: v[0] + v[2] for k, v in indice.items()}
        self.dif = {k: v[1] + v[2] for k, v in indice.items()}
        self.base, self.campo = self.BASE, self.CAMPO

    def attesi(self, casa, trasf):
        x = self.ignota
        ac, dc = self.att.get(casa, x), self.dif.get(casa, x)
        at, dt_ = self.att.get(trasf, x), self.dif.get(trasf, x)
        return (float(np.exp(self.base + ac - dt_ + self.campo)),
                float(np.exp(self.base + at - dc)))


def addestra(df, fino_a=None):
    """Un modello per ogni statistica disponibile (una volta sola per campionato).
    Le statistiche senza dati sufficienti vengono semplicemente saltate."""
    if df.empty:
        return {n: ModelloVuoto(n) for n in STATS}
    modelli = {}
    for n, (cc, ct) in STATS.items():
        if n == "gol":
            cc, ct = ("GH_mix", "GA_mix") if "GH_mix" in df else (cc, ct)
        if cc not in df or ct not in df or df[[cc, ct]].dropna().shape[0] < MIN_PARTITE:
            continue
        modelli[n] = ModelloPoisson(cc, ct).fit(df, fino_a)
    if "gol" not in modelli:
        raise RuntimeError("storico troppo corto")
    return modelli


def pronostica_con(modelli, casa, trasf):
    risultato = {"partita": f"{casa} - {trasf}", "attesi": {}}
    for nome, mod in modelli.items():
        lh, la = mod.attesi(casa, trasf)
        risultato["attesi"][nome] = {"casa": round(lh, 2), "trasferta": round(la, 2),
                                     "totale": round(lh + la, 2)}
        if nome == "gol":
            risultato["esiti"] = esiti_da_gol(lh, la)
    return risultato


def pronostica(casa, trasf, lega="SA"):
    df = carica_dati(LEGHE[lega])
    return pronostica_con(addestra(df), casa, trasf)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print('Uso: python modello_pronostici.py "Inter" "Napoli" [codice campionato]')
        sys.exit(1)
    import json
    lega = sys.argv[3] if len(sys.argv) == 4 else "SA"
    print(json.dumps(pronostica(sys.argv[1], sys.argv[2], lega), indent=2, ensure_ascii=False))
