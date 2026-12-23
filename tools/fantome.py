"""FANTÔME : fenêtre transparente posée sur le jeu, toujours au-dessus, que les clics traversent, qui dessine en direct
avec la VRAIE caméra du jeu (tools/memoire_jeu.py, lecture SEULE de la mémoire). Validé en jeu le 21/11.

Repères :
  - VERT épais « actuel » : le bloc destination le plus récent (celui dont on part) ; MAGENTA fin : les 2 d'avant ;
  - JAUNE : la boîte du dernier plan collé, à sa destination mémorisée (sans placement en cours).
PLACEMENT EN JEU (21/11) : « 👻 Placer en jeu » du compagnon met le compagnon en mode « coller ce plan » et lance
  le fantôme. demande : « le plan doit bouger QUE si je place un bloc » -> le fantôme AFFICHE seulement la copie
  préparée par le compagnon (compagnon/fantome.json : plan, rotation, dest = point d'ancrage réellement collé, état) :
  pose un bloc destination en jeu -> sauvegarde -> le compagnon le détecte -> le plan apparaît dessus (cyan ; rouge
  si impossible ici). Rotation, « Bloc destination = », ajustements : dans l'appli. Seule touche : F8 (masquer).
Le jeu doit être en « fenêtré » ou « fenêtré sans bordure » (en plein écran exclusif, rien ne s'affiche par-dessus).

Repère (vérifié en jeu) : m = voxel / 2, x est, y haut, z nord ; droite × haut = regard. Le jeu affiche ces
coordonnées sous la mini-carte. Écran : x = l/2·(1 + P00·dx/dz), y = h/2·(1 − P11·dy/dz).

py tools/fantome.py [--pid N] [--test] [--duree s]   (--test : caméra simulée, sans le jeu)"""
import base64
import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memoire_jeu as mj  # noqa: E402
import bloque_touches  # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRAVAIL = os.environ.get('FANTOME_TRAVAIL') or os.path.join(RACINE, 'compagnon')   # tests : autre dossier
u32 = ctypes.windll.user32
CLE = '#010203'                                   # couleur rendue transparente
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.GetParent.restype = wintypes.HWND
u32.GetParent.argtypes = [wintypes.HWND]
u32.GetForegroundWindow.restype = wintypes.HWND
u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.IsWindow.argtypes = [wintypes.HWND]
u32.SetForegroundWindow.argtypes = [wintypes.HWND]
u32.IsIconic.argtypes = [wintypes.HWND]
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u32.EnumWindows.argtypes = [ENUMPROC, wintypes.LPARAM]
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.IsWindowVisible.argtypes = [wintypes.HWND]
TOUCHES = {'f5': 0x74, 'f6': 0x75, 'f7': 0x76, 'f8': 0x77, 'f9': 0x78, 'gauche': 0x25, 'haut': 0x26, 'droite': 0x27,
           'bas': 0x28, 'pgup': 0x21, 'pgdn': 0x22, 'maj': 0x10}
VERT, MAGENTA, JAUNE, CYAN, ROUGE, ORANGE = '#3dff6e', '#ff3df2', '#ffd23d', '#3de0ff', '#ff4a4a', '#ff9d3a'
BARRE_FOND, BARRE_BORD, BARRE_TEXTE = '#1e1711', '#a8834a', '#eadcbc'   # 24/11 : barre façon Enshrouded
PIEDS = 2.0                                       # caméra ≈ 2 m au-dessus des pieds (relevé en jeu le 21/11)

# 02/12 : rendu texturé coupé après ARRETS_RENDU_MAX arrêts anormaux (voir Fantome.lancer_rendu)
ARRETS_RENDU_MAX = 2
ARRET_RENDU_DUREE = 24 * 3600                     # s : contours seulement pendant ce temps
MESSAGE_RENDU_COUPE = ('Le fantôme texturé s\'est arrêté 2 fois (pilote graphique) : '
                       'fantôme en contours seulement pendant 24 h')


def _fichier_rendu_coupe():
    return os.path.join(TRAVAIL, 'fantome_rendu_coupe.json')


def _lire_arrets():
    try:
        d = json.load(open(_fichier_rendu_coupe(), encoding='utf-8'))
        return [a for a in d.get('arrets', []) if time.time() - float(a.get('t', 0)) < ARRET_RENDU_DUREE]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def noter_arret_rendu(code):
    """un arrêt anormal du rendu texturé (code de sortie du processus) : gardé dans fantome_rendu_coupe.json et
    dans fantome_rendu_erreurs.txt (pour comprendre après coup)"""
    arrets = _lire_arrets() + [{'t': time.time(), 'code': int(code)}]
    try:
        with open(_fichier_rendu_coupe(), 'w', encoding='utf-8') as fh:
            json.dump({'arrets': arrets}, fh)
    except OSError:
        pass
    try:
        with open(os.path.join(TRAVAIL, 'fantome_rendu_erreurs.txt'), 'a', encoding='utf-8') as fh:
            fh.write(time.strftime('%d/%m %H:%M:%S ') + f'rendu texturé arrêté, code {int(code) & 0xFFFFFFFF:#x} '
                     f'({len(arrets)} / {ARRETS_RENDU_MAX})\n')
    except OSError:
        pass


def rendu_coupe():
    """True : trop d'arrêts anormaux récents -> plus de rendu texturé (contours)"""
    return len(_lire_arrets()) >= ARRETS_RENDU_MAX


def fenetre_du_jeu(pid):
    """plus grande fenêtre visible du processus du jeu"""
    best = []

    def cb(h, _l):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            r = wintypes.RECT()
            u32.GetClientRect(h, ctypes.byref(r))
            best.append((r.right * r.bottom, h))
        return True
    u32.EnumWindows(ENUMPROC(cb), 0)
    return max(best)[1] if best else None


def rect_client(h):
    r, pt = wintypes.RECT(), wintypes.POINT(0, 0)
    u32.GetClientRect(h, ctypes.byref(r))
    u32.ClientToScreen(h, ctypes.byref(pt))
    return pt.x, pt.y, r.right, r.bottom


# ------------------------------------------------------------------ géométrie (segments en mètres)
def boite(lo, hi):
    """12 arêtes d'une boîte"""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    return np.array([(c[i], c[j]) for i in range(8) for j in range(i + 1, 8)
                     if sum(a != b for a, b in zip(c[i], c[j])) == 1], dtype=float)


def voxels_monde(pl, k):
    """voxels pleins du plan tourné de k quarts de tour, en voxels RELATIFS au point d'ancrage (dest = (0, 0, 0)) ;
    même calcul que transform.Transform (plans.transform_for), vectorisé"""
    import plans
    import vue3d
    sx, sy, sz = pl['size']
    v = np.frombuffer(base64.b64decode(pl['voxels']), dtype=np.uint8).reshape(sz, sy, sx, 2)
    m, d = v[..., 0], v[..., 1]
    terrain = np.zeros(256, dtype=bool)
    for a, g in pl['materials'].items():
        terrain[int(a)] = g in vue3d.TERRAIN
    plein = (m != 0) & ((d >= 100) | ~terrain[m])
    z, y, x = np.nonzero(plein)
    t = plans.transform_for(pl, (0, 0, 0), k)
    rx, ry, rz = 2 * x + 1, 2 * y + 1, 2 * z + 1
    Sx, Sz = 2 * sx, 2 * sz
    kk = t.k
    if kk == 0:
        cx, cz = rx, rz
    elif kk == 1:
        cx, cz = rz, Sx - rx
    elif kk == 2:
        cx, cz = Sx - rx, Sz - rz
    else:
        cx, cz = Sz - rz, rx
    D = t.D
    return np.stack([D[0] + (cx - 1) // 2, D[1] + (ry - 1) // 2, D[2] + (cz - 1) // 2], 1), t


def contours(vox):
    """« maquette » du plan : haut de chaque hauteur de colonne + empreinte au sol, segments fusionnés (voxels)"""
    if not len(vox):
        return np.zeros((0, 2, 3))
    mn = vox.min(0)
    gx, gz = vox[:, 0] - mn[0], vox[:, 2] - mn[2]
    nx, nz = gx.max() + 1, gz.max() + 1
    H = np.zeros((nx + 2, nz + 2), dtype=np.int32)          # hauteur du haut (voxels, +1) ; 0 = vide ; bord vide
    np.maximum.at(H, (gx + 1, gz + 1), vox[:, 1] - mn[1] + 1)
    base = 0
    seg = []

    def lignes(A, B, horiz):
        # frontière entre A[i, j] et B[i, j] ; horiz : frontière à x = i (le long de z), sinon à z = j (le long de x)
        diff = A != B
        haut = np.maximum(A, B)
        vide = (A == 0) | (B == 0)
        for i in range(diff.shape[0]):
            for valeurs, cle in ((np.where(diff[i], haut[i], -1), 'h'), (np.where(diff[i] & vide[i], 1, -1), 'b')):
                j = 0
                n = len(valeurs)
                while j < n:
                    if valeurs[j] < 0:
                        j += 1
                        continue
                    j0, val = j, valeurs[j]
                    while j < n and valeurs[j] == val:
                        j += 1
                    y = val if cle == 'h' else base
                    if horiz:
                        seg.append(((i, y, j0 - 1), (i, y, j - 1)))
                    else:
                        seg.append(((j0 - 1, y, i), (j - 1, y, i)))
    lignes(H[:-1, :], H[1:, :], True)
    lignes(H[:, :-1].T, H[:, 1:].T, False)
    s = np.array(seg, dtype=float)
    # grille paddée -> voxels relatifs : la frontière entre les lignes paddées i et i + 1 est à x = i + mn
    s[..., 0] += mn[0]
    s[..., 2] += mn[2]
    s[..., 1] += mn[1]
    return s


def reperes_batiment(k):
    """= compagnon.reperes_batiment : (avant, droite) du bâtiment tourné de k, en (dx est, dz nord)"""
    fx, fz = 0, 1
    for _ in range(k % 4):
        fx, fz = fz, -fx
    return (fx, fz), (-fz, fx)


def dest_ancree(pl, dbloc, k, ancre, d=None):
    """point d'ancrage collé (voxels) pour la rotation k : même calcul que le compagnon
    (Engine.ancre_decal : le point choisi de la boîte tournée — « Milieu de l'arrière »… — tombe sur le bloc)"""
    import plans
    dbloc = [int(v) for v in dbloc]
    sh = (0, 0, 0)
    if isinstance(ancre, dict) and ancre.get('bloc'):  # 22/11 : bloc du plan choisi dans la vue 3D
        sh = plans.decal_bloc(plans.transform_for(pl, tuple(dbloc), k), ancre['bloc'], dbloc)
    elif ancre and not isinstance(ancre, dict):
        fa, ra = ancre
        tt = plans.transform_for(pl, tuple(dbloc), k)
        f_, r_ = reperes_batiment(k)
        hi = [a + z - 1 for a, z in zip(tt.D, tt.size)]
        pt = []
        for q, i in ((0, 0), (2, 1)):
            c = fa * f_[i] + ra * r_[i]
            pt.append(tt.D[q] if c < 0 else hi[q] if c > 0 else (tt.D[q] + hi[q]) // 2)
        sh = (dbloc[0] - pt[0], 0, dbloc[2] - pt[1])
    d = d or (0, 0, 0)
    return np.array([a + b + c for a, b, c in zip(dbloc, sh, d)])


def zone_de(info, p, dest):
    """zone de base où tombe le point d'ancrage affiché (toutes les zones viennent de l'appli : info['zones']) ;
    sinon la plus proche (< 64 m) ; sinon la zone de la copie de l'appli"""
    zs = info.get('zones') or []
    if not zs:
        return info.get('zone')
    x, z = float(dest[0]), float(dest[2])

    def ecart(q):
        (a, b), (c, d) = q['mn'], q['mx']
        return max(a - x, 0, x - (c - 1), b - z, 0, z - (d - 1))
    q = min(zs, key=ecart)
    return q if ecart(q) <= 128 else info.get('zone')


def depassement(zone, p, dest):
    """{côté: m} dont la copie affichée (dest = ancrage, boîte p['lo'] / p['hi'] relative) sort de la zone de la
    base (mn / mx en voxels, déjà arrondis aux morceaux de 8 comme la vraie limite) ; {} si dedans ; None si
    zone inconnue"""
    if not zone:
        return None
    lo = np.asarray(dest, dtype=float) + p['lo']
    hi = np.asarray(dest, dtype=float) + p['hi'] - 1
    (mnx, mnz), (mxx, mxz) = zone['mn'], zone['mx']
    d = {'ouest': mnx - lo[0], 'est': hi[0] - (mxx - 1), 'sud': mnz - lo[2], 'nord': hi[2] - (mxz - 1)}
    return {k: v / 2 for k, v in d.items() if v > 0}


def scene_reperes(monde=None):
    """[(segments m, couleur, épaisseur, étiquette, point de l'étiquette)] : blocs récents et boîte du dernier plan"""
    try:
        monde = monde or json.load(open(os.path.join(TRAVAIL, 'monde.json'), encoding='utf-8'))['monde']
    except (OSError, ValueError, KeyError):
        monde = 'world0'
    try:
        d = json.load(open(os.path.join(TRAVAIL, 'derniere_destination.json'), encoding='utf-8')).get(monde, {})
    except (OSError, ValueError):
        d = {}
    out = []
    for k, b in enumerate((d.get('blocs') or [])[:3]):
        lo = [c / 2 for c in b['bloc']]
        hi = [c + 0.5 for c in lo]
        out.append((boite(lo, hi), VERT if k == 0 else MAGENTA, 3 if k == 0 else 1,
                    ('actuel · ' if k == 0 else '') + b.get('date', '')[5:16].replace('-', '/'),
                    np.array([lo[0] + 0.25, hi[1] + 0.15, lo[2] + 0.25])))
    return out, d


# ------------------------------------------------------------------ projection
def date_plan(d):
    """date du fichier du plan demandé : un plan régénéré sous le même nom est relu (cadre et texture)"""
    try:
        return os.path.getmtime(d.get('chemin') or os.path.join(TRAVAIL, 'plans', d['plan_file']))
    except (OSError, KeyError, TypeError):
        return None


def projeter(cam, seg, l, h, proche=0.1):
    """segments (n, 2, 3) m -> segments écran (m, 4) px, coupés au plan proche"""
    if not len(seg):
        return np.zeros((0, 4))
    d = seg - cam['pos']
    R, U, F = cam['droite'], cam['haut'], cam['regard']
    x, y, z = d @ R, d @ U, d @ F
    a_dev = z >= proche
    garde = a_dev.any(1)
    x, y, z, a_dev = x[garde].copy(), y[garde].copy(), z[garde].copy(), a_dev[garde]
    for i in np.flatnonzero(a_dev.sum(1) == 1):                # segment à moitié derrière : coupé
        j = 0 if not a_dev[i, 0] else 1
        k = 1 - j
        t = (proche - z[i, k]) / (z[i, j] - z[i, k])
        x[i, j] = x[i, k] + t * (x[i, j] - x[i, k])
        y[i, j] = y[i, k] + t * (y[i, j] - y[i, k])
        z[i, j] = proche
    sx = l / 2 * (1 + cam['p00'] * x / z)
    sy = h / 2 * (1 - cam['p11'] * y / z)
    s = np.stack([sx[:, 0], sy[:, 0], sx[:, 1], sy[:, 1]], 1)
    return s[np.all(np.abs(s) < 1e5, 1)]


def point_ecran(cam, p, l, h):
    d = p - cam['pos']
    z = d @ cam['regard']
    if z < 0.1:
        return None
    return (l / 2 * (1 + cam['p00'] * (d @ cam['droite']) / z), h / 2 * (1 - cam['p11'] * (d @ cam['haut']) / z))


def point_vise(cam):
    """point regardé, au niveau des pieds (plan horizontal y = caméra − 2 m), arrondi au voxel ; None si on regarde
    vers le haut ou trop loin"""
    F = cam['regard']
    y_sol = cam['pos'][1] - PIEDS
    if F[1] > -0.02:
        return None
    t = (y_sol - cam['pos'][1]) / F[1]
    if t > 150:
        return None
    p = cam['pos'] + t * F
    return np.floor(p * 2).astype(int)                    # voxel


# ------------------------------------------------------------------ fenêtre
class Fantome:
    def __init__(self, pid=None, test=False):
        self.test, self.pid = test, pid
        self.proc = self.adr = None
        self.etat = 'Recherche de la caméra du jeu… (environ 1 minute, reste en jeu)'
        self.message, self.t_message = '', 0
        self.visible = True
        self.appui = {}                                   # touche -> (enfoncée, instant de la dernière action)
        self.reperes, self.dest_mem = scene_reperes()
        self.place = None                                 # placement en cours : dict (plan, rotation, dest, suivre…)
        self.curs_adr, self.curs_cherche, self.curs_etat = None, False, ''   # aperçu de construction (option)
        self.curs_vox, self.curs_ecrit, self.apercu_fige = None, False, False
        self.curs_echec = 0
        self.curs_essai = 0.0
        self.curs_rep, self.curs_ko, self.curs_rep_t, self.curs_rep_n = None, 0.0, 0.0, 0   # réparation (04/12)
        self.vox_fige = None                              # bloc visé au moment de F6 (figé sur place)
        self.ajust = np.zeros(3, dtype=int)              # ajustement (voxels) au bloc visé, mode « suit l'aperçu »
        self.acc_delta = None                             # Maj + flèches / Pg : changement de bloc d'accroche
        self.vises = []                                  # voxels suivis récemment (pour reconnaître le bloc posé)
        self.dbloc_vu = None
        self.fichier_place = os.path.join(TRAVAIL, 'fantome.json')
        self.mtime_place = None
        import langue              # 26/11 : textes traduits (tools/langue.py)
        langue.installer()
        self.root = tk.Tk()
        # 25/11 (demande : « la 1re fois que je copie, ça me sort encore du jeu ») : la 1re prise LANCE ce processus ;
        # sa fenêtre s'affichait (et prenait le 1er plan) AVANT de devenir non activable -> cachée dès sa création,
        # montrée plus tard par montrer_sans_focus une fois les styles posés
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.root.configure(bg=CLE)
        self.root.attributes('-transparentcolor', CLE)
        self.cv = tk.Canvas(self.root, bg=CLE, highlightthickness=0)
        self.cv.pack(fill='both', expand=True)
        self.root.geometry('400x300+0+0')
        if os.environ.get('COMPAGNON_INVISIBLE'):
            self.root.withdraw()
        self.root.update_idletasks()
        h = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_LAYERED | WS_EX_TRANSPARENT
                           | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self.hwnd_moi = h
        # rendu TEXTURÉ (fantome_rendu.py, OpenGL) sous cette fenêtre ; il s'arrête tout seul si celle-ci disparaît
        self.rendu, self.rendu_lance = None, 0.0
        self.lancer_rendu()
        self.items, self.etiq = [], []
        self.fond = self.cv.create_rectangle(0, 0, 0, 0, fill='#141414', outline='')
        self.txt = self.cv.create_text(200, 8, anchor='n', fill=JAUNE, font=('Segoe UI', 13, 'bold'), text='',
                                       justify='center')
        self.n_img, self.t_img, self.ips = 0, time.time(), 0
        self.lire_placement()
        self.fichier_pid = os.path.join(TRAVAIL, 'fantome_pid.txt')
        try:
            with open(self.fichier_pid, 'w') as fh:
                fh.write(str(os.getpid()))
        except OSError:
            pass
        if test:
            self.adr = 'test'
            self.etat = ''
        else:
            self.cherche_cam = True
            threading.Thread(target=self._trouver, daemon=True).start()
        self.root.after(30, self.image)

    # ---------------------------------------------------------- placement
    def lire_placement(self):
        """compagnon/fantome.json (écrit par « 👻 Placer en jeu ») : {'plan_file', 'rotation', 'monde'}"""
        try:
            mt = os.path.getmtime(self.fichier_place)
        except OSError:
            return
        if mt == self.mtime_place and date_plan(self.info) == getattr(self, 'date_vue', None):
            return
        self.mtime_place = mt
        # 21/11 (demande : « le plan doit bouger QUE si je place un bloc ») : le fantôme ne décide plus rien ; il
        # affiche la copie PRÉPARÉE PAR LE COMPAGNON (bloc destination détecté dans la sauvegarde, rotation, ancrage,
        # ajustements) = exactement ce que « Appliquer » collera. fantome.json est écrit par le compagnon :
        # {'plan_file', 'plan', 'rotation', 'dest' (voxels, ou None), 'etat': 'attente' | 'pret' | 'erreur', 'message'}
        try:
            d = json.load(open(self.fichier_place, encoding='utf-8'))
        except (OSError, ValueError):
            return
        self.reperes, self.dest_mem = scene_reperes()     # un nouveau bloc a pu être mémorisé
        self.info, self.date_vue = d, date_plan(d)
        if ((d.get('touches') or {}).get('bloquer') and not self.test
                and not getattr(self, 'bloqueur', None)):     # 24/11 : touches avalées par le crochet de l'appli
            self.bloqueur = bloque_touches.demarrer(self.codes_bloques, lambda: self.pid)
        if not d.get('plan_file'):
            if self.place is not None:
                self.liberer()                            # 09/12 : plan collé / annulé / quitté -> plus figé
            self.place = None
            return
        p = self.place
        if p and p['plan_file'] != d['plan_file']:
            self.liberer()                                # 09/12 : autre plan -> repart en suivi, sans ajustement
        if p and p.get('tourne') and time.time() - p['tourne'] < 30 and p['rotation'] != int(d.get('rotation') or 0) % 4:
            return                                        # rotation demandée en jeu : on attend le calcul de l'appli
        if p and p.get('tourne'):
            p['tourne'] = None
        # 22/11 : copie d'un cadre = plan provisoire ('chemin', hors de la liste des plans ; 'v' change à chaque
        # nouveau contenu du cadre)
        if (not p or p['plan_file'] != d['plan_file'] or p['rotation'] != int(d.get('rotation') or 0) % 4
                or p.get('v') != d.get('v') or p.get('date') != date_plan(d)):
            try:
                import plans
                pl = plans.load(d.get('chemin') or os.path.join(TRAVAIL, 'plans', d['plan_file']))
            except Exception as ex:
                self.dire(f'Plan illisible : {ex}')
                return
            self.place = p = {'plan_file': d['plan_file'], 'pl': pl, 'rotation': int(d.get('rotation') or 0) % 4,
                              'v': d.get('v'), 'date': date_plan(d)}
            self.curs_vox = None
            self.coffre_aff = None                        # 27/11 : coffre pris -> position exacte à recalculer
            self.calculer_forme()
        p['dest'] = np.array(d['dest']) if d.get('dest') else None
        p['etat'] = d.get('etat', 'attente')

    def liberer(self):
        """09/12 (demande : « quand j'annule, ça doit pas rester sur figé quand je reprends un autre plan » ; la
        banque s'est posée ailleurs que là où il croyait la voir) : figé (F6), bloc figé et ajustement (flèches,
        Pg) remis à zéro quand le plan change ou est lâché."""
        if self.apercu_fige or self.ajust.any():
            self.dire("Le plan suit l'aperçu de construction")
        self.apercu_fige, self.vox_fige = False, None
        self.ajust = np.zeros(3, dtype=int)

    def calculer_forme(self):
        p = self.place
        vox, t = voxels_monde(p['pl'], p['rotation'])
        p['forme'] = contours(vox)                        # voxels relatifs à l'ancrage (arêtes des voxels)
        p['lo'] = np.array(t.D, dtype=float)
        p['hi'] = p['lo'] + np.array(t.size, dtype=float)

    def dire(self, m):
        self.message, self.t_message = m, time.time()

    def touche(self, nom, repetition=True):
        """True à l'appui (puis toutes les 0,12 s si maintenue, après 0,4 s)"""
        vk = TOUCHES[nom]
        tc = ((getattr(self, 'info', {}) or {}).get('touches') or {}).get(nom)   # roue crantée de l'appli (22/11)
        mods = []
        if tc and tc[0]:
            vk, mods = tc[0], (tc[2] if len(tc) > 2 else [])     # [code, nom, modificateurs (Maj, Ctrl)]
        bas = (bool(bloque_touches.bas(vk) and all(u32.GetAsyncKeyState(m) & 0x8000 for m in mods))
               if not self.test else False)
        avant, t = self.appui.get(nom, (False, 0))
        now = time.time()
        if bas and not avant:
            self.appui[nom] = (True, now + 0.28)
            return True
        if bas and repetition and now - t > 0.12:
            self.appui[nom] = (True, now)
            return True
        if not bas:
            self.appui[nom] = (False, 0)
        return False

    def style_barre(self):
        """24/11 (demande : « la barre des raccourcis jaune ne va pas avec le thème du jeu ») : bois sombre, liseré
        or, texte parchemin, police Constantia (comme le menu en jeu « façon Enshrouded ») ; thème décoché dans la
        roue ⚙ -> l'ancienne barre (fond noir, texte jaune)"""
        theme = ((getattr(self, 'info', {}) or {}).get('touches') or {}).get('theme', True)
        if getattr(self, '_theme_barre', None) == theme:
            return
        self._theme_barre = theme
        if theme:
            self.cv.itemconfigure(self.fond, fill=BARRE_FOND, outline=BARRE_BORD, width=2)
            self.cv.itemconfigure(self.txt, fill=BARRE_TEXTE, font=('Constantia', 13))
        else:
            self.cv.itemconfigure(self.fond, fill='#141414', outline='', width=0)
            self.cv.itemconfigure(self.txt, fill=JAUNE, font=('Segoe UI', 13, 'bold'))

    def montrer_sans_focus(self, jeu):
        """24/11 (demande : « la 1re fois que je coupe un coffre, un petit retour Windows me sort du jeu, je dois
        cliquer pour y revenir ») : Tk active la fenêtre en la réaffichant -> on ne la réaffiche que si elle était
        cachée, et si elle a pris le 1er plan on le rend aussitôt au jeu"""
        if self.root.state() == 'normal':
            return
        self.root.deiconify()
        if jeu and u32.GetForegroundWindow() == self.hwnd_moi:
            u32.SetForegroundWindow(jeu)
        self.root.after(50, lambda: jeu and u32.GetForegroundWindow() == self.hwnd_moi and u32.SetForegroundWindow(jeu))

    def garder_jeu_devant(self, jeu):
        """25/11 : une fenêtre de CE processus ou du rendu texturé (calques, jamais à activer) a le 1er plan ->
        rendu tout de suite au jeu (sinon il fallait cliquer pour y revenir)"""
        if not jeu:
            return
        fg = u32.GetForegroundWindow()
        if not fg or fg == jeu:
            return
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
        rendu = self.rendu.pid if self.rendu is not None and self.rendu.poll() is None else None
        if p.value in (os.getpid(), rendu):
            u32.SetForegroundWindow(jeu)

    def lancer_rendu(self):
        """démarre le rendu texturé ; 24/11 (demande : texture du coffre disparue après plusieurs couper-coller) :
        relancé s'il s'est arrêté (au plus toutes les 5 s), sinon on restait sur les contours jusqu'au redémarrage.
        02/12 (ami, carte AMD : « dépassement de délai du pilote » en voulant voir un fantôme) : un arrêt
        ANORMAL (code de sortie non nul : plantage, pilote, contexte OpenGL perdu) est compté ; au 2e, plus de
        relance : fantôme en contours seulement, pendant ARRET_RENDU_DUREE (fantome_rendu_coupe.json, gardé si le
        jeu ou l'appli redémarre)"""
        if self.test or os.environ.get('COMPAGNON_INVISIBLE'):
            return
        if not self.fonctions_ok():
            return
        if time.time() - self.rendu_lance < 5:
            return
        if self.rendu is not None and self.rendu.poll() is None:
            return
        if self.rendu is not None and not getattr(self, '_rendu_compte', False):
            self._rendu_compte = True                     # cet arrêt-là n'est compté qu'une fois
            if self.rendu.returncode:
                noter_arret_rendu(self.rendu.returncode)
                if rendu_coupe():
                    self.dire(MESSAGE_RENDU_COUPE)
        if rendu_coupe():
            if not getattr(self, '_coupe_dit', False):    # dit une fois (aussi si coupé lors d'une partie d'avant)
                self._coupe_dit = True
                self.dire(MESSAGE_RENDU_COUPE)
            return
        self._rendu_compte = False
        self.rendu_lance = time.time()
        try:
            import subprocess
            self.rendu = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                        'fantome_rendu.py'), '--parent',
                                           str(os.getpid())], creationflags=0x08000000 | 0x4000)
        except Exception as ex:
            self.dire(f'Rendu texturé impossible : {ex}')

    def fonctions_ok(self):
        """07/12 (fonctions choisies, tools/fonctions.py ; relu 1 fois / s) : « Fantôme réaliste » décoché -> rendu
        texturé arrêté (contours seulement) ; plus aucune fonction qui a besoin du fantôme (plans, zone, coffre
        déplacé) et aucun coffre montré par la recherche -> le fantôme se ferme (mémoire rendue). False = pas de rendu"""
        now = time.time()
        if now - getattr(self, '_fonctions_vu', 0) < 1:
            return getattr(self, '_realiste', True)
        self._fonctions_vu = now
        import fonctions
        if not fonctions.fantome_utile() and not self.boite_coffre():
            self.log('plus aucune fonction ne se sert du fantôme : fermé')
            if self.rendu is not None and self.rendu.poll() is None:
                self._rendu_compte = True
                self.rendu.terminate()
            self.root.after(0, self.root.destroy)
            return False
        self._realiste = fonctions.active('fantome_realiste')
        if not self._realiste and self.rendu is not None and self.rendu.poll() is None:
            self._rendu_compte = True                     # arrêt voulu : jamais compté comme un plantage
            self.rendu.terminate()
            self.log('fantôme réaliste décoché : rendu texturé arrêté')
        return self._realiste

    def log(self, m):
        try:
            with open(os.path.join(TRAVAIL, 'fantome_fonctions.txt'), 'a', encoding='utf-8') as fh:
                fh.write(time.strftime('%d/%m %H:%M:%S ') + m + chr(10))
        except OSError:
            pass

    def codes_bloques(self):
        """[(vk, [mods])] des touches du fantôme réglées dans la roue ⚙ (vues ici même si le jeu ne les reçoit pas)"""
        t = (getattr(self, 'info', {}) or {}).get('touches') or {}
        if not t.get('bloquer'):
            return []
        return [(v[0], v[2] if len(v) > 2 else []) for v in t.values() if isinstance(v, list) and v and v[0]]

    def nt(self, nom):
        """nom affiché d'une touche ('f5', 'coller'…) : réglage de la roue crantée, sinon le nom d'origine"""
        tc = ((getattr(self, 'info', {}) or {}).get('touches') or {}).get(nom)
        if tc:
            return tc[1] if isinstance(tc, list) else tc
        return {'coller': 'F8', 'masquer': 'F4', 'annuler': 'F9'}.get(nom, nom.upper())

    def case_stable(self, P, N, marge=0.1):
        """voxel visé AVEC TOLÉRANCE (21/11 : « je suis sur le même bloc mais selon où je vise dans le bloc
        ça bouge ») : l'aperçu du jeu reste sur sa case tant qu'on vise dedans ; ici on ne change de case que si le
        point (point visé + normale × 0,25, en voxels) est entré d'au moins `marge` voxel (0,05 m) dans la voisine"""
        u = (np.asarray(P, dtype=float) + np.asarray(N, dtype=float) * 0.25) * 2
        # 06/12 (demande : « le carré bleu du mod doit être le même que celui du jeu ») : sur le TERRAIN (dessus hors
        # de la grille de 0,5 m), le jeu pose son aperçu DANS la case du sol, pas au-dessus (mesuré 2 fois : point
        # à 842,64 / 842,70 m -> aperçu 842,0-842,5) ; sur un bloc posé (dessus pile sur la grille) : au-dessus
        # 06/12 (14) : RETIRÉ. Cette règle venait du point lu à caméra − 0x10040 (un sommet de triangle, pas la visée) ;
        # avec la visée exacte (memoire_curseur.lire_case : rayon central × triangle), l'aperçu du jeu sur le terrain
        # est bien la case AU-DESSUS du point touché (captures d8a, d8e : pile)
        v = np.floor(u).astype(int)
        cur = getattr(self, 'case_cur', None)
        # 21/11 (demande : « je suis sur la même hauteur mais le plan descend ») : la HAUTEUR ne change que si on vise
        # un DESSUS (sol, marche, plateforme) ; sur un côté (bord de plateforme…) on garde la hauteur actuelle
        if cur is not None and float(N[1]) < 0.7:
            v[1] = cur[1]
            u[1] = cur[1] + 0.5
        if cur is not None and tuple(v) != cur:
            c = np.array(cur)
            loin = np.abs(u - (c + 0.5)).max() > 1.5               # visée partie loin : on suit tout de suite
            dedans = min(min(f, 1 - f) for f in (u - v)[np.array(cur) != v])
            if not loin and dedans < marge:
                return c
        self.case_cur = tuple(int(x) for x in v)
        return v

    def visee_sure(self, r, cam):
        """(point, normale) à suivre, même quand l'aperçu du jeu est bloqué (objet / bloc déjà là, escaliers…) :
        - normale incohérente -> la dernière bonne (sinon « dessus ») ;
        - point plus sur la visée (le jeu ne le met plus à jour) ou illisible -> la visée de la caméra prolongée
          jusqu'à la hauteur du dernier point valable (ou 2 m sous la caméra), comme un sol plat."""
        if cam is None:
            return None if r is None else (r[0], r[1] if r[1] is not None else np.array([0.0, 1.0, 0.0]))
        C, F = np.asarray(cam['pos'], dtype=float), np.asarray(cam['regard'], dtype=float)
        if r is not None:
            P, N = r
            d = P - C
            t = d @ F
            # 06/12 (demande : « le plan n'est pas sur le bloc que je regarde », « trop au dessus ») : la visée du jeu
            # passe ~5° AU-DESSUS du centre de l'écran (mesuré : 0,9 m à 10,5 m) ; avec 0,5 m fixe, son point était
            # rejeté au-delà de ~6 m et remplacé par la visée prolongée à une hauteur périmée (fantôme plus haut et
            # plus près que l'aperçu du jeu) -> tolérance en ANGLE (~7°), 0,5 m minimum de près
            if t > 0 and np.linalg.norm(d - t * F) < max(0.5, 0.2 * t):   # le jeu suit la visée : son point
                self.visee_du_jeu = True
                # 06/12 (demande : fantôme 1 m au-dessus de l'aperçu) : le jeu donnait une normale (0, 0, 1) en visant
                # un sol plat, tournée DOS à la caméra : impossible pour une face vue -> « côté » à tort, la hauteur
                # restait figée sur l'ancienne case. Une normale qui ne regarde pas la caméra est ignorée.
                if N is not None and float(np.asarray(N) @ F) > 0.05:
                    N = None
                if N is None:
                    N = getattr(self, 'normale_ok', np.array([0.0, 1.0, 0.0]))
                else:
                    self.normale_ok = N
                if N[1] > 0.7:                             # hauteur de référence : celle des DESSUS seulement
                    self.y_ok = P[1]
                return P, N
        self.visee_du_jeu = False
        y = getattr(self, 'y_ok', C[1] - PIEDS)            # point figé ou illisible : visée prolongée
        if F[1] > -0.02:
            return None                                    # on regarde vers le haut : rien à viser
        t = (y - C[1]) / F[1]
        if not 0 < t < 120:
            return None
        return C + t * F, np.array([0.0, 1.0, 0.0])

    PAS_OBJET = 0.2                # voxel (= 10 cm) : pas des flèches / Pg↑ Pg↓ avec un coffre ou un atelier pris
    COFFRE_PENTE = 0.85            # 27/11 : coffre pris : dessus « plat » = normale.y > 0,85 (pente < ~32°)
    COFFRE_DEMI = 0.58             # m : demi-largeur d'un coffre (moyen : 1,02 × 1,15 m) -> remonté sur une pente
    COFFRE_PRES = 6.0              # m : visée prolongée au sol du joueur jusqu'à cette distance de la caméra

    @staticmethod
    def coffre_rel(p, k):
        """position (m) du coffre du plan quand l'ancrage est en (0, 0, 0), plan tourné de k (= vf.objets_places)"""
        import plans
        cache = p.setdefault('_coffre_rel', {})
        if k not in cache:
            ents = p['pl'].get('entities') or []
            if not ents:                                  # plan sans objet : l'ancrage lui-même
                cache[k] = np.zeros(3)
            else:
                t = plans.transform_for(p['pl'], (0, 0, 0), k)
                cache[k] = np.array(t.units(tuple(ents[0]['u'])), dtype=float) / 16384     # 1/8192 voxel -> m
        return cache[k]

    def coffre_pos(self, p, fin):
        """position (m) du coffre quand l'ancrage du plan est au point fin (voxels, flottants)"""
        return np.asarray(fin, dtype=float) / 2 + self.coffre_rel(p, int(p['rotation']) % 4)

    def occupation(self):
        """02/12 : blocs du monde lus dans la dernière sauvegarde (tools/occupation.py), relus en fond"""
        if getattr(self, '_occ', None) is None:
            import chemins
            import occupation
            self._occ = occupation.Occupation(
                lambda: os.path.join(chemins.SAUVEGARDES, ((self.info or {}).get('monde') or 'world0') + '.ksd'))
        self._occ.tenir_a_jour()
        return self._occ

    def coffre_gene(self, p, fin):
        """02/12 (demande : coffre / atelier monté, descendu ou déplacé dans un bloc -> rouge, « pareil pour toutes
        les possibilités ») : un bloc plein (dernière sauvegarde) dans la place du coffre ? La couche où se trouve la
        surface visée n'est pas comptée (terrain : surface au milieu d'une case) ; Pg↑ / Pg↓ décalent d'autant.
        Boîte = taille réelle de l'objet pris (boîte d'encombrement du jeu, tournée), réduite de 5 cm pour pouvoir le
        coller à un mur. + les OBJETS de la sauvegarde. Inconnu (hors zone de base, pas encore lue) : pas rouge."""
        try:
            import occupation
            import vue3d
            k = int(p['rotation']) % 4
            ents = p['pl'].get('entities') or []
            cache = p.setdefault('_coffre_info', {})
            if k not in cache:                            # taille réelle du coffre / de l'atelier, tourné
                cache[k] = vue3d.entity_info(ents[0], k) if ents else {'aabb': ([-0.45, 0, -0.45], [0.45, 1, 0.45]),
                                                                       'yaw': 0}
            c = self.coffre_pos(p, fin)
            lo, hi = occupation.boite_monde(c, cache[k])
            lo, hi = lo + [0.05, 0.02, 0.05], hi - [0.05, 0.0, 0.05]   # réduite : peut toucher un mur / un objet
            occ = self.occupation()
            # blocs : à partir de la couche au-dessus de la surface visée (+ Pg↑ / Pg↓), sur la hauteur de l'objet
            repos = self.coffre_pos(p, self.coffre_fin)
            surface = int(np.floor(2 * repos[1] - 0.01))       # couche de la surface visée (pas comptée)
            bas = max(surface + 1, int(np.floor(2 * (repos[1] + self.ajust[1] * self.PAS_OBJET / 2) + 0.01)))
            haut = max(bas, int(np.floor(2 * hi[1] - 0.01)))
            gene = occ.bloc_dans([lo[0], bas / 2 + 0.01, lo[2]], [hi[0], (haut + 1) / 2 - 0.01, hi[2]]) is True
            # 02/12 : objets déjà là (meubles, coffres, ateliers…), sauf le coffre pris lui-même
            gene = gene or occ.objet_dans(lo, hi, sauf=(self.info or {}).get('coffre_origine')) is True
        except Exception:
            gene = False
        p['coffre_gene'] = gene
        return gene

    def visee_coffre(self, r, brut, cam, p):
        """27/11 : coffre pris. (P, N) visé -> (P, N) gardé et self.coffre_fin = ancrage du plan (voxels flottants)
        qui met le milieu du dessous du coffre EXACTEMENT sur le point visé (remonté sur une pente douce pour qu'aucun
        coin ne s'enfonce) ; None = pas une bonne place (côté, pente forte, rien) -> rouge, Maj + V refusé.
        Dessus visé par le jeu : sa hauteur réelle (terrain compris, plus d'arrondi à 0,5 m qui l'enfonçait).
        Point figé par le jeu (on vise tout près de soi : le jeu ne construit pas sur le joueur) : visée prolongée
        jusqu'au sol où se tient le joueur (dernier dessus visé, ~2 m sous la caméra), seulement près de lui."""
        P, N = r
        ok = (brut is not None and getattr(self, 'visee_du_jeu', False) and N is not None
              and float(N[1]) > self.COFFRE_PENTE)
        if not ok and cam is not None and not getattr(self, 'visee_du_jeu', False):
            C, F = np.asarray(cam['pos'], dtype=float), np.asarray(cam['regard'], dtype=float)
            y = getattr(self, 'y_ok', None)
            if y is not None and abs(y - (C[1] - PIEDS)) <= 0.75 and F[1] < -0.05:
                t = (y - C[1]) / F[1]
                Q = C + t * F
                dq = np.hypot(Q[0] - C[0], Q[2] - C[2])
                # 25/11 (demande : sur un escalier « il veut traverser l'escalier, il se met loin ») : le jeu fige son
                # point sur l'escalier (brut = dernier point vu, au pied de l'obstacle) et la visée prolongée au sol
                # passait À TRAVERS -> jamais plus loin que ce point figé (moins un demi-coffre) : il reste devant
                if 0 < t and brut is not None:
                    B = np.asarray(brut[0], dtype=float)
                    lim = np.hypot(B[0] - C[0], B[2] - C[2]) - self.COFFRE_DEMI
                    if dq > lim:
                        if lim < 0.3:
                            t = -1                          # obstacle collé au joueur : pas de place devant
                        else:
                            Q = np.array([C[0] + (Q[0] - C[0]) * lim / dq, y, C[2] + (Q[2] - C[2]) * lim / dq])
                            dq = lim
                if 0 < t and dq <= self.COFFRE_PRES:
                    P, N, ok = Q, np.array([0.0, 1.0, 0.0]), True
        if not ok:
            return None
        n = min(1.0, float(N[1]))
        leve = self.COFFRE_DEMI * np.sqrt(max(0.0, 1 - n * n)) / n
        Pc = np.asarray(P, dtype=float) + [0.0, leve, 0.0]
        self.coffre_fin = 2 * (Pc - self.coffre_rel(p, int(p['rotation']) % 4))
        return P, N

    CURS_RECHERCHE = 'Aperçu de construction : recherche de la visée (1 à 2 min, marteau en main, bouge la visée)'

    def reparer_curseur(self):
        """04/12 (jeu 27093864 : après une mise à jour du jeu, l'écart caméra -> aperçu avait changé et le fantôme
        ne suivait plus, sans rien dire ; demande : « trouve un moyen de moins être embêté par les MAJ ») : à la bonne
        adresse, le point se lit même sans marteau en main ; s'il reste illisible 20 s (caméra lisible), on le
        RECHERCHE à part (memoire_curseur.py reparer, processus séparé : le fantôme reste fluide ; lecture seule),
        puis l'écart trouvé est APPRIS pour cet exe. Au plus 3 essais par lancement, 10 min entre deux."""
        import subprocess
        import memoire_curseur as mc
        now = time.time()
        if self.curs_rep is not None:
            if self.curs_rep.poll() is None:
                self.curs_etat = self.CURS_RECHERCHE
                return
            self.curs_rep = None
            mc.ecart_camera(recharger=True)
            mc.ecarts_case(recharger=True)
            mc.pointeur_case(recharger=True)
            self.curs_ko = now
            return
        if not self.curs_ko:
            self.curs_ko = now
            return
        if now - self.curs_ko < 20 or self.curs_rep_n >= 3 or now - self.curs_rep_t < 600:
            return
        try:
            import memoire_jeu as mj
            if mj.lire_camera(self.proc, self.adr) is None:          # chargement, menu : pas maintenant
                return
            self.curs_rep = subprocess.Popen(
                [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'memoire_curseur.py'),
                 'reparer', str(self.proc.pid), hex(self.adr)],
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.curs_rep_t, self.curs_rep_n = now, self.curs_rep_n + 1
            self.curs_etat = self.CURS_RECHERCHE
        except Exception:
            self.curs_rep = None

    def suivre_apercu(self, cam=None):
        """option « Suivre l'aperçu de construction » (case de l'appli, décochée par défaut) : le plan se pose sur
        le bloc que le jeu va poser (point visé + normale de l'outil de construction, lu en mémoire), au même
        ancrage que l'appli. F6 : FIGER SUR PLACE (le plan reste au dernier bloc visé ; raccourcis actifs) /
        reprendre le suivi."""
        import memoire_curseur as mc
        info, p = getattr(self, 'info', {}) or {}, self.place
        suivi = bool(info.get('suivre_apercu') and p and self.proc and self.adr)
        actif = suivi and not self.apercu_fige
        # 21/11 : lecture INSTANTANÉE seulement (écart fixe à la caméra), réessayée toutes les 0,5 s ; plus de longue
        # recherche de secours (elle bloquait le fantôme plusieurs minutes si elle partait pendant un chargement)
        if actif and self.curs_adr is None and time.time() - self.curs_essai > 0.5:
            self.curs_essai = time.time()
            try:
                self.curs_adr = mc.curseur(self.proc, self.adr, log=lambda m: None, complet=False)
            except Exception as ex:
                self.curs_adr = None
                self.curs_etat = f'Aperçu de construction : erreur {ex}'
            if self.curs_adr is None and not self.curs_etat.startswith('Aperçu de construction : erreur'):
                self.curs_etat = 'Aperçu de construction : en attente (passe en mode construction, un bloc en main)'
            elif self.curs_adr:
                self.curs_etat = ''
            if self.curs_adr is None:
                self.reparer_curseur()
            else:
                self.curs_ko = 0.0
        dest = None
        coffre, bloque = bool(info.get('coffre')), False
        if actif and self.curs_adr:
            r = None
            for _ in range(4):                            # lecture pendant une mise à jour : on réessaie aussitôt
                r = mc.lire_point(self.proc, self.curs_adr)
                if r is not None:
                    break
            brut = r
            # 07/12 : accroché à l'ANCIENNE adresse (case du jeu illisible à l'instant de la recherche) alors que la
            # case est lisible -> on repasse sur la case (vérifié au plus toutes les 2 s)
            if (getattr(mc, 'source', None) == 'ancien' and isinstance(self.adr, int)
                    and time.time() - getattr(self, 'case_verif', 0) > 2):
                self.case_verif = time.time()
                a_case = mc.adr_case(self.proc, self.adr)
                if a_case != self.curs_adr and mc._case(self.proc, a_case) is not None:
                    self.curs_adr = a_case
                    r = brut = mc.lire_point(self.proc, a_case)
            # 07/12 (demande : « le carré bleu n'est pas encore totalement stable avec celui du jeu ») : lu dans la
            # CASE VISÉE du jeu = l'aperçu du jeu lui-même -> suivi tel quel : ni visée prolongée (elle partait plus
            # loin que l'aperçu quand on vise au-delà de la portée du jeu), ni retard d'une case (case_stable)
            exacte = r is not None and r[1] is not None and getattr(mc, 'source', None) == 'case' and not coffre
            if not exacte:
                r = self.visee_sure(r, cam)                # jamais d'arrêt : visée prolongée si le jeu fige le point
            else:
                self.visee_du_jeu = True
                self.normale_ok = r[1]
                if r[1][1] > 0.7:
                    self.y_ok = r[0][1]
            if brut is None:                               # adresse peut-être périmée (jeu relancé) : 3 s -> retrouvée
                if not self.curs_echec:
                    self.curs_echec = time.time()
                elif time.time() - self.curs_echec > 3:
                    self.curs_adr, self.curs_echec = None, 0
            else:
                self.curs_echec = 0
            # 25/11 (demande : « parfois je peux mettre le coffre dans le sol, ça devrait bloquer ») : le coffre pris ne
            # suit QUE le dessus d'une surface visée par le jeu (ni un côté, dont on gardait la hauteur, ni la visée
            # prolongée en sol plat quand le jeu fige son point : les deux l'enfonçaient dans une pente) ; sinon il
            # reste à sa dernière bonne place, en rouge, et Maj + V refuse
            # 27/11 (demande : « le point de sélection n'est pas le même que ce que je vois », « il traverse le sol ») :
            # le coffre pris n'est plus calé sur une case de 0,5 m : son milieu du dessous va EXACTEMENT au point visé
            # (hauteur = dessus réel de la surface, terrain compris), et près du joueur (le jeu fige son point : on ne
            # construit pas sur soi) on prolonge la visée jusqu'au sol où il se tient -> coffre_fin (voxels, flottants)
            if p is not None:
                p['coffre_gene'] = False
            if r is not None and coffre:
                r = self.visee_coffre(r, brut, cam, p)
                if r is None:
                    bloque = True
            if r is None:                                  # rien à viser (ciel…) : on garde la dernière position
                if self.curs_vox is not None:
                    dest = self.curs_vox[2]
            elif coffre:
                # 02/12 (demande : « 0,5 m c'est pour les blocs, un objet ça doit être plus précis ») : coffre /
                # atelier pris : flèches et Pg↑ / Pg↓ par pas de 10 cm (PAS_OBJET voxel) ; la pose prend la position
                # exacte (pos_coffre), pas la case
                fin = self.coffre_fin + self.ajust * self.PAS_OBJET
                cle = (tuple(int(c) for c in np.floor(fin)), p['rotation'], tuple(int(c) for c in self.ajust))
                self.curs_vox = (cle, p['rotation'], np.floor(fin).astype(int))
                self.coffre_aff = fin
                dest = self.curs_vox[2]
                if self.coffre_gene(p, fin):              # 02/12 : un bloc dans le coffre -> rouge, Maj + V refuse
                    bloque = True
            else:
                if exacte:
                    v = np.floor((np.asarray(r[0], dtype=float) + np.asarray(r[1], dtype=float) * 0.25) * 2
                                 ).astype(int)
                    self.case_cur = tuple(int(x) for x in v)
                else:
                    v = self.case_stable(r[0], r[1])
                cle = (tuple(int(c) for c in v), p['rotation'], tuple(int(c) for c in self.ajust))
                if self.curs_vox is None or cle != self.curs_vox[0]:
                    self.curs_vox = (cle, p['rotation'],
                                     dest_ancree(p['pl'], v, p['rotation'], info.get('ancre'), self.ajust.tolist()))
                    if not self.vises or self.vises[-1] != cle[0]:
                        self.vises = (self.vises + [cle[0]])[-300:]
                dest = self.curs_vox[2]
        if actif and dest is None and self.curs_vox is not None:
            dest = self.curs_vox[2]                       # aperçu illisible un instant : DERNIÈRE position suivie
            #   (jamais la copie de l'appli = dernier bloc posé, qui donnait l'impression d'un plan figé)
        if (suivi and self.apercu_fige and coffre and getattr(self, 'coffre_fin', None) is not None):
            # 02/12 (demande : « quand je fige le coffre je ne peux plus utiliser les flèches ou Pg↑ Pg↓ ») : figé, le
            # coffre / atelier garde sa dernière place visée (coffre_fin) + l'ajustement par pas de 10 cm, comme en
            # suivi (avant : chemin des plans, case de 0,5 m, et la position exacte n'était plus mise à jour)
            fin = self.coffre_fin + self.ajust * self.PAS_OBJET
            cle = (tuple(int(c) for c in np.floor(fin)), p['rotation'], tuple(int(c) for c in self.ajust))
            self.curs_vox = (cle, p['rotation'], np.floor(fin).astype(int))
            self.coffre_aff = fin
            dest = self.curs_vox[2]
            p['coffre_gene'] = False
            if self.coffre_gene(p, fin):
                bloque = True
        elif suivi and self.apercu_fige and self.vox_fige is not None:     # figé : dernier bloc visé + ajustement
            cle = (self.vox_fige, p['rotation'], tuple(int(c) for c in self.ajust))
            if self.curs_vox is None or cle != self.curs_vox[0]:
                self.curs_vox = (cle, p['rotation'], dest_ancree(p['pl'], list(self.vox_fige), p['rotation'],
                                                                 info.get('ancre'), self.ajust.tolist()))
            dest = self.curs_vox[2]
        if p is not None:
            p['dest_apercu'] = dest
            p['coffre_bloque'] = bloque or (coffre and dest is None)
            p['zone_vue'] = zone_de(info, p, dest) if dest is not None else None
            p['hors_zone'] = depassement(p['zone_vue'], p, dest) if dest is not None else None
        # bloc posé là où le plan suivait l'aperçu (détecté par l'appli) : l'ajustement affiché lui est transmis
        db = tuple(info.get('dbloc') or ()) or None
        if db != self.dbloc_vu:
            if self.dbloc_vu is not None and db in self.vises and self.ajust.any() and info.get('figee'):
                self.action({'a': 'decal', 'd': self.ajust.tolist()})
                self.dire('Bloc posé : ajustement transmis à l\'appli (« Coller » posera ce que tu vois)')
            self.dbloc_vu = db
        etat = None if dest is None else [int(x) for x in dest]
        bq = bool(p and p.get('coffre_bloque'))
        hz = bool(p and p.get('hors_zone')) or bq
        # 27/11 : figé (F6), rotation et plan aussi -> la vue 3D de l'appli montre le plan à cette place AVEC les
        # alentours (compagnon.scene_visee) quand le fantôme est figé ou immobile
        fg_ = bool(suivi and self.apercu_fige)
        k_ = int(p['rotation']) if p else None
        pf_ = info.get('plan_file')
        # 27/11 : coffre pris -> position exacte (ancrage en voxels flottants pour le rendu, coffre en m pour Maj + V)
        # et n° de la prise ('v' : Maj + V ne lit que la position de CETTE prise)
        fin_ = pos_ = None
        if coffre and dest is not None and getattr(self, 'coffre_aff', None) is not None:
            fin_ = [round(float(x), 3) for x in self.coffre_aff]
            pos_ = [round(float(x), 4) for x in self.coffre_pos(p, self.coffre_aff)]
        v_ = info.get('v')
        if (etat, hz, bq, fg_, k_, pf_, fin_, v_) != self.curs_ecrit:   # pour le rendu texturé (rouge si hors zone)
            self.curs_ecrit = (etat, hz, bq, fg_, k_, pf_, fin_, v_)
            try:
                f = os.path.join(TRAVAIL, 'fantome_apercu.json')
                json.dump({'dest': etat, 'hors_zone': hz, 'bloque': bq, 'fige': fg_, 'k': k_, 'plan_file': pf_,
                           'dest_fin': fin_, 'pos_coffre': pos_, 'v': v_},
                          open(f + '.tmp', 'w'))
                os.replace(f + '.tmp', f)
            except OSError:
                pass

    def clavier(self, cam):
        """F8 : masquer. Ajustements EN JEU (21/11 : « même si je pose un bloc je veux pouvoir ajuster en
        jeu ») envoyés au COMPAGNON (/action de la vue reliée) : il reste la référence (ce qui sera collé) ; le
        fantôme bouge tout de suite, puis fantome.json confirme. Flèches selon la caméra (axe le plus proche)."""
        # lancé par le menu en jeu de Flameforger (fantome.json « par_menu ») : F8 = coller (menu), pas masquer
        if (self.touche('f8', False) and not (getattr(self, 'info', {}) or {}).get('par_menu')
                and '--avec-jeu' not in sys.argv):
            self.visible = not self.visible
        p, info = self.place, getattr(self, 'info', {}) or {}
        if (info.get('suivre_apercu') and self.touche('f6', False)
                and (self.apercu_fige or self.curs_vox)):  # 06/12 : figer sans rien de visé bloquait le fantôme
            self.apercu_fige = not self.apercu_fige        # (« POSE UN BLOC DESTINATION » jusqu'au relancement)
            if self.apercu_fige:                          # figer SUR PLACE : le dernier bloc visé est gardé
                self.vox_fige = self.curs_vox[0][0] if self.curs_vox else None
            else:
                self.vox_fige = None
                if self.curs_adr is None:
                    self.curs_etat = ''
            self.dire(f'FIGÉ sur place : flèches / Pg↑ Pg↓ pour ajuster, {self.nt("f6")} pour reprendre le suivi'
                      if self.apercu_fige else 'Le plan suit l\'aperçu de construction')
        if not p or not self.visible:
            return
        if p.get('dest_apercu') is not None and cam is not None:   # mode « suit l'aperçu » : ajustement local
            mv = self.deplacement_clavier(cam)
            if self.acc_delta is not None:
                self.changer_accroche(self.acc_delta)
            if mv is not None:
                self.ajust = self.ajust + mv
                # 02/12 (demande : « quand je descends le coffre, pas plus bas que le terrain là où il est affiché ») :
                # coffre pris = posé SUR la surface visée -> Pg↓ ne le fait pas descendre sous elle (Pg↑ reste libre)
                if (self.info or {}).get('coffre') and self.ajust[1] < 0:
                    self.ajust[1] = 0
            if self.touche('f5', False):
                self.ajust = np.zeros(3, dtype=int)
                self.dire('Ajustement remis à zéro')
            if self.touche('f7', False):
                self.action({'a': 'rot', 'k': (p['rotation'] + 1) % 4})
                p['rotation'] = (p['rotation'] + 1) % 4
                self.calculer_forme()
                p['tourne'] = time.time()
            return
        if p.get('dest') is None or not info.get('port'):
            return
        if self.touche('f7', False):
            k = (p['rotation'] + 1) % 4
            self.action({'a': 'rot', 'k': k})
            p['rotation'] = k                             # tout de suite à l'écran (contours), l'appli confirme
            self.calculer_forme()
            if info.get('dbloc'):                         # même ancrage que l'appli (« Milieu de l'arrière »…)
                p['dest'] = dest_ancree(p['pl'], info['dbloc'], k, info.get('ancre'), info.get('d'))
            p['tourne'] = time.time()
            self.dire('Rotation : affichée tout de suite, calcul exact dans l\'appli…')
        if self.touche('f5', False):
            self.action({'a': 'bloc'})
            self.dire('Retour au bloc posé')
        # 24/11 : F9 = annuler (raccourcis communs) ; 26/11 : jeu lancé avec Flameforger = jamais « valider » (F9
        # abandonne le plan, côté appli / menu en jeu), même si fantome.json n'a pas encore « par_menu »
        if self.touche('f9', False) and not info.get('par_menu') and '--avec-jeu' not in sys.argv:
            self.action({'a': 'valider'})
            self.dire('Position validée : nouveau calcul dans l\'appli…')
        if not info.get('figee') or cam is None:
            return
        mv = self.deplacement_clavier(cam)
        if self.acc_delta is not None:
            self.changer_accroche(self.acc_delta)
        if mv is not None:
            d = np.array(info.get('d') or [0, 0, 0]) + mv
            info['d'] = d.tolist()
            p['dest'] = p['dest'] + mv                    # tout de suite à l'écran
            self.action({'a': 'decal', 'd': d.tolist()})

    def deplacement_clavier(self, cam):
        """flèches (selon la caméra, axe le plus proche) et Pg↑ / Pg↓ (hauteur) -> pas en voxels ou None.
        22/11 : Pg↑ / Pg↓ SEULS = monter / descendre ; Maj + flèches / Maj + Pg↑ Pg↓ = prendre le bloc
        voisin (gauche, droite, devant, derrière, dessus, dessous) comme bloc d'accroche -> self.acc_delta"""
        F = cam['regard'].copy()
        F[1] = 0
        if abs(F[0]) > abs(F[2]):
            av, dr = np.array([np.sign(F[0]), 0, 0]), np.array([0, 0, -np.sign(F[0])])
        else:
            av, dr = np.array([0, 0, np.sign(F[2])]), np.array([np.sign(F[2]), 0, 0])
        mv = np.zeros(3)
        for nom, v in (('haut', av), ('bas', -av), ('droite', dr), ('gauche', -dr)):
            if self.touche(nom):
                mv += v
        maj_ = ((getattr(self, 'info', {}) or {}).get('touches') or {}).get('maj_code') or TOUCHES['maj']   # 20/12
        maj = bool(u32.GetAsyncKeyState(maj_) & 0x8000)
        haut, bas = self.touche('pgup'), self.touche('pgdn')      # lues toujours (état des touches à jour)
        mv[1] += int(haut) - int(bas)
        self.acc_delta = None
        if not mv.any():
            return None
        if maj:                                           # Maj : changer de bloc d'accroche, le plan ne bouge pas
            self.acc_delta = mv.astype(int)
            return None
        return mv.astype(int)

    def changer_accroche(self, delta):
        """22/11 (demande : « Maj + flèche gauche me fait prendre le bloc de gauche comme fixation ») : le bloc
        d'accroche devient son voisin dans la direction `delta` (voxels du monde, selon la caméra) ; le nouveau bloc
        se pose sur le bloc visé (le plan se décale donc d'un bloc à l'opposé). Gardé pour ce plan
        (compagnon/accroches.json) : par l'appli si elle pilote le fantôme, sinon ici (menu en jeu F7)."""
        import plans
        p, info = self.place, getattr(self, 'info', {}) or {}
        pl, k = p.get('pl'), p.get('rotation', 0)
        if pl is None or not p.get('plan_file'):
            self.dire('Bloc d\'accroche : seulement pour un plan (pas une copie de cadre)')
            return
        if p.get('dest_apercu') is not None and self.curs_vox is not None:   # suit la visée
            ancre_w = np.array(self.curs_vox[0][0]) + self.ajust
            dest = p['dest_apercu']
        elif info.get('dbloc') and p.get('dest') is not None:                 # copie prête dans l'appli
            ancre_w = np.array(info['dbloc']) + np.array(info.get('d') or [0, 0, 0])
            dest = p['dest']
        else:
            return
        t = plans.transform_for(pl, tuple(int(c) for c in dest), k)
        a0 = plans.cadre_inverse(t, tuple(int(c) for c in ancre_w))
        a1 = plans.cadre_inverse(t, tuple(int(c) for c in ancre_w + delta))
        if a1 == a0:
            self.dire('Bloc d\'accroche : déjà au bord du plan')
            return
        info['ancre'] = {'bloc': list(a1)}
        self.curs_vox = None                              # suit la visée : recalcul avec le nouveau bloc
        if p.get('dest_apercu') is None and info.get('dbloc'):
            p['dest'] = dest_ancree(pl, info['dbloc'], k, info['ancre'], info.get('d'))
        self.dire(f'Bloc d\'accroche : {a1[0] / 2:g} m × {a1[2] / 2:g} m du coin du plan, hauteur {a1[1] / 2:g} m')
        if info.get('port'):
            self.action({'a': 'accroche_bloc', 'p': list(a1)})
            return
        try:                                              # menu en jeu : on garde le choix nous-mêmes
            plans.garder_accroche(p['plan_file'], a1)
            f = os.path.join(TRAVAIL, 'menu_jeu.json')
            r = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
            r['ancre'] = "🎯 Bloc choisi dans la vue 3D de l'appli"      # = menu_jeu.ANCRES (option 'vue')
            json.dump(r, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            f = os.path.join(TRAVAIL, 'fantome.json')
            d = json.load(open(f, encoding='utf-8'))
            d['ancre'] = info['ancre']
            json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'))
            os.replace(f + '.tmp', f)
        except (OSError, ValueError) as ex:
            self.dire(f'Bloc d\'accroche non enregistré : {ex}')

    def action(self, a):
        """ordre au compagnon (127.0.0.1, vue reliée) ; sans attendre la réponse"""
        port = (getattr(self, 'info', {}) or {}).get('port')
        if not port:
            return

        def envoyer():
            try:
                import urllib.request
                urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/action',
                                                              data=json.dumps(a).encode(), method='POST'), timeout=2)
            except Exception as ex:
                self.dire(f'Appli injoignable : {ex}')
        threading.Thread(target=envoyer, daemon=True).start()

    # ---------------------------------------------------------- caméra
    def _trouver(self):
        try:
            self.pid = self.pid or mj.trouver_pid()
            if not self.pid:
                self.etat = 'Enshrouded n\'est pas lancé.'
                return
            self.proc = self.proc or mj.Processus(self.pid)
            self.essais_cam = getattr(self, 'essais_cam', 0) + 1
            # recherche rapide (0,3 s) ; la complète (~1 min) seulement toutes les 20 tentatives
            adr = mj.camera(self.proc, log=lambda m: None, complet=self.essais_cam % 20 == 1)
            if adr:
                self.adr = adr
                self.etat = ''
            else:
                # 22/11 : on ne s'arrête plus (lancé par le menu en jeu dès le menu principal) : nouvel essai
                self.etat = 'Caméra introuvable : es-tu bien dans ton monde (pas au menu) ? Nouvel essai…'
        except Exception as ex:
            self.etat = f'Erreur : {ex}'
        finally:
            self.cherche_cam, self.fin_recherche = False, time.time()

    def camera(self):
        if self.test:
            t = time.time() * 0.3
            cible = np.array([4084.5, 770.0, 2749.75])
            pos = cible + np.array([np.sin(t) * 12, 4.0, np.cos(t) * 12])
            F = cible - pos
            F /= np.linalg.norm(F)
            R = np.cross([0.0, 1.0, 0.0], F)
            R /= np.linalg.norm(R)
            return {'pos': pos, 'droite': R, 'haut': np.cross(F, R), 'regard': F, 'p00': 0.626, 'p11': 1.192}
        if not self.adr:
            if not getattr(self, 'cherche_cam', False) and time.time() - getattr(self, 'fin_recherche', 0) > 3:
                self.cherche_cam = True
                threading.Thread(target=self._trouver, daemon=True).start()
            return None
        c = mj.lire_camera(self.proc, self.adr)
        if c is None:                                   # caméra perdue (chargement, menu…) : la rechercher
            self.adr = None
            self.etat = 'Caméra perdue : nouvelle recherche…'
            if not getattr(self, 'cherche_cam', False):
                self.cherche_cam = True
                threading.Thread(target=self._trouver, daemon=True).start()
        return c

    # ---------------------------------------------------------- dessin
    def zone_en_cours(self):
        """25/11 : 1er coin de la zone sans bloc (Maj + C, compagnon/fantome_zone.json {'a': voxel, 't'}) ou None"""
        now = time.time()
        if now - getattr(self, '_zone_lu', 0) > 0.25:
            self._zone_lu = now
            try:
                d = json.load(open(os.path.join(TRAVAIL, 'fantome_zone.json'), encoding='utf-8'))
            except (OSError, ValueError):
                d = None
            self._zone = (np.array(d['a'], dtype=int) if d and d.get('a') and now - float(d.get('t', 0)) < 1800
                          else None)
        return getattr(self, '_zone', None)

    def bloc_vise(self, cam=None):
        """bloc visé (celui qu'on touche : point visé − normale), lu en mémoire ; le dernier connu si illisible
        (02/12 : ou si le point n'est pas sur la visée de la caméra : sans marteau en main, vieux point du jeu)"""
        import memoire_curseur as mc
        if not (self.proc and self.adr):
            return getattr(self, '_zone_b', None)
        if self.curs_adr is None and time.time() - self.curs_essai > 0.5:
            self.curs_essai = time.time()
            try:
                self.curs_adr = mc.curseur(self.proc, self.adr, log=lambda m: None, complet=False)
            except Exception:
                self.curs_adr = None
        r = mc.lire_point(self.proc, self.curs_adr) if self.curs_adr else None
        import menu_jeu
        if r is not None and r[1] is not None and menu_jeu.curseur_sur_visee(r[0], cam):
            self._zone_b = np.floor((np.asarray(r[0], dtype=float) - np.asarray(r[1], dtype=float) * 0.25) * 2
                                    ).astype(int)
        return getattr(self, '_zone_b', None)

    def boite_zone(self, cam=None):
        """cadre JAUNE du 1er coin au bloc visé, en direct (+ le 1er coin en cyan) ; [] sans sélection en cours"""
        a = self.zone_en_cours()
        if a is None:
            return []
        b = self.bloc_vise(cam)
        b = a if b is None else b
        lo, hi = np.minimum(a, b), np.maximum(a, b) + 1
        t = (hi - lo) / 2
        return [(boite(lo / 2, hi / 2), JAUNE, 2, f'Zone {t[0]:g} × {t[1]:g} × {t[2]:g} m',
                 np.array([lo[0], hi[1], lo[2]], dtype=float) / 2),
                (boite(a / 2, a / 2 + 0.5), CYAN, 2, '', None)]

    def boite_coffre(self):
        """coffre à montrer (« 📍 Montrer en jeu » de Chercher dans les coffres) : compagnon/fantome_coffre.json
        {'pos': [x, haut, z] m, 'nom', 't'} ; boîte orange + colonne de 8 m au-dessus, pendant 10 min"""
        now = time.time()
        if now - getattr(self, '_coffre_lu', 0) > 1.0:
            self._coffre_lu = now
            try:
                d = json.load(open(os.path.join(TRAVAIL, 'fantome_coffre.json'), encoding='utf-8'))
            except (OSError, ValueError):
                d = None
            self._coffre = d if d and d.get('pos') and now - float(d.get('t', 0)) < 600 else None
        c = getattr(self, '_coffre', None)
        if not c:
            return []
        x, y, z = (float(v) for v in c['pos'])
        lo, hi = np.array([x - 0.6, y - 0.05, z - 0.6]), np.array([x + 0.6, y + 1.1, z + 0.6])
        colonne = np.array([((x, y + 1.1, z), (x, y + 8, z))], dtype=float)
        return [(boite(lo, hi), ORANGE, 3, '📦 ' + str(c.get('nom') or 'coffre'), np.array([x, y + 8.3, z])),
                (colonne, ORANGE, 2, '', None)]

    def image(self):
        try:
            self.lancer_rendu()
            self._image()
        except Exception as ex:
            self.etat = f'Erreur : {ex!r}'
        self.root.after(15, self.image)

    def _image(self):
        self.lire_placement()                             # 25/11 : à chaque image (avant : 1 sur 8 -> fantôme lent)
        if self.n_img % 8 == 0:
            try:                                        # un fantôme plus récent a démarré : celui-ci s'arrête
                if int(open(self.fichier_pid).read().strip()) != os.getpid():
                    self.root.destroy()
                    return
            except (OSError, ValueError):
                pass
        if self.test:
            x, y, l, h = 50, 50, 960, 540
        else:
            if self.pid and (not getattr(self, '_jeu', None) or self.n_img % 60 == 0 or not u32.IsWindow(self._jeu)):
                self._jeu = fenetre_du_jeu(self.pid)          # gardée (EnumWindows à chaque image : coûteux)
            jeu = getattr(self, '_jeu', None) if self.pid else None
            self.garder_jeu_devant(jeu)
            devant = bool(jeu and u32.GetForegroundWindow() in (jeu, self.hwnd_moi) and not u32.IsIconic(jeu))
            if not devant:
                self.root.withdraw()
                self.n_img += 1
                return
            x, y, l, h = rect_client(jeu)
        cam = self.camera()
        self.clavier(cam)
        self.suivre_apercu(cam)
        # 22/11 : menu en jeu SANS plan (abandonné, collé, masqué, appli vidée) : rien du tout à l'écran
        # (plus de repères ni de boîte jaune du dernier plan collé)
        zone_ = self.boite_zone(cam)                      # 25/11 : zone sans bloc en cours de sélection
        # 26/11 (demande : vieille boîte jaune « Maison de départ » + repères datés à côté du cadre de zone) : jeu
        # lancé avec Flameforger (menu en jeu ou appli normale) = seulement ce qui est EN COURS (plan suivi, zone,
        # coffre pris), jamais le dernier plan collé ni les repères (ancien mode « pose un bloc destination »)
        en_jeu_ = bool((getattr(self, 'info', {}) or {}).get('par_menu') or '--avec-jeu' in sys.argv)
        # 25/11 : coffre montré (« 📍 Montrer ce coffre en jeu ») = dessiné même sans plan (avant : fantôme caché)
        sans_plan = not self.place and not zone_ and en_jeu_ and not self.boite_coffre()
        if not self.visible or sans_plan:
            self.root.withdraw()
            return
        g = f'{l}x{h}+{x}+{y}'
        if self.root.geometry() != g:
            self.root.geometry(g)
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            self.montrer_sans_focus(jeu if not self.test else None)
        segs, etiq = [], []
        if cam is not None:
            p = self.place
            objets = [] if en_jeu_ else list(self.reperes) if not p else list(self.reperes[:1])
            if not en_jeu_ and not p and self.dest_mem.get('dest') and self.dest_mem.get('plan'):
                objets += self.boite_dernier_plan()
            z = (getattr(self, 'info', {}) or {}).get('zone') if p else None
            if p and p.get('dest_apercu') is not None and p.get('zone_vue'):   # suivi : zone de la position vue
                z = p['zone_vue']
            if z and p.get('dest_apercu') is not None:    # suivi de l'aperçu : contrôle local de la position vue
                z = dict(z, depasse=bool(p.get('hors_zone')), y=int(p['dest_apercu'][1] + p['lo'][1]))
            if z:                                         # zone de la base : orange, rouge si la copie dépasse
                y = z['y'] / 2 + 0.05
                (x0, z0), (x1, z1) = [v / 2 for v in z['mn']], [v / 2 for v in z['mx']]
                coins = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
                seg = [(coins[i], coins[(i + 1) % 4]) for i in range(4)]
                seg += [(c, (c[0], c[1] + 4, c[2])) for c in coins]
                coulz = ROUGE if z.get('depasse') else ORANGE
                objets.append((np.array(seg, dtype=float), coulz, 2,
                               'zone de la base' + (' : DÉPASSE' if z.get('depasse') else ''),
                               np.array([x0, y + 4.3, z0])))
            dest_vue = p.get('dest_apercu') if p and p.get('dest_apercu') is not None else (p or {}).get('dest')
            if p and dest_vue is not None:
                o = dest_vue.astype(float)
                coul = (ROUGE if (p.get('dest_apercu') is None and p.get('etat') == 'erreur')
                        or (p.get('dest_apercu') is not None and p.get('hors_zone')) else CYAN)
                if not (self.info or {}).get('coffre'):   # 24/11 : coffre pris = pas de cadre jaune
                    objets.append((boite((p['lo'] + o) / 2, (p['hi'] + o) / 2), JAUNE, 2, p['pl']['name'],
                                   (np.array([p['lo'][0], p['hi'][1], p['lo'][2]]) + o) / 2))
                # case utilisée (cyan) ; 02/12 (demande : « quand je prends le coffre il y a un carré bleu ») : pas
                # avec un coffre pris (il est posé au point visé exact, pas sur une case)
                if (p.get('dest_apercu') is not None and getattr(self, 'case_cur', None)
                        and not (self.info or {}).get('coffre')):
                    lo_c = np.array(self.case_cur, dtype=float) / 2
                    objets.append((boite(lo_c, lo_c + 0.5), CYAN, 2, '', None))
                if (self.rendu is None or self.rendu.poll() is not None or p.get('tourne')
                        or p.get('etat') == 'calcul'):    # contours (sans rendu texturé, ou pendant un calcul)
                    objets.append(((p['forme'] + o) / 2, coul, 1, '', None))
            objets += self.boite_coffre()
            objets += zone_
            for seg, coul, ep, nom, pt in objets:
                segs += [(q, coul, ep) for q in projeter(cam, seg, l, h)[:4000]]
                if nom and pt is not None:
                    e = point_ecran(cam, pt, l, h)
                    if e:
                        etiq.append((e, nom, coul))
        self._lignes(segs)
        self._etiquettes(etiq)
        self.n_img += 1
        if time.time() - self.t_img > 1:
            self.ips = self.n_img / (time.time() - self.t_img)
            self.n_img, self.t_img = 0, time.time()
        par_menu = bool((getattr(self, 'info', {}) or {}).get('par_menu'))
        if self.etat and par_menu and not self.etat.startswith('Erreur'):
            t = ''                       # piloté par le menu en jeu : pas de message d'attente (bulle du menu)
        elif self.etat:
            t = self.etat
        elif self.message and time.time() - self.t_message < 8:
            t = self.message
        elif not self.place and self.zone_en_cours() is None and getattr(self, '_coffre', None):
            # 25/11 : seulement le coffre montré (Chercher dans les coffres) : barre courte
            # (touches gérées par en_jeu.py, qui écrit « touches » dans fantome.json)
            t = (f'📦 Coffre « {self._coffre.get("nom") or "coffre"} » : repère ORANGE (10 min)'
                 + (f'  ·  {self.nt("annuler")} ou {self.nt("masquer")} : l\'effacer'
                    if (getattr(self, 'info', {}) or {}).get('touches') else ''))
        elif self.zone_en_cours() is not None:
            t = (f'▭ ZONE : 1er coin posé\nva au coin opposé et vise-le  ·  {self.nt("prendre_coffre")} : capturer  ·  '
                 f'{self.nt("annuler")} : abandonner')
        elif self.place and (getattr(self, 'info', {}) or {}).get('coffre'):
            # 24/11 : coffre pris = barre courte (elle cachait la bulle « Déplacement du coffre… »)
            info = self.info
            t = (f'📦 {info.get("plan") or "Coffre"}'
                 + (('  ·  ⛔ un bloc ou un objet gêne à cette place' if self.place.get('coffre_gene')
                     else '  ·  ⛔ vise le DESSUS d\'un sol ou d\'un bloc') if self.place.get('coffre_bloque') else '')
                 + f'\nvise sa nouvelle place  ·  {self.nt("f7")} : tourner  ·  {self.nt("poser_coffre")} : poser  ·  '
                 f'{self.nt("annuler")} : lâcher')
        elif self.place:
            p = self.place
            info = getattr(self, 'info', {}) or {}
            if p.get('dest_apercu') is not None:
                aj = self.ajust
                hz = p.get('hors_zone')
                f6_ = self.nt('f6')
                etat = ((f'FIGÉ SUR PLACE ({f6_} : reprendre le suivi)' if self.apercu_fige else
                         f"SUIT L'APERÇU DE CONSTRUCTION ({f6_} : figer)")
                        + (' · ⛔ HORS ZONE : ' + ', '.join(f'{v:g} m {k}' for k, v in hz.items()) if hz else
                           ' · ✔ dans la zone')
                        + (f' · {self.nt("coller")} : coller ici · {self.nt("masquer")} : masquer · '
                           f'{self.nt("annuler")} : abandonner ce plan' if par_menu
                           else ' · pose le bloc là où tu veux le plan')
                        + (f' · ajustement {aj[0] / 2:+g} / {aj[1] / 2:+g} / {aj[2] / 2:+g} m ({self.nt("f5")} : zéro)'
                           if aj.any() else ''))
            elif info.get('suivre_apercu') and not self.apercu_fige and self.curs_etat:
                etat = self.curs_etat
            elif p.get('dest') is None:
                etat = 'POSE UN BLOC DESTINATION EN JEU : le plan s\'affichera dessus (après la sauvegarde du jeu)'
            elif p.get('etat') == 'erreur':
                etat = '✖ ' + (info.get('message') or 'impossible ici')
            else:
                d = info.get('d') or [0, 0, 0]
                etat = ('position du bloc posé' if not any(d) else
                        f'bloc posé + ajustement {d[0] / 2:+g} / {d[1] / 2:+g} / {d[2] / 2:+g} m '
                        '(« Coller » recalcule tout seul)')
                if p.get('tourne') or p.get('etat') == 'calcul':
                    etat = 'calcul de la copie dans l\'appli… (contours en attendant)'
            try:
                st = json.load(open(os.path.join(TRAVAIL, 'fantome_rendu_stats.json')))
                rs = f' · texturé {st["ips"]:.0f} i/s ({st["ms"]:.0f} ms)'
            except (OSError, ValueError, KeyError):
                rs = ''
            t = (f'👻 {p["pl"]["name"]} · {90 * p["rotation"]}°\n{etat}\n'
                 f'← → ↑ ↓ déplacer · Pg↑ / Pg↓ hauteur · Maj + ← → ↑ ↓ Pg↑ Pg↓ : bloc d\'accroche · '
                 f'{self.nt("f7")} tourner · '
                 + (f'{self.nt("f5")} ajustement à zéro' if info.get('touches') else 'F5 retour au bloc · F8 masquer')
                 + 
                 f'  ·  {self.ips:.0f} i/s{rs}')
        else:
            t = f'FANTÔME · vert : bloc actuel · magenta : anciens · jaune : dernier plan · F8 masquer · {self.ips:.0f} i/s'
        self.style_barre()
        self.cv.itemconfigure(self.txt, text=t)
        self.cv.coords(self.txt, l / 2, 10)
        bb = self.cv.bbox(self.txt)
        if bb and t:
            self.cv.coords(self.fond, bb[0] - 14, bb[1] - 6, bb[2] + 14, bb[3] + 6)
        else:
            self.cv.coords(self.fond, 0, 0, 0, 0)
        self.cv.tag_raise(self.fond)
        self.cv.tag_raise(self.txt)

    def boite_dernier_plan(self):
        if not hasattr(self, '_boite_plan'):
            self._boite_plan = []
            d = self.dest_mem
            try:
                import plans
                nom = next((f for f, e in (d.get('plans') or {}).items() if e.get('plan') == d['plan']), None)
                if nom:
                    pl = plans.load(os.path.join(TRAVAIL, 'plans', nom))
                    t = plans.transform_for(pl, tuple(d['dest']), d['rotation'])
                    lo = np.array(t.D) / 2
                    hi = (np.array(t.D) + t.size) / 2
                    self._boite_plan = [(boite(lo, hi), JAUNE, 2, d['plan'], np.array([lo[0], hi[1], lo[2]]))]
            except Exception:
                pass
        return self._boite_plan

    def _lignes(self, segs):
        """chaque trait : bord noir dessous (lisible sur le ciel comme sur l'herbe) + couleur dessus"""
        neuf = False
        while len(self.items) < len(segs):
            self.items.append((self.cv.create_line(0, 0, 0, 0, fill='#000000', tags=('ombre',)),
                               self.cv.create_line(0, 0, 0, 0)))
            neuf = True
        if neuf:
            self.cv.tag_lower('ombre')
        for i, (om, it) in enumerate(self.items):
            if i < len(segs):
                q, coul, ep = segs[i]
                ep = ep + 1
                self.cv.coords(om, *q)
                self.cv.coords(it, *q)
                self.cv.itemconfigure(om, width=ep + 3, state='normal')
                self.cv.itemconfigure(it, fill=coul, width=ep, state='normal')
            elif self.cv.itemcget(it, 'state') != 'hidden':
                self.cv.itemconfigure(om, state='hidden')
                self.cv.itemconfigure(it, state='hidden')

    def _etiquettes(self, etiq):
        while len(self.etiq) < len(etiq):
            self.etiq.append(self.cv.create_text(0, 0, anchor='s', font=('Segoe UI', 12, 'bold')))
        for i, it in enumerate(self.etiq):
            if i < len(etiq):
                (ex, ey), nom, coul = etiq[i]
                self.cv.coords(it, ex, ey)
                self.cv.itemconfigure(it, text=nom, fill=coul, state='normal')
            else:
                self.cv.itemconfigure(it, state='hidden')


def main(argv):
    mj.priorite_basse()
    pid = int(argv[argv.index('--pid') + 1]) if '--pid' in argv else None
    f = Fantome(pid, test='--test' in argv)
    if '--avec-jeu' in argv and pid:      # lancé par le menu en jeu : s'arrête avec le jeu (sinon Steam attend)
        def surveiller():
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)
            code = ctypes.c_ulong()
            vivant = bool(h) and k32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259
            if h:
                k32.CloseHandle(h)
            if vivant:
                f.root.after(1000, surveiller)
            else:
                f.root.destroy()
        f.root.after(1000, surveiller)
    if '--duree' in argv:
        f.root.after(int(float(argv[argv.index('--duree') + 1]) * 1000), f.root.destroy)
    try:
        f.root.mainloop()
    finally:
        if f.rendu is not None and f.rendu.poll() is None:
            f.rendu.terminate()


if __name__ == '__main__':
    main(sys.argv[1:])
