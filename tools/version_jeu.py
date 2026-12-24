"""25/11 : prévenir quand le jeu s'est mis à jour et que le mod Flameforger ne connaît plus sa version.

Comment le mod reconnaît le jeu (journal « [profil] » de <jeu>/flameforger/logs, écrit par
flameforger_game_profile_discovery_log de flameforger/leger/src/lib.rs, et profils JSON) :
  * il calcule le SHA-256 du fichier enshrouded.exe ENTIER (« Current executable image read. identity={sha256…} ») ;
  * il parcourt <jeu>/flameforger/runtime/profiles/**/*.json (copie de flameforger/paquet/flameforger/runtime/
    profiles) ; chaque profil a « target » (enshrouded.exe = client, enshrouded_server.exe = serveur) et
    « image » = {sha256, size (taille en mémoire), timestamp (date PE)} ; nom du fichier = n° de build Steam ;
  * un profil dont image.sha256 = SHA-256 de l'exe = « exact » -> choisi (ex. client 26430625, exe du 04/11,
    sha 5d9ef2f1…). Sinon le mod tente une « découverte » automatique (profil « beta_… », non garanti) et nos
    fonctions à adresses fixes (pièces, etc.) refusent : coller en jeu ne marchera pas.
Ici : même comparaison (SHA-256 de l'exe installé contre les image.sha256 des profils installés), hash gardé en cache
par (taille, date) de l'exe dans compagnon/version_jeu_cache.json -> ~1 ms une fois le cache fait.
Jeu introuvable, mod absent, lecture impossible : None (jamais de fausse alerte). LECTURE SEULE du dossier du jeu.

Usage (compagnon, en jeu) : try: import version_jeu; msg = version_jeu.alerte() ... except Exception: msg = None
"""
import glob
import hashlib
import json
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(RACINE, 'compagnon', 'version_jeu_cache.json')
from chemins import JEU_HABITUEL as JEU_DEFAUT   # 30/11 : tools/chemins.py
EXE = 'enshrouded.exe'
# 30/11 (demande : « message avec le lien nexus de mon mod pour télécharger le patch ») : vérification HORS LIGNE
# seulement (choix : aucun accès internet) ; le lien est montré, ouvert par le bouton de l'appli.
# Page Nexus de Flameforger (mod n° 565 depuis le 24/12, nouveau titre) ; repli aussi dans compagnon.py.
NEXUS_URL = 'https://www.nexusmods.com/enshrouded/mods/565'
# Chest Finder installé seul (page Nexus 567, créée le 24/12).
URL_COFFRES = 'https://www.nexusmods.com/enshrouded/mods/567'
MESSAGE = ("Le jeu a été mis à jour : Flameforger n'est plus à jour, coller en jeu ne marchera pas. "
           "Télécharge la mise à jour de Flameforger sur Nexus Mods.")
# bulle en jeu au lancement du jeu (pas de clic possible dans le jeu : le bouton est dans le menu Flameforger)
MESSAGE_EN_JEU = ("Le jeu a été mis à jour : Flameforger n'est plus à jour. "
                  "Télécharge la mise à jour sur Nexus Mods (bouton « Télécharger la mise à jour » dans le menu "
                  "Flameforger).")


def _steam_racines():
    """dossiers Steam possibles (30/11 : tools/chemins.py)"""
    import chemins
    return chemins.steam_racines()


def dossier_jeu():
    """dossier d'installation d'Enshrouded (celui qui contient enshrouded.exe) ou None (30/11 : tools/chemins.py :
    réglage manuel, chemin Steam habituel, bibliothèques Steam + appmanifest)"""
    import chemins
    return chemins.trouver_jeu()


def profils_connus(dossier_profils):
    """{sha256: id} des profils CLIENT (target enshrouded.exe) d'un dossier runtime/profiles"""
    connus = {}
    for f in glob.glob(os.path.join(dossier_profils, '**', '*.json'), recursive=True):
        try:
            d = json.load(open(f, encoding='utf-8'))
            if str(d.get('target', '')).lower() != EXE:
                continue
            sha = str((d.get('image') or {}).get('sha256', '')).lower()
            if len(sha) == 64:
                connus[sha] = d.get('id') or os.path.splitext(os.path.basename(f))[0]
        except Exception:                             # profil illisible : ignoré (comme le mod)
            continue
    return connus


def _lire_cache(cache):
    try:
        d = json.load(open(cache, encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def sha_exe(exe, cache=CACHE):
    """SHA-256 du fichier `exe` ; gardé en cache par (chemin, taille, date) -> on ne relit 35 Mo qu'après une mise à
    jour du jeu. None si illisible."""
    try:
        s = os.stat(exe)
    except OSError:
        return None
    cle = f'{os.path.normcase(os.path.abspath(exe))}|{s.st_size}|{s.st_mtime_ns}'
    c = _lire_cache(cache) if cache else {}
    sha = c.get(cle)
    if isinstance(sha, str) and len(sha) == 64:
        return sha
    try:
        h = hashlib.sha256()
        with open(exe, 'rb') as f:
            for bloc in iter(lambda: f.read(1 << 20), b''):
                h.update(bloc)
        sha = h.hexdigest()
    except OSError:                                   # exe en cours de mise à jour par Steam, etc.
        return None
    if cache:
        try:
            c = {k: v for k, v in c.items() if not k.startswith(cle.split('|')[0] + '|')}   # un seul exe par chemin
            c[cle] = sha
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            tmp = cache + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(c, f, indent=1)
            os.replace(tmp, cache)
        except Exception:
            pass
    return sha


def etat(jeu=None, profils=None, cache=CACHE):
    """détail : {'jeu', 'exe', 'sha', 'profil' (id du profil exact ou None), 'connu' (True / False / None =
    on ne sait pas), 'raison'}. jeu = dossier du jeu (défaut : trouvé tout seul) ; profils = dossier
    runtime/profiles (défaut : <jeu>/flameforger/runtime/profiles ; absent = mod pas installé -> on ne sait pas)."""
    r = {'jeu': None, 'exe': None, 'sha': None, 'profil': None, 'connu': None, 'raison': ''}
    try:
        jeu = jeu or dossier_jeu()
        r['jeu'] = jeu
        exe = os.path.join(jeu, EXE) if jeu else None
        if not exe or not os.path.isfile(exe):
            r['raison'] = 'jeu introuvable'
            return r
        r['exe'] = exe
        if profils is None:
            profils = os.path.join(jeu, 'flameforger', 'runtime', 'profiles')
            if not os.path.isdir(profils):            # mod pas installé : rien à dire sur la version
                r['raison'] = 'mod Flameforger pas installé dans le jeu'
                return r
        connus = profils_connus(profils)
        if not connus:
            r['raison'] = 'aucun profil lisible'
            return r
        sha = sha_exe(exe, cache)
        r['sha'] = sha
        if not sha:
            r['raison'] = 'exe illisible'
            return r
        r['profil'] = connus.get(sha)
        r['connu'] = r['profil'] is not None
        r['raison'] = f'profil exact {r["profil"]}' if r['connu'] else 'aucun profil pour cet exe'
    except Exception as ex:                           # jamais d'exception vers l'appli
        r['connu'], r['raison'] = None, f'erreur {ex!r}'
    return r


def profil_actif():
    """04/12 : contenu (dict) du profil installé qui correspond EXACTEMENT à l'exe du jeu, ou None (même règle que
    etat ; sert aux réglages Flameforger rangés dans le profil, ex. flameforgerGhostLayout)"""
    try:
        e = etat()
        if not e['connu']:
            return None
        dossier = os.path.join(e['jeu'], 'flameforger', 'runtime', 'profiles')
        for f in glob.glob(os.path.join(dossier, '**', '*.json'), recursive=True):
            try:
                d = json.load(open(f, encoding='utf-8'))
            except Exception:
                continue
            if str((d.get('image') or {}).get('sha256', '')).lower() == e['sha'] and                     str(d.get('target', '')).lower() == EXE:
                return d
    except Exception:
        pass
    return None


def alerte(jeu=None, profils=None, cache=CACHE):
    """None si l'exe installé a un profil connu du mod (ou si on ne peut pas savoir) ; sinon un message court"""
    try:
        return MESSAGE if etat(jeu, profils, cache)['connu'] is False else None
    except Exception:
        return None


def url_maj():
    import editions
    return URL_COFFRES if editions.presentes() == ['coffres'] else NEXUS_URL


def ouvrir_page_maj():
    """ouvre la page Nexus du mod dans le navigateur ; False si impossible"""
    try:
        import webbrowser
        return bool(webbrowser.open(url_maj()))
    except Exception:
        return False


if __name__ == '__main__':
    import time
    t = time.perf_counter()
    e = etat()
    print(e)
    print('alerte :', alerte(), f'({time.perf_counter() - t:.3f} s)')
