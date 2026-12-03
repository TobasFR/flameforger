"""Encodeur JPEG de base (baseline, 4:2:0, tables de Huffman optimisées par image), numpy seul.

jpeg_rgb(px_rgba_bytes, w, h, qualite=80) -> octets JPEG (l'alpha est ignoré)
Sert à alléger les pages de l'aperçu web (textures du jeu : ~6 fois plus léger que le PNG).
"""
import heapq
import struct

import numpy as np

QL = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
               14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
               49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]).reshape(8, 8)
QC = np.full((8, 8), 99)
QC[:4, :4] = np.array([17, 18, 24, 47, 18, 21, 26, 66, 24, 26, 56, 99, 47, 66, 99, 99]).reshape(4, 4)


def _zigzag():
    return sorted(((x, y) for y in range(8) for x in range(8)),
                  key=lambda p: (p[0] + p[1], p[1] if (p[0] + p[1]) % 2 else p[0]))


ZZ = [y * 8 + x for x, y in _zigzag()]
_k = np.arange(8)
DCT = np.where(_k[:, None] == 0, np.sqrt(1 / 8), 0.5) * np.cos((2 * _k[None, :] + 1) * _k[:, None] * np.pi / 16)


def _qtable(base, q):
    s = 5000 / q if q < 50 else 200 - 2 * q
    return np.clip((base * s + 50) // 100, 1, 255).astype(int)


def _blocs(plan):
    """plan (H, W) multiple de 8 -> (n, 8, 8) dans l'ordre ligne de blocs"""
    H, W = plan.shape
    return plan.reshape(H // 8, 8, W // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)


def _coefs(blocs, q):
    c = DCT @ (blocs - 128.0) @ DCT.T
    return np.round(c / q).astype(int).reshape(-1, 64)[:, ZZ]


def _cat(v):
    return int(abs(v)).bit_length()


def _huff(freq):
    """fréquences {symbole: n} -> (BITS[16], HUFFVAL) limités à 16 bits (méthode JPEG, annexe K.2)"""
    freq = dict(freq)
    freq[256] = 1                       # symbole réservé : aucun code tout à 1
    heap = [(f, i, [s]) for i, (s, f) in enumerate(freq.items())]
    heapq.heapify(heap)
    long_ = {s: 0 for s in freq}
    cpt = len(heap)
    while len(heap) > 1:
        f1, _, a = heapq.heappop(heap)
        f2, _, b = heapq.heappop(heap)
        for s in a + b:
            long_[s] += 1
        cpt += 1
        heapq.heappush(heap, (f1 + f2, cpt, a + b))
    bits = [0] * 33
    for s, L in long_.items():
        bits[max(L, 1)] += 1
    for i in range(32, 16, -1):          # limitation à 16 bits
        while bits[i] > 0:
            j = i - 2
            while bits[j] == 0:
                j -= 1
            bits[i] -= 2
            bits[i - 1] += 1
            bits[j + 1] += 2
            bits[j] -= 1
    i = 16
    while bits[i] == 0:                  # retire le symbole réservé (le plus long)
        i -= 1
    bits[i] -= 1
    ordre = sorted((s for s in freq if s != 256), key=lambda s: (long_[s], -freq[s], s))
    return bits[1:17], ordre


def _codes(bits, vals):
    codes, code, k = {}, 0, 0
    for L in range(1, 17):
        for _ in range(bits[L - 1]):
            codes[vals[k]] = (code, L)
            code += 1
            k += 1
        code <<= 1
    return codes


def jpeg_rgb(px, w, h, qualite=80):
    a = np.frombuffer(px, dtype=np.uint8).reshape(h, w, 4)[..., :3].astype(np.float64)
    Y = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    Cb = 128 - 0.168736 * a[..., 0] - 0.331264 * a[..., 1] + 0.5 * a[..., 2]
    Cr = 128 + 0.5 * a[..., 0] - 0.418688 * a[..., 1] - 0.081312 * a[..., 2]
    H2, W2 = -(-h // 16) * 16, -(-w // 16) * 16
    pad = lambda p: np.pad(p, ((0, H2 - h), (0, W2 - w)), mode='edge')
    Y, Cb, Cr = pad(Y), pad(Cb), pad(Cr)
    Cb = Cb.reshape(H2 // 2, 2, W2 // 2, 2).mean((1, 3))
    Cr = Cr.reshape(H2 // 2, 2, W2 // 2, 2).mean((1, 3))
    ql, qc = _qtable(QL, qualite), _qtable(QC, qualite)
    cy, cb, cr = _coefs(_blocs(Y), ql), _coefs(_blocs(Cb), qc), _coefs(_blocs(Cr), qc)
    # ordre des MCU (16×16) : 4 blocs Y, puis Cb, Cr
    my, mx = H2 // 16, W2 // 16
    yb = cy.reshape(my, 2, mx, 2, 64).transpose(0, 2, 1, 3, 4).reshape(my * mx, 4, 64)
    seq = []                              # (composante 0 Y / 1 chroma, index de prédiction, coefs)
    for m in range(my * mx):
        for k in range(4):
            seq.append((0, yb[m, k]))
        seq.append((1, cb[m]))
        seq.append((2, cr[m]))
    # symboles
    pred = [0, 0, 0]
    syms = []
    fdc, fac = [{}, {}], [{}, {}]
    for comp, c in seq:
        t = 0 if comp == 0 else 1
        d = int(c[0]) - pred[comp]
        pred[comp] = int(c[0])
        s = _cat(d)
        fdc[t][s] = fdc[t].get(s, 0) + 1
        bl = [('dc', t, s, d)]
        nz = np.nonzero(c[1:])[0]
        last = 0
        for i in nz:
            i = int(i) + 1
            run = i - last - 1
            while run > 15:
                fac[t][0xF0] = fac[t].get(0xF0, 0) + 1
                bl.append(('ac', t, 0xF0, None))
                run -= 16
            v = int(c[i])
            sy = (run << 4) | _cat(v)
            fac[t][sy] = fac[t].get(sy, 0) + 1
            bl.append(('ac', t, sy, v))
            last = i
        if last < 63:
            fac[t][0] = fac[t].get(0, 0) + 1
            bl.append(('ac', t, 0, None))
        syms.extend(bl)
    tabs = {('dc', t): _huff(fdc[t]) for t in (0, 1)}
    tabs.update({('ac', t): _huff(fac[t]) for t in (0, 1)})
    codes = {k: _codes(*v) for k, v in tabs.items()}
    # flux de bits
    out = bytearray()
    acc, nb = 0, 0
    for kind, t, sy, v in syms:
        code, L = codes[(kind, t)][sy]
        acc = (acc << L) | code
        nb += L
        sz = sy & 15 if kind == 'ac' else sy
        if v is not None and sz:
            acc = (acc << sz) | (v if v > 0 else v + (1 << sz) - 1)
            nb += sz
        while nb >= 8:
            nb -= 8
            b = (acc >> nb) & 0xFF
            out.append(b)
            if b == 0xFF:
                out.append(0)
        acc &= (1 << nb) - 1
    if nb:
        b = ((acc << (8 - nb)) | ((1 << (8 - nb)) - 1)) & 0xFF
        out.append(b)
        if b == 0xFF:
            out.append(0)

    def seg(marker, data):
        return b'\xff' + bytes([marker]) + struct.pack('>H', len(data) + 2) + data
    dqt = bytes([0]) + bytes(int(v) for v in ql.reshape(64)[ZZ]) + bytes([1]) + bytes(int(v) for v in qc.reshape(64)[ZZ])
    sof = struct.pack('>BHHB', 8, h, w, 3) + bytes([1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1])
    dht = b''
    for (kind, t), (bits, vals) in sorted(tabs.items()):
        dht += bytes([(0 if kind == 'dc' else 0x10) | t]) + bytes(bits) + bytes(vals)
    sos = bytes([3, 1, 0x00, 2, 0x11, 3, 0x11, 0, 63, 0])
    return (b'\xff\xd8' + seg(0xE0, b'JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00') + seg(0xDB, dqt)
            + seg(0xC0, sof) + seg(0xC4, dht) + seg(0xDA, sos) + bytes(out) + b'\xff\xd9')
