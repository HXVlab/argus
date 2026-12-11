"""Powiadomienia e-mail (opcjonalne). W wersji publicznej wylaczone: wyslij() nic nie robi.
Aby wlaczyc, zaimplementuj wysylke (np. SMTP z konfiguracji w zmiennych srodowiskowych)."""
def cfg():
    return {'wlacz': False, 'do': None}
def wyslij(temat, tekst, force=False):
    return False, 'wylaczone'
