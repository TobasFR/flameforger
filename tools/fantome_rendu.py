"""FANTÔME TEXTURÉ (21/11 : « un fantôme avec les vraies textures du jeu ») : fenêtre OpenGL transparente
(pyglet 2.1, copié dans tools/lib, style « overlay » : clics traversants, transparence par pixel via DWM), posée sur
le jeu, qui dessine la copie préparée par le compagnon avec les VRAIES textures des blocs (modeles3d.textures_bloc :
côté / dessus / dessous, projection triplanaire comme l'aperçu web) sur les surfaces lisses 0,5 m (surface.maillage),
en semi-transparence. Caméra : celle trouvée par le fantôme Tk (memoire_jeu.CAMERA, lecture SEULE).
Lancé et arrêté par tools/fantome.py (aide, traits, raccourcis). Une seule instance (fantome_rendu_pid.txt).

Repère : m = voxel / 2 ; copie : surface du plan tournée (vue3d._rot_f = transform.Transform) + coin min t.D / 2.
Caméra : vue = lignes droite / haut / regard (sans translation : positions relatives à la caméra, précision float) ;
projection P00 / P11 du jeu, profondeur 0,1–3000 m.

py tools/fantome_rendu.py [--png sortie.png [--cam fichier.json]]   (--png : une image hors écran, pour les tests)"""
import ctypes
import io
import json
import os
import sys
import time
from ctypes import wintypes

import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.join(ICI, 'lib'))
import pyglet  # noqa: E402

pyglet.options['shadow_window'] = False
pyglet.options['vsync'] = False
from pyglet import gl  # noqa: E402
from pyglet.graphics.shader import Shader, ShaderProgram  # noqa: E402

import memoire_jeu as mj  # noqa: E402

RACINE = os.path.dirname(ICI)
TRAVAIL = os.environ.get('FANTOME_TRAVAIL') or os.path.join(RACINE, 'compagnon')
OPACITE = 0.6
ERREURS_GL_MAX = 30                     # 02/12 : erreurs OpenGL d'affilée -> contexte perdu, arrêt (code 3)

VS = """#version 330 core
in vec3 position;
in vec3 normal;
in float ao;
uniform mat4 vp;
uniform vec3 origine;        // coin de la copie - caméra (m)
uniform vec3 coin;           // coin de la copie (m, monde) : coordonnées de texture continues
out vec3 v_monde;
out vec3 v_nor;
out float v_ao;
void main() {
    vec3 p = position + origine;
    v_monde = position + coin;
    v_nor = normal;
    v_ao = ao;
    gl_Position = vp * vec4(p, 1.0);
}
"""
FS = """#version 330 core
in vec3 v_monde;
in vec3 v_nor;
in float v_ao;
uniform sampler2D t_cote;
uniform sampler2D t_dessus;
uniform sampler2D t_dessous;
uniform vec3 tuile;          // m couverts par une texture : côté, dessus, dessous
uniform float opacite;
uniform vec3 teinte;
out vec4 couleur;
void main() {
    vec3 n = normalize(v_nor);
    vec3 w = pow(abs(n), vec3(4.0));
    w /= (w.x + w.y + w.z + 1e-5);
    vec3 cx = texture(t_cote, v_monde.zy / tuile.x * vec2(1.0, -1.0)).rgb;
    vec3 cz = texture(t_cote, v_monde.xy / tuile.x * vec2(1.0, -1.0)).rgb;
    vec3 cy = n.y >= 0.0 ? texture(t_dessus, v_monde.xz / tuile.y).rgb : texture(t_dessous, v_monde.xz / tuile.z).rgb;
    vec3 c = cx * w.x + cy * w.y + cz * w.z;
    float l = 0.55 + 0.55 * max(dot(n, normalize(vec3(0.35, 0.85, 0.25))), 0.0);
    c = c * l * mix(0.6, 1.0, v_ao) * teinte;
    couleur = vec4(c * opacite, opacite);      // prémultiplié (composition DWM)
}
"""
# objets du plan (21/11) : vrais modèles du jeu (modeles3d.maillage_web), texture couleur + UV, déjà placés
VS_OBJ = """#version 330 core
in vec3 position;
in vec3 normal;
in vec2 uv;
uniform mat4 vp;
uniform vec3 origine;
out vec3 v_nor;
out vec2 v_uv;
void main() {
    v_nor = normal;
    v_uv = uv;
    gl_Position = vp * vec4(position + origine, 1.0);
}
"""
FS_OBJ = """#version 330 core
in vec3 v_nor;
in vec2 v_uv;
uniform sampler2D t_couleur;
uniform vec2 echelle;
uniform float opacite;
uniform vec3 teinte;
out vec4 couleur;
void main() {
    vec4 t = texture(t_couleur, v_uv * echelle);
    if (t.a < 0.4) discard;
    vec3 n = normalize(v_nor);
    float l = 0.6 + 0.5 * abs(dot(n, normalize(vec3(0.35, 0.85, 0.25))));
    couleur = vec4(t.rgb * l * teinte * opacite, opacite);
}
"""


VS_ROUGE = """#version 330 core
in vec3 position;
uniform mat4 vp;
uniform vec3 origine;
void main() { gl_Position = vp * vec4(position + origine, 1.0); }
"""
FS_ROUGE = """#version 330 core
uniform float opacite;
out vec4 couleur;
void main() { couleur = vec4(vec3(1.0, 0.12, 0.12) * opacite, opacite); }
"""


def colonnes_rouges(cols, y, coin):
    """triangles des colonnes écrasées (voxels x, z pairs ; hauteur y = [bas, haut[ voxels), relatives à coin (m)"""
    if not cols:
        return np.zeros((0, 3), dtype=np.float32)
    c = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]],
                 dtype=np.float32)
    faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 3, 7, 4)]
    tri = np.array([[f[0], f[1], f[2], f[0], f[2], f[3]] for f in faces]).ravel()
    unite = c[tri]                                      # 36 sommets d'un cube unité
    h = (y[1] - y[0]) / 2
    q = np.array(cols, dtype=np.float32) / 2            # coin de chaque colonne (m)
    base = np.stack([q[:, 0], np.full(len(q), y[0] / 2, dtype=np.float32), q[:, 1]], 1)
    taille = np.array([1.0, h, 1.0], dtype=np.float32)
    P = base[:, None, :] + unite[None, :, :] * taille - np.asarray(coin, dtype=np.float32)
    return P.reshape(-1, 3).astype(np.float32)


def _rotation(q):
    """matrice 3×3 d'un quaternion (x, y, z, w) — repère du jeu, sans miroir (la page three.js, elle, inverse z)"""
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def objets_plan(pl, k):
    """{matériau: (positions (n, 3) m, normales, uv)} : objets du plan tourné de k, origine = coin min (m),
    triangles déjà dépliés. Même repère que maillage_plan (vue3d.cubes)."""
    import base64
    import math
    import modeles3d
    import vue3d
    _c, ents, _s = vue3d.cubes(pl, k)
    geo = {}
    acc = {}
    for x, y, z, info in ents:
        t = info['tpl']
        if t not in geo:
            m = modeles3d.maillage_web(t)
            parts = []
            if m:
                mn, ext, ps = m[:3]
                for p in ps:
                    pos_b, nor_b, uv_b, um, ue, ix_b, big, mat = p[:8]
                    q = np.frombuffer(base64.b64decode(pos_b), dtype='<u2').reshape(-1, 3).astype(np.float32)
                    P = np.array(mn, dtype=np.float32) + q / 65535 * np.array(ext, dtype=np.float32)
                    N = np.frombuffer(base64.b64decode(nor_b), dtype=np.int8).reshape(-1, 3).astype(np.float32) / 127
                    uu = np.frombuffer(base64.b64decode(uv_b), dtype='<u2').reshape(-1, 2).astype(np.float32)
                    UV = np.array(um, dtype=np.float32) + uu / 65535 * np.array(ue, dtype=np.float32)
                    UV[:, 1] = 1 - UV[:, 1]
                    ix = np.frombuffer(base64.b64decode(ix_b), dtype='<u4' if big else '<u2').astype(np.int64)
                    parts.append((P[ix], N[ix], UV[ix], mat))
            geo[t] = parts
        if not geo[t]:
            continue
        q = vue3d._quat_vue(info)
        if q is None:
            h = math.radians(info.get('yaw', 0)) / 2
            q = (0.0, math.sin(h), 0.0, math.cos(h))
        R = _rotation(q).astype(np.float32)
        o = np.array([x, y, z], dtype=np.float32)
        for P, N, UV, mat in geo[t]:
            L = acc.setdefault(mat, ([], [], []))
            L[0].append(P @ R.T + o)
            L[1].append(N @ R.T)
            L[2].append(UV)
    return {m: tuple(np.concatenate(c).astype(np.float32) for c in L) for m, L in acc.items()}


_TEX_OBJ = {}


def texture_objet(mat):
    """(texture pyglet, échelle uv) d'un matériau d'objet ; None si pas de texture"""
    if mat in _TEX_OBJ:
        return _TEX_OBJ[mat]
    import modeles3d
    r = None
    try:
        png = modeles3d.texture(mat, modeles3d.SLOT_ALBEDO) if mat else None
        if png:
            t = pyglet.image.load('t.png', file=io.BytesIO(png)).get_texture()
            gl.glBindTexture(t.target, t.id)
            gl.glTexParameteri(t.target, gl.GL_TEXTURE_WRAP_S, gl.GL_REPEAT)
            gl.glTexParameteri(t.target, gl.GL_TEXTURE_WRAP_T, gl.GL_REPEAT)
            gl.glTexParameteri(t.target, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
            gl.glGenerateMipmap(t.target)
            e = modeles3d.echelle_uv(mat) or (1.0, 1.0)
            r = (t, (float(e[0]), float(e[1])))
    except Exception:
        r = None
    _TEX_OBJ[mat] = r
    return r


# ------------------------------------------------------------------ géométrie et textures
def date_plan(d):
    """date du fichier du plan demandé : un plan régénéré sous le même nom est relu (cadre et texture)"""
    try:
        return os.path.getmtime(d.get('chemin') or os.path.join(TRAVAIL, 'plans', d['plan_file']))
    except (OSError, KeyError, TypeError):
        return None


def maillage_plan(pl, k):
    """{guid: (positions (n, 3) m, normales, occlusion)} : surfaces du plan tourné de k, origine = coin min (m)"""
    import modeles3d
    import surface
    import vue3d
    M, Dn, guids = vue3d._plan_vox(pl)
    ids = {i: modeles3d.id_materiau_voxel(g) for i, g in enumerate(guids) if g}
    sx, _sy, sz = (s / 2 for s in pl['size'])
    out = {}
    for (mi, _typ, _lay), (pos, nor, ao, _edge, _alpha) in surface.maillage(M, Dn, ids).items():
        g = guids[mi]
        if not g:
            continue
        x, z, _, _ = vue3d._rot_f(pos[:, 0] / 2, pos[:, 2] / 2, sx, sz, k)
        nx, nz, _, _ = vue3d._rot_f(nor[:, 0], nor[:, 2], 0, 0, k)
        P = np.stack([x, pos[:, 1] / 2, z], 1).astype(np.float32)
        N = np.stack([nx, nor[:, 1], nz], 1).astype(np.float32)
        L = out.setdefault(g, ([], [], []))
        L[0].append(P)
        L[1].append(N)
        L[2].append(np.asarray(ao, dtype=np.float32))
    return {g: tuple(np.concatenate(c) for c in L) for g, L in out.items()}


def lot(prog, **attrs):
    """27/11 (demande : « F7 sur une grosse construction, ça peut un peu bugger ») : vertex_list remplie par COPIE
    MÉMOIRE (ctypes.memmove) au lieu de `buffer.data[a:b] = tableau numpy`, que pyglet recopie valeur par valeur
    (marche_arc : 350 ms par rotation, toute l'image bloquée). attrs : nom -> tableau numpy (n, c) ou (n,)"""
    arr = {k: np.ascontiguousarray(a, dtype=np.float32).reshape(len(a), -1) for k, a in attrs.items()}
    n = len(next(iter(arr.values())))
    try:
        vl = prog.vertex_list(n, gl.GL_TRIANGLES, **{k: 'f' for k in arr})
    except Exception:
        return prog.vertex_list(n, gl.GL_TRIANGLES, **{k: ('f', a.ravel()) for k, a in arr.items()})
    for k, a in arr.items():
        buf = vl.domain.attrib_name_buffers[k]
        if ctypes.sizeof(buf.data._type_) != 4 or buf.count != a.shape[1]:
            vl.set_attribute_data(k, a.ravel())           # format inattendu : ancienne copie (lente mais sûre)
            continue
        ctypes.memmove(ctypes.addressof(buf.data) + 4 * buf.count * vl.start, a.ctypes.data, a.nbytes)
        buf.invalidate_region(vl.start, n)
    return vl


_TEX = {}


def texture(g):
    """(côté, dessus, dessous) pyglet + tuile (m) ; gris si le matériau est inconnu"""
    if g in _TEX:
        return _TEX[g]
    import modeles3d
    r = None
    try:
        r = modeles3d.textures_bloc(g)
    except Exception:
        pass
    if r:
        ims = [pyglet.image.load('t.jpg', file=io.BytesIO(b)) for b in r['alb'][:3]]
        tuile = tuple(float(t) for t in r['tile'][:3])
    else:
        ims = [pyglet.image.SolidColorImagePattern((150, 150, 150, 255)).create_image(4, 4)] * 3
        tuile = (1.0, 1.0, 1.0)
    tx = []
    for im in ims:
        t = im.get_texture()
        gl.glBindTexture(t.target, t.id)
        gl.glTexParameteri(t.target, gl.GL_TEXTURE_WRAP_S, gl.GL_REPEAT)
        gl.glTexParameteri(t.target, gl.GL_TEXTURE_WRAP_T, gl.GL_REPEAT)
        gl.glTexParameteri(t.target, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
        gl.glGenerateMipmap(t.target)
        tx.append(t)
    _TEX[g] = (tx, tuile)
    return _TEX[g]


def matrice(cam, l, h, proche=0.1, loin=3000.0):
    """projection × vue (sans translation), en colonnes pour OpenGL"""
    V = np.eye(4)
    V[0, :3], V[1, :3], V[2, :3] = cam['droite'], cam['haut'], cam['regard']
    P = np.zeros((4, 4))
    P[0, 0], P[1, 1] = cam['p00'], cam['p11']
    P[2, 2], P[2, 3] = (loin + proche) / (loin - proche), -2 * loin * proche / (loin - proche)
    P[3, 2] = 1.0
    return tuple(float(v) for v in (P @ V).T.ravel())


# ------------------------------------------------------------------ fenêtre
u32 = ctypes.windll.user32
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_uint]
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.GetForegroundWindow.restype = wintypes.HWND
u32.SetForegroundWindow.argtypes = [wintypes.HWND]


def vivant(pid):
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wintypes.DWORD()
    ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return bool(ok) and code.value == 259             # STILL_ACTIVE


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', ctypes.c_long), ('biHeight', ctypes.c_long),
                ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', ctypes.c_long), ('biYPelsPerMeter', ctypes.c_long),
                ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte), ('SourceConstantAlpha', ctypes.c_ubyte),
                ('AlphaFormat', ctypes.c_ubyte)]


class Calque:
    """fenêtre Windows superposée (WS_EX_LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE), image BGRA
    prémultipliée posée par UpdateLayeredWindow : transparence par pixel sur tous les pilotes, clics traversants"""

    def __init__(self):
        g32 = ctypes.windll.gdi32
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                        wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        self.hwnd = u32.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, 'Static', 'fantôme',
                                        0x80000000, 0, 0, 16, 16, None, None, None, None)
        g32.CreateCompatibleDC.restype = wintypes.HDC
        g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g32.CreateDIBSection.restype = wintypes.HBITMAP
        g32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                         wintypes.HANDLE, wintypes.DWORD]
        g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g32.SelectObject.restype = wintypes.HGDIOBJ
        g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        u32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                            ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                            wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.g32 = g32
        self.dc = g32.CreateCompatibleDC(None)
        self.bmp, self.bits, self.taille = None, None, None
        self.montre = False

    def _dib(self, l, h):
        if self.taille == (l, h):
            return
        if self.bmp:
            self.g32.DeleteObject(self.bmp)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), l, h, 1, 32, 0, 0, 0, 0, 0, 0)   # h > 0 : bas en haut
        bits = ctypes.c_void_p()
        self.bmp = self.g32.CreateDIBSection(self.dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        self.g32.SelectObject(self.dc, self.bmp)
        self.bits, self.taille = bits, (l, h)

    def poser(self, buf, x, y, l, h):
        """buf : BGRA prémultiplié, lignes de bas en haut (comme glReadPixels)"""
        self._dib(l, h)
        ctypes.memmove(self.bits, buf, l * h * 4)
        bl = BLENDFUNCTION(0, 0, 255, 1)                  # AC_SRC_OVER, AC_SRC_ALPHA
        u32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(l, h)),
                                self.dc, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(bl), 2)   # ULW_ALPHA
        if not self.montre:
            u32.ShowWindow(self.hwnd, 4)                  # SW_SHOWNOACTIVATE
            self.montre = True
        u32.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)   # tout en haut

    def cacher(self):
        if self.montre:
            u32.ShowWindow(self.hwnd, 0)
            self.montre = False


class Rendu:
    def __init__(self, png=None, cam_fichier=None, parent=None):
        self.png, self.cam_fichier, self.parent = png, cam_fichier, parent
        # fenêtre pyglet CACHÉE : seulement le contexte OpenGL ; l'image passe par un FBO puis par le Calque
        self.w = pyglet.window.Window(64, 64, visible=False, caption='fantôme texturé')
        self.fbo = None
        self.calque = None if png else Calque()
        self.signature = None
        self.prog = ShaderProgram(Shader(VS, 'vertex'), Shader(FS, 'fragment'))
        self.prog_obj = ShaderProgram(Shader(VS_OBJ, 'vertex'), Shader(FS_OBJ, 'fragment'))
        self.prog_rouge = ShaderProgram(Shader(VS_ROUGE, 'vertex'), Shader(FS_ROUGE, 'fragment'))
        self.lot_rouge, self.cle_rouge = None, None     # colonnes de constructions écrasées
        self.lots = {}                                  # guid -> vertex_list
        self.lots_obj, self.obj_cle, self._obj_res = {}, None, None   # objets : préparés dans un fil à part
        self.cle = None                                 # (plan_file, rotation) du maillage chargé
        self.info, self.mtime = {}, None
        self.proc = self.adr = None
        self.pid_jeu = None
        self.visible = False
        self.fichier_pid = os.path.join(TRAVAIL, 'fantome_rendu_pid.txt')
        if not png:
            try:
                with open(self.fichier_pid, 'w') as fh:
                    fh.write(str(os.getpid()))
            except OSError:
                pass
        self.n = 0

    # ---------------------------------------------------------- données
    def lire(self):
        f = os.path.join(TRAVAIL, 'fantome.json')
        try:
            mt = os.path.getmtime(f)
            if mt != self.mtime:
                self.mtime = mt
                self.info = json.load(open(f, encoding='utf-8'))
        except (OSError, ValueError):
            return
        d = self.info
        cle = ((d.get('plan_file'), int(d.get('rotation') or 0) % 4, d.get('v'), d.get('chemin'), date_plan(d))
               if d.get('plan_file') else None)    # 'v', 'chemin' : copie d'un cadre (plan provisoire)
        if cle != self.cle:
            self.cle = cle
            for vl in self.lots.values():
                vl.delete()
            self.lots, self.coin_rel = {}, None
            # 24/11 (demande : fantôme du coffre resté après l'avoir posé) : les OBJETS de l'ancien plan aussi
            for vl in self.lots_obj.values():
                vl.delete()
            self.lots_obj, self.obj_cle = {}, None
            if cle:
                import plans
                try:
                    pl = plans.load(cle[3] or os.path.join(TRAVAIL, 'plans', cle[0]))
                except Exception:
                    self.cle = None                       # 24/11 : fichier en cours de réécriture -> on réessaiera
                    raise
                t = plans.transform_for(pl, (0, 0, 0), cle[1])
                self.coin_rel = np.array(t.D, dtype=float) / 2       # coin min de la copie - ancrage (m)
                # 25/11 (demande : « les fantômes ont du mal à tourner rapidement ») : les 4 rotations du plan sont
                # préparées d'avance dans un fil (maillages + objets) ; F7 n'a plus qu'à les envoyer à la carte
                cache = getattr(self, '_cache', None)
                if cache is None or cache.get('plan') != cle[::2] + cle[3:]:
                    cache = self._cache = {'plan': cle[::2] + cle[3:], 'maillage': {}, 'objets': {}}
                    if not self.png:
                        import threading

                        def davance(c_=cache, pl_=pl, k0=cle[1]):
                            for k_ in [(k0 + i) % 4 for i in range(4)]:
                                try:
                                    if k_ not in c_['maillage']:
                                        c_['maillage'][k_] = maillage_plan(pl_, k_)
                                    if k_ not in c_['objets']:
                                        c_['objets'][k_] = objets_plan(pl_, k_)
                                except Exception:
                                    return
                        threading.Thread(target=davance, daemon=True).start()
                m_ = cache['maillage'].get(cle[1])
                if m_ is None:
                    m_ = cache['maillage'][cle[1]] = maillage_plan(pl, cle[1])
                for g, (P, N, A) in m_.items():
                    self.lots[g] = lot(self.prog, position=P, normal=N, ao=A)     # 27/11 : copie mémoire
                self.pl = pl
        # objets (case « Objets » de l'appli) : géométrie calculée à part (modèles, rotations), lots créés ici
        if cle and d.get('objets', True) and self.obj_cle != cle:
            self.obj_cle = cle
            pl_, k_ = self.pl, cle[1]

            def preparer():
                try:
                    c_ = getattr(self, '_cache', None) or {}
                    o_ = (c_.get('objets') or {}).get(k_) if c_.get('plan') == cle[::2] + cle[3:] else None
                    res = (cle, o_ if o_ is not None else objets_plan(pl_, k_))
                    if res[0] == self.obj_cle:            # 24/11 : un ancien calcul n'écrase plus le récent
                        self._obj_res = res
                except Exception as ex:
                    print('objets :', ex)
                    try:                                  # 24/11 : gardé pour comprendre un fantôme sans objets
                        import traceback
                        with open(os.path.join(TRAVAIL, 'fantome_rendu_erreurs.txt'), 'a', encoding='utf-8') as fh:
                            fh.write(time.strftime('%d/%m %H:%M:%S ') + traceback.format_exc() + '\n')
                    except OSError:
                        pass
            c0_ = getattr(self, '_cache', None) or {}
            if self.png or (c0_.get('plan') == cle[::2] + cle[3:] and k_ in (c0_.get('objets') or {})):
                preparer()       # 27/11 : rotation déjà préparée -> objets tout de suite (plus d'image sans objets)
            else:
                import threading
                threading.Thread(target=preparer, daemon=True).start()
        r = self._obj_res
        if r is not None:
            self._obj_res = None
            for vl in self.lots_obj.values():
                vl.delete()
            self.lots_obj = {}
            if r[0] != self.cle:
                self.obj_cle = None                       # 24/11 : résultat périmé -> on recalcule pour le plan actuel
            else:
                for m, (P, N, UV) in r[1].items():
                    self.lots_obj[m] = lot(self.prog_obj, position=P, normal=N, uv=UV)   # 27/11 : copie mémoire

    def apercu(self):
        """position suivie de l'aperçu de construction (écrite par le fantôme Tk) ou None"""
        f = os.path.join(TRAVAIL, 'fantome_apercu.json')
        try:
            mt = os.path.getmtime(f)
            if mt != getattr(self, '_ap_mt', None):
                self._ap_mt = mt
                j = json.load(open(f))
                # 27/11 : coffre pris = position exacte (ancrage en voxels flottants), sinon la case
                self._ap, self._ap_hz = j.get('dest_fin') or j.get('dest'), bool(j.get('hors_zone'))
        except (OSError, ValueError):
            self._ap = None
        return getattr(self, '_ap', None)

    def camera(self):
        if self.cam_fichier:
            c = json.load(open(self.cam_fichier, encoding='utf-8'))
            return {k: (np.array(v) if isinstance(v, list) else v) for k, v in c.items()}
        try:
            if self.proc is None:
                self.pid_jeu = mj.trouver_pid()
                if not self.pid_jeu:
                    return None
                self.proc = mj.Processus(self.pid_jeu)
            if self.adr is None:
                d = json.load(open(mj.CAMERA, encoding='utf-8'))          # trouvée par le fantôme Tk
                if d.get('pid') != self.pid_jeu:
                    return None
                self.adr = int(d['adr'], 16)
            c = mj.lire_camera(self.proc, self.adr)
            if c is None:
                self.adr = None
            return c
        except (OSError, ValueError, KeyError):
            return None

    # ---------------------------------------------------------- image
    def dessiner(self, cam, l, h):
        gl.glViewport(0, 0, l, h)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        d = self.info
        ap = self.apercu() if d.get('suivre_apercu') else None
        # 24/11 (demande : copie d'un cadre = un coffre seul, rien de dessiné) : objets seuls aussi
        if cam is None or not (self.lots or (d.get('objets', True) and self.lots_obj)) or not (d.get('dest') or ap):
            return
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_ONE, gl.GL_ONE_MINUS_SRC_ALPHA)
        coin = np.array(ap or d['dest'], dtype=float) / 2 + self.coin_rel      # aperçu suivi : sa position
        self.prog.use()
        self.prog['vp'] = matrice(cam, l, h)
        self.prog['origine'] = tuple(float(v) for v in coin - cam['pos'])
        self.prog['coin'] = tuple(float(v) for v in coin)
        self.prog['opacite'] = float(d.get('opacite') or OPACITE)     # jauge de l'appli
        rouge = getattr(self, '_ap_hz', False) if ap else d.get('etat') == 'erreur'   # aperçu : contrôle local
        self.prog['teinte'] = (1.0, 0.45, 0.45) if rouge else (1.0, 1.0, 1.0)
        self.prog['t_cote'], self.prog['t_dessus'], self.prog['t_dessous'] = 0, 1, 2
        for g, vl in self.lots.items():
            tx, tuile = texture(g)
            for i, t in enumerate(tx):
                gl.glActiveTexture(gl.GL_TEXTURE0 + i)
                gl.glBindTexture(t.target, t.id)
            self.prog['tuile'] = tuile
            vl.draw(gl.GL_TRIANGLES)
        self.prog.stop()
        cle_r = (json.dumps(d.get('ecrase')), json.dumps(d.get('ecrase_y')), tuple(coin))
        if cle_r != self.cle_rouge:
            self.cle_rouge = cle_r
            if self.lot_rouge is not None:
                self.lot_rouge.delete()
                self.lot_rouge = None
            P = colonnes_rouges(d.get('ecrase') or [], d.get('ecrase_y') or [0, 0], coin)
            if len(P):
                self.lot_rouge = lot(self.prog_rouge, position=np.asarray(P, dtype=np.float32).reshape(-1, 3))
        if self.lot_rouge is not None and not ap:         # par-dessus (sans profondeur) : toujours visibles
            gl.glDisable(gl.GL_DEPTH_TEST)
            pr = self.prog_rouge
            pr.use()
            pr['vp'] = matrice(cam, l, h)
            pr['origine'] = tuple(float(v) for v in coin - cam['pos'])
            pr['opacite'] = 0.45
            self.lot_rouge.draw(gl.GL_TRIANGLES)
            pr.stop()
            gl.glEnable(gl.GL_DEPTH_TEST)
        if d.get('objets', True) and self.lots_obj:
            po = self.prog_obj
            po.use()
            po['vp'] = matrice(cam, l, h)
            po['origine'] = tuple(float(v) for v in coin - cam['pos'])
            po['opacite'] = float(d.get('opacite') or OPACITE)
            po['teinte'] = (1.0, 0.45, 0.45) if rouge else (1.0, 1.0, 1.0)
            po['t_couleur'] = 0
            gl.glActiveTexture(gl.GL_TEXTURE0)
            for m, vl in self.lots_obj.items():
                tx = texture_objet(m)
                if tx is None:
                    continue
                gl.glBindTexture(tx[0].target, tx[0].id)
                po['echelle'] = tx[1]
                vl.draw(gl.GL_TRIANGLES)
            po.stop()
        gl.glDisable(gl.GL_DEPTH_TEST)

    def image(self, _dt=0):
        """24/11 : une erreur ne doit plus ARRÊTER le rendu (pyglet sort à la 1re exception : plus de texture
        jusqu'au redémarrage) -> notée dans fantome_rendu_erreurs.txt, l'image suivante réessaie"""
        try:
            self._image()
            self._n_gl = 0
        except Exception as ex:
            # 02/12 (pilote AMD qui décroche) : contexte OpenGL perdu = que des erreurs OpenGL -> arrêt ANORMAL
            # (code 3), compté par le fantôme (fantome.lancer_rendu : au 2e, contours seulement)
            if isinstance(ex, gl.lib.GLException):
                self._n_gl = getattr(self, '_n_gl', 0) + 1
                if self._n_gl >= ERREURS_GL_MAX:
                    self._erreur(toujours=True)
                    os._exit(3)
            self._erreur()

    def _erreur(self, toujours=False):
        """erreur notée dans fantome_rendu_erreurs.txt (les 20 premières, et la dernière avant un arrêt)"""
        self.signature = None
        n = getattr(self, '_n_err', 0) + 1
        self._n_err = n
        if n <= 20 or toujours:
            try:
                import traceback
                with open(os.path.join(TRAVAIL, 'fantome_rendu_erreurs.txt'), 'a', encoding='utf-8') as fh:
                    fh.write(time.strftime('%d/%m %H:%M:%S ') + traceback.format_exc() + '\n')
            except OSError:
                pass

    def _image(self):
        self.n += 1
        if self.n % 15 == 0 and not self.png:
            try:                                        # un rendu plus récent a démarré : celui-ci s'arrête
                if int(open(self.fichier_pid).read().strip()) != os.getpid():
                    pyglet.app.exit()
                    return
            except (OSError, ValueError):
                pass
            if self.parent and not vivant(self.parent):  # fantôme (Tk) fermé ou tué : on s'arrête aussi
                pyglet.app.exit()
                return
        self.lire()                                     # 25/11 : à chaque image (avant : 1 sur 5)
        import fantome
        if self.pid_jeu and (not getattr(self, '_jeu', None) or self.n % 90 == 0 or not u32.IsWindow(self._jeu)):
            self._jeu = fantome.fenetre_du_jeu(self.pid_jeu)    # gardée (EnumWindows à chaque image : coûteux)
        jeu = getattr(self, '_jeu', None) if self.pid_jeu else None
        if self.proc is None:
            self.camera()
            return
        if jeu and u32.GetForegroundWindow() in (self.calque.hwnd, getattr(self.w, '_hwnd', None)):   # 25/11 : jamais le 1er plan
            u32.SetForegroundWindow(jeu)
        devant = bool(jeu and u32.GetForegroundWindow() in (jeu, self.calque.hwnd))
        voir = devant and (bool(self.info.get('dest')) and self.info.get('etat') in ('pret', 'erreur')
                           or bool(self.info.get('suivre_apercu') and self.apercu())) \
            and not os.environ.get('COMPAGNON_INVISIBLE') and self.a_dessiner()
        if not voir:
            self.calque.cacher()
            self.signature = None
            return
        x, y, l, h = fantome.rect_client(jeu)
        cam = self.camera()
        if cam is None:
            return
        # on ne redessine que si quelque chose a bougé (caméra, état, objets prêts, taille)
        sig = (x, y, l, h, tuple(np.round(cam['pos'], 3)), tuple(np.round(cam['regard'], 4)),
               tuple(np.round(cam['haut'], 4)), round(cam['p11'], 4), json.dumps(self.info, sort_keys=True),
               len(self.lots_obj), str(self.apercu()))
        if sig == self.signature:
            return
        self.signature = sig
        t0 = time.perf_counter()
        r = self.rectangle(cam, l, h)
        if r is None:                                     # plan hors de l'écran
            self.calque.cacher()
            return
        rx, ry, rl, rh = r
        self.calque.poser(self.rendre(cam, l, h, 'BGRA', (rx, h - ry - rh, rl, rh)), x + rx, y + ry, rl, rh)
        self._stats(time.perf_counter() - t0)

    def a_dessiner(self):
        """24/11 (demande : coffre pris avec Maj + X « pas de texture ») : il y a quelque chose à dessiner — des blocs,
        OU des objets seuls (coffre pris, copie d'un coffre seul) ; avant, sans blocs, rien n'était affiché"""
        return bool(self.lots) or bool(self.info.get('objets', True) and self.lots_obj)

    def _stats(self, duree):
        """images par seconde du rendu texturé -> fantome_rendu_stats.json (affiché dans l'aide du fantôme)"""
        st = getattr(self, '_st', None) or {'n': 0, 't': time.time(), 'ms': 0.0}
        st['n'] += 1
        st['ms'] = 0.8 * st['ms'] + 0.2 * duree * 1000
        if time.time() - st['t'] > 1:
            try:
                json.dump({'ips': st['n'] / (time.time() - st['t']), 'ms': st['ms']},
                          open(os.path.join(TRAVAIL, 'fantome_rendu_stats.json'), 'w'))
            except OSError:
                pass
            st['n'], st['t'] = 0, time.time()
        self._st = st

    def rectangle(self, cam, l, h):
        """rectangle de l'écran (x, y depuis le haut, largeur, hauteur) couvert par la boîte du plan (+ marge) ;
        None s'il est hors de l'écran. Seul ce rectangle est lu et posé : beaucoup moins de pixels à copier."""
        d = self.info
        ap = self.apercu() if d.get('suivre_apercu') else None
        dest = ap or d.get('dest')
        if not dest or getattr(self, 'pl', None) is None:
            return None
        coin = np.array(dest, dtype=float) / 2 + self.coin_rel
        import plans
        t = plans.transform_for(self.pl, (0, 0, 0), self.cle[1])
        taille = np.array(t.size, dtype=float) / 2
        lo, hi = coin - [0, 3, 0], coin + taille + [0, 3, 0]     # objets sous / au-dessus de la base
        C = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) - cam['pos']
        X, Y, Z = C @ cam['droite'], C @ cam['haut'], C @ cam['regard']
        if (Z <= 0.1).all():
            return None
        if (Z <= 0.1).any():                              # boîte autour de la caméra : tout l'écran
            return 0, 0, l, h
        sx = l / 2 * (1 + cam['p00'] * X / Z)
        sy = h / 2 * (1 - cam['p11'] * Y / Z)
        x0, x1 = int(max(0, sx.min() - 8)), int(min(l, sx.max() + 8))
        y0, y1 = int(max(0, sy.min() - 8)), int(min(h, sy.max() + 8))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return None
        return x0, y0, x1 - x0, y1 - y0

    def _fbo(self, l, h):
        """FBO couleur + profondeur à la taille de la zone du jeu (refait si la taille change)"""
        if self.fbo and self.fbo[0] == (l, h):
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo[1])
            return
        if self.fbo:
            gl.glDeleteFramebuffers(1, ctypes.byref(gl.GLuint(self.fbo[1])))
            gl.glDeleteRenderbuffers(2, self.fbo[2])
        fbo = gl.GLuint()
        gl.glGenFramebuffers(1, fbo)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, fbo)
        rb = (gl.GLuint * 2)()
        gl.glGenRenderbuffers(2, rb)
        gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, rb[0])
        gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, gl.GL_RGBA8, l, h)
        gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_RENDERBUFFER, rb[0])
        gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, rb[1])
        gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, gl.GL_DEPTH_COMPONENT24, l, h)
        gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_RENDERBUFFER, rb[1])
        self.fbo = ((l, h), fbo.value, rb)
        self.buf = (gl.GLubyte * (l * h * 4))()

    def rendre(self, cam, l, h, ordre='RGBA', zone=None):
        """dessine dans le FBO et renvoie les pixels (prémultipliés, lignes de bas en haut) ; zone : (x, y depuis le
        BAS, largeur, hauteur) = seul rectangle lu"""
        self.w.switch_to()
        self._fbo(l, h)
        zx, zy, zl, zh = zone or (0, 0, l, h)
        # 02/12 (pilote AMD chez l'ami) : la carte n'efface / ne dessine QUE le rectangle lu (avant : tout l'écran)
        gl.glEnable(gl.GL_SCISSOR_TEST)
        gl.glScissor(zx, zy, zl, zh)
        try:
            self.dessiner(cam, l, h)
        finally:
            gl.glDisable(gl.GL_SCISSOR_TEST)
        gl.glPixelStorei(gl.GL_PACK_ALIGNMENT, 4)
        gl.glReadPixels(zx, zy, zl, zh, gl.GL_BGRA if ordre == 'BGRA' else gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, self.buf)
        return self.buf

    def une_image(self, l=1280, h=720):
        """image hors écran (tests) -> PNG"""
        self.lire()
        buf = self.rendre(self.camera(), l, h)
        a = np.frombuffer(buf, dtype=np.uint8).reshape(h, l, 4)[::-1].astype(np.float32)
        fond = np.array([95, 120, 90], dtype=np.float32)              # fond « herbe » : l'image se lit mieux
        rgb = a[..., :3] + fond * (1 - a[..., 3:4] / 255)
        im = pyglet.image.ImageData(l, h, 'RGB', np.clip(rgb, 0, 255).astype(np.uint8)[::-1].tobytes())
        im.save(self.png)
        return int((a[..., 3] > 0).sum())


def main(argv):
    mj.priorite_basse()
    if '--png' in argv:
        cam = argv[argv.index('--cam') + 1] if '--cam' in argv else None
        r = Rendu(png=argv[argv.index('--png') + 1], cam_fichier=cam)
        print('pixels dessinés :', r.une_image())
        return
    r = Rendu(parent=int(argv[argv.index('--parent') + 1]) if '--parent' in argv else None)
    pyglet.clock.schedule_interval(r.image, 1 / 60)
    pyglet.app.run(interval=None)


if __name__ == '__main__':
    main(sys.argv[1:])
