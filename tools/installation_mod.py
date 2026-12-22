"""30/11 (publication) : INSTALLER / METTRE À JOUR / RETIRER le mod en jeu depuis l'appli (remplace les .bat de
Raccourcis\\ qui avaient le chemin du jeu écrit en dur). Dossier du jeu : tools/chemins.py.

Le mod = flameforger/paquet : winmm.dll (à côté de enshrouded.exe) + dossier flameforger\\ (DLL, profils, licences,
config). Ce que fait installer(), JEU FERMÉ seulement :
  * un AUTRE chargeur de mods est là (ShroudForge : dossier shroudforge\\ + winmm / dinput8 / dbghelp + mods\\ ; ou un
    winmm.dll qui n'est pas le nôtre) -> il est RANGÉ (déplacé, jamais supprimé) dans compagnon/mods_ranges/<date>/ ;
    « Retirer le mod » propose de le remettre ;
  * copie les fichiers du paquet (chaque fichier écrit à côté puis remplacé d'un coup) ; garde ce que le mod a
    créé (commandes, annulation, journaux…) ;
  * écrit config\\menu-jeu.txt avec les chemins DE CE PC (programme Python sans fenêtre, compagnon.py --en-jeu {pid},
    dossier de l'appli) : le fichier du paquet contient ceux du PC de développement. Un menu-jeu.txt déjà installé
    qui pointe vers ce dossier et un programme existant est gardé tel quel.
retirer() : JEU FERMÉ ; winmm.dll + flameforger\\ à la Corbeille (récupérables) ; remet le dernier chargeur rangé si
demandé. etat() : 'absent' / 'a_jour' / 'ancien' (+ autre chargeur présent ?). Rien n'est jamais écrit dans les
sauvegardes.
Ligne de commande : py tools/installation_mod.py [etat|installer|retirer]
"""
import hashlib
import json
import os
import shutil
import sys
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAQUET = os.path.join(RACINE, 'flameforger', 'paquet')
RANGES = os.path.join(RACINE, 'compagnon', 'mods_ranges')
DOSSIER = 'flameforger'
MENU = os.path.join('config', 'menu-jeu.txt')
AUTRES_SF = ('winmm.dll', 'dinput8.dll', 'dbghelp.dll', 'shroudforge', 'mods')   # ShroudForge (comme l'ancien .bat)


def _jeu(jeu=None):
    if jeu:
        return jeu
    import chemins
    return chemins.trouver_jeu()


def jeu_lance():
    """enshrouded.exe tourne ? (en cas de doute : oui -> on ne touche pas au dossier du jeu)"""
    try:
        import moteur
        return moteur.processus_present('enshrouded.exe')
    except Exception:
        return True


def fichiers_paquet(paquet=PAQUET):
    """chemins relatifs de tous les fichiers du paquet"""
    out = []
    for d, _, fs in os.walk(paquet):
        for f in fs:
            out.append(os.path.relpath(os.path.join(d, f), paquet))
    return sorted(out)


def _sha(f):
    h = hashlib.sha256()
    with open(f, 'rb') as x:
        for b in iter(lambda: x.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _pareil(a, b):
    try:
        return os.path.getsize(a) == os.path.getsize(b) and _sha(a) == _sha(b)
    except OSError:
        return False


CHARGEUR_KILN = 'flameforger-chargeur.dll'


def sous_kiln(jeu):
    """édition Kiln posée : le module natif de Kiln charge le chargeur sous un autre nom (pas de winmm.dll)"""
    return os.path.isfile(os.path.join(jeu, 'kiln', 'native', 'flameforger', 'native.json'))


def _dans_le_jeu(jeu, f):
    """chemin, dans le dossier du jeu, du fichier f du paquet"""
    return os.path.join(jeu, CHARGEUR_KILN if f == 'winmm.dll' and sous_kiln(jeu) else f)


def autre_chargeur(jeu):
    """liste des éléments d'un autre chargeur de mods dans le dossier du jeu (à ranger avant d'installer)"""
    if os.path.isdir(os.path.join(jeu, 'shroudforge')):
        return [n for n in AUTRES_SF if os.path.exists(os.path.join(jeu, n))]
    if os.path.isfile(os.path.join(jeu, 'winmm.dll')) and not os.path.isdir(os.path.join(jeu, DOSSIER)):
        return ['winmm.dll']
    return []


def etat(jeu=None, paquet=PAQUET):
    """{'jeu': dossier ou None, 'mod': 'absent' | 'a_jour' | 'ancien', 'autre': [...], 'lance': bool}"""
    jeu = _jeu(jeu)
    r = {'jeu': jeu, 'mod': 'absent', 'autre': [], 'lance': False}
    if not jeu:
        return r
    try:                                  # 01/12 MOD CLASSIQUE : l'appli est DANS le mod (<jeu>\flameforger\app)
        import chemins
        if chemins.mod_classique():
            r['mod'] = 'classique'
            return r
    except Exception:
        pass
    r['autre'] = autre_chargeur(jeu)
    r['lance'] = jeu_lance()
    if os.path.isfile(_dans_le_jeu(jeu, 'winmm.dll')) and os.path.isdir(os.path.join(jeu, DOSSIER)):
        a_jour = all(_pareil(os.path.join(paquet, f), _dans_le_jeu(jeu, f))
                     for f in fichiers_paquet(paquet) if os.path.normcase(f) != os.path.normcase(os.path.join(DOSSIER, MENU)))
        r['mod'] = 'a_jour' if a_jour else 'ancien'
    return r


def texte_etat(e):
    if not e['jeu']:
        return 'Jeu introuvable : choisis son dossier.'
    if e['mod'] == 'classique':
        return ("Mod installé dans le dossier du jeu. Pour le retirer : jeu fermé, supprime winmm.dll et le dossier "
                "flameforger du dossier du jeu.")
    if e['mod'] == 'a_jour':
        return 'Mod en jeu installé et à jour.'
    if e['mod'] == 'ancien':
        return 'Mod en jeu installé, une nouvelle version est prête.'
    if e['autre']:
        return 'Mod en jeu pas installé (un autre chargeur de mods est présent).'
    return 'Mod en jeu pas installé.'


def programme_sans_fenetre():
    """Python sans fenêtre de console (pythonw.exe à côté de l'interpréteur actuel), sinon l'interpréteur"""
    d = os.path.dirname(sys.executable)
    for nom in ('pythonw.exe',):
        if os.path.isfile(os.path.join(d, nom)):
            return os.path.join(d, nom)
    return sys.executable


def texte_menu(racine=RACINE, programme=None):
    return '\n'.join([programme or programme_sans_fenetre(),
                      '"%s" --en-jeu {pid}' % os.path.join(racine, 'tools', 'compagnon.py'), racine]) + '\n'


def _menu_valable(f, racine=RACINE):
    try:
        l = [x.strip() for x in open(f, encoding='utf-8').read().splitlines()]
        return (len(l) >= 3 and os.path.isfile(l[0]) and os.path.normcase(os.path.normpath(l[2]))
                == os.path.normcase(os.path.normpath(racine)))
    except OSError:
        return False


def _copier(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.nouveau'
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def installer(jeu=None, paquet=PAQUET, ranges=RANGES, racine=RACINE, log=print):
    """installe ou met à jour le mod ; renvoie (ok, message)"""
    jeu = _jeu(jeu)
    if not jeu:
        return False, 'Jeu introuvable : choisis son dossier dans les Paramètres.'
    if jeu_lance():
        return False, "Ferme d'abord le jeu, puis recommence."
    if not os.path.isfile(os.path.join(paquet, 'winmm.dll')):
        return False, 'Paquet du mod introuvable : réinstalle Flameforger.'
    menu_jeu = os.path.join(jeu, DOSSIER, MENU)
    garder_menu = _menu_valable(menu_jeu, racine)
    autres = autre_chargeur(jeu)
    if autres:
        dest = os.path.join(ranges, time.strftime('%Y%m%d-%H%M%S'))
        os.makedirs(dest, exist_ok=True)
        faits = []
        for n in autres:
            shutil.move(os.path.join(jeu, n), os.path.join(dest, n))
            faits.append(n)
        json.dump({'jeu': jeu, 'elements': faits, 'date': time.strftime('%d/%m/%Y %H:%M')},
                  open(os.path.join(dest, 'ranges.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        log(f"Autre chargeur de mods rangé dans {dest}")
    deja = os.path.isdir(os.path.join(jeu, DOSSIER))
    menu_rel = os.path.normcase(os.path.join(DOSSIER, MENU))
    # DLL en dernier : un arrêt en cours de route laisse l'ancienne version qui marche
    fichiers = sorted(fichiers_paquet(paquet), key=lambda f: f.lower().endswith('.dll'))
    for f in fichiers:
        if os.path.normcase(f) == menu_rel:
            continue
        _copier(os.path.join(paquet, f), _dans_le_jeu(jeu, f))
    if not garder_menu:
        os.makedirs(os.path.dirname(menu_jeu), exist_ok=True)
        with open(menu_jeu, 'w', encoding='utf-8', newline='\r\n') as x:
            x.write(texte_menu(racine))
    msg = 'Mod en jeu mis à jour.' if deja else 'Mod en jeu installé.'
    if autres:
        msg += ' Un autre chargeur de mods a été mis de côté (rien de supprimé).'
    return True, msg


def dernier_range(jeu, ranges=RANGES):
    """dossier du dernier chargeur rangé pour ce jeu, ou None"""
    for d in sorted(os.listdir(ranges) if os.path.isdir(ranges) else [], reverse=True):
        try:
            info = json.load(open(os.path.join(ranges, d, 'ranges.json'), encoding='utf-8'))
            if os.path.normcase(info.get('jeu', '')) == os.path.normcase(jeu):
                return os.path.join(ranges, d)
        except Exception:
            continue
    return None


def retirer(jeu=None, remettre=True, ranges=RANGES, corbeille=None, log=print):
    """retire le mod (Corbeille) ; remet le dernier chargeur rangé si `remettre` ; renvoie (ok, message)"""
    jeu = _jeu(jeu)
    if not jeu:
        return False, 'Jeu introuvable : choisis son dossier dans les Paramètres.'
    if jeu_lance():
        return False, "Ferme d'abord le jeu, puis recommence."
    a_retirer = [os.path.join(jeu, n) for n in ('winmm.dll', DOSSIER, CHARGEUR_KILN,
                 os.path.join('kiln', 'native', 'flameforger'), os.path.join('kiln', 'mods', 'flameforger-settings'))
                 if os.path.exists(os.path.join(jeu, n))] if os.path.isdir(os.path.join(jeu, DOSSIER)) else []
    if not a_retirer:
        return False, "Le mod en jeu n'est pas installé."
    if corbeille is None:
        import menage
        corbeille = menage.corbeille
    err = corbeille(a_retirer)
    if err:
        return False, f'Retrait impossible : {err}'
    msg = 'Mod en jeu retiré (fichiers à la Corbeille).'
    d = dernier_range(jeu, ranges) if remettre else None
    if d:
        info = json.load(open(os.path.join(d, 'ranges.json'), encoding='utf-8'))
        for n in info.get('elements', []):
            if os.path.exists(os.path.join(d, n)) and not os.path.exists(os.path.join(jeu, n)):
                shutil.move(os.path.join(d, n), os.path.join(jeu, n))
        os.replace(os.path.join(d, 'ranges.json'), os.path.join(d, 'ranges-remis.json'))
        msg += " L'autre chargeur de mods a été remis."
        log(f'Autre chargeur remis depuis {d}')
    return True, msg


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    action = (sys.argv[1:] or ['etat'])[0]
    if action == 'installer':
        print(installer()[1])
    elif action == 'retirer':
        print(retirer()[1])
    else:
        e = etat()
        print(e['jeu'] or 'jeu introuvable', '-', texte_etat(e))
