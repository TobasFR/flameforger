---
name: construire-enshrouded
description: Crée une construction Enshrouded (maison, étal, ferme, tour, marché…) à partir d'une PHOTO ou d'une DESCRIPTION en texte, sous forme de plan Flameforger (.ecplan) que le joueur pose ensuite en jeu avec « Placer en jeu ». À utiliser dès qu'un joueur demande de construire, reproduire, imaginer ou modifier un bâtiment ou un décor pour Enshrouded dans le dossier de Flameforger.
---

# Construire pour Enshrouded avec Flameforger

Tu écris un petit programme Python (un « générateur ») qui décrit la construction cube par cube et objet par
objet avec l'outil `tools/batir.py` de Flameforger. En le lançant, le plan apparaît dans la bibliothèque de plans
de l'appli ; le joueur le pose en jeu (onglet Plans -> choisir le plan -> « Placer en jeu », fantôme, puis
« Coller »). Réponds dans la langue du joueur ; les noms de blocs / objets peuvent être donnés dans sa langue
(noms officiels du jeu) ou en français. Méthode en anglais : [reference/methode_en.md](reference/methode_en.md).

Repère : 1 cube = 0,5 m. Axes du générateur : x = est, y = nord, z = haut ; bornes INCLUSES.

## Déroulé

1. **Comprendre la demande** (photo OU texte, ou les deux).
   - Demande en TEXTE : avant de construire, propose en quelques lignes ce que tu vas faire (dimensions en
     mètres, étages, forme du toit, matériaux, objets principaux, côtés ouverts / fermés) et laisse le joueur
     corriger. N'invente pas un palais quand on demande une cabane : reste à l'échelle demandée.
   - PHOTO : décris d'abord la SILHOUETTE (contour du toit : « monte puis redescend » = pignon « ^ »), puis les
     4 côtés (avant / arrière / gauche / droite : ouvert, bas, plein), la profondeur, les hauteurs, les matériaux,
     les objets. Sépare ce qui est en BLOCS de ce qui est en OBJETS. N'ajoute rien qui n'est pas sur la photo.
   - Demande le **niveau du joueur** (ou son biome atteint) s'il ne l'a pas dit : on ne met que des blocs et
     objets qu'il peut avoir. Lance ensuite les commandes avec `FLAMEFORGER_NIVEAU=<niveau>` (ou écris
     `compagnon/niveau.json` = `{"niveau": <niveau>}` s'il est d'accord).
2. **Lire la méthode** : [reference/methode.md](reference/methode.md) (leçons apprises, À LIRE à chaque fois) et
   [reference/batir.md](reference/batir.md) (outil, noms des matériaux et objets, tailles).
3. **Écrire le générateur** dans `constructions/<nom>.py` (dossier à créer), en partant d'un exemple :
   [exemples/maison_depart.py](exemples/maison_depart.py) (maison en L, vrais toits du jeu) ou
   [exemples/etals_marche.py](exemples/etals_marche.py) (étals : charpente et toits en OBJETS penchés).
   En tête du fichier, écris ta lecture de la photo / de la demande (silhouette, côtés, dimensions) : elle sert à
   vérifier ensuite.
4. **Lancer** depuis le dossier de Flameforger : `py constructions/<nom>.py`. Le journal donne la taille, le
   nombre de cubes et d'objets, et une ligne `NIVEAU …` : rien ne doit y être « limite », « trop haut » ou « ? »
   (sinon remplace ces blocs / objets et relance). Erreur « correspondance(s) » = nom ambigu ou inconnu : prends
   un des noms proposés.
5. **Vérifier le résultat AVANT de le montrer** : regarde `compagnon/plans/<nom>_facades.png` (façades + dessus)
   et `compagnon/plans/<nom>_3d.png` (vue 3D avec les objets). Compare à la photo / à la demande dans cet
   ordre : silhouette et toit, puis les 4 côtés, puis profondeur et hauteurs, puis objets. Tout écart de FORME
   = corrige le générateur et relance. Recommence jusqu'à ce que ce soit juste.
6. **Livrer** : dis au joueur le nom du plan, sa taille au sol et sa hauteur, ce qui est en blocs / en objets, et
   comment le poser : relancer l'appli Flameforger si elle était ouverte, onglet Plans, choisir le plan,
   « Placer en jeu ». Propose une variante si un point de la photo était ambigu.

## Règles importantes
- Ne JAMAIS écrire dans le dossier des sauvegardes du jeu (`Saved Games\keen games\Enshrouded`) ni dans le dossier
  du jeu : seule l'appli Flameforger y écrit, quand le joueur clique. Le générateur ne fait que lire.
- Toits : utilise les VRAIS toits du jeu (`b.pan_toit`, largeur d'un toit « ^ » = 8 m ou multiple) ou des objets
  penchés (« Mur en bois » + `batir.quat_incline`), jamais des escaliers de cubes pleins.
- Laisse les passages libres : rien posé au sol dans une allée, devant une porte, dans un escalier.
- Prévois une dalle / un sol assez grand pour contenir tous les objets (débords de toit compris).
- Petit d'abord : si la demande est grande (village, château), propose de commencer par un bâtiment.
