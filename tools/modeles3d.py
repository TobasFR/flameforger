"""Lecture (seule) des vrais modèles 3D du jeu (keen::RenderModel) et rendu PNG hors écran.

Fiches JSON extraites par kfc-parser dans kfc/rendermodels/RenderModel (voir NOTES_DEUX_MODS.md, 2026-11-19).
Format décodé (vertexFormat 'PNTCT', stride 24, positionQuantization 'x21y21z21_unorm') :
  - bloc de contenu renderData.hash (kfc_lecture.read_content) ; sommets = [vertexData.start, +count[,
    indices u16 = [indexData.start, +count[ ;
  - chaque maillage a SON bloc de sommets à vertexDataByteOffset (les LOD réutilisent le même bloc), flux
    SÉPARÉS : positions 8 o × n, puis 4 flux de 4 o × n (normale, tangente, couleur, UV en 2 × f16) ;
  - position = u64 : x = bits 11-31, z = bits 32-52, y = bits 54-63 (bas) | bits 0-10 (haut) ; 21 bits unorm,
    p = v / 2^21 * positionScale + positionOffset ;
  - indices u16 relatifs au bloc du maillage : [2*indexOffset, +2*indexCount[.
  - lods[k] = {meshOffset, meshCount} ; LOD 0 = meshes[lods[0].meshOffset : +meshCount].

py tools/modeles3d.py <debugName> sortie.png   -> rendu de contrôle (3 vues)
"""
import glob
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from kfc_lecture import KFC  # noqa: E402

RACINE = os.path.join(os.path.dirname(__file__), '..', 'kfc', 'rendermodels', 'RenderModel')
_kfc = None
_index = None
import threading as _th
_verrou = _th.RLock()


def _k():
    global _kfc
    if _kfc is None:
        _kfc = KFC()
    return _kfc


def index_noms():
    """debugName -> chemin de la fiche JSON"""
    global _index
    with _verrou:                     # construit en entier AVANT d'être publié (plusieurs fils de rendu)
        if _index is None:
            idx = {}
            for f in glob.glob(os.path.join(RACINE, '*.json')):
                with open(f, encoding='utf-8') as fh:
                    tete = fh.read(400)
                i = tete.find('"debugName"')
                if i >= 0:
                    nom = tete[i:].split('"')[3]
                    idx[nom] = f
            _index = idx
    return _index


def fiche(nom_ou_chemin):
    f = nom_ou_chemin if os.path.exists(nom_ou_chemin) else index_noms()[nom_ou_chemin]
    with open(f, encoding='utf-8') as fh:
        return json.load(fh)


def _pos(q):
    return (q >> 11) & 0x1FFFFF, (q >> 54) | ((q & 0x7FF) << 10), (q >> 32) & 0x1FFFFF


def maillage(d, lod=0):
    """-> (sommets [(x,y,z)], triangles [(a,b,c)], matériau par triangle) du LOD demandé (PNTCT seulement)"""
    h = d['renderData']['hash']
    b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    if b is None:
        raise ValueError('bloc de contenu introuvable')
    v = b[d['vertexData']['start']:d['vertexData']['start'] + d['vertexData']['count']]
    ib = b[d['indexData']['start']:d['indexData']['start'] + d['indexData']['count']]
    S, O = d['positionScale'], d['positionOffset']
    k = 2.0 ** -21
    L = d['lods'][min(lod, len(d['lods']) - 1)] if d['lods'] else {'meshOffset': 0, 'meshCount': len(d['meshes'])}
    P, T, M = [], [], []
    blocs = {}
    for m in d['meshes'][L['meshOffset']:L['meshOffset'] + L['meshCount']]:
        if m['vertexFormat'] != 'PNTCT':
            continue
        o, n = m['vertexDataByteOffset'], m['vertexCount']
        if o not in blocs:
            blocs[o] = len(P)
            for q in struct.unpack_from('<%dQ' % n, v, o):
                x, y, z = _pos(q)
                P.append((x * k * S['x'] + O['x'], y * k * S['y'] + O['y'], z * k * S['z'] + O['z']))
        base = blocs[o]
        idx = struct.unpack_from('<%dH' % m['indexCount'], ib, 2 * m['indexOffset'])
        for t in range(0, len(idx) - 2, 3):
            T.append((base + idx[t], base + idx[t + 1], base + idx[t + 2]))
            M.append(m['materialIndex'])
    return P, T, M


_lien = None
_cache_web = {}


def modele_de(tpl):
    """debugName du RenderModel d'un modèle d'entité posable (clé bytes_le hex) ou None"""
    global _lien
    if _lien is None:
        try:
            with open(os.path.join(os.path.dirname(__file__), 'data', 'modeles3d.json'), encoding='utf-8') as fh:
                _lien = json.load(fh)
        except OSError:
            _lien = {}
    L = _lien.get(tpl)
    return L[0] if L else None


_sous = None


def sous_modeles(tpl):
    """sous-modèles (plante d'un pot…) : ((debugName, (x, y, z), (qx, qy, qz, qw)), ...) — tools/sous_modeles3d.py"""
    global _sous
    if _sous is None:
        try:
            with open(os.path.join(os.path.dirname(__file__), 'data', 'sous_modeles3d.json'), encoding='utf-8') as fh:
                _sous = json.load(fh)
        except OSError:
            _sous = {}
    return tuple((n, tuple(o), tuple(q)) for n, o, q in _sous.get(tpl, ()))


def _tourne(q, v):
    """vecteur v tourné par le quaternion q = (x, y, z, w)"""
    x, y, z, w = q
    if (x, y, z) == (0, 0, 0):
        return tuple(v)
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx))


def _parties_max(nom, max_tri):
    d = fiche(nom)
    for lod in range(max(1, len(d['lods']))):
        parts = parties(d, lod)
        if sum(len(p['T']) for p in parts) <= max_tri:
            break
    return parts


def parties_objet(nom, max_tri, subs=()):
    """parties du modèle `nom` (LOD le plus détaillé sous max_tri) + celles des sous-modèles, décalées / tournées
    dans le repère de l'objet (ex. la plante au-dessus du pot)"""
    parts = list(_parties_max(nom, max_tri)) if nom else []
    for snom, off, q in subs:
        try:
            sp = _parties_max(snom, max_tri)
        except Exception:
            continue
        for p_ in sp:
            p2 = dict(p_)
            p2['P'] = [tuple(a + b for a, b in zip(_tourne(q, pt), off)) for pt in p_['P']]
            p2['N'] = [_tourne(q, nn) for nn in p_['N']]
            parts.append(p2)
    return parts


def parties(d, lod=0):
    """-> liste de maillages du LOD : {'P': [(x,y,z)], 'N': [(nx,ny,nz)], 'UV': [(u,v)], 'T': [(a,b,c)],
    'mat': GUID du RenderMaterialResource}. Flux d'un bloc : positions 8 o, normale 10-10-10-2 signée,
    tangente 10-10-10-2 (bits 30-31 = signe), couleur RGBA8, UV 2 × f16. Triangles dans l'ordre du jeu (horaire)."""
    h = d['renderData']['hash']
    b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    if b is None:
        raise ValueError('bloc de contenu introuvable')
    v = b[d['vertexData']['start']:d['vertexData']['start'] + d['vertexData']['count']]
    ib = b[d['indexData']['start']:d['indexData']['start'] + d['indexData']['count']]
    S, O = d['positionScale'], d['positionOffset']
    k = 2.0 ** -21
    L = d['lods'][min(lod, len(d['lods']) - 1)] if d['lods'] else {'meshOffset': 0, 'meshCount': len(d['meshes'])}

    def s10(x):
        return (x - 1024 if x >= 512 else x) / 511.0
    out = []
    for m in d['meshes'][L['meshOffset']:L['meshOffset'] + L['meshCount']]:
        if m['vertexFormat'] != 'PNTCT':
            continue
        o, n = m['vertexDataByteOffset'], m['vertexCount']
        P = []
        for q in struct.unpack_from('<%dQ' % n, v, o):
            x, y, z = _pos(q)
            P.append((x * k * S['x'] + O['x'], y * k * S['y'] + O['y'], z * k * S['z'] + O['z']))
        N = [(s10(a & 1023), s10((a >> 10) & 1023), s10((a >> 20) & 1023))
             for a in struct.unpack_from('<%dI' % n, v, o + 8 * n)]
        uv = struct.unpack_from('<%de' % (2 * n), v, o + 20 * n)
        idx = struct.unpack_from('<%dH' % m['indexCount'], ib, 2 * m['indexOffset'])
        mi = m['materialIndex']
        out.append({'P': P, 'N': N, 'UV': list(zip(uv[0::2], uv[1::2])),
                    'T': [idx[t:t + 3] for t in range(0, len(idx) - 2, 3)],
                    'mat': d['materials'][mi]['material'] if mi < len(d['materials']) else None})
    return out


_cache_tex = {}


def image_web(w, h, px):
    """image pour la page web : JPEG si opaque (≈ 10 fois plus léger), sinon PNG (feuillages découpés)"""
    import numpy as np
    alpha = np.frombuffer(px, dtype=np.uint8)[3::4]
    if alpha.min() >= 250 and w >= 8 and h >= 8:
        import jpeg
        return jpeg.jpeg_rgb(px, w, h, 82)
    return _png_rgba(w, h, px)


def data_uri(img):
    if not img:
        return ''
    import base64
    mime = 'image/jpeg' if img[:2] == bytes([0xFF, 0xD8]) else 'image/png'
    return 'data:%s;base64,%s' % (mime, base64.b64encode(img).decode())


def _png_rgba(w, h, px):
    import zlib
    raw = b''.join(b'\x00' + px[4 * w * y:4 * w * (y + 1)] for y in range(h))

    def chunk(t, dd):
        return struct.pack('>I', len(dd)) + t + dd + struct.pack('>I', zlib.crc32(t + dd) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


SLOT_ALBEDO, SLOT_NORMALE = 20, 28     # dataOffset des images dans PbrRfxRenderMaterial (couche 0)


def _fiche_materiau(mat):
    f = glob.glob(os.path.join(RACINE, '..', '..', 'RenderMaterialResource', 'RenderMaterialResource', mat + '_*.json'))
    if not f:
        return None
    with open(f[0], encoding='utf-8') as fh:
        return json.load(fh)


def echelle_uv(mat):
    """facteur d'échelle des UV de la couche 0 (texCoordScaling, octet 60 des données Pbr)"""
    try:
        dm = _fiche_materiau(mat)
        if dm and dm['effectId'] == 'Pbr' and len(dm['data']) >= 68:
            return list(struct.unpack_from('<2f', bytes(dm['data']), 60))
    except Exception:
        pass
    return [1.0, 1.0]


def texture(mat, slot=SLOT_ALBEDO, taille=128):
    """PNG (octets) d'une texture du matériau (slot 20 : couleur BC7 ; 28 : normales BC5), mip le plus proche
    de `taille` ; None si absente"""
    cle = (mat, slot)
    if cle in _cache_tex:
        return _cache_tex[cle]
    r = None
    try:
        import bc7
        dm = _fiche_materiau(mat)
        ims = [im['texture'] for im in (dm or {}).get('images', []) if im['dataOffset'] == slot]
        dec = {'BC7': (bc7.decode_bc7, 16), 'BC5': (bc7.decode_bc5, 16), 'BC1': (bc7.decode_bc1, 8)}
        if ims and ims[0]['format'][:3] in dec:
            t = ims[0]
            fn, bpb = dec[t['format'][:3]]
            h = t['content']['hash']
            b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
            w, hh, o = t['width'], t['height'], 0
            while max(w, hh) > taille and w > 4 and hh > 4:
                o += ((w + 3) // 4) * ((hh + 3) // 4) * bpb
                w //= 2
                hh //= 2
            if b is not None:
                r = image_web(w, hh, fn(b[o:o + ((w + 3) // 4) * ((hh + 3) // 4) * bpb], w, hh))
    except Exception:
        r = None
    _cache_tex[cle] = r
    return r


def texture_albedo(mat, taille=128):
    return texture(mat, SLOT_ALBEDO, taille)


def maillage_web(tpl, max_tri=2500, textures=None):
    """maillage compact pour la page web, repère local de l'objet (z du jeu) ; LOD le plus détaillé sous max_tri
    triangles ; None si indisponible. -> [min, étendue, [[pos u16, normales i8, uv u16, uv min, uv étendue,
    indices, u32?, matériau], ...]] (base64). textures : dict matériau -> data URI PNG, complété au passage."""
    import base64
    nom = modele_de(tpl)
    subs = sous_modeles(tpl)
    if not nom and not subs:
        return None
    ck = (nom, subs)
    if ck not in _cache_web:
        _cache_web[ck] = _maillage_web_nom(nom, max_tri, subs)
    r = _cache_web[ck]
    if r and textures is not None:
        for part in r[2]:
            m = part[7]
            if m and m not in textures:
                uri = []
                for slot in (SLOT_ALBEDO, SLOT_NORMALE):
                    png = texture(m, slot)
                    uri.append(data_uri(png))
                textures[m] = uri + [echelle_uv(m)] if uri[0] else ''
    return r


_MOTS_LUM = ('lantern', 'candle', 'glow', 'ember', 'flame', 'fire', 'torch', 'brazier', 'lightprops', 'lighting',
             'lamp', 'chandelier', 'emissive')


def lumineux(mat):
    """0 = non ; 1 = partie lumineuse faible (texture lumineuse du jeu, ex. citrouille) ; 2 = source de lumière
    (lanterne, bougie, braises… d'après le nom du matériau). Les textures lumineuses (BC6H) ne sont pas décodées."""
    try:
        dm = _fiche_materiau(mat) if mat else None
    except Exception:
        dm = None
    if not dm:
        return 0
    n = dm.get('debugName', '').lower()
    if any(w in n for w in _MOTS_LUM) and not n.endswith('_off') or n.endswith('_on'):
        return 2
    if 'lantern' in n or 'candle' in n:          # variante « éteinte » d'une lanterne posée : le jeu l'allume
        return 2
    if any(im['dataOffset'] == 36 for im in dm.get('images', [])):
        return 1
    return 0


def _maillage_web_nom(nom, max_tri, subs=()):
    import base64
    if True:
        r = None
        try:
            parts = parties_objet(nom, max_tri, subs)
            allp = [q for p in parts for q in p['P']]
            if allp:
                mn = [min(q[j] for q in allp) for j in range(3)]
                ext = [max(max(q[j] for q in allp) - mn[j], 1e-6) for j in range(3)]
                L = []
                for p in parts:
                    if not p['T']:
                        continue
                    pos = struct.pack('<%dH' % (3 * len(p['P'])), *(int(round((q[j] - mn[j]) / ext[j] * 65535))
                                                                    for q in p['P'] for j in range(3)))
                    nor = struct.pack('<%db' % (3 * len(p['N'])), *(max(-127, min(127, int(round(c * 127))))
                                                                    for q in p['N'] for c in q))
                    uvm = [min(q[j] for q in p['UV']) for j in range(2)]
                    uve = [max(max(q[j] for q in p['UV']) - uvm[j], 1e-6) for j in range(2)]
                    uv = struct.pack('<%dH' % (2 * len(p['UV'])), *(int(round((q[j] - uvm[j]) / uve[j] * 65535))
                                                                    for q in p['UV'] for j in range(2)))
                    big = len(p['P']) > 65535
                    ix = struct.pack('<%d%s' % (3 * len(p['T']), 'I' if big else 'H'), *(i for t in p['T'] for i in t))
                    L.append([base64.b64encode(pos).decode(), base64.b64encode(nor).decode(),
                              base64.b64encode(uv).decode(), [round(c, 5) for c in uvm], [round(c, 5) for c in uve],
                              base64.b64encode(ix).decode(), big, p['mat'], lumineux(p['mat'])])
                # point lumineux (halo) : centre des parties lumineuses, repère local de l'objet
                pts = [q for p in parts if p['T'] and lumineux(p['mat']) == 2 for q in p['P']]
                halo = None
                if pts:
                    lo = [min(q[j] for q in pts) for j in range(3)]
                    hi = [max(q[j] for q in pts) for j in range(3)]
                    halo = [round((lo[j] + hi[j]) / 2, 3) for j in range(3)] + [round(max(hi[j] - lo[j] for j in range(3)), 3),
                                                                             max(lumineux(p['mat']) for p in parts)]
                r = [[round(c, 5) for c in mn], [round(c, 5) for c in ext], L, halo]
        except Exception:       # jeu absent, kfc/ absent, format inattendu : la page garde les boîtes
            r = None
        return r


def ecrire_obj(d, path, lod=0):
    P, T, _ = maillage(d, lod)
    with open(path, 'w') as f:
        for p in P:
            f.write('v %.5f %.5f %.5f\n' % p)
        for a, b, c in T:
            f.write('f %d %d %d\n' % (a + 1, b + 1, c + 1))


def rendu_png(d, path, taille=360, vues=((30, 25), (120, 25), (210, 60))):
    """rendu hors écran (z-buffer numpy, ombrage par facette), une image par vue (azimut°, élévation°)"""
    import numpy as np
    P, T, M = maillage(d)
    P = np.array(P, dtype=np.float64)
    T = np.array(T, dtype=np.int64)
    c = (P.min(0) + P.max(0)) / 2
    r = np.linalg.norm(P - c, axis=1).max() or 1.0
    images = []
    for az, el in vues:
        a, e = np.radians(az), np.radians(el)
        # repère caméra : y du jeu vers le haut
        right = np.array([np.cos(a), 0, -np.sin(a)])
        fwd = np.array([np.sin(a) * np.cos(e), -np.sin(e), np.cos(a) * np.cos(e)])
        up = np.cross(fwd, right)
        Q = P - c
        sx = (Q @ right) / r * 0.47 * taille + taille / 2
        sy = taille / 2 - (Q @ up) / r * 0.47 * taille
        sz = Q @ fwd
        img = np.full((taille, taille, 3), 235, dtype=np.uint8)
        zb = np.full((taille, taille), np.inf)
        n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
        n /= (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
        lum = np.array([0.4, 0.8, 0.45]); lum /= np.linalg.norm(lum)
        sh = 0.25 + 0.75 * np.abs(n @ lum)
        mat = np.array(M)
        teintes = np.array([[200, 170, 120], [140, 160, 190], [170, 190, 140], [190, 140, 150], [160, 160, 160]])
        for t in range(len(T)):
            i0, i1, i2 = T[t]
            xs = (sx[i0], sx[i1], sx[i2]); ys = (sy[i0], sy[i1], sy[i2]); zs = (sz[i0], sz[i1], sz[i2])
            x0, x1 = int(max(min(xs), 0)), int(min(max(xs), taille - 1))
            y0, y1 = int(max(min(ys), 0)), int(min(max(ys), taille - 1))
            if x0 > x1 or y0 > y1:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            d0 = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
            if abs(d0) < 1e-9:
                continue
            w1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / d0
            w2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / d0
            w0 = 1 - w1 - w2
            ins = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not ins.any():
                continue
            z = w0 * zs[0] + w1 * zs[1] + w2 * zs[2]
            sub = zb[y0:y1 + 1, x0:x1 + 1]
            ok = ins & (z < sub)
            sub[ok] = z[ok]
            col = (teintes[mat[t] % len(teintes)] * sh[t]).astype(np.uint8)
            img[y0:y1 + 1, x0:x1 + 1][ok] = col
        images.append(img)
    full = np.concatenate(images, axis=1)
    sys.path.insert(0, os.path.dirname(__file__))
    from batir import _png
    _png(path, full.shape[1], full.shape[0], [bytes(row) for row in full])


if __name__ == '__main__':
    d = fiche(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else 'modele.png'
    P, T, M = maillage(d)
    print(d['debugName'], len(P), 'sommets', len(T), 'triangles')
    rendu_png(d, out)
    print('->', out)


# ------------------------------------------------------------------ blocs de construction (voxels)
_blend = None
_cache_bloc = {}


def id_materiau_voxel(guid_hex):
    """identifiant interne (octet) d'un matériau de voxel : dernier octet de la tuile de niveau 0 de son petit
    monde d'aperçu (kfc/voxworld, VoxelWorldResource du même GUID) ; None si inconnu"""
    import uuid
    try:
        g = str(uuid.UUID(bytes_le=bytes.fromhex(guid_hex)))
        f = glob.glob(os.path.join(RACINE, '..', '..', 'voxworld', '*', g + '_*.json'))
        if not f:
            return None
        with open(f[0], encoding='utf-8') as fh:
            d = json.load(fh)
        h = d['voxelLevels'][0]['tiles'][0]['hash']
        b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
        return b[-1] if b else None
    except Exception:
        return None


def _mip(t, taille):
    """(octets du mip le plus proche de `taille`, w, h, décodeur) d'une texture BCn ; None si absente"""
    import bc7
    dec = {'BC7': (bc7.decode_bc7, 16), 'BC5': (bc7.decode_bc5, 16), 'BC1': (bc7.decode_bc1, 8),
           'BC4': (bc7.decode_bc4, 8)}
    if not t or t['format'][:3] not in dec:
        return None
    fn, bpb = dec[t['format'][:3]]
    h = t['content']['hash']
    b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    if b is None:
        return None
    w, hh, o = t['width'], t['height'], 0
    while max(w, hh) > taille and w > 4 and hh > 4:
        o += ((w + 3) // 4) * ((hh + 3) // 4) * bpb
        w //= 2
        hh //= 2
    return fn(b[o:o + ((w + 3) // 4) * ((hh + 3) // 4) * bpb], w, hh), w, hh


def _png_tex(t, taille, ao=None, brut=False):
    r = _mip(t, taille)
    if not r:
        return None
    px, w, h = r
    if ao is not None:                     # couleur × occlusion (carte AO du jeu)
        a = _mip(ao, taille)
        if a and a[1] == w and a[2] == h:
            import numpy as np
            c = np.frombuffer(px, dtype=np.uint8).reshape(-1, 4).astype(np.float32)
            o = np.frombuffer(a[0], dtype=np.uint8).reshape(-1, 4)[:, :1].astype(np.float32) / 255
            c[:, :3] *= o
            px = c.astype(np.uint8).tobytes()
    if brut:                               # tableau (h, w, 4) pour le rendu numpy (rendu_reel.py)
        import numpy as np
        return np.frombuffer(px, dtype=np.uint8).reshape(h, w, 4).copy()
    return image_web(w, h, px)


def textures_bloc(guid_hex, taille=256, brut=False):
    """textures d'un matériau de voxel : {'alb': [côté, dessus, dessous] PNG, 'nrm': idem (normales) ou None,
    'tile': [m, m, m] (taille couverte par une texture = 0,5 / tilingFactor)} ; None si inconnu.
    Construction (id ≥ 128) : couche id − 128 de BuildingMaterialBlendingResource = 392 o
    (keen::BuildingMaterialBlendingMaterialLayerShaderData : baseSide / baseTop / baseBottom / edge / edgeTop /
    noise de 60 o : albedoMap +12, normalMap +28, aoMap +36, tilingFactor +44 ; bevelRadius +384, isRoof +388).
    Terrain (id < 128) : voir _textures_terrain."""
    global _blend
    cle = (guid_hex, taille, brut)
    if cle in _cache_bloc:
        return _cache_bloc[cle]
    r = None
    try:
        i = id_materiau_voxel(guid_hex)
        if i is not None and 0 < i < 128:
            r = _textures_terrain(i, taille, brut)
        elif i is not None and i >= 128:
            if _blend is None:
                f = glob.glob(os.path.join(RACINE, '..', '..', 'voxmat', 'BuildingMaterialBlendingResource', '*.json'))
                with open(f[0], encoding='utf-8') as fh:
                    R = json.load(fh)['renderingDataBlock']
                tex = {}
                for p in R['patchPoints']:
                    if p['type'] == 'Texture':
                        tex[p['offset']] = R['textures'][p['parameterIndex']]['texture']
                _blend = (tex, bytes(R['data']))
            tex, data = _blend
            L = (i - 128) * 392
            alb, nrm, tile = [], [], []
            for part in (0, 1, 2, 3, 4):             # baseSide, baseTop, baseBottom, edge, edgeTop
                o = L + 60 * part
                alb.append(_png_tex(tex.get(o + 12), taille, tex.get(o + 36), brut))
                nrm.append(None if brut else _png_tex(tex.get(o + 28), taille))
                tf = struct.unpack_from('<f', data, o + 44)[0]
                tile.append(round(0.5 / tf, 3) if tf > 0 else 2.0)
            if any(a is not None for a in alb):
                bev, curve = struct.unpack_from('<f', data, L + 384)[0], struct.unpack_from('<f', data, L + 368)[0]
                r = {'alb': alb[:3], 'nrm': nrm[:3] if any(x is not None for x in nrm[:3]) else None, 'tile': tile[:3],
                     'edge': alb[3:5] if any(a is not None for a in alb[3:5]) else None,
                     'edge_nrm': nrm[3:5] if any(nrm[3:5]) else None,
                     'edge_tile': tile[3:5], 'edge_only_side': bool(struct.unpack_from('<I', data, L + 372)[0]),
                     'bevel': round(bev, 3), 'edge_curve': round(curve, 3)}
    except Exception:
        r = None
    _cache_bloc[cle] = r
    return r


_toits = {}


def est_toit(i):
    """identifiant interne d'un matériau de construction -> vrai si c'est un matériau de TOIT (drapeau isRoof,
    octet 388 de sa couche BuildingMaterialBlendingResource) : le jeu en lisse les pentes"""
    if i is None or i < 128:
        return False
    if i not in _toits:
        try:
            f = glob.glob(os.path.join(RACINE, '..', '..', 'voxmat', 'BuildingMaterialBlendingResource', '*.json'))
            with open(f[0], encoding='utf-8') as fh:
                data = bytes(json.load(fh)['renderingDataBlock']['data'])
            _toits[i] = struct.unpack_from('<I', data, (i - 128) * 392 + 388)[0] != 0
        except Exception:
            _toits[i] = False
    return _toits[i]


_monde = None


def _png_bc7(t, taille):
    import bc7
    h = t['content']['hash']
    b = _k().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    if b is None:
        return None
    w, hh, o = t['width'], t['height'], 0
    while max(w, hh) > taille and w > 4 and hh > 4:
        o += ((w + 3) // 4) * ((hh + 3) // 4) * 16
        w //= 2
        hh //= 2
    return _png_rgba(w, hh, bc7.decode_bc7(b[o:o + ((w + 3) // 4) * ((hh + 3) // 4) * 16], w, hh))


def _textures_terrain(i, taille, brut=False):
    """matériaux de TERRAIN (identifiant < 128) : SimpleWorldMaterialResource ; layerInfos[2 × id] (u32 :
    premier = bits 0-8, nombre = bits 9+) -> couches j ; layerWeights[j] (12 o) commence par le masque
    1 dessus / 2 côté / 4 dessous ; couche j : 60 o dans layerPbrMaterials, albedo BC7 à j × 60 + 56."""
    global _monde
    if _monde is None:
        f = glob.glob(os.path.join(RACINE, '..', '..', 'voxmat', 'SimpleWorldMaterialResource', '*.json'))
        with open(f[0], encoding='utf-8') as fh:
            d = json.load(fh)
        P = d['layerPbrMaterialsDataBlock']
        alb = {}
        for p in P['patchPoints']:
            if p['type'] == 'Texture' and p['offset'] % 60 == 56:
                alb[p['offset'] // 60] = P['textures'][p['parameterIndex']]['texture']
        _monde = (bytes(d['layerInfosDataBlock']['data']), bytes(d['layerWeightsDataBlock']['data']), alb,
                  bytes(P['data']))
    inf, wts, alb, pbr = _monde
    v = struct.unpack_from('<I', inf, 4 * 2 * i)[0]
    first, n = v & 0x1FF, v >> 9
    faces, tiles = {}, {}
    for j in range(first, first + n):
        mask = struct.unpack_from('<I', wts, 12 * j)[0] if n > 1 else 7
        t = alb.get(j)
        if t and t['format'].startswith('BC7'):
            tf = struct.unpack_from('<f', pbr, 60 * j + 48)[0]      # SimpleVoxelPbrMaterial.tilingFactor
            # textures de terrain étalées sur 2,5 à 16 m : résolution proportionnelle (≈ 100 px/m, max 1024)
            te = taille
            if not brut and tf > 0:
                while te < 1024 and te < 0.5 / tf * 100:
                    te *= 2
            png = _png_tex(t, te, brut=brut)
            for k, bit in ((0, 2), (1, 1), (2, 4)):          # côté, dessus, dessous
                if mask & bit and k not in faces:
                    faces[k] = png
                    tiles[k] = round(0.5 / tf, 3) if tf > 0 else 4.0
    r = [faces.get(0), faces.get(1), faces.get(2)]
    if all(x is None for x in r):
        return None
    return {'alb': r, 'nrm': None, 'tile': [tiles.get(k, 4.0) for k in range(3)]}


# ------------------------------------------------------------------ cache disque (génération des pages rapide)
CACHE_VERSION = 6
CACHE_DIR = os.path.join(os.path.dirname(__file__), '..', 'kfc', 'cache_web')
_jeton = None


def _jeton_jeu():
    """change si le jeu est mis à jour (taille + date de enshrouded.kfc) ou si le format du cache change"""
    global _jeton
    if _jeton is None:
        try:
            from kfc_lecture import GAME
            st = os.stat(os.path.join(GAME, 'enshrouded.kfc'))
            _jeton = '%d-%d-%d' % (CACHE_VERSION, st.st_size, int(st.st_mtime))
        except OSError:
            _jeton = str(CACHE_VERSION)
    return _jeton


def _avec_disque(fn):
    import functools
    import hashlib
    import pickle

    @functools.wraps(fn)
    def w(*a, **kw):
        cle = repr((fn.__name__, a, sorted(kw.items()), _jeton_jeu()))
        f = os.path.join(CACHE_DIR, hashlib.md5(cle.encode()).hexdigest() + '.pkl')
        try:
            with open(f, 'rb') as fh:
                return pickle.load(fh)
        except (OSError, EOFError, pickle.UnpicklingError):
            pass
        r = fn(*a, **kw)
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(f + '.tmp', 'wb') as fh:
                pickle.dump(r, fh)
            os.replace(f + '.tmp', f)
        except OSError:
            pass
        return r
    return w


texture = _avec_disque(texture)
textures_bloc = _avec_disque(textures_bloc)
id_materiau_voxel = _avec_disque(id_materiau_voxel)


_maillage_web_nom = _avec_disque(_maillage_web_nom)


def texture_rgb(mat, taille=64):
    """albedo d'un matériau d'objet en tableau (h, w, 4) uint8 (rendu numpy) ; None si absent"""
    try:
        dm = _fiche_materiau(mat)
        ims = [im['texture'] for im in (dm or {}).get('images', []) if im['dataOffset'] == SLOT_ALBEDO]
        if ims and ims[0]['format'].startswith('BC7'):
            r = _mip(ims[0], taille)
            if r:
                import numpy as np
                return np.frombuffer(r[0], dtype=np.uint8).reshape(r[2], r[1], 4).copy()
    except Exception:
        pass
    return None


texture_rgb = _avec_disque(texture_rgb)
