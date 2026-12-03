"""Copier-coller d'une construction entre deux endroits d'un monde, à l'aide de blocs repères.

Repères posés en jeu (blocs 1 m = 2x2x2 voxels) :
  - 2 blocs « CADRE » (même matériau) aux deux coins opposés de la construction :
    un en bas, un en haut à l'opposé. Le cadre = la boîte englobant ces 2 blocs (blocs compris).
  - 1 bloc « DESTINATION » (autre matériau) : la copie est placée de sorte que le bloc CADRE
    du bas tombe sur le bloc DESTINATION.
Les blocs repères sont retirés (remplacés par de l'air) à l'original et dans la copie.
Le contenu du cadre est copié tel quel, air compris. Pas de rotation (pour l'instant).
OBJETS (meubles, coffres, plantes… = section entity_chunk00) : ceux dont la position est dans le cadre
sont copiés avec le même décalage (orientation conservée, inventaires copiés tels quels).
Les PNJ / animaux (entités avec position float) ne sont jamais copiés. --sans-objets : voxels seuls.
PIÈCES DE CONSTRUCTION (murs, sols, toits… = section snapping) : celles entièrement dans le cadre
sont recopiées avec le même décalage (taille, orientation, type conservés).
La destination doit être entièrement dans une zone de base (sinon le jeu ne sauvegarde pas les voxels).

Usage :
  py tools/copier.py <sauvegarde.ksd> --avant <capture_avant.ksd> [-o archives/sortie/world0_copie.ksd]
      -> détection automatique : repères = voxels apparus depuis la capture « avant » ;
         le matériau présent en 2 blocs = cadre, celui en 1 bloc = destination.
         Seuls les blocs NOUVEAUX servent de repères : leur matériau peut exister ailleurs (même dans
         la construction). Il faut juste 2 matériaux différents pour le cadre et la destination, et ne rien
         changer d'autre en jeu entre la capture « avant » et la pose des repères.
  py tools/copier.py <sauvegarde.ksd> --cadre 0xNN --dest 0xMM [-o …]
      -> repères donnés par leurs index de matériau.
  py tools/copier.py <sauvegarde.ksd> --boite X0 Y0 Z0 X1 Y1 Z1 --vers X Y Z [-o …]
      -> sans repères : cadre et destination (coin minimum de la copie) en coordonnées voxel
         (1 voxel = 0,5 m ; voxel = mètres × 2). Utile vers une autre base, loin.
  --rotation 90|180|270 : tourne la copie autour de la verticale (quarts de tour ; voxels, objets et pièces).
N'écrit jamais dans le dossier du jeu : le fichier produit est à copier à la main.
"""
import argparse
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ksd import load                                     # noqa: E402
from ksd_write import rebuild_file, zones_exact, zone_voxels, build_zone_block  # noqa: E402
import entites                                           # noqa: E402
import snapping                                          # noqa: E402
import transform                                         # noqa: E402

AIR = (0, 0)
# matériaux laissés en place par le mode « couper » : terrain naturel (1, 2) et socle d'autel (0x42, 0x4F)
NATURELS = {0x01, 0x02, 0x42, 0x4F}


class World:
    """Accès voxel par voxel à toutes les bases d'une sauvegarde."""

    def __init__(self, data):
        self.data = data
        self.zones = zones_exact(data)
        self.cells = {}      # origine cellule -> (zone, bytearray 1024) ; None = hors boîte
        self.dirty = set()
        for z in self.zones:
            for o, v in zone_voxels(z).items():
                if v is not None:
                    self.cells[o] = (z, bytearray(v))

    @staticmethod
    def split(p):
        o = tuple(c // 8 * 8 for c in p)
        x, y, z = (c - oc for c, oc in zip(p, o))
        return o, x + 8 * y + 64 * z

    def get(self, p):
        o, i = self.split(p)
        if o not in self.cells:
            return None
        v = self.cells[o][1]
        return v[2 * i], v[2 * i + 1]

    def set(self, p, md):
        o, i = self.split(p)
        if o not in self.cells:
            raise KeyError(p)
        zone, v = self.cells[o]
        v[2 * i], v[2 * i + 1] = md
        self.dirty.add(zone.name)

    def voxels_with(self, materials):
        out = collections.defaultdict(list)
        for o, (z, v) in self.cells.items():
            for i in range(512):
                m = v[2 * i]
                if m in materials:
                    out[m].append((o[0] + i % 8, o[1] + (i // 8) % 8, o[2] + i // 64))
        return out

    def save(self, extra=None):
        rep = dict(extra or {})
        for z in self.zones:
            if z.name in self.dirty:
                vox = {o: bytes(v) for o, (zz, v) in self.cells.items() if zz is z}
                rep[z.name] = build_zone_block(z, vox)
        return rebuild_file(self.data, rep)


def clusters(points):
    """Regroupe des voxels en blocs (composantes connexes, voisinage 26)."""
    left = set(points)
    out = []
    while left:
        start = left.pop()
        comp, todo = [start], [start]
        while todo:
            x, y, z = todo.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        q = (x + dx, y + dy, z + dz)
                        if q in left:
                            left.remove(q)
                            comp.append(q)
                            todo.append(q)
        out.append(comp)
    return out


def bbox(pts):
    return tuple(min(p[k] for p in pts) for k in range(3)), tuple(max(p[k] for p in pts) for k in range(3))


def detect_by_diff(world, before):
    """Matériaux des repères = voxels non-air apparus depuis la capture « avant »."""
    old = World(before)
    new_pts = collections.defaultdict(list)
    for o, (z, v) in world.cells.items():
        ov = old.cells.get(o)
        for i in range(512):
            m = v[2 * i]
            if m and (ov is None or ov[1][2 * i] != m):
                new_pts[m].append((o[0] + i % 8, o[1] + (i // 8) % 8, o[2] + i // 64))
    found = {m: clusters(p) for m, p in new_pts.items()}
    cadre = [m for m, c in found.items() if len(c) == 2]
    dest = [m for m, c in found.items() if len(c) == 1]
    if len(cadre) != 1 or len(dest) != 1:
        desc = ', '.join(f'0x{m:02x}: {len(c)} bloc(s)' for m, c in found.items())
        raise SystemExit(f'Repères ambigus. Nouveaux voxels par matériau : {desc or "aucun"}.\n'
                         'Attendu : un matériau en 2 blocs (cadre) et un autre en 1 bloc (destination).')
    # on renvoie les POSITIONS des nouveaux blocs : le matériau peut donc exister ailleurs dans la base
    return cadre[0], dest[0], found[cadre[0]], found[dest[0]][0]


def run(world, mat_cadre, mat_dest, log=print, cadre_blocks=None, dest_block=None, rotation=0, cut=False,
        skip_air=False, offset=(0, 0, 0)):
    """Repères -> cadre, transformation (rotation par quarts de tour) et copie des voxels.
    Renvoie la transformation (transform.Transform) à passer à copy_objects."""
    if cadre_blocks is not None and dest_block is not None:
        cad, dst = cadre_blocks, [dest_block]
    else:
        pts = world.voxels_with({mat_cadre, mat_dest})
        cad = clusters(pts[mat_cadre])
        dst = clusters(pts[mat_dest])
    if len(cad) != 2 or len(dst) != 1:
        raise SystemExit(f'Il faut 2 blocs cadre (trouvés : {len(cad)}) et 1 bloc destination (trouvés : {len(dst)}) '
                         'dans les zones de base.')
    (lo1, hi1), (lo2, hi2) = bbox(cad[0]), bbox(cad[1])
    low = cad[0] if lo1[1] <= lo2[1] else cad[1]
    box_lo = tuple(min(a, b) for a, b in zip(lo1, lo2))
    box_hi = tuple(max(a, b) for a, b in zip(hi1, hi2))
    d_lo, _ = bbox(dst[0])
    d_lo = tuple(a + o for a, o in zip(d_lo, offset))      # décalage choisi dans le compagnon (voxels)
    t = transform.Transform.for_markers(box_lo, box_hi, rotation, low, d_lo)
    size = tuple(b - a + 1 for a, b in zip(box_lo, box_hi))
    log(f'cadre : {box_lo} -> {box_hi}  ({size[0] / 2:g} x {size[1] / 2:g} x {size[2] / 2:g} m)')
    log(f'bloc du bas du cadre : {bbox(low)[0]} ; destination : {d_lo} ; rotation {90 * (rotation % 4)}° ; '
        f'copie de {t.D} à {tuple(d + s - 1 for d, s in zip(t.D, t.size))}')
    markers = set(cad[0]) | set(cad[1]) | set(dst[0])
    copy_voxels(world, t, markers, log, cut=cut, skip_air=skip_air)
    return t


def copy_voxels(world, t, markers=(), log=print, cut=False, skip_air=False):
    """Copie les voxels du cadre de t (transform.Transform) à leur place tournée ; repères -> air.
    cut=True (couper-coller) : retire ensuite de l'original les voxels construits (pas le terrain naturel
    NATURELS), sauf là où la copie vient d'être écrite (si l'original et la copie se chevauchent)."""
    markers = set(markers)
    box_lo, box_hi = t.lo, t.hi
    # 1) lire le contenu du cadre (repères -> air)
    content = {}
    for x in range(box_lo[0], box_hi[0] + 1):
        for y in range(box_lo[1], box_hi[1] + 1):
            for z in range(box_lo[2], box_hi[2] + 1):
                p = (x, y, z)
                v = world.get(p)
                if v is None:
                    raise SystemExit(f'Le cadre sort des zones de base (voxel {p}).')
                content[p] = AIR if p in markers else v
    # 2) vérifier que la destination est dans les zones
    dest = {p: t.voxel(p) for p in content}
    missing = [q for q in dest.values() if world.get(q) is None]
    if missing:
        lo, hi = bbox(missing)
        raise SystemExit(f'{len(missing)} voxels de la copie tombent hors des zones de base '
                         f'(entre {lo} et {hi}). Rapproche la destination d\'un autel ou agrandis la base.')
    # 3) retirer les repères, écrire la copie
    for p in markers:
        world.set(p, AIR)
    for p, v in content.items():
        if skip_air and v == AIR:      # coller sans le vide : on ne creuse pas la destination
            continue
        world.set(dest[p], v)
    n = sum(1 for v in content.values() if v != AIR)
    log(f'copié : {len(content)} voxels dont {n} non vides ; bases modifiées : {sorted(world.dirty)}')
    if cut:
        written = set(dest.values())
        gone = collections.Counter()
        for p, v in content.items():
            if v != AIR and v[0] not in NATURELS and p not in written:
                world.set(p, AIR)
                gone[v[0]] += 1
        log(f'couper : {sum(gone.values())} voxels construits retirés de l\'original '
            f'(matériaux {", ".join(f"0x{m:02x}×{k}" for m, k in gone.most_common())}) ; terrain naturel conservé')


def dest_box(t):
    """boîte de destination (voxels, bornes incluses) d'une transform.Transform"""
    return tuple(t.D), tuple(d + s - 1 for d, s in zip(t.D, t.size))


def copy_objects(data, t, log=print, cut=False, clear=False, copy=True):
    """Copie les objets puis les pièces du cadre de t (transform.Transform).
    clear (« vider la zone ») : retire d'abord les objets (sauf PNJ) et pièces déjà dans la boîte de destination,
    sauf ceux de l'original (boîte source) ; sinon ils sont seulement comptés. copy=False : ne copie rien.
    Renvoie {nom de section: nouveau bloc} pour les sections modifiées."""
    head, raw = entites.unpack_block(entites.section_block(data))
    ec = entites.EntityChunk(raw)
    if ec.serialize() != raw:
        raise SystemExit('entity_chunk00 : relecture non identique, objets non copiés par sécurité.')
    lo_m = tuple(v / 2 for v in t.lo)                     # 1 voxel = 0,5 m
    hi_m = tuple((v + 1) / 2 for v in t.hi)
    d_lo, d_hi = dest_box(t)
    in_src = lambda w: all(a - 1e-6 <= c <= b + 1e-6 for a, c, b in zip(lo_m, w, hi_m))  # noqa: E731
    gone = ec.clear_box(tuple(v / 2 for v in d_lo), tuple((v + 1) / 2 for v in d_hi), keep=in_src, dry=not clear)
    n_gone, n_full = entites.summarize_gone(gone)
    if gone:
        log('objets de la zone : ' + entites.describe_gone(ec, gone))
    n = 0
    if copy:
        log(f'objets : recherche dans {lo_m} -> {hi_m} m')
        n, skipped = ec.copy_transform(lo_m, hi_m, t, log=log, cut=cut)
        log(f'objets {"déplacés" if cut else "copiés"} : {n} ; ignorés (PNJ/mobiles) : {skipped}')
    out = {}
    if n or (clear and n_gone):
        new_raw = ec.serialize()
        entites.EntityChunk(new_raw)                      # contrôle : la nouvelle section se relit
        out['entity_chunk00'] = entites.pack_block(head, new_raw)
    if clear:
        blk = entites.drop_names(data, entites.name_ids(gone), log)
        if blk is not None:
            out['custom_strings'] = blk
    out.update(copy_pieces(data, t, log, cut=cut, clear=clear, copy=copy, gone=(n_gone, n_full)))
    return out


def copy_pieces(data, t, log=print, cut=False, clear=False, copy=True, gone=(0, 0)):
    """Copie les pièces de construction (section snapping) entièrement dans le cadre de t."""
    head, raw = entites.unpack_block(entites.section_block(data, 'snapping'))
    sn = snapping.Snapping(raw)
    if sn.serialize() != raw:
        raise SystemExit('snapping : relecture non identique, pièces non copiées par sécurité.')
    d_lo, d_hi = dest_box(t)
    touches_src = lambda mn, mx: all(a <= h and l <= b for l, a, b, h in zip(t.lo, mn, mx, t.hi))  # noqa: E731
    p_gone = sn.clear_box(d_lo, d_hi, keep=touches_src, dry=not clear)
    log(('zone vidée' if clear else 'déjà dans la zone') + f' : {gone[0]} objet(s), {p_gone} pièce(s)'
        + (' retirés' if clear else ' (gardés)') + f' ; coffres non vides : {gone[1]}')
    n, failed = 0, 0
    if copy:
        log('pièces de construction (snapping) :')
        n, failed = sn.copy_transform(t.lo, t.hi, t, log=log, cut=cut)
        log(f'pièces copiées : {n}' + (f' ; impossibles : {failed}' if failed else '')
            + (' (déplacées : originaux retirés)' if cut and n else ''))
    if not n and not (clear and p_gone):
        return {}
    new_raw = sn.serialize()
    snapping.Snapping(new_raw)
    return {'snapping': entites.pack_block(head, new_raw)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('save')
    ap.add_argument('--avant')
    ap.add_argument('--cadre', type=lambda s: int(s, 0))
    ap.add_argument('--dest', type=lambda s: int(s, 0))
    ap.add_argument('-o', '--out', default='archives/sortie/world0_copie.ksd')
    ap.add_argument('--sans-objets', action='store_true', help='ne copier que les voxels')
    ap.add_argument('--boite', type=int, nargs=6, metavar=('X0', 'Y0', 'Z0', 'X1', 'Y1', 'Z1'))
    ap.add_argument('--vers', type=int, nargs=3, metavar=('X', 'Y', 'Z'))
    ap.add_argument('--sans-vide', action='store_true',
                    help="ne pas copier l'air du cadre (colle par-dessus sans creuser ni effacer)")
    ap.add_argument('--couper', action='store_true',
                    help='couper-coller : retire l\'original (blocs construits, objets, pièces) après la copie')
    ap.add_argument('--rotation', type=int, default=0, choices=(0, 90, 180, 270),
                    help='rotation de la copie autour de la verticale (degrés)')
    a = ap.parse_args()
    world = World(load(a.save))
    if a.boite:
        if not a.vers:
            raise SystemExit('--boite demande --vers X Y Z')
        lo = tuple(min(a.boite[k], a.boite[k + 3]) for k in range(3))
        hi = tuple(max(a.boite[k], a.boite[k + 3]) for k in range(3))
        t = transform.Transform(lo, hi, a.rotation // 90, tuple(a.vers))
        print(f'cadre : {lo} -> {hi} ; rotation {a.rotation}° ; copie de {t.D} à '
              f'{tuple(d + s - 1 for d, s in zip(t.D, t.size))}')
        data = world.data
        copy_voxels(world, t, cut=a.couper, skip_air=a.sans_vide)
        extra = {} if a.sans_objets else copy_objects(data, t, cut=a.couper)
        out = world.save(extra)
        os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
        open(a.out, 'wb').write(out)
        print(f'écrit : {a.out} ({len(out)} o) — à copier en world0.ksd dans le dossier du jeu (jeu fermé).')
        return
    blocks = (None, None)
    if a.cadre is not None and a.dest is not None:
        mc, md = a.cadre, a.dest
    elif a.avant:
        mc, md, cb, db = detect_by_diff(world, load(a.avant))
        blocks = (cb, db)
    else:
        raise SystemExit('Donne --avant <capture> ou --cadre/--dest.')
    print(f'matériau cadre 0x{mc:02x}, matériau destination 0x{md:02x}')
    data = world.data
    t = run(world, mc, md, cadre_blocks=blocks[0], dest_block=blocks[1], rotation=a.rotation // 90, cut=a.couper,
            skip_air=a.sans_vide)
    extra = {} if a.sans_objets else copy_objects(data, t, cut=a.couper)
    out = world.save(extra)
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'wb') as f:
        f.write(out)
    print(f'écrit : {a.out} ({len(out)} o) — à copier en world0.ksd dans le dossier du jeu (jeu fermé).')


if __name__ == '__main__':
    main()
