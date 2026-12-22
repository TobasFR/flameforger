"""17/12 : PINCEAU DE TERRAIN, code maison (rien de repris d'un autre mod).

Outils : Monter (ajoute de la terre : boule de rayon 1 à 5 m sous la visée), Creuser (retire), Aplanir (met la zone à
la hauteur du point visé), Lisser (adoucit les bosses en jouant sur la densité), Peindre (change la matière du terrain
sans changer sa forme), Pipette (lit la matière visée).
Modes : « Créatif » (gratuit) et « Pinceau » (ressources prises dans les coffres de la base, comme le collage ; ce qui
est creusé est rendu aux coffres).

Fonctionnement (AUCUNE modification de la DLL) :
  1. capture EN DIRECT de la boîte autour du point visé (FFCAP1 -> valeurs u16 = (densité << 8) | matériau) ;
  2. calcul ici des nouvelles valeurs (fonction pure calculer(), testée sans jeu) ; seules les cases qui changent sont
     écrites, le reste = 0xFFFF (garder) ;
  3. commande .ffp (FFPLAN1 + FFRES1 / FFREN1 en mode Pinceau) : le mod lit l'existant, écrit le fichier
     d'annulation et pose -> « Annuler » remet le terrain d'avant (et les ressources) comme pour un collage.
Matières de terrain = index < 128 de la table du jeu (densité 0..255, surface lissée) ; les matières de construction
(index >= 128) ne sont JAMAIS touchées (ni creusées ni repeintes). Peindre / Monter : matières du niveau du joueur
seulement (tools/niveaux.py).
Réglages : compagnon/pinceau_terrain.json (outil, rayon, matière, mode, actif) ; case « Pinceau de terrain » des
Paramètres (fantome_reglages.json, clé pinceau_terrain, DÉCOCHÉE par défaut).
"""
import collections
import glob
import json
import math
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_RACINE = os.path.dirname(HERE)
ETAT = os.path.join(_RACINE, 'compagnon', 'pinceau_terrain.json')
GARDER = 0xFFFF
OUTILS = ['monter', 'creuser', 'aplanir', 'lisser', 'peindre', 'pipette']
NOMS_OUTILS = {'monter': 'Monter', 'creuser': 'Creuser', 'aplanir': 'Aplanir', 'lisser': 'Lisser',
               'peindre': 'Peindre', 'pipette': 'Pipette'}
RAYONS = [1, 2, 3, 4, 5]                      # m
MODES = ['creatif', 'coffres']
NOMS_MODES = {'creatif': 'Créatif', 'coffres': 'Pinceau (coffres)'}
DEFAUT = {'actif': False, 'outil': 'monter', 'rayon': 2, 'materiau': None, 'mode': 'creatif', 'camera': True, 'souris': False}
# 17/12 (2) : caméra « un peu vue du dessus » pendant le mode Terrain (vue_dessus.py, ce cran-là)
HAUTEUR_CAMERA = 30.0
MATIERE_VISEE = 'Matière du terrain visé'
# matières de terrain qui ne sont pas du « sol » (végétal, eau, objets…) : jamais proposées pour Monter / Peindre
PAS_DU_SOL = {32, 47, 52, 53, 54, 55, 57, 90, 91, 93}
MARGE_PILE = 0.9                             # pile rendue : on reste sous 90 % de la taille de pile du jeu


def _tr(texte):
    """morceau du message traduit ici (le message entier, avec « ; », serait mal découpé par langue.tr)"""
    try:
        import langue
        return langue.tr(texte)
    except Exception:
        return texte


# ------------------------------------------------------------------ réglages
def voulu(fichier_reglages=None):
    """case « Pinceau de terrain » des Paramètres (DÉCOCHÉE par défaut)"""
    f = fichier_reglages or os.path.join(_RACINE, 'compagnon', 'fantome_reglages.json')
    try:
        return bool(json.load(open(f, encoding='utf-8')).get('pinceau_terrain', False))
    except (OSError, ValueError):
        return False


_allume = [0.0, False]


def allume(cache=0.25):
    """mode Terrain allumé (case cochée ET état actif) ; relu au plus 4 fois / s (lu à chaque tour des raccourcis)"""
    import time as _t
    if _t.time() - _allume[0] > cache:
        _allume[:] = [_t.time(), voulu() and etat()['actif']]
    return _allume[1]


def etat(fichier=None):
    e = dict(DEFAUT)
    try:
        e.update(json.load(open(fichier or ETAT, encoding='utf-8')))
    except (OSError, ValueError):
        pass
    if e['outil'] not in OUTILS:
        e['outil'] = 'monter'
    if e['mode'] not in MODES:
        e['mode'] = 'creatif'
    try:
        e['rayon'] = min(5, max(1, int(e['rayon'])))
    except (TypeError, ValueError):
        e['rayon'] = 2
    return e


def ecrire_etat(fichier=None, **kw):
    e = etat(fichier)
    e.update(kw)
    f = fichier or ETAT
    os.makedirs(os.path.dirname(f), exist_ok=True)
    json.dump(e, open(f + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(f + '.tmp', f)
    _allume[0] = 0.0                                   # relu au prochain appel
    return e


# ------------------------------------------------------------------ matières
_mats = None


def _items_blocs():
    """{guid de matériau: itemId du bloc}. 20/12 : items_blocs.json est supprimé quand les données du jeu sont refaites
    (et absent d'une installation neuve) -> batir le recrée s'il manque ; un résultat vide n'est jamais gardé"""
    import batir
    if not batir._ITEMS_BLOCS:
        batir._ITEMS_BLOCS = batir._items_blocs_charger() or None
    return batir._ITEMS_BLOCS or {}


def matieres(niveau=None, mode='coffres'):
    """matières de terrain proposées : [(index, nom, itemId du bloc ou None)], triées par nom.
    Mode Pinceau (coffres) : seulement celles du niveau du joueur (palier du bloc <= palier_max) et du « sol ».
    17/12 (demande : « en mode créatif il faut avoir toutes les matières ») : Créatif = TOUTES les matières de terrain."""
    global _mats
    if mode == 'creatif':
        return sorted(((m, n, i) for m, (n, i) in toutes_matieres().items()), key=lambda x: x[1].lower())
    if _mats is not None and niveau is None:
        return _mats
    import niveaux
    import vers_shroudforge as vs
    d = json.load(open(os.path.join(HERE, 'data', 'objets_jeu.json'), encoding='utf-8'))['materiaux']
    ib = _items_blocs()
    table = vs.table_materiaux()
    pmax = niveaux.palier_max(niveau)
    out = []
    for g, v in d.items():
        m = table.get(g)
        if m is None or m == 0 or m >= 128 or m in PAS_DU_SOL or v.get('construction'):
            continue
        iid = ib.get(g)
        p = niveaux.palier_item(iid) if iid else None
        if p is None or p > pmax:
            continue
        out.append((m, v['nom'], int(iid)))
    out.sort(key=lambda x: x[1].lower())
    if niveau is None and out:
        _mats = out
    return out


def toutes_matieres():
    """{index: (nom, itemId ou None)} de toutes les matières de terrain (< 128), pour la pipette et les coffres"""
    import vers_shroudforge as vs
    d = json.load(open(os.path.join(HERE, 'data', 'objets_jeu.json'), encoding='utf-8'))['materiaux']
    ib = _items_blocs()
    out = {}
    for g, m in vs.table_materiaux().items():
        if 0 < m < 128 and g in d and not d[g].get('construction'):
            iid = ib.get(g)
            out[m] = (d[g]['nom'], int(iid) if iid else None)
    return out


# ------------------------------------------------------------------ mode Terrain : raccourcis et barre (17/12 (2))
def choix_matieres(mode):
    """matières de la barre du bas : [(index ou None, nom, itemId ou None)] ; None = « Matière du terrain visé »"""
    return [(None, MATIERE_VISEE, None)] + list(matieres(mode=mode))


def voisin(liste, courant, sens):
    """élément suivant (+1) / précédent (-1) de la liste, en boucle ; courant absent -> le premier"""
    if not liste:
        return courant
    try:
        i = liste.index(courant)
    except ValueError:
        return liste[0]
    return liste[(i + sens) % len(liste)]


def changer(cle, sens, fichier=None):
    """raccourcis du mode Terrain : outil / taille / matière suivant(e) ou précédent(e) ; renvoie l'état écrit"""
    e = etat(fichier)
    if cle == 'outil':
        return ecrire_etat(fichier, outil=voisin(OUTILS, e['outil'], sens))
    if cle == 'rayon':
        return ecrire_etat(fichier, rayon=min(RAYONS[-1], max(RAYONS[0], e['rayon'] + sens)))
    if cle == 'materiau':
        ms = [m for m, _n, _i in choix_matieres(e['mode'])]
        return ecrire_etat(fichier, materiau=voisin(ms, e['materiau'], sens))
    raise ValueError(cle)


def fenetre(n_total, i, n=9):
    """début de la tranche de `n` cases montrée dans la barre, centrée sur la case `i`"""
    if n_total <= n:
        return 0
    return max(0, min(n_total - n, i - n // 2))


# ------------------------------------------------------------------ calcul (pur, testé sans jeu)
def rayon_voxels(rayon_m):
    return max(1, int(round(float(rayon_m) * 2)))        # une case = 0,5 m


def boite(centre, rv):
    """boîte capturée autour du centre (voxels) : rayon + 1 case de marge"""
    lo = tuple(c - rv - 1 for c in centre)
    hi = tuple(c + rv + 1 for c in centre)
    return lo, hi


def _dens(v):
    return (v >> 8) & 0xFF


def _mat(v):
    return v & 0xFF


def _terrain(v):
    """case de terrain (ou air) : modifiable ; une matière de construction (>= 128) ne l'est jamais"""
    return _mat(v) < 128


def _val(m, d):
    d = int(max(0, min(255, round(d))))
    return 0 if d == 0 else (d << 8) | m


def nouveau_geste():
    """22/12 (4) clic gauche maintenu en glissant : un GESTE = plusieurs coups le long du trajet. Chaque case est
    recalculée depuis sa valeur du DÉBUT du geste, avec le poids le plus fort qu'elle a reçu (jamais 2 passages qui
    s'additionnent) ; Aplanir garde la hauteur du 1er coup ; les ressources se comptent sur le total du geste"""
    return {'orig': {}, 'poids': {}, 'y0': None, 'bilan': collections.Counter(), 'net': collections.Counter(),
            'noms': [], 'cases': 0}


def calculer(outil, o, d, vals, centre, rv, materiau=None, centres=None, geste=None):
    """-> ({(x, y, z): nouvelle valeur} des cases qui changent, Counter {matériau: densité ajoutée (+) / retirée (-)}).
    o, d, vals : capture (origine, tailles, valeurs ordre x puis y puis z) ; centre : case visée ; rv : rayon en cases ;
    materiau : index de la matière à poser (Monter, Peindre, Aplanir / Lisser pour les cases neuves) ou None = celle du
    terrain voisin. 22/12 (4) : centres = plusieurs cases visées (trajet de la souris, la boule de chacune) ;
    geste = nouveau_geste() partagé par les coups d'un même glissé."""
    dx, dy, dz = d
    centres = list(centres or [centre])
    if hasattr(vals, 'tolist'):             # 22/12 (4) : tableau numpy (morceaux) -> entiers Python (sinon la
        vals = vals.tolist()                # soustraction des densités déborde en uint16 : ressources fausses)

    def actuel(x, y, z):
        i = (x - o[0]) + dx * ((y - o[1]) + dy * (z - o[2]))
        return vals[i]

    orig_ = geste['orig'] if geste else {}
    poids_ = geste['poids'] if geste else {}

    def get(x, y, z):                       # valeur de départ (début du geste)
        v = orig_.get((x, y, z))
        return actuel(x, y, z) if v is None else v

    def dedans(x, y, z):
        return 0 <= x - o[0] < dx and 0 <= y - o[1] < dy and 0 <= z - o[2] < dz

    sol = collections.Counter(_mat(v) for v in vals if 0 < _mat(v) < 128 and _dens(v) > 0)
    voisin = sol.most_common(1)[0][0] if sol else 1
    pose = materiau if materiau else voisin
    neuf, bilan = {}, collections.Counter()

    def mettre(p, ancien, nouveau):
        if nouveau == ancien:
            return
        neuf[p] = nouveau
        if _dens(ancien) and _mat(ancien):
            bilan[_mat(ancien)] -= _dens(ancien)
        if _dens(nouveau) and _mat(nouveau):
            bilan[_mat(nouveau)] += _dens(nouveau)

    def mat_voisins(x, y, z):
        c = collections.Counter()
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                for e in (-1, 0, 1):
                    if dedans(x + a, y + b, z + e):
                        v = get(x + a, y + b, z + e)
                        if 0 < _mat(v) < 128 and _dens(v) > 0:
                            c[_mat(v)] += 1
        return c.most_common(1)[0][0] if c else pose

    # 1) poids de chaque case : le plus fort des centres (1 dans la boule, 0 dehors, bord adouci) ; Aplanir : dans
    #    le plan (x, z), sur la hauteur du centre ± rv ; cible = hauteur du centre
    poids, cible_y = {}, {}
    for cx, cy, cz in centres:
        for z in range(cz - rv, cz + rv + 1):
            for y in range(cy - rv, cy + rv + 1):
                for x in range(cx - rv, cx + rv + 1):
                    if outil == 'aplanir':
                        dist = math.sqrt((x - cx) ** 2 + (z - cz) ** 2)
                    else:
                        dist = math.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2)
                    b = max(0.0, min(1.0, rv + 0.5 - dist))
                    if b > poids.get((x, y, z), 0.0):
                        poids[(x, y, z)] = b
                        cible_y[(x, y, z)] = cy
    # 2) chaque case une fois, depuis sa valeur de départ, avec le poids le plus fort (ce coup ou le geste)
    for (x, y, z), b in sorted(poids.items(), key=lambda kv: (kv[0][2], kv[0][1], kv[0][0])):
        if not dedans(x, y, z):
            continue
        p = (x, y, z)
        v_act = actuel(x, y, z)
        if not _terrain(v_act):
            continue
        b = max(b, poids_.get(p, 0.0))
        v = get(x, y, z)
        od, om = _dens(v), _mat(v)
        nv = None
        if outil == 'monter':
            nd = max(od, round(255 * b))
            m = om if (om and od) else pose
            nv = _val(m, nd)
        elif outil == 'creuser':
            if od == 0:
                continue
            nd = min(od, round(255 * (1 - b)))
            nv = _val(om, nd)
        elif outil == 'peindre':
            if od == 0 or om == 0 or not materiau or om == materiau:
                continue
            nv = _val(materiau, od)
        elif outil == 'aplanir':
            cy = geste['y0'] if geste and geste.get('y0') is not None else cible_y[p]
            cible = 255 * max(0.0, min(1.0, cy + 0.5 - y))   # plein sous le point visé, vide au-dessus
            nd = round(od * (1 - b) + cible * b)
            m = om if (om and od) else (materiau or mat_voisins(x, y, z))
            nv = _val(m, nd)
        elif outil == 'lisser':
            s = n = 0
            for a in (-1, 0, 1):
                for bb in (-1, 0, 1):
                    for e in (-1, 0, 1):
                        if dedans(x + a, y + bb, z + e):
                            w2 = get(x + a, y + bb, z + e)
                            s += 255 if not _terrain(w2) else _dens(w2)
                            n += 1
            moy = s / n
            nd = round(od + (moy - od) * b * 0.8)
            if abs(nd - od) < 3:
                nv = v                       # trop peu : la case garde sa valeur de départ
            else:
                m = om if (om and od) else mat_voisins(x, y, z)
                nv = _val(m, nd)
        if nv is None:
            continue
        mettre(p, v_act, nv)
    if geste is not None:                    # ce que le geste a vu : valeur de départ et poids le plus fort
        for p, b in poids.items():
            if dedans(*p) and _terrain(actuel(*p)):
                orig_.setdefault(p, actuel(*p))
                if b > poids_.get(p, 0.0):
                    poids_[p] = b
    return neuf, bilan


def pipette(o, d, vals, point):
    """matière de terrain la plus proche du point visé (en cases, flottant) -> index, ou None ; (None, index) si c'est
    une matière de construction"""
    dx, dy, dz = d
    meilleur, constr = None, None
    for i, v in enumerate(vals):
        if _dens(v) == 0 and _mat(v) < 128:
            continue
        if _mat(v) == 0:
            continue
        x, y, z = o[0] + i % dx, o[1] + (i // dx) % dy, o[2] + i // (dx * dy)
        dist = (x + 0.5 - point[0]) ** 2 + (y + 0.5 - point[1]) ** 2 + (z + 0.5 - point[2]) ** 2
        if _mat(v) < 128:
            if meilleur is None or dist < meilleur[0]:
                meilleur = (dist, _mat(v))
        elif constr is None or dist < constr[0]:
            constr = (dist, _mat(v))
    if meilleur and (constr is None or meilleur[0] <= constr[0]):
        return meilleur[1], None
    return None, (constr[1] if constr else None)


def centre_vise(visee):
    """visée (case[, point en m[, caméra en m]]) -> (case, point, case du centre du pinceau) ; le point visé est à la
    surface : on entre de 10 cm dans le terrain visé"""
    case, point = visee[0], visee[1]
    cam = visee[2] if len(visee) > 2 else None
    if point and cam:
        v_ = [p_ - c_ for p_, c_ in zip(point, cam)]
        n_ = math.sqrt(sum(x * x for x in v_)) or 1.0
        point = tuple(p_ + 0.1 * x / n_ for p_, x in zip(point, v_))
    centre = tuple(int(math.floor(c * 2)) for c in point) if point else tuple(case)
    return case, point, centre


def paquets(visees, rv, limite=48):
    """22/12 (4) : visées d'un glissé -> paquets envoyés chacun en une fois ; la boîte d'un paquet (centres ± rayon)
    reste sous `limite` cases de côté (commande et lecture courtes ; la grande boîte du 22/12 (2) dépassait le délai)"""
    out, cour, lo, hi = [], [], None, None
    for v in visees:
        c = centre_vise(v)[2]
        nlo = c if lo is None else tuple(min(a, b) for a, b in zip(lo, c))
        nhi = c if hi is None else tuple(max(a, b) for a, b in zip(hi, c))
        if cour and any(h - l + 2 * (rv + 1) + 1 > limite for l, h in zip(nlo, nhi)):
            out.append(cour)
            cour, nlo, nhi = [], c, c
        cour.append(v)
        lo, hi = nlo, nhi
    if cour:
        out.append(cour)
    return out


def quantites_geste(geste, bilan):
    """22/12 (4) : à prendre / rendre pour CE coup d'un geste, d'après le total du geste (densités) : un bloc pris
    pour un bout de case n'est pas repris au coup suivant ; geste['net'] = blocs déjà pris (+) / rendus (-)"""
    geste['bilan'].update(bilan)
    prendre, rendre = {}, {}
    for m in set(geste['bilan']) | set(geste['net']):
        q = geste['bilan'][m]
        voulu = math.ceil(q / 255) if q > 0 else -int(-q // 255)
        delta = voulu - geste['net'][m]
        if delta > 0:
            prendre[m] = delta
        elif delta < 0:
            rendre[m] = -delta
        geste['net'][m] = voulu
    return prendre, rendre


def quantites(bilan):
    """densités ajoutées / retirées -> (à prendre {matériau: blocs}, à rendre {matériau: blocs}) ; 255 = un bloc"""
    prendre, rendre = {}, {}
    for m, q in bilan.items():
        if q > 0:
            prendre[m] = math.ceil(q / 255)
        elif q < 0 and -q // 255 > 0:
            rendre[m] = int(-q // 255)
    return prendre, rendre


# ------------------------------------------------------------------ coffres (mode Pinceau)
MAGIC_REN = b'FFREN1\0\0'
_rendus_memo = collections.Counter()       # (type, position, case) -> quantité rendue depuis la sauvegarde lue
_memo_cle = None                           # (sauvegarde, date) à laquelle _rendus_memo se rapporte


def _base_coffres(chemin_monde, centre):
    """(coffres de la base du pinceau (ou de toutes les bases), boîtes FFRES1, types de coffres, nom de la base)"""
    import carte_base
    import regrouper
    zs = carte_base.zones(chemin_monde)
    pos_m = tuple(c / 2 for c in centre)
    z = carte_base.zone_de(zs, pos_m)
    choisies = [x for x in zs if x[0] == z] if z is not None else zs
    if not choisies:
        raise RuntimeError('aucune base dans ce monde : pas de coffres pour le mode Pinceau')
    noms_z = {x[0] for x in choisies}
    tous = regrouper.coffres(chemin_monde)
    types = sorted({c['item'] for c in tous})
    if not types:
        raise RuntimeError('aucun coffre dans ce monde : pas de ressources pour le mode Pinceau')
    dans = [c for c in tous if not c['special'] and carte_base.zone_de(zs, c['pos_m']) in noms_z]
    boites = [(mn[0] / 2, -1000.0, mn[2] / 2, mx[0] / 2, 5000.0, mx[2] / 2) for _n, mn, mx in choisies]
    return dans, boites, types, (z or 'toutes les bases')


def section_prendre(prendre, noms, boites, types):
    import vers_flameforger as vf
    besoins = [(q, noms[m][0], [noms[m][1]]) for m, q in sorted(prendre.items())]
    return vf.octets_ressources(besoins, boites, types)


def rendus(rendre, noms, coffres, centre, memo=None):
    """[(type coffre, position m, rangée, case, itemId, quantité)] : d'abord une pile du même objet (sous 90 % de la
    taille de pile), sinon une case vide ; coffres les plus proches du pinceau d'abord. RuntimeError si pas de place."""
    import regrouper
    memo = _rendus_memo if memo is None else memo
    pos = tuple(c / 2 for c in centre)
    tri = sorted(coffres, key=lambda c: sum((a - b) ** 2 for a, b in zip(c['pos_m'], pos)))
    out = []
    pris_vides = set()
    for m, q in sorted(rendre.items()):
        iid = noms[m][1]
        pile = int((regrouper.pile_max(iid) or 100) * MARGE_PILE)
        reste = q
        for c in tri:                                   # 1) piles du même objet
            for case, it, n, drap, *_r in c['cases']:
                cle = (c['item'], tuple(c['pos_m']), case)
                if it != iid or drap or reste <= 0:
                    continue
                k = min(reste, pile - n - memo[cle])
                if k > 0:
                    out.append((c['item'], tuple(c['pos_m']), case // 8, case % 8, iid, k))
                    memo[cle] += k
                    reste -= k
        for c in tri:                                   # 2) cases vides
            if reste <= 0:
                break
            occ = {cs[0] for cs in c['cases']}
            for case in range(c['capacite'] or 0):
                cle = (c['item'], tuple(c['pos_m']), case)
                if case in occ or cle in pris_vides or reste <= 0:
                    continue
                if memo[cle] and memo.get(('objet',) + cle) != iid:
                    continue                            # déjà remplie par un autre rendu depuis la sauvegarde
                k = min(reste, pile - memo[cle])
                if k <= 0:
                    continue
                out.append((c['item'], tuple(c['pos_m']), case // 8, case % 8, iid, k))
                memo[cle] += k
                memo[('objet',) + cle] = iid
                pris_vides.add(cle)
                reste -= k
        if reste > 0:
            raise RuntimeError(f'plus de place dans les coffres de la base pour {reste} {noms[m][0]}')
    return out


def section_rendre(liste):
    b = MAGIC_REN + struct.pack('<I', len(liste))
    for coffre, pos, ri, ca, iid, q in liste:
        b += struct.pack('<I3dIIII', coffre, *pos, ri, ca, iid, q)
    return b


# ------------------------------------------------------------------ en jeu
def appliquer(visee, outil, rayon_m, materiau=None, mode='creatif', chemin_monde=None, dossier=None, log=print,
              capturer=None, visees=None, geste=None):
    """visee = (case où le jeu poserait, point visé en m[, caméra en m]) -> (texte du résultat, matière lue pour la pipette ou None, cases changées).
    Lève RuntimeError (message pour le joueur) si rien n'est fait. 22/12 (4) : visees = plusieurs visées en un seul
    envoi (trajet de la souris, visee ignorée) ; geste = nouveau_geste() commun aux envois d'un même glissé."""
    import capture_directe as cd
    import vers_flameforger as vf
    dossier = dossier or vf.DOSSIER_FF
    capturer = capturer or cd.capturer
    case, point, centre = centre_vise(visee if not visees else visees[0])
    if outil == 'pipette':
        lo, hi = boite(centre, 2)
        cap = capturer(lo, hi, objets=False, dossier=dossier, delai=15, log=log)
        if cap is None:
            raise RuntimeError('pas de réponse du mod (monde chargé ?)')
        o, d, vals = cap[0], cap[1], cap[2]
        m, constr = pipette(o, d, vals, tuple(c * 2 for c in point) if point else tuple(c + 0.5 for c in case))
        if m is None:
            raise RuntimeError('pas de terrain visé' if constr is None else
                               'matière de construction visée : seul le terrain se prend à la pipette')
        nom = toutes_matieres().get(m, (f'matière {m}', None))[0]
        return f'Pipette : {nom}', m, 0
    rv = rayon_voxels(rayon_m)
    centres = [centre] if not visees else [centre_vise(v_)[2] for v_ in visees]
    if geste is not None and outil == 'aplanir':           # Aplanir : hauteur du 1er coup du geste
        if geste['y0'] is None:
            geste['y0'] = centres[0][1]
        centres = [(c_[0], geste['y0'], c_[2]) for c_ in centres]
    centres = list(dict.fromkeys(centres))
    lo = tuple(min(c_[a] for c_ in centres) - rv - 1 for a in range(3))
    hi = tuple(max(c_[a] for c_ in centres) + rv + 1 for a in range(3))
    cap = capturer(lo, hi, objets=False, dossier=dossier, delai=15, log=log)
    if cap is None:
        raise RuntimeError('pas de réponse du mod (monde chargé ?)')
    o, d, vals = cap[0], cap[1], cap[2]
    if outil in ('monter', 'peindre') and materiau and mode != 'creatif':
        permis = {m for m, _n, _i in matieres()}
        if materiau not in permis:
            raise RuntimeError('matière au-dessus de ton niveau ou pas du sol : choisis-en une autre')
    if outil == 'peindre' and not materiau:
        raise RuntimeError("choisis d'abord la matière à peindre (liste ou Pipette)")
    neuf, bilan = calculer(outil, o, d, vals, centre, rv, materiau, centres=centres, geste=geste)
    if not neuf:
        return f'{NOMS_OUTILS[outil]} : rien à changer ici', None, 0
    net_avant = None
    sections, en_plus = b'', ''
    rendre_liste, prendre, boites, types = [], {}, [], []
    if mode == 'coffres':
        if not chemin_monde:
            raise RuntimeError('sauvegarde du monde inconnue : mode Pinceau impossible')
        noms = toutes_matieres()
        if geste is not None:              # ressources sur le total du geste : chaque bloc compté une fois
            net_avant = collections.Counter(geste['net'])
            prendre, rendre = quantites_geste(geste, bilan)
        else:
            prendre, rendre = quantites(bilan)
        sans_objet = [noms.get(m, (str(m), None))[0] for m in prendre if not noms.get(m, (0, None))[1]]
        if sans_objet:
            raise RuntimeError('pas de bloc à prendre dans les coffres pour : ' + ', '.join(sans_objet))
        rendre = {m: q for m, q in rendre.items() if noms.get(m, (0, None))[1]}
        coffres, boites, types, nom_b = _base_coffres(chemin_monde, centre)
        if prendre:
            sections += section_prendre(prendre, noms, boites, types)
            en_plus += ''.join(' ; ' + _tr(f'pris : {noms[m][0]}') + f' × {q}' for m, q in prendre.items())
        if rendre:
            global _memo_cle
            try:
                cle_ = (chemin_monde, os.path.getmtime(chemin_monde))
            except OSError:
                cle_ = None
            if cle_ != _memo_cle:                     # sauvegarde plus récente : ses piles comptent déjà nos rendus
                _rendus_memo.clear()
                _memo_cle = cle_
            rendre_liste = rendus(rendre, noms, coffres, centre)
            sections += section_rendre(rendre_liste)
            en_plus += ''.join(' ; ' + _tr(f'rendu : {noms[m][0]}') + f' × {q}' for m, q in rendre.items())
    contenu = vf.octets_ffp(neuf)[0] + sections
    nom = f'pinceau-{outil}-{int(time.time() * 1000)}'
    vf.deposer(contenu, nom, dossier)
    r = vf.attendre_resultat(nom, dossier=dossier, delai=60, log=log)
    if not r:
        raise RuntimeError('pas de réponse du mod (monde chargé ?)')
    if not r.startswith('OK'):
        for coffre, pos, ri, ca, _i, q in rendre_liste:   # rien posé : les rendus prévus n'ont pas eu lieu
            _rendus_memo[(coffre, pos, ri * 8 + ca)] -= q
        if geste is not None:              # rien posé : le geste oublie ce coup
            if net_avant is not None:
                geste['net'] = net_avant
                geste['bilan'] -= bilan
        raise RuntimeError(r.replace('ERREUR', '').strip(' :'))
    if geste is not None:
        geste['noms'].append(nom)
        geste['cases'] += len(neuf)
        geste['neuf'] = neuf
    if rendre_liste:
        completer_annulation(nom, rendre_liste, boites, types, dossier)
    return _tr(f'{NOMS_OUTILS[outil]} : {len(neuf)} case(s) changée(s)') + en_plus, None, len(neuf)


def completer_annulation(nom, rendre_liste, boites, types, dossier):
    """ce qui a été rendu aux coffres sera REPRIS par « Annuler » (sinon creuser puis annuler doublerait la terre) :
    section FFRES1 ajoutée au fichier d'annulation que le mod vient d'écrire"""
    import vers_flameforger as vf
    fs = sorted(glob.glob(os.path.join(dossier, 'annulation', f'annuler-{nom}-*.ffp')), key=os.path.getmtime)
    if not fs:
        return False
    tot = collections.Counter()
    for _c, _p, _r, _ca, iid, q in rendre_liste:
        tot[iid] += q
    import noms_jeu
    besoins = [(q, noms_jeu.item_name(iid) or str(iid), [iid]) for iid, q in tot.items()]
    with open(fs[-1], 'ab') as f:
        f.write(vf.octets_ressources(besoins, boites, types))
    return True
