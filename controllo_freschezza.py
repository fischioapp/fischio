"""Dice al workflow se i dati sul sito sono già abbastanza freschi da saltare il ricalcolo.

Il workflow parte più volte all'ora (GitHub a volte salta o ritarda i lavori programmati):
se l'ultimo aggiornamento pubblicato ha meno di SOGLIA_MIN minuti, il giro si ferma subito.
Scrive "fresco=true" o "fresco=false" nel file di uscita del workflow.
"""
import datetime as dt
import json
import os
import urllib.request

SOGLIA_MIN = 40


def main():
    fresco = False
    try:
        if os.environ.get("EVENTO") == "schedule":
            url = f"https://{os.environ['PROPRIETARIO']}.github.io/{os.environ['REPO']}/pronostici.json?t={int(dt.datetime.now().timestamp())}"
            req = urllib.request.Request(url, headers={"User-Agent": "fischio-controllo", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=60) as r:
                agg = json.load(r)["aggiornato"]
            eta = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(agg)
            fresco = eta < dt.timedelta(minutes=SOGLIA_MIN)
            print(f"Ultimo aggiornamento {agg}: {int(eta.total_seconds() // 60)} minuti fa, fresco={fresco}")
    except Exception as e:
        print(f"Controllo non riuscito ({e}): si ricalcola per sicurezza")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"fresco={'true' if fresco else 'false'}\n")


if __name__ == "__main__":
    main()
