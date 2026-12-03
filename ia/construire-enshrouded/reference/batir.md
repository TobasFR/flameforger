# Outil `tools/batir.py`

Lancer les commandes depuis le dossier de Flameforger avec `py` (Python de Windows), sortie en UTF-8 :
`set PYTHONIOENCODING=utf-8` (cmd) ou `$env:PYTHONIOENCODING='utf-8'` (PowerShell). Les NOMS des matériaux et des
objets sont les noms officiels du jeu, en français OU dans la langue de l'appli du joueur (anglais, allemand,
japonais…) ; majuscules et accents indifférents. Les aides affichent les noms dans la langue de l'appli
(`langue='en'`, `'de'`… pour en forcer une ; `batir.Chantier(nom, langue='en')` de même). Rares noms traduits
partagés par deux objets (ex. allemand « Kessel » = Bouilloire / Chaudron) : le 1er gagne, le nom français désigne
toujours le bon.

## Trouver les noms (à faire AVANT d'écrire le générateur)
```
py -c "import sys; sys.path.insert(0,'tools'); import batir; batir.materiaux('pierre')"
py -c "import sys; sys.path.insert(0,'tools'); import batir; batir.chercher('lanterne')"
py -c "import sys; sys.path.insert(0,'tools'); import batir; print(batir.taille('Porte en bois'))"
py -c "import sys; sys.path.insert(0,'tools'); import batir; batir.chercher('lantern', langue='en')"
```
`materiaux(texte)` : matériaux de blocs + palier ; `chercher(texte)` : objets + taille (est × haut × nord, m) +
palier + statut pour le niveau (`ok`, `limite`, `trop haut`) ; `taille(nom)` : boîte de l'objet et position de son
origine (`min` / `max` en m : `min[1] = 0` = origine en bas ; `max[1] ≈ 0` = origine en HAUT, l'objet pend).
`FLAMEFORGER_NIVEAU=<niveau>` règle le niveau utilisé pour les statuts. Les blocs se voient aussi sur
`compagnon/planche_materiaux.html` (textures du jeu, si elle existe).

## Générateur type
```python
import sys
sys.path.insert(0, 'tools')
import batir

b = batir.Chantier('Petite maison')                  # nom affiché dans la bibliothèque de plans
BOIS = b.mat('Bloc de bois raffiné')                 # nom exact, ou partie UNIQUE du nom
PIERRE = b.mat('Bloc de pierre de silex brut')
b.sol(0, 15, 0, 11, 0, PIERRE)                       # 8 × 6 m (16 × 12 cubes), z = 0
b.murs(0, 15, 0, 11, 1, 8, BOIS)                     # murs creux, 4 m de haut
b.ouverture(7, 8, 0, 0, 1, 4)                        # porte 1 × 2 m dans le mur sud (y = 0)
b.obj('Porte en bois', 7, 0, 1, face=b.S)            # objet sur le cube (7, 0, 1), regarde vers le sud
b.construire('petite_maison', categorie='Constructions', icone='🏠')
```

## Fonctions de `Chantier` (cubes de 0,5 m ; x est, y nord, z haut ; bornes incluses)
- `mat(nom)` -> matériau ; `modele(nom)` -> modèle d'objet (erreur « correspondance(s) » : nom ambigu, la liste
  des candidats est donnée).
- `put(x, y, z, m)`, `box(x0, x1, y0, y1, z0, z1, m)` (pavé plein), `clear(...)` = `ouverture(...)` (vide),
  `sol(x0, x1, y0, y1, z, m)`, `murs(x0, x1, y0, y1, z0, z1, m, ep=1)` (pourtour creux),
  `fenetres(x0, x1, y0, y1, z0, h, larg=2, pas=6, marge=2)` (fenêtres régulières dans les 4 murs),
  `escalier(x, y, z, d, hauteur, m, larg=2)` (d = `b.N` / `b.S` / `b.E` / `b.O`).
- `pan_toit(x0, y0, z0, orient, m, item)` : VRAI pan de toit du jeu, boîte 9 (pente) × 9 (haut) × 8 (long) cubes,
  coin minimum (x0, y0, z0) ; `orient` 2 = monte vers l'est, 0 = vers l'ouest, 1 = vers le nord, 3 = vers le sud ;
  `item = batir.item_bloc('<matériau du toit>')`. Toit « ^ » = deux pans dos à dos (ex. orient 2 à x0 et
  orient 0 à x0 + 9 -> 9 + 9 cubes ; largeur de la maison 16 cubes = 8 m + débords). Exemple complet :
  `exemples/maison_depart.py`. `toit_2pans` / `toit_4pans` (escaliers de cubes) : à éviter.
- `obj(nom, x, y, z, face=None, quat=None, decal=(est, haut, nord))` : objet posé sur le cube (x, y, z) ;
  `face` = direction où il regarde ; `quat` = rotation complète, ex. `batir.quat_incline(lacet, tangage, roulis)`
  (degrés ; axes du JEU : x est, y haut, z nord ; lacet 0 = avant vers le nord, 90 = vers l'est) ; `decal` =
  décalage fin en mètres de l'origine par rapport au centre du dessous du cube. Toit léger « ^ » en « Mur en
  bois » : pan est `lacet 180, roulis 90 − pente`, pan ouest `lacet 0, roulis −(90 − pente)` ; toit à une pente :
  `lacet 90, tangage 90 − pente`. Exemple : `exemples/etals_marche.py`.
- `construire(fichier, categorie, icone)` : écrit `compagnon/plans/<fichier>.ecplan` (+ `.vox`), l'ajoute à la
  bibliothèque de plans, dessine `<fichier>_facades.png` et `<fichier>_3d.png`, affiche taille et contrôle de
  NIVEAU. Relancer le générateur remplace le plan (même nom de fichier).
