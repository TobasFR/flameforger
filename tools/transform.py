"""Rotation par quarts de tour (autour de la verticale) d'une copie : voxels, objets, pièces.

Conventions (2026-11-17) :
- voxel i occupe [i, i+1) ; positions des objets en unités de 1/16384 m = 1/8192 voxel (entier, exact).
- rotation de k quarts de tour (θ = k·90°) avec la formule standard autour de +y :
  x' = x·cosθ + z·sinθ ; z' = −x·sinθ + z·cosθ   (k = 1 : (x, z) → (z, −x))
  identique à la rotation d'un vecteur par le quaternion (0, sin θ/2, 0, cos θ/2) → objets cohérents.
- rotation d'un objet (5 o après sa position) : u32 « smallest three » + 1 o d'échelle (0x80 = 1,0) :
  bits 30–31 = composante omise (la plus grande, positive) parmi (x, y, z, w) ; les 3 autres dans l'ordre,
  1re en bits 20–29, 2e en 10–19, 3e en 0–9 ; chacune signe (bit 9) + 9 bits de magnitude × (1/√2)/511.
- pièces de construction : orientation o ∈ 0..3 = lacet o·90° (hypothèse, même convention) → o' = (o+k) mod 4 ;
  taille (sx, sy, sz) → (sz, sy, sx) pour k impair.
"""
import math
import struct

K = 1 / math.sqrt(2)
VQ = 8192                     # unités de position par voxel


# ------------------------------------------------------------ quaternions
def quat_decode(rot5):
    u = struct.unpack_from('<I', rot5, 0)[0]
    idx = u >> 30
    cs = [(u >> 20) & 0x3FF, (u >> 10) & 0x3FF, u & 0x3FF]
    vals = [(-1 if c & 0x200 else 1) * (c & 0x1FF) / 511 * K for c in cs]
    big = math.sqrt(max(0.0, 1 - sum(v * v for v in vals)))
    return vals[:idx] + [big] + vals[idx:]                 # (x, y, z, w)


def quat_encode(q, scale_byte):
    n = math.sqrt(sum(c * c for c in q)) or 1
    q = [c / n for c in q]
    idx = max(range(4), key=lambda i: abs(q[i]))
    if q[idx] < 0:
        q = [-c for c in q]
    u = idx << 30
    for shift, v in zip((20, 10, 0), q[:idx] + q[idx + 1:]):
        mag = min(511, int(round(abs(v) / K * 511)))
        u |= ((0x200 if (v < 0 and mag) else 0) | mag) << shift
    return struct.pack('<I', u) + bytes([scale_byte])


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz]


def yaw_quat(k):
    t = math.radians(90 * k) / 2
    return [0.0, math.sin(t), 0.0, math.cos(t)]


def rotate_rot5(rot5, k):
    """Compose la rotation d'un objet avec k quarts de tour (inchangé si k = 0)."""
    if k % 4 == 0:
        return bytes(rot5)
    return quat_encode(quat_mul(yaw_quat(k), quat_decode(rot5)), rot5[4])


# ------------------------------------------------------------ transformation de la copie
class Transform:
    """Copie du cadre voxels [lo, hi] (inclus), tournée de k quarts de tour, coin min posé en D."""

    def __init__(self, lo, hi, k, D):
        self.lo, self.hi, self.k, self.D = tuple(lo), tuple(hi), k % 4, tuple(D)
        self.S = tuple(h - l + 1 for l, h in zip(self.lo, self.hi))

    @property
    def size(self):
        sx, sy, sz = self.S
        return (sz, sy, sx) if self.k % 2 else (sx, sy, sz)

    def _rel(self, rx, ry, rz, S):
        """rotation d'une position continue relative au coin min (S = taille du cadre, même unité)"""
        Sx, _, Sz = S
        k = self.k
        if k == 0:
            return rx, ry, rz
        if k == 1:
            return rz, ry, Sx - rx
        if k == 2:
            return Sx - rx, ry, Sz - rz
        return Sz - rz, ry, rx

    def voxel(self, p):
        """voxel entier du cadre -> voxel entier de la copie"""
        r = self._rel(2 * (p[0] - self.lo[0]) + 1, 2 * (p[1] - self.lo[1]) + 1, 2 * (p[2] - self.lo[2]) + 1,
                      tuple(2 * s for s in self.S))
        return tuple(d + (c - 1) // 2 for d, c in zip(self.D, r))

    def units(self, u):
        """position absolue en unités (1/8192 voxel) -> position absolue de la copie (entier exact)"""
        r = self._rel(*(c - l * VQ for c, l in zip(u, self.lo)), tuple(s * VQ for s in self.S))
        return tuple(d * VQ + c for d, c in zip(self.D, r))

    def box(self, mn, sz):
        """boîte entière (coin min, taille) -> boîte de la copie"""
        a = self._rel(*(m - l for m, l in zip(mn, self.lo)), self.S)
        b = self._rel(*(m + s - l for m, s, l in zip(mn, sz, self.lo)), self.S)
        nmn = tuple(d + min(x, y) for d, x, y in zip(self.D, a, b))
        nsz = tuple(abs(x - y) for x, y in zip(a, b))
        return nmn, nsz

    def orient(self, o):
        return (o + self.k) % 4

    @staticmethod
    def for_markers(lo, hi, k, low_block_voxels, dest_lo):
        """place la copie pour que le bloc cadre du bas (tourné) tombe sur le bloc destination"""
        t = Transform(lo, hi, k, (0, 0, 0))
        r = [t.voxel(p) for p in low_block_voxels]
        rmin = tuple(min(q[i] for q in r) for i in range(3))
        return Transform(lo, hi, k, tuple(d - m for d, m in zip(dest_lo, rmin)))
