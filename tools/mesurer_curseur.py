r"""04/12 (jeu 27093864, « le fantôme ne me suit pas ») : MESURE l'écart caméra -> aperçu de construction (le point
que le jeu va poser, lu par le fantôme) après une mise à jour du jeu. LECTURE SEULE de la mémoire du jeu.

Jeu lancé, monde chargé, MARTEAU en main (mode construction, un bloc choisi) ; pendant la mesure (≤ 90 s), bouger la
visée de temps en temps (la bonne structure est celle qui suit la visée).
    py tools/mesurer_curseur.py            mesure seulement
    py tools/mesurer_curseur.py --ecrire   + écrit flameforgerGhostLayout.cursorFromCamera dans le profil de cet exe
                                           (paquet, jeu et flameforger/profils_maj/<build>/ s'il existe)
Code 0 = mesuré ; 1 = jeu / caméra / aperçu introuvable.
"""
import glob
import json
import os
import sys

import memoire_curseur as mc
import memoire_jeu as mj
import version_jeu

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ecrire(ecart):
    e = version_jeu.etat()
    if not e['connu']:
        print('profil de cet exe introuvable : rien écrit')
        return
    dossiers = [os.path.join(RACINE, 'flameforger', 'paquet', 'flameforger', 'runtime', 'profiles'),
                os.path.join(e['jeu'], 'flameforger', 'runtime', 'profiles'),
                os.path.join(RACINE, 'flameforger', 'profils_maj')]
    for d in dossiers:
        for f in glob.glob(os.path.join(d, '**', '*.json'), recursive=True):
            try:
                p = json.load(open(f, encoding='utf-8'))
            except Exception:
                continue
            if not isinstance(p, dict) or str((p.get('image') or {}).get('sha256', '')).lower() != e['sha']:
                continue
            p['flameforgerGhostLayout'] = {'cursorFromCamera': int(ecart)}
            json.dump(p, open(f, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
            print('écrit :', f)


def chercher_sur_visee(p, a, cam, duree=60.0):
    """04/12 (jeu 27093864 : mc.trouver_curseur, motif [a, a, 0, 0], ne la trouvait plus) : TOUS les triplets de
    floats sur la ligne de visée (mc.chercher, ~100 s), puis ceux qui RESTENT sur la visée et bougent avec elle pendant
    `duree` s ; gagnant = meilleur score parmi ceux qui ont la forme du curseur (mc.lire_curseur : point, normale
    unitaire à +20 o). Méthode qui a trouvé caméra − 0x10040 le 04/12 (score 114 / 119)."""
    import time
    import numpy as np
    af, _ = mc.chercher(p, cam, log=print)
    score, avant = {int(x): 0 for x in af}, {}
    fin = time.time() + duree
    while time.time() < fin and score:
        cam = mj.lire_camera(p, a)
        if cam is None:
            return None
        for x in list(score):
            b = p.lire(x, 12)
            P = np.frombuffer(b, dtype=np.float32).astype(np.float64) if b and len(b) == 12 else None
            if P is None or not np.all(np.isfinite(P)):
                del score[x]
                continue
            if not mc.sur_la_visee(P[None, :], cam, 2.0, 60.0)[0]:
                score[x] -= 1
                if score[x] < -8:
                    del score[x]
                    continue
            elif x in avant and np.linalg.norm(P - avant[x]) > 0.3:
                score[x] += 1
            avant[x] = P
        time.sleep(0.25)
    bons = sorted(((s, x) for x, s in score.items() if s >= 6 and mc.lire_curseur(p, x) is not None), reverse=True)
    for s, x in bons[:5]:
        print(f'  candidat {hex(x)} score {s} écart {x - a}')
    return bons[0][1] if bons else None


def main():
    mj.priorite_basse()
    pid = mj.trouver_pid()
    if not pid:
        print('Enshrouded n\'est pas lancé')
        return 1
    p = mj.Processus(pid)
    a = mj.camera(p, log=print)
    cam = mj.lire_camera(p, a) if a else None
    if cam is None:
        print('caméra introuvable (monde chargé ?)')
        return 1
    actuel = mc.ecart_camera()
    if mc.lire_curseur(p, a + actuel) is not None:
        print(f'écart actuel {actuel} ({hex(actuel)}) : BON (aperçu lisible)')
        ecart = actuel
    else:
        print(f'écart actuel {actuel} ({hex(actuel)}) : aperçu illisible -> recherche (marteau en main, bouge la visée)')
        c = chercher_sur_visee(p, a, cam)
        if not c:
            print('aperçu de construction introuvable (marteau en main ? bloc choisi ?)')
            return 1
        ecart = c - a
        print(f'NOUVEL écart : {ecart} ({hex(ecart)})')
    if '--ecrire' in sys.argv:
        ecrire(ecart)
    return 0


if __name__ == '__main__':
    sys.exit(main())
