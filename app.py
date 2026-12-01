"""Server locale (facoltativo): serve il sito della cartella docs e ricalcola i pronostici
ogni 3 ore. Online non serve: ci pensa GitHub Actions (vedi README.md).
Avvio:  uvicorn app:app --reload   poi apri http://127.0.0.1:8000"""
import os
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


BASE = Path(__file__).parent
OGNI_SECONDI = 3 * 3600
blocco = threading.Lock()


def aggiorna():
    """Un solo aggiornamento alla volta. Se fallisce, resta il file precedente."""
    if not blocco.acquire(blocking=False):
        return
    try:  # processo separato: usa sempre il codice più recente e non blocca il server
        subprocess.run([sys.executable, "calendario.py"], cwd=BASE, check=True)
    except Exception as e:
        print("Aggiornamento fallito:", e)
    finally:
        blocco.release()


def ciclo():
    if os.environ.get("GIA_AGGIORNATO") == "1":   # avvia.bat ha appena calcolato i pronostici
        time.sleep(OGNI_SECONDI)
    while True:
        aggiorna()
        time.sleep(OGNI_SECONDI)


@asynccontextmanager
async def lifespan(app):
    threading.Thread(target=ciclo, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/api/aggiorna")
def richiedi_aggiornamento():
    if not blocco.locked():
        threading.Thread(target=aggiorna, daemon=True).start()
    return {"in_corso": True}


app.mount("/", StaticFiles(directory=BASE / "docs", html=True))
