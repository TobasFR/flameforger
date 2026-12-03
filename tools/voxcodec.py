"""Codec des cellules détaillées v6 (8x8x8 voxels), traduit de enshrouded.exe (fonction 0x1410cc7d0).

Données d'une cellule (après l'octet C0|len et l'octet len) = corps + 2 octets de contrôle.
Le corps est lu par les deux bouts :
  - depuis le DÉBUT : un flux de bits, bit de poids faible d'abord ;
  - depuis la FIN   : des octets (matériaux pendant la passe 1, puis densités pendant la passe 2).

Code de longueur (Elias-gamma entrelacé) : v = 1 ; tant que bit_continue == 1 : v = 2*v + bit_donnée.
  Dans la passe 1 le 1er bit de continuation suit directement le bit « nouveau matériau ».

Passe 1 (matériaux), jusqu'à 512 voxels :
  bit n : 1 -> matériau = octet suivant lu depuis la fin ; 0 -> matériau = celui d'avant le précédent (bascule)
  longueur L ; les L voxels suivants prennent ce matériau.
Passe 2 (densités), jusqu'à 512 voxels, m = matériau du voxel courant :
  bit e : 1 -> densité = octet suivant lu depuis la fin (si m >= 0x80 elle devient la « dernière densité »)
          0 -> densité par défaut : 0 si m == 0, 0xFF si m < 0x80, sinon la dernière densité explicite
  si densité ∉ {0, 0xFF} et m < 0x80 : longueur 1 (aucun bit) ; sinon longueur L (code ci-dessus)
Fin : les octets consommés par l'avant et par l'arrière doivent se rejoindre exactement.

Sortie : 1024 octets = 512 x (matériau, densité), index = x + 8y + 64z (même format que les cellules v5).
"""


class CodecError(Exception):
    pass


class _Reader:
    def __init__(self, body):
        self.b = body
        self.front = 0          # prochain octet du flux de bits
        self.back = len(body)   # les octets « depuis la fin » sont lus en décrémentant
        self.acc = 0
        self.n = 0              # bits disponibles dans acc

    def bit(self):
        if self.n == 0:
            if self.front >= self.back:
                raise CodecError('flux de bits épuisé')
            self.acc = self.b[self.front]
            self.front += 1
            self.n = 8
        v = self.acc & 1
        self.acc >>= 1
        self.n -= 1
        return v

    def byte_from_end(self):
        if self.back <= self.front:
            raise CodecError('plus d\'octets en fin')
        self.back -= 1
        return self.b[self.back]

    def length(self, first_cont=None):
        v = 1
        c = self.bit() if first_cont is None else first_cont
        while c:
            v = 2 * v + self.bit()
            c = self.bit()
        return v


def decode(data, n=512):
    """data = octets de la cellule SANS l'en-tête C0/len, AVEC les 2 octets de contrôle."""
    r = _Reader(data[:-2])
    mat = bytearray(n)
    den = bytearray(n)
    # passe 1
    i = 0
    cur = prev = 0
    while i < n:
        new = r.bit()
        m = r.byte_from_end() if new else prev
        prev, cur = cur, m
        L = r.length()
        if i + L > n:
            raise CodecError('dépassement passe 1')
        mat[i:i + L] = bytes([m]) * L
        i += L
    # passe 2
    i = 0
    last = 0
    while i < n:
        m = mat[i]
        if r.bit():
            d = r.byte_from_end()
            if m >= 0x80:
                last = d
        elif m == 0:
            d = 0
        elif m < 0x80:
            d = 0xFF
        else:
            d = last
        if d not in (0, 0xFF) and m < 0x80:
            L = 1
        else:
            L = r.length()
        if i + L > n:
            raise CodecError('dépassement passe 2')
        den[i:i + L] = bytes([d]) * L
        i += L
    if r.front != r.back:
        raise CodecError(f'fin incohérente : avant={r.front} arrière={r.back}')
    out = bytearray(2 * n)
    out[0::2] = mat
    out[1::2] = den
    return bytes(out)


# ---------------------------------------------------------------- encodeur

class _Writer:
    def __init__(self):
        self.bits = []
        self.back = []      # octets dans l'ordre où le décodeur les lira (depuis la fin)

    def bit(self, b):
        self.bits.append(b & 1)

    def length(self, L, with_first_cont=True):
        digits = bin(L)[3:]             # bits après le 1 de tête, poids fort d'abord
        for d in digits:
            self.bit(1)
            self.bit(int(d))
        self.bit(0)

    def body(self):
        out = bytearray((len(self.bits) + 7) // 8)
        for i, b in enumerate(self.bits):
            out[i >> 3] |= b << (i & 7)
        return bytes(out) + bytes(reversed(self.back))


def _runs(seq, start):
    v = seq[start]
    j = start + 1
    while j < len(seq) and seq[j] == v:
        j += 1
    return j - start


def encode_body(voxels):
    """voxels = 1024 o (matériau, densité) -> corps de cellule détaillée (sans contrôle)."""
    n = len(voxels) // 2
    mat, den = voxels[0::2], voxels[1::2]
    w = _Writer()
    # passe 1
    i = 0
    cur = prev = 0
    while i < n:
        m = mat[i]
        L = _runs(mat, i)
        if m == prev:
            w.bit(0)
        else:
            w.bit(1)
            w.back.append(m)
        prev, cur = cur, m
        w.length(L)
        i += L
    # passe 2
    i = 0
    last = 0
    while i < n:
        m, d = mat[i], den[i]
        default = 0 if m == 0 else (0xFF if m < 0x80 else last)
        if d == default:
            w.bit(0)
        else:
            w.bit(1)
            w.back.append(d)
            if m >= 0x80:
                last = d
        if d not in (0, 0xFF) and m < 0x80:
            L = 1
        else:
            L = _runs(den, i)
            w.length(L)
        i += L
    return w.body()


def uniform_code(voxels):
    """Code 1 octet si la cellule est uniforme (matériau m, densité FF ou 0 si m = 0), sinon None."""
    m = voxels[0]
    d = 0 if m == 0 else 0xFF
    if m + 1 < 0xC0 and voxels == bytes([m, d]) * (len(voxels) // 2):
        return m + 1
    return None


def encode_cell(voxels):
    """voxels (1024 o) -> octets de la cellule tels qu'écrits dans le chunk :
    soit 1 octet (cellule uniforme), soit C0|len_hi, len_lo, corps, 2 octets de contrôle XXH3."""
    from xxh3 import cell_check
    u = uniform_code(voxels)
    if u is not None:
        return bytes([u])
    data = encode_body(voxels) + cell_check(voxels)
    if len(data) > 0x3FFF:
        raise CodecError('cellule trop grosse')
    return bytes([0xC0 | (len(data) >> 8), len(data) & 0xFF]) + data
