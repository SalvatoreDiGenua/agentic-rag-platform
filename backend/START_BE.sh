#!/bin/bash

source .venv/Scripts/activate

python -m uvicorn app.main:app --reload

read -p "Premi INVIO per uscire..."