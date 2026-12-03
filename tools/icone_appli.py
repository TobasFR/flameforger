"""Icône de l'appli Flameforger : une FLAMME (demande, 01/12/2026), dessinée ici en Python pur (pas de PIL).

py tools/icone_appli.py   -> tools/data/icone_appli/flamme_<taille>.png (fenêtres du menu, barre des tâches)
appliquer(root)           -> icône de toutes les fenêtres Tk du processus + identité propre dans la barre des tâches
                             (sinon Windows y montre l'icône de pythonw.exe)
"""
import math
import os
import struct
import zlib

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, 'tools', 'data', 'icone_appli')
TAILLES = (16, 32, 48, 64, 256)


# ---------------------------------------------------------------- dessin (coordonnées : x vers la droite, y vers le
# haut, la flamme tient dans [-1, 1] ; bas arrondi, pointe en haut légèrement penchée, flamme intérieure plus claire)
def _flamme(x, y, base, rayon, pointe, pench, dx=0.0, onde=0.0):
    """vrai si (x, y) est dans une flamme : disque (dx, base, rayon) + langue qui s'affine jusqu'à `pointe`, penchée
    de `pench` et ondulée de `onde` (forme en S)"""
    x -= dx
    if x * x + (y - base) ** 2 <= rayon * rayon:
        return True
    if base <= y <= pointe:
        t = (y - base) / (pointe - base)                    # 0 en bas, 1 à la pointe
        demi = rayon * (1 - t) ** 1.5 * (1 + 0.15 * math.sin(t * math.pi))
        centre = pench * t * t + onde * math.sin(t * math.pi * 2)
        return abs(x - centre) <= demi
    return False


def _feu(x, y, k=1.0):
    """silhouette complète (k < 1 : réduite vers le bas, pour le liseré) : flamme centrale + 2 langues sur les côtés"""
    return (_flamme(x, y, -0.45, 0.50 * k, 0.98, 0.10, 0.0, -0.07)
            or _flamme(x, y, -0.50, 0.30 * k, 0.40, -0.40, -0.30, 0.03)
            or _flamme(x, y, -0.52, 0.27 * k, 0.22, 0.38, 0.30, -0.03))


def _couleur(y, haut, bas, c0, c1):
    t = min(1.0, max(0.0, (y - bas) / (haut - bas)))
    return tuple(a + (b - a) * t for a, b in zip(c0, c1))


def dessiner(n, ss=4):
    """image n × n RGBA (octets, lignes du haut vers le bas)"""
    out = bytearray(n * n * 4)
    bord = 1.6 / n * 1.6 if n <= 48 else 0.0               # liseré sombre : lisible sur fond clair aux petites tailles
    for py_ in range(n):
        for px in range(n):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(ss):
                for sx in range(ss):
                    x = ((px + (sx + 0.5) / ss) / n) * 2 - 1
                    y = 1 - ((py_ + (sy + 0.5) / ss) / n) * 2
                    x *= 1.08
                    y = y * 1.08 + 0.02
                    if _feu(x, y):
                        if _flamme(x, y, -0.60, 0.27, 0.30, 0.05, 0.0, -0.03):      # cœur : jaune -> blanc chaud
                            c = _couleur(y, 0.3, -0.85, (255, 214, 92), (255, 248, 220))
                        elif _flamme(x, y, -0.52, 0.40, 0.66, 0.08, 0.0, -0.05):    # milieu : orange -> jaune
                            c = _couleur(y, 0.7, -0.9, (255, 150, 40), (255, 200, 64))
                        else:                                                       # dehors : rouge-orangé
                            c = _couleur(y, 0.95, -0.95, (190, 48, 16), (252, 112, 30))
                        a = 1.0
                    elif bord and _feu(x * (1 - bord), (y + 0.45) * (1 - bord) - 0.45):
                        c, a = (90, 24, 6), 1.0
                    else:
                        continue
                    acc[0] += c[0] * a
                    acc[1] += c[1] * a
                    acc[2] += c[2] * a
                    acc[3] += a
            k = (py_ * n + px) * 4
            if acc[3]:
                out[k:k + 4] = bytes([round(acc[0] / acc[3]), round(acc[1] / acc[3]), round(acc[2] / acc[3]),
                                      round(255 * acc[3] / (ss * ss))])
    return bytes(out)


# ---------------------------------------------------------------- fichiers
def png(n, rgba):
    def bloc(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    brut = b''.join(b'\x00' + rgba[y * n * 4:(y + 1) * n * 4] for y in range(n))
    return (b'\x89PNG\r\n\x1a\n' + bloc(b'IHDR', struct.pack('>IIBBBBB', n, n, 8, 6, 0, 0, 0))
            + bloc(b'IDAT', zlib.compress(brut, 9)) + bloc(b'IEND', b''))


def construire(log=print):
    os.makedirs(DOSSIER, exist_ok=True)
    for n in TAILLES:
        with open(os.path.join(DOSSIER, f'flamme_{n}.png'), 'wb') as f:
            f.write(png(n, dessiner(n)))
    log(f'icône flamme : {len(TAILLES)} tailles -> {DOSSIER}')


# ---------------------------------------------------------------- utilisation
_photos = []


def appliquer(root):
    """icône flamme sur toutes les fenêtres Tk de ce processus + identité propre dans la barre des tâches"""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Flameforger.Appli')
    except Exception:
        pass
    try:
        import tkinter as tk
        ph = [tk.PhotoImage(master=root, file=os.path.join(DOSSIER, f'flamme_{n}.png'))
              for n in (256, 64, 48, 32, 16) if os.path.exists(os.path.join(DOSSIER, f'flamme_{n}.png'))]
        if ph:
            root.iconphoto(True, *ph)
            _photos.extend(ph)                     # gardées : sinon Tk perd les images
    except Exception:
        pass


if __name__ == '__main__':
    construire()
