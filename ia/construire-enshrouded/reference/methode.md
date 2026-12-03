# Méthode : photo ou texte -> construction Enshrouded (leçons apprises sur une dizaine de constructions)

## 1. Lire la demande
- **Silhouette d'abord.** Suis le bord du toit : s'il MONTE puis REDESCEND (pointe, ornement en haut), c'est un
  pignon « ^ ». Voir le dessous d'un toit ne veut PAS dire une seule pente. Sur une photo de biais, repère les DEUX
  bords et la pointe. Erreur la plus fréquente : un toit « ^ » pris pour un toit à une pente.
- **Les 4 côtés** : pour CHAQUE bâtiment, nomme avant / arrière / gauche / droite : ouvert, bas (~1 m) ou plein.
  Ne ferme pas par défaut. Un côté vu de chant se rate facilement.
- **Profondeur** : on la sous-estime presque toujours. Mesure avec des repères : porte 2 m, personnage ~1,8 m,
  comptoir ~3 m, étage 3,5 à 4 m.
- **Blocs ou objets ?** Sols, murs pleins, dalles, grands toits = BLOCS. Poteaux, poutres, toits légers, auvents,
  guirlandes, séparations fines = souvent des OBJETS. Les séparations en blocs (piliers de 1 m) font « grossier » :
  préfère des objets fins.
- **Le nom d'un objet ne dit pas son usage** : un « Mur en bois » couché fait un toit léger, un « Mât de drapeau »
  fait deux poteaux et une guirlande. Cherche par FORME et TAILLE.
- **N'invente rien** qui n'est pas sur la photo / dans la demande (lanternes en papier, trophées en double…).
- **Demande en texte** : traduis-la en dimensions concrètes et propose-les au joueur avant de construire. Échelle
  courante : cabane 6 × 6 m ; maison 8 × 10 m, murs 4 m ; étage 3,5–4 m ; porte 1 × 2 m ; fenêtre 1 × 1,5 m ;
  allée ≥ 2 m ; hauteur sous un auvent ≥ 3,5 m (3 m paraît trop bas en jeu).

## 2. Choisir blocs et objets
- **Niveau du joueur** : uniquement ce qu'il peut fabriquer. Le journal de construction affiche `NIVEAU …` :
  rien de « limite », « trop haut » ou « ? ». Paliers : T0 départ, T1 Springlands 1-10, T2 Revelwood 10-18,
  T3 Nomad Highlands 15-25, T4 Kindlewastes 20-30, T5 Albaneve 25-35, T6 Veilwater 35-45, T7 Cinder's Cradle 45-50.
- **Taille des objets AVANT de les poser** (voir batir.md : `taille(nom)`). Exemples trompeurs : « Lanterne
  suspendue » = poteau à potence de 5,4 m ; « Trophée de cyclope » = 3 m de haut.
- **Origine des objets** : en général en bas au centre ; certaines EN HAUT (lustres, lanternes de plafond,
  « Support simple en bois » = 2 poteaux + poutre) ; « Mur en bois » : milieu du bord bas, 0,5 × 4 × 4 m.
  Objets muraux à bec (distributeurs…) : avant tourné vers l'extérieur du mur, origine au bout du bec (~0,25 m
  devant la paroi).
- **Toits** : aucun objet « toit » fabricable. Toit léger = « Mur en bois I–IV » PENCHÉS (deux couches décalées
  pour boucher les jours). Toit en blocs = VRAIS toits du jeu (`pan_toit`, 9 cubes de pente : largeur d'un
  toit « ^ » = 8 m ou multiple). Jamais d'escaliers de cubes pleins.
- **Murets** : un « Mur en bois » enfoncé dans le sol (seul le haut dépasse).
- **Grande place** : la paver (route dallée, granit, pierre usée) et la décorer (fontaine, bancs, plantes) ; une
  place vide « fait vide ». Garde un matériau distinct pour les allées.
- Évite le « Baril d'eau » (pas retiré quand on recolle). Ne copie jamais un coffre / présentoir avec contenu.

## 3. Construire
- Calcule les hauteurs (toit posé sur le haut des poteaux) et vérifie les coins par le calcul.
- Rien au sol dans les allées : place massifs, bancs, lanternes PAR RAPPORT à l'axe des allées (distance ≥
  demi-largeur + taille de l'objet). Écris un petit contrôle dans le générateur si la scène est grande.
- Dalle / sol sous TOUT (débords de toit compris) : le collage vide la boîte de la construction.

## 4. Vérifier avant de livrer
1. Vue large : contour du toit identique à la photo / à la demande ? Sinon revoir la FORME, pas un réglage.
2. Les 4 côtés, un par un.
3. Profondeur et hauteurs.
4. Place et taille des objets, couleurs, en dernier.
Tant qu'un point diffère : corriger le générateur, relancer, regarder à nouveau.
