"""Rendu « réaliste » de la vue 3D intégrée du compagnon (sans navigateur) : surfaces lisses texturées des blocs
(surface.py, textures du jeu) + vrais modèles des objets (modeles3d), dans la MÊME projection isométrique que
vue3d.RasterView (survol / clic des objets inchangés).

Méthode : échantillonnage de points sur les triangles (pas ≤ 0,7 pixel) + tampon de profondeur numpy, par paquets ;
couleur calculée seulement pour les points visibles (texture la plus proche, ombrage hémisphère + soleil, occlusion).

prep = preparer(cube_list, ents)          (indépendant de la vue ; mis en cache par la vue)
rgb = rendre(prep, view, size, k, vh, ox, oy, IW, IH, y_max, bg)   -> octets RGB (IW × IH × 3)
"""
import math

import numpy as np

import modeles3d
import surface
import vue3d

SOLEIL = np.array([0.35, 0.85, 0.55]) / np.linalg.norm([0.35, 0.85, 0.55])


def _qrot(q, v):
    """rotation de vecteurs v (n, 3) par le quaternion q = (x, y, z, w)"""
    x, y, z, w = q
    u = np.array([x, y, z])
    t = 2 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def _tex_vide():
    return np.full((1, 1, 4), 180, dtype=np.uint8)


def preparer(cube_list, ents, max_tri=2500):
    """triangles de la scène (repère des cubes, en m) : P (n, 3, 3), N (n, 3, 3), A (n, 3) occlusion,
    UV (n, 3, 2), mat (n,) index de texture, mode (n,) 0 = bloc triplanaire / 1 = objet UV, dimmed (n,)
    textures : liste de (côté, dessus, dessous, échelles) pour les blocs, (albedo,) pour les objets"""
    tris = {'P': [], 'N': [], 'A': [], 'UV': [], 'mat': [], 'mode': [], 'dim': [], 'lum': []}
    halos = []                                  # (centre (3,), taille m) des sources de lumière
    textures, tex_idx = [], {}
    # ---- blocs
    src = getattr(cube_list, 'vox', None)
    if src is not None:
        if isinstance(src[0], str) and src[0] == 'plan':
            _, plan, k = src
            M, Dn, guids = vue3d._plan_vox(plan)
            dim_from, size_u = None, tuple((s + 1) // 2 for s in plan['size'])
        else:
            M, Dn, guids, dim_from = src
            k, size_u = 0, None
        ids = {}
        for i, g in enumerate(guids):
            if g:
                ids[i] = modeles3d.id_materiau_voxel(g)
                if dim_from:
                    ids[i + dim_from] = ids[i]
        for (mi, typ, lay), (pos, nor, ao, edge, alpha) in surface.maillage(M, Dn, ids).items():
            if lay:                                 # transitions : non gérées ici (couche opaque seulement)
                continue
            a = bool(dim_from and mi >= dim_from)
            g = guids[mi - dim_from] if a else guids[mi]
            if not g:
                continue
            if g not in tex_idx:
                t = modeles3d.textures_bloc(g, 128, brut=True)
                tex_idx[g] = len(textures)
                if t:
                    al = [x if x is not None else None for x in t['alb']]
                    side = al[0] if al[0] is not None else (al[1] if al[1] is not None else _tex_vide())
                    textures.append((side, al[1] if al[1] is not None else side,
                                     al[2] if al[2] is not None else side, t['tile']))
                else:
                    textures.append((_tex_vide(), _tex_vide(), _tex_vide(), [2, 2, 2]))
            P = pos.reshape(-1, 3, 3) / 2.0
            Nn = nor.reshape(-1, 3, 3)
            if k:
                x, z, _, _ = vue3d._rot_f(P[..., 0], P[..., 2], size_u[0], size_u[2], k)
                P = np.stack([x, P[..., 1], z], -1)
                nx, nz, _, _ = vue3d._rot_f(Nn[..., 0], Nn[..., 2], 0, 0, k)
                Nn = np.stack([nx, Nn[..., 1], nz], -1)
            n = len(P)
            tris['P'].append(P)
            tris['N'].append(Nn)
            tris['A'].append(ao.reshape(-1, 3))
            tris['UV'].append(np.zeros((n, 3, 2)))
            tris['mat'].append(np.full(n, tex_idx[g]))
            tris['mode'].append(np.zeros(n, dtype=np.int8))
            tris['dim'].append(np.full(n, a))
            tris['lum'].append(np.zeros(n, dtype=np.int8))
    # ---- objets
    cache_m = {}
    for ex, ey, ez, info in ents:
        nom = modeles3d.modele_de(info['tpl'])
        subs = modeles3d.sous_modeles(info['tpl'])      # plante d'un pot de fleurs…
        if not nom and not subs:
            continue
        nom = (nom, subs)
        if nom not in cache_m:
            try:
                parts = modeles3d.parties_objet(nom[0], max_tri, subs)
                L = []
                for p in parts:
                    if not p['T']:
                        continue
                    key = ('o', p['mat'])
                    if key not in tex_idx:
                        tx = modeles3d.texture_rgb(p['mat']) if p['mat'] else None
                        tex_idx[key] = len(textures)
                        textures.append((tx if tx is not None else _tex_vide(),))
                    T = np.array(p['T'])
                    L.append((np.array(p['P'])[T], np.array(p['N'])[T], np.array(p['UV'])[T], tex_idx[key],
                              modeles3d.lumineux(p['mat'])))
                cache_m[nom] = L
            except Exception:
                cache_m[nom] = []
        q = vue3d._quat_vue(info)
        if q is None:
            h = math.radians(info.get('yaw', 0)) / 2
            q = (0.0, math.sin(h), 0.0, math.cos(h))
        lum_pts = [P.reshape(-1, 3) for P, _n, _u, _t, lu in cache_m[nom] if lu == 2]
        if lum_pts:
            Q = np.concatenate(lum_pts)
            lo, hi = Q.min(0), Q.max(0)
            c = _qrot(q, ((lo + hi) / 2)[None])[0] + np.array([ex, ey, ez])
            halos.append((c, float(min(2.2, 0.9 + (hi - lo).max() * 0.6))))
        for P, Nn, UV, ti, lu in cache_m[nom]:
            n = len(P)
            Pw = _qrot(q, P.reshape(-1, 3)).reshape(-1, 3, 3) + np.array([ex, ey, ez])
            Nw = _qrot(q, Nn.reshape(-1, 3)).reshape(-1, 3, 3)
            tris['P'].append(Pw)
            tris['N'].append(Nw)
            tris['A'].append(np.ones((n, 3)))
            tris['UV'].append(UV)
            tris['mat'].append(np.full(n, ti))
            tris['mode'].append(np.ones(n, dtype=np.int8))
            tris['dim'].append(np.zeros(n, dtype=bool))
            tris['lum'].append(np.full(n, lu, dtype=np.int8))
    if not tris['P']:
        return None
    out = {k_: np.concatenate(v) for k_, v in tris.items()}
    out['textures'] = textures
    out['halos'] = halos
    return out


_FACES = (((1, 0, 0), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
          ((-1, 0, 0), ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
          ((0, 1, 0), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
          ((0, -1, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
          ((0, 0, 1), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
          ((0, 0, -1), ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))))


def preparer_cubes(cube_list, ents, names=None):
    """comme preparer, mais SANS rendu réaliste : cubes de 1 m de la vue normale (faces visibles) AVEC la texture du
    jeu de leur matériau (allées, dalles… distinguables ; couleur unie si texture absente) et objets en boîtes
    (encombrement réel, couleur de catégorie)."""
    cols, textures, tex_g = {}, [], {}

    def idx(c):
        if c not in cols:
            cols[c] = len(textures)
            rgb = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
            uni = np.array([[rgb + [255]]], dtype=np.uint8)
            textures.append((uni, uni, uni, [1.0, 1.0, 1.0]))      # même forme qu'un bloc (côté, dessus, dessous)
        return cols[c]

    def idx_g(g, col):
        """texture du bloc de matériau g (comme preparer) ; sinon couleur unie"""
        if not g:
            return idx(col)
        if g not in tex_g:
            try:
                t = modeles3d.textures_bloc(g, 128, brut=True)
            except Exception:
                t = None
            if t:
                al = list(t['alb'])
                side = al[0] if al[0] is not None else (al[1] if al[1] is not None else None)
                if side is None:
                    tex_g[g] = idx(col)
                else:
                    tex_g[g] = len(textures)
                    textures.append((side, al[1] if al[1] is not None else side,
                                     al[2] if al[2] is not None else side, t['tile']))
            else:
                tex_g[g] = idx(col)
        return tex_g[g]
    # matériau de chaque cube : 5e champ des cubes d'une scène ; plan seul -> cubes(plan, k, with_mat=True)
    mat_de = {}
    src = getattr(cube_list, 'vox', None)
    if src is not None and isinstance(src[0], str) and src[0] == 'plan':
        try:
            for x, y, z, _c, g in vue3d.cubes(src[1], src[2], with_mat=True)[0]:
                mat_de[(x, y, z)] = g
        except Exception:
            pass
    occ = {(q[0], q[1], q[2]) for q in cube_list}
    P, Nn, M, D, MO = [], [], [], [], []
    for q in cube_list:
        x, y, z, col = q[0], q[1], q[2], q[3]
        att = bool(q[5]) if len(q) > 5 else False
        g = q[4] if len(q) > 4 and isinstance(q[4], str) else mat_de.get((x, y, z))
        mi = idx_g(g, col)
        for (nx, ny, nz), quad in _FACES:
            if (x + nx, y + ny, z + nz) in occ:
                continue
            a, b, c, d = [(x + u, y + v, z + w) for u, v, w in quad]
            for tri in ((a, b, c), (a, c, d)):
                P.append(tri)
                Nn.append(((nx, ny, nz),) * 3)
                M.append(mi)
                D.append(att)
                MO.append(0)
    for ex, ey, ez, info in ents:                       # objets : boîtes tournées comme l'objet
        mn, mx = (info.get('aabb') or vue3d._aabb(None))[:2]
        q = vue3d._quat_vue(info)
        if q is None:
            h = math.radians(info.get('yaw', 0)) / 2
            q = (0.0, math.sin(h), 0.0, math.cos(h))
        c_ = vue3d.entity_color(info, names)
        if ('o', c_) not in cols:
            cols[('o', c_)] = len(textures)
            rgb = [int(c_[i:i + 2], 16) for i in (1, 3, 5)]
            textures.append((np.array([[rgb + [255]]], dtype=np.uint8),))
        mi = cols[('o', c_)]
        for (nx, ny, nz), quad in _FACES:
            pts = np.array([[mn[0] + (mx[0] - mn[0]) * u, mn[1] + (mx[1] - mn[1]) * v, mn[2] + (mx[2] - mn[2]) * w]
                            for u, v, w in quad])
            pts = _qrot(q, pts) + np.array([ex, ey, ez])
            nw = _qrot(q, np.array([[nx, ny, nz]], dtype=float))[0]
            for i, j, k_ in ((0, 1, 2), (0, 2, 3)):
                P.append((pts[i], pts[j], pts[k_]))
                Nn.append((nw, nw, nw))
                M.append(mi)
                D.append(False)
                MO.append(1)
    if not P:
        return None
    n = len(P)
    return {'P': np.array(P, dtype=np.float64), 'N': np.array(Nn, dtype=np.float64), 'A': np.ones((n, 3)),
            'UV': np.zeros((n, 3, 2)), 'mat': np.array(M), 'mode': np.array(MO, dtype=np.int8),
            'dim': np.array(D, dtype=bool), 'lum': np.zeros(n, dtype=np.int8), 'textures': textures, 'halos': []}


def points(prep, pas=0.2):
    """nuage de points colorés pour le glisser de la vue libre : échantillons des triangles tous les ~pas m,
    couleur = moyenne de la texture × éclairage (calculée une fois). Rendu : rendre_points (très rapide)."""
    P, N, mat = prep['P'], prep['N'], prep['mat']
    moy = np.array([np.asarray(tx[1] if len(tx) > 1 else tx[0], dtype=np.float32)[..., :3].reshape(-1, 3).mean(0)
                    for tx in prep['textures']], dtype=np.float32)
    ar = np.linalg.norm(P - np.roll(P, 1, axis=1), axis=2).max(1)
    lev = np.clip(np.ceil(ar / pas).astype(int) - 1, 0, 12)     # 0 = un seul point (centre)
    Ps, Ns, Ts = [], [], []
    for L in np.unique(lev):
        t = np.nonzero(lev == L)[0]
        i, j = np.meshgrid(np.arange(L + 1), np.arange(L + 1), indexing='ij')
        m = (i + j) <= L
        u, v = (i[m] + 1 / 3) / (L + 1), (j[m] + 1 / 3) / (L + 1)     # à l'intérieur du triangle
        W = np.stack([1 - u - v, u, v], 1)                               # (s, 3)
        Ps.append(np.einsum('sk,tkc->tsc', W, P[t]).reshape(-1, 3))
        Ns.append(np.repeat(N[t].mean(1), len(u), 0))
        Ts.append(np.repeat(t, len(u)))
    Pp, Np, Tp = np.concatenate(Ps), np.concatenate(Ns), np.concatenate(Ts)
    Np /= np.linalg.norm(Np, axis=1, keepdims=True) + 1e-9
    lin = (moy[mat[Tp]] / 255.0) ** 2.2
    hemi = np.array([0.058, 0.09, 0.133]) + (1 - np.array([0.058, 0.09, 0.133])) * (0.5 + 0.5 * Np[:, 1:2])
    c = lin * (0.7 * hemi + 0.8 * np.clip(Np @ SOLEIL, 0, None)[:, None])
    lu = prep['lum'][Tp]
    c = c + lin * np.where(lu[:, None] == 2, np.array([1.0, 0.7, 0.36]) * 1.3, 0.35) * (lu[:, None] > 0)
    col = (np.clip(c, 0, 1) ** (1 / 2.2) * 255).astype(np.float32)
    return {'P': Pp.astype(np.float32), 'N': Np.astype(np.float32), 'col': col, 'dim': prep['dim'][Tp],
            'bloc': prep['mode'][Tp] == 0, 'pas': pas}


def rendre_points(pts, view, size, k, vh, ox, oy, IW, IH, y_max=None, bg=(31, 35, 42), cam=None, move=None):
    """image RGB (octets) du nuage de points (peintre : du plus loin au plus proche, taches carrées)"""
    P = pts['P']
    if move is not None and any(move):
        P = P.copy()
        P[~pts['dim']] += np.asarray(move, dtype=P.dtype)
    keep = np.ones(len(P), dtype=bool) if y_max is None else P[:, 1] < y_max
    nx, ny, nz, regard = _normales(pts['N'], view, cam)
    vue = regard if regard is not None else np.array([1.0, 2 * k / vh, 1.0])
    keep &= ~pts['bloc'] | (nx * vue[0] + ny * vue[1] + nz * vue[2] > -0.05)
    idx = np.nonzero(keep)[0]
    X, Y, D = projection(P[idx, 0], P[idx, 1], P[idx, 2], view, size, k, vh, ox, oy, cam)
    s = int(min(7, max(1, math.ceil(pts["pas"] * 2.9 * k))))              # taille des taches (pas de trous)
    ok = (X > -s) & (X < IW + s) & (Y > -s) & (Y < IH + s)
    idx, X, Y, D = idx[ok], X[ok], Y[ok], D[ok]
    o = np.argsort(D.astype(np.float32))
    idx, X, Y = idx[o], X[o], Y[o]
    bgp = np.uint32(bg[0] | (bg[1] << 8) | (bg[2] << 16))
    if 'col32' not in pts or pts.get('bg') != tuple(bg):                   # couleurs emballées (1 entier / pixel)
        c = pts['col'].copy()
        c[pts['dim']] = c[pts['dim']] * 0.62 + np.array(bg, dtype=np.float32) * 0.38
        c = c.astype(np.uint32)
        pts['col32'], pts['bg'] = c[:, 0] | (c[:, 1] << 8) | (c[:, 2] << 16), tuple(bg)
    col = pts['col32'][idx]
    img = np.full(IH * IW, bgp, dtype=np.uint32)
    dx, dy = np.meshgrid(np.arange(s, dtype=np.int32), np.arange(s, dtype=np.int32))
    xx = ((X - s / 2).astype(np.int32)[:, None] + dx.ravel()).ravel()      # chaque point répété s² fois, dans
    yy = ((Y - s / 2).astype(np.int32)[:, None] + dy.ravel()).ravel()      # l'ordre loin -> près (le dernier gagne)
    ok = (xx >= 0) & (xx < IW) & (yy >= 0) & (yy < IH)
    img[(yy * IW + xx)[ok]] = np.repeat(col, s * s)[ok]
    return img.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()


def projection(x, y, z, view, size, k, vh, ox, oy, cam=None):
    """(X, Y, profondeur) écran de points du repère de la scène (m). cam = None : projection de RasterView
    (X = 2k(x − z) + ox, Y = k(x + z) − vh·y + oy après view quarts de tour) ; cam = (lacet°, inclinaison°) : vue
    libre, lacet en plus des quarts de tour (sens horaire vu du dessus), inclinaison 30° = vue normale. Pour
    lacet multiple de 90° et inclinaison 30°, identique à la projection normale (passage sans saut)."""
    sx, sy, sz = size
    if cam is None:
        xr, zr, _, _ = vue3d._rot_f(x, z, sx, sz, view)
        return 2 * k * (xr - zr) + ox, k * (xr + zr) - vh * y + oy, (xr + zr) + y * (2 * k / vh)
    th = math.radians(90 * view + cam[0])
    e = math.radians(cam[1])
    c, s_ = math.cos(th), math.sin(th)
    ux = (x - sx / 2) * c + (z - sz / 2) * s_
    uz = -(x - sx / 2) * s_ + (z - sz / 2) * c
    a = ux - uz + (sx - sz) / 2 * math.cos(2 * th)
    b = ux + uz + (sx + sz) / 2
    fb, fy = math.sin(e) / 0.5, math.cos(e) / math.cos(math.radians(30))
    return 2 * k * a + ox, k * fb * b - vh * fy * y + oy, b * math.cos(e) / math.sqrt(2) + y * math.sin(e)


def _normales(N, view, cam):
    """normales tournées comme la vue + direction du regard (vers l'observateur) dans ce repère"""
    if cam is None:
        nx, nz, _, _ = vue3d._rot_f(N[..., 0], N[..., 2], 0, 0, view)
        return nx, N[..., 1], nz, None
    th = math.radians(90 * view + cam[0])
    c, s_ = math.cos(th), math.sin(th)
    e = math.radians(cam[1])
    return (N[..., 0] * c + N[..., 2] * s_, N[..., 1], -N[..., 0] * s_ + N[..., 2] * c,
            np.array([math.cos(e) / math.sqrt(2), math.sin(e), math.cos(e) / math.sqrt(2)]))


def rendre(prep, view, size, k, vh, ox, oy, IW, IH, y_max=None, bg=(31, 35, 42), cam=None, move=None, simple=False):
    """image RGB (octets) de la scène, projection de RasterView : X = 2k(x − z) + ox, Y = k(x + z) − vh·y + oy ;
    cam = (lacet°, inclinaison°) : vue libre (voir projection) ; move = (m) : copie (triangles non atténués)
    dessinée décalée (copie figée qu'on déplace)"""
    P, N, A = prep['P'], prep['N'], prep['A']
    if move is not None and any(move):
        P = P.copy()
        P[~prep['dim']] += np.asarray(move, dtype=P.dtype)
    sx, sy, sz = size
    y = P[..., 1]
    X, Y, D = projection(P[..., 0], y, P[..., 2], view, size, k, vh, ox, oy, cam)
    nx, ny, nz, regard = _normales(N, view, cam)
    keep = np.ones(len(P), dtype=bool)
    if y_max is not None:
        keep &= y.mean(1) < y_max
    # triangles visibles à l'écran ; faces arrière des blocs ôtées (normale opposée au regard)
    keep &= (X.max(1) >= 0) & (X.min(1) < IW) & (Y.max(1) >= 0) & (Y.min(1) < IH)
    vue = regard if regard is not None else np.array([1.0, 2 * k / vh, 1.0])
    nm = np.stack([nx.mean(1), ny.mean(1), nz.mean(1)], 1)
    keep &= (prep['mode'] == 1) | (nm @ vue > -0.05)
    idx = np.nonzero(keep)[0]
    # objets à texture découpée (feuilles…) : triangles dont la texture a des pixels transparents
    if 'alpha_tri' not in prep:
        texs_ = prep['textures']
        a_mat = np.array([len(tx) == 1 and getattr(tx[0], 'ndim', 0) == 3 and tx[0].shape[2] == 4
                          and int(tx[0][..., 3].min()) < 128 for tx in texs_] or [False], dtype=bool)
        prep['alpha_tri'] = (prep['mode'] == 1) & a_mat[prep['mat']] if len(prep['mat']) else np.zeros(0, bool)
    alpha_tri = prep['alpha_tri']
    zbuf = np.full(IW * IH, -np.inf, dtype=np.float32)
    tri_of = np.full(IW * IH, -1, dtype=np.int64)
    bary = np.zeros((IW * IH, 2), dtype=np.float32)
    # niveau de subdivision par triangle : arête la plus longue en pixels / 0,7
    ex = np.stack([np.hypot(X[idx, i] - X[idx, (i + 1) % 3], Y[idx, i] - Y[idx, (i + 1) % 3]) for i in range(3)], 1)
    lev = np.clip(np.ceil(ex.max(1) / 0.7).astype(int), 1, 200)
    grilles = {}
    for L in np.unique(lev):
        sel = idx[lev == L]
        if L not in grilles:
            i, j = np.meshgrid(np.arange(L + 1), np.arange(L + 1), indexing='ij')
            m = (i + j) <= L
            grilles[L] = (i[m] / L, j[m] / L)
        u, v = grilles[L]
        per = len(u)
        chunk = max(1, 3_000_000 // per)
        for c0 in range(0, len(sel), chunk):
            t = sel[c0:c0 + chunk]
            w0 = 1 - u - v
            px = X[t, 0, None] * w0 + X[t, 1, None] * u + X[t, 2, None] * v
            py = Y[t, 0, None] * w0 + Y[t, 1, None] * u + Y[t, 2, None] * v
            dd = D[t, 0, None] * w0 + D[t, 1, None] * u + D[t, 2, None] * v
            ix, iy = px.astype(np.int64), py.astype(np.int64)
            ok = (ix >= 0) & (ix < IW) & (iy >= 0) & (iy < IH)
            pix = (iy * IW + ix)[ok]
            dd = dd[ok].astype(np.float32)
            tt = np.broadcast_to(t[:, None], ok.shape)[ok]
            uu = np.broadcast_to(u[None, :], ok.shape)[ok]
            vv = np.broadcast_to(v[None, :], ok.shape)[ok]
            if not len(pix):
                continue
            if alpha_tri.any():                       # test de transparence (pixels de feuille vides ignorés)
                sa = np.nonzero(alpha_tri[tt])[0]
                if len(sa):
                    ts_, us_, vs_ = tt[sa], uu[sa], vv[sa]
                    UV3 = prep['UV'][ts_]
                    uvx = UV3[:, 0, 0] * (1 - us_ - vs_) + UV3[:, 1, 0] * us_ + UV3[:, 2, 0] * vs_
                    uvy = UV3[:, 0, 1] * (1 - us_ - vs_) + UV3[:, 1, 1] * us_ + UV3[:, 2, 1] * vs_
                    garde = np.ones(len(pix), dtype=bool)
                    mats_ = prep['mat'][ts_]
                    for mi in np.unique(mats_):
                        m_ = mats_ == mi
                        tex = prep['textures'][mi][0]
                        h_, w_ = tex.shape[:2]
                        ui = np.floor(uvx[m_] * w_).astype(np.int64) % w_
                        vi = np.floor(uvy[m_] * h_).astype(np.int64) % h_
                        garde[sa[m_]] = tex[vi, ui, 3] >= 128
                    pix, dd, tt, uu, vv = pix[garde], dd[garde], tt[garde], uu[garde], vv[garde]
                    if not len(pix):
                        continue
            o = np.lexsort((-dd, pix))
            pix, dd, tt, uu, vv = pix[o], dd[o], tt[o], uu[o], vv[o]
            first = np.ones(len(pix), dtype=bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, dd, tt, uu, vv = pix[first], dd[first], tt[first], uu[first], vv[first]
            better = dd > zbuf[pix]
            pix = pix[better]
            zbuf[pix] = dd[better]
            tri_of[pix] = tt[better]
            bary[pix, 0] = uu[better]
            bary[pix, 1] = vv[better]
    img = np.empty((IW * IH, 3), dtype=np.float32)
    img[:] = np.array(bg, dtype=np.float32)
    vis = np.nonzero(tri_of >= 0)[0]
    if len(vis):
        t = tri_of[vis]
        u, v = bary[vis, 0], bary[vis, 1]
        w0 = 1 - u - v
        W3 = np.stack([w0, u, v], 1)[..., None]
        Pw = (P[t] * W3).sum(1)                   # repère scène (non tourné) : textures fixes au monde
        Nw = np.stack([(nx[t] * W3[..., 0]).sum(1), (ny[t] * W3[..., 0]).sum(1), (nz[t] * W3[..., 0]).sum(1)], 1)
        Nw /= np.linalg.norm(Nw, axis=1, keepdims=True) + 1e-9
        ao = (A[t] * W3[..., 0]).sum(1)
        col = np.empty((len(vis), 3), dtype=np.float32)
        mode = prep['mode'][t]
        mat = prep['mat'][t]
        texs = prep['textures']
        if simple:                                # couleur moyenne par matériau, sans texture (glisser rapide)
            if 'moy' not in prep:
                prep['moy'] = np.array([np.asarray(tx[1] if len(tx) > 1 else tx[0], dtype=np.float32)[..., :3]
                                        .reshape(-1, 3).mean(0) for tx in texs], dtype=np.float32)
            col[:] = prep['moy'][mat]
            mode = np.full(len(vis), 2)
        # blocs : projection selon l'axe dominant (dans le repère du monde, avant rotation de vue)
        b = np.nonzero(mode == 0)[0]
        if len(b):
            Nb = (prep['N'][t[b]] * W3[b]).sum(1)
            axall = np.zeros(len(vis), dtype=np.int64)       # axe dominant de la normale (repère du monde)
            upall = np.zeros(len(vis), dtype=bool)
            axall[b] = np.abs(Nb).argmax(1)
            upall[b] = Nb[:, 1] >= 0
            for mi in np.unique(mat[b]):
                s = b[mat[b] == mi]
                side, top, bot, tile = texs[mi]
                axs, ups = axall[s], upall[s]
                p = Pw[s]
                for face, tex, ts in ((0, side, tile[0]), (1, top, tile[1]), (2, bot, tile[2])):
                    if face == 0:
                        m = axs != 1
                    elif face == 1:
                        m = (axs == 1) & ups
                    else:
                        m = (axs == 1) & ~ups
                    if not m.any():
                        continue
                    q = p[m]
                    if face == 0:
                        a1 = np.where(axs[m] == 0, q[:, 2], q[:, 0])
                        a2 = q[:, 1]
                    else:
                        a1, a2 = q[:, 0], q[:, 2]
                    h_, w_ = tex.shape[:2]
                    ui = (np.floor(a1 / ts * w_).astype(np.int64)) % w_
                    vi = (np.floor(-a2 / ts * h_).astype(np.int64)) % h_
                    col[s[m]] = tex[vi, ui, :3]
        o = np.nonzero(mode == 1)[0]
        if len(o):
            UVo = (prep['UV'][t[o]] * W3[o]).sum(1)
            for mi in np.unique(mat[o]):
                s = o[mat[o] == mi]
                tex = texs[mi][0]
                h_, w_ = tex.shape[:2]
                uv = UVo[mat[o] == mi]
                ui = np.floor(uv[:, 0] * w_).astype(np.int64) % w_
                vi = np.floor(uv[:, 1] * h_).astype(np.int64) % h_
                col[s] = tex[vi, ui, :3]
        # éclairage (linéaire) : hémisphère + soleil, occlusion
        lin = (col / 255.0) ** 2.2
        hemi = np.array([0.058, 0.09, 0.133]) + (1 - np.array([0.058, 0.09, 0.133])) * (0.5 + 0.5 * Nw[:, 1:2])
        sun = np.clip(Nw @ SOLEIL, 0, None)[:, None]
        c = lin * (0.7 * hemi + 0.8 * sun) * ao[:, None]     # même éclairage que la page web
        lu = prep['lum'][t]                                   # parties lumineuses : elles émettent leur couleur
        if lu.any():
            em = np.where(lu[:, None] == 2, np.array([1.0, 0.7, 0.36]) * 1.3, 0.35)
            c = c + lin * em * (lu[:, None] > 0)
        c = np.clip(c, 0, 1) ** (1 / 2.2) * 255
        dimm = prep['dim'][t]
        if dimm.any():
            c[dimm] = c[dimm] * 0.62 + np.array(bg) * 0.38
        img[vis] = c
    # halos des sources de lumière (additifs), seulement si leur centre n'est pas caché
    img = img.reshape(IH, IW, 3)
    for cen, taille in ([] if simple else prep.get('halos', [])):
        hy = float(cen[1])
        if y_max is not None and hy >= y_max:
            continue
        X_, Y_, d_ = (float(v) for v in projection(float(cen[0]), hy, float(cen[2]), view, size, k, vh, ox, oy, cam))
        xi, yi = int(X_), int(Y_)
        if not (0 <= xi < IW and 0 <= yi < IH) or zbuf[yi * IW + xi] > d_ + 0.6:
            continue
        rad = max(4, int(taille * k * 1.1))
        x0, x1, y0, y1 = max(0, xi - rad), min(IW, xi + rad), max(0, yi - rad), min(IH, yi + rad)
        gy, gx = np.mgrid[y0:y1, x0:x1]
        g = np.exp(-((gx - X_) ** 2 + (gy - Y_) ** 2) / (2 * (rad / 2.6) ** 2))[..., None]
        img[y0:y1, x0:x1] += g * np.array([255, 190, 110]) * 0.75
    return img.reshape(-1, 3).clip(0, 255).astype(np.uint8).tobytes()
