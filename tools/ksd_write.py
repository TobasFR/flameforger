"""Réécriture des sauvegardes .ksd (n'écrit QUE là où on le lui dit — jamais dans le dossier du jeu).

- Conteneur : en-tête 48 o, blocs contigus à partir de 0x30, table des sections alignée sur 16 o,
  puis les noms concaténés. Entrée de table (20 o) : offset du nom (relatif à l'entrée), longueur du nom,
  offset du bloc, taille du bloc, XXH3_64(bloc) & 0xFFFFFFFF.
- Bloc de base (type 2) : en-tête 54 o (S2BH, version, type, flag, 4 o, GUID, boîte min/max)
  + u32 taille payload + payload + section de fin.
- Payload : u8 version + 256 GUID matériaux + chunks (x,y,z u16, u8 6, u8 0, 64 cellules).
"""
import struct

from ksd import Zone, blocks
from voxcodec import decode, encode_cell
from xxh3 import xxh3_64

AIR = bytes(1024)


def sections(d):
    """[(nom, offset, taille, hash)] d'après la table de fin de fichier."""
    toff = struct.unpack_from('<I', d, 0x28)[0]
    cnt = struct.unpack_from('<I', d, 0x2C)[0]
    t = 0x28 + toff
    out = []
    for k in range(cnt):
        e = t + 20 * k
        no, nl, bo, bs, h = struct.unpack_from('<5I', d, e)
        out.append((d[e + no:e + no + nl].decode(), bo, bs, h))
    return out


def rebuild_file(d, replace=None):
    """Reconstruit le fichier complet ; replace = {nom_section: nouveaux octets du bloc}."""
    replace = replace or {}
    secs = sections(d)
    hdr = bytearray(d[:0x30])
    body = bytearray()
    entries = []
    for name, bo, bs, h in secs:
        blk = replace.get(name, d[bo:bo + bs])
        entries.append((name, 0x30 + len(body), len(blk), xxh3_64(bytes(blk)) & 0xFFFFFFFF))
        body += blk
    end = 0x30 + len(body)
    pad = (-end) % 16
    table_at = end + pad
    names = b''.join(n.encode() for n, *_ in entries)
    table = bytearray()
    name_pos = table_at + 20 * len(entries)
    for k, (name, bo, bs, h) in enumerate(entries):
        entry_at = table_at + 20 * k
        table += struct.pack('<5I', name_pos - entry_at, len(name), bo, bs, h)
        name_pos += len(name)
    out = hdr + body + bytes(pad) + table + names
    struct.pack_into('<I', out, 0x08, len(out))
    struct.pack_into('<I', out, 0x28, table_at - 0x28)
    struct.pack_into('<I', out, 0x2C, len(entries))
    return bytes(out)


def zone_voxels(zone):
    """{(x,y,z) origine de cellule: 1024 o ou None si hors boîte (code 00)}."""
    out = {}
    for ch in zone.chunks:
        for c in ch.cells:
            o = ch.cell_origin(c)
            if c.code == 0:
                out[o] = None
            elif c.detailed:
                out[o] = decode(c.data)
            else:
                m = c.code - 1
                out[o] = bytes([m, 0xFF if m else 0]) * 512
    return out


def encode_chunk(coord, cells):
    """cells : 64 entrées (index cx + 4cy + 16cz), None = hors boîte, sinon 1024 o."""
    out = bytearray(struct.pack('<3HBB', *coord, 6, 0))
    for v in cells:
        out += b'\x00' if v is None else encode_cell(v)
    return bytes(out)


def build_zone_block(zone, voxels, block_header=None, materials=None, version=6, tail=None):
    """Reconstruit un bloc de base à partir de {origine cellule: voxels}.
    block_header : 54 premiers octets (S2BH…boîte), par défaut ceux de la zone d'origine."""
    hdr = bytearray(block_header if block_header is not None else zone_block_header(zone))
    mn = struct.unpack_from('<3i', hdr, 30)
    mx = struct.unpack_from('<3i', hdr, 42)
    payload = bytearray([version])
    payload += materials if materials is not None else b''.join(zone.materials)
    lo = [m // 32 * 32 for m in mn]
    hi = [M // 32 * 32 for M in mx]
    for z in range(lo[2], hi[2] + 1, 32):
        for y in range(lo[1], hi[1] + 1, 32):
            for x in range(lo[0], hi[0] + 1, 32):
                cells = []
                for n in range(64):
                    o = (x + 8 * (n % 4), y + 8 * ((n // 4) % 4), z + 8 * (n // 16))
                    inside = all(oo + 8 > a and oo < b for oo, a, b in zip(o, mn, mx))
                    cells.append(voxels.get(o, AIR) if inside else None)
                payload += encode_chunk((x, y, z), cells)
    return bytes(hdr) + struct.pack('<I', len(payload)) + bytes(payload) + (tail if tail is not None else zone.tail_exact)


def zone_block_header(zone):
    return zone.block[:54]


def zones_exact(d):
    """Zones avec leurs bornes exactes (d'après la table des sections, pas « jusqu'au S2BH suivant »)."""
    out = []
    for name, bo, bs, h in sections(d):
        if d[bo + 8] == 2:
            z = Zone(d, bo, bo + bs)
            z.name = name
            z.block = d[bo:bo + bs]
            z.tail_exact = d[z.p0 + z.size:bo + bs]
            out.append(z)
    return out
