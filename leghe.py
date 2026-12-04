"""Elenco di tutti i campionati coperti dall'app.

Ogni campionato può avere tre fonti:
  fd   codice su football-data.org (calendario ufficiale, risultati in diretta, arbitro).
       Serve il token gratuito FOOTBALL_DATA_TOKEN.
  co   codice dei CSV "classici" di football-data.co.uk: storico con gol, xG, tiri,
       corner, falli e cartellini. Il calendario arriva da fixtures.csv (senza token).
  new  codice dei CSV "extra" di football-data.co.uk: storico solo con i gol.
       Il calendario arriva da new_league_fixtures.csv (senza token).

  espn slug del calendario pubblico di ESPN (usato per le coppe, nessun token).

forza: quanto è forte il campionato rispetto alla media europea (scala logaritmica dei gol).
       Serve solo per le coppe, dove si affrontano squadre di campionati diversi.
"""

LEGHE = {
    # ------------------------------------------------ calendario da football-data.org
    "SA":  {"nome": "Serie A",            "paese": "IT", "zona": "Italia",      "fd": "SA",  "co": "I1",  "espn": "ita.1", "forza": 0.20},
    "PL":  {"nome": "Premier League",     "paese": "GB", "zona": "Inghilterra", "fd": "PL",  "co": "E0",  "espn": "eng.1", "forza": 0.30},
    "PD":  {"nome": "La Liga",            "paese": "ES", "zona": "Spagna",      "fd": "PD",  "co": "SP1", "espn": "esp.1", "forza": 0.22},
    "BL1": {"nome": "Bundesliga",         "paese": "DE", "zona": "Germania",    "fd": "BL1", "co": "D1",  "espn": "ger.1", "forza": 0.20},
    "FL1": {"nome": "Ligue 1",            "paese": "FR", "zona": "Francia",     "fd": "FL1", "co": "F1",  "espn": "fra.1", "forza": 0.12},
    "PPL": {"nome": "Primeira Liga",      "paese": "PT", "zona": "Portogallo",  "fd": "PPL", "co": "P1",  "espn": "por.1", "forza": 0.05},
    "DED": {"nome": "Eredivisie",         "paese": "NL", "zona": "Olanda",      "fd": "DED", "co": "N1",  "espn": "ned.1", "forza": 0.03},
    "ELC": {"nome": "Championship",       "paese": "GB", "zona": "Inghilterra", "fd": "ELC", "co": "E1",  "espn": "eng.2", "forza": -0.05},
    "BSA": {"nome": "Brasileirão",        "paese": "BR", "zona": "Brasile",     "fd": "BSA", "new": "BRA", "espn": "bra.1", "forza": -0.05},
    "CL":  {"nome": "Champions League",   "paese": None, "zona": "Europa",      "fd": "CL",  "espn": "uefa.champions", "coppa": True, "ignota": -0.05},
    # ------------------------------------------------ coppe: calendario dal sito pubblico di ESPN
    # ambito: in quali campionati cercare le squadre (None = tutti); ignota: forza di chi non è nei dati
    "EL":  {"nome": "Europa League",      "paese": None, "zona": "Europa",      "espn": "uefa.europa",      "coppa": True, "ignota": -0.10},
    "ECL": {"nome": "Conference League",  "paese": None, "zona": "Europa",      "espn": "uefa.europa.conf", "coppa": True, "ignota": -0.20},
    "CI":  {"nome": "Coppa Italia",       "paese": "IT", "zona": "Italia",      "espn": "ita.coppa_italia", "coppa": True, "ambito": "Italia", "ignota": -0.45},
    "SCI": {"nome": "Supercoppa Italiana", "paese": "IT", "zona": "Italia",     "espn": "ita.super_cup",    "coppa": True, "ambito": "Italia", "ignota": -0.20},
    "FAC": {"nome": "FA Cup",             "paese": "GB", "zona": "Inghilterra", "espn": "eng.fa",           "coppa": True, "ambito": "Inghilterra", "ignota": -0.80},
    "EFL": {"nome": "Carabao Cup",        "paese": "GB", "zona": "Inghilterra", "espn": "eng.league_cup",   "coppa": True, "ambito": "Inghilterra", "ignota": -0.60},
    "CDR": {"nome": "Copa del Rey",       "paese": "ES", "zona": "Spagna",      "espn": "esp.copa_del_rey", "coppa": True, "ambito": "Spagna", "ignota": -0.60},
    "SCE": {"nome": "Supercopa de España", "paese": "ES", "zona": "Spagna",     "espn": "esp.super_cup",    "coppa": True, "ambito": "Spagna", "ignota": -0.20},
    "DFB": {"nome": "DFB-Pokal",          "paese": "DE", "zona": "Germania",    "espn": "ger.dfb_pokal",    "coppa": True, "ambito": "Germania", "ignota": -0.50},
    "CDF": {"nome": "Coupe de France",    "paese": "FR", "zona": "Francia",     "espn": "fra.coupe_de_france", "coppa": True, "ambito": "Francia", "ignota": -0.70},
    "TDP": {"nome": "Taça de Portugal",   "paese": "PT", "zona": "Portogallo",  "espn": "por.taca.portugal", "coppa": True, "ambito": "Portogallo", "ignota": -0.55},
    "KNV": {"nome": "KNVB Beker",         "paese": "NL", "zona": "Olanda",      "espn": "ned.cup",          "coppa": True, "ambito": "Olanda", "ignota": -0.45},
    "SFA": {"nome": "Scottish Cup",       "paese": "GB", "zona": "Scozia",      "espn": "sco.tennents",     "coppa": True, "ambito": "Scozia", "ignota": -0.85},
    # ------------------------------------------------ calendario da football-data.co.uk
    "I2":  {"nome": "Serie B",            "paese": "IT", "zona": "Italia",      "co": "I2", "espn": "ita.2",  "forza": -0.20},
    "SP2": {"nome": "Segunda División",   "paese": "ES", "zona": "Spagna",      "co": "SP2", "espn": "esp.2", "forza": -0.12},
    "D2":  {"nome": "2. Bundesliga",      "paese": "DE", "zona": "Germania",    "co": "D2", "espn": "ger.2",  "forza": -0.10},
    "F2":  {"nome": "Ligue 2",            "paese": "FR", "zona": "Francia",     "co": "F2", "espn": "fra.2",  "forza": -0.20},
    "E2":  {"nome": "League One",         "paese": "GB", "zona": "Inghilterra", "co": "E2", "espn": "eng.3",  "forza": -0.25},
    "E3":  {"nome": "League Two",         "paese": "GB", "zona": "Inghilterra", "co": "E3", "espn": "eng.4",  "forza": -0.40},
    "EC":  {"nome": "National League",    "paese": "GB", "zona": "Inghilterra", "co": "EC", "espn": "eng.5",  "forza": -0.55},
    "SC0": {"nome": "Premiership",        "paese": "GB", "zona": "Scozia",      "co": "SC0", "espn": "sco.1", "forza": -0.10},
    "SC1": {"nome": "Championship",       "paese": "GB", "zona": "Scozia",      "co": "SC1", "espn": "sco.2", "forza": -0.40},
    "SC2": {"nome": "League One",         "paese": "GB", "zona": "Scozia",      "co": "SC2", "espn": "sco.3", "forza": -0.55},
    "SC3": {"nome": "League Two",         "paese": "GB", "zona": "Scozia",      "co": "SC3", "espn": "sco.4", "forza": -0.65},
    "B1":  {"nome": "Pro League",         "paese": "BE", "zona": "Belgio",      "co": "B1", "espn": "bel.1",  "forza": 0.02},
    "T1":  {"nome": "Süper Lig",          "paese": "TR", "zona": "Turchia",     "co": "T1", "espn": "tur.1",  "forza": 0.00},
    "G1":  {"nome": "Super League",       "paese": "GR", "zona": "Grecia",      "co": "G1", "espn": "gre.1",  "forza": -0.08},
    "AUT": {"nome": "Bundesliga",         "paese": "AT", "zona": "Austria",     "new": "AUT", "espn": "aut.1", "forza": -0.05},
    "SWZ": {"nome": "Super League",       "paese": "CH", "zona": "Svizzera",    "new": "SWZ", "espn": "sui.1", "forza": -0.05},
    "DNK": {"nome": "Superliga",          "paese": "DK", "zona": "Danimarca",   "new": "DNK", "espn": "den.1", "forza": -0.08},
    "NOR": {"nome": "Eliteserien",        "paese": "NO", "zona": "Norvegia",    "new": "NOR", "espn": "nor.1", "forza": -0.12},
    "SWE": {"nome": "Allsvenskan",        "paese": "SE", "zona": "Svezia",      "new": "SWE", "espn": "swe.1", "forza": -0.15},
    "FIN": {"nome": "Veikkausliiga",      "paese": "FI", "zona": "Finlandia",   "new": "FIN", "espn": "fin.1", "forza": -0.40},
    "POL": {"nome": "Ekstraklasa",        "paese": "PL", "zona": "Polonia",     "new": "POL", "forza": -0.15},
    "ROU": {"nome": "Liga I",             "paese": "RO", "zona": "Romania",     "new": "ROU", "espn": "rou.1", "forza": -0.25},
    "RUS": {"nome": "Premier Liga",       "paese": "RU", "zona": "Russia",      "new": "RUS", "espn": "rus.1", "forza": -0.10},
    "IRL": {"nome": "Premier Division",   "paese": "IE", "zona": "Irlanda",     "new": "IRL", "espn": "irl.1", "forza": -0.50},
    "ARG": {"nome": "Liga Profesional",   "paese": "AR", "zona": "Argentina",   "new": "ARG", "espn": "arg.1", "forza": -0.10},
    "MEX": {"nome": "Liga MX",            "paese": "MX", "zona": "Messico",     "new": "MEX", "espn": "mex.1", "forza": -0.15},
    "USA": {"nome": "MLS",                "paese": "US", "zona": "Stati Uniti", "new": "USA", "espn": "usa.1", "forza": -0.15},
    "JPN": {"nome": "J1 League",          "paese": "JP", "zona": "Giappone",    "new": "JPN", "espn": "jpn.1", "forza": -0.15},
    "CHN": {"nome": "Super League",       "paese": "CN", "zona": "Cina",        "new": "CHN", "espn": "chn.1", "forza": -0.35},
}

# Nome del paese nella colonna "Country" dei file "new" di football-data.co.uk
PAESE_NEW = {
    "ARG": "Argentina", "AUT": "Austria", "BRA": "Brazil", "CHN": "China", "DNK": "Denmark",
    "FIN": "Finland", "IRL": "Ireland", "JPN": "Japan", "MEX": "Mexico", "NOR": "Norway",
    "POL": "Poland", "ROU": "Romania", "RUS": "Russia", "SWE": "Sweden", "SWZ": "Switzerland",
    "USA": "USA",
}


def nome_completo(cod):
    """Es. 'Championship (Scozia)': serve quando due campionati hanno lo stesso nome."""
    info = LEGHE[cod]
    omonimi = sum(1 for v in LEGHE.values() if v["nome"] == info["nome"])
    return f"{info['nome']} ({info['zona']})" if omonimi > 1 else info["nome"]
