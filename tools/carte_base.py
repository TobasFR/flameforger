"""Carte vue du dessus d'une base (lecture seule de la sauvegarde) : relief + couleur du bloc le plus haut de chaque
colonne de 0,5 m, pour situer un coffre (fenêtre « 🔎 Chercher dans les coffres »).

carte(path, nom_zone) -> {'mn': (x, z) en voxels, 'l', 'h' (colonnes), 'ppm': image P6 (1 px = 0,5 m, nord en haut)}
zone_de(path, pos) -> nom de la zone (« base06 ») qui contient la position (m) ou None
noms_jeu(path) -> {zone: nom donné en jeu à l'autel de flamme}
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ksd_write import zones_exact, zone_voxels  # noqa: E402

_cache = {}


def _zones(path):
    st = os.stat(path)
    cle = ('z', path, st.st_mtime_ns, st.st_size)
    if cle not in _cache:
        for k in [k for k in _cache if k[0] == 'z']:
            del _cache[k]
        _cache[cle] = zones_exact(open(path, 'rb').read())
    return _cache[cle], cle


def zones(path):
    """[(nom, mn, mx)] des zones de base (voxels de 0,5 m)"""
    return [(z.name, tuple(z.mn), tuple(z.mx)) for z in _zones(path)[0]]


def zone_de(zs, pos):
    """nom de la zone qui contient pos (m : x, hauteur, z) ; zs = zones(path)"""
    vx, vz = pos[0] * 2, pos[2] * 2
    for nom, mn, mx in zs:
        if mn[0] <= vx < mx[0] and mn[2] <= vz < mx[2]:
            return nom
    return None


AUTEL_SECTION = 'cf6194c0'     # 25/11 : section des autels de flamme (1 enregistrement « spécial » par base)


def noms_jeu(path):
    """25/11 (demande : « savoir dans quelle base je suis ») : {zone (« base06 »): nom donné EN JEU à l'autel de
    flamme} (ex. « FOB »). Le nom est une chaîne de custom_strings (comme les noms de coffres) dont le n° (8 octets)
    est à l'octet 30 de l'enregistrement de l'autel (octet 29 : 0x03 si nommé, 0x01 sinon). Bases jamais nommées :
    absentes. Lecture seule ; gardé en mémoire tant que le fichier ne change pas ; {} si illisible."""
    import struct
    st = os.stat(path)
    cle = ('n', path, st.st_mtime_ns, st.st_size)
    if cle in _cache:
        return _cache[cle]
    out = {}
    try:
        import entites
        d = open(path, 'rb').read()
        noms = dict(entites.parse_custom_strings(entites.section_block(d, 'custom_strings'))[1])
        if noms:
            zs = zones(path)
            ec = entites.EntityChunk(entites.unpack_block(entites.section_block(d))[1])
            for sec in ec.sections:
                if sec['hash'].hex() != AUTEL_SECTION:
                    continue
                for g in sec['groups']:
                    for r in g['records']:
                        b = bytes(r)
                        nom = noms.get(struct.unpack_from('<Q', b, 30)[0]) if len(b) >= 38 else None
                        if not nom:                    # autre disposition : n° cherché dans l'enregistrement
                            nom = next((n for s, n in noms.items() if s and struct.pack('<Q', s) in b), None)
                        if not nom or not nom.strip():
                            continue
                        z = zone_de(zs, entites.to_world(g['cell'], entites.get_local(r)))
                        if z and z not in out:
                            out[z] = nom.strip()
    except Exception:                                  # sauvegarde en cours d'écriture, format inconnu…
        out = {}
    for k in [k for k in _cache if k[0] == 'n']:
        del _cache[k]
    _cache[cle] = out
    return out


def carte(path, nom_zone):
    zs, cle = _zones(path)
    ck = ('c', nom_zone) + cle[1:]
    if ck in _cache:
        return _cache[ck]
    import vue3d
    z = next(z for z in zs if z.name == nom_zone)
    mn, mx = z.mn, z.mx
    L, H = mx[0] - mn[0], mx[2] - mn[2]
    haut = np.full((H, L), -1, dtype=np.int32)          # [z, x] hauteur du bloc le plus haut
    mat = np.zeros((H, L), dtype=np.uint8)
    for o, v in zone_voxels(z).items():
        if v is None:
            continue
        a = np.frombuffer(v, dtype=np.uint8)[0::2].reshape(8, 8, 8)   # [z, y, x]
        plein = a != 0
        if not plein.any():
            continue
        ys = np.where(plein.any(axis=1), 7 - np.argmax(plein[:, ::-1, :], axis=1), -1)   # [z, x]
        m_ = np.take_along_axis(a, np.clip(ys, 0, 7)[:, None, :], axis=1)[:, 0, :]
        x0, z0 = o[0] - mn[0], o[2] - mn[2]
        if not (0 <= x0 <= L - 8 and 0 <= z0 <= H - 8):
            continue
        hy = np.where(ys >= 0, ys + o[1], -1)
        sous = haut[z0:z0 + 8, x0:x0 + 8]
        mieux = hy > sous
        sous[mieux] = hy[mieux]
        mat[z0:z0 + 8, x0:x0 + 8][mieux] = m_[mieux]
    pal = np.zeros((256, 3), dtype=np.float32)
    for k, g in enumerate(z.materials):
        if any(g):
            c = vue3d.color(bytes(g).hex())
            pal[k] = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    img = pal[mat]
    vu = haut >= 0
    if vu.any():
        h0, h1 = np.percentile(haut[vu], 2), np.percentile(haut[vu], 98)
        f = 0.55 + 0.6 * np.clip((haut - h0) / max(1.0, h1 - h0), 0, 1)
        img = img * f[..., None]
        # ombrage : bord éclairé au nord-ouest
        d = np.zeros_like(haut, dtype=np.float32)
        d[1:, 1:] = (haut[1:, 1:] - haut[:-1, :-1]).clip(-4, 4)
        img = img * (1 + 0.05 * d)[..., None]
    img[~vu] = (27, 30, 36)
    img = np.clip(img, 0, 255).astype(np.uint8)[::-1]      # nord (z grand) en haut
    out = {'mn': (mn[0], mn[2]), 'l': L, 'h': H, 'ppm': b'P6 %d %d 255\n' % (L, H) + img.tobytes()}
    for k in [k for k in _cache if k[0] == 'c']:
        del _cache[k]
    _cache[ck] = out
    return out


if __name__ == '__main__':
    c = carte(sys.argv[1], sys.argv[2])
    open(sys.argv[3] if len(sys.argv) > 3 else 'carte.ppm', 'wb').write(c['ppm'])
    print(c['l'], c['h'])
