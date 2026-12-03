"""Maillage des voxels (0,5 m) pour l'aperçu web : terrain lisse (« surface nets », numpy), blocs de construction en
cubes nets (_cubes).

Champ : terrain (identifiant interne < 128) = densité / 255 ; bloc de construction (≥ 128) = 1 (plein : la densité
des blocs ne porte pas de forme, toujours 0 dans les copies du jeu) ; air = 0. Surface à 0,5. Un sommet par
cellule (moyenne des points de croisement de ses arêtes) : les faces planes restent planes, les marches deviennent
des pentes, les arêtes sont adoucies (aspect proche du jeu). Une face (quad) par arête entre voxel plein et vide ;
matériau = celui du voxel plein ; type de face : 0 côté, 1 dessus, 2 dessous (texture du jeu correspondante).

maillage(M, Dn, ids) -> {(matériau, type, couche): (positions (n, 3) en voxels, normales (n, 3), occlusion (n,),
  arête (n,) 0-1, opacité (n,))} ; couche 1 = transition par-dessus un matériau voisin (opacité = poids)
  M, Dn : tableaux (X, Y, Z) uint8 (index de matériau du plan / densité), ids : index -> identifiant interne.
"""
import numpy as np


def champ(M, Dn, ids):
    terr = np.zeros(256, dtype=bool)
    for a, i in ids.items():
        terr[a] = i is not None and i < 128
    F = np.where(M == 0, 0.0, np.where(terr[M], Dn / 255.0, 1.0))
    return F


def maillage(M, Dn, ids):
    """terrain : surface lisse (surface nets) ; blocs de CONSTRUCTION : cubes nets de 0,5 m (faces exactes, comme
    en jeu), sans transition avec le terrain ni entre eux"""
    terr = np.zeros(256, dtype=bool)
    lisse = np.zeros(256, dtype=bool)          # terrain + matériaux de TOIT : surfaces lissées (comme le jeu)
    try:
        import modeles3d
        est_toit = modeles3d.est_toit
    except Exception:
        est_toit = lambda i: False   # noqa: E731
    for a_, i_ in ids.items():
        terr[a_] = i_ is not None and i_ < 128
        lisse[a_] = terr[a_] or est_toit(i_)
    bati = (M > 0) & ~lisse[M]
    Mt = np.where(bati, 0, M).astype(np.uint8)
    Ft = champ(Mt, Dn, ids)
    out = _nets(Mt, Dn, ids, Ft) if (Ft > 0.5).any() else {}
    if bati.any():
        out.update(_cubes(M, bati, bati | (Ft > 0.5)))
    return out


def _cubes(M, bati, plein):
    """faces des voxels de construction donnant sur du vide : (matériau, type, 0) -> mêmes champs que _nets"""
    X, Y, Z = M.shape
    B = np.zeros((X + 2, Y + 2, Z + 2), dtype=bool)
    B[1:-1, 1:-1, 1:-1] = bati
    S = np.zeros_like(B)
    S[1:-1, 1:-1, 1:-1] = plein
    MP = np.zeros((X + 2, Y + 2, Z + 2), dtype=np.uint8)
    MP[1:-1, 1:-1, 1:-1] = M
    # coins (coordonnées entières 0..X) : nombre de voxels pleins parmi les 8 autour
    n8 = sum(S[a:a + X + 1, b:b + Y + 1, c:c + Z + 1].astype(np.int8) for a in (0, 1) for b in (0, 1) for c in (0, 1))
    ao = np.clip(1.0 - 1.2 * (n8 / 8.0 - 0.5), 0.35, 1.0)
    edge = np.clip((4 - n8) / 2.0, 0, 1)
    out = {}
    tri = [0, 1, 2, 0, 2, 3]
    for ax in range(3):
        u, v = [q for q in range(3) if q != ax]
        direct = ((ax + 1) % 3 == u)
        for sgn in (1, -1):
            sh = [0, 0, 0]
            sh[ax] = sgn
            voisin = np.roll(S, -sgn, axis=ax)          # plein du voisin dans la direction sgn
            f = B & ~voisin
            f[0, :, :] = f[-1, :, :] = False
            f[:, 0, :] = f[:, -1, :] = False
            f[:, :, 0] = f[:, :, -1] = False
            idx = np.argwhere(f)                         # indices rembourrés
            if not len(idx):
                continue
            mat = MP[idx[:, 0], idx[:, 1], idx[:, 2]]
            base = idx - 1                               # voxel réel : occupe [i, i + 1]
            corners = []
            for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                c = base.copy()
                if sgn > 0:
                    c[:, ax] += 1
                c[:, u] += du
                c[:, v] += dv
                corners.append(c)
            quad = np.stack(corners, 1).astype(np.float64)            # (n, 4, 3)
            qa = np.stack([ao[c[:, 0], c[:, 1], c[:, 2]] for c in corners], 1)
            qe = np.stack([edge[c[:, 0], c[:, 1], c[:, 2]] for c in corners], 1)
            if (sgn > 0) != direct:                      # sens : normale vers l'extérieur
                quad, qa, qe = quad[:, ::-1], qa[:, ::-1], qe[:, ::-1]
            nrm = np.zeros((len(idx), 4, 3))
            nrm[..., ax] = sgn
            typ = (1 if sgn > 0 else 2) if ax == 1 else 0
            for m_ in np.unique(mat):
                sel = mat == m_
                key = (int(m_), typ, 0)
                arrs = (quad[sel][:, tri].reshape(-1, 3), nrm[sel][:, tri].reshape(-1, 3), qa[sel][:, tri].reshape(-1),
                        qe[sel][:, tri].reshape(-1), np.ones(int(sel.sum()) * 6))
                if key in out:
                    out[key] = tuple(np.concatenate([a1, a2]) for a1, a2 in zip(out[key], arrs))
                else:
                    out[key] = arrs
    return out


def _nets(M, Dn, ids, F):
    X, Y, Z = F.shape
    P = np.zeros((X + 2, Y + 2, Z + 2))
    P[1:-1, 1:-1, 1:-1] = F
    MP = np.zeros((X + 2, Y + 2, Z + 2), dtype=np.uint8)
    MP[1:-1, 1:-1, 1:-1] = M
    S = P > 0.5
    # ---- sommets : cellule (i, j, k) = cube des centres de voxels (i..i+1, j..j+1, k..k+1) (indices rembourrés)
    cx, cy, cz = X + 1, Y + 1, Z + 1
    som = np.zeros((cx, cy, cz, 3))
    cnt = np.zeros((cx, cy, cz))
    coins = [(a, b, c) for a in (0, 1) for b in (0, 1) for c in (0, 1)]
    for a0, b0, c0 in coins:
        for ax in range(3):
            d = [0, 0, 0]
            d[ax] = 1
            a1, b1, c1 = a0 + d[0], b0 + d[1], c0 + d[2]
            if a1 > 1 or b1 > 1 or c1 > 1:
                continue
            f0 = P[a0:a0 + cx, b0:b0 + cy, c0:c0 + cz]
            f1 = P[a1:a1 + cx, b1:b1 + cy, c1:c1 + cz]
            m = (f0 > 0.5) != (f1 > 0.5)
            t = np.clip((0.5 - f0) / np.where(f1 - f0 == 0, 1, f1 - f0), 0, 1)
            pt = np.zeros((cx, cy, cz, 3))
            pt[..., 0] = a0 + d[0] * t
            pt[..., 1] = b0 + d[1] * t
            pt[..., 2] = c0 + d[2] * t
            som += np.where(m[..., None], pt, 0)
            cnt += m
    ok = cnt > 0
    som = np.where(ok[..., None], som / np.maximum(cnt, 1)[..., None], 0.5)
    ii, jj, kk = np.meshgrid(np.arange(cx), np.arange(cy), np.arange(cz), indexing='ij')
    som[..., 0] += ii
    som[..., 1] += jj
    som[..., 2] += kk
    # normales : gradient du champ (lissé) aux sommets
    g = np.stack(np.gradient(P), -1)
    gc = sum(g[a:a + cx, b:b + cy, c:c + cz] for a, b, c in coins) / 8
    nor = -gc / (np.linalg.norm(gc, axis=-1, keepdims=True) + 1e-9)
    # moyenne glissante 4×4×4 voxels autour de chaque sommet (cellule)
    def box4(A):
        Q = np.pad(A.astype(np.float64), 1)
        for axis in range(3):
            c = np.cumsum(Q, axis=axis)
            c = np.concatenate([np.zeros_like(np.take(c, [0], axis=axis)), c], axis=axis)
            n_ = Q.shape[axis]
            Q = np.take(c, range(4, n_ + 1), axis=axis) - np.take(c, range(0, n_ - 3), axis=axis)
        return Q[:cx, :cy, :cz]
    # occlusion ambiante : part de plein autour du sommet (1 = dégagé)
    occ = box4(P) / 64.0
    ao = np.clip(1.0 - 1.2 * (occ - 0.5), 0.35, 1.0)
    # arête : peu de voxels pleins parmi les 8 coins de la cellule (4 = face plane, 2 = arête, 1 = coin saillant)
    nsol = sum(S[a:a + cx, b:b + cy, c:c + cz].astype(np.int8) for a, b, c in coins)
    edge = np.clip((4 - nsol) / 2.0, 0, 1)
    # poids des matériaux voisins (transitions douces) : part de chaque matériau parmi les pleins proches
    mats_present = [int(m) for m in np.unique(MP[S]) if m]
    tot = np.maximum(box4(S), 1e-6)
    W = {m: box4((MP == m) & S) / tot for m in mats_present} if len(mats_present) > 1 else {}
    # ---- faces
    out = {}

    def ajoute(key, arrs):
        if key in out:
            out[key] = tuple(np.concatenate([u, w]) for u, w in zip(out[key], arrs))
        else:
            out[key] = arrs
    for ax in range(3):
        sl0 = [slice(0, -1) if q == ax else slice(1, -1) for q in range(3)]
        sl1 = [slice(1, None) if q == ax else slice(1, -1) for q in range(3)]
        s0, s1 = S[tuple(sl0)], S[tuple(sl1)]
        diff = s0 != s1
        idx = np.argwhere(diff)                      # coordonnées dans la grille réduite
        if not len(idx):
            continue
        plein0 = s0[diff]
        # voxel rembourré bas p = idx + (1 sauf sur ax : +0) ; arête entre p et p + e_ax
        p = idx.copy()
        for q in range(3):
            if q != ax:
                p[:, q] += 1
        m0 = MP[p[:, 0], p[:, 1], p[:, 2]]
        p1 = p.copy()
        p1[:, ax] += 1
        m1 = MP[p1[:, 0], p1[:, 1], p1[:, 2]]
        mat = np.where(plein0, m0, m1)
        # 4 cellules autour de l'arête : cellule = coin min ; sur ax : p[ax] ; autres axes : p-1 et p
        u, v = [q for q in range(3) if q != ax]
        cs = []
        for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
            c = p.copy()
            c[:, u] -= 1 - du
            c[:, v] -= 1 - dv
            cs.append(c)
        # orientation : normale vers le vide ; ordre (u, v) donne la normale +ax si (u, v, ax) direct
        direct = ((ax + 1) % 3 == u)
        inv = plein0 != direct      # plein en bas -> normale +ax

        def par_sommet(G):
            A = np.stack([G[c[:, 0], c[:, 1], c[:, 2]] for c in cs], 1)
            A[inv] = A[inv][:, ::-1]
            return A
        quad, qn, qa, qe = par_sommet(som), par_sommet(nor), par_sommet(ao), par_sommet(edge)
        qw = {m: par_sommet(Wm) for m, Wm in W.items()}
        if ax == 1:
            typ = np.where(plein0, 1, 2)             # plein en dessous -> face du dessus
        else:
            typ = np.zeros(len(mat), dtype=int)
        tri = [0, 1, 2, 0, 2, 3]

        def emet(key, sel, alpha):
            pos = quad[sel][:, tri].reshape(-1, 3) - 1.0 + 0.5     # rembourrage -> centres de voxels
            ajoute(key, (pos, qn[sel][:, tri].reshape(-1, 3), qa[sel][:, tri].reshape(-1),
                         qe[sel][:, tri].reshape(-1), alpha[:, tri].reshape(-1)))
        for m_, t_ in set(zip(mat.tolist(), typ.tolist())):
            sel = (mat == m_) & (typ == t_)
            emet((m_, t_, 0), sel, np.ones((int(sel.sum()), 4)))
            # couches de transition : les AUTRES matériaux proches, par-dessus, avec leur poids en transparence
            for m2, w2 in qw.items():
                if m2 == m_:
                    continue
                s2 = sel & (w2.max(1) > 0.03)
                if s2.any():
                    emet((m2, t_, 1), s2, w2[s2])
    return out
