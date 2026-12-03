"""Guide pour N'IMPORTE QUELLE IA (29/11) : un seul fichier à joindre à ChatGPT, Gemini… avec sa photo ou sa
demande. Méthode (skill Claude : .claude/skills/construire-enshrouded/reference/methode.md), format de réponse JSON
(tools/ia_import.py), matériaux et objets ACCESSIBLES au niveau du joueur (noms exacts, taille, origine).
Usage : py tools/ia_guide.py [niveau]  -> compagnon/GUIDE_IA.md (chemin affiché)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
SKILL = os.path.join(ROOT, '.claude', 'skills', 'construire-enshrouded')
SORTIE = os.path.join(ROOT, 'compagnon', 'GUIDE_IA.md')

EXEMPLE = '''{"nom": "Cabane", "fichier": "cabane", "categorie": "Constructions IA", "icone": "🏠",
 "operations": [
  ["sol", 0, 15, 0, 11, 0, "Bloc de pierre de silex brut"],
  ["murs", 0, 15, 0, 11, 1, 8, "Bloc de bois brut"],
  ["vide", 7, 8, 0, 0, 1, 4],
  ["pignon", 0, 15, 0, 0, 9, "Bloc de bois raffiné"],
  ["pignon", 0, 15, 11, 11, 9, "Bloc de bois raffiné"],
  ["toit", -1, -2, 8, 2, "Bloc de paille goudronnée"],
  ["toit", -1, 6, 8, 2, "Bloc de paille goudronnée"],
  ["toit", 8, -2, 8, 0, "Bloc de paille goudronnée"],
  ["toit", 8, 6, 8, 0, "Bloc de paille goudronnée"],
  ["objet", "Porte en bois", 7, 0, 1, {"face": "S"}],
  ["objet", "Lanterne de plafond", 7, 5, 8]
 ]}'''


NOMS_EXEMPLE = ('Bloc de pierre de silex brut', 'Bloc de bois brut', 'Bloc de bois raffiné', 'Bloc de paille goudronnée',
                'Porte en bois', 'Lanterne de plafond', 'Mur en bois')


def ecrire(niveau=None, sortie=SORTIE, langue=None):
    """guide dans la langue `langue` (None = celle de l'appli) : français, sinon consignes en anglais et NOMS
    dans la langue du joueur (noms officiels du jeu). -> (chemin, nb matériaux, nb objets)"""
    import batir
    import niveaux
    import noms_ia
    import noms_jeu
    code = noms_ia.code_langue(langue)
    L = lambda n: noms_ia.vers_langue(n, code)  # noqa: E731
    niveau = niveaux.NIVEAU_JOUEUR if niveau is None else int(niveau)
    ok = lambda p: p is not None and niveaux.statut(p, niveau) in ('ok', 'limite')  # noqa: E731
    mats, vus = [], set()
    for n_, _g, _rgb, _t in batir.V.MATERIALS:
        try:
            p = niveaux.palier_item(batir.item_bloc(n_))
        except Exception:
            p = None
        if (p is None or ok(p)) and noms_ia.cle(L(n_)) not in vus:
            vus.add(noms_ia.cle(L(n_)))
            mats.append(f'- {L(n_)}' + (f' (T{p})' if p is not None else ''))
    objs, vus, vus_tr = [], set(), set()
    for t, o in sorted(batir.catalogue().items(), key=lambda kv: L(kv[1]['nom'])):
        if o['plein'] or o['nom'] in vus:
            continue
        p = batir._palier_modele(t)
        if not ok(p):
            continue
        vus.add(o['nom'])
        nom = L(o['nom'])
        if noms_ia.cle(nom) in vus_tr:           # deux objets au même nom traduit : le 1er seul (batir fait pareil)
            continue
        vus_tr.add(noms_ia.cle(nom))
        info = noms_jeu.template_info(t) or {}
        if 'min' in info:
            mn, mx = info['min'], info['max']
            if code == 'fr':
                orig = 'origine en haut' if mx[1] <= 0.05 else ('origine en bas' if mn[1] >= -0.05 else 'origine au milieu')
            else:
                orig = 'origin at top' if mx[1] <= 0.05 else ('origin at bottom' if mn[1] >= -0.05 else 'origin in middle')
            sep = ' × '
            objs.append(f'- {nom} | {mx[0] - mn[0]:.1f}{sep}{mx[1] - mn[1]:.1f}{sep}{mx[2] - mn[2]:.1f} m | {orig}')
        else:
            objs.append(f'- {nom}')
    try:
        methode = open(os.path.join(SKILL, 'reference', 'methode.md' if code == 'fr' else 'methode_en.md'),
                       encoding='utf-8').read()
    except OSError:
        methode = ''
    exemple = EXEMPLE
    for n_ in NOMS_EXEMPLE:
        exemple = exemple.replace(f'"{n_}"', json.dumps(L(n_), ensure_ascii=False))
    texte = (_texte_fr if code == 'fr' else _texte_en)(niveau, exemple, methode, mats, objs, L, code)
    os.makedirs(os.path.dirname(sortie), exist_ok=True)
    with open(sortie, 'w', encoding='utf-8') as f:
        f.write(texte)
    return sortie, len(mats), len(objs)


def _texte_fr(niveau, exemple, methode, mats, objs, L, code):
    return f'''# Guide : créer une construction Enshrouded pour l'appli Flameforger

Tu es un assistant qui conçoit des constructions pour le jeu Enshrouded. Le joueur t'envoie une PHOTO ou une
DESCRIPTION. Tu réponds avec un bloc JSON (format ci-dessous) que le joueur colle dans l'appli Flameforger
(onglet Plans -> « 🤖 Importer de l'IA ») ; l'appli construit le plan et le joueur le pose en jeu. Réponds dans la
langue du joueur, mais garde les NOMS de matériaux et d'objets EXACTEMENT comme dans les listes (en français).

Niveau du joueur : {niveau}. N'utilise QUE les matériaux et objets des listes (ils sont accessibles à ce niveau).

## Comment travailler
1. Décris d'abord en quelques lignes ce que tu vas construire (silhouette et forme du toit, les 4 côtés, dimensions
   en mètres, matériaux, objets). Pour une demande en texte, propose ces dimensions et laisse le joueur corriger.
2. Puis donne UN bloc ```json``` complet.
3. Si l'appli renvoie des erreurs (le joueur te les colle), corrige seulement ce qui est signalé et redonne le JSON
   complet. Une erreur « N correspondance(s) » donne les noms possibles : choisis-en un.

## Repère
1 cube = 0,5 m. x = est, y = nord, z = haut. Toutes les bornes sont INCLUSES (x0 à x1). Façade conseillée au sud
(y = 0). Un objet se pose SUR un cube (x, y, z) : son origine est au centre du dessous de ce cube.

## Format de réponse
```json
{exemple}
```
Cet exemple = cabane de 8 × 6 m (16 × 12 cubes), murs de 4 m, porte au sud, toit de chaume « ^ » complet.

Opérations (dans l'ordre : chaque opération écrase ce qui précède au même endroit) :
- `["sol", x0, x1, y0, y1, z, "matériau"]` : dalle d'un cube d'épaisseur.
- `["murs", x0, x1, y0, y1, z0, z1, "matériau"]` (+ épaisseur) : pourtour creux du rectangle.
- `["bloc", x0, x1, y0, y1, z0, z1, "matériau"]` : pavé plein.
- `["vide", x0, x1, y0, y1, z0, z1]` : enlève les cubes (porte 2 × 4 cubes = 1 × 2 m, fenêtres, passages).
- `["fenetres", x0, x1, y0, y1, z0, h]` (+ largeur, pas, marge) : fenêtres régulières dans les 4 murs.
- `["escalier", x, y, z, "N", hauteur, "matériau"]` (+ largeur) : escalier plein qui monte vers N, S, E ou O.
- `["toit", x0, y0, z0, orient, "matériau"]` : VRAI pan de toit du jeu, boîte de 9 cubes (pente) × 9 (haut) × 8
  (longueur), coin minimum (x0, y0, z0). orient 2 = monte vers l'est, 0 = vers l'ouest (longueur le long du nord) ;
  1 = monte vers le nord, 3 = vers le sud (longueur le long de l'est). Toit « ^ » sur une maison de 16 cubes de
  large (x 0..15) : pans orient 2 à x0 = -1 et orient 0 à x0 = 8, z0 = haut des murs ; répéter tous les 8 cubes
  sur la longueur. Largeur de maison = 16 cubes (8 m) par toit « ^ », ou multiple.
- `["pignon", x0, x1, y0, y1, z0, "matériau"]` : triangle sous un toit « ^ » (un des deux côtés large d'1 cube).
- `["objet", "nom", x, y, z, {{options}}]` : options facultatives : `"face"` (N, S, E, O : où l'objet regarde),
  `"lacet"`, `"tangage"`, `"roulis"` (degrés, pour pencher un objet : lacet 0 = avant vers le nord, 90 = vers
  l'est ; tangage = le haut bascule vers le nord), `"decal"` [est, haut, nord] en mètres (décalage fin).
  Toit léger en « Mur en bois » penchés : pan est lacet 180, roulis 90 − pente ; pan ouest lacet 0,
  roulis −(90 − pente).

{methode}

## Matériaux de blocs accessibles (nom exact)
{chr(10).join(mats)}

## Objets accessibles (nom exact | taille est × haut × nord | origine)
{chr(10).join(objs)}
'''


def _texte_en(niveau, exemple, methode, mats, objs, L, code):
    import langue as lg
    nom_langue = lg.LANGUES.get(code, code)
    return f"""# Guide: create an Enshrouded build for the Flameforger app

You are an assistant who designs builds for the game Enshrouded. The player sends you a PHOTO or a DESCRIPTION.
You answer with a JSON block (format below) that the player pastes into the Flameforger app (Plans tab ->
"🤖 Build with an AI…"); the app builds the plan and the player places it in game. Answer in the PLAYER'S
LANGUAGE ({nom_langue}). Write material and object names EXACTLY as in the lists below (game names in
{nom_langue}); the JSON keys and operation names ("sol", "murs", "toit"…) stay as shown.

Player level: {niveau}. Use ONLY the materials and objects in the lists (they are available at this level).

## How to work
1. First describe in a few lines what you will build (silhouette and roof shape, the 4 sides, dimensions in
   metres, materials, objects). For a text request, propose these dimensions and let the player correct them.
2. Then give ONE complete ```json``` block.
3. If the app returns errors (the player pastes them to you), fix only what is reported and give the complete
   JSON again. An error "N correspondance(s)" (= N matches) lists the possible names: pick one.

## Axes
1 cube = 0.5 m. x = east, y = north, z = up. All bounds are INCLUSIVE (x0 to x1). Front preferably facing south
(y = 0). An object is placed ON a cube (x, y, z): its origin is at the centre of the bottom of that cube.

## Answer format
```json
{exemple}
```
This example = 8 × 6 m hut (16 × 12 cubes), 4 m walls, door to the south, full "^" thatch roof.

Operations (in order: each operation overwrites what came before at the same place):
- `["sol", x0, x1, y0, y1, z, "material"]`: floor slab one cube thick.
- `["murs", x0, x1, y0, y1, z0, z1, "material"]` (+ thickness): hollow outline of the rectangle (walls).
- `["bloc", x0, x1, y0, y1, z0, z1, "material"]`: solid box.
- `["vide", x0, x1, y0, y1, z0, z1]`: removes cubes (door 2 × 4 cubes = 1 × 2 m, windows, passages).
- `["fenetres", x0, x1, y0, y1, z0, h]` (+ width, step, margin): regular windows in the 4 walls.
- `["escalier", x, y, z, "N", height, "material"]` (+ width): solid stairs going up towards N, S, E or O (west).
- `["toit", x0, y0, z0, orient, "material"]`: REAL game roof slope, box of 9 cubes (slope) × 9 (height) × 8
  (length), minimum corner (x0, y0, z0). orient 2 = rises towards east, 0 = towards west (length along north);
  1 = rises towards north, 3 = towards south (length along east). "^" roof on a house 16 cubes wide
  (x 0..15): slopes orient 2 at x0 = -1 and orient 0 at x0 = 8, z0 = top of walls; repeat every 8 cubes along
  the length. House width = 16 cubes (8 m) per "^" roof, or a multiple.
- `["pignon", x0, x1, y0, y1, z0, "material"]`: gable triangle under a "^" roof (one of the two sides 1 cube wide).
- `["objet", "name", x, y, z, {{options}}]`: optional options: `"face"` (N, S, E, O = west: where the object
  faces), `"lacet"` (yaw), `"tangage"` (pitch), `"roulis"` (roll) in degrees, to tilt an object: yaw 0 = front
  towards north, 90 = towards east; pitch = top tips towards north), `"decal"` [east, up, north] in metres
  (fine offset). Light roof made of tilted "{L('Mur en bois')}": east slope yaw 180, roll 90 − slope; west slope
  yaw 0, roll −(90 − slope).

{methode}

## Available block materials (exact name)
{chr(10).join(mats)}

## Available objects (exact name | size east × up × north | origin)
{chr(10).join(objs)}
"""


if __name__ == '__main__':
    p, nm, no = ecrire(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f'{p} : {nm} matériaux, {no} objets, {os.path.getsize(p) // 1024} Ko')
