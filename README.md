# agentic-rag-platform

## Formattazione prima del commit

Dalla root del progetto, dopo aver creato il virtualenv del backend, installa
gli strumenti di sviluppo e attiva l’hook Git. Su Windows:

```powershell
npm --prefix frontend ci
./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
./backend/.venv/Scripts/python.exe -m pre_commit install --install-hooks
```

Su Linux e macOS usa `backend/.venv/bin/python` al posto dell’eseguibile Windows.
L’hook usa Ruff per i file Python del backend e Prettier per i file supportati
del frontend. Quando un formatter modifica un file in stage, controlla il diff,
aggiungi la versione formattata con `git add` e ripeti il commit.

Per controllare o applicare la formattazione del backend manualmente:

```powershell
./backend/.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
./backend/.venv/Scripts/python.exe -m ruff format backend/app backend/tests
```
