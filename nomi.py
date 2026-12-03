"""Abbinamento dei nomi delle squadre tra football-data.org e i CSV di football-data.co.uk."""
import difflib
import re
import unicodedata

# ---------------------------------------------------------------- nomi squadre
STOP = {"fc", "cf", "ac", "as", "ssc", "ss", "us", "afc", "acf", "sc", "ud", "rc", "rcd", "cd",
        "ca", "sv", "fsv", "vfb", "vfl", "tsg", "fk", "cfc", "bc", "ssd", "spa", "calcio",
        "club", "de", "del", "la", "cr", "ec", "se", "rj", "mg", "sp", "pr", "rs", "fbpa", "sad", "olympique", "stade", "ogc", "aj", "sco", "losc"}


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(t for t in s.split() if t not in STOP and not t.isdigit())


# nome su football-data.org -> nome nel CSV di football-data.co.uk (i casi non ovvi)
ALIAS_RAW = {
    # Serie A
    "FC Internazionale Milano": "Inter", "Hellas Verona FC": "Verona",
    "Torino FC": "Torino", "Atalanta BC": "Atalanta", "Genoa CFC": "Genoa",
    "AC Monza": "Monza", "Frosinone Calcio": "Frosinone", "Venezia FC": "Venezia",
    "US Salernitana 1919": "Salernitana", "US Lecce": "Lecce", "Empoli FC": "Empoli",
    "ACF Fiorentina": "Fiorentina", "SS Lazio": "Lazio", "AS Roma": "Roma",
    "SSC Napoli": "Napoli", "AC Milan": "Milan", "Juventus FC": "Juventus",
    "Bologna FC 1909": "Bologna", "Udinese Calcio": "Udinese", "Cagliari Calcio": "Cagliari",
    "Parma Calcio 1913": "Parma", "Como 1907": "Como",
    # Premier League
    "Manchester United FC": "Man United", "Manchester City FC": "Man City",
    "Nottingham Forest FC": "Nott'm Forest", "Wolverhampton Wanderers FC": "Wolves",
    "West Bromwich Albion FC": "West Brom", "Tottenham Hotspur FC": "Tottenham",
    "Leicester City FC": "Leicester", "Sheffield United FC": "Sheffield United",
    "Newcastle United FC": "Newcastle", "West Ham United FC": "West Ham",
    "Aston Villa FC": "Aston Villa", "Brighton & Hove Albion FC": "Brighton",
    "Crystal Palace FC": "Crystal Palace", "Brentford FC": "Brentford",
    "Fulham FC": "Fulham", "Chelsea FC": "Chelsea", "Arsenal FC": "Arsenal",
    "Liverpool FC": "Liverpool", "Everton FC": "Everton",
    # La Liga
    "Club Atlético de Madrid": "Ath Madrid", "Athletic Club": "Ath Bilbao",
    "Real Betis Balompié": "Betis", "Real Sociedad de Fútbol": "Sociedad",
    "Rayo Vallecano de Madrid": "Vallecano", "RC Celta de Vigo": "Celta",
    "RCD Espanyol de Barcelona": "Espanol", "Deportivo Alavés": "Alaves",
    "Girona FC": "Girona", "UD Las Palmas": "Las Palmas",
    # Bundesliga
    "FC Bayern München": "Bayern Munich", "Borussia Mönchengladbach": "M'gladbach",
    "Eintracht Frankfurt": "Ein Frankfurt", "1. FC Köln": "FC Koln", "Hamburger SV": "Hamburg",
    "Bayer 04 Leverkusen": "Leverkusen", "RB Leipzig": "RB Leipzig",
    "Borussia Dortmund": "Dortmund", "VfL Wolfsburg": "Wolfsburg",
    "SC Freiburg": "Freiburg", "TSG 1899 Hoffenheim": "Hoffenheim",
    "SV Werder Bremen": "Werder Bremen", "FC Augsburg": "Augsburg",
    "1. FC Union Berlin": "Union Berlin", "VfB Stuttgart": "Stuttgart",
    # Ligue 1
    "Paris Saint-Germain FC": "Paris SG", "Olympique Lyonnais": "Lyon",
    "AS Saint-Étienne": "St Etienne", "Stade Brestois 29": "Brest",
    "Stade Rennais FC 1901": "Rennes", "Olympique de Marseille": "Marseille",
    "LOSC Lille": "Lille", "AS Monaco FC": "Monaco", "RC Lens": "Lens",
    # Primeira Liga (Portugal)
    "Sporting CP": "Sporting CP", "FC Porto": "Porto", "SL Benfica": "Benfica",
    "SC Braga": "Braga", "Vitória SC": ("Vitoria", "Guimaraes"),
    # Eredivisie (Netherlands)
    "AFC Ajax": "Ajax", "PSV Eindhoven": "PSV", "Feyenoord": "Feyenoord",
    "AZ Alkmaar": "AZ", "FC Twente": "Twente", "FC Utrecht": "Utrecht",
    # Championship (England - E1)
    "Leeds United FC": "Leeds", "Sunderland AFC": "Sunderland",
    "Sheffield Wednesday FC": "Sheffield Weds", "Middlesbrough FC": "Middlesbrough",
    "Coventry City FC": "Coventry", "Norwich City FC": "Norwich",
    "Swansea City AFC": "Swansea", "Queens Park Rangers FC": "QPR",
    "Bristol City FC": "Bristol City", "Cardiff City FC": "Cardiff",
    "Millwall FC": "Millwall", "Watford FC": "Watford",
    "Stoke City FC": "Stoke", "Plymouth Argyle FC": "Plymouth",
    "Preston North End FC": "Preston", "Burnley FC": "Burnley",
    "Hull City AFC": "Hull", "Derby County FC": "Derby",
    "Portsmouth FC": "Portsmouth", "Oxford United FC": "Oxford",
    # Brasileirao (football-data.org -> file BRA)
    "CA Mineiro": "Atletico-MG", "Clube Atlético Mineiro": "Atletico-MG",
    "Red Bull Bragantino": "Bragantino", "São Paulo FC": "Sao Paulo",
    "Grêmio FBPA": "Gremio", "SC Internacional": "Internacional", "CR Vasco da Gama": "Vasco",
    "Ceará SC": "Ceara", "EC Vitória": ("Vitoria", "Guimaraes"), "Sport Club do Recife": "Sport Recife",
    "CA Paranaense": "Athletico-PR", "Clube Atlético Paranaense": "Athletico-PR",
    # Coppe europee: nomi di football-data.org -> CSV
    "Sporting Clube de Portugal": "Sp Lisbon", "Sporting CP": "Sp Lisbon",
    "Club Brugge KV": "Club Brugge", "Royal Union Saint-Gilloise": "St. Gilloise",
    "Galatasaray SK": "Galatasaray", "Fenerbahçe SK": "Fenerbahce",
    "Olympiacos FC": "Olympiakos", "PAE Olympiakos SFP": "Olympiakos",
    "Celtic FC": "Celtic", "Rangers FC": "Rangers", "FK Bodø/Glimt": "Bodo/Glimt",
    "SK Slavia Praha": "Slavia Prague", "FC København": "FC Copenhagen",
    "Paphos FC": "Pafos", "FC Kairat": "Kairat",
    # nomi usati da ESPN (coppe nazionali ed europee)
    "Internazionale": "Inter", "FC Cologne": "FC Koln", "Deportivo": "La Coruna",
    "Fortuna Sittard": "For Sittard", "Feyenoord Rotterdam": "Feyenoord", "Ajax Amsterdam": "Ajax",
    "Atlético Madrid": "Ath Madrid", "Manchester City": "Man City", "Manchester United": "Man United",
    "Paris Saint-Germain": "Paris SG", "F.C. København": "FC Copenhagen", "Nottingham Forest": "Nott'm Forest",
    "Wolverhampton Wanderers": "Wolves", "Sheffield Wednesday": "Sheffield Weds", "Queens Park Rangers": "QPR",
    "Brighton & Hove Albion": "Brighton", "West Bromwich Albion": "West Brom", "Athletic Club": "Ath Bilbao",
    "Sporting Gijón": "Sp Gijon", "Olympiacos": "Olympiakos", "Union St.-Gilloise": "St. Gilloise",
    "Hamarkameratene": ("HamKam", "Ham-Kam"), "RC Celta Fortuna": "Celta B", "Real Sociedad II": "Sociedad B",
    "Peterborough United": "Peterboro", "Heart of Midlothian": "Hearts", "LAFC": "Los Angeles FC",
    "Guadalajara": "Guadalajara Chivas", "Urawa Red Diamonds": "Urawa Reds", "Amed SFK": "Amedspor",
    "Istanbul Basaksehir": "Buyuksehyr", "Erzurum BB": "Erzurumspor", "Inverness Caledonian Thistle": "Inverness C",
    "AGF": "Aarhus", "Brøndby IF": "Brondby", "Sønderjyske Fodbold": "Sonderjyske", "NEC": "Nijmegen",
    "NEC Nijmegen": "Nijmegen", "PSV": "PSV Eindhoven", "Vitória Sport Clube": ("Guimaraes", "Vitoria"),
    "Vitória SC Guimarães": ("Guimaraes", "Vitoria"), "Vitória Guimarães": ("Guimaraes", "Vitoria"), "AZ": ("AZ Alkmaar", "AZ"), "Rapid Vienna": "SK Rapid",
    "Austria Lustenau": "A. Lustenau", "Austria Vienna": "Austria Vienna", "Slavia Praha": "Slavia Prague",
    # omonimi da NON abbinare (squadre dilettanti o di serie minori senza dati)
    "Plymouth Parkway": None, "FC Eindhoven": None, "Sant Andreu": None, "Inter D'Escaldes": None,
    "Inter Club d'Escaldes": None, "RKAV Volendam": None, "Real Madrid Castilla": None, "Barcelona Atlètic": None,
}
ALIAS = {norm(k): v for k, v in ALIAS_RAW.items()}
# parole che indicano una squadra B, giovanile o dilettantistica (mai abbinare al club maggiore)
MINORI = {"rkav", "jong", "ii", "iii", "u19", "u21", "u23", "reserves", "amateurs", "youth"}


class Abbinatore:
    """Trova il nome CSV di una squadra a partire dal nome usato da football-data.org."""

    def __init__(self, nomi_csv, cutoff=0.78):
        self.nomi = list(nomi_csv)
        self.cutoff = cutoff
        self.norm = {norm(x): x for x in self.nomi if norm(x)}

    def trova(self, nome_fd):
        k = norm(nome_fd)
        if k in self.norm:
            return self.norm[k]
        if k in ALIAS:
            a = ALIAS[k]
            for x in (a if isinstance(a, tuple) else (a,)):
                if x is None or x in self.nomi:   # None = omonimo da non abbinare
                    return x
        parole = set(k.split())
        if parole & MINORI:   # squadre B, giovanili, dilettanti: non assomigliano al club omonimo
            return None
        cand = [(len(n.split()), x) for n, x in self.norm.items() if set(n.split()) <= parole]
        if cand:
            return max(cand)[1]
        m = difflib.get_close_matches(k, list(self.norm), n=1, cutoff=self.cutoff)
        return self.norm[m[0]] if m else None


