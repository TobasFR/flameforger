"""Construction décrite par N'IMPORTE QUELLE IA (ChatGPT, Gemini, Claude…) -> plan Flameforger (29/11).

L'IA répond en JSON (format dans le guide : py tools/ia_guide.py -> GUIDE_IA.md) ; ce module le vérifie et le
construit avec tools/batir.py (mêmes contrôles : taille, NIVEAU). Erreurs = liste lisible à renvoyer à l'IA.

Format :
{"nom": "Petite maison", "fichier": "petite_maison", "categorie": "Constructions", "icone": "🏠",
 "operations": [
   ["sol", x0, x1, y0, y1, z, "matériau"],
   ["murs", x0, x1, y0, y1, z0, z1, "matériau"],            (+ épaisseur facultative)
   ["bloc", x0, x1, y0, y1, z0, z1, "matériau"],            pavé plein
   ["vide", x0, x1, y0, y1, z0, z1],                        porte, fenêtre, passage
   ["fenetres", x0, x1, y0, y1, z0, h],                     (+ larg, pas, marge facultatifs)
   ["escalier", x, y, z, "N", hauteur, "matériau"],         (+ largeur facultative)
   ["toit", x0, y0, z0, orient, "matériau"],                vrai pan de toit du jeu (orient 0..3)
   ["pignon", x0, x1, y0, y1, z0, "matériau"],              triangle sous un toit « ^ »
   ["objet", "nom", x, y, z, {"face": "S", "lacet": 0, "tangage": 0, "roulis": 0, "decal": [0, 0, 0]}]
 ]}
Usage : py tools/ia_import.py reponse.json   (ou importer(texte) depuis l'appli)
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SENS = {'N': (0, 1), 'S': (0, -1), 'E': (1, 0), 'O': (-1, 0), 'W': (-1, 0)}
NB = {'sol': 6, 'murs': 7, 'bloc': 7, 'vide': 6, 'fenetres': 6, 'escalier': 6, 'toit': 5, 'pignon': 7,
      'objet': 4}


def extraire_json(texte):
    """le JSON de la réponse de l'IA (blocs ```json…```, texte autour ignoré)"""
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', texte, re.S)
    brut = m.group(1) if m else texte[texte.find('{'):texte.rfind('}') + 1]
    return json.loads(brut)


def _fichier(nom):
    import unicodedata
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')[:40] or 'construction_ia'


def importer(texte_ou_dict, log=print, langue=None):
    """-> (plan ou None, [erreurs]) ; construit et ajoute à la bibliothèque si tout est bon. Noms de matériaux /
    objets en français ou dans la langue du joueur (langue=None : celle de l'appli)"""
    import batir
    erreurs = []
    try:
        d = texte_ou_dict if isinstance(texte_ou_dict, dict) else extraire_json(texte_ou_dict)
    except (ValueError, json.JSONDecodeError) as e:
        return None, [f'JSON illisible : {e}']
    ops = d.get('operations')
    if not isinstance(ops, list) or not ops:
        return None, ['« operations » manquant ou vide']
    nom = str(d.get('nom') or 'Construction IA')
    b = batir.Chantier(nom, langue=langue)
    for i, op in enumerate(ops, 1):
        try:
            if not isinstance(op, list) or not op or op[0] not in NB:
                raise ValueError(f'opération inconnue (attendu : {", ".join(NB)})')
            k = op[0]
            if len(op) < NB[k]:
                raise ValueError(f'« {k} » attend au moins {NB[k] - 1} valeurs')
            a = op[1:]
            if k == 'sol':
                b.sol(*map(int, a[:5]), b.mat(a[5]))
            elif k in ('murs', 'bloc'):
                m = b.mat(a[6])
                if k == 'murs':
                    b.murs(*map(int, a[:6]), m, ep=int(a[7]) if len(a) > 7 else 1)
                else:
                    b.box(*map(int, a[:6]), m)
            elif k == 'pignon':
                b.pignon(*map(int, a[:5]), b.mat(a[5]))
            elif k == 'vide':
                b.clear(*map(int, a[:6]))
            elif k == 'fenetres':
                b.fenetres(*map(int, a[:6]), *map(int, a[6:9]))
            elif k == 'escalier':
                b.escalier(int(a[0]), int(a[1]), int(a[2]), SENS[str(a[3]).upper()], int(a[4]), b.mat(a[5]),
                           larg=int(a[6]) if len(a) > 6 else 2)
            elif k == 'toit':
                if int(a[3]) not in (0, 1, 2, 3):
                    raise ValueError('orient = 0, 1, 2 ou 3')
                m = b.mat(a[4])
                b.pan_toit(int(a[0]), int(a[1]), int(a[2]), int(a[3]), m,
                           batir.item_bloc(batir.V.MATERIALS[m - 1][0]))
            elif k == 'objet':
                o = a[4] if len(a) > 4 and isinstance(a[4], dict) else {}
                face = SENS.get(str(o.get('face', '')).upper()) if o.get('face') else None
                quat = None
                if any(o.get(c) for c in ('lacet', 'tangage', 'roulis')):
                    quat = batir.quat_incline(float(o.get('lacet', 0)), float(o.get('tangage', 0)),
                                              float(o.get('roulis', 0)))
                dec = tuple(float(v) for v in (o.get('decal') or (0, 0, 0)))[:3]
                b.obj(str(a[0]), int(a[1]), int(a[2]), int(a[3]), face=face, quat=quat, decal=dec)
        except KeyError as e:
            erreurs.append(f'opération {i} {op[:2] if isinstance(op, list) else op} : {e.args[0] if e.args else e}')
        except (ValueError, TypeError, IndexError, StopIteration) as e:
            erreurs.append(f'opération {i} {op[:2] if isinstance(op, list) else op} : {e or "valeur invalide"}')
    if erreurs:
        return None, erreurs
    if not b.c and not b.objets:
        return None, ['rien à construire']
    fichier = _fichier(str(d.get('fichier') or nom))
    pl = b.construire(fichier, categorie=str(d.get('categorie') or 'Constructions IA'),
                      icone=str(d.get('icone') or '🤖'), log=log)
    return pl, []


if __name__ == '__main__':
    texte = open(sys.argv[1], encoding='utf-8').read()
    pl, err = importer(texte)
    if err:
        print('À CORRIGER (à renvoyer à l\'IA) :')
        for e in err:
            print(' -', e)
        sys.exit(1)
