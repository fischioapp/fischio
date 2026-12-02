# Fischio · pronostici calcio

App web di pronostici statistici su circa 40 campionati, pensata per il telefono.
Si aggiorna da sola ogni ora sui server di GitHub: il computer può restare spento.

## Com'è fatta la cartella

| File / cartella | A cosa serve |
|---|---|
| `docs/` | Il sito: `index.html`, icone, app installabile, e i dati che legge (`pronostici.json`, `storico.json`, `backtest.json`) |
| `leghe.py` | L'elenco dei campionati e da dove arrivano i dati |
| `modello_pronostici.py` | Il modello statistico (Poisson + xG + correzione sui risultati bassi) |
| `calendario.py` | Raccoglie le partite dei prossimi 7 giorni e scrive `docs/pronostici.json` |
| `schedine.py` | Consigli per partita, MyCombo, multiple, scalata |
| `storico.py` | Bilancio: salva i pronostici e li confronta coi risultati veri |
| `backtest.py` | Prova del modello sulle partite passate (sezione "Affidabilità") |
| `nomi.py` | Abbina i nomi delle squadre tra le varie fonti |
| `.github/workflows/aggiorna.yml` | L'aggiornamento automatico ogni ora |
| `app.py` | Solo per provare in locale sul PC (facoltativo) |
| `_vecchia_versione/` | La versione precedente, conservata per sicurezza (si può cancellare) |

## Metterla online gratis (una volta sola, ~10 minuti)

1. **Account GitHub**: registrati gratis su github.com.
2. **Nuovo repository**: in alto a destra `+` → *New repository*. Nome: `fischio`. Lascialo **Public**. *Create repository*.
3. **Carica i file**: nella pagina del repository clicca *uploading an existing file* e trascina dentro **tutto il contenuto** di questa cartella (tranne `_vecchia_versione` e `_lavoro`). Poi *Commit changes*.
   - Controlla che ci sia la cartella `.github/workflows`. Se manca: *Add file* → *Create new file*, come nome scrivi `.github/workflows/aggiorna.yml` e incolla il contenuto del file.
4. **Token del calendario** (serve per Champions League, stemmi, arbitri, risultati in diretta e per vedere tutta la settimana di Serie A e degli altri big; senza token gli altri campionati funzionano lo stesso):
   *Settings* → *Secrets and variables* → *Actions* → *New repository secret*. Nome: `FOOTBALL_DATA_TOKEN`. Valore: la tua chiave gratuita di football-data.org.
5. **Attiva il sito**: *Settings* → *Pages* → alla voce *Source* scegli **GitHub Actions**.
6. **Primo aggiornamento**: scheda *Actions* → *Aggiorna pronostici* → *Run workflow*. Dopo 5-15 minuti il sito è online.
7. **Sul telefono** apri `https://TUO-NOME-UTENTE.github.io/fischio/`:
   - **Android (Chrome)**: menu ⋮ → *Installa app* (o *Aggiungi a schermata Home*).
   - **iPhone (Safari)**: tasto Condividi → *Aggiungi alla schermata Home*.

Da quel momento l'app si aggiorna da sola ogni ora, anche col computer spento.

## Provarla sul PC (facoltativo)

```
pip install -r requirements.txt
set FOOTBALL_DATA_TOKEN=la_tua_chiave      (Windows)
python calendario.py                        ricalcola i pronostici una volta
uvicorn app:app --reload                    apri http://127.0.0.1:8000
```

## Da dove arrivano i dati

- **football-data.org** (token gratuito): calendario, arbitri e risultati in diretta di Serie A, Premier, Liga, Bundesliga, Ligue 1, Primeira Liga, Eredivisie, Championship, Brasileirão e Champions League.
- **football-data.co.uk** (gratis, senza token): storico con gol, xG, tiri, corner, falli e cartellini; calendario e quote medie di tutti gli altri campionati.
- **ESPN** (calendario pubblico, senza token): coppe nazionali (Coppa Italia, Supercoppa, FA Cup, Carabao Cup, Copa del Rey, Supercopa, DFB-Pokal, Coupe de France, Taça de Portugal, KNVB Beker, Scottish Cup), Europa e Conference League, e il calendario completo della settimana dei campionati minori.
- **open-meteo.com**: meteo allo stadio.

Nelle coppe le squadre di serie diverse vengono confrontate con la forza del loro campionato; le squadre dilettanti
senza dati vengono stimate come squadre di categoria inferiore.

## Quanto è affidabile

Nel backtest su oltre 4.000 partite (stagione 2025/26) il modello indovina l'esito 1X2 circa una volta su due
(bookmaker: 52-53%) e circa 7 volte su 10 quando dà una favorita al 60% o più. Puntare dove il modello
"batte" la quota del bookmaker avrebbe fatto **perdere** circa il 17%: per questo l'app non propone più le
"giocate di valore". Le percentuali sono stime, non certezze. Gioca responsabilmente.

<!-- rebuild 1796211902 -->
<!-- r1796219020 -->
