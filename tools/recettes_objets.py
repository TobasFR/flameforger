"""Catalogue des objets posables pour Flameforger léger (runtime\\recettes-objets.txt).

Le moteur natif ne retire un objet (annulation) que si son itemId est dans ce catalogue :
boîte de pose (placementAABBmin / max, en m) et matériau de retour (materialFeedbackId), lus dans les
ItemInfo du jeu extraits (kfc/items/ItemInfo). Une ligne par itemId :
  itemId<TAB>minx<TAB>miny<TAB>minz<TAB>maxx<TAB>maxy<TAB>maxz<TAB>feedback
À refaire après une mise à jour du jeu (avec le contrat ECS).

py tools/recettes_objets.py [-o flameforger/paquet/flameforger/runtime/recettes-objets.txt]
"""
import argparse
import glob
import json
import math
import os

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SORTIE = os.path.join(RACINE, 'flameforger', 'paquet', 'flameforger', 'runtime', 'recettes-objets.txt')


def _id(v):
    if isinstance(v, dict):
        v = v.get('value', v.get('id'))
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _feedback(eq):
    for col in eq.get('placementColliders') or []:
        for ent in col.get('dataArray') or []:
            f = _id(((ent.get('$value') or {}).get('materialFeedbackId')))
            if f:
                return f
    return 0


def recettes(dossier=os.path.join(RACINE, 'kfc', 'items', 'ItemInfo')):
    out = {}
    for f in sorted(glob.glob(os.path.join(dossier, '*.json'))):
        d = json.load(open(f, encoding='utf-8'))
        eq = d.get('equipment') or {}
        item = _id(d.get('itemId'))
        lo, hi = eq.get('placementAABBmin'), eq.get('placementAABBmax')
        if not item or not eq.get('placedEntity') or not lo or not hi or item in out:
            continue
        b = [float(lo[a]) for a in 'xyz'] + [float(hi[a]) for a in 'xyz']
        if not all(math.isfinite(x) for x in b) or any(b[a] > b[a + 3] for a in range(3)):
            continue
        out[item] = (b, _feedback(eq))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-o', '--sortie', default=SORTIE)
    a = ap.parse_args()
    r = recettes()
    os.makedirs(os.path.dirname(a.sortie), exist_ok=True)
    with open(a.sortie, 'w', encoding='utf-8', newline='\n') as f:
        for item, (b, fb) in sorted(r.items()):
            f.write('\t'.join([str(item)] + [repr(x) for x in b] + [str(fb)]) + '\n')
    print(f'{len(r)} objets posables -> {a.sortie}')


if __name__ == '__main__':
    main()
