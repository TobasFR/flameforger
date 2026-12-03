"""Plans de construction : enregistrer une construction dans un fichier, la recoller plus tard,
plusieurs fois, dans n'importe quel monde (Enshrouded 1.0, format v6), ou l'envoyer à un ami.

Fichier .ecplan = JSON compressé zstd (pas de code exécutable : sûr à partager) :
  format, version, nom, date, size [sx, sy, sz] (voxels), anchor [x, y, z] (coin min du bloc cadre du bas,
  relatif au cadre), materials {index: GUID} (pour retrouver le bon matériau dans un autre monde),
  voxels (base64 de sx·sy·sz × (matériau, densité), x le plus rapide puis y puis z),
  entities [{u: position relative en unités 1/8192 voxel, rot: 5 o, template: GUID, section: type, rest: octets
  après l'index de modèle}], pieces [{min, size, raw: 20 o}].

Coller : la position/rotation se fait comme une copie (transform.Transform) ; les matériaux et modèles absents du
monde cible y sont ajoutés (case libre de la table des matériaux de la base ; modèle ajouté en fin de table).

py tools/plans.py enregistrer <save.ksd> X0 Y0 Z0 X1 Y1 Z1 AX AY AZ <nom> -o plan.ecplan
py tools/plans.py coller <save.ksd> <plan.ecplan> X Y Z [--rotation 90] [--sans-vide] -o sortie.ksd
"""
import base64
import datetime
import json
import os
import struct
import sys

from compression import zstd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import copier      # noqa: E402
import entites     # noqa: E402
import snapping    # noqa: E402
import transform   # noqa: E402

FORMAT = 'enshrouded-plan'
VQ = transform.VQ
NULL = bytes(16)


# ================================================================ enregistrer
def extract(data, lo, hi, anchor, name, markers=(), with_objects=True, log=print, world=None):
    """Plan de la construction voxels [lo, hi] (inclus). anchor = coin min du bloc cadre du bas (absolu)."""
    world = world or copier.World(data)     # world : monde déjà lu (non modifié) pour gagner du temps
    markers = set(markers)
    size = tuple(h - l + 1 for l, h in zip(lo, hi))
    vox = bytearray()
    mats = {}
    for z in range(lo[2], hi[2] + 1):
        for y in range(lo[1], hi[1] + 1):
            for x in range(lo[0], hi[0] + 1):
                p = (x, y, z)
                v = world.get(p)
                if v is None:
                    raise SystemExit(f'Le cadre sort des zones de base (voxel {p}).')
                if p in markers:
                    v = copier.AIR
                if v[0]:
                    o, _ = world.split(p)
                    g = world.cells[o][0].materials[v[0]]
                    key = next((k for k, gg in mats.items() if gg == g), None)
                    if key is None:
                        key = len(mats) + 1
                        mats[key] = g
                    v = (key, v[1])
                vox += bytes(v)
    plan = {'format': FORMAT, 'version': 1, 'name': name,
            'date': datetime.datetime.now().isoformat(timespec='seconds'),
            'size': list(size), 'anchor': [a - l for a, l in zip(anchor, lo)],
            'materials': {str(k): g.hex() for k, g in mats.items()},
            'voxels': base64.b64encode(bytes(vox)).decode(), 'entities': [], 'pieces': []}
    if with_objects:
        ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
        try:                       # noms donnés en jeu (coffres…) : gardés dans le plan, recréés au collage
            names = dict(entites.parse_custom_strings(entites.section_block(data, 'custom_strings'))[1])
        except (KeyError, ValueError):
            names = {}
        lo_m = tuple(v / 2 for v in lo)
        hi_m = tuple((v + 1) / 2 for v in hi)
        for sec in ec.sections:
            for g in sec['groups']:
                if g['special']:
                    continue
                for r in g['records']:
                    w = entites.to_world(g['cell'], entites.get_local(r))
                    if not all(a - 1e-6 <= c <= b + 1e-6 for a, c, b in zip(lo_m, w, hi_m)):
                        continue
                    if entites.has_own_float_position(g['cell'], r):
                        continue
                    v = struct.unpack_from('<Q', r, 0)[0]
                    loc = (v & 0x1FFFFF, (v >> 21) & 0x1FFFFF, v >> 42)
                    u = [c * entites.CELLQ + l - b * VQ for c, l, b in zip(g['cell'], loc, lo)]
                    ent = {'u': u, 'rot': bytes(r[8:13]).hex(),
                           'template': ec.templates[entites.template_index(r)].hex(),
                           'section': sec['hash'].hex(), 'rest': bytes(r[15:]).hex()}
                    if len(r) >= 28 and r[15] & 0x08 and names:
                        nm = names.get(struct.unpack_from('<Q', r, 20)[0])
                        if nm:
                            ent['name'] = nm
                    plan['entities'].append(ent)
        sn = snapping.Snapping(entites.unpack_block(entites.section_block(data, 'snapping'))[1])
        for bi, mn, sz, e in sn.pieces():
            mx = tuple(m + q - 1 for m, q in zip(mn, sz))
            if all(l <= a and b <= h for l, a, b, h in zip(lo, mn, mx, hi)):
                plan['pieces'].append({'min': [m - l for m, l in zip(mn, lo)], 'size': list(sz), 'raw': e.hex()})
    log(f'plan « {name} » : {size[0] / 2:g} × {size[1] / 2:g} × {size[2] / 2:g} m, {len(mats)} matériau(x), '
        f'{len(plan["entities"])} objet(s), {len(plan["pieces"])} pièce(s)')
    return plan


def save(plan, path):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    open(path, 'wb').write(zstd.compress(json.dumps(plan).encode('utf-8'), level=9))


def load(path):
    plan = json.loads(zstd.decompress(open(path, 'rb').read()).decode('utf-8'))
    if plan.get('format') != FORMAT:
        raise ValueError('ce fichier n\'est pas un plan de construction')
    return plan


def material_counts(plan):
    """{index: nombre de voxels} des matériaux utilisés par le plan"""
    vox = base64.b64decode(plan['voxels'])
    n = [0] * 256
    for m in vox[0::2]:
        n[m] += 1
    return {int(k): n[int(k)] for k in plan['materials'] if n[int(k)]}


def replace_materials(plan, repl, natural=()):
    """Nouveau plan où repl {index: GUID hex} remplace les matériaux. Passage construction <-> naturel :
    densité mise à 0 (construction) ou 255 (naturel, plein)."""
    pl = dict(plan)
    pl['materials'] = dict(plan['materials'])
    fix = {}
    for i, g in repl.items():
        old = pl['materials'][str(i)]
        if (old in natural) != (g in natural):
            fix[int(i)] = 255 if g in natural else 0
        pl['materials'][str(i)] = g
    if fix:
        vox = bytearray(base64.b64decode(plan['voxels']))
        for k in range(0, len(vox), 2):
            d = fix.get(vox[k])
            if d is not None:
                vox[k + 1] = d
        pl['voxels'] = base64.b64encode(bytes(vox)).decode('ascii')
    pl['date'] = datetime.datetime.now().isoformat(timespec='seconds')
    return pl


CHEST_SECTION = '18473db2'


def chests(plan):
    """[(index de l'entité, entité)] des coffres du plan (section coffres, sans les mannequins)"""
    import noms_jeu
    out = []
    for i, e in enumerate(plan['entities']):
        if e['section'] != CHEST_SECTION:
            continue
        n = (noms_jeu.template_name(e['template']) or '').lower()
        if 'mannequin' in n:
            continue
        out.append((i, e))
    return out


def set_chest_name(e, name):
    """nom d'un coffre de plan ('' = sans nom : drapeau 0x08 et identifiant retirés du rest)"""
    name = (name or '').strip()[:64]
    if name:
        e['name'] = name
        return
    e.pop('name', None)
    rest = bytes.fromhex(e['rest'])
    if len(rest) >= 13 and rest[0] & 0x08:
        e['rest'] = (bytes([rest[0] & ~0x08 & 0xFF]) + rest[1:5] + rest[13:]).hex()


def summary(plan):
    sx, sy, sz = plan['size']
    return (f'{sx / 2:g} × {sy / 2:g} × {sz / 2:g} m · {len(plan["entities"])} objet(s) · '
            f'{len(plan["pieces"])} pièce(s)')


# ================================================================ coller
def transform_for(plan, dest_lo, k):
    size = plan['size']
    hi = tuple(s - 1 for s in size)
    a = plan['anchor']
    low = [(a[0] + dx, a[1] + dy, a[2] + dz) for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)]
    return transform.Transform.for_markers((0, 0, 0), hi, k, low, dest_lo)


# ================================================================ point d'accroche choisi dans la vue 3D
# 22/11 (demande : « permettre de sélectionner le bloc sur lequel c'est accroché dans la vue 3D ») : un bloc du plan
# (voxel relatif au coin min du cadre NON tourné) se pose sur le bloc destination, au lieu d'un point de la boîte.
ACCROCHES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon', 'accroches.json')


def cadre_inverse(t, v):
    """voxel v de la copie (Transform t) -> voxel relatif au coin min du cadre non tourné (inverse de t.voxel)"""
    qx, qy, qz = (a - d for a, d in zip(v, t.D))
    Sx, _, Sz = t.S
    k = t.k % 4
    if k == 0:
        px, pz = qx, qz
    elif k == 1:
        px, pz = Sx - 1 - qz, qx
    elif k == 2:
        px, pz = Sx - 1 - qx, Sz - 1 - qz
    else:
        px, pz = qz, Sz - 1 - qx
    return tuple(max(0, min(s - 1, int(c))) for c, s in zip((px, qy, pz), t.S))


def decal_bloc(t, p, cible):
    """décalage (voxels) qui pose le voxel p (relatif au cadre) de la copie t EXACTEMENT sur `cible` (hauteur
    comprise, 22/11 : Maj + Pg↑ / Pg↓ en jeu prend le bloc du dessus / dessous comme fixation)"""
    w = t.voxel(tuple(l + int(c) for l, c in zip(t.lo, p)))
    return (cible[0] - w[0], cible[1] - w[1], cible[2] - w[2])


def voxel_plein(plan, p):
    """voxel plein du plan le plus proche de p (bloc cliqué dans la vue 3D, dessinée en cubes de 1 m : le point
    touché peut tomber sur la moitié vide d'un cube) : même colonne en descendant puis en montant, puis voisins"""
    sx, sy, sz = plan['size']
    vox = base64.b64decode(plan['voxels'])
    x0, y0, z0 = (int(c) for c in p)

    def plein(x, y, z):
        return 0 <= x < sx and 0 <= y < sy and 0 <= z < sz and vox[2 * (x + sx * (y + sy * z))] != 0
    for dx, dz in [(0, 0)] + [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]:
        for dy in (0, -1, -2, 1):
            if plein(x0 + dx, y0 + dy, z0 + dz):
                return (x0 + dx, y0 + dy, z0 + dz)
    return (x0, y0, z0)


def lire_accroches():
    try:
        return json.load(open(ACCROCHES, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def accroche_de(plan_file):
    """{'bloc': [x, y, z]} choisi dans la vue 3D pour ce plan (nom du fichier .ecplan), ou None"""
    p = lire_accroches().get(os.path.basename(plan_file or ''))
    return {'bloc': [int(c) for c in p]} if p else None


def garder_accroche(plan_file, p):
    d = lire_accroches()
    d[os.path.basename(plan_file)] = [int(c) for c in p]
    tmp = ACCROCHES + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, ACCROCHES)


def paste(data, plan, dest_lo, k=0, skip_air=False, log=print, remove=(), return_world=False, clear=False,
          differe=False):
    """Colle le plan dans la sauvegarde `data` : son bloc d'ancrage (bloc cadre du bas) tombe sur dest_lo.
    remove : voxels à vider avant (ex. le bloc destination). clear (« vider la zone ») : les objets (sauf PNJ) et
    pièces déjà dans la boîte de destination sont retirés avant le collage. Renvoie les octets du nouveau fichier."""
    world = copier.World(data)
    t = transform_for(plan, dest_lo, k)
    sx, sy, sz = plan['size']
    vox = base64.b64decode(plan['voxels'])
    mats = {int(k_): bytes.fromhex(g) for k_, g in plan['materials'].items()}
    for p in remove:
        if world.get(p) is not None:
            world.set(p, copier.AIR)
    # destination dans les zones ?
    corners = [t.voxel((x, y, z)) for x in (0, sx - 1) for y in (0, sy - 1) for z in (0, sz - 1)]
    lo = tuple(min(c[i] for c in corners) for i in range(3))
    hi = tuple(max(c[i] for c in corners) for i in range(3))
    missing = 0
    remap = {}           # (id zone, index plan) -> index table de la zone
    added = []
    i = 0
    for z in range(sz):
        for y in range(sy):
            for x in range(sx):
                m, d = vox[i], vox[i + 1]
                i += 2
                if skip_air and m == 0 and d == 0:
                    continue
                q = t.voxel((x, y, z))
                o, _ = world.split(q)
                if o not in world.cells:
                    missing += 1
                    continue
                if m:
                    zone = world.cells[o][0]
                    key = (id(zone), m)
                    if key not in remap:
                        g = mats[m]
                        if g in zone.materials[1:]:
                            remap[key] = zone.materials.index(g, 1)
                        else:
                            free = next((j for j in range(1, 256) if zone.materials[j] == NULL), None)
                            if free is None:
                                raise SystemExit('table des matériaux de la base pleine : impossible d\'ajouter '
                                                 'un matériau du plan.')
                            zone.materials[free] = g
                            remap[key] = free
                            added.append(free)
                            world.dirty.add(zone.name)
                    m = remap[key]
                world.set(q, (m, d))
    if missing:
        raise SystemExit(f'{missing} voxels de la copie tombent hors des zones de base (entre {lo} et {hi}). '
                         'Rapproche la destination d\'un autel ou agrandis la base.')
    log(f'plan collé : copie de {lo} à {hi}, rotation {90 * (k % 4)}°'
        + (f' ; {len(added)} matériau(x) ajouté(s) à la table de la base' if added else ''))
    extra = {}
    # ---- objets et pièces déjà présents dans la boîte de destination : retirés (clear) ou seulement comptés
    head, raw = entites.unpack_block(entites.section_block(data))
    ec = entites.EntityChunk(raw)
    lo_m, hi_m = [v / 2 for v in lo], [(v + 1) / 2 for v in hi]
    for e_ in plan.get('entities', []):      # boîte élargie aux origines des objets du plan (murs enfoncés dans le
        p_ = [c / entites.Q for c in t.units(tuple(e_['u']))]   # sol, débords de toit…) : leurs anciennes versions
        lo_m = [min(a, b - 0.3) for a, b in zip(lo_m, p_)]       # sont retirées aussi par « vider la zone »
        hi_m = [max(a, b + 0.3) for a, b in zip(hi_m, p_)]
    gone = ec.clear_box(tuple(lo_m), tuple(hi_m), dry=not clear)
    n_gone, n_full = entites.summarize_gone(gone)
    s_head, s_raw = entites.unpack_block(entites.section_block(data, 'snapping'))
    sn = snapping.Snapping(s_raw)
    p_gone = sn.clear_box(lo, hi, dry=not clear)
    log(('zone vidée' if clear else 'déjà dans la zone') + f' : {n_gone} objet(s), {p_gone} pièce(s)'
        + (' retirés' if clear else ' (gardés)') + f' ; coffres non vides : {n_full}')
    if gone:
        log('objets de la zone : ' + entites.describe_gone(ec, gone))
    names_blk = entites.drop_names(data, entites.name_ids(gone), log) if clear else None
    if names_blk is not None:
        extra['custom_strings'] = names_blk
    if clear and n_gone and not plan['entities']:
        new_raw = ec.serialize()
        entites.EntityChunk(new_raw)
        extra['entity_chunk00'] = entites.pack_block(head, new_raw)
    if clear and p_gone and not plan['pieces']:
        new_raw = sn.serialize()
        snapping.Snapping(new_raw)
        extra['snapping'] = entites.pack_block(s_head, new_raw)
    # ---- objets
    if plan['entities']:
        n_added_t = 0
        names = None                       # (en-tête, entrées) du bloc custom_strings si des objets sont nommés
        if any(e.get('name') for e in plan['entities']):
            try:
                names = entites.parse_custom_strings(names_blk if names_blk is not None else
                                                     entites.section_block(data, 'custom_strings'))
            except (KeyError, ValueError) as ex:
                log(f'noms des coffres ignorés : {ex}')
        for e in plan['entities']:
            g = bytes.fromhex(e['template'])
            if g in ec.templates:
                ti = ec.templates.index(g)
            else:
                ec.templates.append(g)
                ec.nt += 1
                ti = ec.nt - 1
                n_added_t += 1
            nu = t.units(tuple(e['u']))
            ncell = tuple(c // entites.CELLQ for c in nu)
            nl = [c - kk * entites.CELLQ for c, kk in zip(nu, ncell)]
            nv = nl[0] | (nl[1] << 21) | (nl[2] << 42)
            rest = bytes.fromhex(e['rest'])
            if names is not None and e.get('name') and len(rest) >= 5:
                import random
                used_ids = {s for s, _ in names[1]}
                sid = random.getrandbits(64)
                while sid in used_ids or sid == 0:
                    sid = random.getrandbits(64)
                names[1].append((sid, e['name'][:64]))
                rest = entites.name_rest(rest, sid)
            if e['section'] == entites.ANIMAL_SECTION:     # animal : sa position float = position de collage
                rest = entites.animal_set_pos(rest, entites.to_world(ncell, [c / entites.Q for c in nl]))
            rec = (struct.pack('<Q', nv) + transform.rotate_rot5(bytes.fromhex(e['rot']), t.k)
                   + struct.pack('<H', ti) + rest)
            sec = next((s_ for s_ in ec.sections if s_['hash'].hex() == e['section']), None)
            if sec is None:
                raise SystemExit(f'type de section inconnu {e["section"]}')
            tgt = next((g_ for g_ in sec['groups'] if g_['cell'] == ncell and not g_['special']), None)
            if tgt is None:
                tgt = {'off': None, 'cell': ncell, 'records': [], 'special': False}
                sec['groups'].append(tgt)
                ec.groups.append(tgt)
            tgt['records'].append(rec)
        new_raw = ec.serialize()
        entites.EntityChunk(new_raw)
        extra['entity_chunk00'] = entites.pack_block(head, new_raw)
        if names is not None:
            blk = entites.build_custom_strings(*names)
            entites.parse_custom_strings(blk)
            extra['custom_strings'] = blk
            log(f'noms donnés : {sum(1 for e in plan["entities"] if e.get("name"))}')
        log(f'objets collés : {len(plan["entities"])}'
            + (f' ; {n_added_t} modèle(s) ajouté(s) au monde' if n_added_t else ''))
    # ---- pièces
    if plan['pieces']:
        head = s_head
        n, failed = 0, 0
        for pc in plan['pieces']:
            e = bytes.fromhex(pc['raw'])
            nmn, nsz = t.box(tuple(pc['min']), tuple(pc['size']))
            tgt = None
            for tj, b in enumerate(sn.bases):
                dx, dz = nmn[0] - b['ox'] * 128, nmn[2] - b['oz'] * 128
                if 0 <= dx < 256 and 0 <= dz < 256:
                    tgt = (tj, dx, dz)
                    break
            if tgt is None:
                failed += 1
                continue
            tj, dx, dz = tgt
            ne = bytearray(e)
            struct.pack_into('<H', ne, 8, nmn[1])
            ne[10], ne[11] = dx, dz
            ne[12], ne[13], ne[14] = nsz
            ne[15] = t.orient(e[15])
            sn.bases[tj]['entries'].insert(0, bytes(ne))
            n += 1
        log(f'pièces collées : {n}' + (f' ; impossibles : {failed}' if failed else ''))
        if n or (clear and p_gone):
            new_raw = sn.serialize()
            snapping.Snapping(new_raw)
            extra['snapping'] = entites.pack_block(head, new_raw)
    # differe (21/11) : l'encodage du fichier (~3 s) n'est fait qu'au moment de l'écrire (« Appliquer »)
    out = (lambda: world.save(extra)) if differe else world.save(extra)
    if return_world:
        return out, t, world
    return out, t


def main():
    a = sys.argv[1:]
    out = a[a.index('-o') + 1] if '-o' in a else None
    if a[0] == 'enregistrer':
        save_path = a[1]
        x0, y0, z0, x1, y1, z1, ax, ay, az = (int(v) for v in a[2:11])
        lo = (min(x0, x1), min(y0, y1), min(z0, z1))
        hi = (max(x0, x1), max(y0, y1), max(z0, z1))
        plan = extract(open(save_path, 'rb').read(), lo, hi, (ax, ay, az), a[11])
        save(plan, out or f'{a[11]}.ecplan')
    elif a[0] == 'coller':
        data = open(a[1], 'rb').read()
        plan = load(a[2])
        dest = tuple(int(v) for v in a[3:6])
        k = int(a[a.index('--rotation') + 1]) // 90 if '--rotation' in a else 0
        res, _ = paste(data, plan, dest, k, skip_air='--sans-vide' in a)
        open(out or 'archives/sortie/world0_plan.ksd', 'wb').write(res)
        print('écrit', out)


if __name__ == '__main__':
    main()
