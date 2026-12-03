"""Ménage de Flameforger (25/11 : « faire le ménage » ; bouton « 🧹 Faire le ménage… » de ⚙ Paramètres).

Rien n'est supprimé sans clic : bilan() dit CE QUI SERAIT supprimé (tailles) sans rien toucher ; nettoyer(bilan)
met ces fichiers à la CORBEILLE Windows (SHFileOperation + FOF_ALLOWUNDO : récupérables) et revérifie avant chaque
groupe que rien ne tourne (jeu, vue 3D).

Ce qui est GARDÉ, toujours (lu dans flameforger/leger/src/lib.rs, tools/vers_flameforger.py, tools/moteur.py) :
- dossier du mod dans le jeu (<jeu>/flameforger) : refusé si le jeu tourne (le mod y lit / écrit) ;
  * commandes/ : chaque .ffp = un collage EN ATTENTE -> jamais touché ; seuls les « .tmp » abandonnés de plus
    d'un jour (écriture coupée de vers_flameforger.deposer) partent ;
  * annulation/ : « annuler-<nom>-<heure>.ffp » = l'état d'avant un collage ; « Annuler » (vers_flameforger.annuler)
    prend le plus récent, le renomme « .utilise » et remonte d'un cran au suivant -> on garde les GARDE_ANNUL plus
    récents et tous ceux de moins de JOURS_ANNUL jours (au moins 30 annulations de suite possibles) ; les « .utilise »
    (déjà rejoués) et « annuler-annuler-… » (état d'avant une annulation : rien ne les relit) : 10 plus récents +
    ceux de moins de 2 jours ;
  * faits/ : commandes déjà traitées (le mod ne les relit jamais ; seul l'outil retirer_objets_collage.py prend la
    plus récente d'un plan) -> 20 plus récentes + celles de moins de 7 jours ;
  * cache/ : NON TOUCHÉ. Il contient la copie de enshrouded.exe qui sert de RÉFÉRENCE au mod pour suivre la
    prochaine MISE À JOUR du jeu (game-profile-discovery : « exact baseline for the next game update ») : elle n'est
    recréée qu'au lancement d'un jeu PAS encore mis à jour -> la vider avant une mise à jour casserait le suivi.
- compagnon/vue3d/edge_profil : seulement les CACHES d'Edge (Cache, Code Cache, GPUCache, caches des Service Worker,
  shaders, component_crx_cache, BrowserMetrics), jamais les réglages / l'état du profil ; refusé si la vue 3D tourne
  (fichier « lockfile » du profil tenu par Edge, ou n° compagnon_pid.txt vivant).
- compagnon/avant_copie (monde d'avant chaque copie, sert à « Annuler la dernière copie » = le plus récent du
  monde, et à « Mondes sauvegardés ») : par monde, les 5 copies les plus récentes + celles de moins de 3 jours ;
  « avant annulation / restauration » : 3 plus récentes + moins de 3 jours ; + les chemins passés dans `garder`.
- compagnon/historique (sauvegardes du jeu vues ; l'appli en garde déjà 40 au plus, moteur.KEEP) : par monde les 15
  plus récentes (ce que montre « Mondes sauvegardés ») + celles qui accompagnent une copie gardée (même heure : sert
  à savoir si le jeu a sauvegardé depuis la copie) + le point de départ (`garder`).
"""
import ctypes
import os
import time

JOUR = 86400.0
GARDE_ANNUL, JOURS_ANNUL = 30, 7          # annulation/ : fichiers encore utilisables par « Annuler »
GARDE_ANNUL_VIEUX, JOURS_ANNUL_VIEUX = 10, 2   # annulation/ : .utilise, annuler-annuler-…
GARDE_FAITS, JOURS_FAITS = 20, 7
GARDE_COPIES, GARDE_AVANT, JOURS_COPIES = 5, 3, 3
GARDE_HIST = 15
JOURS_TMP = 1

# caches d'Edge (chemins relatifs au profil) : tout le reste du profil (réglages, Local State, Preferences…) reste
CACHES_EDGE = ('Default/Cache', 'Default/Code Cache', 'Default/GPUCache', 'Default/Service Worker/CacheStorage',
               'Default/Service Worker/ScriptCache', 'Default/DawnCache', 'Default/DawnGraphiteCache',
               'Default/DawnWebGPUCache', 'GrShaderCache', 'ShaderCache', 'GraphiteDawnCache', 'GPUPersistentCache',
               'component_crx_cache', 'BrowserMetrics', 'BrowserMetrics-spare.pma')


# ------------------------------------------------------------------ outils
def taille(chemin):
    """taille d'un fichier ou d'un dossier (récursif) en octets ; 0 si illisible"""
    try:
        if os.path.isfile(chemin):
            return os.path.getsize(chemin)
    except OSError:
        return 0
    t = 0
    for d, _sd, fs in os.walk(chemin):
        for f in fs:
            try:
                t += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return t


def lisible(o):
    """1234567 -> « 1,2 Mo »"""
    for u, k in (('Go', 1 << 30), ('Mo', 1 << 20), ('ko', 1 << 10)):
        if o >= k:
            v = o / k
            return (f'{v:.1f}' if v < 10 else f'{v:.0f}').replace('.', ',') + ' ' + u
    return f'{o} o'


def _mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _a_jeter(chemins, n, jours, maintenant):
    """chemins hors des `n` plus récents ET plus vieux que `jours` jours"""
    tri = sorted(chemins, key=_mtime, reverse=True)
    return [p for p in tri[n:] if maintenant - _mtime(p) > jours * JOUR]


def _fichiers(dossier):
    try:
        return [os.path.join(dossier, f) for f in os.listdir(dossier) if os.path.isfile(os.path.join(dossier, f))]
    except OSError:
        return []


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


# ------------------------------------------------------------------ « est-ce que ça tourne ? »
def jeu_lance():
    """enshrouded.exe tourne ? (en cas de doute : oui, on ne touche pas au dossier du jeu)"""
    try:
        import moteur
        return moteur.processus_present('enshrouded.exe')
    except Exception:
        return True


def _pid_vivant(pid):
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259
    except Exception:
        return False


def edge_lance(profil):
    """la vue 3D (Edge lancé avec CE profil) tourne ? lockfile tenu par Edge, ou n° de compagnon_pid.txt vivant"""
    lock = os.path.join(profil, 'lockfile')
    if os.path.exists(lock):
        try:
            with open(lock, 'rb'):
                pass
        except OSError:
            return True                       # Edge le tient ouvert : il tourne
    try:
        pid = int(open(os.path.join(profil, 'compagnon_pid.txt')).read().strip() or 0)
    except (OSError, ValueError):
        pid = 0
    return bool(pid) and _pid_vivant(pid)


# ------------------------------------------------------------------ cibles
def cibles_jeu(dossier, maintenant=None):
    """[(chemin, pourquoi)] dans le dossier du mod (<jeu>/flameforger)"""
    maintenant = maintenant or time.time()
    out = []
    fa = _fichiers(os.path.join(dossier, 'faits'))
    out += [(p, 'commande déjà faite') for p in _a_jeter(fa, GARDE_FAITS, JOURS_FAITS, maintenant)]
    an = _fichiers(os.path.join(dossier, 'annulation'))
    actifs = [p for p in an if os.path.basename(p).startswith('annuler-') and p.endswith('.ffp')
              and not os.path.basename(p).startswith('annuler-annuler-')]
    vieux = [p for p in an if p not in actifs]
    out += [(p, 'annulation ancienne') for p in _a_jeter(actifs, GARDE_ANNUL, JOURS_ANNUL, maintenant)]
    out += [(p, 'annulation déjà utilisée') for p in _a_jeter(vieux, GARDE_ANNUL_VIEUX, JOURS_ANNUL_VIEUX,
                                                              maintenant)]
    for p in _fichiers(os.path.join(dossier, 'commandes')):
        if p.endswith('.tmp') and maintenant - _mtime(p) > JOURS_TMP * JOUR:   # jamais un .ffp (en attente)
            out.append((p, 'commande abandonnée (.tmp)'))
    return out


def cibles_edge(profil):
    return [(os.path.join(profil, *r.split('/')), 'cache d\'Edge') for r in CACHES_EDGE
            if os.path.exists(os.path.join(profil, *r.split('/')))]


def _monde_heure(nom):
    """« world0_20261118-101540_avant_annulation.ksd » -> ('world0', '20261118-101540')"""
    base = nom[:-4] if nom.endswith('.ksd') else nom
    parts = base.split('_')
    return (parts[0], parts[1]) if len(parts) > 1 else (base, '')


def cibles_copies(travail, garder=(), maintenant=None):
    """(cibles avant_copie, cibles historique) ; garder = chemins à ne jamais toucher (point de départ, dernière
    copie de la session…)"""
    maintenant = maintenant or time.time()
    garde = {_norm(p) for p in garder if p}
    bak, hist = os.path.join(travail, 'avant_copie'), os.path.join(travail, 'historique')
    par_monde = {}
    for p in _fichiers(bak):
        if p.endswith('.ksd'):
            m, _h = _monde_heure(os.path.basename(p))
            par_monde.setdefault(m, ([], []))['_avant_' in os.path.basename(p)].append(p)
    out_bak, heures_gardees = [], set()
    for m, (copies, autres) in par_monde.items():
        jet = set(_a_jeter(copies, GARDE_COPIES, JOURS_COPIES, maintenant))
        jet |= set(_a_jeter(autres, GARDE_AVANT, JOURS_COPIES, maintenant))
        if copies:                                    # « Annuler la dernière copie » : la plus récente, toujours
            jet.discard(max(copies, key=lambda p: os.path.basename(p)))
        for p in sorted(copies + autres):
            if p in jet and _norm(p) not in garde:
                out_bak.append((p, 'monde d\'avant une ancienne copie'))
            else:
                heures_gardees.add(_monde_heure(os.path.basename(p)))
    out_hist = []
    snaps = {}
    for p in _fichiers(hist):
        if p.endswith('.ksd'):
            snaps.setdefault(_monde_heure(os.path.basename(p))[0], []).append(p)
    for m, ps in snaps.items():
        tri = sorted(ps, key=lambda p: os.path.basename(p), reverse=True)     # nom = heure : plus récent d'abord
        for p in tri[GARDE_HIST:]:
            if _norm(p) in garde or _monde_heure(os.path.basename(p)) in heures_gardees:
                continue
            out_hist.append((p, 'ancienne sauvegarde vue'))
    return out_bak, out_hist


# ------------------------------------------------------------------ bilan / nettoyage
def _groupe(cle, titre, racine, elements, refus=None, garde=''):
    els = [(p, taille(p), pq) for p, pq in elements]
    return {'cle': cle, 'titre': titre, 'racine': racine, 'elements': els, 'taille': sum(t for _p, t, _q in els),
            'refus': refus, 'garde': garde}


def _dossiers_defaut():
    import vers_flameforger as vf
    import moteur
    return vf.DOSSIER_FF, moteur.DEF_WORK


def bilan(dossier_ff=None, travail=None, garder=(), maintenant=None, verifier=True):
    """ce qui SERAIT supprimé, sans rien toucher : {'groupes': [...], 'total': octets, 'n': nombre}
    verifier=False : ne regarde pas si le jeu / la vue 3D tournent (tests)"""
    if dossier_ff is None or travail is None:
        d_, t_ = _dossiers_defaut()
        dossier_ff, travail = dossier_ff or d_, travail or t_
    groupes = []
    if dossier_ff and os.path.isdir(dossier_ff):
        refus = 'le jeu est lancé : ferme-le d\'abord' if verifier and jeu_lance() else None
        groupes.append(_groupe('jeu', 'Dossier du mod dans le jeu (faits, annulation, commandes)', dossier_ff,
                               cibles_jeu(dossier_ff, maintenant), refus,
                               f'gardé : les {GARDE_ANNUL} dernières annulations (et celles de moins de {JOURS_ANNUL} '
                               f'jours), les collages en attente, le cache du mod (sert après une mise à jour du jeu)'))
    profil = os.path.join(travail, 'vue3d', 'edge_profil')
    if os.path.isdir(profil):
        refus = 'la vue 3D est ouverte : ferme-la d\'abord' if verifier and edge_lance(profil) else None
        groupes.append(_groupe('edge', 'Caches de la vue 3D (Edge)', profil, cibles_edge(profil), refus,
                               'gardé : les réglages de la vue 3D (seuls les caches partent, refaits au besoin)'))
    bak, hist = cibles_copies(travail, garder, maintenant)
    groupes.append(_groupe('avant_copie', 'Mondes d\'avant les copies', os.path.join(travail, 'avant_copie'), bak,
                           None, f'gardé : de quoi « Annuler la dernière copie », les {GARDE_COPIES} dernières copies '
                                 f'de chaque monde et celles de moins de {JOURS_COPIES} jours'))
    groupes.append(_groupe('historique', 'Anciennes sauvegardes vues', os.path.join(travail, 'historique'), hist,
                           None, f'gardé : les {GARDE_HIST} dernières de chaque monde, le point de départ, celles '
                                 f'des copies gardées'))
    actifs = [g for g in groupes if not g['refus']]
    return {'groupes': groupes, 'total': sum(g['taille'] for g in actifs),
            'n': sum(len(g['elements']) for g in actifs), 'dossier_ff': dossier_ff, 'travail': travail}


def texte_bilan(b):
    """texte de la 1re boîte de confirmation"""
    lignes = []
    for g in b['groupes']:
        if g['refus']:
            lignes.append(f"✘ {g['titre']} : non touché ({g['refus']})")
        elif g['elements']:
            lignes.append(f"• {g['titre']} : {len(g['elements'])} élément(s), {lisible(g['taille'])}")
        else:
            lignes.append(f"• {g['titre']} : rien à enlever")
        if g['garde'] and not g['refus']:
            lignes.append(f"     {g['garde']}")
    lignes.append('')
    lignes.append(f"Total : {lisible(b['total'])} à mettre à la Corbeille (récupérables ; la place est libérée "
                  f"quand la Corbeille est vidée).")
    return '\n'.join(lignes)


def corbeille(chemins):
    """met fichiers / dossiers à la Corbeille Windows (SHFileOperationW, FO_DELETE + FOF_ALLOWUNDO, sans fenêtre) ;
    renvoie None si OK, sinon le message d'erreur (rien n'est alors supprimé définitivement)"""
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                    ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
    chemins = [os.path.abspath(p) for p in chemins]
    for i in range(0, len(chemins), 200):
        lot = chemins[i:i + 200]
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = '\0'.join(lot) + '\0\0'
        op.fFlags = FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if r != 0:
            return f'Corbeille impossible (code {r:#x})'
        if op.fAnyOperationsAborted:
            return 'mise à la Corbeille interrompue'
    return None


def nettoyer(b, a_la_corbeille=True, log=print, verifier=True):
    """supprime ce que liste le bilan b (à la Corbeille par défaut) ; revérifie jeu / vue 3D au moment même.
    a_la_corbeille=False : suppression définitive (TESTS sur des copies seulement).
    Renvoie {'n': éléments enlevés, 'octets': taille, 'erreurs': [textes], 'refus': [titres]}"""
    import shutil
    res = {'n': 0, 'octets': 0, 'erreurs': [], 'refus': []}
    for g in b['groupes']:
        if g['refus'] or not g['elements']:
            continue
        if verifier and ((g['cle'] == 'jeu' and jeu_lance()) or (g['cle'] == 'edge' and edge_lance(g['racine']))):
            res['refus'].append(g['titre'])
            log(f"ménage : {g['titre']} non touché (lancé entre-temps)")
            continue
        racine = _norm(g['racine'])
        ok = [(p, t) for p, t, _q in g['elements']
              if _norm(p).startswith(racine + os.sep) and os.path.exists(p)]   # jamais hors de son dossier
        if not ok:
            continue
        if a_la_corbeille:
            err = corbeille([p for p, _t in ok])
            if err:
                res['erreurs'].append(f"{g['titre']} : {err}")
                log(f"ménage : {g['titre']} : {err}")
                continue
        else:
            for p, _t in ok:
                try:
                    shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
                except OSError as e:
                    res['erreurs'].append(f'{p} : {e}')
        n_ = sum(1 for p, _t in ok if not os.path.exists(p))
        o_ = sum(t for p, t in ok if not os.path.exists(p))
        res['n'] += n_
        res['octets'] += o_
        log(f"ménage : {g['titre']} : {n_} élément(s), {lisible(o_)}")
    return res
