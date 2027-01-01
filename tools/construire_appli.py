"""30/11 (publication) : construit l'APPLI AUTONOME de Flameforger dans dist/Flameforger (rien à installer chez le
joueur : ni Python, ni paquets).

Pourquoi un Python embarqué plutôt qu'un .exe « tout-en-un » (PyInstaller) : l'appli relance Python sur ses propres
scripts (fantôme, rendu texturé, moteur, menu en jeu lancé par le mod via config\\menu-jeu.txt…) avec sys.executable ;
avec un Python complet dans le dossier, tout cela marche tel quel.

01/12 MOD CLASSIQUE (demande : « Oui, mod classique ») : dist/Flameforger = CONTENU DU DOSSIER DU JEU, le zip se
décompresse DANS le dossier du jeu (comme les autres mods Nexus) :
  winmm.dll                         chargeur (à côté de enshrouded.exe)
  flameforger\\                     le mod (DLL, profils, licences, config SANS menu-jeu.txt) + LISEZ-MOI.txt
  flameforger\\app\\                l'appli ci-dessous ; le mod la lance tout seul au démarrage du jeu
                                    (lib.rs texte_menu_classique) ; elle se reconnaît (chemins.mod_classique)
Contenu de flameforger\\app (avant le 01/12 : dist/Flameforger) :
  (pas de Flameforger.exe : 01/12 « je ne veux pas l'appli dans ce que je partage, que le mod » ->
   l'appli n'est lancée QUE par le mod, avec le jeu ; source du lanceur gardé dans flameforger/lanceur)
  python\\               copie du Python qui lance ce script (exe, DLL, bibliothèque standard sans tests / IDLE /
                         pip, Tk pour les fenêtres, numpy) + python3XX._pth : chemins FIXES, n'utilise rien du PC
                         (ni PYTHONPATH, ni paquets de l'utilisateur)
  tools\\                scripts de l'appli, lib\\ (pyglet), web\\ (three.js), data\\ (langues…)
  flameforger\\paquet\\   le mod en jeu (installé par ⚙ Paramètres > Mod en jeu)
  outils\\kfc-parser\\    kfc-parser 0.2.0 de Brabb3l, NON modifié, GPL-3.0 (licence + origine du source) : programme
                         À PART, lancé par l'appli pour lire les fichiers du jeu du joueur au 1er lancement
                         (tools/maj_icones.py) -> icônes, noms, recettes, modèles 3D chez lui, jamais distribués
  LISEZ-MOI.txt
Pas copié : compagnon\\ (réglages et mondes de l'utilisateur), kfc\\ (fichiers du jeu extraits), analyse\\, archives\\,
Raccourcis\\, docs\\, sauvegardes. Données tirées du jeu (tools\\data : icônes, modèles 3D, noms, recettes…) : PAS
copiées par défaut (on ne peut pas les distribuer ; à extraire au 1er lancement, étape suivante) ; --avec-donnees-jeu
les copie (essais sur ce PC seulement, jamais pour publier).
Usage : py tools/construire_appli.py [--avec-donnees-jeu] [--sortie DOSSIER] [--zip] [--nexus] [--edition E]
--edition construction | coffres : 24/12, un des deux mods (même moteur, marqueur app\\editions\\E) ; sans : tout
--zip : écrit aussi dist/github/Flameforger-<VERSION>.zip (à publier ; refusé avec --avec-donnees-jeu)
--nexus : 07/12 (demande : « sur Nexus, seulement ce qu'il faut pour pas qu'il soit bloqué ; sur GitHub on laisse le
  fichier classique ») ÉDITION NEXUS dans dist/Flameforger-nexus (+ dist/nexus/Flameforger-<VERSION>-nexus.zip avec --zip) :
  comme ShroudForge (accepté sur Nexus) -> AUCUNE archive imbriquée (source de kfc-parser en DOSSIER), AUCUN script
  (.bat / .ps1 : pas d'installateur, on extrait dans le dossier du jeu ; fonctions choisies par le bouton Fonctions)
"""
import fnmatch
import os
import re
import shutil
import subprocess
import sys
import time

import editions

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SORTIE = os.path.join(RACINE, 'dist', 'Flameforger')
KFC_PARSER = os.path.join(RACINE, 'kfc', 'bin', 'kfc-parser.exe')           # v0.2.0 officiel (5 252 320 o)
KFC_PARSER_SOURCE = os.path.join(RACINE, 'flameforger', 'tiers', 'kfc-parser-0.2.0', 'kfc-parser-0.2.0-source.zip')   # GitHub Brabb3l, tag v0.2.0 (sha256 23e4c8e9…)
KFC_PARSER_LICENCE = os.path.join(RACINE, 'flameforger', 'source', 'kfc-parser', 'LICENSE')   # GPL-3.0
KFC_PARSER_ORIGINE = """kfc-parser 0.2.0 - (c) Brabb3l - GNU General Public License v3.0 or later (see LICENSE.txt)

This is the unmodified official release, used by Flameforger as a separate program to read the game
files of YOUR installation (icons, names, recipes, 3D models). Nothing from the game is distributed.
Source code: kfc-parser-0.2.0-source.zip (here) and https://github.com/Brabb3l/kfc-parser (tag v0.2.0)
Documentation: https://brabb3l.github.io/kfc-parser

Version officielle non modifiée, utilisée par Flameforger comme programme à part pour lire les fichiers
du jeu installé chez TOI. Rien du jeu n'est distribué. Code source : adresse ci-dessus.
"""
# 30/11 : pseudo d'auteur publié ; le prénom des commentaires (« demande : … ») est remplacé dans les copies publiées
AUTEUR = 'Tobas'                 # auteur dans la licence du dépôt
PRENOM = 'le joueur'
# 30/11 (demande : « commentaires sans aucun pseudo ») : dans les copies publiées, le prénom est RETIRÉ des
# commentaires, la date et la demande restent : « 25/11 (demande : « x ») » -> « 25/11 (demande : « x ») »
NETTOYAGE = [(r'(\d{1,2}/\d{1,2}), ' + PRENOM + r'\) ?:', r'\1) :'),      # « (25/11) : »
             (r'(\d{1,2}/\d{1,2}), ' + PRENOM + r' ?:', r'\1 :'),         # « (25/11 : « x ») »
             (r'\(' + PRENOM + r'\) ?:', ':'),                            # « 25/11 : »
             (r'\(' + PRENOM + r' ?:', '(demande :'),
             (PRENOM + r' :', 'demande :'),
             (r' (?:de|par) ' + PRENOM + r'\b', ''),
             (r'(\d{1,2}/\d{1,2}), ' + PRENOM + r'\b', r'\1'),
             (PRENOM, 'le joueur')]
TEXTES = ('.py', '.md', '.txt', '.json', '.bbcode', '.html', '.js', '.css', '.rs', '.toml', '.cpp', '.h', '.hpp',
          '.bat', '.cmake')
# tools\data tirés des fichiers du jeu (Keen Games) : jamais dans une archive publiée
DONNEES_JEU = ['icones_jeu', 'modeles3d.json', 'sous_modeles3d.json', 'items_blocs.json', 'objets_jeu.json',
               'recettes.json', 'niveaux.json', 'langues/*_jeu.json', 'icones_objets', 'modeles3d',
               'regrouper.json']   # 30/11 : refait tout seul depuis kfc/ (regrouper.construire_donnees)
# bibliothèque standard : inutile pour l'appli
LIB_EXCLUS = {'test', 'idlelib', 'ensurepip', 'turtledemo', 'site-packages', '__pycache__', 'venv', 'lib2to3',
              'pydoc_data'}
PAQUETS = ['numpy', 'numpy.libs', 'numpy-*.dist-info']          # Lib\site-packages gardés
TOOLS_EXCLUS = ['__pycache__', '*.pyc', '*.bak', '*.avant', '*.tmp', 'lancer_tests.py', 'analyse', 'installateur']
# 30/11 : scripts que l'appli n'utilise jamais (graphe des imports depuis compagnon.py) : hors de l'appli publiée.
# OUTILS_DEV : essais / décodage des sauvegardes, ni dans le zip ni dans le dépôt GitHub.
OUTILS_DEV = ['capture.py', 'analyse_*.py', 'essai_*.py', 'diff_zones.py', 'paires_v5_v6.py', 'memoire_case.py',
              'planche_materiaux.py', 'retirer_objets_collage.py', 'preparer_depot.py', 'diag_visee.py', 'verif_carre_bleu.py']
# OUTILS_MAINTENANCE : fabriquer l'appli / refaire les données du mod après une mise à jour du jeu : dépôt seulement
# 14/12 (demande : « ça doit être que pour mon mod perso ») : tri de SA banque, jamais dans le paquet publié
OUTILS_PERSO = ['tri_en_jeu.py', 'trier_coffres.py', 'tri_banque.json']
OUTILS_MAINTENANCE = ['construire_appli.py', 'contrat_ecs.py', 'recettes_objets.py', 'maj_profil.py',
                      'valeurs_deplacees.py', 'verifier_profil_jeu.py', 'mesurer_curseur.py', 'maj_jeu.py']
VERSION = '1.0.14'                # 01/01 : winmm.dll sans les lancements de programmes absents (antivirus)
# 01/12 mod classique : flameforger\LISEZ-MOI.txt
LISEZ_MOI = r"""Flameforger

INSTALLATION (jeu fermé) : décompresse le zip où tu veux, puis double-clique sur « Installer Flameforger ».
Il trouve tout seul le dossier du jeu. Ou bien : décompresse le zip DANS le dossier du jeu (celui qui contient
enshrouded.exe), en remplaçant les fichiers. Lance le jeu : le menu Flameforger démarre tout seul.
Premier lancement : préparation des données du jeu (environ une minute, ~1 Go dans flameforger\app).
MISE À JOUR : même chose avec la nouvelle version (jeu fermé). Tes réglages et tes plans sont gardés.
DÉSINSTALLATION (jeu fermé) : double-clique sur « Desinstaller Flameforger » (tes plans sont d'abord copiés dans
Documents\Flameforger - plans). Ou : supprime winmm.dll et le dossier flameforger du dossier du jeu.
Un autre chargeur de mods qui utilise winmm.dll (ShroudForge) est mis de côté par l'installation, pas supprimé
(dossier flameforger-anciens-mods), et remis en place par la désinstallation.

INSTALL (game closed): extract the zip anywhere, then double-click "Installer Flameforger".
It finds the game folder by itself. Or: extract the zip INTO the game folder (the one with enshrouded.exe),
replacing files. Start the game: the Flameforger menu starts by itself.
First launch: game data preparation (about a minute, ~1 GB in flameforger\app).
UPDATE: same with the new version (game closed). Your settings and blueprints are kept.
UNINSTALL (game closed): double-click "Desinstaller Flameforger" (your blueprints are first copied to
Documents\Flameforger - plans). Or: delete winmm.dll and the flameforger folder from the game folder.
Another mod loader using winmm.dll (ShroudForge) is set aside by the installer, not deleted
(flameforger-anciens-mods folder), and put back by the uninstaller.
"""
# 07/12 édition Nexus : pas d'installateur (aucun script dans le zip)
LISEZ_MOI_NEXUS = r"""Flameforger

INSTALLATION (jeu fermé) : décompresse le zip DANS le dossier du jeu (celui qui contient enshrouded.exe ; Steam :
clic droit sur Enshrouded > Gérer > Parcourir les fichiers locaux), en remplaçant les fichiers. Lance le jeu : le
menu Flameforger démarre tout seul. Premier lancement : le mod télécharge Python (python.org, ~35 Mo), numpy
(PyPI) et kfc-parser (GitHub de son auteur), vérifie leur empreinte SHA-256, puis prépare les données du jeu
(quelques minutes en tout, ~1 Go dans flameforger\app ; Internet nécessaire une seule fois). Choix des fonctions (mémoire) : bouton « Fonctions » à côté des Paramètres.
MISE À JOUR : même chose avec la nouvelle version (jeu fermé). Tes réglages et tes plans sont gardés.
DÉSINSTALLATION (jeu fermé) : copie d'abord tes plans (flameforger\app\compagnon\plans) si tu veux les garder,
puis supprime winmm.dll et le dossier flameforger du dossier du jeu.
Ne peut pas tourner en même temps qu'un autre chargeur de mods qui utilise winmm.dll (ShroudForge) : retire-le avant.

INSTALL (game closed): extract the zip INTO the game folder (the one with enshrouded.exe; Steam: right-click
Enshrouded > Manage > Browse local files), replacing files. Start the game: the Flameforger menu starts by itself.
First launch: the mod downloads Python (python.org, ~35 MB), numpy (PyPI) and kfc-parser (its author's GitHub),
checks their SHA-256, then prepares the game data (a few minutes in total, ~1 GB in flameforger\app; Internet
needed once). Choose the features (memory):
"Features" button next to Settings.
UPDATE: same with the new version (game closed). Your settings and blueprints are kept.
UNINSTALL (game closed): first copy your blueprints (flameforger\app\compagnon\plans) if you want to keep them,
then delete winmm.dll and the flameforger folder from the game folder.
Cannot run together with another mod loader that uses winmm.dll (ShroudForge): remove it first.
"""
# extensions refusées dans l'édition Nexus (scripts, archives) : contrôle final
# 16/12 : + aucun exécutable ni module natif (Python et kfc-parser téléchargés au 1er lancement, voir TELECHARGEMENTS)
NEXUS_INTERDITS = ('.bat', '.cmd', '.ps1', '.vbs', '.zip', '.7z', '.rar', '.gz', '.msi', '.exe', '.pyd')
# 16/12 (demande : « si ça marche sans exe fait le ») : le scan de Nexus signalait le zip (3 .exe + ~60 binaires de
# Python) alors que Craft Anywhere (une DLL) passe. Édition Nexus = DLL du mod + scripts ; au 1er lancement la DLL
# télécharge ces fichiers OFFICIELS, vérifie le SHA-256 puis décompresse (flameforger/leger/src/telechargement.rs).
# Python 3.14.3 = la version copiée jusqu'ici (Tcl/Tk 8.6) ; empreintes : index-windows-recent.json de python.org,
# JSON de PyPI, kfc-parser.exe identique à kfc/bin (b5384a92…).
TELECHARGEMENTS = [
    ('ec781bb03f9638d136b24da7c83b4db1652ce767848aa856a30bb87cfdb1abe4',
     'https://www.python.org/ftp/python/3.14.3/python-3.14.3-amd64.zip', 'python', 'zip',
     'Doc include libs Lib/test Lib/idlelib Lib/turtledemo tcl/nmake'),
    ('715d1c092715954784bc79e1174fc2a90093dc4dc84ea15eb14dad8abdcdeb74',
     'https://files.pythonhosted.org/packages/fa/22/4cc31a62a6c7b74a8730e31a4274c5dc80e005751e277a2ce38e675e4923/'
     'numpy-2.4.4-cp314-cp314-win_amd64.whl', 'python\\Lib\\site-packages', 'zip', ''),
    ('b5384a926885a0b59da0a2475ff1fd1c2a0679156e2dbcdb52d1899aabc85b75',
     'https://github.com/Brabb3l/kfc-parser/releases/download/v0.2.0/kfc-parser.exe',
     'outils\\kfc-parser\\kfc-parser.exe', 'fichier', ''),
]
# 01/12 (demande : « quelque chose qui aille direct se mettre au bon endroit ») : installateur dans le zip
INSTALLATEUR = os.path.join(RACINE, 'tools', 'installateur')


def _ignore(motifs):
    def f(dossier, noms):
        return {n for n in noms if any(fnmatch.fnmatch(n, m) for m in motifs)}
    return f


def copier_python(dest, log=print):
    """copie de l'interpréteur courant (installation python.org « normale ») ; renvoie la taille en octets"""
    base = sys.base_prefix
    ver = f'python{sys.version_info.major}{sys.version_info.minor}'
    os.makedirs(dest)
    for f in os.listdir(base):
        p = os.path.join(base, f)
        if os.path.isfile(p) and (f.lower().endswith(('.exe', '.dll')) or f.upper().startswith('LICENSE')):
            shutil.copy2(p, dest)
    shutil.copytree(os.path.join(base, 'DLLs'), os.path.join(dest, 'DLLs'), ignore=_ignore(['*.pdb', '__pycache__']))
    if os.path.isdir(os.path.join(base, 'tcl')):
        shutil.copytree(os.path.join(base, 'tcl'), os.path.join(dest, 'tcl'),
                        ignore=_ignore(['demos', '__pycache__', 'tzdata', 'nmake']))   # 04/12 : nmakehlp.exe (outil de compilation) signalé par Nexus
    shutil.copytree(os.path.join(base, 'Lib'), os.path.join(dest, 'Lib'), ignore=_ignore(LIB_EXCLUS))
    sp_src, sp = os.path.join(base, 'Lib', 'site-packages'), os.path.join(dest, 'Lib', 'site-packages')
    os.makedirs(sp)
    for n in os.listdir(sp_src):
        if any(fnmatch.fnmatch(n, m) for m in PAQUETS):
            shutil.copytree(os.path.join(sp_src, n), os.path.join(sp, n), ignore=_ignore(['__pycache__', 'tests']))
    ecrire_pth(dest)
    log(f'Python {sys.version.split()[0]} copié depuis {base}')


def ecrire_pth(dest):
    """chemins FIXES (relatifs à ce dossier) : mode isolé, rien du PC n'est lu ; ..\\tools = scripts de l'appli"""
    os.makedirs(dest, exist_ok=True)
    ver = f'python{sys.version_info.major}{sys.version_info.minor}'
    with open(os.path.join(dest, ver + '._pth'), 'w', encoding='utf-8', newline='\r\n') as x:
        x.write('Lib\nLib\\site-packages\nDLLs\n..\\tools\n')   # sans « import site » : aucun paquet du PC


def lisez_moi(nexus, edition=None):
    t = LISEZ_MOI_NEXUS if nexus else LISEZ_MOI
    if not edition:
        return t
    nom = editions.NOMS_MODS[edition]
    t = t.replace('Flameforger\n\n', nom + '\n\n', 1)
    t = t.replace('Installer Flameforger', 'Installer ' + nom).replace('Desinstaller Flameforger', 'Desinstaller ' + nom)
    return t + (f'\nAVEC L\'AUTRE MOD ({" / ".join(editions.NOMS_MODS.values())}) : les deux partagent les mêmes fichiers. Installe la même '
                f'version des deux.\nRetirer seulement {nom} à la main : supprime flameforger\\app\\editions\\{edition}.\n'
                f'WITH THE OTHER MOD: both share the same files. Install the same version of both.\n'
                f'Remove only {nom} by hand: delete flameforger\\app\\editions\\{edition}.\n')


def archiver(sortie, log=print, suffixe='', nom='Flameforger'):
    """dist/Flameforger-<version>.zip (01/12 : winmm.dll + flameforger\\ à la racine) ; renvoie son chemin"""
    import zipfile
    # 07/12 (demande : « range correctement les zip ») : dist/github/ (zip complet, Release GitHub) et dist/nexus/
    # (édition Nexus) ; anciennes versions à la main dans dist/github/anciennes
    rang = os.path.join(os.path.dirname(sortie), 'nexus' if suffixe == '-nexus' else 'github')
    os.makedirs(rang, exist_ok=True)
    z = os.path.join(rang, f'{nom.replace(" ", "")}-{VERSION}{suffixe}.zip')
    if os.path.exists(z):
        os.remove(z)
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as a:
        for d, _, fs in os.walk(sortie):
            for f in sorted(fs):
                p = os.path.join(d, f)
                a.write(p, os.path.relpath(p, sortie))   # 01/12 : racine du zip = dossier du jeu
    log(f'Archive : {z} ({os.path.getsize(z) / 1e6:.0f} Mo)')
    return z


BINAIRES = ('.dll', '.exe', '.pyd')


def _binaire_sans_prenom(p):
    """01/12 (vérification avant publication) : les .dll / .exe compilés ici gardent des chemins du PC (fichier de
    débogage .pdb, fichiers source des messages d'erreur, sous le dossier utilisateur Windows nommé avec le prénom). Remplacés par « builder »
    (MÊME LONGUEUR : rien d'autre ne bouge dans le fichier ; ces chemins ne servent qu'à l'affichage). -> 1 si changé"""
    remplace = 'builder'
    assert len(remplace) == len(PRENOM)
    b = open(p, 'rb').read()
    nb = b
    for sep in ('\\', '/'):
        for enc in ('ascii', 'utf-16-le'):
            nb = nb.replace(f'{sep}Users{sep}{PRENOM}{sep}'.encode(enc), f'{sep}Users{sep}{remplace}{sep}'.encode(enc))
    if nb == b:
        return 0
    assert len(nb) == len(b)
    open(p, 'wb').write(nb)
    return 1


def remplacer_prenom(dossier, exclus=('python', 'tiers', 'kfc-parser'), log=print):
    """remplace PRENOM par AUTEUR dans les fichiers texte d'une copie publiée (jamais dans le projet) ; -> nombre de
    fichiers changés"""
    n = 0
    for d, dirs, fs in os.walk(dossier):
        dirs[:] = [x for x in dirs if x not in exclus]
        for f in fs:
            p = os.path.join(d, f)
            if f.lower().endswith(BINAIRES):
                n += _binaire_sans_prenom(p)
                continue
            if not f.lower().endswith(TEXTES):
                continue
            if os.path.commonpath([os.path.abspath(p), RACINE]) == RACINE and not os.path.abspath(p).startswith(
                    os.path.join(RACINE, 'dist')) and not os.path.abspath(p).startswith(
                    os.path.join(RACINE, 'publication')):
                raise RuntimeError(f'refus : {p} est dans le projet')
            t = open(p, encoding='utf-8', errors='surrogateescape').read()
            if PRENOM in t:
                for motif, par in NETTOYAGE:
                    t = re.sub(motif, par, t)
                open(p, 'w', encoding='utf-8', errors='surrogateescape', newline='').write(t)
                n += 1
    log(f'Prénom retiré des commentaires dans {n} fichier(s)')
    return n


def taille(d):
    return sum(os.path.getsize(os.path.join(a, f)) for a, _, fs in os.walk(d) for f in fs)


def dossier_app(sortie):
    """01/12 : l'appli dans le mod classique (<dossier du jeu>\\flameforger\\app)"""
    return os.path.join(sortie, 'flameforger', 'app')


# 01/12 (demande : « mettre le marché, la grange et la ferme dans les plans à coller ») : plans d'exemple livrés
# dans app\compagnon\plans. PAS de bibliotheque.json (l'installateur recopie par-dessus à chaque mise à jour : il
# écraserait les catégories du joueur) ; seuls ces fichiers-là sont recopiés.
# 07/12 (1.0.5, demande : « seulement quelques modèles de base, pas les miens, en anglais ») : 7 plans simples, palier T1,
# générés par constructions/starter_pack.py
PLANS_EXEMPLES = ('starter_cabin', 'stone_house', 'farm_field', 'market_stall', 'watchtower', 'wall_gate',
                  'open_workshop')


def copier_plans_exemples(app, log=print):
    src = os.path.join(RACINE, 'compagnon', 'plans')
    dest = os.path.join(app, 'compagnon', 'plans')
    os.makedirs(os.path.join(dest, 'miniatures'))
    n = 0
    for p in PLANS_EXEMPLES:
        for suffixe in ('.ecplan', '_3d.png', '_facades.png', '_fabrication.json'):
            f = os.path.join(src, p + suffixe)
            if os.path.isfile(f):
                shutil.copy2(f, dest)
                n += 1
        for m in os.listdir(os.path.join(src, 'miniatures')):
            if m.startswith(p + '.') and m.endswith('.png'):
                shutil.copy2(os.path.join(src, 'miniatures', m), os.path.join(dest, 'miniatures'))
                n += 1
    log(f'Plans d\'exemple : {", ".join(PLANS_EXEMPLES)} ({n} fichiers)')


def construire(sortie=SORTIE, avec_donnees_jeu=False, log=print, nexus=False, edition=None):
    """construit le contenu du dossier du jeu (mod classique) dans `sortie` ; renvoie `sortie`"""
    t0 = time.time()
    if os.path.isdir(sortie):
        shutil.rmtree(sortie)
    os.makedirs(sortie)
    # le mod (winmm.dll + flameforger\) à la racine : le zip se décompresse dans le dossier du jeu
    shutil.copytree(os.path.join(RACINE, 'flameforger', 'paquet'), sortie, dirs_exist_ok=True)
    # menu-jeu.txt du paquet = chemins du PC de développement : jamais livré (sans lui, le mod lance flameforger\app)
    os.remove(os.path.join(sortie, 'flameforger', 'config', 'menu-jeu.txt'))
    app = dossier_app(sortie)
    os.makedirs(app)
    if nexus:                                               # 16/12 : Python téléchargé au 1er lancement
        ecrire_pth(os.path.join(app, 'python'))
        with open(os.path.join(app, 'telechargements.txt'), 'w', encoding='utf-8', newline='\r\n') as x:
            x.write('# Téléchargé par le mod au 1er lancement, SHA-256 vérifié : sha256|url|destination|genre|exclusions\n')
            x.writelines('|'.join(t) + '\n' for t in TELECHARGEMENTS)
    else:
        copier_python(os.path.join(app, 'python'), log)
    exclus = TOOLS_EXCLUS + OUTILS_DEV + OUTILS_MAINTENANCE + OUTILS_PERSO + ([] if avec_donnees_jeu else [os.path.basename(m) for m in DONNEES_JEU])
    shutil.copytree(os.path.join(RACINE, 'tools'), os.path.join(app, 'tools'), ignore=_ignore(exclus))
    kp = os.path.join(app, 'outils', 'kfc-parser')        # programme À PART (GPL-3.0), non modifié
    os.makedirs(kp)
    if not nexus:                                           # Nexus : téléchargé depuis le GitHub de l'auteur
        shutil.copy2(KFC_PARSER, os.path.join(kp, 'kfc-parser.exe'))
    shutil.copy2(KFC_PARSER_LICENCE, os.path.join(kp, 'LICENSE.txt'))
    if nexus:                                               # source complet du même 0.2.0 (GPL), en DOSSIER
        import zipfile
        zipfile.ZipFile(KFC_PARSER_SOURCE).extractall(os.path.join(kp, 'source'))
        origine = KFC_PARSER_ORIGINE.replace('kfc-parser-0.2.0-source.zip (here)', 'folder source (here)')
    else:
        shutil.copy2(KFC_PARSER_SOURCE, kp)                 # source complet du même 0.2.0 (GPL)
        origine = KFC_PARSER_ORIGINE
    with open(os.path.join(kp, 'LISEZ-MOI.txt'), 'w', encoding='utf-8', newline='\r\n') as x:
        x.write(origine)
    with open(os.path.join(sortie, 'flameforger', 'LISEZ-MOI.txt'), 'w', encoding='utf-8', newline='\r\n') as x:
        x.write(lisez_moi(nexus, edition))
    if edition:                                             # 24/12 : marqueur du mod (tools/editions.py)
        os.makedirs(os.path.join(app, 'editions'))
        with open(os.path.join(app, 'editions', edition), 'w', encoding='ascii') as x:
            x.write(editions.NOMS_MODS[edition])
    # installateur : script + textes dans flameforger\installation, deux .bat à la racine (fins de ligne Windows)
    if not nexus:
        inst = os.path.join(sortie, 'flameforger', 'installation')
        os.makedirs(inst)
        for f in ('installer.ps1', 'textes.json'):
            shutil.copy2(os.path.join(INSTALLATEUR, f), inst)
        for f in ('Installer Flameforger.bat', 'Desinstaller Flameforger.bat'):
            t = open(os.path.join(INSTALLATEUR, f), encoding='ascii').read()
            if edition:
                nom = editions.NOMS_MODS[edition]
                t = t.replace('installer.ps1"', f'installer.ps1" -Edition {edition}').replace('Flameforger :', nom + ' :')
                f = f.replace('Flameforger', nom)
            with open(os.path.join(sortie, f), 'w', encoding='ascii', newline='\r\n') as x:
                x.write(t)
    # 01/12 (vérification avant publication) : licence de Flameforger + liste des tiers aussi dans le zip (avant :
    # seulement dans le dépôt GitHub) ; mêmes textes que le dépôt
    import preparer_depot
    for nom, texte in (('LICENSE.txt', preparer_depot.LICENCE.format(auteur=AUTEUR)),
                       ('THIRD-PARTY.md', preparer_depot.TIERS)):
        with open(os.path.join(sortie, 'flameforger', 'licences', nom), 'w', encoding='utf-8', newline='\r\n') as x:
            x.write(texte)
    if edition != 'coffres':                                # pas de plans à poser dans le mod des coffres
        copier_plans_exemples(app, log)
    remplacer_prenom(sortie, log=log)                     # pseudo d'auteur dans la copie publiée
    if nexus:                                               # aucun script ni archive (ex. fetch_macholib.bat de Python)
        for d, _, fs in os.walk(sortie):
            for f in fs:
                if f.lower().endswith(NEXUS_INTERDITS):
                    os.remove(os.path.join(d, f))
                    log(f'Édition Nexus : retiré {os.path.relpath(os.path.join(d, f), sortie)}')
    if avec_donnees_jeu:
        log('⚠ DONNÉES DU JEU COPIÉES (--avec-donnees-jeu) : essai sur ce PC seulement, NE PAS PUBLIER')
    log(f'Appli autonome : {sortie} ({taille(sortie) / 1e6:.0f} Mo, {time.time() - t0:.0f} s)')
    return sortie


if __name__ == '__main__':
    a = sys.argv[1:]
    nx = '--nexus' in a
    s = a[a.index('--sortie') + 1] if '--sortie' in a else (SORTIE + '-nexus' if nx else SORTIE)
    ed = a[a.index('--edition') + 1] if '--edition' in a else None
    if ed and ed not in editions.EDITIONS:
        sys.exit('--edition : ' + ' ou '.join(editions.EDITIONS))
    d = construire(s, '--avec-donnees-jeu' in a, nexus=nx, edition=ed)
    if '--zip' in a:
        if '--avec-donnees-jeu' in a:
            sys.exit("refus : pas d'archive avec les données du jeu (on ne peut pas les distribuer)")
        archiver(d, suffixe='-nexus' if nx else '', nom=editions.NOMS_MODS[ed] if ed else 'Flameforger')
