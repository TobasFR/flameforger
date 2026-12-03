"""Boîte à outils pour écrire un générateur de construction (photo -> construction) :

    import batir
    b = batir.Chantier('Petite maison')
    BOIS, TOIT = b.mat('Bloc de bois raffiné'), b.mat('Bloc de toit de bardeaux en pierre')
    b.sol(0, 15, 0, 11, 0, b.mat('Bloc de pierre raffiné'))
    b.murs(0, 15, 0, 11, 1, 6, BOIS)
    b.ouverture(7, 8, 0, 0, 1, 4)                       # porte de 1 m × 2 m dans le mur sud
    b.toit_2pans(0, 15, 0, 11, 7, TOIT, axe='x')
    b.obj('Porte en bois', 7, 0, 1, face=b.S)
    b.construire('petite_maison')                       # .vox + plan + bibliothèque + façades PNG

Axes MagicaVoxel : x = est, y = nord, z = haut ; 1 cube = 0,5 m ; bornes INCLUSES. Les objets se désignent par leur
nom du jeu (monde + 1 414 fabricables, voir les palettes) ; `face` = direction où l'objet regarde (cube SENS).
Lecture seule du jeu : le monde n'est lu que pour le catalogue d'objets."""
import glob
import json
import os
import struct
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vox_import as V  # noqa: E402
import plans  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANS = os.path.join(ROOT, 'compagnon', 'plans')
_norm = lambda s: s.replace('\xa0', ' ').replace('’', "'").strip().lower()  # noqa: E731
_CAT = None


def _mondes0():
    """world0.ksd du dossier des sauvegardes trouvé par tools/chemins.py (30/11 ; avant : 1er trouvé sous keen games)"""
    import chemins
    f = os.path.join(chemins.SAUVEGARDES, 'world0.ksd')
    return [f] if os.path.isfile(f) else []


def catalogue():
    """catalogue d'objets (monde + fabriqués), chargé une fois"""
    global _CAT
    if _CAT is None:
        saves = _mondes0()
        data = open(saves[0], 'rb').read() if saves else None
        _CAT = V.object_catalog(data, None, log=lambda *a: None)
    return _CAT


def _palier_modele(tpl):
    try:
        import niveaux
        import noms_jeu
        ids = (noms_jeu.template_info(tpl) or {}).get('ids') or []
        ps = [p for p in (niveaux.palier_item(i) for i in ids) if p is not None]
        return min(ps) if ps else None
    except Exception:
        return None


def _contient(texte, nom_fr, langue):
    """29/11 : `texte` dans le nom français OU dans le nom traduit (langue du joueur) ; -> nom affiché ou None"""
    import noms_ia
    t = noms_ia.vers_langue(nom_fr, langue)
    k = noms_ia.cle(texte)
    return t if (k in noms_ia.cle(t) or k in noms_ia.cle(nom_fr)) else None


def taille(nom, langue=None):
    """(est, haut, nord) en mètres de la boîte d'un objet, et origine (min, max) ; None si inconnue.
    `nom` en français ou dans la langue du joueur (langue=None : celle de l'appli)"""
    import noms_ia
    import noms_jeu
    cat = catalogue()
    k = noms_ia.cle(nom)
    t = next((t for t, o in cat.items() if k in (noms_ia.cle(o['nom']),
                                                  noms_ia.cle(noms_ia.vers_langue(o['nom'], langue)))), None) or \
        next((t for t, o in cat.items() if _contient(nom, o['nom'], langue)), None)
    info = noms_jeu.template_info(t) if t else None
    if not info or 'min' not in info:
        return None
    mn, mx = info['min'], info['max']
    return {'nom': noms_ia.vers_langue(cat[t]['nom'], langue), 'taille': [round(mx[i] - mn[i], 2) for i in range(3)],
            'min': mn, 'max': mx}


def chercher(texte='', n=40, log=print, langue=None):
    """29/11 (kit IA) : objets posables dont le nom (français ou dans la langue du joueur) contient `texte` :
    nom (dans la langue), taille (est × haut × nord, m), palier (T0..T7) et statut pour le niveau du joueur"""
    import niveaux
    import noms_jeu
    vus = set()
    for t, o in sorted(catalogue().items(), key=lambda kv: kv[1]['nom']):
        if o['plein'] or o['nom'] in vus:
            continue
        nom = _contient(texte, o['nom'], langue)
        if nom is None:
            continue
        vus.add(o['nom'])
        info = noms_jeu.template_info(t) or {}
        tl = (' × '.join(f'{info["max"][i] - info["min"][i]:.1f}' for i in range(3)) + ' m') if 'min' in info else '?'
        p = _palier_modele(t)
        log(f'{nom} | {tl} | T{p if p is not None else "?"} {niveaux.statut(p) if p is not None else ""}')
        if len(vus) >= n:
            log('… (préciser la recherche)')
            break


def materiaux(texte='', log=print, langue=None):
    """29/11 (kit IA) : matériaux de blocs (nom exact pour b.mat, dans la langue du joueur) avec leur palier"""
    import niveaux
    for n_, _g, _rgb, _t in V.MATERIALS:
        nom = _contient(texte, n_, langue)
        if nom is not None:
            try:
                p = niveaux.palier_item(item_bloc(n_))
            except Exception:
                p = None
            log(f'{nom} | T{p if p is not None else "?"} {niveaux.statut(p) if p is not None else ""}')


_ITEMS_BLOCS = None
CACHE_ITEMS_BLOCS = os.path.join(ROOT, 'tools', 'data', 'items_blocs.json')


def _items_blocs_charger():
    """30/11 : lire les 4 268 fiches ItemInfo prenait 10 à 30 s (fenêtre Ressources figée, appli fermée par
    Windows) -> résultat gardé dans tools/data/items_blocs.json, refait seulement si le dossier des fiches change"""
    import json
    dossier = os.path.join(ROOT, 'kfc', 'items', 'ItemInfo')
    try:
        st = os.stat(dossier)
        tampon = f'{st.st_mtime_ns}:{len(os.listdir(dossier))}'
    except OSError:
        tampon = None
    try:
        c = json.load(open(CACHE_ITEMS_BLOCS, encoding='utf-8'))
        if c.get('tampon') == tampon and c.get('blocs'):
            return {k: int(v) for k, v in c['blocs'].items()}
    except (OSError, ValueError):
        pass
    import re
    import uuid
    blocs = {}
    for f in glob.glob(os.path.join(dossier, '*.json')):
        t = open(f, encoding='utf-8').read()
        mm = re.search(r'"placeVoxelMaterial": "([0-9a-f-]{36})"', t)
        iid = re.search(r'"itemId": \{\s*"value": (\d+)', t) or re.search(r'"itemId": (\d+)', t)
        if mm and iid:
            blocs[uuid.UUID(mm.group(1)).bytes_le.hex()] = int(iid.group(1))
    if blocs and tampon:
        try:
            tmp = CACHE_ITEMS_BLOCS + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump({'tampon': tampon, 'blocs': blocs}, fh)
            os.replace(tmp, CACHE_ITEMS_BLOCS)
        except OSError:
            pass
    return blocs


def item_bloc(nom_materiau):
    """itemId (u32) du bloc d'un matériau (= « type » des pièces de construction dans la section snapping)"""
    global _ITEMS_BLOCS
    if _ITEMS_BLOCS is None:
        _ITEMS_BLOCS = _items_blocs_charger()
    g = next(g for n, g, _rgb, _t in V.MATERIALS if _norm(n) == _norm(nom_materiau))
    return _ITEMS_BLOCS[g]


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def quat_incline(lacet=0.0, tangage=0.0, roulis=0.0):
    """quaternion (x, y, z, w), axes du jeu (x est, y haut, z nord) : d'abord lacet (degrés, autour de la
    verticale ; 0 = avant de l'objet vers le nord, 90 = vers l'est), puis tangage (autour de l'axe est : le haut de
    l'objet bascule vers le nord si > 0), puis roulis (autour de l'axe nord)"""
    import math
    h = lambda d: math.radians(d) / 2  # noqa: E731
    qy = (0.0, math.sin(h(lacet)), 0.0, math.cos(h(lacet)))
    qx = (math.sin(h(tangage)), 0.0, 0.0, math.cos(h(tangage)))
    qz = (0.0, 0.0, math.sin(h(roulis)), math.cos(h(roulis)))
    return _qmul(qz, _qmul(qx, qy))


class Chantier:
    N, S, E, O = (0, 1), (0, -1), (1, 0), (-1, 0)

    def __init__(self, nom, langue=None):
        self.nom = nom
        self.langue = langue            # 29/11 : noms acceptés aussi dans cette langue (None = langue de l'appli)
        self.c = {}                     # (x, y, z) -> index de matériau (1..len(MATERIALS))
        self.objets = {}                # (x, y, z) -> modèle
        self.sens = set()
        self._mats = {_norm(m[0]): i + 1 for i, m in enumerate(V.MATERIALS)}
        cat = catalogue()
        self.cat = cat
        self._objs = {}
        for t, o in cat.items():
            if not o['plein']:
                self._objs.setdefault(_norm(o['nom']), t)

    # ------------------------------------------------------------ noms
    def _noms(self, quoi):
        """29/11 : {clé: valeur} pour un nom français ou traduit (langue du joueur) ; nom affiché par valeur.
        Deux noms français au même nom traduit : le 1er garde le nom traduit (voir noms_ia.doublons)."""
        cache = getattr(self, '_cache_noms', {})
        self._cache_noms = cache
        if quoi not in cache:
            import noms_ia
            code = noms_ia.code_langue(self.langue)
            src = self._mats if quoi == 'mat' else self._objs
            fr = {}                      # clé normalisée -> nom français d'origine
            for m in V.MATERIALS if quoi == 'mat' else self.cat.values():
                n = m[0] if quoi == 'mat' else (None if m['plein'] else m['nom'])
                if n:
                    fr.setdefault(_norm(n), n)
            tab, aff = dict(src), {}
            for k, v in src.items():
                t = noms_ia.vers_langue(fr.get(k, k), code)
                aff.setdefault(v, t)
                tab.setdefault(noms_ia.cle(t), v)
                tab.setdefault(noms_ia.cle(fr.get(k, k)), v)
            cache[quoi] = (tab, aff)
        return cache[quoi]

    def _trouver(self, nom, quoi):
        import noms_ia
        tab, aff = self._noms(quoi)
        for k in (_norm(nom), noms_ia.cle(nom)):
            if k in tab:
                return tab[k]
        k = noms_ia.cle(nom)
        vals = list(dict.fromkeys(v for n, v in tab.items() if k in n))
        if len(vals) != 1:
            hits = [aff.get(v, v) for v in vals]
            raise KeyError(f'{"matériau" if quoi == "mat" else "objet"} « {nom} » : {len(vals)} correspondance(s) '
                           f'{hits[:8]}')
        return vals[0]

    def mat(self, nom):
        """index d'un matériau par son nom du jeu, en français ou dans la langue du joueur (exact, sinon partie
        unique du nom)"""
        return self._trouver(nom, 'mat')

    def modele(self, nom):
        return self._trouver(nom, 'obj')

    # ------------------------------------------------------------ blocs
    def put(self, x, y, z, m):
        self.c[(x, y, z)] = m

    def box(self, x0, x1, y0, y1, z0, z1, m):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                for z in range(min(z0, z1), max(z0, z1) + 1):
                    self.c[(x, y, z)] = m

    def clear(self, x0, x1, y0, y1, z0, z1):
        for x in range(min(x0, x1), max(x0, x1) + 1):
            for y in range(min(y0, y1), max(y0, y1) + 1):
                for z in range(min(z0, z1), max(z0, z1) + 1):
                    self.c.pop((x, y, z), None)

    ouverture = clear                   # porte, fenêtre, passage

    def sol(self, x0, x1, y0, y1, z, m):
        self.box(x0, x1, y0, y1, z, z, m)

    def murs(self, x0, x1, y0, y1, z0, z1, m, ep=1):
        """murs creux (épaisseur ep cubes) sur le pourtour du rectangle"""
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                if x < x0 + ep or x > x1 - ep or y < y0 + ep or y > y1 - ep:
                    for z in range(z0, z1 + 1):
                        self.c[(x, y, z)] = m

    def fenetres(self, x0, x1, y0, y1, z0, h, larg=2, pas=6, marge=2):
        """fenêtres régulières (larg × h cubes, depuis z0) dans les 4 murs du rectangle"""
        for a in range(x0 + marge, x1 - marge - larg + 2, pas):
            for y in (y0, y1):
                self.clear(a, a + larg - 1, y, y, z0, z0 + h - 1)
        for a in range(y0 + marge, y1 - marge - larg + 2, pas):
            for x in (x0, x1):
                self.clear(x, x, a, a + larg - 1, z0, z0 + h - 1)

    def pignon(self, x0, x1, y0, y1, z0, m):
        """29/11 : mur triangulaire sous un toit « ^ » à 45° (1 cube de haut par cube) : rectangle de base
        x0..x1 × y0..y1 (l'un des deux de largeur 1 = le plan du pignon), rangée z0, puis rétréci d'un cube de
        chaque côté à chaque rangée"""
        long_x = (x1 - x0) >= (y1 - y0)
        a0, a1 = (x0, x1) if long_x else (y0, y1)
        k = 0
        while a0 + k <= a1 - k:
            for a in range(a0 + k, a1 - k + 1):
                for c in (range(y0, y1 + 1) if long_x else range(x0, x1 + 1)):
                    self.c[(a, c, z0 + k) if long_x else (c, a, z0 + k)] = m
            k += 1

    def toit_2pans(self, x0, x1, y0, y1, z, m, axe='x', debord=1, pignon=None):
        """toit à 2 pans en escalier ; faîtage parallèle à `axe` ('x' : est-ouest) ; pignons pleins (pignon=matériau
        des murs, sinon m) ; pente 1 cube de haut par cube"""
        pignon = pignon or m
        if axe == 'x':
            a0, a1, b0, b1 = x0, x1, y0, y1
        else:
            a0, a1, b0, b1 = y0, y1, x0, x1
        half = (b1 - b0) // 2
        for k in range(half + 1 + debord):
            zz = z + k - debord
            lo, hi = b0 - debord + k, b1 + debord - k
            if lo > hi:
                break
            for a in range(a0 - debord, a1 + debord + 1):
                for bb in (lo, hi):
                    p = (a, bb, zz) if axe == 'x' else (bb, a, zz)
                    self.c[p] = m
            if zz >= z:                                 # pignons : remplissage sous le toit, aux deux bouts
                for bb in range(max(lo, b0), min(hi, b1) + 1):
                    for a in (a0, a1):
                        p = (a, bb, zz) if axe == 'x' else (bb, a, zz)
                        self.c.setdefault(p, pignon)
        if (b1 - b0) % 2 == 1:                          # largeur paire : faîtage de 2 cubes
            zz = z + half + 1 - debord
            for a in range(a0 - debord, a1 + debord + 1):
                for bb in (b0 + half, b0 + half + 1):
                    p = (a, bb, zz) if axe == 'x' else (bb, a, zz)
                    self.c[p] = m

    def toit_4pans(self, x0, x1, y0, y1, z, m, debord=1):
        """toit à 4 pans en escalier (pyramide tronquée)"""
        x0, x1, y0, y1 = x0 - debord, x1 + debord, y0 - debord, y1 + debord
        k = 0
        while x0 + k <= x1 - k and y0 + k <= y1 - k:
            for x in range(x0 + k, x1 - k + 1):
                for y in range(y0 + k, y1 - k + 1):
                    if x in (x0 + k, x1 - k) or y in (y0 + k, y1 - k) or x0 + k + 1 > x1 - k - 1 \
                            or y0 + k + 1 > y1 - k - 1:
                        self.c[(x, y, z + k)] = m
            k += 1

    def escalier(self, x, y, z, d, hauteur, m, larg=2):
        """escalier plein qui monte de `hauteur` cubes dans la direction d (ex. b.N), largeur larg vers la droite"""
        dx, dy = d
        rx, ry = (dy, -dx)                              # à droite de la montée
        for k in range(hauteur):
            for w in range(larg):
                px, py = x + dx * k + rx * w, y + dy * k + ry * w
                for zz in range(z, z + k + 1):
                    self.c[(px, py, zz)] = m

    def obj(self, nom, x, y, z, face=None, quat=None, decal=(0.0, 0.0, 0.0)):
        """objet du jeu posé sur le cube (x, y, z) ; face = direction où il regarde (b.N, b.S, b.E, b.O).
        quat : rotation COMPLÈTE (x, y, z, w) en axes du jeu (x est, y haut, z nord), ex. batir.quat_incline(...)
        pour un objet penché (mur en toit…) ; decal : décalage fin (est, haut, nord) en mètres de l'origine de
        l'objet par rapport au centre du dessous du cube"""
        self.objets[(x, y, z)] = self.modele(nom)
        self.c.pop((x, y, z), None)
        if face:
            self.sens.add((x + face[0], y + face[1], z))
        if quat is not None or any(decal):
            self.fins = getattr(self, 'fins', {})
            self.fins[(x, y, z)] = (quat, decal)

    # ------------------------------------------------------------ toits du jeu (pièces de construction)
    def pan_toit(self, x0, y0, z0, orient, m, item, passer=()):
        """VRAI pan de toit du jeu (pièce « pan droit » 6a7a8d40, décodée le 19/11 sur des toits posés) :
        boîte 9 (pente) × 9 (haut) × 8 (long) voxels, coin minimum (x0, y0, z0) en cubes (x est, y nord, z haut) ;
        orient 2 : monte vers l'est (+x), 0 : vers l'ouest, 1 : vers le nord (+y), 3 : vers le sud (1 / 3 : pente le
        long du nord, longueur le long de l'est). Écrit la ligne diagonale de voxels (1 voxel d'épaisseur, pente
        45°, densité 0, comme le jeu) en matériau m et mémorise la pièce (type = itemId du bloc, cf. item_bloc).
        passer : cubes (x, y, z) à ne pas écrire (ex. débord qui traverserait un pignon voisin)."""
        long_x = orient in (1, 3)
        for i in range(9):                              # i : position le long de la pente
            h = z0 + (i if orient in (1, 2) else 8 - i)
            for j in range(8):                          # j : position le long du faîtage
                p = (x0 + j, y0 + i, h) if long_x else (x0 + i, y0 + j, h)
                if p not in passer:
                    self.c[p] = m
        size = (8, 9, 9) if long_x else (9, 9, 8)       # (est, haut, nord) en voxels
        extra = '09000000' if orient in (2, 3) else '08080000'   # octets 16–19 relevés sur les pans du jeu
        raw = '6a7a8d40' + struct.pack('<I', item).hex() + '00000000' + bytes(size).hex() + '%02x' % orient + extra
        self.pieces = getattr(self, 'pieces', [])
        self.pieces.append(((x0, y0, z0), size, raw))

    # ------------------------------------------------------------ sortie
    def construire(self, fichier, categorie='Constructions', icone='🏠', rendu=True, log=print):
        """écrit compagnon/plans/<fichier>.vox et .ecplan (+ copie dans la liste MagicaVoxel), l'entrée de
        bibliothèque et <fichier>_facades.png (façades S, E, N, O + dessus) ; renvoie le plan"""
        used = sorted(set(self.objets.values()))
        assert len(V.MATERIALS) + len(used) + 1 <= 255, f'trop de sortes d\'objets ({len(used)})'
        c = dict(self.c)
        for p, t in self.objets.items():
            c[p] = len(V.MATERIALS) + used.index(t) + 1
        for p in self.sens:
            if p not in c:
                c[p] = len(V.MATERIALS) + len(used) + 1
        mn = [min(p[i] for p in c) for i in range(3)]
        if min(mn) < 0:                                 # MagicaVoxel : coordonnées >= 0
            c = {(x - mn[0], y - mn[1], z - mn[2]): v for (x, y, z), v in c.items()}
        colors = {t: rgb for rgb, t in V.object_colors(self.cat).items()}
        mv = os.path.join(PLANS, fichier + '.vox')
        V.write_vox(mv, c, extra=[colors[t] for t in used] + [V.DIR_COLOR])
        pl = V.to_plan(mv, self.nom, 1, log=log, catalog=self.cat)
        fins = getattr(self, 'fins', {})
        if fins:                                    # rotations complètes / décalages fins (objets penchés)
            import transform
            VQ = transform.VQ
            mnp = [min(p[i] for p in c) for i in range(3)]
            sh = [min(0, m) for m in mn]
            for (x, y, z), (q, dec) in fins.items():
                t = self.objets[(x, y, z)]
                X, Y, Z = x - sh[0] - mnp[0], y - sh[1] - mnp[1], z - sh[2] - mnp[2]
                e = next((e for e in pl['entities'] if e['template'] == t and e['u'][0] == int((X + 0.5) * VQ)
                          and e['u'][2] == int((Y + 0.5) * VQ)), None)
                if e is None:
                    raise ValueError(f'objet fin introuvable dans le plan : {self.cat[t]["nom"]} {(x, y, z)}')
                if q is not None:
                    e['rot'] = transform.quat_encode(q, bytes.fromhex(e['rot'])[4]).hex()
                e['u'] = [int((X + 0.5) * VQ + dec[0] * 2 * VQ), int(Z * VQ + dec[1] * 2 * VQ),
                          int((Y + 0.5) * VQ + dec[2] * 2 * VQ)]
        for (x, y, z), size, raw in getattr(self, 'pieces', []):   # pièces de construction (toits du jeu)
            pl.setdefault('pieces', []).append({'min': [x - mn[0], z - mn[2], y - mn[1]], 'size': list(size),
                                                'raw': raw})
        plans.save(pl, os.path.join(PLANS, fichier + '.ecplan'))
        for d in glob.glob(os.path.join(ROOT, 'MagicaVoxel', '*', 'vox')):
            shutil.copy2(mv, os.path.join(d, fichier + '.vox'))
        lp = os.path.join(PLANS, 'bibliotheque.json')
        try:
            lib = json.load(open(lp, encoding='utf-8'))
        except (OSError, ValueError):
            lib = {'plans': {}}
        lib.setdefault('plans', {})[fichier + '.ecplan'] = {'categorie': categorie, 'icone': icone}
        tmp = lp + '.tmp'
        json.dump(lib, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(tmp, lp)
        if rendu:
            elevations(self, os.path.join(PLANS, fichier + '_facades.png'))
            rendu_iso(pl, os.path.join(PLANS, fichier + '_3d.png'))
        sx, sy, sz = pl['size']
        log(f'« {self.nom} » : {sx / 2:g} × {sz / 2:g} m au sol, {sy / 2:g} m de haut, {len(self.c)} cubes, '
            f'{len(pl["entities"])} objets -> {fichier}.ecplan')
        try:            # 22/11 : le joueur niveau ~20 -> signaler tout bloc / objet au-dessus de son niveau
            import niveaux
            hors = [x for x in niveaux.controle(pl) if x[3] in ('limite', 'trop haut', '?')]
            log(f'NIVEAU {niveaux.NIVEAU_JOUEUR} : ' + ('tout est accessible' if not hors else
                '; '.join(f'{s.upper()} T{p if p is not None else "?"} {nom} ×{n}' for nom, n, p, s in hors)))
        except Exception as ex:
            log(f'(contrôle de niveau impossible : {ex!r})')
        return pl


def rendu_png(pl, path, vues=(0, 2)):
    """rendu hors écran (vue rapide de l'appli, cubes seulement) : une image par vue, côte à côte"""
    import tkinter as tk
    import vue3d
    root = tk.Tk()
    root.withdraw()
    try:
        imgs = []
        for vue in vues:
            cv = tk.Canvas(root, width=1000, height=760, bg='#1f232a')
            v = vue3d.RasterView(cv)
            cu, en, sz = vue3d.cubes(pl, 0)
            v.set_scene(cu, en, sz, view=vue)
            k = max(2, min(24, int(1500 / (sz[0] + sz[2] + 1.5 * sz[1]))))    # zoom selon la taille
            if k > v.k:
                v._set_k(k)
                v.fit_k = v.k
                W_, H_ = v._wh()
                v.ox, v.oy = W_ // 2, H_ // 2
                v.redraw()
            imgs.append(v.img)
        W = sum(i.width() for i in imgs)
        H = max(i.height() for i in imgs)
        out = tk.PhotoImage(master=root, width=W, height=H)
        x = 0
        for i in imgs:
            out.tk.call(out, 'copy', i, '-to', x, 0)
            x += i.width()
        out.write(path, format='png')
    finally:
        root.destroy()


def _png(path, w, h, rows):
    """PNG RGB minimal (rows : liste de bytes de 3*w octets)"""
    import struct
    import zlib
    raw = b''.join(b'\x00' + r for r in rows)
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def elevations(ch, path, px=None):
    """planche de contrôle à plat : façades sud, est, nord, ouest et vue de dessus (cube le plus proche, assombri
    avec la profondeur ; objets en magenta, ouvertures = fond). ch : Chantier."""
    cubes = dict(ch.c)
    OBJ = (230, 60, 200)
    for p in ch.objets:
        cubes[p] = 0
    xs, ys, zs = ([p[i] for p in cubes] for i in range(3))
    x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    W_, D_, H_ = x1 - x0 + 1, y1 - y0 + 1, z1 - z0 + 1
    px = px or max(4, min(16, 900 // max(W_, D_, H_)))
    col = lambda m: OBJ if m == 0 else V.MATERIALS[m - 1][2]  # noqa: E731
    BG, GAP = (31, 35, 42), 2 * px

    def view(nu, nv, depth, get):
        img = [[BG] * nu for _ in range(nv)]
        for u in range(nu):
            for v in range(nv):
                for d in range(depth):
                    m = get(u, v, d)
                    if m is not None:
                        f = max(0.45, 1 - 0.6 * d / max(depth, 1))
                        img[v][u] = tuple(int(c * f) for c in col(m))
                        break
        return img
    g = cubes.get
    views = [  # (titre, image) ; v = 0 en haut
        view(W_, H_, D_, lambda u, v, d: g((x0 + u, y0 + d, z1 - v))),            # sud (regard vers le nord)
        view(D_, H_, W_, lambda u, v, d: g((x1 - d, y0 + u, z1 - v))),            # est
        view(W_, H_, D_, lambda u, v, d: g((x1 - u, y1 - d, z1 - v))),            # nord
        view(D_, H_, W_, lambda u, v, d: g((x0 + d, y1 - u, z1 - v))),            # ouest
        view(W_, D_, H_, lambda u, v, d: g((x0 + u, y1 - v, z1 - d))),            # dessus (nord en haut)
    ]
    Wt = sum(len(im[0]) * px + GAP for im in views) + GAP
    Ht = max(len(im) * px for im in views) + 2 * GAP
    canvas = [[BG] * Wt for _ in range(Ht)]
    ox = GAP
    for im in views:
        for v, row in enumerate(im):
            for u, c in enumerate(row):
                for yy in range(px):
                    r = canvas[GAP + v * px + yy]
                    for xx in range(px - (1 if px > 4 else 0)):
                        r[ox + u * px + xx] = c
        ox += len(im[0]) * px + GAP
    _png(path, Wt, Ht, [bytes(b for c in row for b in c) for row in canvas])
    return path


def place_libre(pl, zone='base02', h_max=26, marge=1, eviter=(), log=print):
    """coin (x, y, z) monde pour coller `pl` (ancre = coin du modèle) : emprise + marge sans blocs construits ni
    objets (5 m au-dessus des objets), au plus bas ; y = juste au-dessus du plus haut voxel de l'emprise.
    eviter : liste de (x0, z0, x1, z1) monde à ne pas toucher. Lecture seule du monde."""
    import entites
    import copier
    data = open(_mondes0()[0], 'rb').read()
    WX, _, WZ = pl['size']
    w = copier.World(data)
    zn = next(z for z in w.zones if z.name == zone)
    X0, Z0, NX, NZ = zn.mn[0], zn.mn[2], zn.mx[0] - zn.mn[0], zn.mx[2] - zn.mn[2]
    top = [[0] * NZ for _ in range(NX)]
    for i in range(NX):
        for j in range(NZ):
            for y in range(1725, 1684, -1):
                v = w.get((X0 + i, y, Z0 + j))
                if v is None or v[0]:
                    top[i][j] = y - 1684
                    break
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
    for s in ec.sections:
        for g in s['groups']:
            for r in g['records']:
                wx, wy, wz = entites.to_world(g['cell'], entites.get_local(r))
                vx, vz, vy = int(wx * 2) - X0, int(wz * 2) - Z0, int(wy * 2) - 1684 + 10
                for i in range(vx - 4, vx + 5):
                    for j in range(vz - 4, vz + 5):
                        if 0 <= i < NX and 0 <= j < NZ:
                            top[i][j] = max(top[i][j], vy)
    for x0, z0, x1, z1 in eviter:
        for i in range(max(0, x0 - X0), min(NX, x1 - X0 + 1)):
            for j in range(max(0, z0 - Z0), min(NZ, z1 - Z0 + 1)):
                top[i][j] = 99
    regions = []                     # plan avec pièces (toits…) : il doit tenir DANS la région d'une base de la
    if pl.get('pieces'):             # section snapping (256 voxels depuis son origine), sinon pièces refusées
        import snapping
        sn = snapping.Snapping(entites.unpack_block(entites.section_block(data, 'snapping'))[1])
        regions = [(b_['ox'] * 128, b_['oz'] * 128) for b_ in sn.bases]
    best = None
    for i in range(0, NX - WX - 2 * marge + 1):
        for j in range(0, NZ - WZ - 2 * marge + 1):
            if regions and not any(rx <= X0 + i + marge and X0 + i + marge + WX <= rx + 256 and
                                   rz <= Z0 + j + marge and Z0 + j + marge + WZ <= rz + 256 for rx, rz in regions):
                continue
            h = max(max(top[ii][j:j + WZ + 2 * marge]) for ii in range(i, i + WX + 2 * marge))
            if h <= h_max and (best is None or h < best[0]):
                best = (h, i + marge, j + marge)
    if best is None:
        raise ValueError('aucune place libre assez grande')
    h, i, j = best
    dest = (X0 + i, 1684 + h, Z0 + j)
    log(f'place libre : {dest} ({h / 2:g} m au-dessus du sol de la base)')
    return dest


def preparer_destination(fichier, dest, rotation=0, nom=None):
    """mémorise la destination du plan (« Recoller au même endroit » de l'appli)"""
    import datetime
    p = os.path.join(ROOT, 'compagnon', 'derniere_destination.json')
    ld = json.load(open(p, encoding='utf-8'))
    ld.setdefault('world0', {}).setdefault('plans', {})[fichier + '.ecplan'] = {
        'dest': list(dest), 'rotation': rotation, 'plan': (nom or fichier) + ' (emplacement préparé)',
        'date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
    tmp = p + '.tmp'
    json.dump(ld, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


# ---------------------------------------------------------------- rendu 3D (vue détaillée de l'appli, objets compris)
class Rec:
    def __init__(self, w, h):
        self.w, self.h, self.polys = w, h, []

    def winfo_width(self):
        return self.w

    def winfo_height(self):
        return self.h

    def delete(self, *a):
        self.polys = []

    def create_polygon(self, *pts, fill='#888888', outline=None, **k):
        self.polys.append((pts, fill, outline))
        return len(self.polys)

    def create_line(self, *a, **k):
        return 0

    def create_text(self, *a, **k):
        return 0


def hexrgb(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def rasterize(rec, path):
    W, H = rec.w, rec.h
    img = [[(31, 35, 42)] * W for _ in range(H)]
    for pts, fill, outline in rec.polys:            # ordre de dessin = ordre du peintre de l'appli
        xs, ys = pts[0::2], pts[1::2]
        n = len(xs)
        col = hexrgb(fill)
        for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
            yc = y + 0.5
            cross = []
            for i in range(n):
                x1, y1, x2, y2 = xs[i], ys[i], xs[(i + 1) % n], ys[(i + 1) % n]
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    cross.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            cross.sort()
            for a, b in zip(cross[0::2], cross[1::2]):
                row = img[y]
                for x in range(max(0, int(a + 0.5)), min(W, int(b + 0.5))):
                    row[x] = col
    _png(path, W, H, [bytes(v for c in row for v in c) for row in img])




def rendu_iso(pl, path, vue=0, W=1000, H=700):
    """PNG de la vue détaillée de l'appli (vue3d.draw_iso) : cubes ET objets avec leur rotation complète"""
    import vue3d
    cu, en, sz = vue3d.cubes(pl, 0)
    rec = Rec(W, H)
    vue3d.draw_iso(rec, cu, en, sz, view=vue)
    rasterize(rec, path)
    return path


def vue_photo(pl, photo, fichier, titre=None):
    """page 3D (objets en images, rotation complète) ouverte sur le point de vue d'une photo, interface masquée :
    photo = (œil est, haut, nord, cible est, haut, nord, angle vertical °), en m dans le repère du PLAN (coin de la
    boîte du modèle). À ouvrir dans le navigateur intégré (fenêtre 1280 × 720) pour comparer avec la photo."""
    import vue3d
    path = os.path.join(ROOT, 'analyse', 'tmp', fichier + '_photo.html')
    vue3d.write_html(pl, 0, path, title=titre or pl.get('name'), photo=list(photo))
    return path
