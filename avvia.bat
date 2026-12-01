@echo off
chcp 65001 >nul
title Fischio - pronostici
cd /d "%~dp0"
echo.
echo  ==============================================
echo    FISCHIO - avvio sul PC
echo  ==============================================
echo.
set PY=python
where python >nul 2>nul || set PY=py
%PY% --version >nul 2>nul || (echo  Python non trovato: installalo da python.org e spunta "Add python.exe to PATH". & pause & exit /b)
if exist token.txt set /p FOOTBALL_DATA_TOKEN=<token.txt
if not defined FOOTBALL_DATA_TOKEN echo  Nota: senza token.txt mancano Champions League, stemmi e le partite oltre 2-3 giorni.
echo.
echo  1/3  Controllo le librerie...
%PY% -m pip install -q -r requirements.txt
echo  2/3  Scarico i dati di oggi e calcolo i pronostici (3-6 minuti la prima volta)...
echo.
%PY% calendario.py
echo.
echo  3/3  Apro il sito: http://127.0.0.1:8000
echo  Per chiudere Fischio chiudi questa finestra.
set GIA_AGGIORNATO=1
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
%PY% -m uvicorn app:app --port 8000
pause
