"""30/11 (publication) : DOSSIER DU JEU et DOSSIER DES SAUVEGARDES trouvés tout seuls, chez n'importe quel joueur.

Avant : chemin Steam habituel écrit en dur dans 6 fichiers (kfc_lecture, moteur, stock_direct, vers_shroudforge,
version_jeu, capture). Maintenant tous lisent JEU / SAUVEGARDES d'ici.

Dossier du jeu (celui qui contient enshrouded.exe), dans l'ordre :
  1. réglage manuel : compagnon/chemins.json {"jeu": "..."} ou variable FLAMEFORGER_JEU ;
  2. chemin Steam habituel (C:\\Program Files (x86)\\Steam\\steamapps\\common\\Enshrouded) ;
  3. dossiers Steam du registre + toutes les bibliothèques de steamapps/libraryfolders.vdf ; dans chacune, le dossier
     donné par appmanifest_1203620.acf (« installdir », appli Steam d'Enshrouded) ou « Enshrouded ».
Dossier des sauvegardes (celui qui contient world0.ksd…), dans l'ordre :
  1. réglage manuel : compagnon/chemins.json {"sauvegardes": "..."} ou variable FLAMEFORGER_SAUVEGARDES ;
  2. <Parties enregistrées>\\keen games\\Enshrouded\\default (jeu 1.0) ou Steam Cloud (Steam userdata\\*\\1203620\\remote),
     celui qui a été sauvegardé le plus récemment ;
  3. autre sous-dossier de keen games\\Enshrouded qui a des world*.ksd (le plus récemment sauvegardé) ;
  4. ancien emplacement <Parties enregistrées>\\Enshrouded.
Rien trouvé : chemins habituels (comme avant), et trouve() le dit (None). LECTURE SEULE : rien n'est jamais écrit
ici, sauf par regler() (fichier de l'appli compagnon/chemins.json, jamais dans le jeu).
"""
import glob
import json
import os
import re

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGLAGE = os.path.join(RACINE, 'compagnon', 'chemins.json')
EXE = 'enshrouded.exe'
APPID = '1203620'                                   # Enshrouded sur Steam
STEAM_HABITUEL = r'C:\Program Files (x86)\Steam'
JEU_HABITUEL = os.path.join(STEAM_HABITUEL, 'steamapps', 'common', 'Enshrouded')
SAUV_RACINE = os.path.join(os.path.expanduser('~'), 'Saved Games', 'keen games', 'Enshrouded')
SAUV_HABITUEL = os.path.join(SAUV_RACINE, 'default')


def _reglage(cle, var):
    v = os.environ.get(var)
    if not v:
        try:
            v = json.load(open(REGLAGE, encoding='utf-8')).get(cle)
        except Exception:
            v = None
    return os.path.normpath(v) if isinstance(v, str) and v.strip() else None


def regler(jeu=None, sauvegardes=None):
    """garde un choix manuel (chaîne vide = revenir à la détection) ; prend effet au prochain lancement"""
    try:
        d = json.load(open(REGLAGE, encoding='utf-8'))
        d = d if isinstance(d, dict) else {}
    except Exception:
        d = {}
    for cle, v in (('jeu', jeu), ('sauvegardes', sauvegardes)):
        if v is not None:
            if v:
                d[cle] = v
            else:
                d.pop(cle, None)
    os.makedirs(os.path.dirname(REGLAGE), exist_ok=True)
    with open(REGLAGE, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def steam_racines():
    """dossiers Steam possibles (registre, puis emplacements habituels), sans doublon"""
    r = []
    try:
        import winreg
        for ruche, cle, val in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
                                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath'),
                                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam', 'InstallPath')):
            try:
                with winreg.OpenKey(ruche, cle) as k:
                    r.append(os.path.normpath(winreg.QueryValueEx(k, val)[0]))
            except OSError:
                pass
    except ImportError:
        pass
    r += [STEAM_HABITUEL, r'C:\Program Files\Steam']
    vus, out = set(), []
    for x in r:
        if os.path.normcase(x) not in vus:
            vus.add(os.path.normcase(x))
            out.append(x)
    return out


def bibliotheques(racines=None):
    """toutes les bibliothèques Steam (dossiers qui contiennent steamapps), sans doublon"""
    out, vus = [], set()
    for s in (racines if racines is not None else steam_racines()):
        biblis = [s]
        try:
            vdf = open(os.path.join(s, 'steamapps', 'libraryfolders.vdf'), encoding='utf-8', errors='replace').read()
            biblis += [os.path.normpath(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s+"([^"]+)"', vdf)]
        except OSError:
            pass
        for b in biblis:
            if os.path.normcase(b) not in vus:
                vus.add(os.path.normcase(b))
                out.append(b)
    return out


def _installdir(bibli):
    try:
        acf = open(os.path.join(bibli, 'steamapps', f'appmanifest_{APPID}.acf'), encoding='utf-8',
                   errors='replace').read()
        m = re.search(r'"installdir"\s+"([^"]+)"', acf)
        return m.group(1) if m else None
    except OSError:
        return None


def _est_jeu(d):
    return bool(d) and os.path.isfile(os.path.join(d, EXE))


def jeu_autour(racine=RACINE):
    """01/12 MOD CLASSIQUE : appli livrée dans <jeu>\\flameforger\\app -> dossier du jeu, sinon None"""
    mod = os.path.dirname(os.path.abspath(racine))
    jeu = os.path.dirname(mod)
    if os.path.basename(mod).lower() == 'flameforger' and _est_jeu(jeu):
        return jeu
    return None


def mod_classique(racine=RACINE):
    """l'appli tourne depuis le dossier du mod dans le jeu (zip décompressé dans le dossier du jeu) ?"""
    return jeu_autour(racine) is not None


def trouver_jeu(racines=None):
    """dossier d'Enshrouded (contient enshrouded.exe) ou None"""
    d = _reglage('jeu', 'FLAMEFORGER_JEU')
    if _est_jeu(d):
        return d
    if racines is None and jeu_autour():          # 01/12 : mod classique, le jeu est autour de l'appli
        return jeu_autour()
    if racines is None and _est_jeu(JEU_HABITUEL):
        return JEU_HABITUEL
    for b in bibliotheques(racines):
        for nom in dict.fromkeys(n for n in (_installdir(b), 'Enshrouded') if n):
            d = os.path.join(b, 'steamapps', 'common', nom)
            if _est_jeu(d):
                return d
    return None


def _a_des_mondes(d):
    return bool(d) and os.path.isdir(d) and bool(glob.glob(os.path.join(d, 'world*.ksd')))


def _plus_recent(dossiers):
    def date(d):
        return max((os.path.getmtime(f) for f in glob.glob(os.path.join(d, 'world*.ksd'))), default=0)
    dossiers = [d for d in dossiers if _a_des_mondes(d)]
    return max(dossiers, key=date) if dossiers else None


def trouver_sauvegardes(sauv_racine=None, racines=None):
    """dossier des sauvegardes (contient world*.ksd) ou None"""
    d = _reglage('sauvegardes', 'FLAMEFORGER_SAUVEGARDES')
    if _a_des_mondes(d):
        return d
    base = sauv_racine or SAUV_RACINE
    nuage = []                                    # 31/12 : mondes Steam Cloud (menu « Steam Cloud » du jeu)
    for s in (racines if racines is not None else steam_racines()):
        nuage += glob.glob(os.path.join(s, 'userdata', '*', APPID, 'remote'))
    d = _plus_recent([os.path.join(base, 'default')] + nuage)
    if d:
        return d
    d = _plus_recent(glob.glob(os.path.join(base, '*')))
    if d:
        return d
    return _plus_recent([os.path.join(os.path.dirname(os.path.dirname(base)), 'Enshrouded')])


def etat():
    """texte court pour le journal / les paramètres"""
    j, s = trouver_jeu(), trouver_sauvegardes()
    return (f"jeu : {j or 'INTROUVABLE (' + JEU_HABITUEL + ')'} ; "
            f"sauvegardes : {s or 'INTROUVABLES (' + SAUV_HABITUEL + ')'}")


# trouvés une fois au chargement (quelques ms) ; rien trouvé -> chemins habituels, comme avant le 30/11
JEU = trouver_jeu() or JEU_HABITUEL
SAUVEGARDES = trouver_sauvegardes() or SAUV_HABITUEL


if __name__ == '__main__':
    print(etat())
