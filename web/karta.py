"""Karty strategii (backtest z wycofanymi spolkami i kosztem zaleznym od plynnosci) liczone przez src/karta_strategii.py; tu tylko odczyt."""
import os, json
from fastapi import APIRouter, HTTPException
router = APIRouter(prefix='/api/karta')
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'karty')

@router.get('/{nazwa}')
def karta(nazwa: str):
    if not nazwa.replace('_', '').isalnum(): raise HTTPException(400, 'zła nazwa')
    f = os.path.join(D, nazwa + '.json')
    if not os.path.exists(f): raise HTTPException(404, 'brak karty (jeszcze nie policzona)')
    return json.load(open(f))
