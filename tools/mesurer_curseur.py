r"""04/12 (jeu 27093864, « le fantôme ne me suit pas ») : MESURE l'écart caméra -> aperçu de construction (le point
que le jeu va poser, lu par le fantôme) après une mise à jour du jeu. LECTURE SEULE de la mémoire du jeu.

06/12 : jeu ≥ 27093864 : le jeu ne garde plus que la CASE visée (caméra + 0x5200) et une liste de triangles autour de
la visée ; les deux se retrouvent SEULS par leur forme (memoire_curseur.chercher_case / chercher_triangles, quelques s).
Jeu lancé, monde chargé, regarder un sol ou un mur proche (rien d'autre à faire).
    py tools/mesurer_curseur.py            mesure seulement
    py tools/mesurer_curseur.py --ecrire   + écrit flameforgerGhostLayout.cursorFromCamera dans le profil de cet exe
                                           (paquet, jeu et flameforger/profils_maj/<build>/ s'il existe)
Code 0 = mesuré ; 1 = jeu / caméra / aperçu introuvable.
"""
import glob
import json
import os
import sys
import time

import memoire_curseur as mc
import memoire_jeu as mj
import version_jeu

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ecrire(ecart, case=None, triangles=None, pointeur=None):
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
            g = {'cursorFromCamera': int(ecart)}
            if case is not None and abs(case) <= 64 << 20:     # 09/12 : un écart géant change à chaque partie
                g['aimCellFromCamera'] = int(case)
            if pointeur:
                g['aimCellPointerFromCamera'] = [int(x) for x in pointeur]
            if triangles is not None:
                g['aimTrianglesFromCamera'] = [int(x) for x in triangles]
            p['flameforgerGhostLayout'] = g
            json.dump(p, open(f, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
            print('écrit :', f)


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
    case, tri = mc.ecarts_case()
    ptr = mc.pointeur_case()
    # 09/12 : une seule lecture ratée (~7 %, zone réutilisée par le jeu) faisait croire l'écart perdu -> 25 essais
    for _ in range(25):
        v = mc._case(p, mc.adr_case(p, a))
        if v is not None:
            break
        time.sleep(0.04)
    if v is not None:
        print(f'case visée : écart {hex(case)}, pointeur {[hex(x) for x in ptr] if ptr else None} : BON')
    else:
        print(f'case visée : écart {hex(case)} illisible -> recherche par la forme')
        case = mc.chercher_case(p, a)
        ptr = mc.pointeur_case()
        v = mc._case(p, mc.adr_case(p, a)) if case is not None else None
    if v is not None:
        t = mc.chercher_triangles(p, a, v, log=print)
        tri = t if t is not None else tri
        if t is None:
            print('liste de triangles introuvable : le fantôme prendra la face de la case')
        if '--ecrire' in sys.argv:
            ecrire(mc.ecart_camera(), case, tri, ptr)
        return 0
    actuel = mc.ecart_camera()
    if mc.lire_curseur(p, a + actuel) is not None:
        print(f'écart actuel {actuel} ({hex(actuel)}) : BON (aperçu lisible)')
        ecart = actuel
    else:
        print(f'écart actuel {actuel} ({hex(actuel)}) : aperçu illisible -> recherche (marteau en main, bouge la visée)')
        ecart = mc.chercher_ecart(p, a)
        if ecart is None:
            print('aperçu de construction introuvable (marteau en main ? bloc choisi ?)')
            return 1
        print(f'NOUVEL écart : {ecart} ({hex(ecart)})')
    if '--ecrire' in sys.argv:
        ecrire(ecart)
    return 0


if __name__ == '__main__':
    sys.exit(main())
