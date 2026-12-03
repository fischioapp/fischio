"""Raccoglie le partite dei prossimi giorni di tutti i campionati, applica il modello
e scrive docs/pronostici.json (letto dal sito) e docs/storico.json (bilancio del modello).

Fonti del calendario, in ordine di preferenza per ogni campionato:
  1. football-data.org (se c'è la variabile d'ambiente FOOTBALL_DATA_TOKEN)
  2. fixtures.csv / new_league_fixtures.csv di football-data.co.uk (nessun token)
  3. per le coppe: il calendario pubblico di ESPN (nessun token)
"""
import datetime as dt
import io
import json
import math
import os
import re
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

import modello_pronostici as mp
import schedine as sch
from leghe import LEGHE, PAESE_NEW, nome_completo
from nomi import Abbinatore

VERSIONE = 5
BASE = Path(__file__).parent
DOCS = BASE / "docs"
FD = "https://api.football-data.org/v4"
FIX_CO = "https://www.football-data.co.uk/fixtures.csv"
FIX_NEW = "https://www.football-data.co.uk/new_league_fixtures.csv"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard"
GIORNI_AVANTI = 7
TZ = ZoneInfo("Europe/Rome")
TZ_UK = ZoneInfo("Europe/London")      # gli orari dei file di football-data.co.uk sono inglesi
GIORNI = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]
ETICHETTE = [("gol", "Gol attesi"), ("tiri", "Tiri"), ("tiri_porta", "Tiri in porta"),
             ("corner", "Corner"), ("falli", "Falli"), ("ammonizioni", "Ammonizioni")]
GEO_FILE = BASE / "dati" / "geo.json"
STEMMI_FILE = BASE / "dati" / "stemmi.json"   # nome squadra (come nei CSV) -> URL dello stemma
UA = {"User-Agent": "Mozilla/5.0 (pronostici-app)"}


# ------------------------------------------------------------------------ rete
_ultima_chiamata = [0.0]


def token():
    return os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()


def api(path, params=None):
    if not token():
        raise RuntimeError("manca FOOTBALL_DATA_TOKEN")
    for _ in range(3):
        attesa = 6.5 - (time.time() - _ultima_chiamata[0])  # limite gratuito: 10 chiamate/minuto
        if attesa > 0:
            time.sleep(attesa)
        _ultima_chiamata[0] = time.time()
        r = requests.get(FD + path, params=params, headers={"X-Auth-Token": token()}, timeout=30)
        if r.status_code == 429:
            time.sleep(30)
            continue
        if r.status_code in (403, 401):
            raise RuntimeError(f"non disponibile col token gratuito (HTTP {r.status_code})")
        if r.status_code == 404:
            raise RuntimeError("competizione non trovata (HTTP 404)")
        r.raise_for_status()
        return r.json()
    raise RuntimeError("limite di richieste di football-data.org raggiunto")


def scarica_csv(url):
    try:
        r = requests.get(url, timeout=40, headers=UA)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.content.decode("latin-1")), on_bad_lines="skip")
        df.columns = [c.strip().lstrip("﻿").lstrip("ï»¿") for c in df.columns]
        return df
    except Exception as e:
        print(f"{url}: non disponibile ({e})")
        return pd.DataFrame()


# ------------------------------------------------------------------ meteo
def carica_geo():
    try:
        return json.loads(GEO_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def carica_stemmi():
    try:
        return json.loads(STEMMI_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def salva_stemmi(stemmi):
    STEMMI_FILE.parent.mkdir(exist_ok=True)
    STEMMI_FILE.write_text(json.dumps(stemmi, ensure_ascii=False), encoding="utf-8")


def salva_geo(geo):
    GEO_FILE.parent.mkdir(exist_ok=True)
    GEO_FILE.write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")


def geocodifica(testo, paese):
    parole = [t for t in re.split(r"[ ,]+", testo or "") if t and not any(c.isdigit() for c in t)]
    for k in sorted({len(parole), 2, 1}, reverse=True):
        if len(parole) < k or k == 0:
            continue
        try:
            params = {"name": " ".join(parole[-k:]), "count": 1}
            if paese:
                params["countryCode"] = paese
            r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=15,
                             params=params).json()
            if r.get("results"):
                return [r["results"][0]["latitude"], r["results"][0]["longitude"]]
        except Exception:
            pass
    return None


def coordinate_fd(cod_fd, partite, geo, paese):
    """Posizione degli stadi (città dell'indirizzo della squadra), salvata in cache."""
    ids = {str(m["homeTeam"]["id"]) for m in partite}
    if ids <= set(geo):
        return
    for t in api(f"/competitions/{cod_fd}/teams").get("teams", []):
        if str(t["id"]) not in geo:
            geo[str(t["id"])] = geocodifica(t.get("address"), paese)


# squadre il cui nome non contiene la città dello stadio
CITTA = {}
for _citta, _squadre in {
    "London": "Leyton Orient|Arsenal|Chelsea|Tottenham|Fulham|Crystal Palace|Brentford|West Ham|QPR|Millwall|Charlton|AFC Wimbledon|Barnet|Bromley|Sutton",
    "Manchester": "Man United|Man City", "Nottingham": "Notts County|Nott'm Forest", "Wolverhampton": "Wolves",
    "Liverpool": "Everton", "Birmingham": "Aston Villa", "Glasgow": "Rangers|Celtic|Partick|Queens Park",
    "Edinburgh": "Hearts|Hibernian", "San Sebastian": "Sociedad", "Bilbao": "Ath Bilbao", "Madrid": "Ath Madrid|Real Madrid|Rayo Vallecano",
    "Vigo": "Celta", "Milano": "Inter|Milan", "Roma": "Lazio", "Torino": "Juventus", "Genova": "Sampdoria",
    "Rio de Janeiro": "Flamengo RJ|Botafogo RJ|Fluminense|Vasco", "Sao Paulo": "Sao Paulo|Palmeiras|Corinthians",
    "Curitiba": "Athletico-PR|Coritiba", "Braganca Paulista": "Bragantino", "Porto Alegre": "Gremio|Internacional",
    "Belo Horizonte": "Cruzeiro|Atletico-MG", "Belem": "Remo", "Salvador": "Bahia|Vitoria", "Chapeco": "Chapecoense-SC",
    "San Jose": "San Jose Earthquakes", "Harrison": "New York Red Bulls", "Lisbon": "Sp Lisbon|Benfica|Casa Pia", "Vilagarcia de Arousa": "Arosa",
    "Eindhoven": "PSV Eindhoven|PSV", "Rotterdam": "Feyenoord|Sparta Rotterdam|Excelsior", "Velsen": "Telstar",
    "Deventer": "Go Ahead Eagles", "Tilburg": "Willem II", "Amsterdam": "Ajax", "Enschede": "Twente",
    "Den Haag": "Den Haag|ADO Den Haag", "Sittard": "For Sittard", "Alkmaar": "AZ Alkmaar",
    "Barcelona": "Espanol|Barcelona", "Barcelos": "Gil Vicente", "Amadora": "Estrela|Estrela Amadora",
    "Moreira de Conegos": "Moreirense", "Ponta Delgada": "Santa Clara", "Funchal": "Nacional|Maritimo",
    "Vila do Conde": "Rio Ave", "Vila das Aves": "AVS", "Beausoleil": "Monaco", "Darmstadt": "Darmstadt",
    "Burton upon Trent": "Burton", "Alesund": "Aalesund", "Buenos Aires": "Boca Juniors|River Plate|Racing Club|Independiente|San Lorenzo",
}.items():
    for _s in _squadre.split("|"):
        CITTA[_s] = _citta


def coordinate_nome(nome, paese, geo):
    """Per le partite dai CSV: si cerca la città col nome della squadra (spesso coincide)."""
    k = f"n:{paese}:{nome}"
    if nome in CITTA and not geo.get(k):
        geo[k] = geocodifica(CITTA[nome], paese)
    if k not in geo:
        pulito = re.sub(r"\b(FC|AC|SC|CF|United|City|Town|Rovers|Athletic|Utd|Ath|Albion|County)\b", " ", nome)
        geo[k] = geocodifica(pulito.strip(), paese) if pulito.strip() else None
    return geo[k]


def meteo(coord, quando_utc, cache):
    if not coord:
        return {"Meteo": "non disponibile"}
    k = (round(coord[0], 2), round(coord[1], 2))
    if k not in cache:
        try:
            cache[k] = requests.get("https://api.open-meteo.com/v1/forecast", timeout=20, params={
                "latitude": k[0], "longitude": k[1], "timezone": "UTC", "forecast_days": 16,
                "past_days": 1, "hourly": "temperature_2m,precipitation_probability,wind_speed_10m",
            }).json()["hourly"]
        except Exception:
            cache[k] = None
    h = cache[k]
    try:
        i = h["time"].index(quando_utc.strftime("%Y-%m-%dT%H:00"))
        return {"Temperatura": f"{round(h['temperature_2m'][i])} °C",
                "Vento": f"{round(h['wind_speed_10m'][i])} km/h",
                "Pioggia": f"{h['precipitation_probability'][i]}%"}
    except Exception:
        return {"Meteo": "non disponibile"}


# -------------------------------------------------------------------- quote
COL_QUOTE = {"1": ("AvgH", "AvgCH", "B365H", "PSH", "PSCH", "MaxH"),
             "X": ("AvgD", "AvgCD", "B365D", "PSD", "PSCD", "MaxD"),
             "2": ("AvgA", "AvgCA", "B365A", "PSA", "PSCA", "MaxA"),
             "Over 2,5": ("Avg>2.5", "B365>2.5", "P>2.5"),
             "Under 2,5": ("Avg<2.5", "B365<2.5", "P<2.5")}


def quote_riga(riga):
    q = {}
    for sel, cols in COL_QUOTE.items():
        for c in cols:
            v = riga.get(c)
            try:
                if v is not None and pd.notna(v) and float(v) > 1:
                    q[sel] = float(v)
                    break
            except (TypeError, ValueError):
                continue
    return q


def prob_mercato(q):
    """Probabilità 1X2 implicite nelle quote, senza il margine del bookmaker."""
    if not all(k in q for k in ("1", "X", "2")):
        return None
    inv = [1 / q[k] for k in ("1", "X", "2")]
    return [x / sum(inv) for x in inv]


# -------------------------------------------------------------------- pronostici
def forma(df, sq):
    if df.empty or not sq:
        return "n.d."
    d = df[(df.HomeTeam == sq) | (df.AwayTeam == sq)].tail(5)
    s = ""
    for _, r in d.iterrows():
        gf, gs = (r.FTHG, r.FTAG) if r.HomeTeam == sq else (r.FTAG, r.FTHG)
        s += "V" if gf > gs else "N" if gf == gs else "P"
    return s or "n.d."


def quando(q_utc):
    loc = q_utc.astimezone(TZ)
    return loc, f"{GIORNI[loc.weekday()]} {loc.day} {MESI[loc.month - 1]}, {loc:%H:%M}"


def assenze_partita(cod, p):
    """Assenze note (solo Premier League, da Fantasy Premier League): None se non ci sono dati."""
    if cod != "PL":
        return None
    try:
        import assenze
        h, a = assenze.per_squadra(p["h"]), assenze.per_squadra(p["a"])
    except Exception as e:
        print(f"Assenze non lette ({e})")
        return None
    if not h and not a:
        return None
    return {"h": h, "a": a, "fonte": "Fantasy Premier League"}


def scheda(p, cod, modelli, df, quote):
    """p: dict con id, h, a (nomi da mostrare), ch, ca (nomi CSV), utc, stato, risultato, arbitro, coord."""
    info = LEGHE[cod]
    ch, ca = p["ch"], p["ca"]
    neutro = bool(info.get("coppa") and p.get("neutro"))
    campo_vero = modelli["gol"].campo
    if neutro:
        modelli["gol"].campo = 0.0
    try:
        pr = mp.pronostica_con(modelli, ch or p["h"], ca or p["a"])
    finally:
        modelli["gol"].campo = campo_vero
    mercato = prob_mercato(quote)
    lh, la = pr["attesi"]["gol"]["casa"], pr["attesi"]["gol"]["trasferta"]
    e = mp.esiti_da_gol(lh, la, mercato=mercato)
    p1, px = round(e["1"] * 100), round(e["X"] * 100)
    loc, testo = quando(p["utc"])
    a, b = e["punteggio_piu_probabile"]
    mx = mp.matrice_finale(lh, la, mercato)
    top = sorted(((int(i), int(j), float(mx[i, j])) for i in range(6) for j in range(6)), key=lambda t: -t[2])[:3]
    esatti = [[i, j, round(pv * 100, 1)] for i, j, pv in top]
    gol_mod = modelli["gol"]
    coppa = info.get("coppa")
    campo_pct = round((math.exp(gol_mod.campo) - 1) * 100) if getattr(gol_mod, "att", None) else None
    note = [f"Over 2,5 al {round(e['over_2_5'] * 100)}%, entrambe a segno al {round(e['gol_gol'] * 100)}%, punteggio più probabile {a}-{b}"]
    if not coppa:
        note.append(f"Forma ultime 5 (V vinta, N pari, P persa): {p['h']} {forma(df, ch)}, {p['a']} {forma(df, ca)}")
    if campo_pct and not neutro:
        note.append(f"Fattore campo: circa {campo_pct}% di gol attesi in più per chi gioca in casa")
    if mercato:
        note.append("Percentuali 1X2 corrette con le quote dei bookmaker (35% modello, 65% mercato): "
                    "nel backtest questa media è più precisa del solo modello")
    if coppa:
        note.append("Coppa: la forza di ogni squadra viene dal suo campionato, corretta per il livello del campionato")
    if coppa and p.get("neutro"):
        note.append("Campo neutro: il vantaggio di chi gioca in casa qui conta poco")
    if "HxG" in df:
        note.append("Il modello dei gol usa anche gli xG (gol attesi) della stagione in corso")
    for nome, k in ((p["h"], ch), (p["a"], ca)):
        if not k and coppa:
            note.append(f"{nome}: squadra di categoria inferiore senza dati, stimata più debole")
        elif not k:
            note.append(f"{nome}: nessuno storico nei dati, uso la forza media")
    if len(modelli) == 1:
        note.append("Per questa competizione ci sono solo i gol: niente stime su tiri, corner e cartellini")
    note.append("Non ancora considerati: assenze, allenatore, motivazioni")
    raw = {k: [v["casa"], v["trasferta"]] for k, v in pr["attesi"].items()}
    if mercato:
        raw["mercato"] = mercato
    return {
        "id": p["id"], "lega": cod, "lega_nome": nome_completo(cod), "zona": info["zona"],
        "h": p["h"], "a": p["a"], "sh": p.get("stemma_h"), "sa": p.get("stemma_a"),
        "ts": loc.isoformat(), "stato": p["stato"],
        "risultato": p.get("risultato"), "when": testo,
        "ref": f"Arbitro: {p['arbitro']}" if p.get("arbitro") else "Arbitro: da designare",
        "p": [p1, px, 100 - p1 - px],
        "es": esatti,
        "ass": assenze_partita(cod, p),
        "wx": p.get("wx") or {"Meteo": "non disponibile"},
        "s": [[nome, pr["attesi"][k]["casa"], pr["attesi"][k]["trasferta"]] for k, nome in ETICHETTE if k in pr["attesi"]],
        "f": note, "raw": raw, "csv": [ch, ca], "storico": bool(ch and ca),
        "quote": {k: round(v, 2) for k, v in quote.items()},
        "q_mercato": [round(x * 100) for x in mercato] if mercato else None,
    }


def id_stabile(*parti):
    return 2_000_000_000 + zlib.crc32("|".join(map(str, parti)).encode()) % 1_000_000_000


def partite_da_fd(cod, info, oggi, geo):
    dati = api(f"/competitions/{info['fd']}/matches", {
        "dateFrom": (oggi - dt.timedelta(days=1)).isoformat(),
        "dateTo": (oggi + dt.timedelta(days=GIORNI_AVANTI)).isoformat()})
    grezze = [m for m in dati.get("matches", [])
              if m["status"] not in ("POSTPONED", "CANCELLED", "SUSPENDED", "AWARDED")]
    if info.get("paese"):
        try:
            coordinate_fd(info["fd"], grezze, geo, info["paese"])
        except Exception as e:
            print(f"{info['nome']}: posizione stadi non disponibile ({e})")
    out = []
    for m in grezze:
        stato = {"FINISHED": "finita", "IN_PLAY": "in_corso", "PAUSED": "in_corso"}.get(m["status"], "programmata")
        ft = (m.get("score") or {}).get("fullTime") or {}
        arb = [r["name"] for r in m.get("referees", []) if r.get("type") == "REFEREE"]
        out.append({
            "id": m["id"], "h": m["homeTeam"].get("shortName") or m["homeTeam"]["name"],
            "a": m["awayTeam"].get("shortName") or m["awayTeam"]["name"],
            "nome_h": m["homeTeam"]["name"], "nome_a": m["awayTeam"]["name"],
            "stemma_h": m["homeTeam"].get("crest"), "stemma_a": m["awayTeam"].get("crest"),
            "utc": dt.datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")),
            "stato": stato, "arbitro": arb[0] if arb else None,
            "risultato": [ft["home"], ft["away"]] if ft.get("home") is not None and stato != "programmata" else None,
            "coord": geo.get(str(m["homeTeam"]["id"])),
        })
    return out


def partite_da_espn(cod, info, oggi, geo):
    """Calendario pubblico di ESPN: una richiesta per giorno (da ieri a +7), tutte in parallelo."""
    def giorno(d):
        try:
            r = requests.get(ESPN.format(info["espn"]), headers=UA, timeout=20,
                             params={"dates": (oggi + dt.timedelta(days=d)).strftime("%Y%m%d")})
            r.raise_for_status()
            return r.json().get("events", [])
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=9) as ex:
        risposte = list(ex.map(giorno, range(-1, GIORNI_AVANTI + 1)))
    ok = sum(r is not None for r in risposte)
    visti, out = set(), []
    for eventi in risposte:
        for e in eventi or []:
            if e.get("id") in visti:
                continue
            visti.add(e.get("id"))
            try:
                c = e["competitions"][0]
                stato_espn = (e.get("status") or {}).get("type") or {}
                if any(x in stato_espn.get("name", "") for x in ("POSTPONED", "CANCELED", "SUSPENDED", "ABANDONED")):
                    continue
                sq = {x["homeAway"]: x for x in c["competitors"]}
                h, a = sq["home"], sq["away"]
                if any("TBD" in x["team"].get("displayName", "") for x in (h, a)):
                    continue  # avversario non ancora deciso
                stato = {"post": "finita", "in": "in_corso"}.get(stato_espn.get("state"), "programmata")
                ris = None
                if stato != "programmata":
                    try:
                        ris = [int(h.get("score")), int(a.get("score"))]
                    except (TypeError, ValueError):
                        ris = None
                indirizzo = ((c.get("venue") or {}).get("address") or {})
                citta = indirizzo.get("city")
                coord = None
                if citta:
                    k = f"c:{info.get('paese') or ''}:{citta}"
                    if not geo.get(k):
                        geo[k] = geocodifica(citta, info.get("paese"))
                    coord = geo[k]
                out.append({
                    "id": id_stabile(cod, e["id"]),
                    "h": h["team"].get("shortDisplayName") or h["team"]["displayName"],
                    "a": a["team"].get("shortDisplayName") or a["team"]["displayName"],
                    "nome_h": h["team"]["displayName"], "nome_a": a["team"]["displayName"],
                    "stemma_h": h["team"].get("logo"), "stemma_a": a["team"].get("logo"),
                    "utc": dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")),
                    "stato": stato, "risultato": ris, "coord": coord,
                    "neutro": bool(c.get("neutralSite")),
                })
            except Exception as ex:
                print(f"{info['nome']}: partita ESPN saltata ({ex})")
    if not ok:
        raise RuntimeError("calendario ESPN non raggiungibile")
    return out


def _utc_da_riga(r):
    try:
        giorno = pd.to_datetime(r["Date"], dayfirst=True).date()
        ora = str(r.get("Time") or "15:00").strip()
        hh, mm = (int(x) for x in ora.split(":")[:2])
        return dt.datetime(giorno.year, giorno.month, giorno.day, hh, mm, tzinfo=TZ_UK).astimezone(dt.timezone.utc)
    except Exception:
        return None


def partite_da_csv(cod, info, fix_co, fix_new, oggi):
    """Partite dai file del calendario di football-data.co.uk (con le quote nella stessa riga)."""
    if info.get("co") and not fix_co.empty and "Div" in fix_co:
        righe = fix_co[fix_co.Div.astype(str).str.strip() == info["co"]]
        ch_col, ca_col = "HomeTeam", "AwayTeam"
    elif info.get("new") and not fix_new.empty and "Country" in fix_new:
        righe = fix_new[fix_new.Country.astype(str).str.strip() == PAESE_NEW[info["new"]]]
        ch_col, ca_col = "Home", "Away"
    else:
        return []
    out = []
    limite = oggi + dt.timedelta(days=GIORNI_AVANTI)
    for _, r in righe.iterrows():
        utc = _utc_da_riga(r)
        if not utc or not (oggi <= utc.astimezone(TZ).date() <= limite):
            continue
        h, a = str(r[ch_col]).strip(), str(r[ca_col]).strip()
        out.append({"id": id_stabile(cod, utc.date(), h, a), "h": h, "a": a, "ch": h, "ca": a,
                    "utc": utc, "stato": "programmata", "quote": quote_riga(r)})
    return out


def indice_coppe(modelli_per_lega, ambito=None):
    """Le squadre dei campionati (tutti, o solo quelli di un paese per le coppe nazionali),
    con attacco e difesa corretti per il livello del campionato."""
    indice = {}
    for cod, modelli in modelli_per_lega.items():
        if ambito and LEGHE[cod]["zona"] != ambito:
            continue
        g = modelli.get("gol")
        if not getattr(g, "att", None):
            continue
        forza = LEGHE[cod].get("forza", 0.0)
        for sq in g.squadre:
            # una squadra in due campionati (promossa/retrocessa): vale il campionato più forte
            if sq not in indice or forza > indice[sq][2]:
                indice[sq] = (g.att[sq], g.dif[sq], forza)
    return indice


def genera(percorso=None):
    DOCS.mkdir(exist_ok=True)
    percorso = percorso or str(DOCS / "pronostici.json")
    oggi = dt.datetime.now(TZ).date()
    adesso = dt.datetime.now(dt.timezone.utc)
    out, errori, avvisi = [], [], []
    geo, cache_meteo, stemmi = carica_geo(), {}, carica_stemmi()
    fix_co, fix_new = scarica_csv(FIX_CO), scarica_csv(FIX_NEW)
    quote_co = {}
    if not fix_co.empty and "Div" in fix_co:
        for _, r in fix_co.iterrows():
            quote_co[(str(r.get("Div")).strip(), str(r.get("HomeTeam")).strip(), str(r.get("AwayTeam")).strip())] = quote_riga(r)
    quote_new = {}
    if not fix_new.empty and "Country" in fix_new:
        for _, r in fix_new.iterrows():
            quote_new[(str(r.get("Country")).strip(), str(r.get("Home")).strip(), str(r.get("Away")).strip())] = quote_riga(r)
    if not token():
        avvisi.append("Manca il token di football-data.org: niente Champions League, stemmi e arbitri, "
                      "e le partite compaiono solo quando escono le quote (2-3 giorni prima)")
    modelli_per_lega, df_per_lega = {}, {}
    ordine = sorted(LEGHE, key=lambda c: bool(LEGHE[c].get("coppa")))  # le coppe per ultime
    for cod in ordine:
        info = LEGHE[cod]
        try:
            if info.get("coppa"):
                df = pd.DataFrame(columns=["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"])
                modelli = {"gol": mp.ModelloCoppa(indice_coppe(modelli_per_lega, info.get("ambito")),
                                                  info.get("ignota", -0.1))}
            else:
                df = mp.carica_dati(info)
                modelli = mp.addestra(df)
                modelli_per_lega[cod], df_per_lega[cod] = modelli, df
            ab = Abbinatore(modelli["gol"].squadre, cutoff=0.88 if info.get("coppa") else 0.78)
            partite, fonte = [], None
            if info.get("fd") and token():
                try:
                    partite, fonte = partite_da_fd(cod, info, oggi, geo), "fd"
                except Exception as e:
                    print(f"{info['nome']}: football-data.org non risponde ({e})")
            if fonte is None and info.get("espn"):
                try:
                    partite, fonte = partite_da_espn(cod, info, oggi, geo), "espn"
                except Exception as e:
                    print(f"{info['nome']}: ESPN non risponde ({e})")
            if fonte == "espn" and not partite and not info.get("coppa") and (info.get("co") or info.get("new")):
                fonte = None   # ESPN senza partite per questo campionato: provo il calendario dei CSV
            if fonte is None:
                if info.get("coppa"):
                    raise RuntimeError("calendario non disponibile")
                # campionati senza ESPN (o ESPN giù): file del calendario di football-data.co.uk
                partite, fonte = partite_da_csv(cod, info, fix_co, fix_new, oggi), "csv"
            for p in partite:
                try:
                    if fonte in ("fd", "espn"):
                        p["ch"], p["ca"] = ab.trova(p["nome_h"]), ab.trova(p["nome_a"])
                        if fonte == "espn":   # nome corto solo per le squadre note (es. "Plymouth" ≠ "Plymouth Parkway")
                            p["h"] = p["h"] if p["ch"] else p["nome_h"]
                            p["a"] = p["a"] if p["ca"] else p["nome_a"]
                        for k, st in ((p["ch"], p.get("stemma_h")), (p["ca"], p.get("stemma_a"))):
                            if k and st and (fonte == "fd" or k not in stemmi):
                                stemmi[k] = st
                        if info.get("co"):
                            q = quote_co.get((info["co"], p["ch"], p["ca"]), {})
                        elif info.get("new"):
                            q = quote_new.get((PAESE_NEW[info["new"]], p["ch"], p["ca"]), {})
                        else:
                            q = {}
                    else:
                        q = p.get("quote") or {}
                        p["stemma_h"], p["stemma_a"] = stemmi.get(p["h"]), stemmi.get(p["a"])
                        p["ch"] = p["ch"] if p["ch"] in modelli["gol"].att else None
                        p["ca"] = p["ca"] if p["ca"] in modelli["gol"].att else None
                    if p["stato"] == "programmata" and p["utc"] < adesso - dt.timedelta(minutes=110):
                        continue  # partita del calendario CSV già giocata: il risultato arriva nello storico
                    coord = p.get("coord")
                    if coord is None and info.get("paese"):   # ripiego: la città dal nome della squadra
                        coord = coordinate_nome(p.get("ch") or p["h"], info["paese"], geo)
                    p["wx"] = meteo(coord, p["utc"].replace(minute=0, second=0, microsecond=0), cache_meteo)
                    out.append(scheda(p, cod, modelli, df, q))
                except Exception as e:
                    print(f"{info['nome']}: partita {p.get('h')} - {p.get('a')} saltata ({e})")
            print(f"{nome_completo(cod)}: {len(partite)} partite ({fonte})")
        except Exception as e:
            errori.append(f"{nome_completo(cod)}: {e}")
            print(f"{nome_completo(cod)}: errore ({e})")
    salva_geo(geo)
    salva_stemmi(stemmi)
    out.sort(key=lambda x: x["ts"])
    bilancio_giocatori = None
    try:
        import giocatori
        bilancio_giocatori = giocatori.arricchisci(out, oggi, GIORNI_AVANTI)
    except Exception as e:
        print(f"Giocatori non calcolati ({e})")
    try:
        schedine = sch.arricchisci(out)
    except Exception as e:
        schedine = None
        errori.append(f"Schedine: {e}")
        print(f"Schedine non calcolate ({e})")
    if schedine is not None:
        try:
            schedine["giocatori"] = giocatori.schedina(out)
        except Exception as e:
            print(f"Schedina giocatori non calcolata ({e})")
    try:
        import storico
        storico.aggiorna(out, df_per_lega)
    except Exception as e:
        print(f"Storico non aggiornato ({e})")
    dati = {"versione": VERSIONE, "aggiornato": adesso.isoformat(),
            "campionati": [{"codice": k, "nome": nome_completo(k), "zona": v["zona"], "coppa": bool(v.get("coppa"))}
                           for k, v in LEGHE.items()],
            "partite": out, "schedine": schedine, "errori": errori, "avvisi": avvisi,
            "bilancio_giocatori": bilancio_giocatori}
    tmp = percorso + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, percorso)
    print(f"Generati {len(out)} pronostici in {len({p['lega'] for p in out})} campionati")
    return dati


if __name__ == "__main__":
    genera()
