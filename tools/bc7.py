"""Décodeur BC7 (et BC1) minimal en Python pur, pour les textures du jeu (petits niveaux de mip).

decode_bc7(data, w, h) -> bytes RGBA (w*h*4), blocs 4x4 de 16 o, ligne par ligne.
decode_bc1(data, w, h) -> bytes RGBA, blocs de 8 o.
Spécification : format BC7 (Direct3D 11) ; tables de partitions et d'ancres standard.
"""

P2 = [
    "0011001100110011", "0001000100010001", "0111011101110111", "0001001100110111",
    "0000000100010011", "0011011101111111", "0001001101111111", "0000000100110111",
    "0000000000010011", "0011011111111111", "0000000101111111", "0000000000010111",
    "0001011111111111", "0000000011111111", "0000111111111111", "0000000000001111",
    "0000100011101111", "0111000100000000", "0000000010001110", "0111001100010000",
    "0011000100000000", "0000100011001110", "0000000010001100", "0111001100110001",
    "0011000100010000", "0000100010001100", "0110011001100110", "0011011001101100",
    "0001011111101000", "0000111111110000", "0111000110001110", "0011100110011100",
    "0101010101010101", "0000111100001111", "0101101001011010", "0011001111001100",
    "0011110000111100", "0101010110101010", "0110100101101001", "0101101010100101",
    "0111001111001110", "0001001111001000", "0011001001001100", "0011101111011100",
    "0110100110010110", "0011110011000011", "0110011010011001", "0000011001100000",
    "0100111001000000", "0010011100100000", "0000001001110010", "0000010011100100",
    "0110110010010011", "0011011011001001", "0110001110011100", "0011100111000110",
    "0110110011001001", "0110001100111001", "0111111010000001", "0001100011100111",
    "0000111100110011", "0011001111110000", "0010001011101110", "0100010001110111"]
P3 = [
    "0011001102212222", "0001001122112221", "0000200122112211", "0222002200110111",
    "0000000011221122", "0011001100220022", "0022002211111111", "0011001122112211",
    "0000000011112222", "0000111111112222", "0000111122222222", "0012001200120012",
    "0112011201120112", "0122012201220122", "0011011211221222", "0011200122002220",
    "0001001101121122", "0111001120012200", "0000112211221122", "0022002200221111",
    "0111011102220222", "0001000122212221", "0000001101220122", "0000110022102210",
    "0122012200110000", "0012001211222222", "0110122112210110", "0000011012211221",
    "0022110211020022", "0110011020022222", "0011012201220011", "0000200022112221",
    "0000000211221222", "0222002200120011", "0011001200220222", "0120012001200120",
    "0000111122220000", "0120120120120120", "0120201212010120", "0011220011220011",
    "0011112222000011", "0101010122222222", "0000000021212121", "0022112200221122",
    "0022001100220011", "0220122102201221", "0101222222220101", "0000212121212121",
    "0101010101012222", "0222011102220111", "0002111200021112", "0000211221122112",
    "0222011101110222", "0002111211120002", "0110011001102222", "0000000021122112",
    "0110011022222222", "0022001100110022", "0022112211220022", "0000000000002112",
    "0002000100020001", "0222122202221222", "0101222222222222", "0111201122012220"]
A2 = [15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 2, 8, 2, 2, 8, 8, 15, 2, 8, 2, 2, 8, 8,
      2, 2, 15, 15, 6, 8, 2, 8, 15, 15, 2, 8, 2, 2, 2, 15, 15, 6, 6, 2, 6, 8, 15, 15, 2, 2, 15, 15, 15, 15, 15, 2,
      2, 15]
A3A = [3, 3, 15, 15, 8, 3, 15, 15, 8, 8, 6, 6, 6, 5, 3, 3, 3, 3, 8, 15, 3, 3, 6, 10, 5, 8, 8, 6, 8, 5, 15, 15,
       8, 15, 3, 5, 6, 10, 8, 15, 15, 3, 15, 5, 15, 15, 15, 15, 3, 15, 5, 5, 5, 8, 5, 10, 5, 10, 8, 13, 15, 12, 3, 3]
A3B = [15, 8, 8, 3, 15, 15, 3, 8, 15, 15, 15, 15, 15, 15, 15, 8, 15, 8, 15, 3, 15, 8, 15, 8, 3, 15, 6, 10, 15,
       15, 10, 8, 15, 3, 15, 10, 10, 8, 9, 10, 6, 15, 8, 15, 3, 6, 6, 8, 15, 3, 15, 15, 15, 15, 15, 15, 15, 15, 15,
       15, 3, 15, 15, 8]
W = {2: [0, 21, 43, 64], 3: [0, 9, 18, 27, 37, 46, 55, 64],
     4: [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]}
# mode : (sous-ensembles, bits partition, bits rotation, bit sélection, bits couleur, bits alpha,
#         p-bits par extrémité, p-bits partagés, bits index, bits index 2)
MODES = [(3, 4, 0, 0, 4, 0, 1, 0, 3, 0), (2, 6, 0, 0, 6, 0, 0, 1, 3, 0), (3, 6, 0, 0, 5, 0, 0, 0, 2, 0),
         (2, 6, 0, 0, 7, 0, 1, 0, 2, 0), (1, 0, 2, 1, 5, 6, 0, 0, 2, 3), (1, 0, 2, 0, 7, 8, 0, 0, 2, 2),
         (1, 0, 0, 0, 7, 7, 1, 0, 4, 0), (2, 6, 0, 0, 5, 5, 1, 0, 2, 0)]
PART = {1: [[0] * 16] * 64, 2: [[int(c) for c in s] for s in P2], 3: [[int(c) for c in s] for s in P3]}


def _ext(v, bits):
    v <<= 8 - bits
    return v | (v >> bits)


def bloc_bc7(blk):
    """16 octets -> liste de 16 (r, g, b, a)"""
    x = int.from_bytes(blk, 'little')
    if x & 0xFF == 0:
        return [(0, 0, 0, 0)] * 16
    mode = (x & -x).bit_length() - 1
    if mode > 7:
        return [(0, 0, 0, 0)] * 16
    ns, pb, rb, isb, cb, ab, epb, spb, ib, ib2 = MODES[mode]
    pos = mode + 1

    def rd(n):
        nonlocal pos
        v = (x >> pos) & ((1 << n) - 1)
        pos += n
        return v
    part = rd(pb)
    rot = rd(rb)
    sel = rd(isb)
    ne = 2 * ns
    ch = [[rd(cb) for _ in range(ne)] for _ in range(3)]
    ch.append([rd(ab) for _ in range(ne)] if ab else None)
    bits = [cb, cb, cb, ab]
    if epb:
        p = [rd(1) for _ in range(ne)]
        for c in range(4):
            if ch[c] is not None:
                ch[c] = [(v << 1) | p[e] for e, v in enumerate(ch[c])]
        bits = [b + 1 for b in bits]
    elif spb:
        p = [rd(1) for _ in range(ns)]
        for c in range(3):
            ch[c] = [(v << 1) | p[e // 2] for e, v in enumerate(ch[c])]
        bits = [b + 1 for b in bits]
    ep = [[_ext(ch[c][e], bits[c]) if ch[c] is not None else 255 for c in range(4)] for e in range(ne)]
    tab = PART[ns][part]
    anc = {0}
    if ns == 2:
        anc.add(A2[part])
    elif ns == 3:
        anc.update((A3A[part], A3B[part]))
    idx = [rd(ib - (1 if i in anc else 0)) for i in range(16)]
    idx2 = [rd(ib2 - (1 if i == 0 else 0)) for i in range(16)] if ib2 else None
    out = []
    for i in range(16):
        s = tab[i]
        e0, e1 = ep[2 * s], ep[2 * s + 1]
        if idx2 is None:
            w = W[ib][idx[i]]
            px = [((64 - w) * e0[c] + w * e1[c] + 32) >> 6 for c in range(4)]
        else:
            ic, ia, bc, ba = (idx[i], idx2[i], ib, ib2) if not sel else (idx2[i], idx[i], ib2, ib)
            wc, wa = W[bc][ic], W[ba][ia]
            px = [((64 - wc) * e0[c] + wc * e1[c] + 32) >> 6 for c in range(3)]
            px.append(((64 - wa) * e0[3] + wa * e1[3] + 32) >> 6)
        if rot:
            px[3], px[rot - 1] = px[rot - 1], px[3]
        out.append(tuple(px))
    return out


def bloc_bc1(blk):
    c0, c1, bits = int.from_bytes(blk[0:2], 'little'), int.from_bytes(blk[2:4], 'little'), \
        int.from_bytes(blk[4:8], 'little')

    def rgb(c):
        return (_ext(c >> 11, 5), _ext((c >> 5) & 63, 6), _ext(c & 31, 5))
    a, b = rgb(c0), rgb(c1)
    if c0 > c1:
        pal = [a + (255,), b + (255,), tuple((2 * p + q) // 3 for p, q in zip(a, b)) + (255,),
               tuple((p + 2 * q) // 3 for p, q in zip(a, b)) + (255,)]
    else:
        pal = [a + (255,), b + (255,), tuple((p + q) // 2 for p, q in zip(a, b)) + (255,), (0, 0, 0, 0)]
    return [pal[(bits >> (2 * i)) & 3] for i in range(16)]


def _decode(data, w, h, taille, fn):
    out = bytearray(w * h * 4)
    bw = max(1, (w + 3) // 4)
    for by in range((h + 3) // 4):
        for bx in range(bw):
            o = (by * bw + bx) * taille
            px = fn(data[o:o + taille])
            for i, p in enumerate(px):
                X, Y = 4 * bx + (i & 3), 4 * by + (i >> 2)
                if X < w and Y < h:
                    k = 4 * (Y * w + X)
                    out[k:k + 4] = bytes(p)
    return bytes(out)


def decode_bc7(data, w, h):
    return _decode(data, w, h, 16, bloc_bc7)


def decode_bc1(data, w, h):
    return _decode(data, w, h, 8, bloc_bc1)


def bloc_bc4(blk):
    """8 octets -> 16 valeurs 0-255"""
    a0, a1 = blk[0], blk[1]
    bits = int.from_bytes(blk[2:8], 'little')
    if a0 > a1:
        pal = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
    else:
        pal = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
    return [pal[(bits >> (3 * i)) & 7] for i in range(16)]


def bloc_bc5(blk):
    """16 octets -> 16 (x, y, z, 255) : carte de normales, z reconstruit"""
    xs, ys = bloc_bc4(blk[:8]), bloc_bc4(blk[8:])
    out = []
    for x, y in zip(xs, ys):
        fx, fy = x / 127.5 - 1, y / 127.5 - 1
        fz = max(0.0, 1 - fx * fx - fy * fy) ** 0.5
        out.append((x, y, int(round((fz + 1) * 127.5)), 255))
    return out


def decode_bc5(data, w, h):
    return _decode(data, w, h, 16, bloc_bc5)


def decode_bc4(data, w, h):
    """-> bytes RGBA (gris)"""
    return _decode(data, w, h, 8, lambda b: [(v, v, v, 255) for v in bloc_bc4(b)])
