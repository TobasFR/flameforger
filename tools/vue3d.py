"""Vue 3D d'une construction (plan ou copie prête) : cubes de 1 m colorés par matériau.

- cubes(plan, k) : liste de cubes 1 m (2×2×2 voxels) visibles, après rotation de k quarts de tour (horaire).
- draw_iso(canvas, ...) : vue isométrique fixe dans une fenêtre tkinter (option A, par défaut).
- write_html(plan, k, path) : page web interactive (three.js, rotation/zoom à la souris) — option B.
"""
import base64
import struct
import colorsys
import hashlib
import json
import math

CHEST_KINDS = {'a876c00c': 'Coffre en bois', '517714f1': 'Coffre'}


def _inventory(rest, off, n):
    """Liste (nom, quantité) des objets d'un inventaire `03 n` (lecture tolérante : les octets en plus de certains
    objets ne sont pas décodés, on se recale sur l'objet suivant grâce à la base des noms)."""
    import noms_jeu
    out, p, slot = [], off + 2, -1
    while len(out) < n and p + 8 <= len(rest):
        s_, iid, qty = rest[p], struct.unpack_from('<I', rest, p + 1)[0], struct.unpack_from('<H', rest, p + 5)[0]
        name = noms_jeu.item_name(iid)
        if name is None or s_ <= slot:
            # recalage : prochain octet d'emplacement suivi d'un identifiant connu
            q = next((q for q in range(p + 1, min(len(rest) - 7, p + 64))
                      if slot < rest[q] <= slot + 8 and noms_jeu.item_name(struct.unpack_from('<I', rest, q + 1)[0])),
                     None)
            if q is None:
                break
            p = q
            continue
        out.append((name, qty))
        slot = s_
        p += 8
    return out


def entity_info(e, k=0):
    """Infos lisibles d'un objet de plan : nom (base du jeu), type, contenu des coffres, orientation (degrés)."""
    import transform
    import noms_jeu
    rest = bytes.fromhex(e.get('rest', ''))
    info = {'tpl': e.get('template', ''), 'kind': None, 'items': None, 'yaw': 0, 'content': None,
            'game_name': noms_jeu.template_name(e.get('template', '')), 'name': e.get('name')}
    if len(rest) >= 5:
        ctype = rest[1:5].hex()
        if not info['game_name']:
            info['game_name'] = noms_jeu.item_name(struct.unpack_from('<I', rest, 1)[0])
        off = 5 + (8 if rest[0] & 0x08 else 0)
        if len(rest) > off + 1 and rest[off] in (3, 4) and (ctype in CHEST_KINDS or 'coffre' in (info['game_name'] or '').lower()):
            info['kind'] = CHEST_KINDS.get(ctype, 'Coffre')
            info['items'] = rest[off + 1]
            info['content'] = _inventory(rest, off, rest[off + 1])
    try:
        q = transform.quat_decode(bytes.fromhex(e['rot']))
        info['yaw'] = (math.degrees(2 * math.atan2(q[1], q[3])) + 90 * k) % 360
        info['quat'], info['k'] = tuple(q), k          # rotation complète (objets penchés)
    except Exception:
        pass
    info['aabb'] = _aabb(noms_jeu.template_info(info['tpl']))
    return info


def _aabb(ti):
    """boîte d'encombrement réelle (repère de l'objet, m) ; défaut 0,5 m si inconnue ou nulle ; 15 cm minimum"""
    if not ti or 'min' not in ti or all(abs(a - b) < 0.01 for a, b in zip(ti['min'], ti['max'])):
        return [-0.25, 0.0, -0.25], [0.25, 0.5, 0.25], False
    mn, mx = list(ti['min']), list(ti['max'])
    for i in range(3):
        if mx[i] - mn[i] < 0.15:
            c = (mx[i] + mn[i]) / 2
            mn[i], mx[i] = c - 0.075, c + 0.075
    return mn, mx, True


CATEGORIES = [   # (mots-clés du nom, couleur, libellé) : la catégorie du jeu vaut presque toujours « BuildTools »
    (('coffre', 'malle', 'caisse', 'armoire', 'étagère', 'tonneau', 'baril', 'panier'), '#ff9d3a', 'rangement'),
    (('établi', 'four', 'fourneau', 'forge', 'enclume', 'métier', 'alambic', 'chaudron', 'bureau', 'table de',
      'atelier', 'scie', 'fuseau', 'rouet', 'tisserand', 'tonnelier', 'scierie', 'moulin', 'tannerie', 'presse', 'mortier', 'kit', 'station', 'fonderie'), '#5ab0ff',
     'artisanat'),
    (('lit', 'matelas', 'couchette', 'hamac'), '#c48cff', 'lits'),
    (('lanterne', 'torche', 'lampe', 'bougie', 'chandelier', 'brasero', 'feu', 'lustre', 'lumière'), '#ffe45a',
     'éclairage'),
    (('mur en bois', 'mât de drapeau', 'poteau', 'support simple', 'entretoise', 'échafaudage', 'rampe',
      'main courante', 'promenade', 'échelle', 'auvent', 'bâche', 'porte', 'trappe', 'herse', 'portail'), '#b07a45',
     'charpente, murs, portes'),
    (('chaise', 'tabouret', 'banc', 'table', 'buffet', 'commode', 'fauteuil', 'canapé'), '#6fd38a', 'mobilier'),
]


def entity_category(info, names=None):
    n = entity_label(info, names).lower()
    if info['kind']:
        return CATEGORIES[0]
    for kws, col, lab in CATEGORIES:
        if any(k in n for k in kws):
            return kws, col, lab
    return (), '#d8d2c4', 'décor / autre'


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def entity_axes(info, extra_yaw=0):
    """axes x, y, z locaux de l'objet dans le monde (vecteurs 3D) : rotation COMPLÈTE (objets penchés) si connue,
    sinon lacet seul ; extra_yaw = rotation de la vue (degrés autour de la verticale)"""
    q = info.get('quat')
    if q is None:
        t = math.radians(info['yaw'] + extra_yaw)
        return (math.cos(t), 0.0, -math.sin(t)), (0.0, 1.0, 0.0), (math.sin(t), 0.0, math.cos(t))
    h = math.radians(90 * info.get('k', 0) + extra_yaw) / 2
    q = _qmul((0.0, math.sin(h), 0.0, math.cos(h)), q)
    n = math.sqrt(sum(c * c for c in q)) or 1
    x, y, z, w = (c / n for c in q)
    return ((1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)),
            (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)),
            (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)))


def entity_corners(x, y, z, info, extra_yaw=0):
    """8 coins (monde, m) de la boîte réelle de l'objet, orientée par sa rotation (lacet, ou complète si penché) ;
    ordre : indice = 4 · (x max) + 2 · (y max) + (z max)"""
    mn, mx, _ = info.get('aabb') or _aabb(None)
    ax, ay, az = entity_axes(info, extra_yaw)
    out = []
    for lx in (mn[0], mx[0]):
        for ly in (mn[1], mx[1]):
            for lz in (mn[2], mx[2]):
                out.append(tuple(p + lx * a + ly * b + lz * c for p, a, b, c in zip((x, y, z), ax, ay, az)))
    return out


def entity_faces(info, extra_yaw=0):
    """6 faces de la boîte : (indices des coins, normale monde) ; facteur d'ombre selon la normale"""
    ax, ay, az = entity_axes(info, extra_yaw)
    neg = lambda v: tuple(-c for c in v)  # noqa: E731
    return [((0, 1, 3, 2), neg(ax)), ((4, 5, 7, 6), ax), ((0, 4, 5, 1), neg(ay)), ((2, 3, 7, 6), ay),
            ((0, 2, 6, 4), neg(az)), ((1, 3, 7, 5), az)]


def face_shade(nv):
    return 1.15 if nv[1] > 0.7 else 0.7 + 0.25 * (nv[0] - nv[2] + 1) / 2 + 0.2 * max(0.0, nv[1])


def entity_label(info, names=None):
    n = (names or {}).get(info['tpl'])
    return n or info.get('game_name') or info['kind'] or f'Objet {info["tpl"][:6]}'


def entity_detail(info, names=None):
    t = entity_label(info, names)
    if info.get('name'):
        t = f'« {info["name"]} »  ·  {t}'
    if info['items'] is not None:
        t += f' — {info["items"]} emplacement(s) occupé(s)' if info['items'] else ' — vide'
    t += f' · orientation {info["yaw"]:.0f}°'
    mn, mx, known = info.get('aabb') or _aabb(None)
    if known:
        t += f' · {mx[0] - mn[0]:.1f} × {mx[2] - mn[2]:.1f} m, haut. {mx[1] - mn[1]:.1f} m'
    if info.get('content'):
        from collections import Counter
        c = Counter()
        for nm, q in info['content']:
            c[nm] += q
        lst = [f'{nm} ×{q}' for nm, q in c.most_common()]
        t += '\ncontenu : ' + ', '.join(lst[:8]) + (f' … (+{len(lst) - 8})' if len(lst) > 8 else '')
    return t


def entity_color(info, names=None):
    return entity_category(info, names)[1]


_PHOTOS = {}


def icon_photo(tpl, half=False):
    """tk.PhotoImage de l'icône du modèle (wiki), mise en cache ; None si absente ou sans fenêtre Tk"""
    key = (tpl, half)
    if key not in _PHOTOS:
        import noms_jeu
        p = noms_jeu.icon_path(tpl)
        ph = None
        if p:
            try:
                import tkinter as tk
                ph = tk.PhotoImage(file=p)
                if half and ph.width() > 40:
                    ph = ph.subsample(2)
            except Exception:
                ph = None
        _PHOTOS[key] = ph
    return _PHOTOS[key]


def icon_data_uri(tpl):
    import noms_jeu
    p = noms_jeu.icon_path(tpl)
    return ('data:image/png;base64,' + base64.b64encode(open(p, 'rb').read()).decode()) if p else ''


def counts(ents, names=None):
    """[(modèle, libellé, nombre)] du plus fréquent au moins fréquent"""
    from collections import Counter
    c = Counter(e[3]['tpl'] for e in ents)
    lab = {e[3]['tpl']: entity_label(e[3], names) for e in ents}
    return [(t, lab[t], n) for t, n in c.most_common()]


def summary(ents, names=None):
    from collections import Counter
    c = Counter(entity_label(e[3], names) for e in ents)
    return ' · '.join(f'{n} ×{k}' for n, k in c.most_common())


# couleurs des matériaux connus (GUID tel que stocké dans la table des matériaux des bases, monde 1.0)
KNOWN = {
    'c22a12d054e7466da4f68ef1e3844253': ('#6f8f4e', 'terre / herbe'),
    'd756f3328b1d488fb78a78a7c6270ae9': ('#8a8a86', 'roche'),
    '39b208b458409e4a86b1d05c15122844': ('#9c8f78', 'socle'),
    '9775ff82acfdd94aafa987386a0eb0f7': ('#a39a84', 'socle'),
    'add9b90304d7b346ae972dc40e1677fd': ('#9b6b3f', 'bois'),
    '13cb9f16d4a13d468a3c8f97ee491e7a': ('#c2683f', 'brique cuite'),
    'e86509bf22b40346a0bb97f5553f3c34': ('#9fa3a6', 'pierre'),
    '4191bf194f363d44846f8ef72e2c8629': ('#4a4f57', 'tuiles goudronnées'),
    '75f8b2794798b44380eca016b06b6e16': ('#e6c050', "pièces d'or"),
}


TERRAIN = {'c22a12d054e7466da4f68ef1e3844253', 'd756f3328b1d488fb78a78a7c6270ae9'}


_GAME_COLORS = None


def color(guid_hex):
    global _GAME_COLORS
    if guid_hex in KNOWN:
        return KNOWN[guid_hex][0]
    if _GAME_COLORS is None:
        try:
            import vox_import
            _GAME_COLORS = {g: '#%02x%02x%02x' % rgb for _n, g, rgb, _t in vox_import.MATERIALS}
        except Exception:
            _GAME_COLORS = {}
    if guid_hex in _GAME_COLORS:
        return _GAME_COLORS[guid_hex]
    h = int(hashlib.md5(guid_hex.encode()).hexdigest()[:6], 16)
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360, 0.55, 0.45)
    return '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))


def shade(hexcol, f):
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(c * f))) for c in (r, g, b))


def _rot(x, z, sx, sz, k):
    """rotation horaire de k quarts de tour dans une boîte sx × sz (cubes) ; même convention que transform.py"""
    k %= 4
    if k == 0:
        return x, z, sx, sz
    if k == 1:
        return z, sx - 1 - x, sz, sx
    if k == 2:
        return sx - 1 - x, sz - 1 - z, sx, sz
    return sz - 1 - z, x, sz, sx


def cubes(plan, k=0, skip_terrain=False, with_mat=False):
    """(cubes, entités, taille) ; cube = (x, y, z, couleur) en mètres (+ GUID du matériau si with_mat),
    entité = (x, y, z) en mètres."""
    sx, sy, sz = plan['size']
    vox = base64.b64decode(plan['voxels'])
    mats = {int(a): g for a, g in plan['materials'].items()}
    cx, cy, cz = (sx + 1) // 2, (sy + 1) // 2, (sz + 1) // 2
    acc = {}
    i = 0
    for z in range(sz):
        for y in range(sy):
            for x in range(sx):
                m, d = vox[i], vox[i + 1]
                i += 2
                # terrain : plein si densité suffisante ; matériaux de construction : la densité ne compte pas
                if m and (d >= 100 or mats.get(m, '') not in TERRAIN):
                    key = (x // 2, y // 2, z // 2)
                    acc.setdefault(key, {})
                    acc[key][m] = acc[key].get(m, 0) + 1
    solid = {}
    for key, cnt in acc.items():
        if sum(cnt.values()) >= 2:
            m = max(cnt, key=cnt.get)
            g = mats.get(m, '')
            if skip_terrain and g in ('c22a12d054e7466da4f68ef1e3844253', 'd756f3328b1d488fb78a78a7c6270ae9'):
                continue
            x, z, _, _ = _rot(key[0], key[2], cx, cz, k)
            solid[(x, key[1], z)] = (color(g), g)
    out = []
    for (x, y, z), (col, g) in solid.items():      # on ne garde que les cubes avec au moins une face libre
        if any((x + dx, y + dy, z + dz) not in solid
               for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))):
            out.append((x, y, z, col, g) if with_mat else (x, y, z, col))
    ents = []
    for i, e in enumerate(plan.get('entities', [])):
        ux, uy, uz = (c / 16384 for c in e['u'])      # unités 1/8192 voxel -> m
        x, z, _, _ = _rot_f(ux, uz, sx / 2, sz / 2, k)
        info = entity_info(e, k)
        info['idx'] = i                               # index de l'entité dans le plan
        ents.append((x, uy, z, info))
    size =(cz, cy, cx) if k % 2 else (cx, cy, cz)
    out = CubeList(out)
    out.vox = ('plan', plan, k)                   # pour rendu_reel (surfaces lisses texturées)
    return out, ents, size


def voxel_apercu(plan, k, pm):
    """point (m) de la scène d'aperçu cubes(plan, k) -> voxel du plan (non tourné) ; inverse de _rot appliqué aux
    voxels de la boîte arrondie au mètre (22/11 : bloc d'accroche cliqué dans la vue 3D)"""
    sx, sy, sz = plan['size']
    px, pz = 2 * ((sx + 1) // 2), 2 * ((sz + 1) // 2)
    a, y, b = (int(math.floor(2 * c)) for c in pm)
    k %= 4
    if k == 0:
        x, z = a, b
    elif k == 1:
        x, z = px - 1 - b, a
    elif k == 2:
        x, z = px - 1 - a, pz - 1 - b
    else:
        x, z = b, pz - 1 - a
    return tuple(max(0, min(s - 1, c)) for c, s in zip((x, y, z), plan['size']))


def _rot_f(x, z, sx, sz, k):
    k %= 4
    if k == 0:
        return x, z, sx, sz
    if k == 1:
        return z, sx - x, sz, sx
    if k == 2:
        return sx - x, sz - z, sx, sz
    return sz - z, x, sz, sx


# ================================================================ option A : isométrique (tkinter)
def draw_iso(canvas, cube_list, ents, size, view=0, title='', y_max=None, names=None, on_click=None,
             dim_cubes=None, ent_style=None, hide_covered=True, legend=None, click_hint=None, outlines=True,
             color_tags=False, ent_items=None):
    """Vue isométrique : nord en haut à droite ; view = rotation supplémentaire de la caméra (quarts de tour).
    dim_cubes : 0..1, cubes fondus vers le fond (pour faire ressortir les objets) ; ent_style(info) -> None (objet
    caché) ou (couleur, contour, épaisseur) ; hide_covered=False : objets montrés même sous un étage.
    Éléments du dessin étiquetés 'w' (zoom / déplacement par l'appelant), titre et légende 'hud'.
    on_click(info) au relâchement du clic (l'appelant peut ignorer un clic qui était un glisser).
    outlines=False : faces sans contour (2× moins de travail pour Tk). color_tags : faces étiquetées
    'c<couleur>_<t|r|l>' (couleur d'origine du cube) -> recolor_cubes(). ent_items : dict rempli
    {index d'entité: [(élément, facteur d'ombre)]} pour recolorer un objet sans redessiner."""
    canvas.delete('all')
    if dim_cubes:
        _sh = shade
        shade_ = lambda c, f: dim(_sh(c, f), dim_cubes)  # noqa: E731
    else:
        shade_ = shade
    W = max(canvas.winfo_width(), 600)
    H = max(canvas.winfo_height(), 240)
    if not cube_list:
        canvas.create_text(W / 2, H / 2, text='(rien à afficher)', fill='#9aa1ad')
        return
    sx, sy, sz = size
    pts = []
    for x, y, z, col, *_ in cube_list:
        if y_max is not None and y >= y_max:      # vue en coupe : on retire le haut
            continue
        x2, z2, _, _ = _rot(x, z, sx, sz, view)
        pts.append((x2, y, z2, col))
    s2x, s2z = (sz, sx) if view % 2 else (sx, sz)
    occ = {(x, y, z) for x, y, z, _ in pts}
    c30, s30 = math.cos(math.radians(30)), math.sin(math.radians(30))

    def proj(x, y, z):
        return (x - z) * c30, (x + z) * s30 - y

    # échelle
    corners = [proj(x, y, z) for x in (0, s2x) for y in (0, sy) for z in (0, s2z)]
    minx = min(c[0] for c in corners)
    maxx = max(c[0] for c in corners)
    miny = min(c[1] for c in corners)
    maxy = max(c[1] for c in corners)
    sc = min((W - 50) / (maxx - minx or 1), (H - 46) / (maxy - miny or 1))
    ox = (W - (maxx - minx) * sc) / 2 - minx * sc
    oy = (H - (maxy - miny) * sc) / 2 - miny * sc + 8

    def P(x, y, z):
        a, b = proj(x, y, z)
        return ox + a * sc, oy + b * sc

    # peintre : du plus loin (petit x+z, petit y) au plus proche
    for x, y, z, col in sorted(pts, key=lambda p: (p[0] + p[2], p[1], p[0])):
        ct = (lambda f_: (f'c{col[1:]}_{f_}',)) if color_tags else (lambda f_: ())
        if (x, y + 1, z) not in occ:            # dessus
            canvas.create_polygon(*P(x, y + 1, z), *P(x + 1, y + 1, z), *P(x + 1, y + 1, z + 1), *P(x, y + 1, z + 1),
                                  fill=shade_(col, 1.15), outline=shade_(col, 0.8) if outlines else '', tags=ct('t'))
        if (x + 1, y, z) not in occ:            # face +x (droite)
            canvas.create_polygon(*P(x + 1, y, z), *P(x + 1, y + 1, z), *P(x + 1, y + 1, z + 1), *P(x + 1, y, z + 1),
                                  fill=shade_(col, 0.75), outline=shade_(col, 0.55) if outlines else '', tags=ct('r'))
        if (x, y, z + 1) not in occ:            # face +z (gauche)
            canvas.create_polygon(*P(x, y, z + 1), *P(x + 1, y, z + 1), *P(x + 1, y + 1, z + 1), *P(x, y + 1, z + 1),
                                  fill=shade_(col, 0.9), outline=shade_(col, 0.65) if outlines else '', tags=ct('l'))
    tip = {'id': None}
    hint = click_hint if click_hint is not None else '(clic : nommer ce type d\'objet)'

    def show_tip(info, a, b):
        hide_tip()
        if hasattr(canvas, 'canvasx'):          # position de la souris (le dessin a pu être zoomé / déplacé)
            a, b = canvas.canvasx(a), canvas.canvasy(b)
        txt = entity_detail(info, names) + (('\n' + hint) if on_click and hint else '')
        ph = icon_photo(info['tpl']) if hasattr(canvas, 'create_image') else None
        dx = (ph.width() + 8) if ph else 0
        t = canvas.create_text(a + 10 + dx, b - 10, text=txt, anchor='sw', fill='#e6e3dc', font=('Segoe UI', 9))
        bb = list(canvas.bbox(t))
        ids = [t]
        if ph:
            bb[0] -= dx
            bb[1] = min(bb[1], bb[3] - ph.height())
            ids.append(canvas.create_image(bb[0], bb[3], image=ph, anchor='sw'))
        r = canvas.create_rectangle(bb[0] - 5, bb[1] - 3, bb[2] + 5, bb[3] + 3, fill='#11141a', outline='#5a606b')
        for i in ids:
            canvas.tag_raise(i, r)
        tip['id'] = (*ids, r)

    def hide_tip(*_a):
        if tip['id']:
            for i in tip['id']:
                canvas.delete(i)
            tip['id'] = None
    shown = []
    for n, (ex, ey, ez, info) in enumerate(ents):
        if y_max is not None and ey >= y_max:
            continue
        x2, z2, _, _ = _rot_f(ex, ez, sx, sz, view)
        cx_, cz_ = int(x2), int(z2)
        if hide_covered and any((cx_, yy, cz_) in occ for yy in range(int(ey) + 2, sy + 1)):   # sous un toit / étage
            continue
        st = ent_style(info) if ent_style else (entity_color(info, names), None, 1)
        if st is None:
            continue
        shown.append((x2 + z2, ey, n, x2, ey, z2, info, st))
    shown.sort(key=lambda s: (s[0], s[1]))
    for _d, _y, n, x2, ey, z2, info, st in shown:   # boîtes à la taille réelle, orientées, de la plus lointaine à la plus proche
        cn = entity_corners(x2, ey, z2, info, 90 * view)
        t = math.radians(info['yaw'] + 90 * view)
        ax, az = (math.cos(t), -math.sin(t)), (math.sin(t), math.cos(t))      # axes x et z locaux dans le monde
        col, ol, ow = st
        tag = f'ent{n}'
        for idx, nv in entity_faces(info, 90 * view):
            vis = nv[0] + nv[1] + nv[2]
            if vis <= 1e-6:
                continue
            f = face_shade(nv)
            pts_ = [c for i in idx for c in P(*cn[i])]
            iid = canvas.create_polygon(*pts_, fill=shade(col, f), outline=ol or shade(col, 0.45), width=ow,
                                        tags=(tag,))
            if ent_items is not None:
                ent_items.setdefault(info.get('idx'), []).append((iid, f))
        mn, mx, _ = info['aabb']
        top, cz_mid = ey + mx[1], (mn[2] + mx[2]) / 2
        a, b = P(x2 + cz_mid * az[0], top, z2 + cz_mid * az[1])
        a2, b2 = P(x2 + mx[2] * az[0], top, z2 + mx[2] * az[1])                # avant de l'objet
        canvas.create_line(a, b, a2, b2, fill='#1b1e24', width=2, tags=(tag,))
        if hasattr(canvas, 'tag_bind'):
            canvas.tag_bind(tag, '<Enter>', lambda e_, i=info: show_tip(i, e_.x, e_.y))
            canvas.tag_bind(tag, '<Leave>', hide_tip)
            if on_click:
                canvas.tag_bind(tag, '<ButtonRelease-1>', lambda _e, i=info: on_click(i))
    if hasattr(canvas, 'addtag_all'):
        canvas.addtag_all('w')                  # tout le dessin : zoomable / déplaçable par l'appelant
    if title:
        canvas.create_text(10, 12, text=title, anchor='w', fill='#e6e3dc', font=('Segoe UI', 9, 'bold'), tags=('hud',))
    canvas.create_text(W - 8, H - 8, anchor='se', fill='#9aa1ad', font=('Segoe UI', 8), tags=('hud',),
                       text=legend if legend is not None else
                       'cubes de 1 m · objets à leur taille réelle (orange rangement, bleu artisanat, '
                       'violet lits, jaune éclairage, vert mobilier) · trait sombre : avant · survol : détails')


# ================================================================ vue rapide : cubes rastérisés dans UNE image
class RasterView:
    """Vue isométrique « 2:1 » rapide pour un canevas Tk : les cubes sont dessinés en pixels dans une seule image
    (PPM construite en mémoire, faces copiées par « tampons » de lignes précalculés), les objets restent des
    polygones (survol, clic). Déplacer la vue (scan_dragto) ne fait bouger qu'une image -> fluide ; zoom, rotation,
    coupe, couleurs -> nouvelle image (~0,05–0,3 s).
    Projection (coordonnées du canevas) : X = 2k·(x − z) + ox ; Y = k·(x + z) − vh·y + oy (vh ≈ 2,24 k)."""

    def __init__(self, canvas, bg='#1f232a'):
        self.cv, self.bg = canvas, bg
        self.k, self.vh, self.ox, self.oy = 0, 0, 0, 0
        self.img, self.region = None, None
        self.faces, self.ents, self.opts = [], [], {}
        self._stamp_cache, self.tip = {}, None
        # rendu réaliste (rendu_reel.py) : calculé en arrière-plan, remplace l'image des cubes quand il est prêt
        import threading
        self._reel = {'gen': 0, 'prep': None, 'prep_key': None, 'res': None, 'job': None, 'etat': '',
                      'verrou': threading.Lock()}
        self._ent_info, self._motion_bound = {}, False
        # vue libre : [lacet en plus des quarts de tour (°), inclinaison (°, 30 = vue normale)] -> rendu réaliste
        # sous n'importe quel angle (rendu_reel.projection) ; glisse = image en demi-résolution (suivre la souris)
        self.libre, self.glisse = [0.0, 30.0], False
        self._rapide, self._plein_job = False, None    # zoom en cours : petite image d'abord, scène entière après

    def est_libre(self):
        return abs(self.libre[0]) > 1e-6 or abs(self.libre[1] - 30) > 1e-6

    def cam(self):
        return tuple(self.libre) if self.est_libre() else None

    def proj(self, x, y, z):
        """point du repère de la scène (m) -> canevas, vue normale ou libre"""
        if self.est_libre():
            import rendu_reel
            X, Y, _ = rendu_reel.projection(x, y, z, self.view, self.size, self.k, self.vh, self.ox, self.oy,
                                            self.cam())
            return float(X), float(Y)
        sx, sy, sz = self.size
        a, b, _, _ = _rot_f(x, z, sx, sz, self.view)
        return self.P(a, y, b)

    # ---------------------------------------------------------------- scène
    def set_scene(self, cube_list, ents, size, view=0, y_max=None, keep_view=False, **opts):
        """opts : names, on_click, click_hint, ent_style, ent_items, hide_covered, dim_cubes, color_map,
        focus (couleur d'origine mise en valeur), title, legend,
        move = (mx, my, mz) en m (repère de la scène) : la COPIE (cubes vifs + objets) est dessinée décalée, sans
        recalcul (copie figée qu'on déplace) ; lignes = [((x, y, z), (x, y, z), couleur, épaisseur, tirets)] en m"""
        self.size, self.view, self.opts = size, view, opts
        sx, sy, sz = size
        mv = opts.get('move')
        self.move = tuple(mv) if mv and any(mv) else None
        if self.move:                          # vecteur tourné comme la vue (même convention que _rot)
            vx, vz = self.move[0], self.move[2]
            for _ in range(view % 4):
                vx, vz = vz, -vx
            self.mv = (vx, self.move[1], vz)
        else:
            self.mv = None
        # copie figée simplement décalée (même scène, même vue) en mode rapide : faces gardées (pas de nouveau tri,
        # ~0,1 s de gagné par clic) ; le tri exact est refait par plein() 0,5 s après le dernier mouvement
        cle = (id(cube_list), id(ents), view, y_max, bool(self.mv))
        if self._rapide and getattr(self, '_cle_faces', None) == cle and getattr(self, 'faces', None) is not None:
            self._faces_perimees = True
            self.raw_ents, self.cube_list = ents, cube_list
            if not keep_view or not self.k:
                self.fit()
            self.redraw()
            return
        self._cle_faces, self._faces_perimees = cle, False
        pts = []
        for x, y, z, col, *rest in cube_list:
            if y_max is not None and y >= y_max:
                continue
            x2, z2, _, _ = _rot(x, z, sx, sz, view)
            pts.append((x2, y, z2, col, 1 if self.mv and not (len(rest) > 1 and rest[1]) else 0))
        self.s2 = (sz, sx) if view % 2 else (sx, sz)
        occs = ({(x, y, z) for x, y, z, _, m in pts if not m}, {(x, y, z) for x, y, z, _, m in pts if m})
        occ = occs[0] | occs[1]
        self.occ, self.y_max = occ, y_max
        faces = []
        dxz, dy = (self.mv[0] + self.mv[2], self.mv[1]) if self.mv else (0, 0)
        for x, y, z, col, m in sorted(pts, key=lambda p: (p[0] + p[2] + dxz * p[4], p[1] + dy * p[4], p[0])):
            a, b = x - z, x + z
            oc = occs[m]                       # la copie déplacée ne cache plus ses voisins d'origine (et inversement)
            if (x, y + 1, z) not in oc:
                faces.append((a, b, y, col, 0, m))
            if (x + 1, y, z) not in oc:
                faces.append((a, b, y, col, 1, m))
            if (x, y, z + 1) not in oc:
                faces.append((a, b, y, col, 2, m))
        self.faces = faces
        self.raw_ents = ents
        self.cube_list = cube_list
        if not keep_view or not self.k:
            self.fit()
        self.redraw()

    def fit(self):
        """échelle entière qui fait tenir la scène dans la vue visible, centrée"""
        W, H = self._wh()
        sx, sy, sz = self.size
        s2x, s2z = self.s2
        aspan = s2x + s2z                   # largeur en unités de 2k
        bspan = s2x + s2z                   # hauteur au sol en unités de k
        k = max(1, int(min((W - 30) / (2 * aspan or 1), (H - 40) / ((bspan + 2.24 * sy) or 1))))
        self._set_k(k)
        vx, vy = self.cv.canvasx(0), self.cv.canvasy(0)
        # centre de la boîte : a dans [-s2z, s2x], b dans [0, s2x + s2z], y dans [0, sy]
        ca, cb = (s2x - s2z) / 2, (s2x + s2z) / 2
        self.ox = int(round(vx + W / 2 - 2 * k * ca))
        self.oy = int(round(vy + H / 2 - (k * cb - self.vh * sy / 2)))

    def _set_k(self, k):
        self.k = max(1, min(80, int(k)))
        self.vh = max(1, int(round(2.24 * self.k)))

    def _wh(self):
        """taille affichée ; avant le premier affichage (ou fenêtre cachée) : taille demandée du canevas"""
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        if w < 10 or h < 10:
            try:
                w, h = int(self.cv.cget('width')), int(self.cv.cget('height'))
            except (ValueError, TypeError):
                w, h = 600, 400
        return max(w, 200), max(h, 150)

    # ---------------------------------------------------------------- dessin
    def redraw(self):
        self.render_image()
        self.draw_entities()
        self.draw_lignes()
        self.draw_hud()

    def draw_lignes(self):
        """segments (m, repère de la scène) : limite de la zone de construction, place de départ de la copie…"""
        cv = self.cv
        cv.delete('lignes')
        sx, sy, sz = self.size
        for (x1, y1, z1), (x2, y2, z2), col, larg, tirets in self.opts.get('lignes') or ():
            p1, p2 = self.proj(x1, y1, z1), self.proj(x2, y2, z2)
            cv.create_line(p1[0], p1[1], p2[0], p2[1], fill=col, width=larg, dash=tirets or '', tags=('lignes',))
        cv.tag_raise('lignes')

    # ---------------------------------------------------------------- rendu réaliste en arrière-plan
    def _reel_lancer(self, X0, Y0, IW, IH):
        import threading
        R = self._reel
        R['gen'] += 1
        gen = R['gen']
        cl, ents = self.cube_list, self.raw_ents
        key = (id(cl), id(ents))
        params = (self.view, self.size, self.k, self.vh, self.ox - X0, self.oy - Y0, IW, IH, self.y_max,
                  tuple(int(self.bg[i:i + 2], 16) for i in (1, 3, 5)))
        R['etat'] = 'Rendu réaliste en cours…'
        R['reel_en_cours'] = True

        def travail():
            try:
                import rendu_reel
                if R['prep_key'] != key:
                    R['prep'], R['prep_key'] = rendu_reel.preparer(cl, ents), key
                rgb = rendu_reel.rendre(R['prep'], *params) if R['prep'] is not None else None
                res = (gen, X0, Y0, IW, IH, rgb, 1, 'reel')
            except Exception as ex:          # jeu ou kfc/ absents, etc. : on garde les cubes
                res = (gen, X0, Y0, IW, IH, None, 1, 'reel')
                R['erreur'] = repr(ex)
            with R['verrou']:                # un rendu plus ancien (plus lent) n'écrase pas un plus récent
                if R['res'] is None or R['res'][0] <= gen:
                    R['res'] = res
        threading.Thread(target=travail, daemon=True).start()
        if R['job'] is None:
            R['job'] = self.cv.after(80, self._reel_poll)

    def _libre_lancer(self, X0, Y0, IW, IH, f=1):
        """vue libre : une image à la fois (la plus récente demandée attend son tour) ; f = 2 : aperçu rapide en
        nuage de points, demi-résolution (pendant tout mouvement)"""
        R = self._reel
        R['gen'] += 1
        bg = tuple(int(self.bg[i:i + 2], 16) for i in (1, 3, 5))
        job = (R['gen'], X0, Y0, f, self.cube_list, self.raw_ents,
               (self.view, self.size, self.k / f, self.vh / f, (self.ox - X0) / f, (self.oy - Y0) / f,
                IW // f, IH // f, self.y_max, bg), {'cam': self.cam(), 'move': self.move,
                                                    'simple': not self.opts.get('realiste')})
        if R.get('occupe'):
            R['attente'] = job
        else:
            self._libre_travail(job)
        if R['job'] is None:
            R['job'] = self.cv.after(40, self._reel_poll)

    def _libre_travail(self, job):
        import threading
        R = self._reel
        gen, X0, Y0, f, cl, ents, params, kw = job
        R['occupe'] = True
        key = (id(cl), id(ents))
        leger = f > 1                       # en glissant : objets du jeu en version simplifiée (2× plus rapide)
        pk, pp = ('leger_key', 'leger') if leger else ('prep_key', 'prep')
        cubes = bool(kw.get('simple'))      # « Rendu réaliste » décoché : mêmes cubes que la vue normale
        if cubes:
            pk, pp = pk + '_cubes', pp + '_cubes'
        noms = self.opts.get('names')
        if R.get(pk) != key:
            R['etat'] = 'Préparation de la vue libre (quelques secondes, une fois par copie)…'

        def travail():
            try:
                import rendu_reel
                if R.get(pk) != key:
                    pr = (rendu_reel.preparer_cubes(cl, ents, noms) if cubes
                          else rendu_reel.preparer(cl, ents, max_tri=150 if leger else 2500))
                    if leger and pr is not None:          # nuage de points colorés : ~0,03 s par image
                        pr = rendu_reel.points(pr, 0.5)
                    R[pp], R[pk] = pr, key
                if R[pp] is None:
                    rgb = None
                elif leger:
                    rgb = rendu_reel.rendre_points(R[pp], *params, **{k_: v_ for k_, v_ in kw.items()
                                                                       if k_ != 'simple'})
                else:                            # cubes (réaliste décoché) : textures des blocs, objets en boîtes
                    rgb = rendu_reel.rendre(R[pp], *params, **dict(kw, simple=False))
                res = (gen, X0, Y0, params[6], params[7], rgb, f, 'libre')
            except Exception as ex:
                res = (gen, X0, Y0, params[6], params[7], None, f, 'libre')
                R['erreur'] = repr(ex)
            with R['verrou']:
                if R['res'] is None or R['res'][0] <= gen:
                    R['res'] = res
            R['occupe'] = False
        threading.Thread(target=travail, daemon=True).start()

    def _reel_poll(self):
        import tkinter as tk
        R = self._reel
        R['job'] = None
        res = R['res']
        if res is not None:
            gen, X0, Y0, IW, IH, rgb, f, mode = res
            with R['verrou']:
                if R['res'] is res:
                    R['res'] = None
            if mode == 'reel' and gen == R['gen']:
                R['reel_en_cours'] = False
            montrer = (mode == 'libre' and self.est_libre()) or \
                      (mode == 'reel' and gen == R['gen'] and self.opts.get('realiste') and not self.est_libre())
            if rgb is None and montrer:
                R['etat'] = 'Rendu réaliste indisponible (fichiers du jeu ?)'
            elif montrer:
                img = tk.PhotoImage(master=self.cv, data=b'P6 %d %d 255\n' % (IW, IH) + rgb, format='ppm')
                self.img = img.zoom(f) if f > 1 else img
                self.cv.delete('bgimg')
                self.cv.create_image(X0, Y0, image=self.img, anchor='nw', tags=('bgimg',))
                self.cv.tag_lower('bgimg')
                R['etat'] = ''
            self.draw_hud()
        if not R.get('occupe') and R.get('attente'):
            self._libre_travail(R.pop('attente'))
        if R.get('occupe') or R.get('attente') or R['res'] is not None or \
                (R.get('reel_en_cours') and self.opts.get('realiste')):
            R['job'] = self.cv.after(40, self._reel_poll)

    def _ent_hit(self, ex, ey):
        cv = self.cv
        a, b = cv.canvasx(ex), cv.canvasy(ey)
        for it in reversed(cv.find_overlapping(a, b, a, b)):
            for tg in cv.gettags(it):
                if tg.startswith('ent') and tg != 'ents' and tg[3:].isdigit():
                    return self._ent_info.get(int(tg[3:]))
        return None

    def _bind_motion(self):
        if self._motion_bound:
            return
        self._motion_bound = True
        cv = self.cv

        def motion(e):
            if not self.opts.get('realiste'):
                return
            info = self._ent_hit(e.x, e.y)
            if info is None:
                self.hide_tip()
            else:
                o = self.opts
                hint = o.get('click_hint')
                hint = hint if hint is not None else '(clic : nommer ce type d\'objet)'
                self.show_tip(info, e.x, e.y, o.get('names'), o.get('on_click'), hint)

        def clic(e):
            if not self.opts.get('realiste') or not self.opts.get('on_click'):
                return
            info = self._ent_hit(e.x, e.y)
            if info is not None:
                self.opts['on_click'](info)
        cv.bind('<Motion>', motion, add='+')
        cv.bind('<ButtonRelease-1>', clic, add='+')

    def zoom_at(self, f, cx, cy):
        """zoom d'un facteur f autour du point (cx, cy) du canevas"""
        old = self.k
        nk = int(round(old * f))
        if nk == old:
            nk = old + (1 if f > 1 else -1)
        self._set_k(nk)
        if self.k == old:
            return
        r = self.k / old
        self.ox = int(round(cx - (cx - self.ox) * r))
        self.oy = int(round(cy - (cy - self.oy) * r))
        self._rapide = True                      # image immédiate de la partie visible…
        self.redraw()

        self.plein_plus_tard()

    def rapide(self):
        """mouvement en cours (zoom, copie décalée) : images rapides (partie visible), image complète après"""
        self._rapide = True
        self.plein_plus_tard()

    def plein_plus_tard(self, ms=500):
        if self._plein_job:
            self.cv.after_cancel(self._plein_job)

        def plein():                             # … puis toute la scène (tri exact, rendu réaliste) au dernier cran
            self._plein_job = None
            self._rapide = False
            if getattr(self, '_faces_perimees', False) and getattr(self, 'cube_list', None) is not None:
                o = dict(self.opts)
                self.set_scene(self.cube_list, self.raw_ents, self.size, view=self.view, y_max=self.y_max,
                               keep_view=True, **o)
                return
            self.render_image()
            self.draw_hud()
        self._plein_job = self.cv.after(ms, plein)

    def ensure_cover(self):
        """refait l'image si la vue visible sort de la zone déjà dessinée (après un déplacement)"""
        if not self.region:
            return
        W, H = self._wh()
        vx, vy = self.cv.canvasx(0), self.cv.canvasy(0)
        x0, y0, x1, y1 = self.region
        if vx < x0 or vy < y0 or vx + W > x1 or vy + H > y1:
            self.render_image()
        self.draw_hud()

    def _stamps(self):
        """par type de face (0 dessus, 1 droite +x, 2 gauche +z) : (décalage x, décalage y, [(ligne, x, n)])"""
        key = (self.k, self.vh)
        if key in self._stamp_cache:
            return self._stamp_cache[key]
        k, vh = self.k, self.vh
        polys = [((-2 * k, 0), [(2 * k, 0), (4 * k, k), (2 * k, 2 * k), (0, k)], 4 * k, 2 * k),
                 ((0, k), [(0, k), (2 * k, 0), (2 * k, vh), (0, k + vh)], 2 * k, k + vh),
                 ((-2 * k, k), [(0, 0), (2 * k, k), (2 * k, k + vh), (0, vh)], 2 * k, k + vh)]
        out = []
        for (offx, offy), poly, w, h in polys:
            spans = []
            for r in range(h):
                py = r + 0.5
                xs = []
                for i in range(len(poly)):
                    (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
                    if ay == by:
                        if abs(py - ay) <= 0.5:
                            xs += [ax, bx]
                        continue
                    if min(ay, by) - 1e-9 <= py <= max(ay, by) + 1e-9:
                        xs.append(ax + (py - ay) * (bx - ax) / (by - ay))
                if len(xs) >= 2:
                    x0, x1 = int(math.floor(min(xs) + 0.5)), int(math.floor(max(xs) + 0.5))
                    if x1 > x0:
                        spans.append((r, x0, x1 - x0))
            out.append((offx, offy, spans, w, h))
        self._stamp_cache[key] = out
        return out

    CAP_PIX = 2_500_000                          # image « toute la scène » la plus grande (pixels ; au-delà : vue + marge)

    def _zone_dessin(self, vx, vy, W, H):
        """zone (X0, Y0, IW, IH) de canevas à dessiner : TOUTE la scène projetée (+ la vue et une marge) si l'image
        reste raisonnable -> glisser la vue ne demande plus aucun recalcul ; sinon la vue + une marge.
        Pendant un zoom (self._rapide) : la vue + une petite marge seulement (image immédiate)"""
        if self._rapide:                           # en zoomant : SEULEMENT la partie visible (image immédiate)
            return vx, vy, W, H
        M = max(W, H) // 2
        X0, Y0, X1, Y1 = vx - M, vy - M, vx + W + M, vy + H + M
        try:
            sx, sy, sz = self.size
            pts = [self.proj(x, y, z) for x in (0, sx) for y in (0, sy + 2) for z in (0, sz)]
            if self.mv:                                   # copie figée déplacée : sa place d'arrivée aussi
                mx, my, mz = self.move
                pts += [self.proj(x + mx, y + my, z + mz) for x in (0, sx) for y in (0, sy) for z in (0, sz)]
            a0 = int(min(p_[0] for p_ in pts)) - 40
            a1 = int(max(p_[0] for p_ in pts)) + 40
            b0 = int(min(p_[1] for p_ in pts)) - 40
            b1 = int(max(p_[1] for p_ in pts)) + 40
            u0, v0, u1, v1 = min(X0, a0), min(Y0, b0), max(X1, a1), max(Y1, b1)
            if (u1 - u0) * (v1 - v0) <= self.CAP_PIX:
                X0, Y0, X1, Y1 = u0, v0, u1, v1
            # sinon (zoom fort) : la vue + une demi-vue de marge (rapide à dessiner)
        except Exception:
            pass
        return X0, Y0, X1 - X0, Y1 - Y0

    def render_image(self):
        import tkinter as tk
        cv = self.cv
        W, H = self._wh()
        vx, vy = int(cv.canvasx(0)), int(cv.canvasy(0))
        X0, Y0, IW, IH = self._zone_dessin(vx, vy, W, H)
        if self.est_libre():                     # vue libre : image calculée en arrière-plan (rendu réaliste)
            # en tournant (clic droit) : aperçu en points de la partie visible seulement (rapide) ; sinon
            # (déplacer, zoom…) aperçu en points de TOUTE la scène, puis image détaillée 1,5 s après
            if self.glisse or self._rapide:
                self.region = (vx, vy, vx + W, vy + H)
                self._libre_lancer(vx, vy, W, H, f=2)
            else:
                self.region = (X0, Y0, X0 + IW, Y0 + IH)
                self._libre_lancer(X0, Y0, IW, IH, f=2)
            if getattr(self, '_net_job', None):
                cv.after_cancel(self._net_job)
                self._net_job = None
            if not self.glisse:
                def net():
                    self._net_job = None
                    if self.est_libre() and not self.glisse:
                        self.region = (X0, Y0, X0 + IW, Y0 + IH)
                        self._libre_lancer(X0, Y0, IW, IH)
                self._net_job = cv.after(1500, net)     # le temps d'enchaîner un autre ajustement
            return
        bg = bytes(int(self.bg[i:i + 2], 16) for i in (1, 3, 5))
        buf = bytearray(bg * (IW * IH))
        stamps = self._stamps()
        k, vh = self.k, self.vh
        ox, oy = self.ox - X0, self.oy - Y0
        cmap = self.opts.get('color_map') or {}
        focus = self.opts.get('focus')
        dimf = self.opts.get('dim_cubes')
        edge = self.opts.get('focus_edge')          # contour des faces du matériau en valeur (ex. jaune)
        flash = self.opts.get('flash')              # matériau en valeur peint entièrement de cette couleur
        erow = bytes(int(edge[i:i + 2], 16) for i in (1, 3, 5)) if edge and focus is not None else None
        cache = {}
        fshade = (1.15, 0.75, 0.9)
        row3 = IW * 3
        if self.mv:                                  # décalage écran de la copie déplacée (demi-mètres compris)
            sdx = int(round(2 * k * (self.mv[0] - self.mv[2])))
            sdy = int(round(k * (self.mv[0] + self.mv[2]) - vh * self.mv[1]))
        else:
            sdx = sdy = 0
        for a, b, y, col, ft, mvf in self.faces:
            offx, offy, spans, w, h = stamps[ft]
            bx = 2 * k * a + ox + offx + (sdx if mvf else 0)
            by = k * b - vh * (y + 1) + oy + offy + (sdy if mvf else 0)
            if bx >= IW or by >= IH or bx + w <= 0 or by + h <= 0:
                continue
            ck = (col, ft)
            rgb = cache.get(ck)
            if rgb is None:
                c = cmap.get(col, col)
                if flash and col == focus:
                    c = flash
                c = shade(c, fshade[ft])
                if focus is not None and col != focus:
                    c = dim(c, 0.18)
                elif dimf:
                    c = dim(c, dimf)
                rgb = cache[ck] = bytes(int(c[i:i + 2], 16) for i in (1, 3, 5))
            if bx >= 0 and by >= 0 and bx + w <= IW and by + h <= IH:
                base = by * row3 + bx * 3
                for r, dx, n in spans:
                    o = base + r * row3 + dx * 3
                    buf[o:o + 3 * n] = rgb * n
                if erow is not None and col == focus:     # contour : 1er et dernier pixel de chaque ligne,
                    last = len(spans) - 1                   # première et dernière ligne entières
                    for j, (r, dx, n) in enumerate(spans):
                        o = base + r * row3 + dx * 3
                        if j == 0 or j == last:
                            buf[o:o + 3 * n] = erow * n
                        else:
                            buf[o:o + 3] = erow
                            buf[o + 3 * (n - 1):o + 3 * n] = erow
            else:                                # face coupée par le bord de l'image
                for r, dx, n in spans:
                    yy = by + r
                    if not 0 <= yy < IH:
                        continue
                    xa, xb = max(0, bx + dx), min(IW, bx + dx + n)
                    if xb > xa:
                        o = yy * row3 + xa * 3
                        buf[o:o + 3 * (xb - xa)] = rgb * (xb - xa)
        self.img = tk.PhotoImage(master=cv, data=b'P6 %d %d 255\n' % (IW, IH) + bytes(buf), format='ppm')
        cv.delete('bgimg')
        cv.create_image(X0, Y0, image=self.img, anchor='nw', tags=('bgimg',))
        cv.tag_lower('bgimg')
        self.region = (X0, Y0, X0 + IW, Y0 + IH)
        if self.opts.get('realiste') and not self._rapide:   # en zoomant : rendu réaliste seulement à la fin
            self._reel_lancer(X0, Y0, IW, IH)
        else:
            self._reel['etat'] = ''

    def P(self, x, y, z):
        return 2 * self.k * (x - z) + self.ox, self.k * (x + z) - self.vh * y + self.oy

    def draw_entities(self):
        cv, o = self.cv, self.opts
        cv.delete('ents')
        self.hide_tip()
        if self.est_libre():                     # vue libre : les objets sont dans l'image (pas de survol / clic)
            self._ent_info = {}
            return
        names, on_click = o.get('names'), o.get('on_click')
        ent_style, ent_items = o.get('ent_style'), o.get('ent_items')
        if ent_items is not None:
            ent_items.clear()
        hint = o.get('click_hint')
        hint = hint if hint is not None else '(clic : nommer ce type d\'objet)'
        sx, sy, sz = self.size
        occ, y_max, P = self.occ, self.y_max, self.P
        shown = []
        for n, (ex, ey, ez, info) in enumerate(self.raw_ents):
            if self.move:                      # objets de la copie : déplacés avec elle
                ex, ey, ez = ex + self.move[0], ey + self.move[1], ez + self.move[2]
            if y_max is not None and ey >= y_max:
                continue
            x2, z2, _, _ = _rot_f(ex, ez, sx, sz, self.view)
            if o.get('hide_covered', True) and any((int(x2), yy, int(z2)) in occ for yy in range(int(ey) + 2, sy + 1)):
                continue
            st = ent_style(info) if ent_style else (entity_color(info, names), None, 1)
            if st is None:
                continue
            shown.append((x2 + z2, ey, n, x2, ey, z2, info, st))
        shown.sort(key=lambda s: (s[0], s[1]))
        reel = bool(o.get('realiste'))
        if reel:
            self._bind_motion()
        self._ent_info = {}
        for _d, _y, n, x2, ey, z2, info, (col, ol, ow) in shown:
            self._ent_info[n] = info
            cn = entity_corners(x2, ey, z2, info, 90 * self.view)
            t = math.radians(info['yaw'] + 90 * self.view)
            ax, az = (math.cos(t), -math.sin(t)), (math.sin(t), math.cos(t))
            tag = f'ent{n}'
            for idx, nv in entity_faces(info, 90 * self.view):
                if nv[0] + nv[1] + nv[2] <= 1e-6:
                    continue
                f = face_shade(nv)
                pts_ = [c for i in idx for c in P(*cn[i])]
                if reel:      # vrai modèle dans l'image : polygone invisible, gardé pour le survol / clic
                    iid = cv.create_polygon(*pts_, fill='', outline='', tags=(tag, 'ents'))
                else:
                    iid = cv.create_polygon(*pts_, fill=shade(col, f), outline=ol or shade(col, 0.45), width=ow,
                                            tags=(tag, 'ents'))
                if ent_items is not None:
                    ent_items.setdefault(info.get('idx'), []).append((iid, f))
            mn, mx, _ = info['aabb']
            top, czm = ey + mx[1], (mn[2] + mx[2]) / 2
            a, b = P(x2 + czm * az[0], top, z2 + czm * az[1])
            a2, b2 = P(x2 + mx[2] * az[0], top, z2 + mx[2] * az[1])
            if not reel:
                cv.create_line(a, b, a2, b2, fill='#1b1e24', width=2, tags=(tag, 'ents'))
            cv.tag_bind(tag, '<Enter>', lambda e_, i=info: self.show_tip(i, e_.x, e_.y, names, on_click, hint))
            cv.tag_bind(tag, '<Leave>', self.hide_tip)
            if on_click:
                cv.tag_bind(tag, '<ButtonRelease-1>', lambda _e, i=info: on_click(i))
        if o.get('on_entities'):
            o['on_entities']()

    def draw_hud(self):
        cv, o = self.cv, self.opts
        cv.delete('hud')
        W, H = self._wh()
        vx, vy = cv.canvasx(0), cv.canvasy(0)
        if o.get('title'):
            cv.create_text(vx + 10, vy + 12, text=o['title'], anchor='w', fill='#e6e3dc',
                           font=('Segoe UI', 9, 'bold'), tags=('hud',))
        if o.get('legend'):
            cv.create_text(vx + W - 8, vy + H - 8, anchor='se', fill='#9aa1ad', font=('Segoe UI', 8),
                           text=o['legend'], tags=('hud',))
        if self.est_libre():
            cv.create_text(vx + 10, vy + 30, anchor='w', fill='#e8c26a', font=('Segoe UI', 8),   # sous le titre
                           text=f'Vue libre (tournée de {self.libre[0]:+.0f}°, inclinaison {self.libre[1]:.0f}°) — '
                                '⌂ pour revenir à la vue normale (survol et clic des objets)', tags=('hud',))
        if (o.get('realiste') or self.est_libre()) and self._reel.get('etat'):
            cv.create_text(vx + W - 8, vy + 12, anchor='e', fill='#e8c26a', font=('Segoe UI', 9),
                           text=self._reel['etat'], tags=('hud',))

    def show_tip(self, info, ex, ey, names, on_click, hint):
        cv = self.cv
        self.hide_tip()
        a, b = cv.canvasx(ex), cv.canvasy(ey)
        txt = entity_detail(info, names) + (('\n' + hint) if on_click and hint else '')
        ph = icon_photo(info['tpl'])
        dx = (ph.width() + 8) if ph else 0
        t = cv.create_text(a + 12 + dx, b - 10, text=txt, anchor='sw', fill='#e6e3dc', font=('Segoe UI', 9))
        bb = list(cv.bbox(t))
        ids = [t]
        if ph:
            bb[0] -= dx
            bb[1] = min(bb[1], bb[3] - ph.height())
            ids.append(cv.create_image(bb[0], bb[3], image=ph, anchor='sw'))
        r = cv.create_rectangle(bb[0] - 5, bb[1] - 3, bb[2] + 5, bb[3] + 3, fill='#11141a', outline='#5a606b')
        for i in ids:
            cv.tag_raise(i, r)
        self.tip = (*ids, r)

    def hide_tip(self, *_a):
        if self.tip:
            for i in self.tip:
                self.cv.delete(i)
            self.tip = None


FACE_SHADES = {'t': (1.15, 0.8), 'r': (0.75, 0.55), 'l': (0.9, 0.65)}


def recolor_cubes(canvas, orig_col, new_col, outlines=True):
    """recolore les faces dessinées avec color_tags=True dont la couleur d'origine est orig_col"""
    for f_, (ff, of) in FACE_SHADES.items():
        canvas.itemconfigure(f'c{orig_col[1:]}_{f_}', fill=shade(new_col, ff),
                             outline=shade(new_col, of) if outlines else '')


# ================================================================ miniature PNG (sans module externe)
def thumbnail_png(plan, path, W=64, H=46):
    """petite vue isométrique du plan (fond transparent) écrite en PNG ; suréchantillonnage 2× puis moyenne"""
    import zlib
    cube_list, _e, size = cubes(plan, 0)
    S = 2
    w, h = W * S, H * S
    buf = [[None] * w for _ in range(h)]
    if cube_list:
        sx, sy, sz = size
        c30, s30 = math.cos(math.radians(30)), math.sin(math.radians(30))
        proj = lambda x, y, z: ((x - z) * c30, (x + z) * s30 - y)  # noqa: E731
        cs = [proj(x, y, z) for x in (0, sx) for y in (0, sy) for z in (0, sz)]
        mnx, mxx = min(c[0] for c in cs), max(c[0] for c in cs)
        mny, mxy = min(c[1] for c in cs), max(c[1] for c in cs)
        sc = min((w - 4) / (mxx - mnx or 1), (h - 4) / (mxy - mny or 1))
        ox = (w - (mxx - mnx) * sc) / 2 - mnx * sc
        oy = (h - (mxy - mny) * sc) / 2 - mny * sc
        occ = {(x, y, z) for x, y, z, _ in cube_list}
        bw, bh = max(1, int(2 * c30 * sc + 0.999)), max(1, int(2 * sc + 0.999))

        def rgb(c, f):
            return tuple(max(0, min(255, int(int(c[i:i + 2], 16) * f))) for i in (1, 3, 5))
        for x, y, z, col in sorted(cube_list, key=lambda p: (p[0] + p[2], p[1], p[0])):
            a, b = proj(x, y + 1, z)
            px, py = int(ox + a * sc - bw / 2), int(oy + b * sc)
            top = rgb(col, 1.15 if (x, y + 1, z) not in occ else 0.95)
            left, right = rgb(col, 0.9), rgb(col, 0.72)
            for dy in range(bh):
                yy = py + dy
                if not 0 <= yy < h:
                    continue
                row = buf[yy]
                for dx in range(bw):
                    xx = px + dx
                    if 0 <= xx < w:
                        row[xx] = top if dy < bh / 2 else (left if dx < bw / 2 else right)
    raw = bytearray()
    for Y in range(H):
        raw.append(0)
        for X in range(W):
            px_ = [buf[Y * S + j][X * S + i] for j in range(S) for i in range(S)]
            got = [p for p in px_ if p]
            if got:
                raw += bytes(sum(p[k] for p in got) // len(got) for k in range(3))
                raw.append(255 * len(got) // len(px_))
            else:
                raw += b'\0\0\0\0'

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, H, 8, 6, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b''))
    tmp = path + '.tmp'
    open(tmp, 'wb').write(png)
    import os
    os.replace(tmp, path)
    return path


# ================================================================ option B : page web interactive
# three.js 0.160.0 copié en local (tools/web/three, licence MIT) : appli 100 % hors ligne (21/11). Page servie par
# la vue reliée (http) -> fichiers servis ; page ouverte en fichier (file://) -> bibliothèque intégrée en data: URL
# (les modules locaux en file:// sont bloqués par le navigateur).
_THREE = {}


def _importmap(lien=False):
    if lien:
        return json.dumps({'imports': {'three': '/three/build/three.module.js', 'three/addons/': '/three/examples/jsm/'}})
    if 'data' not in _THREE:
        import os
        dossier = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'three')

        def du(rel):
            with open(os.path.join(dossier, *rel.split('/')), 'rb') as fh:
                return 'data:text/javascript;base64,' + base64.b64encode(fh.read()).decode()
        _THREE['data'] = json.dumps({'imports': {
            'three': du('build/three.module.js'),
            'three/addons/controls/OrbitControls.js': du('examples/jsm/controls/OrbitControls.js')}})
    return _THREE['data']


HTML = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="google" content="notranslate"><title>__TITLE__ — vue 3D</title>
<style>html,body{margin:0;height:100%;background:#1b1e24;color:#e6e3dc;font:13px 'Segoe UI',sans-serif;overflow:hidden}
#info{position:absolute;left:12px;top:10px;background:#252a33cc;padding:8px 12px;border-radius:6px;line-height:1.5}
#info b{font-size:15px}
.bt{background:#323946;color:#e6e3dc;border:1px solid #5a606b;border-radius:4px;padding:2px 8px;cursor:pointer;font:12px 'Segoe UI',sans-serif}
.bt:hover{background:#3d4554}
.it{display:inline-flex;align-items:center;gap:4px;margin:2px 6px 2px 0;padding:1px 6px 1px 2px;color:#c9ccd2;border-radius:4px;cursor:pointer;user-select:none}
.it:hover{background:#3a414d}.it.off{opacity:.35;text-decoration:line-through}</style></head>
<body><div id="info"><div style="display:flex;align-items:center;gap:10px"><b>__TITLE__</b>
<button id="fold" class="bt" title="Réduire / agrandir ce panneau">▾ Réduire</button></div>
<div id="body">__SUB__<br>clic gauche : tourner · molette : zoom · clic droit : déplacer · <b style="font-size:13px">Z Q S D</b> : se déplacer, Ctrl (ou A) / E : descendre / monter, Maj : plus vite<br>
objets à leur taille réelle : <span style="color:#ff9d3a">■</span> rangement <span style="color:#5ab0ff">■</span> artisanat <span style="color:#c48cff">■</span> lits <span style="color:#ffe45a">■</span> éclairage <span style="color:#6fd38a">■</span> mobilier <span style="color:#d8d2c4">■</span> autres (survol : détails)<br>
<button id="mode" class="bt" style="display:none" title="Boîtes / images / vrais modèles 3D du jeu">Objets : boîtes</button> <button id="qual" class="bt" title="Rapide : sans relief, sans arêtes ni transitions, image moins fine (PC modestes)">Qualité : haute</button> <button id="ic" class="bt" style="display:none">Masquer les icônes sur les objets</button>
<button id="all" class="bt">Tout afficher</button> <button id="none" class="bt">Tout masquer</button>
<span style="color:#9aa1ad"> · clic sur un objet de la liste : l'afficher / le masquer</span>
<div id="list" style="max-width:560px;max-height:40vh;overflow:auto;margin-top:4px"></div></div></div>
<script type="importmap">__IMPORTMAP__</script>
<script type="module">
import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
const D = __DATA__;
const U = u => (typeof u === 'string' && u[0] === '#') ? D.img[+u.slice(1)] : u;   // réserve d'images
const scene = new THREE.Scene(); scene.background = new THREE.Color('#1b1e24');
const cam = new THREE.PerspectiveCamera(50, innerWidth/innerHeight, 0.1, 2000);
const r = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance'});
let PR_HAUT = Math.min(devicePixelRatio, 1.25), PR_BAS = Math.min(PR_HAUT, 0.7);   // résolution : repos / mouvement
r.setSize(innerWidth, innerHeight); r.setPixelRatio(PR_HAUT);
let bouge = 0;   // instant du dernier mouvement : image allégée pendant le mouvement, nette à l'arrêt
// rendu À LA DEMANDE : on ne redessine que si quelque chose a changé (avant : 60 images/s en continu)
let dirty = 3; const redraw = () => { dirty = 3; }; window.__redraw = redraw; window.__r = r; window.__cam = cam;
THREE.DefaultLoadingManager.onLoad = redraw; THREE.DefaultLoadingManager.onProgress = redraw;
['pointerdown', 'pointerup', 'click', 'wheel', 'keydown', 'keyup'].forEach(ev => addEventListener(ev, redraw, true));
addEventListener('pointermove', e => { if (e.buttons) { redraw(); bouge = performance.now(); } }, true);
addEventListener('wheel', () => { bouge = performance.now(); }, true);
document.body.appendChild(r.domElement);
scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 1.1));
const sun = new THREE.DirectionalLight(0xffffff, 1.2); sun.position.set(40, 80, 30); scene.add(sun);
const copie = new THREE.Group(); scene.add(copie); window.__copie = copie;   // la copie (déplaçable d'un bloc)
const [sx, sy, sz] = D.size;
const geo = new THREE.BoxGeometry(1, 1, 1);
const m = new THREE.Matrix4(), c = new THREE.Color();
// blocs de construction : vraies textures du jeu (côté / dessus / dessous) ; les autres : couleur
const BT = D.btex || {}, parMat = {}, autres = [];
D.cubes.forEach(q => { if (q[4] && BT[q[4]]) (parMat[q[4] + (q[5] ? '|a' : '')] ||= []).push(q); else autres.push(q); });
const ldr = new THREE.TextureLoader();
function btx(u) { u = U(u); if (!u) return null; const t = ldr.load(u); t.colorSpace = THREE.SRGBColorSpace; return t; }
const btxC = {};
Object.entries(parMat).forEach(([gk, L]) => { const g = gk.split('|')[0], alent = gk.endsWith('|a');
  const [us, ut, ub] = BT[g].a; btxC[g] ||= [btx(us), btx(ut), btx(ub)];
  const side = btxC[g][0] || btxC[g][1], top = btxC[g][1] || side, bot = btxC[g][2] || side;
  const tint = alent ? 0x9a9da3 : 0xffffff;   // alentours assombris : la copie ressort
  const mS = new THREE.MeshLambertMaterial({map: side, color: tint}), mT = new THREE.MeshLambertMaterial({map: top, color: tint}),
        mB = new THREE.MeshLambertMaterial({map: bot, color: tint});
  const im = new THREE.InstancedMesh(geo, [mS, mS, mT, mB, mS, mS], L.length);
  L.forEach((q, i) => { m.makeTranslation(q[0]+0.5-sx/2, q[1]+0.5, -(q[2]+0.5-sz/2)); im.setMatrixAt(i, m); });
  im.userData.g = g; (alent ? scene : copie).add(im); });
// formes lisses des voxels (0,5 m) : remplacent les cubes quand elles sont disponibles
const transitions = [];
const SURF = D.surf || {}, hasSurf = Object.keys(SURF).length > 0, TILE = 2;   // 1 texture = 2 m
// cubes gardés (vue simple) ; surfaces lisses (vue réaliste) : l'appli choisit (case « Rendu réaliste »)
const cubesM = [...scene.children, ...copie.children].filter(o => o.isInstancedMesh), surfM = [];
if (hasSurf) {
  // projection TRIPLANAIRE comme le jeu : textures dessus / côté / dessous mélangées selon la pente,
  // échelle propre à chaque matériau, relief (cartes de normales) et occlusion (sommets + carte AO du jeu)
  const tcache = {}, blanc = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
  const plat = new THREE.DataTexture(new Uint8Array([128, 128, 255, 255]), 1, 1); blanc.needsUpdate = plat.needsUpdate = true;
  function rtx(u) { u = U(u); if (!u) return null; if (!tcache[u]) { const t = ldr.load(u); t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.colorSpace = THREE.NoColorSpace; t.anisotropy = 4; tcache[u] = t; } return tcache[u]; }
  const VS = `attribute vec3 ext; varying vec3 vP; varying vec3 vN; varying vec3 vX;
    void main() { vec4 wp = modelMatrix * vec4(position, 1.0); vP = wp.xyz; vN = normalize(mat3(modelMatrix) * normal);
      vX = ext; gl_Position = projectionMatrix * viewMatrix * wp; }`;
  const FS = `uniform sampler2D aS, aT, aB, nS, nT, nB, eS, eT, enS, enT; uniform vec3 tile; uniform float useN;
    uniform float useE, eSide; uniform vec3 tint; uniform vec3 sun; varying vec3 vP; varying vec3 vN; varying vec3 vX;
    vec3 tn(sampler2D s, vec2 uv) { vec2 xy = texture2D(s, uv).xy * 2.0 - 1.0; return vec3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))); }
    vec3 tg(sampler2D s, vec2 uv, vec2 dx, vec2 dy) { return textureGrad(s, uv, dx, dy).rgb; }
    vec3 ng(sampler2D s, vec2 uv, vec2 dx, vec2 dy) { vec2 xy = textureGrad(s, uv, dx, dy).xy * 2.0 - 1.0;
      return vec3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))); }
    void main() {
      vec3 n = normalize(vN); vec3 w = pow(abs(n), vec3(4.0)); w /= (w.x + w.y + w.z);
      float up = step(0.0, n.y); float ty = mix(tile.z, tile.y, up);
      vec2 uX = vP.zy / tile.x, uZ = vP.xy / tile.x, uY = vP.xz / ty;
      // arête (textures edge / edgeTop du jeu) : près des arêtes saillantes ; edgeOnlySide -> pas sur le dessus
      float e = useE * smoothstep(0.15, 0.85, vX.y);
      float eY = e * (1.0 - eSide * up);
      vec2 dxX = dFdx(uX), dyX = dFdy(uX), dxY = dFdx(uY), dyY = dFdy(uY), dxZ = dFdx(uZ), dyZ = dFdy(uZ);
      vec3 alb = vec3(0.0), pN = vec3(0.0);
      bool nm = useN > 0.5;
      if (w.x > 0.02) { vec3 c = tg(aS, uX, dxX, dyX); vec3 t = nm ? ng(nS, uX, dxX, dyX) : vec3(0.0, 0.0, 1.0);
        if (e > 0.01) { c = mix(c, tg(eS, uX, dxX, dyX), e); if (nm) t = mix(t, ng(enS, uX, dxX, dyX), e); }
        alb += c * w.x; pN += w.x * vec3(0.0, t.y, t.x) * sign(n.x); }
      if (w.z > 0.02) { vec3 c = tg(aS, uZ, dxZ, dyZ); vec3 t = nm ? ng(nS, uZ, dxZ, dyZ) : vec3(0.0, 0.0, 1.0);
        if (e > 0.01) { c = mix(c, tg(eS, uZ, dxZ, dyZ), e); if (nm) t = mix(t, ng(enS, uZ, dxZ, dyZ), e); }
        alb += c * w.z; pN += w.z * vec3(t.x, t.y, 0.0); }
      if (w.y > 0.02) { vec3 c, t;
        if (up > 0.5) { c = tg(aT, uY, dxY, dyY); t = nm ? ng(nT, uY, dxY, dyY) : vec3(0.0, 0.0, 1.0);
          if (eY > 0.01) { c = mix(c, tg(eT, uY, dxY, dyY), eY); if (nm) t = mix(t, ng(enT, uY, dxY, dyY), eY); } }
        else { c = tg(aB, uY, dxY, dyY); t = nm ? ng(nB, uY, dxY, dyY) : vec3(0.0, 0.0, 1.0); }
        alb += c * w.y; pN += w.y * vec3(t.x, 0.0, t.y); }
      alb /= max(w.x * step(0.02, w.x) + w.y * step(0.02, w.y) + w.z * step(0.02, w.z), 1e-3);
      vec3 N = nm ? normalize(n + pN) : n;
      // éclairage en linéaire (comme les objets three.js), puis retour en sRGB
      vec3 lin = pow(alb * tint, vec3(2.2));
      vec3 hemi = mix(vec3(0.058, 0.09, 0.133), vec3(1.0), 0.5 + 0.5 * N.y);
      float d = max(dot(N, sun), 0.0);
      vec3 c = lin * (0.7 * hemi + 0.8 * d) * vX.x;     // ≈ éclairage du jeu (avant : surexposé, contraste écrasé)
      gl_FragColor = vec4(pow(c, vec3(1.0 / 2.2)), vX.z); }`;
  const sunDir = new THREE.Vector3(40, 80, 30).normalize(), mats = {}; window.__triMats = mats;
  function triMat(g, a, o) { const k = g + (a ? '|a' : '') + (o ? '|o' : ''); if (mats[k]) return mats[k];
    const T = BT[g]; const A = T ? T.a : [], Nn = T && T.n ? T.n : [], E = T && T.e ? T.e : [], EN = T && T.en ? T.en : [];
    const side = rtx(A[0]) || rtx(A[1]) || blanc, top = rtx(A[1]) || side, bot = rtx(A[2]) || side;
    const nS = rtx(Nn[0]) || plat, nT = rtx(Nn[1]) || nS, nB = rtx(Nn[2]) || nS;
    const eS = rtx(E[0]) || side, eT = rtx(E[1]) || eS, enS = rtx(EN[0]) || nS, enT = rtx(EN[1]) || enS;
    return mats[k] = new THREE.ShaderMaterial({vertexShader: VS, fragmentShader: FS, glslVersion: null,
      transparent: !!o, depthWrite: !o, uniforms: {     // o : couche de transition (transparente, par-dessus)
      aS: {value: side}, aT: {value: top}, aB: {value: bot}, nS: {value: nS}, nT: {value: nT}, nB: {value: nB},
      eS: {value: eS}, eT: {value: eT}, enS: {value: enS}, enT: {value: enT},
      useE: {value: E.length ? 1 : 0}, eSide: {value: T && T.eo ? 1 : 0},
      tile: {value: new THREE.Vector3(...(T ? T.t : [2, 2, 2]))}, useN: {value: Nn.length ? 1 : 0},
      tint: {value: new THREE.Color(T ? (a ? 0xa4a7ad : 0xffffff) : (a ? 0x555a63 : 0xb0a890))}, sun: {value: sunDir}}}); }
  Object.entries(SURF).forEach(([key, [ps, ns, as, is, big]]) => { const [g, a, o] = key.split('|');
    const ind = big ? new Uint32Array(b64(is)) : new Uint16Array(b64(is));
    const q = new Uint16Array(b64(ps)), nn = new Int8Array(b64(ns)), aa = new Uint8Array(b64(as)), nv = q.length / 3;
    const pos = new Float32Array(3*nv), nor = new Float32Array(3*nv), ao = new Float32Array(3*nv);
    for (let i = 0; i < nv; i++) { pos[3*i] = q[3*i]/64 - sx/2; pos[3*i+1] = q[3*i+1]/64; pos[3*i+2] = -(q[3*i+2]/64 - sz/2);
      nor[3*i] = nn[3*i]/127; nor[3*i+1] = nn[3*i+1]/127; nor[3*i+2] = -nn[3*i+2]/127;
      for (let c = 0; c < 3; c++) ao[3*i+c] = aa[3*i+c]/255; }
    for (let t = 0; t < ind.length; t += 3) {      // sens des triangles = normale du jeu (le miroir z l'inverse)
      const i0 = 3*ind[t], i1 = 3*ind[t+1], i2 = 3*ind[t+2];
      const e1 = [0, 1, 2].map(c => pos[i1+c] - pos[i0+c]), e2 = [0, 1, 2].map(c => pos[i2+c] - pos[i0+c]);
      const cr = [e1[1]*e2[2]-e1[2]*e2[1], e1[2]*e2[0]-e1[0]*e2[2], e1[0]*e2[1]-e1[1]*e2[0]];
      const sn = [0, 1, 2].map(c => nor[i0+c] + nor[i1+c] + nor[i2+c]);
      if (cr[0]*sn[0] + cr[1]*sn[1] + cr[2]*sn[2] < 0) { const w = ind[t+1]; ind[t+1] = ind[t+2]; ind[t+2] = w; } }
    const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    gg.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); gg.setAttribute('ext', new THREE.BufferAttribute(ao, 3));
    gg.setIndex(new THREE.BufferAttribute(ind, 1));
    const me = new THREE.Mesh(gg, triMat(g, a === '1', o === '1')); if (o === '1') me.renderOrder = 1;
    if (o === '1') transitions.push(me);
    me.userData.g = g; (a === '1' ? scene : copie).add(me); surfM.push(me); }); }
[autres.filter(q => q[5]), autres.filter(q => !q[5])].forEach((L, j) => {   // alentours / copie
  const mesh = new THREE.InstancedMesh(geo, new THREE.MeshLambertMaterial(), Math.max(1, L.length));
  L.forEach((q, i) => { m.makeTranslation(q[0]+0.5-sx/2, q[1]+0.5, -(q[2]+0.5-sz/2)); mesh.setMatrixAt(i, m);
    mesh.setColorAt(i, c.set(q[3])); });
  mesh.count = L.length; (j ? copie : scene).add(mesh); cubesM.push(mesh); });
const alents = new Set(scene.children.filter(o => o.isMesh));   // alentours (hors copie) : masquables depuis l'appli
let reelVis = true, alentVis = true;            // page seule : rendu réaliste (comme avant)
function majVis() { const cs = new Set(cubesM);
  cubesM.concat(surfM).forEach(o => { let vis = cs.has(o) ? !(reelVis && hasSurf) : reelVis;
    if (alents.has(o)) vis = vis && alentVis; o.visible = vis; });
  transitions.forEach(o => o.visible = reelVis && (!alents.has(o) || alentVis)); }
majVis();
// matériau mis en valeur (fenêtre Matériaux) : les autres matériaux assombris
let matSel = null;
function surlignerMat(g) { if (g === matSel) return; matSel = g;
  cubesM.concat(surfM).forEach(o => { const m = o.material; (Array.isArray(m) ? m : [m]).forEach(mm => {
    if (!mm) return; const c = mm.uniforms ? mm.uniforms.tint.value : mm.color; if (!c) return;
    if (!mm.userData.c0) mm.userData.c0 = c.clone();
    c.copy(mm.userData.c0); if (g && o.userData.g !== g) c.multiplyScalar(0.18); }); });
  redraw(); }
window.surlignerMat = surlignerMat;
const pick = [], sprites = [], texs = {}, cards = [], loader = new THREE.TextureLoader(); window.__cards = cards; window.__scene = scene;
const geos = {};
function b64(s) { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; }
const texCache = {};
function texOf(k, j) { const key = k + '/' + j; if (!(key in texCache)) { const u = U(D.tex && D.tex[k] && D.tex[k][j]);
  const tx = texCache[key] = u ? new THREE.TextureLoader().load(u) : null;
  if (tx) { tx.colorSpace = j === 0 ? THREE.SRGBColorSpace : THREE.NoColorSpace; tx.wrapS = tx.wrapT = THREE.RepeatWrapping;
    const sc = D.tex[k][2]; if (sc) tx.repeat.set(sc[0], sc[1]); } }
  return texCache[key]; }
const objMats = {};
function mesh3d(t, col) {   // vrai modèle du jeu, repère local de l'objet (z du jeu inversé)
  if (!geos[t]) { const [mn, ext, parts] = D.meshes[t];
    geos[t] = parts.map(([ps, ns, us, um, ue, is, big, mat, lum]) => {
      const q = new Uint16Array(b64(ps)), nn = new Int8Array(b64(ns)), uu = new Uint16Array(b64(us));
      const ix = big ? new Uint32Array(b64(is)) : new Uint16Array(b64(is));
      const nv = q.length / 3, pos = new Float32Array(3*nv), nor = new Float32Array(3*nv), uv = new Float32Array(2*nv);
      for (let i = 0; i < nv; i++) { pos[3*i] = mn[0] + q[3*i]/65535*ext[0]; pos[3*i+1] = mn[1] + q[3*i+1]/65535*ext[1];
        pos[3*i+2] = -(mn[2] + q[3*i+2]/65535*ext[2]);
        nor[3*i] = nn[3*i]/127; nor[3*i+1] = nn[3*i+1]/127; nor[3*i+2] = -nn[3*i+2]/127;
        uv[2*i] = um[0] + uu[2*i]/65535*ue[0]; uv[2*i+1] = 1 - (um[1] + uu[2*i+1]/65535*ue[1]); }
      // ordre horaire du jeu + miroir z -> anti-horaire pour three.js : on garde l'ordre
      const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      gg.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); gg.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
      gg.setIndex(new THREE.BufferAttribute(ix, 1)); return [gg, mat, lum || 0]; }); }
  const grp = new THREE.Group();
  geos[t].forEach(([gg, mat, lum]) => { const mk = mat + '|' + col + '|' + lum;   // un seul matériau par texture (partagé)
    if (!objMats[mk]) { const tx = texOf(mat, 0), nm = tx && texOf(mat, 1);
      const o = tx ? {map: tx, alphaTest: 0.4, side: THREE.DoubleSide} : {color: col, side: THREE.DoubleSide};
      if (lum) { o.emissive = new THREE.Color(lum === 2 ? 0xffb35c : 0xffffff); o.emissiveIntensity = lum === 2 ? 1.3 : 0.35;
        if (tx) o.emissiveMap = tx; }   // parties lumineuses (lanterne, bougie, braises…) : elles émettent leur couleur
      if (nm) { o.normalMap = nm; o.normalScale = new THREE.Vector2(1, -1); }   // normales DirectX (vert inversé)
      objMats[mk] = new THREE.MeshLambertMaterial(o); }
    grp.add(new THREE.Mesh(gg, objMats[mk])); });
  const H = D.meshes[t][3];      // halo lumineux (sprite additif, très peu coûteux)
  if (H) { const sp = new THREE.Sprite(haloMat(H[4])); sp.position.set(H[0], H[1], -H[2]);
    const sc = Math.min(2.2, 0.9 + H[3] * 0.6); sp.scale.set(sc, sc, 1); sp.renderOrder = 2; grp.add(sp); }
  return grp; }
const halos = {};
function haloMat(f) { if (halos[f]) return halos[f];
  const cv = document.createElement('canvas'); cv.width = cv.height = 64; const x = cv.getContext('2d');
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, f === 2 ? 'rgba(255,200,120,0.85)' : 'rgba(255,150,70,0.5)'); g.addColorStop(0.35, f === 2 ? 'rgba(255,170,80,0.35)' : 'rgba(255,130,60,0.18)');
  g.addColorStop(1, 'rgba(255,140,60,0)'); x.fillStyle = g; x.fillRect(0, 0, 64, 64);
  const tx = new THREE.CanvasTexture(cv); tx.colorSpace = THREE.SRGBColorSpace;
  return halos[f] = new THREE.SpriteMaterial({map: tx, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true}); }
function iconTex(t) { if (!texs[t]) { texs[t] = loader.load(D.icons[t]); texs[t].colorSpace = THREE.SRGBColorSpace; } return texs[t]; }
D.ents.forEach(e => { const mn = e[6], mx = e[7];
  const g = new THREE.Group(); g.position.set(e[0]-sx/2, e[1], -(e[2]-sz/2));
  if (e[9]) g.quaternion.set(-e[9][0], -e[9][1], e[9][2], e[9][3]);   // rotation COMPLÈTE (objets penchés) ; z miroir
  else g.rotation.y = -e[5]*Math.PI/180;
  const s = new THREE.Mesh(new THREE.BoxGeometry(mx[0]-mn[0], mx[1]-mn[1], mx[2]-mn[2]),
    new THREE.MeshLambertMaterial({color: e[4], transparent: true, opacity: 0.9}));
  s.position.set((mn[0]+mx[0])/2, (mn[1]+mx[1])/2, -(mn[2]+mx[2])/2); s.userData.t = e[3];
  const ed = new THREE.LineSegments(new THREE.EdgesGeometry(s.geometry), new THREE.LineBasicMaterial({color: 0x11141a}));
  s.add(ed); g.add(s);
  if (D.icons[e[8]]) {   // image de l'objet dans sa boîte, à sa taille réelle et avec sa rotation : 2 plans croisés
    const w = mx[0]-mn[0], h = mx[1]-mn[1], dd = mx[2]-mn[2], mat = new THREE.MeshBasicMaterial({map: iconTex(e[8]),
      transparent: true, alphaTest: 0.35, side: THREE.DoubleSide});
    const big = Math.max(w, dd), card = new THREE.Group();
    const p1 = new THREE.Mesh(new THREE.PlaneGeometry(Math.max(w, 0.3), Math.max(h, 0.3)), mat);
    const p2 = new THREE.Mesh(new THREE.PlaneGeometry(Math.max(dd, 0.3), Math.max(h, 0.3)), mat);
    p2.rotation.y = Math.PI / 2; card.add(p1); if (dd > 0.25 * big) card.add(p2);
    if (h < 0.15 * big) { card.rotation.x = -Math.PI / 2; p1.geometry = new THREE.PlaneGeometry(Math.max(w, 0.3), Math.max(dd, 0.3)); card.remove(p2); }
    card.position.copy(s.position); card.visible = false; g.add(card); cards.push([s, card]); }
  g.add(new THREE.ArrowHelper(new THREE.Vector3(0, 0, -1), new THREE.Vector3(0, mx[1]+0.05, -(mn[2]+mx[2])/2),
    Math.max(0.4, mx[2]-(mn[2]+mx[2])/2+0.3), 0x11141a, 0.2, 0.12));
  const M3 = D.meshes && D.meshes[e[8]];
  if (M3) { s.userData.real = mesh3d(e[8], e[4]); s.userData.real.visible = false; g.add(s.userData.real); }
  s.userData.i = e[8];
  copie.add(g); pick.push(s);
  if (D.icons[e[8]]) { const sp = new THREE.Sprite(new THREE.SpriteMaterial({map: iconTex(e[8]), depthTest: false, sizeAttenuation: false}));
    g.updateMatrixWorld(true); const cw = new THREE.Vector3(); s.getWorldPosition(cw);   // centre réel (penché ou non)
    sp.position.set(cw.x, cw.y + (e[9] && Math.abs(e[9][0]) + Math.abs(e[9][2]) > 0.05 ? 0.4 : (mx[1]-mn[1])/2 + 0.6), cw.z);
    sp.scale.set(0.055, 0.055, 1); sp.renderOrder = 10;
    sp.userData.i = e[8]; copie.add(sp); sprites.push(sp); } });
const byT = {}, on = {}; let iconsOn = false;   // 21/11 : jamais d'icônes sur la vue 3D, même un instant
pick.forEach(m => { (byT[m.userData.i] ||= []).push(m.parent); on[m.userData.i] = true; });
sprites.forEach(sp => (byT[sp.userData.i] ||= []).push(sp));
const hasM = t => !!(D.meshes && D.meshes[t]);
// icône au-dessus de l'objet : inutile (et encombrante) quand son vrai modèle 3D est affiché
function apply(t) { (byT[t] || []).forEach(o => o.visible = on[t] && (o.isSprite ? iconsOn && !(objMode === 2 && hasM(t)) : true));
  const el = document.querySelector('.it[data-t="' + t + '"]'); if (el) el.classList.toggle('off', !on[t]); }
let objMode = 0;
const mb = document.getElementById('mode');
const NOMS_MODES = ['Objets : boîtes', 'Objets : images', 'Objets : modèles 3D'];
function setMode(n) { objMode = n;
  cards.forEach(([s, c]) => { c.visible = n === 1; });
  pick.forEach(s => { const real = s.userData.real, has = !!real, card = cards.some(([s2]) => s2 === s);
    if (real) real.visible = n === 2;
    s.parent.children.forEach(ch => { if (ch.type === 'ArrowHelper') ch.visible = !(n === 2 && has); });
    s.material.visible = !(n === 2 && has);                    // modèle 3D : la boîte reste pour le survol
    s.children.forEach(ch => ch.visible = !(n === 2 && has));
    s.material.opacity = (n === 1 && card) ? 0.12 : 0.9; s.material.depthWrite = !(n === 1 && card); });
  mb.textContent = NOMS_MODES[n]; Object.keys(on).forEach(apply);
  try { localStorage.setItem('vue3d_mode', String(n)); } catch (e) {} }
mb.onclick = () => setMode((objMode + 1) % 3);
setMode(2);   // toujours les modèles 3D dès le premier affichage (plus de mode « images » mémorisé)
const btn = document.getElementById('ic');
btn.onclick = () => { iconsOn = !iconsOn; Object.keys(on).forEach(apply);
  btn.textContent = iconsOn ? 'Masquer les icônes sur les objets' : 'Afficher les icônes sur les objets'; };
document.getElementById('all').onclick = () => Object.keys(on).forEach(t => { on[t] = true; apply(t); });
document.getElementById('none').onclick = () => Object.keys(on).forEach(t => { on[t] = false; apply(t); });
// surlignage d'un type d'objet (survol de son icône) : boîtes cyan vif visibles À TRAVERS les blocs
const surlMat = new THREE.MeshBasicMaterial({color: 0x00e5ff, transparent: true, opacity: 0.85, depthTest: false});
let surlT = null; const surlSav = [];
function surligner(t) { if (t === surlT) return; surlT = t;
  surlSav.forEach(([m, mat]) => { m.material = mat; m.renderOrder = 0; }); surlSav.length = 0;
  if (t) pick.filter(m => m.userData.i === t).forEach(m => { surlSav.push([m, m.material]); m.material = surlMat;
    m.renderOrder = 999; });
  redraw(); }
window.surligner = surligner;
D.list.forEach(it => { const d = document.createElement('span'); d.className = 'it'; d.dataset.t = it[0];
  d.title = it[1] + ' — cliquer pour afficher / masquer';
  d.onmouseenter = () => surligner(it[0]); d.onmouseleave = () => surligner(null);
  d.innerHTML = (D.icons[it[0]] ? '<img src="' + D.icons[it[0]] + '" width="28" height="28">' : '<span style="width:28px;height:28px;display:inline-block"></span>') + it[1] + ' ×' + it[2];
  d.onclick = () => { on[it[0]] = !on[it[0]]; apply(it[0]); };
  document.getElementById('list').appendChild(d); });
const fold = document.getElementById('fold'), body = document.getElementById('body');
function setFold(f) { body.style.display = f ? 'none' : ''; fold.textContent = f ? '▸ Détails' : '▾ Réduire';
  try { localStorage.setItem('vue3d_fold', f ? '1' : ''); } catch (e) {} }
fold.onclick = () => setFold(body.style.display !== 'none');
try { if (localStorage.getItem('vue3d_fold')) setFold(true); } catch (e) {}
const tipEl = document.createElement('div');
tipEl.style.cssText = 'position:absolute;pointer-events:none;background:#11141aee;border:1px solid #5a606b;padding:4px 8px;border-radius:4px;display:none';
document.body.appendChild(tipEl);
const ray = new THREE.Raycaster(), mp = new THREE.Vector2();
addEventListener('mousemove', ev => { mp.x = ev.clientX/innerWidth*2-1; mp.y = -ev.clientY/innerHeight*2+1;
  ray.setFromCamera(mp, cam); const h = ray.intersectObjects(pick.filter(o => o.parent.visible))[0];
  if (h) { tipEl.textContent = h.object.userData.t; const ic = D.icons[h.object.userData.i];
    if (ic) { const im = document.createElement('img'); im.src = ic; im.width = 48; im.style.cssText = 'float:left;margin-right:8px';
      tipEl.prepend(im); } tipEl.style.left = (ev.clientX+14)+'px';
    tipEl.style.top = (ev.clientY+10)+'px'; tipEl.style.display = 'block'; } else tipEl.style.display = 'none'; });
const grid = new THREE.GridHelper(Math.max(sx, sz) + 8, Math.max(sx, sz) + 8, 0x3d6f91, 0x343b47); scene.add(grid);
const n = new THREE.ArrowHelper(new THREE.Vector3(0,0,-1), new THREE.Vector3(-sx/2-2, 0.05, 0), 3, 0x9aa1ad); scene.add(n);
const R = Math.max(sx, sy, sz);
cam.position.set(R*1.1, R*0.9, R*1.3);
const ctl = new OrbitControls(cam, r.domElement); ctl.target.set(0, sy/3, 0); ctl.update();
// zoom (21/11 : « difficile de zoomer au maximum ») : vers le curseur, sans butée ; tout près du point
// visé, la molette AVANCE la caméra (elle traverse au lieu de ralentir à l'infini)
ctl.zoomToCursor = true; ctl.minDistance = 0.3; ctl.maxDistance = R * 8; ctl.zoomSpeed = 1.4;
ctl.rotateSpeed = 0.5;   // 22/11 : rotation 2 fois moins sensible (1/3 d'écran faisait plus d'un demi-tour)
{ const av = new THREE.Vector3();
  r.domElement.addEventListener('wheel', e => { if (e.deltaY >= 0) return;
    if (cam.position.distanceTo(ctl.target) > 1.0) return;
    cam.getWorldDirection(av).multiplyScalar(0.5); cam.position.add(av); ctl.target.add(av); ctl.update(); redraw(); },
    {passive: true}); }
// 22/11 (le joueur, 2 fois : « ce n'est pas en fonction de l'image que je vois ») : la rotation au clic gauche tourne
// autour de ce qui est AU CENTRE DE L'ÉCRAN (rayon depuis le centre ; rien touché : le point visé). Rotation faite ici (et non
// par OrbitControls, qui ne sait tourner qu'autour d'un point au centre de l'écran) : lacet autour de la verticale
// et tangage autour de l'axe droit de la caméra, tous deux passant par le pivot -> pas de saut d'image. Le point
// visé d'OrbitControls est replacé sur l'axe de visée (zoom, clic droit et ZQSD continuent comme avant).
ctl.enableRotate = false;
{ const rc = new THREE.Raycaster(), ndc = new THREE.Vector2(), dv = new THREE.Vector3(), off = new THREE.Vector3();
  const HAUT = new THREE.Vector3(0, 1, 0), droite = new THREE.Vector3(), q = new THREE.Quaternion();
  const visible = o => { for (let p = o; p; p = p.parent) if (!p.visible) return false; return true; };
  let piv = null, px = 0, py = 0;
  function viser(cx, cy) {
    const b = r.domElement.getBoundingClientRect();
    ndc.set((cx - b.left) / b.width * 2 - 1, -(cy - b.top) / b.height * 2 + 1);
    rc.setFromCamera(ndc, cam);
    const cibles = [];
    scene.traverse(o => { if (o.isMesh && !o.isSprite && visible(o)) cibles.push(o); });
    const h = rc.intersectObjects(cibles, false)[0];
    if (h && h.distance > 0.2) return h.point.clone();
    cam.getWorldDirection(dv);
    return cam.position.clone().addScaledVector(dv, cam.position.distanceTo(ctl.target));
  }
  r.domElement.addEventListener('pointerdown', e => {
    if (e.button !== 0 || !ctl.enabled || e.ctrlKey || e.shiftKey || e.metaKey) return;
    const bb = r.domElement.getBoundingClientRect();                   // 22/11 : pivot = CENTRE de l'écran
    piv = viser(bb.left + bb.width / 2, bb.top + bb.height / 2); px = e.clientX; py = e.clientY;
    try { r.domElement.setPointerCapture(e.pointerId); } catch (_) {} });
  r.domElement.addEventListener('pointermove', e => {
    if (!piv) return;
    const s = Math.PI / Math.max(200, r.domElement.clientHeight);     // hauteur de l'écran = demi-tour
    const lacet = -(e.clientX - px) * s, tangage = -(e.clientY - py) * s; px = e.clientX; py = e.clientY;
    droite.set(1, 0, 0).applyQuaternion(cam.quaternion);
    cam.getWorldDirection(dv);
    const fw = dv.clone().applyAxisAngle(droite, tangage);
    const tg = Math.abs(fw.y) < 0.97 ? tangage : 0;                     // jamais à la verticale (pas de bascule)
    for (const [axe, a] of [[droite, tg], [HAUT, lacet]]) {
      if (!a) continue;
      q.setFromAxisAngle(axe, a);
      off.copy(cam.position).sub(piv).applyQuaternion(q); cam.position.copy(piv).add(off);
      cam.quaternion.premultiply(q); }
    cam.getWorldDirection(dv);
    ctl.target.copy(cam.position).addScaledVector(dv, Math.max(0.5, cam.position.distanceTo(piv)));
    ctl.update(); redraw(); });
  const fin = e => { if (piv) { piv = null; try { r.domElement.releasePointerCapture(e.pointerId); } catch (_) {} } };
  r.domElement.addEventListener('pointerup', fin); r.domElement.addEventListener('pointercancel', fin); }
// clavier : un clic dans la vue lui donne les touches (ZQSD) même intégrée dans l'appli
addEventListener('pointerdown', () => { try { window.focus(); } catch (e) {} }, true);
ctl.addEventListener('change', redraw);
addEventListener('resize', () => { cam.aspect = innerWidth/innerHeight; cam.updateProjectionMatrix(); r.setSize(innerWidth, innerHeight); redraw(); });
window.vueOk = true;
// point de vue d'une photo (comparaison avec la photo d'origine) : #photo=oe,oh,on,ce,ch,cn,angle (m, repère du plan :
// est, haut, nord ; œil puis cible ; angle de champ vertical en degrés) -> interface, grille et icônes masquées
window.vuePhoto = (ex, ey, ez, tx, ty, tz, fov) => { cam.fov = fov || 60; cam.updateProjectionMatrix();
  cam.position.set(ex - sx/2, ey, -(ez - sz/2)); ctl.target.set(tx - sx/2, ty, -(tz - sz/2)); ctl.update(); };
const PH = location.hash.startsWith('#photo=') ? location.hash.slice(7).split(',').map(Number) : D.photo;
if (PH) { const p = PH;
  document.querySelectorAll('body > *:not(canvas)').forEach(e => e.style.display = 'none');
  grid.visible = false; n.visible = false; sprites.forEach(sp => sp.visible = false);
  setMode(D.meshes && Object.keys(D.meshes).length ? 2 : 1);
  scene.traverse(o => { if (o.isLineSegments || o.type === 'ArrowHelper') o.visible = false; });
  scene.background = new THREE.Color('#7f93a8'); vuePhoto(...p); redraw(); }
// déplacement clavier : touches physiques (ZQSD en AZERTY = WASD en QWERTY), A/E : descendre/monter, Maj : rapide
const keys = {};
addEventListener('keydown', e => { keys[e.code] = true;
  if (e.ctrlKey && ['KeyS', 'KeyD', 'KeyA', 'KeyQ', 'KeyE', 'Space'].includes(e.code)) e.preventDefault(); }); addEventListener('keyup', e => { keys[e.code] = false; });
addEventListener('blur', () => { for (const k in keys) keys[k] = false; });
const clock = new THREE.Clock(), fw = new THREE.Vector3(), rt = new THREE.Vector3(), mv = new THREE.Vector3();
(function loop(){ requestAnimationFrame(loop);
  const dt = Math.min(clock.getDelta(), 0.1);
  const k = c => keys[c] ? 1 : 0;
  const f = k('KeyW') + k('ArrowUp') - k('KeyS') - k('ArrowDown'), sd = k('KeyD') + k('ArrowRight') - k('KeyA') - k('ArrowLeft');
  const up = k('KeyE') + k('Space') - k('KeyQ') - k('ControlLeft') - k('ControlRight');
  if (f || sd || up) {
    cam.getWorldDirection(fw); fw.y = 0; fw.normalize(); rt.crossVectors(fw, cam.up).normalize();
    mv.set(0, 0, 0).addScaledVector(fw, f).addScaledVector(rt, sd); mv.y += up;
    mv.multiplyScalar((keys.ShiftLeft || keys.ShiftRight ? 30 : 10) * dt);
    cam.position.add(mv); ctl.target.add(mv); ctl.update(); dirty = 3; bouge = performance.now(); }
  const enMvt = performance.now() - bouge < 200, pr = enMvt ? PR_BAS : PR_HAUT;
  if (r.getPixelRatio() !== pr) { r.setPixelRatio(pr); dirty = Math.max(dirty, 1); }
  if (dirty > 0) { r.render(scene, cam); dirty--; } })();
// qualité rapide : relief, arêtes et transitions coupés, image moins fine (choix mémorisé)
let rapide = false; const qb = document.getElementById('qual');
function setQual(v) { rapide = v; qb.textContent = v ? 'Qualité : rapide' : 'Qualité : haute';
  Object.values(window.__triMats || {}).forEach(m => { m.uniforms.useN.value = v ? 0 : (m.userData.useN ?? (m.userData.useN = m.uniforms.useN.value));
    m.uniforms.useE.value = v ? 0 : (m.userData.useE ?? (m.userData.useE = m.uniforms.useE.value)); });
  transitions.forEach(t => t.visible = !v);
  PR_HAUT = v ? Math.min(devicePixelRatio, 0.85) : Math.min(devicePixelRatio, 1.25); PR_BAS = Math.min(PR_HAUT, 0.7);
  try { localStorage.setItem('vue3d_rapide', v ? '1' : ''); } catch (e) {} redraw(); }
Object.values(window.__triMats || {}).forEach(m => { m.userData.useN = m.uniforms.useN.value; m.userData.useE = m.uniforms.useE.value; });
qb.onclick = () => setQual(!rapide);
try { if (localStorage.getItem('vue3d_rapide')) setQual(true); } catch (e) {}
if (D.lien) {   // ===== vue RELIÉE à l'appli (serveur local) : placement de la copie, instantané (carte graphique)
  try { if (localStorage.getItem('vue3d_fold') === null) setFold(true); } catch (e) {}   // liste repliée : la scène se voit
  const P = document.createElement('div');
  // 21/11 (demande : « cadre trop gros, je ne peux pas l'enlever, trop de texte inutile ») : panneau compact,
  // repliable (▾ / ▸, choix gardé) ; explications en bulles au survol ; zone en une ligne courte
  P.style.cssText = 'position:absolute;right:8px;top:8px;background:#252a33e6;padding:5px 8px;border-radius:6px;' +
    'line-height:1.5;max-width:300px;border:1px solid #5a606b;font-size:12px';
  P.innerHTML = '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px"><b title="magenta : bloc destination · orange / ' +
    'rouge : limite de la base · avant = façade · Maj + bouton : 1 m · Ctrl + glisser : déplacer la copie">📐 Placement' +
    '</b><span id="lk" style="color:#9aa1ad"></span>' +
    // 26/11 (demande : « je ne vois pas le bouton ») : Bloc destination et 🎯 dans l'en-tête, visibles même replié
    '<select id="anc" class="bt" title="Bloc destination = : quel point du plan se pose sur le bloc visé (en jeu : ' +
    'sur le bloc que tu vises)" style="max-width:112px"></select><button class="bt" id="acc" title="Choisir le bloc ' +
    'd\'accroche : clique ici, puis sur un bloc du plan. Ce bloc se posera sur le bloc destination (gardé pour ce ' +
    'plan)">🎯</button><span style="flex:1"></span><button class="bt" id="val" ' +
    'style="background:#3f7d4f;display:none" title="Valider la position">✔ Valider</button>' +
    '<button class="bt" id="pfold" title="Réduire / agrandir">▾</button></div><div id="pbody">' +
    '<div>Façade : <span id="rot"></span></div>' +
    '<div><button class="bt" data-n="droite,-1" title="Gauche">◀</button> <button class="bt" data-n="droite,1" ' +
    'title="Droite">▶</button> <button class="bt" data-n="avant,-1" title="Arrière">▲</button> <button class="bt" ' +
    'data-n="avant,1" title="Avant">▼</button> <button class="bt" data-n="haut,1" title="Monter">⤒</button> ' +
    '<button class="bt" data-n="haut,-1" title="Descendre">⤓</button> <button class="bt" id="bloc" ' +
    'title="Annule l\'ajustement">⟲</button> <button class="bt" id="dep" title="Déplacer la copie à la souris">✋</button></div>' +
    '<div id="acct" style="color:#9aa1ad"></div>' +
    '<div id="zone"></div><div id="msg" style="color:#e8c26a"></div></div>';
  document.body.appendChild(P);
  const pfold = P.querySelector('#pfold'), pbody = P.querySelector('#pbody');
  function setPFold(f) { pbody.style.display = f ? 'none' : ''; pfold.textContent = f ? '▸' : '▾';
    try { localStorage.setItem('vue3d_pfold', f ? '1' : ''); } catch (e) {} }
  pfold.onclick = () => setPFold(pbody.style.display !== 'none');
  try { if (localStorage.getItem('vue3d_pfold')) setPFold(true); } catch (e) {}
  const $ = id => document.getElementById(id);
  const act = o => fetch('/action', {method: 'POST', body: JSON.stringify(o)}).catch(() => {});
  P.querySelectorAll('[data-n]').forEach(b => b.onclick = ev => { const [sn, pas] = b.dataset.n.split(',');
    act({a: 'nudge', sens: sn, pas: (+pas) * (ev.shiftKey ? 2 : 1)}); });
  $('bloc').onclick = () => act({a: 'bloc'});
  $('val').onclick = () => act({a: 'valider'});
  $('anc').onchange = () => act({a: 'ancre', nom: $('anc').value});
  // 22/11 (demande : « sélectionner le bloc sur lequel c'est accroché dans la vue 3D ») : 🎯 puis clic sur un bloc
  // du plan -> point (m, repère de la scène, sans le décalage écran de la copie) envoyé à l'appli
  let modeAcc = false;
  function setAcc(on) { modeAcc = on; $('acc').style.background = on ? '#c0508a' : '';
    r.domElement.style.cursor = on ? 'crosshair' : '';
    if (on) { setPFold(false); $('acct').textContent = '🎯 clique un bloc du plan (Échap : annuler)'; } }
  $('acc').onclick = () => setAcc(!modeAcc);
  addEventListener('keydown', ev => { if (modeAcc && ev.key === 'Escape') { setAcc(false); $('acct').textContent = ''; } });
  const rcA = new THREE.Raycaster(), ndcA = new THREE.Vector2();
  const visA = o => { for (let p = o; p; p = p.parent) if (!p.visible) return false; return true; };
  addEventListener('pointerdown', ev => { if (!modeAcc || ev.button !== 0 || ev.target !== r.domElement) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    const b = r.domElement.getBoundingClientRect();
    ndcA.set((ev.clientX - b.left) / b.width * 2 - 1, -(ev.clientY - b.top) / b.height * 2 + 1);
    rcA.setFromCamera(ndcA, cam);
    const cibles = [...cubesM, ...surfM].filter(o => o.parent === copie && visA(o));
    const h = rcA.intersectObjects(cibles, false)[0];
    if (!h) { $('acct').textContent = '🎯 aucun bloc du plan ici : clique sur le plan'; return; }
    const p = h.point.clone().addScaledVector(rcA.ray.direction, 0.02);   // un peu DANS le bloc touché
    copie.worldToLocal(p);
    act({a: 'accroche', p: [p.x + sx/2, p.y, -p.z + sz/2]}); setAcc(false); $('acct').textContent = '🎯 …'; }, true);
  let modeDep = false;
  $('dep').onclick = () => { modeDep = !modeDep; $('dep').style.background = modeDep ? '#4a7fd4' : '';
    r.domElement.style.cursor = modeDep ? 'move' : ''; };
  // lignes (bloc magenta, limite de la base, place de départ) : repère de la scène -> three (x − sx/2, y, −(z − sz/2))
  const lg = new THREE.BufferGeometry(), lmat = new THREE.LineBasicMaterial({vertexColors: true, depthTest: false});
  const lignes = new THREE.LineSegments(lg, lmat); lignes.renderOrder = 20; scene.add(lignes);
  let E = null, glisse = null, sigL = '';
  function majLignes(L) { const sig = JSON.stringify(L); if (sig === sigL) return; sigL = sig;
    const pos = [], col = [], cc = new THREE.Color();
    L.forEach(([a, b, co]) => { pos.push(a[0]-sx/2, a[1], -(a[2]-sz/2), b[0]-sx/2, b[1], -(b[2]-sz/2));
      cc.set(co); col.push(cc.r, cc.g, cc.b, cc.r, cc.g, cc.b); });
    lg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    lg.setAttribute('color', new THREE.Float32BufferAttribute(col, 3)); lg.computeBoundingSphere(); }
  // 21/11 : réglages de l'appli appliqués à la vue (réaliste, alentours, objets, icône survolée)
  let reelOn = null, objetsOn = null, alentOn = null;
  // 21/11 (demande : « je ne veux jamais voir les icônes des objets sur le plan 3D ») : vue reliée = toujours les
  // modèles 3D des objets, jamais d'images ; « Rendu réaliste » ne change que les blocs (cubes / surfaces du jeu)
  iconsOn = false; setMode(2);
  ['mode', 'ic'].forEach(id => { const b_ = document.getElementById(id); if (b_) b_.style.display = 'none'; });
  function reglages(e) {
    if (e.realiste !== undefined && e.realiste !== reelOn) { reelOn = e.realiste;
      reelVis = !!reelOn; majVis(); redraw(); }
    if (e.alentours !== undefined && e.alentours !== alentOn) { alentOn = e.alentours;
      alentVis = !!alentOn; majVis(); redraw(); }
    if (e.objets !== undefined && e.objets !== objetsOn) { objetsOn = e.objets;
      Object.keys(on).forEach(t => { on[t] = !!objetsOn; apply(t); });
      document.getElementById('list').style.display = objetsOn ? '' : 'none'; }
    if (e.surligne !== undefined) surligner(objetsOn === false ? null : e.surligne || null);
    if (e.mat !== undefined) surlignerMat(e.mat || null);
    P.style.display = e.sans_placement ? 'none' : ''; }
  // molette : tant qu'on n'a pas cliqué dans la vue, elle fait DÉFILER l'appli (pas de zoom)
  let actif = false;
  addEventListener('pointerdown', () => { actif = true; }, true);
  document.documentElement.addEventListener('mouseleave', () => { actif = false; });
  addEventListener('blur', () => { actif = false; });
  addEventListener('wheel', ev => { if (actif) return; ev.preventDefault(); ev.stopImmediatePropagation();
    act({a: 'defiler', n: ev.deltaY}); }, {capture: true, passive: false});
  function appliquer(e) { E = e; reglages(e);
    if (!glisse) copie.position.set(e.mv[0], e.mv[1], -e.mv[2]);
    // 26/11 (demande : « la vue 3D bugue quand le plan suit la visée ») : aperçu d'un plan (pas de copie calculée)
    // préparé à une rotation, l'appli à une autre (F7 en jeu) -> quarts de tour horaires autour du centre ;
    // 🎯 reste juste (worldToLocal ramène au repère de l'aperçu). Sans scène (analyse en cours) : rien ne change.
    if (e.version) { const dk = (e.apercu && D.k_apercu != null) ? (((e.rotation - D.k_apercu) % 4) + 4) % 4 : 0;
      if (copie.userData.dk !== dk) { copie.userData.dk = dk; copie.rotation.y = -dk * Math.PI / 2; } }
    majLignes(e.lignes || []);
    $('rot').innerHTML = e.facades.map((f, k) => '<button class="bt" data-k="' + k + '" style="' +
      (k === e.rotation ? 'background:#4a7fd4' : '') + '">' + f + '</button>').join(' ');
    $('rot').querySelectorAll('[data-k]').forEach(b => b.onclick = () => act({a: 'rot', k: +b.dataset.k}));
    if ($('anc').options.length !== e.ancres.length) $('anc').innerHTML = e.ancres.map((a, i) => '<option value="' + a + '">' + (e.ancres_aff ? e.ancres_aff[i] : a) + '</option>').join('');
    if (document.activeElement !== $('anc')) $('anc').value = e.ancre;
    $('val').style.display = e.peut_valider ? '' : 'none';
    const zt = e.zone || '', zok = zt.startsWith('Dans la zone');      // dans la zone : juste « ✓ »
    $('zone').textContent = zok ? '✓ dans la zone' : (e.zone_aff || zt);
    $('zone').title = [e.zone_aff || zt, e.off || ''].filter(x => x).join(' · ');
    $('zone').style.color = e.zone_col || '#9aa1ad';
    $('msg').textContent = e.msg || '';
    if (!modeAcc) $('acct').textContent = e.accroche || '';
    $('lk').textContent = e.occupe ? '⏳' : '●'; $('lk').title = e.occupe ? 'calcul…' : 'relié à l\'appli';
    $('lk').style.color = e.occupe ? '#e8c26a' : '#6fd38a'; redraw(); }
  async function suivre() { let t = 600;
    try { const e = await (await fetch('/etat', {cache: 'no-store'})).json();
      if (e.version_prete && e.version_prete !== D.version) { location.reload(); return; }
      appliquer(e); t = 250; }
    catch (err) { $('lk').textContent = '○ appli fermée ?'; }
    setTimeout(suivre, t); }
  suivre();
  // glisser la copie (mode ✋ ou Ctrl) : plan horizontal au pied de la copie, pas de 0,5 m ; envoyé au relâchement
  const plan = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), pt = new THREE.Vector3(), mpd = new THREE.Vector2();
  function sol(ev) { mpd.x = ev.clientX/innerWidth*2-1; mpd.y = -ev.clientY/innerHeight*2+1; ray.setFromCamera(mpd, cam);
    return ray.ray.intersectPlane(plan, pt) ? pt.clone() : null; }
  addEventListener('pointerdown', ev => { if (ev.button !== 0 || !E || !E.figee || !(modeDep || ev.ctrlKey)) return;
    if (ev.target !== r.domElement) return;
    plan.constant = -(E.sol + E.mv[1]); const p0 = sol(ev); if (!p0) return;
    ctl.enabled = false; glisse = {p0, d0: E.d.slice()}; ev.preventDefault(); }, true);
  addEventListener('pointermove', ev => { if (!glisse) return; const p = sol(ev); if (!p) return;
    const dx = Math.round((p.x - glisse.p0.x) * 2), dz = Math.round(-(p.z - glisse.p0.z) * 2);
    glisse.d = [glisse.d0[0] + dx, glisse.d0[1], glisse.d0[2] + dz];
    copie.position.set(glisse.d[0] / 2, glisse.d[1] / 2, -glisse.d[2] / 2); redraw(); }, true);
  addEventListener('pointerup', () => { if (!glisse) return; if (glisse.d) act({a: 'decal', d: glisse.d});
    glisse = null; ctl.enabled = true; }, true);
}
</script>
<script>setTimeout(function(){ if(!window.vueOk){ document.getElementById('info').innerHTML +=
'<br><b style="color:#e05a5a">Impossible de charger la 3D (bibliothèque three.js locale : tools/web/three).</b>'; } }, 6000);</script>
</body></html>"""


def _quat_vue(info):
    """rotation complète de l'objet (x, y, z, w), repère du jeu, rotation de la vue incluse ; None si inconnue"""
    q = info.get('quat')
    if q is None:
        return None
    h = math.radians(90 * info.get('k', 0)) / 2
    return [round(v, 5) for v in _qmul((0.0, math.sin(h), 0.0, math.cos(h)), q)]


def _ents_data(ents, names):
    return [[e[0], e[1], e[2], entity_detail(e[3], names), entity_color(e[3], names), e[3]['yaw'],
             *(e[3].get('aabb') or _aabb(None))[:2], e[3]['tpl'], _quat_vue(e[3])] for e in ents]


def _icons_data(ents, names):
    lst = counts(ents, names)
    return [[t, n.replace('<', ''), c] for t, n, c in lst], {t: u for t, _n, _c in lst if (u := icon_data_uri(t))}


def _meshes_data(ents):
    """vrais modèles 3D du jeu (modeles3d.maillage_web) des types d'objets présents"""
    try:
        import modeles3d
    except Exception:
        return {}
    out, tex = {}, {}
    for e in ents:
        t = e[3]['tpl']
        if t not in out:
            out[t] = modeles3d.maillage_web(t, textures=tex)
    return {t: m for t, m in out.items() if m}, {k: v for k, v in tex.items() if v}


class CubeList(list):
    """liste de cubes + grille de voxels d'origine (.vox) pour le maillage lisse de la page web"""
    vox = None


def _surf_data(M, Dn, guids, k, size_m, dim_from=None):
    """surfaces lisses (surface.py) -> {'GUID|alentours|transition': [positions u16 (m × 64), normales i8,
    (occlusion, arête, opacité) u8, indices, u32?]} (base64)
    M / Dn : (X, Y, Z) ; guids[i] = GUID de l'index i ; dim_from : index ≥ dim_from = alentours (guids[i - dim_from])"""
    try:
        import numpy as np
        import surface
        import modeles3d
    except Exception:
        return {}
    ids = {}
    for i, g in enumerate(guids):
        if g:
            ids[i] = modeles3d.id_materiau_voxel(g)
            if dim_from:
                ids[i + dim_from] = ids[i]
    groupes = {}          # fusion des types de face (le shader triplanaire choisit dessus / côté / dessous)
    for (mi, typ, lay), arrs in surface.maillage(M, Dn, ids).items():
        L = groupes.setdefault((mi, lay), [])
        L.append(arrs)
    out = {}
    sx, _sy, sz = size_m
    for (mi, lay), L in groupes.items():
        pos, nor, ao, edge, alpha = (np.concatenate(c) for c in zip(*L))
        a = dim_from and mi >= dim_from
        g = guids[mi - dim_from] if a else guids[mi]
        if not g:
            continue
        x, y, z = pos[:, 0] / 2, pos[:, 1] / 2, pos[:, 2] / 2
        x, z, _, _ = _rot_f(x, z, sx, sz, k)
        nx, nz, _, _ = _rot_f(nor[:, 0], nor[:, 2], 0, 0, k)
        P = np.stack([x, y, z], 1)
        q = np.clip(np.round(P * 64), 0, 65535).astype('<u2')
        N3 = np.stack([nx, nor[:, 1], nz], 1).astype(float)
        # 22/11 (toit noir dans la vue web) : une couche d'un seul voxel (pans de toit) donne des normales NULLES
        # (les deux faces s'annulent) -> division par zéro dans le shader. Secours : normale du triangle, vers le haut.
        nul = np.linalg.norm(N3, axis=1) < 1e-3
        if nul.any() and len(P) % 3 == 0:
            T = P.reshape(-1, 3, 3)
            F = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
            F[F[:, 1] < 0] *= -1
            F /= np.maximum(np.linalg.norm(F, axis=1, keepdims=True), 1e-9)
            N3[nul] = np.repeat(F, 3, axis=0)[nul]
        n = np.clip(np.round(N3 * 127), -127, 127).astype('i1')
        key = '%s|%d|%d' % (g, 1 if a else 0, lay)
        a8 = np.clip(np.round(np.stack([ao, edge, alpha], 1) * 255), 0, 255).astype(np.uint8)   # occlusion, arête, opacité
        # sommets partagés : on dédoublonne (position, normale, occlusion, arête, opacité) -> géométrie indexée
        rows = np.concatenate([q.view(np.uint8).reshape(-1, 6), n.view(np.uint8).reshape(-1, 3), a8], 1)
        uniq, inv = np.unique(rows, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
        ix = inv.astype('<u4' if len(uniq) > 65535 else '<u2')
        out[key] = [base64.b64encode(np.ascontiguousarray(uniq[:, :6]).tobytes()).decode(),
                    base64.b64encode(np.ascontiguousarray(uniq[:, 6:9]).tobytes()).decode(),
                    base64.b64encode(np.ascontiguousarray(uniq[:, 9:12]).tobytes()).decode(),
                    base64.b64encode(ix.tobytes()).decode(), len(uniq) > 65535]
    return out


def _plan_vox(plan):
    import numpy as np
    sx, sy, sz = plan['size']
    v = np.frombuffer(base64.b64decode(plan['voxels']), dtype=np.uint8).reshape(sz, sy, sx, 2).transpose(2, 1, 0, 3)
    guids = [''] * 256
    for a, g in plan['materials'].items():
        guids[int(a)] = g
    return v[..., 0], v[..., 1], guids


def _uri(img):
    import modeles3d
    return modeles3d.data_uri(img)


def _reserve_images(data):
    """images en double (même texture pour plusieurs matériaux, arête = côté…) stockées une seule fois :
    data['img'] = [data URI] ; les champs btex / tex portent '#n'"""
    pool, idx = [], {}

    def ref(u):
        if not isinstance(u, str) or not u.startswith('data:'):
            return u
        if u not in idx:
            idx[u] = len(pool)
            pool.append(u)
        return '#%d' % idx[u]

    def walk(o):
        if isinstance(o, dict):
            return {k: walk(v) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(v) for v in o]
        return ref(o)
    data['btex'] = walk(data.get('btex', {}))
    data['tex'] = walk(data.get('tex', {}))
    data['img'] = pool
    # 21/11 : cubes GARDÉS même avec les surfaces lisses (vue simple = « Rendu réaliste » décoché)


def _btex_surf(data):
    """textures des matériaux de voxels affichés (surfaces lisses, sinon cubes) :
    {GUID: {'a': [côté, dessus, dessous], 'n': [...] ou None, 't': [m, m, m]}}"""
    try:
        import modeles3d
    except Exception:
        return
    guids = {k.split('|')[0] for k in data.get('surf') or {}}      # surfaces lisses ET cubes (vue simple)
    guids |= {q[4] for q in data.get('cubes', []) if len(q) > 4 and q[4]}
    for g in guids:
        r = modeles3d.textures_bloc(g)
        if r:
            data['btex'][g] = {'a': [_uri(t) for t in r['alb']],
                               'n': [_uri(t) for t in r['nrm']] if r['nrm'] else None, 't': r['tile']}
            if r.get('edge'):                  # textures d'arête (edge, edgeTop) des blocs de construction
                data['btex'][g]['e'] = [_uri(t) for t in r['edge']]
                data['btex'][g]['en'] = [_uri(t) for t in r['edge_nrm']] if r.get('edge_nrm') else None
                data['btex'][g]['eo'] = 1 if r.get('edge_only_side') else 0


def _blocs_data(cl):
    """(remplacé par _btex_surf, appelé après le calcul des surfaces)"""
    return {}


def write_html(plan, k, path, title=None, names=None, photo=None):
    """photo : (œil est, haut, nord, cible est, haut, nord, angle) en m, repère du plan -> la page s'ouvre sur ce point
    de vue, interface masquée (comparaison avec une photo)"""
    cl, ents, size = cubes(plan, k, with_mat=True)
    data = {'size': list(size), 'cubes': [list(q) for q in cl], 'ents': _ents_data(ents, names), 'photo': photo}
    data['btex'] = _blocs_data(cl)
    try:
        data['surf'] = _surf_data(*_plan_vox(plan), k, (size[2], size[1], size[0]) if k % 2 else size)
    except Exception:
        data['surf'] = {}
    _btex_surf(data)
    data['list'], data['icons'] = _icons_data(ents, names)
    data['meshes'], data['tex'] = _meshes_data(ents)
    t = title or plan.get('name', 'Construction')
    sub = (f'{size[0]} × {size[1]} × {size[2]} m · rotation {90 * (k % 4)}° · {len(plan.get("entities", []))} '
           f'objet(s) · flèche grise : nord')
    _reserve_images(data)
    import langue            # 26/11 : page traduite (textes fixes : langue.page ; titre et sous-titre : langue.tr)
    html = (langue.page(HTML).replace('__IMPORTMAP__', _importmap()).replace('__DATA__', json.dumps(data))
            .replace('__TITLE__', langue.tr(t).replace('<', ''))
            .replace('__SUB__', langue.tr(sub)).replace('__SUMMARY__', summary(ents, names)))
    open(path, 'w', encoding='utf-8').write(html)
    return path


# ================================================================ alentours : la copie dans son environnement
BG_RGB = (31, 35, 42)


def dim(hexcol, f=0.45):
    """couleur atténuée (mélangée au fond) pour les alentours"""
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    gray = (r + g + b) / 3
    r, g, b = (0.6 * c + 0.4 * gray for c in (r, g, b))          # un peu désaturé
    return '#%02x%02x%02x' % tuple(int(c * f + bg * (1 - f)) for c, bg in zip((r, g, b), BG_RGB))


def _scene_vox(world, c0, c1, copy_lo, copy_hi):
    """grille (M, Dn, guids, dim_from) des voxels de la scène : index local de matériau, + dim_from hors copie"""
    import numpy as np
    v0 = tuple(2 * c for c in c0)
    n = tuple(2 * (b - a + 1) for a, b in zip(c0, c1))
    M = np.zeros(n, dtype=np.uint8)
    Dn = np.zeros(n, dtype=np.uint8)
    loc, guids, dim_from = {}, [''], 120
    for o, (zone, v) in world.cells.items():
        if not all(v0[q] - 8 < o[q] < v0[q] + n[q] for q in range(3)):
            continue
        a = np.frombuffer(bytes(v), dtype=np.uint8).reshape(8, 8, 8, 2).transpose(2, 1, 0, 3)   # (x, y, z)
        lm = np.zeros(256, dtype=np.uint8)
        for m in np.unique(a[..., 0]):
            if m == 0:
                continue
            g = zone.materials[m].hex()
            if g not in loc and len(guids) < dim_from:
                loc[g] = len(guids)
                guids.append(g)
            lm[m] = loc.get(g, 0)
        sl_w, sl_c = [], []
        for q in range(3):
            lo_, hi_ = max(o[q], v0[q]), min(o[q] + 8, v0[q] + n[q])
            sl_w.append(slice(lo_ - v0[q], hi_ - v0[q]))
            sl_c.append(slice(lo_ - o[q], hi_ - o[q]))
        sub = a[tuple(sl_c)]
        M[tuple(sl_w)] = lm[sub[..., 0]]
        Dn[tuple(sl_w)] = sub[..., 1]
    # alentours : index décalé (assombris dans la page)
    X, Y, Z = np.meshgrid(*(np.arange(n[q]) + v0[q] for q in range(3)), indexing='ij')
    ins = (X >= copy_lo[0]) & (X <= copy_hi[0]) & (Y >= copy_lo[1]) & (Y <= copy_hi[1]) & \
          (Z >= copy_lo[2]) & (Z <= copy_hi[2])
    M = np.where((M > 0) & ~ins, M + dim_from, M).astype(np.uint8)
    return M, Dn, guids, dim_from


def scene(world, copy_lo, copy_hi, ents=(), margin=20, below=8, above=6, window=None):
    """Scène 3D (cubes de 1 m) du monde APRÈS la copie, autour de la copie [copy_lo, copy_hi] (voxels) :
    copie en couleurs vives, alentours (margin voxels sur les côtés) atténués.
    ents : positions des objets de la copie en m (monde). Renvoie (cubes, entités, taille) comme cubes()."""
    if window:                                     # fenêtre imposée (alentours FIXES : la copie décalée y bouge)
        lo, hi = window
    else:
        lo = (copy_lo[0] - margin, copy_lo[1] - below, copy_lo[2] - margin)
        hi = (copy_hi[0] + margin, copy_hi[1] + above, copy_hi[2] + margin)
    c0 = tuple(v // 2 for v in lo)
    c1 = tuple(v // 2 for v in hi)
    guid_cache = {}
    solid = {}
    for cx in range(c0[0], c1[0] + 1):
        for cz in range(c0[2], c1[2] + 1):
            for cy in range(c0[1], c1[1] + 1):
                cnt = {}
                zone = None
                for dx in (0, 1):
                    for dy in (0, 1):
                        for dz in (0, 1):
                            p = (2 * cx + dx, 2 * cy + dy, 2 * cz + dz)
                            o, _ = world.split(p)
                            cell = world.cells.get(o)
                            if cell is None:
                                continue
                            zone, v = cell
                            i = (p[0] - o[0]) + 8 * (p[1] - o[1]) + 64 * (p[2] - o[2])
                            m, d = v[2 * i], v[2 * i + 1]
                            if not m:
                                continue
                            key = (id(zone), m)
                            g = guid_cache.get(key)
                            if g is None:
                                g = guid_cache[key] = zone.materials[m].hex()
                            if d >= 100 or g not in TERRAIN:
                                cnt[g] = cnt.get(g, 0) + 1
                if sum(cnt.values()) >= 2:
                    g = max(cnt, key=cnt.get)
                    inside = all(a // 2 <= c <= b // 2 for a, c, b in zip(copy_lo, (cx, cy, cz), copy_hi))
                    col = color(g)
                    solid[(cx - c0[0], cy - c0[1], cz - c0[2])] = (col if inside else dim(col), g, 0 if inside else 1)
    # cube = (x, y, z, couleur, GUID du matériau, 1 si alentours) : textures du jeu dans la page web
    out = CubeList((x, y, z, *v) for (x, y, z), v in solid.items()
                   if any((x + dx, y + dy, z + dz) not in solid
                          for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))))
    try:
        out.vox = _scene_vox(world, c0, c1, copy_lo, copy_hi)
    except Exception:
        out.vox = None
    e2 = [(ex - c0[0], ey - c0[1], ez - c0[2], info) for ex, ey, ez, info in ents]
    size = tuple(b - a + 1 for a, b in zip(c0, c1))
    out.c0 = c0                                    # origine de la scène (m) : voxel v -> v / 2 - c0
    return out, e2, size


def write_html_scene(sc, path, title, sub='', names=None, extra=None):
    """extra : données en plus pour la page (ex. {'lien': True, 'version': '…'} : vue reliée à l'appli)"""
    cl, ents, size = sc
    data = {'size': list(size), 'cubes': [list(q) for q in cl], 'ents': _ents_data(ents, names)}
    data.update(extra or {})
    data['btex'] = _blocs_data(cl)
    data['surf'] = {}
    if getattr(cl, 'vox', None) is not None:
        try:
            if isinstance(cl.vox[0], str) and cl.vox[0] == 'plan':     # aperçu d'un plan (vue3d.cubes)
                _t, pl_, k_ = cl.vox
                data['k_apercu'] = k_ % 4     # 26/11 : la page tourne l'aperçu si l'appli a tourné depuis (F7)
                M, Dn, guids = _plan_vox(pl_)
                data['surf'] = _surf_data(M, Dn, guids, k_, size)
            else:
                M, Dn, guids, dim_from = cl.vox
                data['surf'] = _surf_data(M, Dn, guids, 0, size, dim_from)
        except Exception:
            pass
    _btex_surf(data)
    data['list'], data['icons'] = _icons_data(ents, names)
    data['meshes'], data['tex'] = _meshes_data(ents)
    _reserve_images(data)
    import langue            # 26/11 : page traduite (textes fixes : langue.page ; titre et sous-titre : langue.tr)
    html = (langue.page(HTML).replace('__IMPORTMAP__', _importmap(bool(data.get('lien'))))
            .replace('__DATA__', json.dumps(data))
            .replace('__TITLE__', langue.tr(title).replace('<', ''))
            .replace('__SUB__', langue.tr(sub or f'{size[0]} × {size[2]} m autour · copie en couleurs vives · '
                                                 f'flèche grise : nord'))
            .replace('__SUMMARY__', summary(ents, names)))
    open(path, 'w', encoding='utf-8').write(html)
    return path
