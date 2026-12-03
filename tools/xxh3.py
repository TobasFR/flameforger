"""XXH3-64 (seed 0, secret par défaut) en Python pur — utilisé par Enshrouded :
  - hash de section du conteneur .ksd : XXH3_64(bloc) & 0xFFFFFFFF
  - 2 octets de contrôle d'une cellule voxel : XXH3_64(1024 o de voxels décodés) & 0xFFFF (petit-boutiste)
Implémentation de référence (xxhash 0.8, XXH3_64bits) : chemins 0-16, 17-128, 129-240 et long (> 240).
VALIDÉ uniquement sur le chemin long (> 240 o : sections du conteneur, cellules de 1024 o).
Les chemins courts (≤ 240 o) n'ont pas été vérifiés — ne pas s'y fier sans test.
"""
import struct

M64 = (1 << 64) - 1
P32_1, P32_2, P32_3 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D
P64_1, P64_2, P64_3, P64_4, P64_5 = (0x9E3779B185EBCA87, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9,
                                    0x85EBCA77C2B2AE63, 0x27D4EB2F165667C5)
SECRET = bytes.fromhex(
    'b8fe6c3923a44bbe7c01812cf721ad1cded46de9839097db7240a4a4b7b3671fcb79e64eccc0e578825ad07dccff7221'
    'b8084674f743248ee03590e6813a264c3c2852bb91c300cb88d0658b1b532ea371644897a20df94e3819ef46a9deacd8'
    'a8fa763fe39c343ff9dcbbc7c70b4f1d8a51e04bcdb45931c89f7ec9d9787364eac5ac8334d3ebc3c581a0fffa1363eb'
    '170ddd51b7f0da49d316552629d4689e2b16be587d47a1fc8ff8b8d17ad031ce45cb3a8f95160428afd7fbcabb4b407e')
# Table lue dans enshrouded.exe @0x1416b4c40 (= kSecret par défaut de xxhash).


def _r64(b, i): return struct.unpack_from('<Q', b, i)[0]
def _r32(b, i): return struct.unpack_from('<I', b, i)[0]


def _avalanche(h):
    h ^= h >> 37
    h = (h * 0x165667919E3779F9) & M64
    return h ^ (h >> 32)


def _xxh64_avalanche(h):
    h ^= h >> 33
    h = (h * P64_2) & M64
    h ^= h >> 29
    h = (h * P64_3) & M64
    return h ^ (h >> 32)


def _mul_fold(a, b):
    p = a * b
    return (p & M64) ^ (p >> 64)


def _mix16(b, i, s, si, seed=0):
    lo, hi = _r64(b, i), _r64(b, i + 8)
    return _mul_fold(lo ^ ((_r64(s, si) + seed) & M64), hi ^ ((_r64(s, si + 8) - seed) & M64))


def _rotl32(x, r): return ((x << r) | (x >> (32 - r))) & 0xFFFFFFFF


def xxh3_64(data, secret=None):
    s = secret or SECRET
    n = len(data)
    if n <= 16:
        if n > 8:
            lo = _r64(data, 0) ^ ((_r64(s, 24) ^ _r64(s, 32)) & M64)
            hi = _r64(data, n - 8) ^ ((_r64(s, 40) ^ _r64(s, 48)) & M64)
            acc = (n + ((lo << 32 | lo >> 32) & M64 if False else 0)) & M64
            acc = (n + _bswap64(lo) + hi + _mul_fold(lo, hi)) & M64
            return _avalanche(acc)
        if n >= 4:
            i1, i2 = _r32(data, 0), _r32(data, n - 4)
            bitflip = (_r64(s, 8) ^ _r64(s, 16)) & M64
            inp = (i2 + (i1 << 32)) & M64
            k = inp ^ bitflip
            k ^= ((k << 49) | (k >> 15)) & M64 ^ ((k << 24) | (k >> 40)) & M64
            k = (k * 0x9FB21C651E98DF25) & M64
            k ^= (k >> 35) + n
            k = (k * 0x9FB21C651E98DF25) & M64
            return k ^ (k >> 28)
        if n > 0:
            c1, c2, c3 = data[0], data[n >> 1], data[n - 1]
            comb = (c1 << 16) | (c2 << 24) | c3 | (n << 8)
            bitflip = (_r32(s, 0) ^ _r32(s, 4)) & 0xFFFFFFFF
            return _xxh64_avalanche((comb ^ bitflip) & M64)
        return _xxh64_avalanche(_r64(s, 56) ^ _r64(s, 64))
    if n <= 128:
        acc = (n * P64_1) & M64
        if n > 32:
            if n > 64:
                if n > 96:
                    acc += _mix16(data, 48, s, 96); acc += _mix16(data, n - 64, s, 112)
                acc += _mix16(data, 32, s, 64); acc += _mix16(data, n - 48, s, 80)
            acc += _mix16(data, 16, s, 32); acc += _mix16(data, n - 32, s, 48)
        acc += _mix16(data, 0, s, 0); acc += _mix16(data, n - 16, s, 16)
        return _avalanche(acc & M64)
    if n <= 240:
        acc = (n * P64_1) & M64
        for i in range(8):
            acc += _mix16(data, 16 * i, s, 16 * i)
        acc = _avalanche(acc & M64)
        for i in range(8, n // 16):
            acc += _mix16(data, 16 * i, s, 16 * (i - 8) + 3)
        acc += _mix16(data, n - 16, s, 136 - 17)
        return _avalanche(acc & M64)
    # chemin long
    acc = [P32_3, P64_1, P64_2, P64_3, P64_4, P32_2, P64_5, P32_1]
    stripes_per_block = (len(s) - 64) // 8
    block_len = 64 * stripes_per_block

    def accumulate(off, nstripes):
        for st in range(nstripes):
            ip, sp = off + 64 * st, 8 * st
            for i in range(8):
                dv = _r64(data, ip + 8 * i)
                dk = dv ^ _r64(s, sp + 8 * i)
                acc[i ^ 1] = (acc[i ^ 1] + dv) & M64
                acc[i] = (acc[i] + (dk & 0xFFFFFFFF) * (dk >> 32)) & M64

    def scramble():
        for i in range(8):
            a = acc[i]
            a ^= a >> 47
            a ^= _r64(s, len(s) - 64 + 8 * i)
            acc[i] = (a * P32_1) & M64

    nb_blocks = (n - 1) // block_len
    for b in range(nb_blocks):
        accumulate(b * block_len, stripes_per_block)
        scramble()
    nstripes = ((n - 1) - block_len * nb_blocks) // 64
    accumulate(nb_blocks * block_len, nstripes)
    # dernier stripe
    ip, sp = n - 64, len(s) - 64 - 7
    for i in range(8):
        dv = _r64(data, ip + 8 * i)
        dk = dv ^ _r64(s, sp + 8 * i)
        acc[i ^ 1] = (acc[i ^ 1] + dv) & M64
        acc[i] = (acc[i] + (dk & 0xFFFFFFFF) * (dk >> 32)) & M64
    res = (n * P64_1) & M64
    for i in range(4):
        res += _mul_fold(acc[2 * i] ^ _r64(s, 11 + 16 * i), acc[2 * i + 1] ^ _r64(s, 11 + 16 * i + 8))
    return _avalanche(res & M64)


def _bswap64(x):
    return int.from_bytes(x.to_bytes(8, 'little'), 'big')


def cell_check(voxels):
    """2 octets de contrôle d'une cellule (voxels = 1024 o décodés)."""
    return struct.pack('<H', xxh3_64(voxels) & 0xFFFF)
