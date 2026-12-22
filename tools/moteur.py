"""Moteur du compagnon (sans interface) : sauvegardes du jeu, historique, repères, Engine (copie, collage,
annulation, restauration). Séparé de compagnon.py le 21/11/2026 ; compagnon.py le réexporte (from moteur import *)."""
import argparse
import collections
import datetime
import hashlib
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import copier  # noqa: E402
import plans  # noqa: E402
import vue3d  # noqa: E402

import chemins as _chemins   # 30/11 : dossiers trouvés tout seuls (tools/chemins.py)
DEF_DIR = _chemins.SAUVEGARDES
DEF_LOG = os.path.join(_chemins.JEU, 'enshrouded.log')
DEF_WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon')
KEEP = 40          # sauvegardes gardées dans l'historique
LOOK_BACK = 8      # en mode automatique : nb de sauvegardes plus anciennes essayées comme point de départ
def priorite_basse(normale=False):
    """le jeu passe avant l'appli quand les deux veulent le processeur (Windows : « inférieure à la normale ») ;
    normale=True : priorité normale (souris sur la vue 3D : la carte répond tout de suite même jeu ouvert)"""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE                # handle 64 bits (sinon tronqué)
        k32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x20 if normale else 0x4000)   # NORMAL / BELOW_NORMAL
    except Exception:
        pass


def processus_present(nom):
    """un processus de ce nom tourne-t-il ? (CreateToolhelp32Snapshot, sans lancer de programme)"""
    import ctypes
    from ctypes import wintypes

    class PE(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                    ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wintypes.DWORD),
                    ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                    ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                    ('szExeFile', ctypes.c_wchar * 260)]
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    h = k32.CreateToolhelp32Snapshot(0x2, 0)                      # TH32CS_SNAPPROCESS
    if not h or h == wintypes.HANDLE(-1).value:
        raise OSError('liste des processus illisible')
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(h, ctypes.byref(e))
        nom = nom.lower()
        while ok:
            if e.szExeFile.lower() == nom:
                return True
            ok = k32.Process32NextW(h, ctypes.byref(e))
        return False
    finally:
        k32.CloseHandle(h)


def reperes_batiment(k):
    """(avant, droite) du bâtiment tourné de k quarts de tour (horaire vu du dessus), en (dx est, dz nord).
    avant = côté façade (+z local, nord de l'original pour une copie) ; droite = ta droite quand tu es devant la
    façade et que tu la regardes."""
    fx, fz = 0, 1
    for _ in range(k % 4):
        fx, fz = fz, -fx                  # même convention que transform.py : (x, z) -> (z, -x)
    return (fx, fz), (-fz, fx)


def fleche_facade(k, vue):
    """flèche (↙ ↘ ↗ ↖) : direction À L'ÉCRAN de la façade (avant) du bâtiment tourné de k quarts de tour, dans la
    vue 3D tournée de `vue` quarts de tour (vue3d : écran x ∝ x − z, écran y (vers le bas) ∝ x + z)"""
    (vx, vz), _ = reperes_batiment(k)
    for _ in range(vue % 4):
        vx, vz = vz, -vx                  # même convention que RasterView.set_scene (move)
    sx, sy = vx - vz, vx + vz
    return {(-1, 1): '↙', (1, 1): '↘', (1, -1): '↗', (-1, -1): '↖'}[(1 if sx > 0 else -1, 1 if sy > 0 else -1)]


def tourner_2d(x, z, m):
    """rotation horaire de m quarts de tour (vu du dessus) d'un point (x est, z nord)"""
    for _ in range(m % 4):
        x, z = z, -x
    return x, z


REPERE_MAX = 3000  # au-delà de ce nombre de nouveaux voxels, un matériau n'est pas un repère (pas de regroupement)

_TOOLS = os.path.dirname(os.path.abspath(__file__))
_CODE_MTIMES = {f: os.path.getmtime(os.path.join(_TOOLS, f)) for f in os.listdir(_TOOLS) if f.endswith('.py')}


def code_changed():
    """fichiers .py de tools/ modifiés depuis le lancement de l'appli (l'appli tourne alors avec l'ancien code)"""
    out = []
    for f, t in _CODE_MTIMES.items():
        try:
            if os.path.getmtime(os.path.join(_TOOLS, f)) != t:
                out.append(f)
        except OSError:
            pass
    return out


MAT_NAMES = {0x99: 'brique cuite', 0x85: 'tuiles goudronnées', 0x8f: 'bois', 0x9b: 'pierre'}


class SavedSince(RuntimeError):
    """le jeu a sauvegardé depuis la copie : annuler effacerait ce qui a été fait depuis"""


CHOIX_MONDE = os.path.join(DEF_WORK, 'monde.json')     # monde choisi dans l'appli (gardé d'une session à l'autre)


def nom_monde(path):
    """nom du monde tel qu'affiché par le jeu : en-tête SV2C, u32 longueur + texte UTF-8 (vers 0x77)"""
    import struct
    try:
        with open(path, 'rb') as f:
            d = f.read(0x200)
    except OSError:
        return None
    for o in [0x77] + list(range(0x20, 0x180)):
        if o + 4 > len(d):
            continue
        n = struct.unpack_from('<I', d, o)[0]
        if 2 <= n <= 64 and o + 4 + n <= len(d):
            try:
                t = d[o + 4:o + 4 + n].decode('utf-8')
            except UnicodeDecodeError:
                continue
            if t.isprintable() and any(c.isalpha() for c in t):
                return t
    return None


def mondes(game_dir):
    """[(identifiant 'world0', nom du monde, date de dernière sauvegarde)] des mondes du dossier du jeu"""
    out = []
    for f in sorted(os.listdir(game_dir)) if os.path.isdir(game_dir) else []:
        m = re.fullmatch(r'(world\d+)\.ksd', f)
        if m:
            p = os.path.join(game_dir, f)
            out.append((m.group(1), nom_monde(p) or m.group(1),
                        datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime('%d/%m %H:%M')))
    return out


def monde_choisi(defaut='world0'):
    try:
        import json as _json
        return _json.load(open(CHOIX_MONDE, encoding='utf-8')).get('monde') or defaut
    except (OSError, ValueError):
        return defaut


def bases_du_monde(data):
    """centres (m : est, haut, nord) des cellules de 128 m des bases (autels) : section cf6194c0 des entités"""
    import entites
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
    return [tuple(c * 128.0 + 64.0 for c in g['cell']) for g in ec.sections[0]['groups']]


def md5(b):
    return hashlib.md5(b).hexdigest()


def mat(m):
    return MAT_NAMES.get(m, f'matériau n°{m}')


def now():
    return datetime.datetime.now().strftime('%H:%M:%S')


def snap_time(path):
    """'world0_20261117-165224_<md5>.ksd' -> '17/11 16:52:24'"""
    m = re.search(r'_(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)_', os.path.basename(path))
    return f'{m[3]}/{m[2]} {m[4]}:{m[5]}:{m[6]}' if m else os.path.basename(path)


def vox_m(p):
    """voxel -> texte en mètres (comme les coordonnées du jeu)"""
    return f'x {p[0] / 2:.0f} · z {p[2] / 2:.0f} · hauteur {p[1] / 2:.0f} m'


# ================================================================ détection des blocs posés
def new_blocks(world_new, before_bytes):
    """{matériau: [blocs]} des voxels non vides apparus depuis la sauvegarde « avant » (bloc = amas connexe)."""
    old = copier.World(before_bytes)
    pts = collections.defaultdict(list)
    for o, (z, v) in world_new.cells.items():
        ov = old.cells.get(o)
        mats = bytes(v[0::2])
        if ov is not None and bytes(ov[1][0::2]) == mats:   # cellule inchangée (presque tout le monde) : rien à voir
            continue
        if ov is None and not any(mats):
            continue
        for i in range(512):
            m = mats[i]
            if m and (ov is None or ov[1][2 * i] != m):
                pts[m].append((o[0] + i % 8, o[1] + (i // 8) % 8, o[2] + i // 64))
    # un repère = quelques blocs : un matériau avec des milliers de nouveaux voxels est une construction, pas un
    # repère -> pas de regroupement (coûteux : 100 % d'un cœur pendant des dizaines de secondes, PC qui chauffe)
    return {m: (copier.clusters(p) if len(p) <= REPERE_MAX else [[q] for q in p[:3]]) for m, p in pts.items()}


class Reperes:
    """Recherche des nouveaux blocs (le calcul lourd de l'appli) :
    - faite dans un PROCESSUS SÉPARÉ (la fenêtre ne se fige plus ; repli dans ce processus s'il ne démarre pas) ;
    - résultat gardé en mémoire ET sur disque (cache_reperes.pkl) par (md5 de la sauvegarde, sauvegarde de départ)
      : un décalage, une rotation ou un relancement de l'appli ne refont pas la recherche."""
    MAX = 60

    def __init__(self, work):
        self.path = os.path.join(work, 'cache_reperes.pkl')
        self.mem = None
        self.lock = threading.Lock()

    def _charger(self):
        if self.mem is None:
            import pickle
            try:
                with open(self.path, 'rb') as f:
                    self.mem = pickle.load(f)
            except Exception:
                self.mem = {}

    def _garder(self):
        import pickle
        while len(self.mem) > self.MAX:
            self.mem.pop(next(iter(self.mem)))
        try:
            tmp = self.path + '.tmp'
            with open(tmp, 'wb') as f:
                pickle.dump(self.mem, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def suite(self, h, data, chemins, new_world):
        """pour chaque sauvegarde de départ (dans l'ordre) : {matériau: [blocs]}. Celles déjà connues viennent du
        cache ; les autres sont calculées par UN processus à part (tools/reperes_proc.py), qui les envoie au fur et
        à mesure et qui est arrêté si on s'arrête avant la fin (break). new_world : World déjà lu (repli)."""
        import pickle
        import struct
        with self.lock:
            self._charger()
        cle = {p: (h, os.path.basename(p), os.path.getsize(p)) for p in chemins}
        manque = [p for p in chemins if cle[p] not in self.mem]
        proc, recus = None, {}
        if manque and os.environ.get('COMPAGNON_SANS_PROCESSUS') != '1':
            try:
                proc = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                      'reperes_proc.py')],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                threading.Thread(target=lambda: (proc.stdin.write(pickle.dumps(
                    (data, [os.path.abspath(p) for p in manque]))), proc.stdin.close()), daemon=True).start()
            except Exception:
                proc = None
        try:
            for p in chemins:
                if cle[p] in self.mem:
                    yield self.mem[cle[p]]
                    continue
                r = None
                while proc is not None and p not in recus:
                    try:
                        n = proc.stdout.read(8)
                        if len(n) < 8:
                            raise EOFError
                        q = manque[len(recus)]
                        recus[q] = pickle.loads(proc.stdout.read(struct.unpack('<Q', n)[0]))
                    except Exception:      # processus mort / cassé : la suite est calculée ici
                        proc = None
                r = recus.get(p)
                if r is None:
                    r = new_blocks(new_world() if callable(new_world) else new_world, open(p, 'rb').read())
                with self.lock:
                    self.mem[cle[p]] = r
                    self._garder()
                yield r
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()


def interpret(found):
    """rôles des nouveaux blocs -> dict lisible pour l'interface"""
    two = [m for m, c in found.items() if len(c) == 2]
    one = [m for m, c in found.items() if len(c) == 1]
    others = {m: len(c) for m, c in found.items() if len(c) > 2}
    r = {'found': {m: len(c) for m, c in found.items()}, 'cadre': None, 'dest': None, 'ok': False}
    if len(two) == 1:
        r['cadre'] = (two[0], found[two[0]])
    if len(one) == 1:
        r['dest'] = (one[0], found[one[0]][0])
    r['ok'] = (len(two) == 1 and len(one) == 1 and not others and len(found) == 2)
    if not found:
        r['next'] = 'Aucun nouveau bloc pour l\'instant : pose tes repères en jeu, puis attends une sauvegarde.'
    elif r['ok']:
        r['next'] = 'Repères complets ✔'
    elif len(found) == 1 and two:
        r['next'] = ('Cadre posé ✔ — il manque le BLOC DESTINATION : 1 bloc d\'un AUTRE matériau, '
                     'là où tu veux la copie.')
    elif len(found) == 1 and one:
        r['next'] = ('1 seul bloc posé : il faut encore le 2e bloc cadre (même matériau) '
                     'et 1 bloc destination (autre matériau).')
    elif not others and len(found) == 2 and len(one) == 2:
        a, b = one
        r['next'] = (f'1 bloc de {mat(a)} et 1 bloc de {mat(b)} : il manque un 2e bloc cadre. '
                     f'Si tu l\'avais déjà posé avant le point de départ, choisis une sauvegarde PLUS ANCIENNE '
                     f'comme point de départ (ou « Automatique »).')
    else:
        desc = ', '.join(f'{mat(m)} × {k}' for m, k in r['found'].items())
        r['next'] = (f'Trop de choses ont changé ({desc}). Il faut exactement 2 blocs d\'un matériau + 1 bloc '
                     f'd\'un autre. Choisis un point de départ plus récent, ou retire les blocs en trop.')
    return r


def explain_error(msg, world, dest):
    """Explique une copie impossible ; pour « hors des zones » : de combien et dans quel sens déplacer."""
    m = re.search(r'entre \((-?\d+), (-?\d+), (-?\d+)\) et \((-?\d+), (-?\d+), (-?\d+)\)', msg)
    if 'hors des zones' not in msg or not m:
        return msg.splitlines()[0]
    lo = tuple(int(v) for v in m.groups()[:3])
    hi = tuple(int(v) for v in m.groups()[3:])
    zone = next((z for z in world.zones if all(a <= c < b for a, c, b in zip(z.mn, dest, z.mx))), None)
    if zone is None:
        return 'la copie sort des zones de base : rapproche le bloc destination d\'un autel.'
    zmn = tuple(v // 8 * 8 for v in zone.mn)           # vraie limite : morceaux de monde de 8 voxels
    zmx = tuple(-(-v // 8) * 8 for v in zone.mx)
    over = {'ouest': zmn[0] - lo[0], 'est': hi[0] - (zmx[0] - 1),
            'sud': zmn[2] - lo[2], 'nord': hi[2] - (zmx[2] - 1),
            'bas': zmn[1] - lo[1], 'haut': hi[1] - (zmx[1] - 1)}
    oppose = {'ouest': 'l\'est', 'est': 'l\'ouest', 'sud': 'le nord', 'nord': 'le sud', 'bas': 'le haut',
              'haut': 'le bas'}
    out = [(k, v / 2) for k, v in over.items() if v > 0]
    if not out:
        return msg.splitlines()[0]
    ou = {'ouest': "à l'ouest", 'est': "à l'est", 'sud': 'au sud', 'nord': 'au nord', 'haut': 'vers le haut',
          'bas': 'vers le bas'}
    depasse = ', '.join(f'{v:g} m {ou[k]}' for k, v in out)
    bouger = ', '.join(f'{v:g} m vers {oppose[k]}' for k, v in out)
    size = tuple((b - a) / 2 for a, b in zip(zone.mn, zone.mx))
    return (f'la copie dépasse de la zone de la base ({depasse}). Déplace le bloc destination d\'au moins '
            f'{bouger}, ou essaie une autre rotation. (La zone de cette base fait {size[0]:g} × {size[2]:g} m.)')


CHEST_TYPES = {bytes.fromhex('517714f1'): 'coffre', bytes.fromhex('a876c00c'): 'coffre en bois'}


def inspect_plan(world, t, markers, cut, with_objects, data, skip_air=False):
    """Alertes avant d'appliquer + données de l'aperçu vu du dessus (world = monde AVANT la copie)."""
    alerts = []
    src_box = (t.lo, t.hi)
    dst_lo = t.D
    dst_hi = tuple(d + s - 1 for d, s in zip(t.D, t.size))
    inside_src = lambda q: all(l <= c <= h for l, c, h in zip(t.lo, q, t.hi))  # noqa: E731
    over, over_pts, overlap_src = 0, set(), 0
    for x in range(t.lo[0], t.hi[0] + 1):
        for y in range(t.lo[1], t.hi[1] + 1):
            for z in range(t.lo[2], t.hi[2] + 1):
                p = (x, y, z)
                q = t.voxel(p)
                old = world.get(q)
                if old is None or not old[0] or old[0] in copier.NATURELS:
                    continue
                new = copier.AIR if p in markers else world.get(p)
                if old == new or q in markers or (skip_air and new == copier.AIR):
                    continue
                if inside_src(q):
                    if not cut:
                        overlap_src += 1
                    continue
                over += 1
                over_pts.add((q[0] // 2 * 2, q[2] // 2 * 2))
    if over:
        alerts.append(f"la copie va remplacer {over} voxels d'une construction existante à la destination "
                      f"(en rouge sur l'aperçu)" + ("." if skip_air else
                                                    " — l'air du cadre est copié aussi (option « sans le vide »)."))
    if overlap_src:
        alerts.append(f"la copie chevauche l'original ({overlap_src} voxels construits de l'original seront "
                      f"remplacés) : éloigne la destination, ou choisis « Déplacer ».")
    full = 0
    if with_objects and not cut:
        try:
            import entites
            ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
            lo_m = tuple(v / 2 for v in t.lo)
            hi_m = tuple((v + 1) / 2 for v in t.hi)
            for g in ec.groups:
                if g['special']:
                    continue
                for r in g['records']:
                    w = entites.to_world(g['cell'], entites.get_local(r))
                    if not all(a <= c <= b for a, c, b in zip(lo_m, w, hi_m)) or bytes(r[16:20]) not in CHEST_TYPES:
                        continue
                    off = 20 + (8 if r[15] & 0x08 else 0)
                    if off + 1 < len(r) and r[off] == 3 and r[off + 1] > 0:
                        full += 1
        except Exception:
            pass
    if full:
        alerts.append(f'{full} coffre(s) non vide(s) : leur contenu sera DUPLIQUÉ (choisis « Déplacer » pour '
                      f'ne pas dupliquer).')
    zones = []
    for zz in world.zones:
        zones.append((zz.name, zz.mn, zz.mx))
    return {'alerts': alerts, 'preview': {'src': src_box, 'dst': (dst_lo, dst_hi), 'over': sorted(over_pts),
                                          'zones': zones}}


class Engine:
    """Toute la logique, sans interface (testable)."""

    def __init__(self, game_dir, world, log_path, work, log=print):
        self.game_dir, self.world, self.log_path, self.work = game_dir, world, log_path, work
        self.path = os.path.join(game_dir, world + '.ksd')
        self.hist = os.path.join(work, 'historique')
        self.bak = os.path.join(work, 'avant_copie')
        os.makedirs(self.hist, exist_ok=True)
        os.makedirs(self.bak, exist_ok=True)
        self.log = log
        self.last_seen = None          # (mtime, taille) du fichier du jeu
        self.pending = None            # (mtime, taille) en attente de stabilité
        self.plan = None               # copie prête : dict
        self.blocks = None             # interprétation des nouveaux blocs (pour l'interface)
        self.written = set()           # md5 des fichiers écrits par le compagnon
        self.last_apply = None         # (chemin sauvegarde avant, md5 écrit)
        self.retrait = None            # ressources à retirer des coffres au prochain collage de ce plan (Ressources)
        self.last_data = None          # dernière sauvegarde analysée (pour recalculer)
        self.rotation = 0              # quarts de tour, sens horaire vu du dessus
        self.ancre = (-1, 0)           # point de la copie posé sur le bloc destination (défaut : milieu de l'arrière) ; None = bloc d'ancrage
                                       # (comme avant) ; (avant, droite) dans {-1, 0, 1} : 0 = milieu
        self.with_objects = True
        self.error = None              # message si la copie est impossible (ex. hors zone)
        self.error_preview = None      # aperçu correspondant (copie tentée)
        self.error_scene = None        # (scène 3D, modèle, rotation, nom) de la copie tentée impossible
        self.plans_dir = os.path.join(work, 'plans')
        os.makedirs(self.plans_dir, exist_ok=True)
        self.names_path = os.path.join(work, 'noms_objets.json')
        try:
            import json as _json
            self.names = _json.load(open(self.names_path, encoding='utf-8'))
        except Exception:
            self.names = {}
        self.paste_plan = None         # chemin du plan à coller (mode « coller un plan ») ; None = copie normale
        self.cut = False               # True = déplacer (couper-coller), False = copier (dupliquer)
        self.offset = [0, 0, 0]        # décalage de la destination (voxels : +x est, +y haut, +z nord)
        self._offset_dest = None       # bloc destination auquel le décalage s'applique
        self.skip_air = False          # True = coller sans le vide (ne creuse pas, n'efface pas la destination)
        self.clear_zone = False        # True = « vider la zone » : objets et pièces déjà à la destination retirés
        self.reference = None          # chemin de la sauvegarde « point de départ » ; None = automatique
        # 02/12 (demande : cadre « Copie » apparu après un collage du marché, puis après Annuler) : ce que le mod pose
        # ou retire en direct n'est PAS posé par le joueur -> la sauvegarde suivante devient le point de départ
        self.reference_suivante = False
        # 02/12 (cadre « Copie » dès le chargement du monde) : les repères de copie ne comparent JAMAIS à une
        # sauvegarde d'avant le démarrage de l'appli (celles-ci contiennent les collages des parties précédentes)
        self.debut_session = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        self.at_last_dest = False      # mode plan : coller à la dernière destination mémorisée (aucun bloc à poser)
        self.bloc_choisi = None        # avec at_last_dest : bloc destination choisi dans « Blocs récents » (dict)
        self.bloc_repli = None         # fantôme : dernier bloc connu, utilisé tant qu'aucun nouveau bloc n'est posé
        self.last_dest_path = os.path.join(work, 'derniere_destination.json')
        self.reperes = Reperes(work)   # recherche des nouveaux blocs : processus séparé + résultat gardé

    # ------------------------------------------------------------ historique
    def snapshots(self):
        """[(chemin, md5)] du plus récent au plus ancien ; relu seulement si le dossier a changé"""
        # 21/11 : la date du dossier ne change pas toujours tout de suite (NTFS) -> la liste des noms fait la clé
        try:
            noms = os.listdir(self.hist)
        except OSError:
            noms = []
        cle = tuple(noms)
        cache = getattr(self, '_snaps_cache', None)
        if cache and cache[0] == cle:
            return list(cache[1])
        fs = sorted((f for f in noms if f.endswith('.ksd')), reverse=True)
        res = [(os.path.join(self.hist, f), f.rsplit('_', 1)[-1][:-4]) for f in fs]
        self._snaps_cache = (cle, res)
        return list(res)

    def poll(self):
        """Renvoie le contenu de la nouvelle sauvegarde du jeu si elle vient d'apparaître (et est stable)."""
        try:
            st = os.stat(self.path)
        except FileNotFoundError:
            return None
        key = (st.st_mtime, st.st_size)
        if key == self.last_seen:
            return None
        if key != self.pending:            # on attend un 2e passage identique (écriture finie)
            self.pending = key
            return None
        self.last_seen = key
        data = open(self.path, 'rb').read()
        h = md5(data)
        if any(h == m for _, m in self.snapshots()[:1]):
            return None
        stamp = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y%m%d-%H%M%S')
        path = os.path.join(self.hist, f'{self.world}_{stamp}_{h}.ksd')
        open(path, 'wb').write(data)
        if h in self.written or self.reference_suivante:   # monde écrit par le compagnon / par le mod en direct :
            self.reference = path                          # il devient le point de départ
            self.reference_suivante = False
        keep = {self.reference} if self.reference else set()
        for p, _ in self.snapshots()[KEEP:]:
            if p not in keep:
                os.remove(p)
        return data

    def apres_direct(self):
        """02/12 : le mod vient de poser / retirer en direct (Coller, Annuler) : les blocs déjà repérés sont oubliés
        et la prochaine sauvegarde devient le point de départ (sinon 2 blocs collés du même matériau = un « cadre »,
        et le fantôme « Copie » apparaissait). Le plan choisi et la dernière destination ne changent pas.
        L'heure est GARDÉE (compagnon/derniere_action_directe.txt) : aucune sauvegarde plus ancienne ne sert de
        comparaison, même après un redémarrage de l'appli (analyse : _apres_action_directe)."""
        self.reference_suivante = True
        self.blocks = None
        try:
            open(os.path.join(self.work, 'derniere_action_directe.txt'), 'w', encoding='utf-8').write(
                datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
        except OSError:
            pass

    def _apres_action_directe(self, olds):
        """02/12 : retire des sauvegardes de comparaison celles d'avant (ou de la seconde de) la dernière action
        directe du mod : leurs différences sont des blocs collés / retirés par le mod, pas posés par le joueur"""
        t = getattr(self, 'debut_session', '')           # démarrage de l'appli
        try:
            t = max(t, open(os.path.join(self.work, 'derniere_action_directe.txt'), encoding='utf-8').read().strip())
        except OSError:
            pass
        if not t:
            return olds

        def stamp(p):
            m = re.search(r'_(\d{8}-\d{6})_', os.path.basename(p))
            return m[1] if m else ''
        return [(p, m) for p, m in olds if stamp(p) > t]

    def forget(self):
        """Oublie les blocs déjà posés : la dernière sauvegarde vue devient le point de départ."""
        s = self.snapshots()
        self.reference = s[0][0] if s else None
        self.offset = [0, 0, 0]
        self.plan = None
        self.blocks = None
        self.last_data = None
        self.log('blocs oubliés : point de départ = ' + (snap_time(self.reference) if self.reference else 'aucun'))

    def ancre_decal(self, tt, cible):
        """décalage (voxels) qui pose le point d'ancrage choisi (self.ancre) de la boîte tt (Transform au bloc) sur
        `cible` ; (0, 0, 0) pour l'ancrage habituel. Hauteur inchangée (le bas de la copie reste au niveau du bloc)."""
        if self.ancre is None:
            return (0, 0, 0)
        if isinstance(self.ancre, dict):              # 22/11 : bloc du plan choisi dans la vue 3D
            return plans.decal_bloc(tt, self.ancre['bloc'], cible)
        fa, ra = self.ancre
        f_, r_ = reperes_batiment(self.rotation)
        hi = [d + z - 1 for d, z in zip(tt.D, tt.size)]
        pt = []
        for q, i in ((0, 0), (2, 1)):
            c = fa * f_[i] + ra * r_[i]
            pt.append(tt.D[q] if c < 0 else hi[q] if c > 0 else (tt.D[q] + hi[q]) // 2)
        return (cible[0] - pt[0], 0, cible[2] - pt[1])

    def _dest_key(self, dest_lo):
        """nouveau bloc destination -> décalage remis à zéro"""
        if tuple(dest_lo) != self._offset_dest:
            self._offset_dest = tuple(dest_lo)
            self.offset = [0, 0, 0]
        return tuple(a + o for a, o in zip(dest_lo, self.offset))

    def last_dest(self, plan_file=None):
        """dernière destination mémorisée pour ce monde : {'dest': [x, y, z] (voxels), 'rotation', 'plan', 'date'} ;
        avec plan_file (nom du fichier .ecplan) : la dernière destination de CE plan si elle existe"""
        import json as _json
        try:
            w = _json.load(open(self.last_dest_path, encoding='utf-8')).get(self.world)
        except Exception:
            return None
        if w and plan_file:
            per = w.get('plans', {})
            if plan_file in per:
                return per[plan_file]
            # plan régénéré sous un autre nom de fichier (« X (2).ecplan ») : destination d'un plan de même nom
            try:
                name = plans.load(os.path.join(self.plans_dir, plan_file))['name']
            except Exception:
                name = None
            same = [r for r in per.values() if name and r.get('plan') == name]
            if same:
                return max(same, key=lambda r: r.get('date', ''))
        return w

    def remember_bloc(self, bloc, quoi):
        """mémorise un bloc destination (voxels) avec sa date, pour le rechoisir sans retourner en jeu (20 derniers)"""
        import json as _json
        try:
            allw = _json.load(open(self.last_dest_path, encoding='utf-8'))
        except Exception:
            allw = {}
        w = allw.setdefault(self.world, {})
        bl = [b_ for b_ in w.get('blocs', []) if b_.get('bloc') != [int(v) for v in bloc]]
        bl.insert(0, {'bloc': [int(v) for v in bloc], 'quoi': quoi,
                      'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
        w['blocs'] = bl[:20]
        _json.dump(allw, open(self.last_dest_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    def blocs_recents(self, n=15):
        """[{'bloc', 'date', 'quoi', 'rotation'?}] du plus récent au plus ancien : blocs posés + destinations des
        copies appliquées (sans doublon de position)"""
        import json as _json
        try:
            w = _json.load(open(self.last_dest_path, encoding='utf-8')).get(self.world) or {}
        except Exception:
            return []
        tous = list(w.get('blocs', []))
        for f_, r in w.get('plans', {}).items():
            if r.get('dest'):
                tous.append({'bloc': r.get('bloc') or r['dest'], 'date': r.get('date', ''), 'rotation': r.get('rotation'),
                             'quoi': f'copie « {r.get("plan", f_)} »' + (' (annulée)' if r.get('annulee') else '')})
        vus, out = set(), []
        for b_ in sorted(tous, key=lambda r: r.get('date', ''), reverse=True):
            k = tuple(b_['bloc'])
            if k not in vus:
                vus.add(k)
                out.append(b_)
        return out[:n]

    def remember_dest(self, dest, rotation, name, plan_file=None, bak=None, recolle=False, bloc=None):
        """mémorise la destination d'une copie appliquée ; garde la destination d'avant (« avant ») pour qu'une
        annulation de cette copie la remette (sinon recoller après annulation + décalage repart du point décalé)"""
        import json as _json
        try:
            allw = _json.load(open(self.last_dest_path, encoding='utf-8'))
        except Exception:
            allw = {}
        rec = {'dest': [int(v) for v in dest], 'rotation': rotation, 'plan': name,
               'bloc': [int(v) for v in bloc] if bloc else None,   # bloc destination (point d'ancrage)
               'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'copie': bak,
               'recolle': recolle}                 # True : « Recoller au même endroit » (éventuellement décalé)
        w = allw.get(self.world) or {}
        per = w.get('plans', {})
        strip = lambda r: {k: v for k, v in r.items() if k not in ('plans', 'avant', 'blocs')}  # noqa: E731
        if plan_file:
            per[plan_file] = dict(rec, avant=strip(per[plan_file]) if plan_file in per else None)
        allw[self.world] = dict(rec, plans=per, avant=strip(w) if w.get('dest') else None, blocs=w.get('blocs', []))
        _json.dump(allw, open(self.last_dest_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    def forget_dest(self, bak):
        """copie `bak` annulée : ses destinations restent mémorisées (pour recoller au même endroit), marquées annulées"""
        import json as _json
        try:
            allw = _json.load(open(self.last_dest_path, encoding='utf-8'))
        except Exception:
            return
        w = allw.get(self.world)
        if not w or not bak:
            return
        # 19/11 (demande : collé sur la nouvelle base, annulé, « Recoller » -> ancienne base) : on GARDE l'endroit de
        # la copie annulée (c'est là qu'on veut recoller), marqué « annulée » ; l'ancien reste dans « avant »
        # Mais une copie faite par « Recoller au même endroit » (+ décalage) annulée -> on revient au point d'avant
        # (sinon le décalage suivant repartirait du point décalé).
        per = w.get('plans', {})
        quand = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        for f in [f for f, r in per.items() if r.get('copie') == bak]:
            if not per[f].get('recolle'):
                per[f]['annulee'] = quand
            elif per[f].get('avant'):
                per[f] = per[f]['avant']
            else:
                del per[f]
        if w.get('copie') == bak:
            if not w.get('recolle'):
                w['annulee'] = quand
            else:
                w = dict(w['avant'], plans=per) if w.get('avant') else {'plans': per}
        allw[self.world] = w
        _json.dump(allw, open(self.last_dest_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    def set_reference(self, path):
        """None = automatique ; sinon une sauvegarde de l'historique."""
        self.reference = path
        self.plan = None
        self.blocks = None
        self.log('point de départ : ' + (f'sauvegarde du {snap_time(path)}' if path else 'automatique'))

    # ------------------------------------------------------------ détection + préparation
    def monde_lu(self, data, h):
        """copier.World de la sauvegarde (LECTURE seulement : plans.paste relit sa propre copie) ; gardé tant que
        la sauvegarde est la même (rotation, ancrage, valider… ne relisent plus le monde : ~1,5 s de gagnées)"""
        c = getattr(self, '_monde_cache', None)
        if c and c[0] == h:
            return c[1]
        w = copier.World(data)
        self._monde_cache = (h, w)
        return w

    def analyse(self, data):
        """Cherche les repères posés depuis le point de départ ; prépare la copie."""
        h = md5(data)
        self._ancien_plan = self.plan                 # pour la garder si rien n'a changé (sauvegarde automatique)
        self.plan = None
        self.error_scene = None
        self.last_data = data
        if self.paste_plan and self.at_last_dest:   # pas de bloc à chercher : même un monde écrit par l'appli va
            return self._analyse_paste(data, self.monde_lu(data, h), [], h)
        if h in self.written:
            self.log('(sauvegarde écrite par le compagnon : pas d\'analyse)')
            return None
        if self.reference:
            olds = [(self.reference, None)] if os.path.exists(self.reference) else []
            names = [p for p, _ in self.snapshots()]
            if self.reference in names:      # repli : sauvegardes plus anciennes que le point de départ
                i = names.index(self.reference)
                olds += [(p, None) for p in names[i + 1:i + 1 + LOOK_BACK]]
        else:
            olds = [(p, m) for p, m in self.snapshots() if m != h][:LOOK_BACK]
        if not self.paste_plan:                 # repères de copie : rien d'avant la dernière action du mod
            olds = self._apres_action_directe(olds)
        if not olds:
            self.blocks = None
            self.log('première sauvegarde vue : elle sert de point de départ.')
            return None
        new_world = self.monde_lu(data, h)
        if self.paste_plan:
            return self._analyse_paste(data, new_world, olds, h)
        best = None
        olds = [(p, m) for p, m in olds if not (m is None and md5(open(p, 'rb').read()) == h)]
        for p, found in zip([p for p, _ in olds], self.reperes.suite(h, data, [p for p, _ in olds], new_world)):
            r = interpret(found)
            r['ref'] = p
            if r['ok']:
                best = r
                break
            if best is None or sum(r['found'].values()) > sum(best['found'].values()):
                best = r
        self.blocks = best
        self.error = None
        if best and best['ok'] and self.reference and best['ref'] != self.reference:
            self.log(f'le cadre avait été posé avant le point de départ : comparaison avec la sauvegarde du '
                     f'{snap_time(best["ref"])}')
            best['next'] = (f'Repères complets ✔ (le cadre avait été posé avant ton point de départ : '
                            f'comparaison avec la sauvegarde du {snap_time(best["ref"])})')
        if not best or not best['ok']:
            self.log(best['next'] if best else 'pas de nouveaux blocs.')
            return None
        (mc, cad), (md, dst) = best['cadre'], best['dest']
        dshift = self._dest_key(copier.bbox(dst)[0])
        try:
            self.remember_bloc(copier.bbox(dst)[0], 'bloc posé (copie)')
        except OSError:
            pass
        dbloc = dshift                          # bloc destination (+ ajustement) : là où tombe le point d'ancrage
        import transform
        (l1, h1), (l2, h2) = copier.bbox(cad[0]), copier.bbox(cad[1])
        low = cad[0] if l1[1] <= l2[1] else cad[1]
        lo = tuple(min(a, b) for a, b in zip(l1, l2))
        hi = tuple(max(a, b) for a, b in zip(h1, h2))
        sh = self.ancre_decal(transform.Transform.for_markers(lo, hi, self.rotation, low, dshift), dshift)
        dshift = tuple(a + b for a, b in zip(dshift, sh))
        lines = []
        w = copier.World(data)
        try:
            t = copier.run(w, mc, md, log=lines.append, cadre_blocks=cad, dest_block=dst, rotation=self.rotation,
                           cut=self.cut, skip_air=self.skip_air,
                           offset=tuple(a + b for a, b in zip(self.offset, sh)))
            extra = (copier.copy_objects(data, t, log=lines.append, cut=self.cut, clear=self.clear_zone,
                                         copy=self.with_objects)
                     if (self.with_objects or self.clear_zone) else {})
        except (SystemExit, ValueError) as e:
            self.error = explain_error(str(e), w, dshift)
            if any(self.offset):
                self.error += " (ou réduis l'ajustement de position choisi dans l'appli)"
            try:
                tt = transform.Transform.for_markers(lo, hi, self.rotation, low, dshift)
                self.error_preview = {'src': (lo, hi),
                                      'dst': (tt.D, tuple(d + z - 1 for d, z in zip(tt.D, tt.size))),
                                      'over': [], 'zones': [(z.name, z.mn, z.mx) for z in w.zones],
                                      'dest_block': dbloc, 'error': True}
            except Exception:
                self.error_preview = None
            best['next'] = 'Repères complets ✔ mais la copie est IMPOSSIBLE ici : voir l\'étape 4.'
            self.log('copie impossible : ' + self.error)
            return None
        out = w.save(extra)
        count = lambda pat: next((int(x) for l in lines for x in re.findall(pat, l)), 0)  # noqa: E731
        self.plan = {'base_md5': h, 'out': out, 'lines': lines, 't': t, 'rotation': self.rotation, 'cut': self.cut,
                     'mats': (mc, md), 'ref': best['ref'], 'dest_lo': dshift, 'dbloc': dbloc,
                     'pieces': count(r'pièces copiées : (\d+)'), 'impossibles': count(r'impossibles : (\d+)'),
                     'objets': count(r'objets (?:copiés|déplacés) : (\d+)')}
        markers = set(cad[0]) | set(cad[1]) | set(dst)
        try:                                   # modèle pour la vue 3D (même format qu'un plan)
            (l1, h1), (l2, h2) = copier.bbox(cad[0]), copier.bbox(cad[1])
            low = cad[0] if l1[1] <= l2[1] else cad[1]
            self.plan['model'] = plans.extract(data, t.lo, t.hi, copier.bbox(low)[0], 'Copie', markers=markers,
                                               with_objects=self.with_objects, log=lambda *a: None,
                                               world=new_world)
        except Exception:
            self.plan['model'] = None
        self.plan['scene'] = self.make_scene(w, t, self.plan.get('model'), tuple(self.offset))
        self.plan['dest0'] = self._offset_dest
        self.plan['decal'] = tuple(self.offset)   # copie figée : un décalage différent = pas encore validé
        self.plan.update(inspect_plan(new_world, t, markers, self.cut, self.with_objects, data, self.skip_air))
        if self.plan['impossibles']:
            self.plan['alerts'].append(f"{self.plan['impossibles']} pièce(s) de construction hors de la zone de pièces "
                                       f"de la base : elles ne seront pas copiées (leurs blocs, si).")
        self._zone_alerts(lines)
        for al in self.plan['alerts']:
            self.log('⚠ ' + al)
        self.log(f'repères trouvés : cadre {mat(mc)} × 2, destination {mat(md)} (point de départ : '
                 f'{snap_time(best["ref"])})')
        for l in lines:
            self.log('  ' + l)
        return self.plan

    @staticmethod
    def make_scene_tentee(world, t, model):
        """copie IMPOSSIBLE (hors zone…) : alentours du monde actuel atténués + le plan en couleurs vives à la place
        tentée (même hors des zones de base), pour voir où il tomberait"""
        try:
            sc = Engine.make_scene(world, t, model)
            if sc is None:
                return None
            cu, en, sz = sc
            c0 = cu.c0
            out = vue3d.CubeList((x, y, z, vue3d.dim(col) if not att else col, g, 1)
                                 for x, y, z, col, g, att in cu)
            mcub, _, _ = vue3d.cubes(model, t.k, with_mat=True)
            bx, by, bz = (t.D[q] // 2 - c0[q] for q in range(3))
            sx, sy, sz_ = sz
            for x, y, z, col, g in mcub:
                X, Y, Z = x + bx, y + by, z + bz
                if 0 <= X < sx and 0 <= Y < sy and 0 <= Z < sz_:
                    out.append((X, Y, Z, col, g, 0))
            out.c0 = c0
            out.vox = None
            try:                                  # grille de voxels (vue libre, rendu réaliste) : monde + plan tamponné
                import numpy as np
                M, Dn, guids, dim_from = cu.vox
                M = np.where((M > 0) & (M < dim_from), M + dim_from, M).astype(np.uint8)   # tout atténué
                Dn = Dn.copy()
                PM, PD, pg = vue3d._plan_vox(model)
                v0 = tuple(2 * c for c in c0)
                loc = {}
                for x, y, z in zip(*np.nonzero(PM)):
                    g = pg[PM[x, y, z]]
                    if not g:
                        continue
                    i = loc.get(g)
                    if i is None:
                        i = guids.index(g) if g in guids else None
                        if i is None and len(guids) < dim_from:
                            guids.append(g)
                            i = len(guids) - 1
                        loc[g] = i or 0
                    if not i:
                        continue
                    w = t.voxel((int(x), int(y), int(z)))
                    q = tuple(w[k] - v0[k] for k in range(3))
                    if all(0 <= q[k] < M.shape[k] for k in range(3)):
                        M[q] = i
                        Dn[q] = PD[x, y, z]
                out.vox = (M, Dn, guids, dim_from)
            except Exception:
                out.vox = None
            return out, en, sz
        except Exception:
            return None

    @staticmethod
    def make_scene(world_after, t, model, decal=(0, 0, 0)):
        """la copie (couleurs vives) et ses alentours (atténués) dans le monde après la copie ; decal (voxels) :
        décalage choisi -> alentours centrés sur la position SANS décalage (fixes) : la copie s'y déplace à l'écran"""
        try:
            hi = tuple(d + z - 1 for d, z in zip(t.D, t.size))
            ents = []
            if model:
                _, e_rel, _ = vue3d.cubes(model, t.k)
                ents = [(t.D[0] / 2 + x, t.D[1] / 2 + y, t.D[2] / 2 + z, info) for x, y, z, info in e_rel]
            lo0 = [d - o for d, o in zip(t.D, decal)]
            hi0 = [h - o for h, o in zip(hi, decal)]
            # marge : 10 m, agrandie par paliers de 10 m si le décalage sort la copie de la fenêtre
            m = [20 * (1 + abs(o) // 16) for o in decal]
            window = ((lo0[0] - m[0], lo0[1] - 8 - max(0, -decal[1]), lo0[2] - m[2]),
                      (hi0[0] + m[0], hi0[1] + 6 + max(0, decal[1]), hi0[2] + m[2]))
            return vue3d.scene(world_after, t.D, hi, ents, window=window)
        except Exception:
            return None

    # ------------------------------------------------------------ plans
    def set_name(self, tpl, name):
        import json as _json
        if name:
            self.names[tpl] = name
        else:
            self.names.pop(tpl, None)
        _json.dump(self.names, open(self.names_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    def list_plans(self):
        out = []
        for f in sorted(os.listdir(self.plans_dir)):
            if f.endswith('.ecplan'):
                path = os.path.join(self.plans_dir, f)
                try:
                    pl = plans.load(path)
                    out.append((path, pl['name'], plans.summary(pl)))
                except Exception:
                    out.append((path, f, 'fichier illisible'))
        return out

    # bibliothèque : catégorie + icône de chaque plan (plans/bibliotheque.json, à côté des .ecplan)
    def library(self):
        """{'plans': {fichier .ecplan: {'categorie', 'icone'}}, 'filtre': dernière catégorie affichée}"""
        import json as _json
        try:
            lib = _json.load(open(os.path.join(self.plans_dir, 'bibliotheque.json'), encoding='utf-8'))
        except Exception:
            lib = {}
        lib.setdefault('plans', {})
        return lib

    def save_library(self, lib):
        import json as _json
        path = os.path.join(self.plans_dir, 'bibliotheque.json')
        tmp = path + '.tmp'
        _json.dump(lib, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def set_plan_meta(self, plan_file, categorie=None, icone=None):
        """catégorie ('' = aucune) et icône (emoji) d'un plan ; None = inchangé"""
        lib = self.library()
        m = lib['plans'].setdefault(os.path.basename(plan_file), {})
        if categorie is not None:
            m['categorie'] = categorie.strip()
        if icone is not None:
            m['icone'] = icone
        self.save_library(lib)

    def forget_plan_meta(self, plan_file):
        lib = self.library()
        if lib['plans'].pop(os.path.basename(plan_file), None) is not None:
            self.save_library(lib)

    def extraire_cadre(self, name, log=None, blocks=None, data=None):
        """construction entre les 2 blocs cadre détectés -> plan (dict, même format qu'un .ecplan) ; son bloc
        d'ancrage = le bloc cadre du bas (comme la copie)"""
        r = blocks or self.blocks
        data = data if data is not None else self.last_data
        if not r or not r.get('cadre') or data is None:
            raise RuntimeError('aucun cadre détecté : pose les 2 blocs cadre et attends une sauvegarde.')
        cl = r['cadre'][1]
        (l1, h1), (l2, h2) = copier.bbox(cl[0]), copier.bbox(cl[1])
        low = cl[0] if l1[1] <= l2[1] else cl[1]
        lo = tuple(min(a, b) for a, b in zip(l1, l2))
        hi = tuple(max(a, b) for a, b in zip(h1, h2))
        markers = set(cl[0]) | set(cl[1]) | (set(r['dest'][1]) if r.get('dest') else set())
        return plans.extract(data, lo, hi, copier.bbox(low)[0], name, markers=markers,
                             with_objects=self.with_objects, log=log or self.log)

    def save_plan(self, name):
        """Enregistre la construction du cadre détecté (2 blocs cadre) comme plan."""
        pl = self.extraire_cadre(name)
        safe = re.sub(r'[^\w\- ]', '_', name).strip() or 'plan'
        path = os.path.join(self.plans_dir, safe + '.ecplan')
        n = 2
        while os.path.exists(path):
            path = os.path.join(self.plans_dir, f'{safe} ({n}).ecplan')
            n += 1
        plans.save(pl, path)
        self.log(f'plan enregistré : {path}')
        return path

    def _analyse_paste(self, data, new_world, olds, h):
        """Mode « coller un plan » : un seul bloc destination suffit."""
        # 25/11 (erreurs.log) : le plan peut être abandonné PENDANT l'analyse (fil de l'interface) -> chemin figé au
        # départ ; résultat jeté si le plan a changé entre-temps
        chemin_ = self.paste_plan
        if not chemin_:
            return None
        try:
            pl = plans.load(chemin_)
        except Exception as e:
            self.error = f'plan illisible : {e}'
            return None
        best = None
        if self.at_last_dest and self.bloc_choisi:
            bc = self.bloc_choisi
            best = {'found': {}, 'cadre': None, 'ok': True, 'ref': None, 'paste': pl['name'], 'dest': None,
                    'bloc': bc['bloc'], 'next': f'Bloc destination du {bc.get("date", "?")} ✔ ({bc.get("quoi", "")})'}
            olds = []
        elif self.at_last_dest:
            ld = self.last_dest(os.path.basename(chemin_))
            if not ld:
                self.error = 'aucune destination mémorisée pour ce monde'
                self.blocks = None
                return None
            best = {'found': {}, 'cadre': None, 'ok': True, 'ref': None, 'paste': pl['name'], 'dest': None,
                    'last': ld, 'next': f'Dernière destination ✔ (copie « {ld["plan"]} » du {ld["date"]})'}
            olds = []
        olds = [(p, m) for p, m in olds if not (m is None and md5(open(p, 'rb').read()) == h)]
        for p, found in zip([p for p, _ in olds], self.reperes.suite(h, data, [p for p, _ in olds], new_world)):
            ok = len(found) == 1 and len(next(iter(found.values()))) == 1
            r = {'found': {mm: len(c) for mm, c in found.items()}, 'cadre': None, 'ok': ok, 'ref': p,
                 'paste': pl['name'],
                 'dest': (next(iter(found)), next(iter(found.values()))[0]) if ok else None}
            if ok:
                r['next'] = 'Bloc destination trouvé ✔'
                best = r
                break
            if best is None or sum(r['found'].values()) > sum(best['found'].values()):
                best = r
        # 25/11 (demande : « après Appliquer, plus de fantôme mais pas de maison non plus ») : plan qui SUIT LA VISÉE
        # en jeu et aucun nouveau bloc -> « Appliquer » (monde fermé) colle là où le fantôme était montré (dernière
        # visée retenue par l'appli, self.visee) ; avant : dernier bloc destination connu, parfois d'un autre jour ->
        # maison écrite ailleurs (25/11 9:55 : bloc du 24/11, 20-30 m de la visée)
        vi = getattr(self, 'visee', None)
        if ((best is None or (not best['ok'] and not best['found'])) and vi and chemin_
                and vi.get('plan_file') == os.path.basename(chemin_)
                and int(vi.get('k', -1)) == int(self.rotation) % 4):
            best = {'found': {}, 'cadre': None, 'ok': True, 'ref': None, 'paste': pl['name'], 'dest': None,
                    'visee': vi, 'next': 'Position du fantôme en jeu (dernière visée) ✔ — pose un bloc pour choisir '
                                         'une autre place'}
        # 21/11 FANTÔME : aucun NOUVEAU bloc -> le dernier bloc destination connu (bloc_repli) sert de position
        if (best is None or (not best['ok'] and not best['found'])) and getattr(self, 'bloc_repli', None):
            bc = self.bloc_repli
            best = {'found': {}, 'cadre': None, 'ok': True, 'ref': None, 'paste': pl['name'], 'dest': None,
                    'bloc': bc['bloc'], 'next': f'Dernier bloc destination ({bc.get("date", "?")}) ✔ — pose un '
                                                'nouveau bloc pour déplacer'}
        if best and not best['ok']:
            best['next'] = ('Aucun nouveau bloc : pose 1 seul bloc là où tu veux coller le plan.' if not best['found']
                            else 'Mode plan : il faut UN SEUL nouveau bloc (la destination), rien d\'autre. '
                                 'Retire les blocs en trop ou clique « Oublier les blocs ».')
        self.blocks = best
        self.error = None
        if not best or not best['ok']:
            return None
        if best.get('last'):
            cl = []
            dest_lo = self._dest_key(tuple(best['last']['dest']))
        elif best.get('visee'):                 # position exacte du fantôme (ancrage + ajustements en jeu compris)
            cl = []
            vi = best['visee']
            dest_lo = tuple(int(d) + o - o0 for d, o, o0 in zip(vi['dest'], self.offset, vi.get('offset') or (0, 0, 0)))
        elif best.get('bloc'):
            cl = []
            dest_lo = self._dest_key(tuple(best['bloc']))
        else:
            mdest, cl = best['dest']
            dest_lo = self._dest_key(copier.bbox(cl)[0])
            try:
                self.remember_bloc(copier.bbox(cl)[0], f'bloc posé (plan « {pl["name"]} »)')
            except OSError:
                pass
        dbloc = dest_lo                         # bloc posé (+ ajustement) : le point d'ancrage choisi y tombe
        if not best.get('last') and not best.get('visee'):   # recoller / visée : destination exacte
            sh = self.ancre_decal(plans.transform_for(pl, dest_lo, self.rotation), dest_lo)
            dest_lo = tuple(a + b for a, b in zip(dest_lo, sh))
        # 21/11 : sauvegarde automatique du jeu (toutes les 30 s) sans changement pour la copie (même position,
        # rotation, options, plan) -> on GARDE la copie préparée (pas de recalcul, pas de clignotement) ; seul le
        # fichier à écrire sera refait à « Appliquer », à partir de CETTE sauvegarde (ce que le jeu a changé ailleurs
        # est conservé).
        anc = getattr(self, '_ancien_plan', None)
        reglages = (tuple(dest_lo), self.rotation, self.skip_air, self.clear_zone, os.path.basename(chemin_),
                    tuple(cl), os.path.getmtime(chemin_))
        if anc and anc.get('reglages') == reglages and anc.get('base_md5') != h:
            def refaire(data=data, pl=pl, dest_lo=dest_lo, k=self.rotation, skip=self.skip_air, cl=tuple(cl),
                        clear=self.clear_zone):
                return plans.paste(data, pl, dest_lo, k, skip_air=skip, log=lambda m: None, remove=cl,
                                   clear=clear)[0]
            anc['base_md5'], anc['out'] = h, refaire
            self.plan = anc
            self.log('sauvegarde du jeu : rien de changé pour la copie, elle est gardée (pas de recalcul)')
            return self.plan
        lines = []
        try:
            out, t, after = plans.paste(data, pl, dest_lo, self.rotation, skip_air=self.skip_air,
                                        log=lines.append, remove=cl, return_world=True, clear=self.clear_zone,
                                        differe=True)
        except (SystemExit, ValueError) as e:
            self.error = explain_error(str(e), new_world, dest_lo)
            if any(self.offset):
                self.error += " (ou réduis l'ajustement de position choisi dans l'appli)"
            tt = plans.transform_for(pl, dest_lo, self.rotation)
            self.error_preview = {'src': None, 'dst': (tt.D, tuple(d + z - 1 for d, z in zip(tt.D, tt.size))),
                                  'over': [], 'zones': [(z.name, z.mn, z.mx) for z in new_world.zones],
                                  'dest_block': dbloc, 'error': True,
                                  'dest_lo': tuple(dest_lo), 'rotation': self.rotation,     # pour le fantôme
                                  'plan_file': os.path.basename(chemin_)}
            sc_ = self.make_scene_tentee(new_world, tt, pl)
            self.error_scene = (sc_, pl, self.rotation, pl['name']) if sc_ else None
            self.log('collage impossible : ' + self.error)
            return None
        # alertes : construction existante remplacée
        over, pts = 0, set()
        hi = tuple(d + z - 1 for d, z in zip(t.D, t.size))
        for x in range(t.D[0], hi[0] + 1):
            for y in range(t.D[1], hi[1] + 1):
                for z in range(t.D[2], hi[2] + 1):
                    q = (x, y, z)
                    old = new_world.get(q)
                    if old and old[0] and old[0] not in copier.NATURELS and q not in set(cl) and after.get(q) != old:
                        over += 1
                        pts.add((x // 2 * 2, z // 2 * 2))
        alerts = []
        if over:
            alerts.append(f"le plan va remplacer {over} voxels d'une construction existante (en rouge sur l'aperçu)"
                          + ("." if self.skip_air else " — essaie l'option « Coller sans le vide »."))
        cnt = lambda pat: next((int(x) for l in lines for x in re.findall(pat, l)), 0)  # noqa: E731
        if cnt(r'impossibles : (\d+)'):
            alerts.append(f"{cnt(r'impossibles : (\d+)')} pièce(s) hors de la zone de pièces de la base.")
        if self.paste_plan != chemin_:
            self.log("plan changé pendant l'analyse : résultat ignoré")
            return None
        ailleurs = getattr(self, 'scene_ailleurs', None) or self.make_scene   # 22/12 : hors de la fenêtre si possible
        scene_ = ailleurs(after, t, pl, tuple(self.offset))   # AVANT de publier le plan (fil de l'interface)
        if self.paste_plan != chemin_:            # plan abandonné pendant le calcul
            self.log("plan changé pendant l'analyse : résultat ignoré")
            return None
        self.plan = {'base_md5': h, 'out': out, 'lines': lines, 't': t, 'rotation': self.rotation, 'cut': False,
                     'ref': best['ref'], 'objets': len(pl['entities']), 'pieces': cnt(r'pièces collées : (\d+)'),
                     'impossibles': cnt(r'impossibles : (\d+)'), 'alerts': alerts, 'plan_name': pl['name'],
                     'dest_lo': dest_lo, 'plan_file': os.path.basename(chemin_), 'dbloc': dbloc,
                     'model': pl, 'reglages': reglages,
                     'preview': {'src': None, 'dst': (t.D, hi), 'over': sorted(pts),
                                 'zones': [(z.name, z.mn, z.mx) for z in new_world.zones], 'dest_block': dbloc}}
        self.plan['scene'] = scene_
        self.plan['dest0'] = self._offset_dest
        self.plan['decal'] = tuple(self.offset)
        self._zone_alerts(lines)
        self.log(f'plan « {pl["name"]} » prêt à coller en {dest_lo}')
        for l in lines:
            self.log('  ' + l)
        for al in alerts:
            self.log('⚠ ' + al)
        return self.plan

    def _zone_alerts(self, lines):
        """alertes « vider la zone » d'après le journal du collage ; self.plan['chests_lost'] = coffres pleins retirés"""
        m = next((re.search(r'(zone vidée|déjà dans la zone) : (\d+) objet\(s\), (\d+) pièce\(s\).*'
                            r'coffres non vides : (\d+)', l) for l in lines if 'dans la zone' in l or 'zone vidée' in l),
                 None)
        if not m:
            return
        n, p, full = int(m.group(2)), int(m.group(3)), int(m.group(4))
        self.plan['chests_lost'] = full if self.clear_zone else 0
        self.plan['cleared'] = (n, p) if self.clear_zone else (0, 0)
        if not (n or p):
            return
        what = next((l.split(' : ', 1)[1] for l in lines if l.startswith('objets de la zone : ')), '')
        if self.clear_zone:
            self.plan['alerts'].append(f'« Vider la zone » : {n} objet(s) et {p} pièce(s) déjà présents à la '
                                       f'destination seront SUPPRIMÉS (les PNJ et autels restent)'
                                       + (f' : {what}.' if what else '.'))
            if re.search(r'\b(Lit|Matelas)\b', what):
                self.plan['alerts'].append('un lit / matelas est dans la zone : si c\'est ton point de réapparition, '
                                           'il sera perdu.')
            if full:
                self.plan['alerts'].append(f'{full} coffre(s) NON VIDE(S) dans la zone : leur contenu sera PERDU '
                                           f'(vide-les en jeu d\'abord, ou décoche « Vider la zone »).')
        else:
            self.plan['alerts'].append(f'{n} objet(s) et {p} pièce(s) déjà à la destination resteront en place : '
                                       f'risque de DOUBLONS si tu recolles au même endroit (option « Vider la zone »).')

    # ------------------------------------------------------------ état du jeu
    def game_running(self):
        """enshrouded.exe tourne-t-il ? (liste des processus Windows lue directement, sans lancer tasklist)"""
        try:
            return processus_present('enshrouded.exe')
        except Exception:
            try:
                out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq enshrouded.exe', '/NH'],
                                     capture_output=True, text=True, timeout=10,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
                return 'enshrouded.exe' in out.lower()
            except Exception:
                return None

    def start_state_watcher(self, every=5.0):
        """Met à jour self.state_cache en arrière-plan (tasklist + journal) pour ne pas bloquer la fenêtre."""
        import time
        self.state_cache = 'inconnu'

        def loop():
            while True:
                try:
                    self.state_cache = self.game_state()
                except Exception:
                    self.state_cache = 'inconnu'
                time.sleep(every)
        threading.Thread(target=loop, daemon=True).start()

    def game_state(self):
        """'fermé', 'menu', 'partie' ou 'inconnu'"""
        run = self.game_running()
        if run is False:
            return 'fermé'
        try:
            with open(self.log_path, 'rb') as f:      # fin du journal seulement (il peut être gros)
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 262144))
                txt = f.read().decode('utf-8', errors='replace')
        except OSError:
            return 'inconnu'
        states = re.findall(r'\[game_server\] Switching state from \w+ to (\w+)', txt)
        if not states or states[-1] == 'Invalid':
            return 'menu'
        return 'partie'

    # ------------------------------------------------------------ écriture
    def _write_game(self, data):
        tmp = self.path + '.compagnon-tmp'
        open(tmp, 'wb').write(data)
        os.replace(tmp, self.path)
        back = open(self.path, 'rb').read()
        if md5(back) != md5(data):
            raise RuntimeError('relecture différente après écriture !')
        st = os.stat(self.path)
        self.last_seen = self.pending = (st.st_mtime, st.st_size)

    def can_write(self):
        s = self.game_state()
        if s == 'partie':
            return False, 'le jeu est EN PARTIE : quitte le jeu (ou reviens au menu principal) d\'abord.'
        if s == 'inconnu':
            return False, 'état du jeu inconnu (journal introuvable) : quitte le jeu d\'abord.'
        return True, s

    def apply(self):
        if not self.plan:
            raise RuntimeError('aucune copie prête')
        ok, why = self.can_write()
        if not ok:
            raise RuntimeError(why)
        cur = open(self.path, 'rb').read()
        if md5(cur) != self.plan['base_md5']:
            raise RuntimeError('le monde a changé depuis la préparation de la copie (nouvelle sauvegarde) : '
                               'la copie va être recalculée.')
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        bak = os.path.join(self.bak, f'{self.world}_{stamp}.ksd')
        shutil.copy2(self.path, bak)
        out = self.plan['out']
        if callable(out):                       # encodage différé (copie de plan) : fait maintenant, une fois
            out = out()
        r_ = self.retrait
        # 25/11 : plan['plan_file'] = nom seul (pas le chemin) : on compare les noms (avant : jamais égal, rien retiré)
        if r_ and self.plan.get('plan_file') and \
                os.path.normcase(os.path.basename(r_['plan_file'])) == \
                os.path.normcase(os.path.basename(self.plan['plan_file'])):
            import ressources
            from ksd_write import rebuild_file
            try:                                 # mêmes coffres qu'avant le collage seulement ; rien d'écrit si manque
                blk, fait = ressources.retirer_des_coffres(out, r_['retrait'], r_.get('zone'), avant=cur)
            except RuntimeError as e:
                raise RuntimeError(f"retrait des ressources des coffres impossible : {e}. Rien n'a été collé. "
                                   'Rouvre « 🪵 Ressources » pour annuler le retrait ou compléter les coffres.')
            out = rebuild_file(out, {'entity_chunk00': blk})
            self.retrait = None
            self.log(f'ressources retirées des coffres ({r_.get("base") or "toutes les bases"}) : ' +
                     ', '.join(f'{q} {n}' for n, q in fait.most_common()))
        self._write_game(out)
        self.written.add(md5(out))
        self.last_apply = (bak, md5(out))
        if self.plan.get('dest_lo'):
            try:
                self.remember_dest(self.plan['dest_lo'], self.plan['rotation'],
                                   self.plan.get('plan_name') or 'copie', self.plan.get('plan_file'),
                                   bak=os.path.basename(bak),
                                   recolle=bool(self.at_last_dest and not self.bloc_choisi),
                                   bloc=self.plan.get('dbloc'))
            except OSError as e:
                self.log(f'destination non mémorisée : {e}')
        self.at_last_dest = False
        self.bloc_choisi = None
        self.visee = None                       # dernière visée du fantôme : servie, oubliée
        self.plan = None
        self.blocks = None
        self.last_data = None
        # le monde copié devient le point de départ : les anciens repères sont oubliés
        snap = os.path.join(self.hist, f'{self.world}_{stamp}_{md5(out)}.ksd')
        open(snap, 'wb').write(out)
        self.reference = snap
        self.log(f'COPIE APPLIQUÉE. Monde d\'avant gardé : {bak}')

    def undo_target(self):
        """(monde d'avant la dernière copie, md5 écrit ou None) : copie de cette session, sinon la plus récente
        des copies gardées dans avant_copie/ (appli relancée entre-temps)"""
        if self.last_apply:
            return self.last_apply
        pre = self.world + '_'
        baks = sorted(f for f in os.listdir(self.bak) if f.startswith(pre) and f.endswith('.ksd')
                      and '_avant_' not in f[len(pre):])
        if not baks:
            raise RuntimeError('aucune copie à annuler')
        if self._last_undone() == baks[-1]:
            raise RuntimeError('la dernière copie a déjà été annulée')
        stamp = baks[-1][len(pre):-4]
        # md5 du monde écrit par cette copie : instantané « juste après » de l'historique (même date, md5 dans le nom)
        written = next((f.rsplit('_', 1)[-1][:-4] for f in os.listdir(self.hist)
                        if f.startswith(f'{pre}{stamp}_') and f.endswith('.ksd')), None)
        return os.path.join(self.bak, baks[-1]), written

    @staticmethod
    def world_stats(path):
        """{'objets', 'coffres', 'lumieres'} d'une sauvegarde (lecture seule, ~0,1 s) ; None si illisible"""
        try:
            import entites
            d = open(path, 'rb').read()
            ec = entites.EntityChunk(entites.unpack_block(entites.section_block(d))[1])
        except Exception:
            return None
        cnt = {'objets': 0, 'coffres': 0, 'lumieres': 0}
        for s in ec.sections:
            n = sum(len(g['records']) for g in s['groups'] if not g['special'])
            cnt['objets'] += n
            if s['hash'].hex() == '18473db2':
                cnt['coffres'] += n
            elif s['hash'].hex() == '91d9f3d9':
                cnt['lumieres'] += n
        return cnt

    def _last_undone(self):
        try:
            return open(os.path.join(self.work, 'derniere_annulation.txt'), encoding='utf-8').read().strip()
        except OSError:
            return None

    def can_undo(self):
        """une copie peut-elle être annulée ? (aussi après un relancement de l'appli) ; recalculé seulement si
        avant_copie/, historique/ ou la dernière annulation ont changé"""
        def mt(p_):
            try:
                return os.stat(p_).st_mtime_ns
            except OSError:
                return None
        cle = (id(self.last_apply), self.world, mt(self.bak), mt(self.hist),
               mt(os.path.join(self.work, 'derniere_annulation.txt')))
        cache = getattr(self, '_undo_cache', None)
        if cache and cache[0] == cle:
            return cache[1]
        try:
            self.undo_target()
            ok = True
        except Exception:
            ok = False
        self._undo_cache = (cle, ok)
        return ok

    def undo(self, force=False):
        """force=False : refuse (SavedSince) si le jeu a sauvegardé depuis la copie ; force=True : annule quand
        même, le monde actuel est gardé dans avant_copie/<monde>_<date>_avant_annulation.ksd"""
        ok, why = self.can_write()
        if not ok:
            raise RuntimeError(why)
        bak, written = self.undo_target()
        cur_data = open(self.path, 'rb').read()
        if md5(cur_data) != written:
            if not force:
                raise SavedSince(bak)
            stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
            keep = os.path.join(self.bak, f'{self.world}_{stamp}_avant_annulation.ksd')
            open(keep, 'wb').write(cur_data)
            self.log(f'monde actuel gardé avant l\'annulation : {keep}')
        data = open(bak, 'rb').read()
        self._write_game(data)
        self.written.add(md5(data))
        self.last_apply = None
        self.reference = None
        try:                          # retenu même si l'appli est relancée : pas d'annulation en double
            open(os.path.join(self.work, 'derniere_annulation.txt'), 'w', encoding='utf-8').write(
                os.path.basename(bak))
        except OSError:
            pass
        try:
            self.forget_dest(os.path.basename(bak))
        except OSError:
            pass
        self.log('COPIE ANNULÉE : monde remis comme avant.')


    # ------------------------------------------------------------ mondes sauvegardés
    def list_backups(self, n_hist=15):
        """[(chemin, libellé)] du plus récent au plus ancien : mondes d'avant copie + dernières sauvegardes vues"""
        def when(stamp):
            try:
                return datetime.datetime.strptime(stamp, '%Y%m%d-%H%M%S')
            except ValueError:
                return None
        try:
            cur = md5(open(self.path, 'rb').read())
        except OSError:
            cur = None
        out = []
        pre = self.world + '_'
        avant = set()
        for f in os.listdir(self.bak) if os.path.isdir(self.bak) else []:
            if f.startswith(pre) and f.endswith('.ksd'):
                st = f[len(pre):-4].split('_')[0]
                avant.add(st)
                p = os.path.join(self.bak, f)
                kind = ('avant une restauration' if 'avant_restauration' in f else
                        'avant une annulation' if 'avant_annulation' in f else 'AVANT la copie')
                out.append((when(st), p, kind, md5(open(p, 'rb').read())))
        k = 0
        for p, h in self.snapshots():
            f = os.path.basename(p)
            if not f.startswith(pre):
                continue
            st = f[len(pre):].split('_')[0]
            if k >= n_hist and st not in avant:
                continue
            k += 1
            out.append((when(st), p, 'JUSTE APRÈS la copie' if st in avant else 'sauvegarde du jeu', h))
        out.sort(key=lambda o: (o[0] or datetime.datetime.min, o[2] != 'AVANT la copie'), reverse=True)
        self._backup_rows = [{'path': p, 'when': w, 'kind': kind, 'current': h == cur} for w, p, kind, h in out]
        res = []
        for w, p, kind, h in out:
            d = w.strftime('%d/%m %H:%M:%S') if w else '?'
            res.append((p, f'{d}   {kind}' + ('   ← monde actuel' if h == cur else '')))
        return res

    def backup_rows(self, n_hist=15):
        """comme list_backups, en dictionnaires {path, when (datetime ou None), kind, current}"""
        self.list_backups(n_hist)
        return self._backup_rows

    def nommer_coffres(self, chemin_plan):
        """09/12 : donne aux coffres d'un plan déjà posé en jeu (mod, sans nom) les noms du plan.
        Jeu fermé ou au menu ; le monde d'avant est gardé dans avant_copie/. Renvoie le résumé."""
        import nommer_coffres
        ok, why = self.can_write()
        if not ok:
            raise RuntimeError(why)
        out, res = nommer_coffres.preparer(self.path, chemin_plan, log=self.log)
        if out is None:
            return res
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        bak = os.path.join(self.bak, f'{self.world}_{stamp}_avant_noms_coffres.ksd')
        os.makedirs(self.bak, exist_ok=True)
        shutil.copy2(self.path, bak)
        self._write_game(out)
        self.written.add(md5(out))
        self.last_apply = (bak, md5(out))
        self.plan = None
        self.blocks = None
        self.last_data = None
        self.log(f"COFFRES NOMMÉS : {res['nommes']} (plan {os.path.basename(chemin_plan)}). Monde d'avant gardé : {bak}")
        return res

    def restore(self, path):
        """Remet ce monde dans le jeu ; le monde actuel est gardé dans avant_copie/ (et « Annuler » le remet)."""
        ok, why = self.can_write()
        if not ok:
            raise RuntimeError(why)
        data = open(path, 'rb').read()
        if not data:
            raise RuntimeError('fichier vide')
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        bak = os.path.join(self.bak, f'{self.world}_{stamp}_avant_restauration.ksd')
        os.makedirs(self.bak, exist_ok=True)
        shutil.copy2(self.path, bak)
        self._write_game(data)
        self.written.add(md5(data))
        self.last_apply = (bak, md5(data))
        self.plan = None
        self.blocks = None
        self.last_data = None
        self.reference = None
        self.log(f'MONDE RESTAURÉ depuis {path}. Monde remplacé gardé : {bak}')
