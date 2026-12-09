"""Lecture SEULE de la mémoire d'Enshrouded (21/11) : retrouver la position de l'APERÇU DE CONSTRUCTION (le bloc
fantôme du jeu, en mode construction), pour que notre fantôme puisse le suivre en direct (option, décochée par défaut).

Idée : l'aperçu est SUR LA LIGNE DE VISÉE de la caméra (déjà trouvée : memoire_jeu.camera). On cherche les triplets
(float32 en m, ou int32 en voxels = m × 2) à moins de 30 m de la caméra et à moins de 2 m de la ligne de visée ;
puis le joueur vise ailleurs SANS bouger : on garde ce qui a bougé ET qui est encore sur la nouvelle ligne de visée.

Séance guidée à la voix (comme memoire_jeu guide) :
  avant : en jeu, en MODE CONSTRUCTION, un bloc en main, l'aperçu visible devant toi, personnage arrêté.
  « Vise un autre endroit » : bouge seulement la souris (l'aperçu se déplace), puis lâche ;
  « Ne bouge plus » : je mesure.
py tools/memoire_curseur.py guide   ->  analyse/tmp/memoire/curseur.json"""
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memoire_jeu as mj  # noqa: E402

RESULTAT = os.path.join(mj.DOSSIER, 'curseur.json')
PHRASES = {'depart': 'Retourne dans le jeu, en mode construction, un bloc en main. Début dans vingt secondes.',
           'mesure': 'Ne bouge plus. Je mesure.',
           'vise': 'Vise un autre endroit, sans bouger le personnage.',
           'stop': 'Stop. Ne bouge plus.',
           'fin': 'Terminé. Merci.',
           'rien': 'Je n\'ai rien trouvé. Terminé.'}


def dire(cle):
    mj.bip(PHRASES.get(cle, cle))


def sur_la_visee(P, cam, dmax=2.0, loin=30.0):
    """masque : points P (n, 3) en m devant la caméra, à moins de dmax de la ligne de visée"""
    d = P - cam['pos']
    t = d @ cam['regard']
    perp = np.linalg.norm(d - t[:, None] * cam['regard'][None, :], axis=1)
    return (t > 0.5) & (t < loin) & (perp < dmax)


def chercher(p, cam, log=print):
    """adresses de triplets (float m) et (int32 voxels) sur la ligne de visée -> (adresses f, adresses i)"""
    c = cam['pos']
    t0, af, ai, total = time.time(), [], [], 0
    for base, taille in p.regions():
        for o in range(0, taille, mj.MORCEAU):
            b = p.lire(base + o, min(mj.MORCEAU, taille - o))
            if not b or len(b) < 16:
                continue
            total += len(b)
            n4 = len(b) // 4 * 4
            f = np.frombuffer(b[:n4], dtype=np.float32)
            with np.errstate(invalid='ignore'):
                i = np.flatnonzero(np.abs(f[:-2] - c[0]) < 30)
                if len(i):
                    i = i[(np.abs(f[i + 1] - c[1]) < 30) & (np.abs(f[i + 2] - c[2]) < 30)]
                if len(i):
                    P = np.stack([f[i], f[i + 1], f[i + 2]], 1).astype(np.float64)
                    i = i[sur_la_visee(P, cam)]
                    af.append(np.uint64(base + o) + i.astype(np.uint64) * np.uint64(4))
            q = np.frombuffer(b[:n4], dtype=np.int32)
            cv = np.round(c * 2).astype(np.int64)
            j = np.flatnonzero(np.abs(q[:-2].astype(np.int64) - cv[0]) < 60)
            if len(j):
                j = j[(np.abs(q[j + 1].astype(np.int64) - cv[1]) < 60) & (np.abs(q[j + 2].astype(np.int64) - cv[2]) < 60)]
            if len(j):
                P = (np.stack([q[j], q[j + 1], q[j + 2]], 1).astype(np.float64) + 0.5) / 2
                j = j[sur_la_visee(P, cam, 2.5)]
                ai.append(np.uint64(base + o) + j.astype(np.uint64) * np.uint64(4))
            time.sleep(0.002)
    af = np.unique(np.concatenate(af)) if af else np.zeros(0, np.uint64)
    ai = np.unique(np.concatenate(ai)) if ai else np.zeros(0, np.uint64)
    log(f'  {total / 2**30:.1f} Go lus en {time.time() - t0:.0f} s -> {len(af)} triplets en m, {len(ai)} en voxels')
    return af, ai


# ------------------------------------------------------------------ structure trouvée le 21/11 (séance + 3 blocs posés)
# Outil de construction : floats [a, a, 0, 0] (a = 1 en général ; 0,9921 vu ; la structure est parfois en cours
# d'écriture : ~1 lecture sur 25 invalide -> on la garde) puis POINT VISÉ (x, y, z en m, sur la surface), 2 floats, puis la
# NORMALE de la face visée (+20 o après le point ; quantifiée en 1/127 : longueur 0,995 sur une pente -> tolérance 3 %). Bloc posé = floor((point + normale × 0,25) × 2) en
# voxels (vérifié sur 3 blocs : (8185, 1534, 5538), (8250, 1530, 5580), (8291, 1534, 5542)).
CURSEUR = os.path.join(mj.DOSSIER, 'curseur_adr.json')


def trouver_curseur(p, cam, log=print):
    """adresses du point visé, retrouvées PAR LA FORME (motif 1 1 0 0, normale unitaire, point à < 40 m de la
    caméra) ; la bonne est celle qui suit la visée (choisie ensuite par suivre_visee)"""
    c = cam['pos']
    t0, res = time.time(), []
    for base, taille in p.regions():
        for o in range(0, taille, mj.MORCEAU):
            b = p.lire(base + o, min(mj.MORCEAU, taille - o))
            if not b or len(b) < 64:
                continue
            f = np.frombuffer(b[:len(b) // 4 * 4], dtype=np.float32)
            with np.errstate(invalid='ignore', over='ignore'):
                # motif [a, a, 0, 0] avec 0 < a ≤ 1 (a = 1, ou 0,9921 en jeu : fondu de l'aperçu ?)
                i = np.flatnonzero((f[:-12] > 0) & (f[:-12] <= 1.0))
                i = i[(f[i + 1] == f[i]) & (f[i + 2] == 0.0) & (f[i + 3] == 0.0)] + 4      # i = point visé
                if not len(i):
                    continue
                P = np.stack([f[i], f[i + 1], f[i + 2]], 1).astype(np.float64)
                N = np.stack([f[i + 5], f[i + 6], f[i + 7]], 1).astype(np.float64)
                ok = (np.abs(np.linalg.norm(N, axis=1) - 1) < 0.03) & (np.abs(P - c).max(1) < 40)
                res += [base + o + 4 * int(k) for k in i[ok]]
            time.sleep(0.002)
    log(f'  aperçu de construction : {len(res)} structure(s) possible(s) en {time.time() - t0:.0f} s')
    return res


# 06/12 (jeu 27093864, fantôme approximatif / faux près du joueur) : l'ancienne structure (point exact + normale)
# n'existe plus (fouille complète en float32 / int32 / float64). La SEULE valeur qui suit la visée : caméra + 0x5200,
# dans la structure de vue (taille 1280 × 672, position caméra, rotation, near 0,01 / far 10 000 / champ 1,396) :
# [x, y, z, z', 1, 1, 1, 1] avec x, y, z = coin de la CASE TOUCHÉE + 0,1 m (grille de 0,5 m), sans normale.
# La face et le point exact viennent de la LISTE DE TRIANGLES que le jeu garde autour de la visée (caméra − 0x12000
# … − 0xe000 : 3 sommets puis un vecteur unitaire) : rayon central × triangle (captures d8a / d8d / d8e : pile).
# 06/12 (demande : « à la prochaine mise à jour ça ne doit pas être aussi compliqué ») : les DEUX écarts se
# retrouvent SEULS, par leur forme (chercher_case, chercher_triangles : quelques secondes, aucune séance guidée),
# et sont appris pour l'exe (APPRIS) ; ordre : appris > profil (flameforgerGhostLayout.aimCellFromCamera /
# aimTrianglesFromCamera) > valeurs ci-dessous.
ECART_CASE = 0x5200
TRIANGLES = (-0x12000, 0x4000)          # fenêtre (écart à la caméra, taille) de la liste de triangles
_appris_case = None


def _lire_appris():
    try:
        d = json.load(open(APPRIS, encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire_appris(**val):
    """range des valeurs apprises pour cet exe (APPRIS[sha] : ancien format = entier, nouveau = dict)"""
    sha = _sha_jeu()
    if not sha:
        return
    d = _lire_appris()
    e = d.get(sha)
    e = {'curseur': e} if isinstance(e, int) else (e if isinstance(e, dict) else {})
    e.update(val)
    d[sha] = e
    try:
        os.makedirs(mj.DOSSIER, exist_ok=True)
        json.dump(d, open(APPRIS, 'w', encoding='utf-8'), indent=1)
    except OSError:
        pass


def ecarts_case(recharger=False):
    """(écart caméra -> case touchée, (écart caméra -> triangles, taille))"""
    global _appris_case
    if _appris_case is None or recharger:
        c, t = ECART_CASE, TRIANGLES
        try:
            import version_jeu
            g = (version_jeu.profil_actif() or {}).get('flameforgerGhostLayout') or {}
            if isinstance(g.get('aimCellFromCamera'), int):
                c = g['aimCellFromCamera']
            v = g.get('aimTrianglesFromCamera')
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v):
                t = tuple(v)
        except Exception:
            pass
        e = _lire_appris().get(_sha_jeu() or '-')
        if isinstance(e, dict):
            if isinstance(e.get('case'), int):
                c = e['case']
            v = e.get('triangles')
            if isinstance(v, list) and len(v) == 2:
                t = tuple(int(x) for x in v)
        _appris_case = (c, t)
    return _appris_case


# 09/12 (jeu 27234833) : la case visée n'est plus près de la caméra (caméra + 0x5200 = autre chose) mais dans la
# grande réserve du jeu (0x300…) ; un POINTEUR près de la caméra y mène : [caméra − 0x1db0] + 0x910. Rangé comme
# (écart du pointeur à la caméra, écart pointé -> case) : appris > profil (aimCellPointerFromCamera) ; sans pointeur
# connu, ancien écart fixe (ecarts_case()[0]).
_appris_ptr = None
_cam_de = {}                  # adresse de case -> adresse de caméra (lire_case retrouve la caméra)


def pointeur_case(recharger=False):
    """(écart caméra -> pointeur, écart pointé -> case) ou None"""
    global _appris_ptr
    if _appris_ptr is None or recharger:
        r = None
        try:
            import version_jeu
            g = (version_jeu.profil_actif() or {}).get('flameforgerGhostLayout') or {}
            v = g.get('aimCellPointerFromCamera')
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v):
                r = tuple(v)
        except Exception:
            pass
        e = _lire_appris().get(_sha_jeu() or '-')
        if isinstance(e, dict) and isinstance(e.get('case_ptr'), list) and len(e['case_ptr']) == 2:
            r = tuple(int(x) for x in e['case_ptr'])
        _appris_ptr = r or False
    return _appris_ptr or None


def adr_case(p, a):
    """adresse de la case visée du jeu pour la caméra a (par le pointeur s'il est connu, sinon écart fixe)"""
    if a is None:
        return None
    ptr = pointeur_case()
    if ptr:
        b = p.lire(a + ptr[0], 8)
        q = int.from_bytes(b, 'little') if b and len(b) == 8 else 0
        if 0x10000 < q < 1 << 47:
            r = q + ptr[1]
            if len(_cam_de) > 64:
                _cam_de.clear()
            _cam_de[r] = a
            return r
    return a + ecarts_case()[0]


def chercher_pointeur(p, a, adr, rayon=0x10000, recul=0x10000):
    """pointeur près de la caméra (± rayon) vers le début de la structure de la case (adr − recul .. adr) : le plus
    proche de la caméra ; appris pour cet exe. -> (écart caméra -> pointeur, écart pointé -> case) ou None"""
    res = []
    for d in range(-rayon, rayon, 0x1000):
        b = p.lire(a + d, 0x1000)
        if not b or len(b) < 8:
            continue
        q = np.frombuffer(b[:len(b) // 8 * 8], np.uint64)
        for k in np.flatnonzero((q >= np.uint64(adr - recul)) & (q <= np.uint64(adr))):
            res.append((d + 8 * int(k), adr - int(q[k])))
    if not res:
        return None
    po, o2 = min(res, key=lambda x: (abs(x[0]), x[1]))
    _ecrire_appris(case_ptr=[int(po), int(o2)])
    pointeur_case(recharger=True)
    return po, o2


def _forme_case(f):
    """f (8 floats) a la forme [x, y, z, z', 1, 1, 1, 1], x, y, z = coin de case + 0,1 -> voxels, sinon None"""
    r = _forme_case_detail(f)
    return None if r is None else r[0]


def _forme_case_detail(f):
    """(voxels de la case TOUCHÉE, forme 1 ou 2) ; None si f n'a aucune des deux formes"""
    P = f[:3]
    if not np.all(np.isfinite(f)) or not 50 < np.abs(P).max() < 1e5 or abs(f[3] - f[2]) > 0.1:
        return None
    # 06/12 (tournage, bloc de mur 0,5 m en main) : 2e forme [P - 0,1, z', P + 0,1, z'] = petite boîte autour d'un
    # COIN de la grille = origine de la case touchée (07/12 : vérifié en jeu, l'aperçu du jeu est posé dessus)
    Q = (f[:3] + f[4:7]) / 2
    if np.abs(f[4:7] - f[:3] - 0.2).max() < 0.02 and abs(f[7] - f[6]) < 0.1:
        if np.abs(Q * 2 - np.round(Q * 2)).max() > 0.02:
            return None
        return np.round(Q * 2).astype(int), 2
    if np.any(f[4:8] != 1.0):
        return None
    r = P * 2 - np.floor(P * 2)
    if np.abs(r - 0.2).max() > 0.02:
        return None
    return np.floor(P * 2).astype(int), 1


def _case(p, adr, forme=False):
    """case touchée (voxels) lue à adr si la structure a la bonne forme, sinon None ; forme=True -> (voxels, forme).
    07/12 : visée en mouvement, ~20 % des lectures trouvent une AUTRE structure à cette adresse (zone réutilisée par
    le jeu ; relire n'y change rien) -> la dernière bonne case si elle a moins de 0,5 s (le fantôme ne saute plus)"""
    b = p.lire(adr, 32)
    r = _forme_case_detail(np.frombuffer(b, dtype=np.float32).astype(np.float64)) if b and len(b) == 32 else None
    cle, t = (getattr(p, 'pid', None), adr), time.time()
    if r is not None:
        _case_bonne[cle] = (t, r)
    else:
        d = _case_bonne.get(cle)
        r = d[1] if d and t - d[0] < 0.5 else None
    if r is None:
        return None
    return r if forme else r[0]


_case_bonne = {}
source = None           # 'case' | 'ancien' : d'où vient la dernière lecture de lire_point


def _triangles(b, c):
    """triangles (sommets A, B, D, normale géométrique G, indice float) d'un bloc mémoire b, près du point c (< 2 m)"""
    f = np.frombuffer(b[:len(b) // 4 * 4], dtype=np.float32).astype(np.float64)
    if len(f) < 16:
        return None
    k = np.arange(len(f) - 12)
    P0 = np.stack([f[k], f[k + 1], f[k + 2]], 1)
    P1 = np.stack([f[k + 3], f[k + 4], f[k + 5]], 1)
    P2 = np.stack([f[k + 6], f[k + 7], f[k + 8]], 1)
    N0 = np.stack([f[k + 9], f[k + 10], f[k + 11]], 1)
    with np.errstate(all='ignore'):
        ok = ((np.abs(P0 - c).max(1) < 2) & (np.linalg.norm(P1 - P0, axis=1) < 1.5)
              & (np.linalg.norm(P2 - P0, axis=1) < 1.5) & (np.abs(np.linalg.norm(N0, axis=1) - 1) < 0.03))
        G = np.cross(P1 - P0, P2 - P0)
        g = np.linalg.norm(G, axis=1)
        ok &= np.isfinite(g) & (g > 1e-4)
    if not ok.any():
        return None
    return P0[ok], P1[ok], P2[ok], G[ok] / g[ok][:, None], N0[ok], k[ok]


_rate = {'n': 0, 't': 0.0}


def _face(p, adr_cam, v):
    """(point exact, normale d'axe) de la visée : rayon du CENTRE de l'écran (caméra) × triangles de la liste du jeu
    proches de la case v (premier triangle touché) ; sinon triangle le plus proche de la case (point = None) ;
    sinon (None, dessus). Liste introuvable longtemps -> recherchée seule (chercher_triangles, ≤ 1 fois / min)"""
    haut = np.array([0.0, 1.0, 0.0])
    t0, taille = ecarts_case()[1]
    c = (v + 0.5) / 2
    b = p.lire(adr_cam + t0, taille)
    tr = _triangles(b, c) if b and len(b) >= 64 else None
    if tr is not None and np.linalg.norm((tr[0] + tr[1] + tr[2]) / 3 - c, axis=1).min() <= 0.8:
        _rate['n'] = 0
    else:
        _rate['n'] += 1
        if _rate['n'] >= 20 and time.time() - _rate['t'] > 60:
            _rate['t'] = time.time()
            if chercher_triangles(p, adr_cam, v) is not None:
                _rate['n'] = 0
        if tr is None:
            return None, haut
    A, B, D, G, N0, _ = tr
    M = (A + B + D) / 3
    cam = mj.lire_camera(p, adr_cam)
    # sens : face tournée vers la CAMÉRA (le 4e triplet n'est une normale que pour le terrain, pas pour les blocs)
    if cam is not None:
        C, F = np.asarray(cam['pos'], dtype=float), np.asarray(cam['regard'], dtype=float)
        s = np.sign(np.sum(G * (C - M), 1))
    else:
        s = np.sign(np.sum(G * N0, 1))
    G = G * np.where(s == 0, 1.0, s)[:, None]

    def axe(n):
        r = np.zeros(3)
        a = int(np.argmax(np.abs(n)))
        r[a] = 1.0 if n[a] >= 0 else -1.0
        return r
    if cam is not None:
        with np.errstate(all='ignore'):
            den = G @ F
            t = np.sum(G * (A - C), 1) / den
            H = C + t[:, None] * F
            # dedans (coordonnées barycentriques, tolérance 2 cm de bord)
            e0, e1, e2 = B - A, D - A, H - A
            d00, d01, d11 = np.sum(e0 * e0, 1), np.sum(e0 * e1, 1), np.sum(e1 * e1, 1)
            d20, d21 = np.sum(e2 * e0, 1), np.sum(e2 * e1, 1)
            dn = d00 * d11 - d01 * d01
            bv = (d11 * d20 - d01 * d21) / dn
            bw = (d00 * d21 - d01 * d20) / dn
            tol = 0.02 / np.sqrt(np.maximum(d00, d11))
            dedans = (np.isfinite(t) & (t > 0.3) & (den < 0) & (bv >= -tol) & (bw >= -tol) & (bv + bw <= 1 + tol)
                      & (np.abs(H - c).max(1) < 1.0))
        if dedans.any():
            j = int(np.flatnonzero(dedans)[np.argmin(t[dedans])])
            return H[j], axe(G[j])
    d = np.linalg.norm(M - c, axis=1)
    j = int(np.argmin(d))
    return (None, axe(G[j])) if d[j] <= 0.8 else (None, haut)


def lire_case(p, adr):
    """(point visé, normale d'axe) depuis la case touchée (adr = caméra + écart de la case) : point EXACT du rayon
    central sur le triangle visé si trouvé, sinon milieu de la face de la case ; None si pas cette structure"""
    r = _case(p, adr, forme=True)
    if r is None:
        return None
    v, forme = r
    H, n = _face(p, _cam_de.get(adr, adr - ecarts_case()[0]), v)
    # 07/12 (demande : « le carré bleu n'est pas encore totalement stable avec le carré bleu du jeu », vérifié en jeu
    # par Claude, bloc de mur et bloc de terrain) : 2e forme = coin d'origine de la case TOUCHÉE (comme la 1re) ;
    # l'aperçu du jeu est la case voisine selon la face. La case reste CELLE DU JEU : notre rayon (centre de l'écran)
    # n'est pas celui du jeu (~5° plus haut, portée limitée : 3 lectures sur 4 sans point) et le point qu'il donnait
    # basculait la case sur sa voisine (fantôme qui sautait d'une case) -> le point ne sert plus qu'à la face
    if forme == 2:
        return (v + 0.5) / 2 + n * 0.25, n
    # aperçu du jeu = case TOUCHÉE (celle du point exact, prise juste sous la face) + 1 case selon la face (captures
    # d8a / d8d / d8e) ; on rend le milieu de la face pour que floor((P + N / 4) × 2) donne cette case quelle que soit
    # la hauteur du sol dans sa case (sol à 842,72 : case 842,5-843 touchée -> aperçu 843-843,5)
    if H is not None:
        v = np.floor(H * 2 - n * 0.02).astype(int)
    return (v + 0.5) / 2 + n * 0.25, n


def chercher_case(p, a, log=print, loin=64 << 20):
    """écart caméra -> case touchée, retrouvé PAR SA FORME ([x, y, z, z', 1, 1, 1, 1], coin + 0,1) avec la case sur
    la visée de la caméra (< 2,5 m du rayon central) ; d'abord ± 64 Mo autour de la caméra (quelques s), sinon toute
    la mémoire. Le plus proche de la caméra gagne (il y a des copies). Appris pour cet exe. -> écart ou None"""
    cam = mj.lire_camera(p, a)
    if cam is None:
        return None
    C, F = np.asarray(cam['pos'], dtype=float), np.asarray(cam['regard'], dtype=float)
    t0 = time.time()
    # 09/12 (jeu 27234833) : ~7 % des lectures de la case tombent sur autre chose (zone réutilisée) ; une recherche
    # proche ratée partait dans toute la mémoire et y trouvait une COPIE lointaine (écart géant, faux à la partie
    # suivante) -> la recherche proche est refaite 3 fois avant la grande
    for complet in (False, False, False, True):
        res = []
        for base, taille in p.regions():
            if not complet and (base + taille < a - loin or base > a + loin):
                continue
            for o in range(0, taille, mj.MORCEAU):
                b = p.lire(base + o, min(mj.MORCEAU, taille - o))
                if not b or len(b) < 64:
                    continue
                f = np.frombuffer(b[:len(b) // 4 * 4], dtype=np.float32)
                with np.errstate(all='ignore'):
                    i = np.flatnonzero((f[4:-3] == 1.0) & (f[5:-2] == 1.0) & (f[6:-1] == 1.0) & (f[7:] == 1.0))
                    if not len(i):
                        continue
                    i = i[(np.abs(f[i] - C[0]) < 60) & (np.abs(f[i + 1] - C[1]) < 60) & (np.abs(f[i + 2] - C[2]) < 60)]
                for k in i:
                    v = _forme_case(f[k:k + 8].astype(np.float64))
                    if v is None:
                        continue
                    q = (v + 0.5) / 2 - C
                    t = q @ F
                    if t > 0.5 and np.linalg.norm(q - t * F) < max(2.5, 0.15 * t):
                        res.append(base + o + 4 * int(k) - a)
                time.sleep(0.001)
        if res:
            e = min(res, key=abs)
            log(f'  case visée : écart {hex(e)} ({len(res)} trouvée(s), {time.time() - t0:.0f} s)')
            _ecrire_appris(case=int(e))
            ecarts_case(recharger=True)
            # 09/12 : loin de la caméra (autre zone mémoire, écart différent à chaque partie) -> pointeur
            if abs(e) > loin:
                ptr = chercher_pointeur(p, a, a + e)
                log(f'  pointeur vers la case : {[hex(x) for x in ptr]}' if ptr else '  pointeur vers la case : aucun')
            return e
    log(f'  case visée introuvable ({time.time() - t0:.0f} s)')
    return None


def chercher_triangles(p, a, v=None, rayon=4 << 20, log=lambda m: None):
    """fenêtre (écart à la caméra, taille) de la liste de triangles autour de la visée : triangles à < 1 m de la case
    touchée v, cherchés à ± 4 Mo de la caméra ; appris pour cet exe. -> (écart, taille) ou None"""
    if v is None:
        v = _case(p, adr_case(p, a))
        if v is None:
            return None
    c = (v + 0.5) / 2
    trouves = []
    for deb in range(a - rayon, a + rayon, 1 << 16):
        b = p.lire(deb, (1 << 16) + 64)
        if not b or len(b) < 64:
            continue
        tr = _triangles(b, c)
        if tr is None:
            continue
        d = np.linalg.norm((tr[0] + tr[1] + tr[2]) / 3 - c, axis=1)
        trouves += [deb + 4 * int(k) - a for k in tr[5][d < 1.0]]
    if not trouves:
        log('  liste de triangles introuvable')
        return None
    trouves.sort()
    # le groupe le plus fourni (adresses à < 16 Ko les unes des autres), le plus proche de la caméra à égalité
    groupes, g = [], [trouves[0]]
    for x in trouves[1:]:
        if x - g[-1] < 0x4000:
            g.append(x)
        else:
            groupes.append(g)
            g = [x]
    groupes.append(g)
    g = max(groupes, key=lambda g: (len(g), -min(abs(g[0]), abs(g[-1]))))
    debut = (g[0] - 0x2000) // 0x1000 * 0x1000
    taille = max(0x4000, (g[-1] + 0x2000 - debut + 0xfff) // 0x1000 * 0x1000)
    log(f'  liste de triangles : écart {hex(debut)}, {hex(taille)} octets ({len(g)} triangles)')
    _ecrire_appris(triangles=[int(debut), int(taille)])
    ecarts_case(recharger=True)
    return debut, taille


def lire_curseur(p, adr):
    """(point visé m, normale, voxel du bloc qui serait posé) ou None"""
    r = lire_case(p, adr)
    if r is not None:
        return r[0], r[1], np.floor((r[0] + r[1] * 0.25) * 2).astype(int)
    b = p.lire(adr - 16, 48)
    if not b or len(b) < 48:
        return None
    f = np.frombuffer(b, dtype=np.float32).astype(np.float64)
    # 21/11 : les 4 floats avant le point NE sont PAS un motif fixe ([1, 1, 0, 0] le plus souvent, mais aussi
    # [−1, −1, 0, 0], [0, −1, −1, 0], [1, −1, 0, 0]… selon la surface visée : escaliers, blocs construits) alors que
    # point et normale restent justes (enregistrement de 90 s : 99–100 % sur la visée). On ne les vérifie plus :
    # lecture valable = normale unitaire + point fini, dans le monde (coordonnées > 50 m).
    P, N = f[4:7], f[9:12]
    if (abs(np.linalg.norm(N) - 1) > 0.03 or not np.all(np.isfinite(P)) or np.abs(P).max() < 50
            or np.abs(P).max() > 1e5):
        return None
    return P, N, np.floor((P + N * 0.25) * 2).astype(int)


def lire_point(p, adr):
    """(point visé m, normale ou None si incohérente) — lecture la plus permissive (fantôme : ne jamais s'arrêter).
    07/12 : `source` = 'case' quand la lecture vient de la case visée du jeu (jeu ≥ 27093864) : c'est la case de
    l'aperçu DU JEU, à suivre telle quelle (même hors du rayon de la caméra : le jeu limite la portée)"""
    global source
    r = lire_case(p, adr)
    if r is not None:
        source = 'case'
        return r
    source = 'ancien'
    b = p.lire(adr - 16, 48)
    if not b or len(b) < 48:
        return None
    f = np.frombuffer(b, dtype=np.float32).astype(np.float64)
    P, N = f[4:7], f[9:12]
    if not np.all(np.isfinite(P)) or not 50 < np.abs(P).max() < 1e5:
        return None
    N = N if np.all(np.isfinite(N)) and abs(np.linalg.norm(N) - 1) < 0.03 else None
    # 07/12 : la case visée du jeu (x, y, z, z' ...) illisible un instant ne doit PAS être prise pour un point
    # (coin de case + 0,1 sans normale : le fantôme sautait d'une case) -> rien, le fantôme garde sa place
    if N is None and abs(f[7] - f[6]) < 0.1:
        return None
    return P, N


def choisir_curseur(p, adr_cam, cands, duree=90.0, arret=None, log=print):
    """la bonne structure = celle dont le point reste SUR LA VISÉE et bouge quand le joueur vise ailleurs ;
    échantillons toutes les 0,25 s jusqu'à un gagnant net (score ≥ 6 et ≥ 3 × le 2e) ou `duree` s"""
    score = {a: 0 for a in cands}
    avant = {}
    t_fin = time.time() + duree
    while time.time() < t_fin and score:
        if arret and arret():
            return None
        cam = mj.lire_camera(p, adr_cam)
        if cam is None:
            return None
        for a in list(score):
            r = lire_curseur(p, a)
            if r is None:
                del score[a]
                continue
            P = r[0]
            if not sur_la_visee(P[None, :], cam, 1.5, 60.0)[0]:
                score[a] -= 1
            elif a in avant and np.linalg.norm(P - avant[a]) > 0.3:
                score[a] += 1                              # a suivi un changement de visée
            avant[a] = P
        if score:
            s = sorted(score.items(), key=lambda kv: -kv[1])
            if s[0][1] >= 6 and (len(s) == 1 or s[0][1] >= 3 * max(s[1][1], 1)):
                log(f'  aperçu de construction trouvé : {hex(s[0][0])} (score {s[0][1]})')
                return s[0][0]
        time.sleep(0.25)
    return None


ECART_CAMERA = -0x909C0      # aperçu = caméra − 592 320 o (mesuré sur 2 lancements du jeu, 21/11)
# 04/12 (jeu 27093864, « le fantôme ne me suit pas ») : l'écart peut changer avec une mise à jour du jeu -> rangé dans le
# PROFIL du mod (section flameforgerGhostLayout.cursorFromCamera, mesurée par tools/mesurer_curseur.py jeu lancé) ;
# ECART_CAMERA = valeur par défaut (profils sans cette section)
_ecart = None


# 04/12 (demande : « trouve un moyen de moins être embêté par les MAJ ») : écart APPRIS en jeu par le fantôme lui-même
# (reparer(), lancé à part quand l'écart connu ne lit plus rien), rangé par exe (sha256) ; prioritaire sur le profil
APPRIS = os.path.join(mj.DOSSIER, 'ecart_curseur.json')


def _sha_jeu():
    try:
        import version_jeu
        return version_jeu.etat().get('sha')
    except Exception:
        return None


def ecart_camera(recharger=False):
    """écart caméra -> aperçu : appris pour cet exe, sinon profil du mod, sinon ECART_CAMERA"""
    global _ecart
    if _ecart is None or recharger:
        _ecart = ECART_CAMERA
        try:
            import version_jeu
            v = ((version_jeu.profil_actif() or {}).get('flameforgerGhostLayout') or {}).get('cursorFromCamera')
            if isinstance(v, int) and abs(v) < 1 << 32:
                _ecart = v
        except Exception:
            pass
        try:
            v = json.load(open(APPRIS, encoding='utf-8')).get(_sha_jeu() or '-')
            v = v.get('curseur') if isinstance(v, dict) else v
            if isinstance(v, int) and abs(v) < 1 << 32:
                _ecart = v
        except (OSError, ValueError, AttributeError):
            pass
    return _ecart


def chercher_ecart(p, a, duree=60.0, log=print):
    """04/12 (jeu 27093864 : trouver_curseur, motif [a, a, 0, 0], ne la trouvait plus) : TOUS les triplets de floats
    sur la ligne de visée (chercher, ~100 s), puis ceux qui RESTENT sur la visée et bougent avec elle pendant `duree` s
    (le joueur, marteau en main, bouge la visée) ; gagnant = meilleur score parmi ceux qui ont la forme du curseur
    (lire_curseur). A trouvé caméra − 0x10040 le 04/12 (score 114 / 119). -> écart (adresse − caméra) ou None"""
    cam = mj.lire_camera(p, a)
    if cam is None:
        return None
    af, _ = chercher(p, cam, log=log)
    score, avant = {int(x): 0 for x in af}, {}
    fin = time.time() + duree
    while time.time() < fin and score:
        cam = mj.lire_camera(p, a)
        if cam is None:
            return None
        for x in list(score):
            b = p.lire(x, 12)
            P = np.frombuffer(b, dtype=np.float32).astype(np.float64) if b and len(b) == 12 else None
            if P is None or not np.all(np.isfinite(P)):
                del score[x]
                continue
            if not sur_la_visee(P[None, :], cam, 2.0, 60.0)[0]:
                score[x] -= 1
                if score[x] < -8:
                    del score[x]
                    continue
            elif x in avant and np.linalg.norm(P - avant[x]) > 0.3:
                score[x] += 1
            avant[x] = P
        time.sleep(0.25)
    bons = sorted(((s, x) for x, s in score.items() if s >= 6 and lire_curseur(p, x) is not None), reverse=True)
    for s, x in bons[:5]:
        log(f'  candidat {hex(x)} score {s} écart {x - a}')
    return bons[0][1] - a if bons else None


def reparer(pid, adr_cam, log=print):
    """lancé À PART par le fantôme (python memoire_curseur.py reparer <pid> <caméra hex>) : retrouve l'écart et
    l'APPREND pour cet exe (APPRIS). Lecture seule de la mémoire du jeu. Code 0 = appris."""
    mj.priorite_basse()
    p = mj.Processus(pid)
    try:
        # 06/12 : d'abord la case visée (jeu ≥ 27093864) : par sa forme, puis la liste de triangles (aucune action
        # du joueur : il suffit de regarder un sol / un mur proche)
        e = chercher_case(p, adr_cam, log=log)
        if e is not None:
            v = _case(p, adr_case(p, adr_cam))
            if chercher_triangles(p, adr_cam, v, log=log) is None:
                log('liste de triangles introuvable (le fantôme prendra la face de la case)')
            return 0
        if not _sha_jeu():
            return 1
        e = chercher_ecart(p, adr_cam, log=log)
        if e is None or lire_point(p, adr_cam + e) is None:
            log('aperçu de construction introuvable')
            return 1
        _ecrire_appris(curseur=int(e))
        log(f'écart appris : {e} ({hex(e)})')
        return 0
    finally:
        p.fermer()


def curseur(p, adr_cam, arret=None, log=print, complet=True):
    """adresse de l'aperçu de construction : écart fixe à la caméra (instantané), sinon gardée (même lancement),
    sinon retrouvée (forme + visée)"""
    if adr_cam is None:
        return None
    # 06/12 : visée du jeu en case (jeu ≥ 27093864). 07/12 : ~1 lecture sur 5 tombe sur une autre structure (zone
    # réutilisée par le jeu) -> plusieurs essais AVANT l'ancienne adresse (sinon le fantôme s'y accrochait et suivait
    # une visée approchée, une case à côté de l'aperçu du jeu). 09/12 : par le pointeur s'il est connu (adr_case)
    for _ in range(12):
        ac = adr_case(p, adr_cam)
        if _case(p, ac) is not None:
            return ac
        time.sleep(0.002)
    for _ in range(25 if complet else 3):        # la structure est parfois en cours d'écriture (~1 lecture sur 25)
        if (lire_curseur if complet else lire_point)(p, adr_cam + ecart_camera()) is not None:
            return adr_cam + ecart_camera()
        time.sleep(0.04 if complet else 0.002)    # (fantôme : ne pas figer l'affichage)
    if not complet:                             # (fantôme) pas de longue recherche : il réessaiera
        return None
    try:
        d = json.load(open(CURSEUR, encoding='utf-8'))
        if d.get('pid') == p.pid and lire_curseur(p, int(d['adr'], 16)) is not None:
            return int(d['adr'], 16)
    except (OSError, ValueError, KeyError):
        pass
    cam = mj.lire_camera(p, adr_cam)
    if cam is None:
        return None
    cands = trouver_curseur(p, cam, log)
    a = choisir_curseur(p, adr_cam, cands, arret=arret, log=log) if cands else None
    if a:
        os.makedirs(mj.DOSSIER, exist_ok=True)
        json.dump({'pid': p.pid, 'adr': hex(a)}, open(CURSEUR, 'w', encoding='utf-8'))
    return a


def lire_i32(p, adrs):
    v = p.lire_f32(adrs)                                  # 12 octets par adresse ; on réinterprète en int32
    return v.view(np.int32).astype(np.float64)


def valeurs(p, af, ai):
    Pf = p.lire_f32(af).astype(np.float64)
    Pi = (lire_i32(p, ai) + 0.5) / 2
    return Pf, Pi


def guide(log=mj.journal):
    pid = mj.trouver_pid()
    if not pid:
        log('Enshrouded n\'est pas lancé.')
        return
    p = mj.Processus(pid)
    try:
        adr_cam = mj.camera(p, log=log)
        if not adr_cam:
            log('caméra introuvable (es-tu dans ton monde ?)')
            return
        log(__doc__.split('Séance guidée')[1])
        dire('depart')
        time.sleep(20)
        dire('mesure')
        time.sleep(2.5)
        cam = mj.lire_camera(p, adr_cam)
        af, ai = chercher(p, cam, log)
        avant = valeurs(p, af, ai)
        for cycle in range(4):
            dire('vise')
            time.sleep(5)
            dire('stop')
            time.sleep(2)
            cam = mj.lire_camera(p, adr_cam)
            Pf, Pi = valeurs(p, af, ai)
            with np.errstate(invalid='ignore'):
                gf = (np.linalg.norm(Pf - avant[0], axis=1) > 0.4) & sur_la_visee(np.nan_to_num(Pf), cam)
                gi = (np.linalg.norm(Pi - avant[1], axis=1) > 0.4) & sur_la_visee(np.nan_to_num(Pi), cam, 2.5)
            af, ai = af[gf], ai[gi]
            avant = (Pf[gf], Pi[gi])
            log(f'  cycle {cycle + 1} : {len(af)} en m, {len(ai)} en voxels suivent la visée')
            if len(af) + len(ai) == 0:
                break
        res = {'pid': pid, 'camera': hex(adr_cam), 'date': time.strftime('%Y-%m-%d %H:%M:%S'),
               'metres': [{'adr': hex(int(a)), 'ecart_camera': int(a) - adr_cam, 'v': [float(x) for x in v]}
                          for a, v in zip(af[:50], avant[0][:50])],
               'voxels': [{'adr': hex(int(a)), 'ecart_camera': int(a) - adr_cam, 'v': [float(x) for x in v]}
                          for a, v in zip(ai[:50], avant[1][:50])]}
        os.makedirs(mj.DOSSIER, exist_ok=True)
        json.dump(res, open(RESULTAT, 'w', encoding='utf-8'), indent=1)
        log(f'résultat : {len(af)} en m, {len(ai)} en voxels -> {RESULTAT}')
        dire('fin' if len(af) + len(ai) else 'rien')
        time.sleep(3)
    finally:
        p.fermer()


if __name__ == '__main__':
    if sys.argv[1:2] == ['reparer'] and len(sys.argv) == 4:      # (lancé par le fantôme, sans console)
        sys.exit(reparer(int(sys.argv[2]), int(sys.argv[3], 16), log=lambda m: None))
    mj.priorite_basse()
    mj.console_sans_selection()
    if sys.argv[1:2] == ['guide']:
        guide()
    else:
        print(__doc__)
