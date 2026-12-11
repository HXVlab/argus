"""Badanie zdarzen ESPI/EBI (wynik miesiecznego przebiegu src/badanie_zdarzen.py). Tylko odczyt gotowego pliku."""
import os, json
from fastapi import APIRouter, HTTPException
router = APIRouter(prefix='/api/zdarzenia')
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dane', 'wyniki')

@router.get('')
def zdarzenia():
    f = os.path.join(D, 'zdarzenia_e1.json')
    if not os.path.exists(f): raise HTTPException(404, 'badanie jeszcze nie policzone')
    d = json.load(open(f)); p = os.path.join(D, 'zdarzenia_e1.poprzedni.json'); prev = {}
    if os.path.exists(p):
        for r in json.load(open(p))['wyniki']:
            prev[(r['rynek'], r['grupa'], r['plynnosc'])] = (r.get('10') or {}).get('srednia')
        d['poprzedni_czas'] = json.load(open(p))['czas']
    for r in d['wyniki']: r['h10_poprzednio'] = prev.get((r['rynek'], r['grupa'], r['plynnosc']))
    return d

@router.get('/raporty')
def raporty():
    f = os.path.join(D, 'raporty.json')
    if not os.path.exists(f): raise HTTPException(404, 'badanie jeszcze nie policzone')
    return json.load(open(f))
