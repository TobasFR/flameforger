"""22/12 (demande : « sur le terrain, qu'on ait la souris, pour poser là où on met la souris, et pas la visée du
personnage ; il faut que ce soit séparé ») : le pinceau de terrain visé à la SOURIS.

Option de la page Terrain (« Viser à la souris », décochée par défaut). Mode Terrain allumé et option cochée :
  - une fenêtre presque invisible (alpha 1/255) couvre la fenêtre du jeu et prend le 1er plan : le jeu perd le focus,
    lâche la souris et ne tourne plus la caméra (comme le menu F10) ; curseur en croix + rond jaune du pinceau ;
  - clic gauche = appliquer l'outil sous la souris ; molette = taille ; clic droit ou Échap = souris rendue au jeu
    (pour marcher / tourner) ; clic du milieu dans le jeu = souris reprise par le pinceau ;
  - la barre Terrain du bas n'est PAS couverte (région de la surface découpée autour d'elle) : un clic dessus choisit
    la matière, l'outil ou la taille, jamais un coup de pinceau ;
  - 22/12 (2) (demande : « pas un gros carré noir, un rond jaune à travers lequel on voit ») : le rond est une petite
    fenêtre DÉCOUPÉE par une région (SetWindowRgn : un anneau, rien d'autre) ; pas de couleur clé (carré noir).
    22/12 (3) : le rond laisse passer les clics (WS_EX_LAYERED + TRANSPARENT, opaque) ; avant, la petite croix de
    son centre était SOUS le curseur et prenait chaque clic -> un clic sur la barre du bas donnait un coup de
    pinceau ;
  - visée : rayon caméra -> pixel (mêmes caméra / projection que le fantôme, memoire_jeu.lire_camera), puis voxels
    lus EN DIRECT par le mod, par morceaux de 32³ traversés par le rayon (Morceaux, gardés en mémoire pendant la
    visée, relus après un coup) jusqu'au premier voxel plein ; ils servent aussi au coup de pinceau ; lecture
    d'avance quand la souris s'arrête (le clic trouve le terrain déjà lu).
Calculs purs testés sans jeu : rayon(), premier_plein(), morceaux_du_rayon(), Morceaux, toucher(), rayon_ecran(),
anneau_rects()."""
import ctypes
import math
import os
import struct
from ctypes import wintypes

import numpy as np

u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
u32.GetWindowLongW.restype = ctypes.c_long
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.GetAncestor.restype = wintypes.HWND
u32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
u32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
u32.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN]
g32.CreateEllipticRgn.restype = wintypes.HRGN
g32.CreateRectRgn.restype = wintypes.HRGN
g32.CombineRgn.argtypes = [wintypes.HRGN, wintypes.HRGN, wintypes.HRGN, ctypes.c_int]
g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
g32.PtInRegion.argtypes = [wintypes.HRGN, ctypes.c_int, ctypes.c_int]
RGN_OR, RGN_DIFF = 2, 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80, 0x08000000
WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x80000, 0x20
u32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
LWA_ALPHA = 2
VK_MBUTTON = 0x04
PORTEE = 96.0          # m : au-delà, « pas de terrain sous la souris »
DESSOUS = 60.0         # m sous la caméra : le rayon s'arrête là (pas de terrain plus bas)
BLOC = 32              # voxels : morceau lu par le mod (flameforger/leger : BLOC)
PAS = 0.1              # m entre deux points testés le long du rayon
JAUNE = '#f2c230'
EPAIS = 3              # px : épaisseur du rond


# ------------------------------------------------------------------ calcul (pur)
def rayon(cam, sx, sy, l, h):
    """pixel (sx, sy) de la zone client l × h -> (origine m, direction unitaire) ; inverse de fantome.point_ecran"""
    a = (2.0 * sx / l - 1.0) / cam['p00']
    b = (1.0 - 2.0 * sy / h) / cam['p11']
    d = np.asarray(cam['regard'], float) + a * np.asarray(cam['droite'], float) + b * np.asarray(cam['haut'], float)
    return np.asarray(cam['pos'], float), d / np.linalg.norm(d)


def plein(v):
    """voxel qui arrête la souris : terrain dense à moitié au moins, ou construction"""
    v = np.asarray(v, dtype=np.int64)
    m, dens = v & 0xFF, (v >> 8) & 0xFF
    return (m != 0) & (((m < 128) & (dens >= 128)) | ((m >= 128) & (dens > 0)))


def boite_troncon(org, d, t0, t1, marge=1):
    """boîte de voxels [lo, hi] (inclus) qui contient le tronçon [t0, t1] du rayon, `marge` cases autour"""
    a, b = org + d * t0, org + d * t1
    lo = tuple(int(math.floor(min(x, y) * 2)) - marge for x, y in zip(a, b))
    hi = tuple(int(math.floor(max(x, y) * 2)) + marge for x, y in zip(a, b))
    return lo, hi


def fin_rayon(org, d, portee=PORTEE, dessous=DESSOUS):
    """distance où le rayon s'arrête : portée, ou `dessous` m sous la caméra s'il descend"""
    if d[1] < -1e-6:
        return min(portee, dessous / -d[1])
    return portee


def premier_plein(o, dims, vals, org, d, t0, t1, pas=PAS):
    """premier point (m) du tronçon [t0, t1] dans un voxel plein de la capture (o, dims, vals) -> (point, t) ou None"""
    g = np.asarray(vals, dtype=np.uint16).reshape(dims[2], dims[1], dims[0])
    t = np.arange(t0, t1 + pas / 2, pas)
    p = org[None, :] + d[None, :] * t[:, None]
    c = np.floor(p * 2).astype(np.int64) - np.asarray(o)[None, :]
    dedans = np.all((c >= 0) & (c < np.asarray(dims)[None, :]), 1)
    ok = np.zeros(len(t), bool)
    ok[dedans] = plein(g[c[dedans, 2], c[dedans, 1], c[dedans, 0]])
    i = np.flatnonzero(ok)
    if not len(i):
        return None
    return tuple(float(x) for x in p[i[0]]), float(t[i[0]])


def morceaux_du_rayon(org, d, t0, t1, pas=PAS):
    """morceaux de 32 voxels (origines) traversés par le rayon [t0, t1], dans l'ordre, chacun avec son [t début, t fin]"""
    t = np.arange(t0, t1 + pas / 2, pas)
    c = np.floor(np.floor((org[None, :] + d[None, :] * t[:, None]) * 2) / BLOC).astype(np.int64) * BLOC
    r = []
    for k in range(len(t)):
        o = tuple(int(x) for x in c[k])
        if r and r[-1][0] == o:
            r[-1][2] = float(t[k])
        else:
            r.append([o, float(t[k]), float(t[k])])
    return [(o, a, b) for o, a, b in r]


class Morceaux:
    """22/12 (3) : voxels lus EN DIRECT par morceaux de 32³ (comme le mod les lit), gardés en mémoire pendant la visée
    à la souris ; lire(lo, hi) a l'allure de capture_directe.capturer (pinceau_terrain.appliquer s'en sert).
    Pourquoi : le mod met ~0,25 s par morceau (le jeu répond « pas encore prêt » au 1er essai) ; une grande boîte
    (rayon entier, 22/12 (2)) en comptait 60 -> 16 à 30 s -> délai dépassé, rien posé. Ici : seuls les morceaux
    traversés par le rayon, un par un jusqu'au terrain, puis plus rien à relire tant qu'on vise au même endroit ;
    oublier() après un coup de pinceau (le terrain a changé)."""

    def __init__(self, capturer=None, duree=120.0, log=lambda *a: None):
        import threading
        self.capturer, self.duree, self.log = capturer, duree, log
        self.m = {}                        # origine -> (heure, tableau 32³ [z, y, x])
        self.verrou = threading.RLock()
        self.demandes = 0                  # captures envoyées au mod (tests)

    def _cap(self):
        return self.capturer or capturer_rapide

    @staticmethod
    def origines(lo, hi):
        rg = [range(lo[a] // BLOC * BLOC, hi[a] // BLOC * BLOC + 1, BLOC) for a in range(3)]
        return [(x, y, z) for z in rg[2] for y in rg[1] for x in rg[0]]

    def assurer(self, origines):
        """lit au mod les morceaux absents (ou trop vieux) : une capture pour leur boîte englobante"""
        import time
        with self.verrou:
            now = time.time()
            manque = [o for o in origines if o not in self.m or now - self.m[o][0] > self.duree]
            if not manque:
                return
            lo = tuple(min(o[a] for o in manque) for a in range(3))
            hi = tuple(max(o[a] for o in manque) + BLOC - 1 for a in range(3))
            self.demandes += 1
            cap = self._cap()(lo, hi, objets=False, delai=20, log=self.log)
            if cap is None:
                raise RuntimeError('pas de réponse du mod (monde chargé ?)')
            o, dims = cap[0], cap[1]
            g = np.asarray(cap[2], dtype=np.uint16).reshape(dims[2], dims[1], dims[0])
            for oz in range(lo[2], hi[2] + 1, BLOC):
                for oy in range(lo[1], hi[1] + 1, BLOC):
                    for ox in range(lo[0], hi[0] + 1, BLOC):
                        a = g[oz - o[2]:oz - o[2] + BLOC, oy - o[1]:oy - o[1] + BLOC, ox - o[0]:ox - o[0] + BLOC]
                        self.m[(ox, oy, oz)] = (now, a.copy())

    def morceau(self, o):
        self.assurer([o])
        return self.m[o][1]

    def lire(self, lo, hi, objets=False, **kw):
        """(lo, dims, valeurs) de la boîte [lo, hi] (inclus), servie par les morceaux"""
        if objets:
            return capture_cd(lo, hi, objets=True, **kw)
        with self.verrou:
            ors = self.origines(lo, hi)
            self.assurer(ors)
            dims = tuple(h - l + 1 for l, h in zip(lo, hi))
            out = np.zeros((dims[2], dims[1], dims[0]), np.uint16)
            for o in ors:
                a = self.m[o][1]
                x0, y0, z0 = (max(lo[k], o[k]) for k in range(3))
                x1, y1, z1 = (min(hi[k], o[k] + BLOC - 1) for k in range(3))
                out[z0 - lo[2]:z1 - lo[2] + 1, y0 - lo[1]:y1 - lo[1] + 1, x0 - lo[0]:x1 - lo[0] + 1] = \
                    a[z0 - o[2]:z1 - o[2] + 1, y0 - o[1]:y1 - o[1] + 1, x0 - o[0]:x1 - o[0] + 1]
            return tuple(lo), dims, out.ravel()

    def ecrire(self, cases):
        """22/12 (4) : cases {(x, y, z): valeur} que le mod vient de poser, reportées dans les morceaux gardés (le
        coup suivant d'un glissé n'attend pas une relecture)"""
        with self.verrou:
            for (x, y, z), v in cases.items():
                o = (x // BLOC * BLOC, y // BLOC * BLOC, z // BLOC * BLOC)
                if o in self.m:
                    self.m[o][1][z - o[2], y - o[1], x - o[0]] = v

    def oublier(self, lo=None, hi=None):
        """morceaux de la boîte [lo, hi] oubliés (tous sans boîte) : relus au prochain coup"""
        with self.verrou:
            if lo is None:
                self.m.clear()
                return
            for o in self.origines(lo, hi):
                self.m.pop(o, None)


def capture_cd(lo, hi, **kw):
    import capture_directe as cd
    return cd.capturer(lo, hi, **kw)


def toucher(org, d, morceaux, portee=PORTEE):
    """point (m) où le rayon touche le premier voxel plein et sa distance -> (point, t) ou None ; les morceaux
    traversés sont lus un par un, du plus proche au plus loin (RuntimeError si le mod ne répond pas)"""
    for o, t0, t1 in morceaux_du_rayon(org, d, 0.5, fin_rayon(org, d, portee)):   # 0,5 m : pas la caméra
        r = premier_plein(o, (BLOC, BLOC, BLOC), morceaux.morceau(o), org, d, t0, t1)
        if r is not None:
            return r
    return None


def capturer_rapide(lo, hi, objets=False, dossier=None, delai=20.0, log=print):
    """comme capture_directe.capturer, voxels lus en tableau numpy (sans millions d'entiers Python)"""
    import time
    import capture_directe as cd
    import vers_flameforger as vf
    dossier = dossier or vf.DOSSIER_FF
    nom = f'capture-{int(time.time() * 1000)}'
    res = os.path.join(dossier, 'resultats', nom + '.ffc')
    vf.deposer(cd.commande(lo, hi, objets), nom, dossier)
    try:
        r = vf.attendre_resultat(nom, dossier=dossier, delai=delai, log=log)
        if not r or not r.startswith('OK') or not os.path.exists(res):
            log(f'capture en direct impossible : {r or "pas de réponse du mod"}')
            return None
        b = open(res, 'rb').read()
        if b[:8] != cd.MAGIC_CAPR:
            return None
        o = struct.unpack_from('<3i', b, 8)
        dims = struct.unpack_from('<3I', b, 20)
        n = dims[0] * dims[1] * dims[2]
        return o, dims, np.frombuffer(b, dtype='<u2', count=n, offset=32)
    finally:
        try:
            os.remove(res)          # 22/12 (3) : aussi quand l'attente a échoué (avant : .ffc de 4 Mo laissés)
        except OSError:
            pass


def rayon_ecran(rayon_m, dist, cam, h):
    """rayon du pinceau en pixels, vu à `dist` m (rond sous la souris)"""
    return max(6, int(rayon_m * cam['p11'] * h / 2 / max(dist, 1.0)))


def anneau_rects(r, epais=EPAIS):
    """forme du repère dans une fenêtre carrée de côté 2r + 1 : (ellipse extérieure, ellipse intérieure, croix (2
    rectangles)) en px ; seul l'anneau est dessiné, le reste n'existe pas (on voit le jeu à travers) ; 22/12 (3) :
    plus de croix (le curseur en croix montre déjà le centre)"""
    n = 2 * r + 1
    return (0, 0, n + 1, n + 1), (epais, epais, n + 1 - epais, n + 1 - epais), []


def region_anneau(r, epais=EPAIS):
    ext, inte, croix = anneau_rects(r, epais)
    rg = g32.CreateEllipticRgn(*ext)
    trou = g32.CreateEllipticRgn(*inte)
    g32.CombineRgn(rg, rg, trou, RGN_DIFF)
    g32.DeleteObject(trou)
    for rc in croix:
        b = g32.CreateRectRgn(*rc)
        g32.CombineRgn(rg, rg, b, RGN_OR)
        g32.DeleteObject(b)
    return rg


def region_sauf(l, h, trous):
    """région l × h moins les rectangles `trous` (x0, y0, x1, y1, relatifs) : la surface ne couvre pas la barre"""
    rg = g32.CreateRectRgn(0, 0, l, h)
    for x0, y0, x1, y1 in trous:
        b = g32.CreateRectRgn(int(x0), int(y0), int(x1), int(y1))
        g32.CombineRgn(rg, rg, b, RGN_DIFF)
        g32.DeleteObject(b)
    return rg


def lire_camera(pid):
    import memoire_jeu as mj
    p = mj.Processus(pid)
    try:
        adr = mj.camera(p, lambda *a: None, complet=False)
        return mj.lire_camera(p, adr) if adr else None
    finally:
        p.fermer()


def visee(pid, sx, sy, l, h, morceaux, cam=None):
    """(case voxel, point m, caméra m) sous la souris ; RuntimeError (texte pour le joueur)"""
    cam = cam or lire_camera(pid)
    if cam is None:
        raise RuntimeError('caméra du jeu illisible')
    org, d = rayon(cam, sx, sy, l, h)
    r = toucher(org, d, morceaux)
    if r is None:
        raise RuntimeError('pas de terrain sous la souris (trop loin ?)')
    p = r[0]
    return tuple(int(math.floor(c * 2)) for c in p), p, tuple(float(x) for x in org)


VK_INSERT, VK_ESCAPE = 0x2D, 0x1B
_bas = {}


def appui(vk):
    """touche (ou bouton) qui vient d'être enfoncée depuis le relevé précédent (front, sans le bit partagé 0x0001)"""
    bas = bool(u32.GetAsyncKeyState(vk) & 0x8000)
    avant, _bas[vk] = _bas.get(vk, False), bas
    return bas and not avant


def bouton_milieu():
    return appui(VK_MBUTTON)


class Kiln:
    """22/12 : la fenêtre de Kiln (Inser, dessinée DANS le jeu) ne doit pas recevoir de coup de pinceau : Inser
    appuyé dans le jeu l'ouvre / la ferme, Échap la ferme ; tant qu'elle est (sans doute) ouverte, la souris n'est
    pas prise par le pinceau"""
    def __init__(self):
        self.ouvert = False

    def relever(self, jeu_devant):
        ins, esc = appui(VK_INSERT), appui(VK_ESCAPE)
        if jeu_devant:
            if ins:
                self.ouvert = not self.ouvert
            if esc:
                self.ouvert = False
        return self.ouvert


# ------------------------------------------------------------------ fenêtres
class Souris:
    """surface qui capte la souris au-dessus du jeu (sauf la barre du bas) + rond jaune du pinceau"""

    def __init__(self, root, pid, appliquer, taille, rendre_jeu, journal=print):
        """appliquer(sx, sy, l, h) au clic gauche ; taille(sens) à la molette -> rayon en m ; rendre_jeu() quand le
        joueur rend la souris au jeu"""
        import tkinter as tk
        self.root, self.pid, self.appliquer, self.taille = root, pid, appliquer, taille
        self.rendre_jeu, self.journal = rendre_jeu, journal
        self.pris, self.cam, self.dist, self.rayon_m = False, None, 35.0, 2.0
        self.origine, self.trous, self.r_px = (0, 0, 1, 1), None, None
        self.morceaux = Morceaux(log=lambda *a: None)     # 22/12 (3) : terrain lu, gardé pendant la visée
        self.glisser, self._geste, self._dernier = None, False, None   # 22/12 (4) : clic maintenu en glissant
        self._avance, self._avance_id = False, None
        self.win = w = tk.Toplevel(root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', 1 / 255)            # invisible, mais reçoit les clics (0 les laisserait passer)
        w.configure(bg='black', cursor='crosshair')
        for b_, f_ in (('<Button-1>', self._clic), ('<Button-3>', self._rendre), ('<Button-2>', self._rendre),
                       ('<Escape>', self._rendre), ('<Insert>', self._rendre), ('<MouseWheel>', self._molette),
                       ('<Motion>', self._bouge), ('<B1-Motion>', self._glisse),
                       ('<ButtonRelease-1>', self._relache), ('<FocusOut>', self._fin_geste)):
            w.bind(b_, f_)
        # le rond : fenêtre opaque jaune découpée en anneau (région), TRAVERSÉE par les clics (22/12 (3))
        self.anneau = a = tk.Toplevel(root)
        a.withdraw()
        a.overrideredirect(True)
        a.attributes('-topmost', True)
        a.configure(bg=JAUNE)
        self._sans_activation(a)

    # -------------------------------------------------- état
    @staticmethod
    def _racine(w):
        try:
            w.update_idletasks()
            return u32.GetAncestor(w.winfo_id(), 2)
        except Exception:
            return None

    def hwnd(self):
        return self._racine(self.win)

    def devant(self):
        """ma surface (ou mon rond) a le 1er plan : le joueur vise à la souris"""
        try:
            fg = u32.GetAncestor(u32.GetForegroundWindow(), 2)
            return self.pris and fg in (self.hwnd(), self._racine(self.anneau))
        except Exception:
            return False

    def prendre(self, rayon_m=None):
        """la surface couvre la zone client du jeu et prend le 1er plan : le jeu lâche la souris"""
        if rayon_m:
            self.rayon_m = float(rayon_m)
        self.pris = True
        if os.environ.get('COMPAGNON_INVISIBLE') or not self.pid:
            return
        try:
            import fantome
            import menu_jeu
            h = fantome.fenetre_du_jeu(self.pid)
            if not h:
                self.pris = False
                return
            x, y, l, hh = fantome.rect_client(h)
            self.origine, self.trous = (x, y, l, hh), None
            self.win.geometry(f'{l}x{hh}+{x}+{y}')
            self.win.deiconify()
            self.win.lift()
            self._sans_activation(self.anneau)
            menu_jeu.prendre_premier_plan(self.win)
            self.cam = lire_camera(self.pid)
        except Exception as e:
            self.journal(f'souris terrain : prendre ({e!r})')

    def lacher(self, rendre=False):
        if not self.pris:
            return
        self.pris = False
        self._fin_geste()
        self.morceaux.oublier()                 # le joueur peut creuser / bâtir à la main : tout sera relu
        for w_ in (self.win, self.anneau):
            try:
                w_.withdraw()
            except Exception:
                pass
        if rendre:
            self.rendre_jeu()

    def detruire(self):
        self.lacher()
        for w_ in (self.win, self.anneau):
            try:
                w_.destroy()
            except Exception:
                pass

    def exclure(self, rects):
        """rectangles d'écran (x0, y0, x1, y1) que la surface ne couvre pas (la barre du bas) : un clic y arrive à
        la barre, jamais au pinceau ; région refaite seulement si ça a bougé"""
        if not self.pris or os.environ.get('COMPAGNON_INVISIBLE'):
            return
        x, y, l, h = self.origine
        trous = tuple((a - x, b - y, c - x, d - y) for a, b, c, d in rects)
        if trous == self.trous:
            return
        self.trous = trous
        try:
            u32.SetWindowRgn(self.hwnd(), region_sauf(l, h, trous), True)   # la région appartient à la fenêtre
        except Exception as e:
            self.journal(f'souris terrain : région ({e!r})')

    # -------------------------------------------------- souris
    def _clic(self, e):
        x, y, l, h = self.origine
        self._geste, self._dernier = True, (e.x_root, e.y_root)
        self.appliquer(e.x_root - x, e.y_root - y, l, h)

    def _glisse(self, e):
        """22/12 (4) clic gauche maintenu : le rond suit, et le trajet est découpé en points espacés d'un
        demi-rond (pas de trou si la souris va vite) envoyés à glisser('point', x, y, l, h)"""
        self._dessiner(e.x_root, e.y_root)
        if not self._geste or self.glisser is None or self._dernier is None:
            return
        x, y, l, h = self.origine
        x0, y0 = self._dernier
        dist = math.hypot(e.x_root - x0, e.y_root - y0)
        pas = max(4.0, (self.r_px or 16) * 0.5)
        if dist < pas:
            return
        n = int(dist // pas)
        for k in range(1, n + 1):
            px, py = x0 + (e.x_root - x0) * k * pas / dist, y0 + (e.y_root - y0) * k * pas / dist
            self.glisser('point', int(round(px)) - x, int(round(py)) - y, l, h)
        self._dernier = (x0 + (e.x_root - x0) * n * pas / dist, y0 + (e.y_root - y0) * n * pas / dist)

    def _relache(self, _e=None):
        self._fin_geste()

    def _fin_geste(self, _e=None):
        """bouton relâché (même hors de la surface : Tk garde la souris pendant le clic), focus perdu, souris
        rendue : le geste est fini"""
        if self._geste:
            self._geste, self._dernier = False, None
            if self.glisser is not None:
                self.glisser('fin')

    def _rendre(self, _e=None):
        self.lacher(rendre=True)

    def _molette(self, e):
        r = self.taille(1 if e.delta > 0 else -1)
        if r:
            self.rayon_m = float(r)
            self._dessiner(e.x_root, e.y_root)

    def _bouge(self, e):
        self._dessiner(e.x_root, e.y_root)
        if self._avance_id is not None:                  # lecture d'avance quand la souris s'arrête 0,3 s
            try:
                self.root.after_cancel(self._avance_id)
            except Exception:
                pass
        self._avance_id = self.root.after(300, self.lire_avance, e.x_root, e.y_root)

    def lire_avance(self, xr, yr):
        """lit en fond le terrain sous la souris (sans rien poser) : le clic suivant n'attend plus le mod"""
        self._avance_id = None
        if not self.pris or self.cam is None or self._avance or os.environ.get('COMPAGNON_INVISIBLE'):
            return
        x, y, l, h = self.origine
        org, d = rayon(self.cam, xr - x, yr - y, l, h)
        self._avance = True

        def travail():
            try:
                r = toucher(org, d, self.morceaux)
                if r is not None:
                    self.dist = float(r[1])
            except Exception:
                pass
            finally:
                self._avance = False
        import threading
        threading.Thread(target=travail, daemon=True).start()

    def rafraichir_camera(self):
        """caméra relue (vue de dessus changée pendant la visée)"""
        if self.pris and self.pid and not os.environ.get('COMPAGNON_INVISIBLE'):
            try:
                self.cam = lire_camera(self.pid)
            except Exception as e:
                self.journal(f'souris terrain : caméra ({e!r})')

    def noter_distance(self, dist):
        """distance du dernier point touché : le rond prend la bonne taille"""
        if dist:
            self.dist = float(dist)

    def _focus_surface(self):
        try:
            u32.SetForegroundWindow(self.hwnd())
            self.win.focus_force()
        except Exception:
            pass

    def _dessiner(self, xr, yr):
        if not self.pris or self.cam is None:
            return
        r = rayon_ecran(self.rayon_m, self.dist, self.cam, self.origine[3] or 1)
        n = 2 * r + 1
        a = self.anneau
        a.geometry(f'{n}x{n}+{xr - r}+{yr - r}')
        if r != self.r_px:
            self.r_px = r
            try:
                u32.SetWindowRgn(self._racine(a), region_anneau(r), True)
            except Exception as e:
                self.journal(f'souris terrain : rond ({e!r})')
        if a.state() == 'withdrawn':
            a.deiconify()
            self._sans_activation(a)
        a.lift()

    def _sans_activation(self, w):
        """le rond ne prend jamais le focus ni de place dans la barre des tâches, et les clics le traversent
        (fenêtre en couches opaque : alpha 255, pas de couleur clé)"""
        try:
            h = self._racine(w)
            u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_TOOLWINDOW
                               | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT)
            u32.SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA)
        except Exception as e:
            self.journal(f'souris terrain : rond ({e!r})')
