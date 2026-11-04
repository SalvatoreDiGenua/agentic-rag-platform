#!/bin/bash

cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
source .venv/Scripts/activate || exit 1

python -m uvicorn app.main:app --reload --reload-dir app

read -p "Premi INVIO per uscire..."
