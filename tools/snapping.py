"""Section « snapping » des sauvegardes .ksd : boîtes des pièces de construction (murs, sols, toits…).

Format (décodé le 2026-11-17 ; lecteur du jeu : 0x14099da70 puis 0x140997aa0 par base) — section zstd :
  'SBV2' ; u16 nb_bases ; pour chaque base :
      u16 ox, u16 oz      origine de la région (unités de 64 m = 128 voxels ; < 160)
      u32 n               nombre de pièces
      n × 20 o :
        0–3   u32  forme/matériau (non unique)      4–7  u32 type de pièce (ex. e620cbd0 = toit)
        8–9   u16  y (voxel, absolu)                 10   u8  x - 128·ox   11  u8  z - 128·oz
        12–14 u8×3 taille sx, sy, sz (voxels, non nulles)   15  u8 orientation (0–3)
        16–18 3 valeurs sur 6 bits                   19   inutilisé
  Les octets après la dernière base ne sont PAS lus par le jeu (reste de tampon) : conservés tels quels.
  Les nouvelles pièces sont ajoutées par le jeu en TÊTE de la liste de leur base.

py tools/snapping.py <save.ksd>  : liste des pièces (position monde en voxels)
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
import entites  # noqa: E402  (section_block, unpack_block, pack_block)

MAGIC = b'SBV2'


class Snapping:
    def __init__(self, raw):
        if raw[:4] != MAGIC:
            raise ValueError(f'signature inattendue {raw[:4]!r}')
        self.raw = raw
        nb = struct.unpack_from('<H', raw, 4)[0]
        p = 6
        self.bases = []
        for _ in range(nb):
            ox, oz, n = struct.unpack_from('<HHI', raw, p)
            p += 8
            ents = [bytes(raw[p + 20 * k:p + 20 * k + 20]) for k in range(n)]
            p += 20 * n
            self.bases.append({'ox': ox, 'oz': oz, 'entries': ents})
        self.tail = bytes(raw[p:])          # non lu par le jeu

    def serialize(self):
        out = bytearray(MAGIC + struct.pack('<H', len(self.bases)))
        for b in self.bases:
            out += struct.pack('<HHI', b['ox'], b['oz'], len(b['entries']))
            for e in b['entries']:
                out += e
        return bytes(out + self.tail)

    @staticmethod
    def box(base, e):
        """(min voxel x, y, z), (taille x, y, z)"""
        x = base['ox'] * 128 + e[10]
        z = base['oz'] * 128 + e[11]
        y = struct.unpack_from('<H', e, 8)[0]
        return (x, y, z), (e[12], e[13], e[14])

    def pieces(self):
        for bi, b in enumerate(self.bases):
            for e in b['entries']:
                mn, sz = self.box(b, e)
                yield bi, mn, sz, e

    def copy_box(self, lo, hi, shift, log=print):
        """Copie les pièces entièrement comprises dans les voxels [lo, hi] (bornes incluses),
        décalées de shift voxels. Renvoie (nb copiées, nb impossibles)."""
        new, failed = [], 0
        for bi, mn, sz, e in self.pieces():
            mx = tuple(m + s - 1 for m, s in zip(mn, sz))
            if not all(l <= a and b <= h for l, a, b, h in zip(lo, mn, mx, hi)):
                continue
            nmn = tuple(m + s for m, s in zip(mn, shift))
            # base dont la région (256 voxels depuis l'origine) contient la pièce décalée
            tgt = None
            for tj, b in enumerate(self.bases):
                dx, dz = nmn[0] - b['ox'] * 128, nmn[2] - b['oz'] * 128
                if 0 <= dx < 256 and 0 <= dz < 256 and 0 <= nmn[1] < 65536:
                    tgt = (tj, dx, dz)
                    break
            if tgt is None:
                failed += 1
                log(f'  pièce {e[4:8].hex()} {sz} en {mn} : destination {nmn} hors des régions des bases, ignorée')
                continue
            tj, dx, dz = tgt
            ne = bytearray(e)
            struct.pack_into('<H', ne, 8, nmn[1])
            ne[10], ne[11] = dx, dz
            new.append((tj, bytes(ne)))
            log(f'  pièce {e[4:8].hex()} taille {sz} orient. {e[15]} : {mn} -> {nmn}')
        for tj, ne in new:                   # comme le jeu : ajout en tête de liste
            self.bases[tj]['entries'].insert(0, ne)
        return len(new), failed


def _copy_transform(self, lo, hi, t, log=print, cut=False):
    """Copie les pièces entièrement dans [lo, hi] avec une transform.Transform (rotation par quarts de tour) :
    boîte tournée, taille échangée si quart de tour impair, orientation (o + k) mod 4."""
    new, failed, moved = [], 0, []
    for bi, src in enumerate(self.bases):
      for ei, e in enumerate(src['entries']):
        mn, sz = self.box(src, e)
        mx = tuple(m + s - 1 for m, s in zip(mn, sz))
        if not all(l <= a and b2 <= h for l, a, b2, h in zip(lo, mn, mx, hi)):
            continue
        nmn, nsz = t.box(mn, sz)
        tgt = None
        for tj, b in enumerate(self.bases):
            dx, dz = nmn[0] - b['ox'] * 128, nmn[2] - b['oz'] * 128
            if 0 <= dx < 256 and 0 <= dz < 256 and 0 <= nmn[1] < 65536:
                tgt = (tj, dx, dz)
                break
        if tgt is None:
            failed += 1
            log(f'  pièce {e[4:8].hex()} {sz} en {mn} : destination {nmn} hors des régions des bases, ignorée')
            continue
        tj, dx, dz = tgt
        ne = bytearray(e)
        struct.pack_into('<H', ne, 8, nmn[1])
        ne[10], ne[11] = dx, dz
        ne[12], ne[13], ne[14] = nsz
        ne[15] = t.orient(e[15])
        new.append((tj, bytes(ne)))
        moved.append((bi, ei))
        log(f'  pièce {e[4:8].hex()} taille {sz} orient. {e[15]} : {mn} -> {nmn} taille {nsz} orient. {ne[15]}')
    if cut:   # couper-coller : on retire les originaux copiés avec succès (avant d'ajouter les copies en tête)
        for bi, ei in sorted(moved, reverse=True):
            del self.bases[bi]['entries'][ei]
    for tj, ne in new:                       # comme le jeu : ajout en tête de liste
        self.bases[tj]['entries'].insert(0, ne)
    return len(new), failed


Snapping.copy_transform = _copy_transform


def _clear_box(self, lo, hi, keep=None, dry=False):
    """« Vider la zone » : retire les pièces entièrement dans les voxels [lo, hi] ; keep(mn, mx) -> True = garder.
    dry=True : compte seulement. Renvoie le nombre de pièces retirées (ou à retirer)."""
    n = 0
    for b in self.bases:
        kept = []
        for e in b['entries']:
            mn, sz = self.box(b, e)
            mx = tuple(m + s - 1 for m, s in zip(mn, sz))
            if all(l <= a and b2 <= h for l, a, b2, h in zip(lo, mn, mx, hi)) and not (keep and keep(mn, mx)):
                n += 1
            else:
                kept.append(e)
        if not dry:
            b['entries'] = kept
    return n


Snapping.clear_box = _clear_box


def load(path):
    d = open(path, 'rb').read()
    head, raw = entites.unpack_block(entites.section_block(d, 'snapping'))
    return d, head, Snapping(raw)


if __name__ == '__main__':
    d, head, sn = load(sys.argv[1])
    print(f'{len(sn.raw)} o, {len(sn.bases)} bases, reste non lu {len(sn.tail)} o, '
          f'aller-retour identique : {sn.serialize() == sn.raw}')
    for bi, b in enumerate(sn.bases):
        print(f'base {bi} : origine ({b["ox"] * 128}, {b["oz"] * 128}) voxels, {len(b["entries"])} pièces')
        if '-v' in sys.argv:
            for e in b['entries']:
                mn, sz = Snapping.box(b, e)
                print(f'    {mn} taille {sz} orient. {e[15]} type {e[4:8].hex()} forme {e[0:4].hex()} '
                      f'{e[16:20].hex(" ")}')
