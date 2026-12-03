# Page Nexus de Flameforger — ce qu'il faut remplir (30/11/2026)

Texte de la page : `description_en.bbcode` (anglais, avec un résumé en français replié à la fin).
À coller tel quel dans le champ « Description » de Nexus (éditeur en mode BBCode).

## Champs du formulaire Nexus

| Champ | À mettre |
|---|---|
| Nom du mod | `Flameforger - Copy Paste Builds, Chests and Crafting` (nom libre sur Nexus, vérifié le 30/11) |
| Version | `1.0.0` |
| Catégorie | Miscellaneous (comme presque tous les mods Enshrouded) |
| Langue | English (la page) — l'appli est en 15 langues |
| Auteur | ton pseudo Nexus |
| Résumé (court, < 255 caractères) | voir ci-dessous |
| Contenu adulte | Non |
| Tags | Building, Quality of Life, Utilities, Storage, Crafting, User Interface |
| Prérequis | aucun mod (tout est dans l'archive) ; « Windows 10 / 11 » dans la description |
| Image principale | voir « Images » |
| Vidéo | lien YouTube quand elle existe (onglet Videos + `[youtube]ID[/youtube]` en haut de la description) |

Résumé (196 caractères) :

> Copy, paste and move your builds live in game, with a ghost preview and Undo. Blueprints, chest tracking and search, move chests and workshops with their contents, crafting list in game. 15 languages.

## Permissions (onglet « Permissions and credits »)

- Ressources du mod réutilisables par d'autres : **oui, avec crédit** (le code est sous licence MIT / GPL de toute façon).
- Envoi sur d'autres sites : **non sans autorisation** (garder une seule page à jour).
- Conversion vers d'autres jeux : non concerné.
- Dons : **activer les Donation Points** (Nexus), et éventuellement un lien Ko-fi / PayPal.
- Crédits à remplir : bonsaibauer (ShroudForge, MIT), Brabb3l (kfc-parser, GPL-3.0), three.js, pyglet, nlohmann/json,
  Zydis / Zycore.
- Mention à garder : « Enshrouded appartient à Keen Games, mod non officiel ».

## Images à préparer (dans l'ordre de la galerie)

1. **Image principale** (16:9, 1920 × 1080) : une construction collée en jeu avec le fantôme visible + le nom.
2. Avant / après d'un collage (même endroit, vide puis maison).
3. Le fantôme qui suit la visée (bloc orange visé, maison transparente).
4. Un coffre ou une forge déplacé avec son contenu (bulle avec le nom).
5. La page Coffres : objets suivis avec jauges.
6. La recherche d'un objet avec la carte de la base.
7. La liste de fabrication par-dessus le jeu.
8. La vue 3D réaliste d'un plan.
9. L'appli en anglais, page Copier.
10. Les paramètres des raccourcis.

Un GIF de 5 à 10 s (collage puis Annuler) vaut plus que 3 images : à mettre en 2e position.

## AVANT DE POSTER (la page décrit l'appli prête à publier ; ces points n'existent pas encore)

1. FAIT 30/11 (tools/construire_appli.py -> dist/Flameforger, Flameforger.exe) — **Appli autonome** : Python embarqué (PyInstaller ou Python « embeddable ») + un `Flameforger.exe` (aujourd'hui
   `Flameforger.bat` qui lance `py`).
2. FAIT 30/11 (tools/chemins.py) — **Chemin du jeu trouvé tout seul** (Steam : bibliothèques de `libraryfolders.vdf`) : aujourd'hui écrit en dur dans
   `tools/kfc_lecture.py`, `moteur.py`, `stock_direct.py`, `version_jeu.py`, `vers_shroudforge.py`, `capture.py`.
3. FAIT 30/11 (Paramètres > Mod en jeu) — **Boutons dans l'appli** « Installer / mettre à jour le mod en jeu » et « Retirer le mod en jeu » (aujourd'hui des
   .bat dans `Raccourcis\`) ; le message « lance « Mettre a jour Flameforger » » cite encore le nom du .bat.
4. FAIT 30/11 (100 s, essai réel ; reste : joindre le source v0.2.0 de kfc-parser) — **1er lancement chez le joueur** : extraction des données du jeu (icônes, noms, recettes, niveaux, modèles 3D)
   depuis SON jeu, kfc-parser livré à part avec son source et sa licence GPL.
5. **Ne PAS mettre dans l'archive** : `kfc/`, `tools/data` tirés du jeu (modèles 3D, icônes, objets_jeu,
   recettes, niveaux), `compagnon/` (réglages, mondes gardés), sauvegardes, `analyse/`, `shroudforge/`, `.claude/`
   (sauf le skill si on le livre), chemins avec « le joueur ».
6. **Paquet du mod** (`flameforger/paquet`) : licences présentes (MIT bonsaibauer, nlohmann, zydis, zycore).
7. **Essai sur un PC vierge** (ou une session Windows neuve) : installation, 1er lancement, collage, Annuler,
   désinstallation.
8. **Source** : dépôt GitHub public (obligatoire pour la partie GPL, conseillé pour rassurer contre les antivirus).
9. **Multijoueur / serveur** : à essayer ou laisser « not tested » comme sur la page.
10. Relire les règles de Keen Games sur les mods et les règles Nexus (fichiers .dll).
