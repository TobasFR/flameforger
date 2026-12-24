"""Parseur des sauvegardes Enshrouded 1.0 (.ksd) — LECTURE SEULE.

Usage :  py tools/ksd.py archives/saves/A_avant.ksd        -> résumé blocs + zones + stats cellules
Import : from ksd import load, zones

Structure d'un payload de bloc type 2 (voir NOTES_DEUX_MODS.md) :
  u8 version (5 ou 6)
  256 x GUID 16 o   = table des matériaux (index 0 = air, GUID nul)
  N chunks 32^3, ordre x puis y puis z :
     u16 x, u16 y, u16 z, u8 6, u8 flag(0)
     64 cellules 8^3 (index = cx + 4*cy + 16*cz) :
        0x00 hors boîte | 0x01 air plein | 0x03 solide plein | 0x43 variante solide
        0xC0|hi, lo     -> cellule détaillée, longueur 14 bits ((hi&0x3f)<<8|lo) d'octets qui suivent
                           v5 : trame zstd -> 1024 o = 512 voxels x (matériau u8, densité u8)
                           v6 : codec maison (bits | densités partielles | matériaux | 2 o)
Section de fin (après payload) : u32 taille, u16 4, 3 x u32 dimensions, puis zéros.
Requiert Python >= 3.14 pour compression.zstd (cellules v5 uniquement).
"""
import collections
import struct
import sys

CHUNK = 32
CELL = 8
GUID_TABLE = 1            # offset de la table GUID dans le payload
PREFIX_LEN = 1 + 256 * 16  # 0x1001


def load(path):
    with open(path, 'rb') as f:
        return f.read()


def blocks(d):
    """Liste des blocs S2BH : (offset, fin, type, flag)."""
    offs = []
    i = d.find(b'S2BH')
    while i != -1:
        offs.append(i)
        i = d.find(b'S2BH', i + 4)
    out = []
    for k, o in enumerate(offs):
        end = offs[k + 1] if k + 1 < len(offs) else len(d)
        out.append((o, end, d[o + 8], d[o + 9]))
    return out


class Cell:
    __slots__ = ('index', 'code', 'data', 'pos')

    def __init__(self, index, code, data, pos):
        self.index, self.code, self.data, self.pos = index, code, data, pos

    @property
    def detailed(self):
        return self.code >= 0xC0

    def local(self):
        i = self.index
        return (i % 4, (i // 4) % 4, i // 16)

    def voxels_v5(self):
        """v5 uniquement : 1024 o = 512 x (matériau, densité), ordre x, y, z."""
        from compression import zstd
        return zstd.decompress(self.data)


class Chunk:
    def __init__(self, payload, pos):
        self.start = pos
        x, y, z, self.lod, self.flag = struct.unpack_from('<3HBB', payload, pos)
        self.coord = (x, y, z)
        pos += 8
        self.cells = []
        for n in range(64):
            c = payload[pos]
            if c >= 0xC0:
                L = ((c & 0x3F) << 8) | payload[pos + 1]
                self.cells.append(Cell(n, c, payload[pos + 2:pos + 2 + L], pos))
                pos += 2 + L
            else:
                self.cells.append(Cell(n, c, b'', pos))
                pos += 1
        self.end = pos
        self.raw = payload[self.start:self.end]

    def cell_origin(self, cell):
        cx, cy, cz = cell.local()
        return (self.coord[0] + CELL * cx, self.coord[1] + CELL * cy, self.coord[2] + CELL * cz)


class Zone:
    def __init__(self, d, off, end):
        self.off, self.end = off, end
        self.guid = d[off + 14:off + 30]
        self.mn = struct.unpack_from('<3i', d, off + 30)
        self.mx = struct.unpack_from('<3i', d, off + 42)   # borne max EXCLUSIVE
        self.size = struct.unpack_from('<I', d, off + 54)[0]
        self.p0 = off + 58
        self.payload = d[self.p0:self.p0 + self.size]
        self.tail = d[self.p0 + self.size:end]
        self.version = self.payload[0]
        self.materials = [self.payload[1 + 16 * k:17 + 16 * k] for k in range(256)]
        self.chunks = []
        pos = PREFIX_LEN
        while pos < len(self.payload):
            ch = Chunk(self.payload, pos)
            self.chunks.append(ch)
            pos = ch.end
        if pos != len(self.payload):
            raise ValueError('payload mal découpé')

    def tail_header(self):
        return struct.unpack_from('<IH3I', self.tail, 0)


def zones(d):
    return [Zone(d, o, e) for o, e, t, f in blocks(d) if t == 2]


def guid_str(g):
    return g[:4][::-1].hex() + '-' + g[4:6][::-1].hex() + '-' + g[6:8][::-1].hex() + '-' + g[8:10].hex() + '-' + g[10:].hex()


def main(path):
    d = load(path)
    print(f'{path}: {len(d)} o')
    for o, e, t, f in blocks(d):
        print(f'  bloc @{o:#07x} len={e - o:6d} type={t:2d} flag={f}')
    for k, z in enumerate(zones(d), 1):
        used = [i for i, g in enumerate(z.materials) if any(g)]
        codes = collections.Counter('D' if c.detailed else f'{c.code:02x}' for ch in z.chunks for c in ch.cells)
        print(f'zone {k}: v{z.version} min={z.mn} max={z.mx} payload={z.size} fin={z.tail_header()}')
        print(f'   matériaux GUID définis : 1..{used[-1]} ({len(used)}) | chunks={len(z.chunks)} | cellules={dict(codes)}')


if __name__ == '__main__':
    for a in sys.argv[1:]:
        main(a)
