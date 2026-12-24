"""Section entity_chunkNN des sauvegardes .ksd (objets : meubles, coffres, plantes, PNJ…).

Format (décodé le 2026-11-17, voir NOTES_DEUX_MODS.md « Objets / entités ») — section zstd, en-tête de bloc 14 o :
  u16 nt, nt × GUID 16 o (modèles d'entités = EntityTemplate)
  préfixe 7 o : `0d cf 61 94 c0` + u16 nb_bases
  puis une suite de GROUPES jusqu'à la fin :
    en-tête 7 o : u8 cx, u8 cy, u8 cz (cellule de grille de 128 m), u32 n (nombre d'entités)
    n enregistrements :
      u64 position locale : x = bits 0–20, y = bits 21–41, z = bits 42–63, unité 1/16384 m
      5 o rotation (quaternion compressé ; `00 00 00 c0 80` = identité)
      u16 index de modèle (dans la table des GUID)
      u8 drapeaux / composants, puis données des composants (longueur variable, non décodée)
  Les nb_bases premiers groupes contiennent l'entité « base » (format spécial).

La longueur d'un enregistrement n'est pas codée : on la retrouve par analyse avec retour arrière
(chaque groupe doit contenir exactement n enregistrements plausibles et finir sur l'en-tête suivant).

py tools/entites.py <save.ksd> [-v]   : liste des groupes / entités (positions monde en m)
"""
import math
import os
import struct
import sys
from compression import zstd

sys.path.insert(0, os.path.dirname(__file__))
from ksd_write import sections  # noqa: E402

Q = 16384.0          # unités par mètre
# types de section (u32 tels que stockés), toujours présents et dans cet ordre (vérifié sur 13 sauvegardes)
SECTION_ORDER = [bytes.fromhex(h) for h in (
    'cf6194c0 7d6b8b34 18473db2 adef0770 30c9f486 2b21dfb0 c440638f '
    '91d9f3d9 e9c572de e8562fd9 b05635d6 3268c58d 18a91d40').split()]
# jeu du 01/12/2026 (build 27054636) : 14 sections (nouvelle 67b265b2 après 2b21dfb0) ET rotation de 6 o au lieu de 5
# (même u32 d'angle ; échelle u16, 0x2000 = 1,0, au lieu d'un octet, 0x80 = 1,0) -> enregistrements de 17 o minimum.
# EntityChunk lit les deux ; en mémoire, les enregistrements sont TOUJOURS à l'ancienne disposition (rotation 5 o),
# reconvertis à l'écriture (échelle d'origine gardée à l'octet près) : plans, mod et coffres inchangés.
NEW_SECTION = bytes.fromhex('67b265b2')
SECTION_ORDER_14 = SECTION_ORDER[:6] + [NEW_SECTION] + SECTION_ORDER[6:]


LIGHT_SECTION = bytes.fromhex('91d9f3d9')    # lumières, portes, leviers… : 1 octet nul ajouté en 3e position du rest
# modèles rangés dans une AUTRE section par le nouveau format (relevé sur les sauvegardes du 01/12/2026, mêmes objets
# avant / après) : {modèle: (section, rest à l'ancienne disposition)}. Un objet d'un ancien plan y est replacé à
# l'écriture d'une sauvegarde au nouveau format.
MOVED_14 = {t: ('67b265b2', '00') for t in (
    '0671cf5fb5c35a41aeaa7bb2be794a0a 09854d2c1d0c964cb89878bfc87c088e 0b1dc2088af89541aaf8582af943efc7 '
    '267a0f676de9244c9644d51025ec26c5 370240b7b65897458bb11e293c0ebe94 68d29eee64b4a94fb50319af9ecb9471 '
    '74c3bc6371c2844387d07561d8a03e89 89cc1ca8064a454b8d4cf5dc24676440 8b399adef6bf634ca759cdb165c9c388 '
    'a97b9a0befae2040866379d940e754b9 ca032b7c0af3834cab95129d4f1c9cba d80a3ec704a28b419a2f8151988f7269').split()}
MOVED_14.update({
    'fd1a09c231f66041ac79574b951f5a4a': ('67b265b2', '0201'),
    '935ca3ac221eea4f9f12e1fdca7b65c3': ('91d9f3d9', '01036676f6b3784229c800'),        # Lanterne murale
    'ee377f25b838984ba1b4c021b2cdc2de': ('c440638f', '01599bff5b0000000000000000'),    # Tableau d'affichage
})


# un objet d'un ancien plan à replacer est TOUJOURS un décor court (section 18a91d40, rest de 1 ou 5 o)
OLD_DECOR_SECTION = bytes.fromhex('18a91d40')


class Rec(bytes):
    """enregistrement lu au nouveau format, converti à l'ancienne disposition ; garde ses octets d'origine (`orig`),
    réécrits tels quels tant que l'enregistrement n'est pas refait (découpage / concaténation -> bytes ordinaire)"""
    orig = None


def rec_from_new(b, sec=None):
    """octets au nouveau format -> enregistrement à l'ancienne disposition (Rec, octets d'origine gardés)"""
    s16 = struct.unpack_from('<H', b, 12)[0]
    rest = bytes(b[16:])
    if sec == LIGHT_SECTION and len(rest) >= 3:
        rest = rest[:2] + rest[3:]
    r = Rec(bytes(b[:12]) + bytes([min(255, (s16 + 32) >> 6)]) + bytes(b[14:16]) + rest)
    r.orig = bytes(b)
    return r


def rec_to_new(r, sec=None):
    """enregistrement à l'ancienne disposition -> octets au nouveau format"""
    if isinstance(r, Rec) and r.orig is not None:
        return r.orig
    rest = bytes(r[15:])
    if sec == LIGHT_SECTION and len(rest) >= 2:
        rest = rest[:2] + b'\x00' + rest[2:]
    return bytes(r[:12]) + struct.pack('<H', r[12] << 6) + bytes(r[13:15]) + rest


CELL = 128.0         # taille d'une cellule de grille (m)
sys.setrecursionlimit(20000)


def section_block(d, nom='entity_chunk00'):
    for n, bo, bs, h in sections(d):
        if n == nom:
            return d[bo:bo + bs]
    raise KeyError(nom)


def unpack_block(blk):
    """bloc de section -> (en-tête 14 o, données décompressées)"""
    return blk[:14], zstd.decompress(blk[14:])


def pack_block(head, raw, level=3):   # niveau 3 = celui du jeu (recompression identique à l octet)
    return bytes(head) + zstd.compress(bytes(raw), level=level)


# ---------------------------------------------------------------- position
def get_local(rec):
    v = struct.unpack_from('<Q', rec, 0)[0]
    return ((v & 0x1FFFFF) / Q, ((v >> 21) & 0x1FFFFF) / Q, (v >> 42) / Q)


def set_local(rec, x, y, z):
    q = [int(round(t * Q)) for t in (x, y, z)]
    if not (0 <= q[0] < 1 << 21 and 0 <= q[1] < 1 << 21 and 0 <= q[2] < 1 << 22):
        raise ValueError(f'position locale hors cellule : {x, y, z}')
    v = q[0] | (q[1] << 21) | (q[2] << 42)
    return struct.pack('<Q', v) + bytes(rec[8:])


def to_world(cell, local):
    return tuple(c * CELL + l for c, l in zip(cell, local))


def to_cell(world):
    """monde (m) -> (cellule, local)"""
    cell = tuple(int(w // CELL) for w in world)
    return cell, tuple(w - c * CELL for w, c in zip(world, cell))


def template_index(rec):
    return struct.unpack_from('<H', rec, 13)[0]


CELLQ = int(CELL * Q)   # taille d'une cellule en unités (2^21)


def shift_record(cell, rec, dq):
    """Décale un enregistrement de dq = (dx, dy, dz) unités (1/16384 m), calcul entier exact.
    Renvoie (nouvelle cellule, nouvel enregistrement)."""
    v = struct.unpack_from('<Q', rec, 0)[0]
    loc = (v & 0x1FFFFF, (v >> 21) & 0x1FFFFF, v >> 42)
    glob = [c * CELLQ + l + d for c, l, d in zip(cell, loc, dq)]
    ncell = tuple(g // CELLQ for g in glob)
    if not all(0 <= c < 256 for c in ncell):
        raise ValueError(f'cellule hors limites {ncell}')
    nl = [g - c * CELLQ for g, c in zip(glob, ncell)]
    nv = nl[0] | (nl[1] << 21) | (nl[2] << 42)
    return ncell, struct.pack('<Q', nv) + bytes(rec[8:])


ANIMAL_SECTION = '7d6b8b34'


def animal_set_pos(rest, pos):
    """rest d'un animal (section 7d6b8b34) avec sa position float (m) remplacée. Formats (chèvres du monde) :
    39 o `u16 | x y z | …` ; 41 o `u16 | 01 | 00 | x y z | …` ; 49 o `u16 | 01 | 01 | 8 o | x y z | …`"""
    off = 2 if len(rest) <= 39 else (12 if rest[3] & 1 else 4)
    out = bytearray(rest)
    struct.pack_into('<3f', out, off, *pos)
    return bytes(out)


def has_own_float_position(cell, rec, dist=64.0):
    """Vrai si l'enregistrement contient 3 floats proches de sa propre position monde
    (PNJ, animaux, objets mobiles : ils gardent une position float en plus de la position compacte)."""
    w = to_world(cell, get_local(rec))
    for k in range(8, len(rec) - 11):
        x, y, z = struct.unpack_from('<3f', rec, k)
        if abs(x - w[0]) < dist and abs(y - w[1]) < dist and abs(z - w[2]) < dist:
            return True
    return False


# ---------------------------------------------------------------- analyse
class EntityChunk:
    """entity_chunk décompressé. Structure (corrigée le 2026-11-17 soir) :
        u16 nt, nt × GUID 16 o (modèles)
        u8 nsec (13 dans le monde d'essai)
        nsec SECTIONS : u32 hash (type de section), u16 ng, puis ng GROUPES
            groupe : u8 cx, u8 cy, u8 cz, u32 n, puis n enregistrements
        La 1re section (hash c09461cf) contient les entités « base » (une par autel).
    self.sections = [{'hash': bytes4, 'groups': [{'cell', 'records', 'special'}]}]
    self.groups = liste à plat des mêmes groupes (pratique pour parcourir)."""
    def __init__(self, raw):
        self.raw = raw
        self.nt = struct.unpack_from('<H', raw, 0)[0]
        self.templates = [raw[2 + 16 * k:18 + 16 * k] for k in range(self.nt)]
        self.p0 = 2 + 16 * self.nt
        self.nsec = raw[self.p0]
        self.new = self.nsec == len(SECTION_ORDER_14)     # format du jeu du 01/12/2026 (rotation 6 o)
        self.x = 1 if self.new else 0                     # décalage des octets après la rotation
        self.L = 16 + self.x                              # longueur minimale d'un enregistrement
        self.order = SECTION_ORDER_14 if self.new else SECTION_ORDER
        self.sections = self._parse()
        if self.new:                                      # en mémoire : ancienne disposition
            for sec in self.sections:
                for g in sec['groups']:
                    g['records'] = [rec_from_new(r, sec['hash']) for r in g['records']]
        self.groups = [g for sec in self.sections for g in sec['groups']]

    def _sc(self, o):
        """octet d'échelle (ancien format : 0x80 = 1,0) de l'enregistrement en o, quel que soit le format"""
        if not self.new:
            return self.raw[o + 12]
        return (struct.unpack_from('<H', self.raw, o + 12)[0] >> 6) & 0x1FF

    def _is_rec(self, o, special=False):
        d = self.raw
        if o + self.L > len(d):
            return False
        if special:                        # entité « base » : format propre, rotation plausible
            if self.new:                   # autels : échelle 1,0 (0x2000) au nouveau format
                return 0x1C00 <= struct.unpack_from('<H', d, o + 12)[0] <= 0x2400 and not d[o + 7] & 0x80
            return bool(d[o + 12] & 0x80) and not d[o + 7] & 0x80
        if struct.unpack_from('<H', d, o + 13 + self.x)[0] >= self.nt:
            return False
        # nouveau format : échelle u16 (0x2000 = 1,0) entre 0,125 et 2,0, sinon ce n'est pas un début d'objet
        # (sans ce filtre, des ateliers collés étaient coupés en morceaux à la relecture, 01/12)
        return not self.new or 0x0400 <= struct.unpack_from('<H', d, o + 12)[0] <= 0x4000

    def _parse(self):
        import bisect
        d, end = self.raw, len(self.raw)
        MAXLEN = 4096
        # 1) en-têtes de section : hash dans un ordre fixe, chacun présent une fois
        if self.nsec not in (len(SECTION_ORDER), len(SECTION_ORDER_14)):
            raise ValueError(f'{self.nsec} sections (attendu {len(SECTION_ORDER)} ou {len(SECTION_ORDER_14)})')
        L, x = self.L, self.x
        heads, pos = [], self.p0 + 1
        for k, hsh in enumerate(self.order):
            h = d.find(hsh, pos) if k else pos
            if h < 0 or (k == 0 and d[h:h + 4] != hsh):
                raise ValueError(f'section {hsh.hex()} introuvable')
            heads.append((h, struct.unpack_from('<H', d, h + 4)[0]))
            pos = h + 6
        rec_ok = [o for o in range(self.p0, end - L + 1) if self._is_rec(o)]
        # cellules des entités « base » (1re section) : en-têtes 7 o suivant l'en-tête de section
        base_cells = [tuple(d[heads[0][0] + 6:heads[0][0] + 9])]
        if not heads[0][1]:
            base_cells = [(0, 0, 0)]

        def between(lst, lo, hi):
            return lst[bisect.bisect_left(lst, lo):bisect.bisect_right(lst, hi)]

        out = []
        for si, (h, ng) in enumerate(heads):
            r0 = h + 6
            r1 = heads[si + 1][0] if si + 1 < len(heads) else end
            special = si == 0
            # décor (dernière section) : enregistrements sans données (octet 15 = 0) de 16 o pile.
            # Ailleurs l'octet 15 est un état (ex. 0/1) et n'implique pas la longueur.
            fixed16 = d[h:h + 4] == self.order[-1]
            sec = {'hash': d[h:h + 4], 'groups': []}
            if ng == 0:
                if r0 != r1:
                    raise ValueError(f'section {sec["hash"].hex()} vide mais {r1 - r0} o')
                out.append(sec)
                continue
            # 2) en-têtes de groupe dans [r0, r1) : retour arrière, enregistrements plausibles
            memo = {}
            # en-tête de groupe plausible : cellule proche d'une base (±16 cellules = ±2 km)
            # (section des bases elle-même : une base peut être n'importe où sur la carte -> pas de filtre ;
            #  ensuite : proche d'UNE des bases, pas seulement de la première — 19/11, base à 21 cellules)
            hdr = [o for o in range(r0, r1 - 22)
                   if 1 <= struct.unpack_from('<I', d, o + 3)[0] <= (r1 - o - 7) // L
                   and (special or any(all(abs(d[o + k] - c[k]) <= 16 for k in range(3)) for c in base_cells))]

            def group_at(pos, left):
                if left == 0:
                    return [] if pos == r1 else None
                key = ('g', pos, left)
                if key in memo:
                    return memo[key]
                memo[key] = None
                if pos + 7 > r1:
                    return None
                n = struct.unpack_from('<I', d, pos + 3)[0]
                if not 1 <= n <= (r1 - pos - 7) // L or (special and n > 8):
                    return None
                res = recs_at(pos + 7, n, left)
                if res is not None:
                    memo[key] = [(pos, n)] + res
                return memo[key]

            def recs_at(pos, n, left):
                key = ('r', pos, n, left)
                if key in memo:
                    return memo[key]
                memo[key] = None
                if L * n > r1 - pos or not self._is_rec(pos, special):
                    return None
                hi = pos + L if (fixed16 and d[pos + 15 + x] == 0) else min(r1, pos + MAXLEN)
                if n > 1:
                    cands = range(pos + L, hi + 1) if special else between(rec_ok, pos + L, hi)
                elif left > 1:
                    cands = between(hdr, pos + L, hi)
                else:
                    cands = [r1] if r1 <= hi else []
                for q in cands:
                    sub = recs_at(q, n - 1, left) if n > 1 else group_at(q, left - 1)
                    if sub is not None:
                        memo[key] = sub
                        break
                return memo[key]

            G = group_at(r0, ng)
            if G is None:
                raise ValueError(f'groupes de la section {sec["hash"].hex()} indécoupables')
            # 3) enregistrements de chaque groupe (programmation dynamique)
            for gi, (o, n) in enumerate(G):
                nxt = G[gi + 1][0] if gi + 1 < len(G) else r1
                starts = self._base_split(o + 7, nxt, n) if special else self._best_split(o + 7, nxt, n, rec_ok, fixed16)
                if starts is None:
                    raise ValueError(f'découpage du groupe @{o} impossible')
                bounds = starts + [nxt]
                sec['groups'].append({'off': o, 'cell': tuple(d[o:o + 3]), 'special': special,
                                      'records': [d[a:b] for a, b in zip(bounds, bounds[1:])]})
            out.append(sec)
            if special and sec['groups']:          # objets des autres sections : près de N'IMPORTE QUELLE base
                base_cells = [g['cell'] for g in sec['groups']]
        return out

    def _base_split(self, s, e, n):
        if n == 1:
            return [s]
        raise ValueError('groupe « base » à plusieurs entités : non géré (2 autels dans la même cellule)')

    def _fail(self):
        raise ValueError('section vide inattendue')

    def _score(self, o, med=None):
        d = self.raw
        v = struct.unpack_from('<Q', d, o)[0]
        sc = 0
        if med is not None:
            xm, ym, zm = med
            dy = abs(((v >> 21) & 0x1FFFFF) / Q - ym)
            sc += max(-40.0, 8 - 2 * dy)    # proche de la hauteur typique du groupe (pénalité sinon)
            dh = math.hypot((v & 0x1FFFFF) / Q - xm, (v >> 42) / Q - zm)
            sc -= min(40.0, max(0.0, dh - 32) * 0.5)   # loin (> 32 m) du centre du groupe
        f = (v & 0x1FFFFF, (v >> 21) & 0x1FFFFF, v >> 42)
        if min(f) < 64:                      # coordonnée collée au bord de cellule : octets nuls
            sc -= 8
        sc -= 10 * sum(1 for t in (f[0], f[2]) if t < 0.25 * Q)   # x ou z à < 25 cm du bord
        if self._sc(o) & 0x80:
            sc += 4
        if self.new:   # échelle u16 (0x2000 = 1,0) : objets du jeu entre ~0,4 et ~1,6. PÉNALITÉ seulement (un bonus
            s16 = struct.unpack_from('<H', d, o + 12)[0]       # pousserait à couper les gros ateliers en morceaux)
            if not 0x0C00 <= s16 <= 0x3400:
                sc -= 30
        if not v >> 63:
            sc += 2
        if not v & 3:
            sc += 1
        sc += self._id_score(o)
        return sc

    def _id_score(self, o):
        """indice fort : le reste d'un objet commence par drapeaux + itemId DE SON MODÈLE (`01 <id>`, `09 <id>`,
        lumières `01 01 <id>`…) ; +30 si l'itemId attendu est là, −12 s'il est connu mais absent"""
        x = self.x
        ids = self._template_ids().get(struct.unpack_from('<H', self.raw, o + 13 + x)[0])
        if not ids or o + 22 + x > len(self.raw):
            return 0
        d = self.raw
        return 30 if (d[o + 16 + x:o + 20 + x] in ids or d[o + 17 + x:o + 21 + x] in ids
                       or (x and d[o + 18 + x:o + 22 + x] in ids)) else -12

    def _template_ids(self):
        if getattr(self, '_tids', None) is None:
            self._tids = {}
            try:
                import noms_jeu
                for i, g in enumerate(self.templates):
                    inf = noms_jeu.template_info(g.hex()) or {}
                    if inf.get('ids'):
                        self._tids[i] = {struct.pack('<I', x) for x in inf['ids']}
            except Exception:              # base des noms absente : pas d'indice
                self._tids = {}
        return self._tids

    def _best_split(self, s, e, n, rec_ok, fixed16=False):
        """n enregistrements couvrant exactement [s, e) ; renvoie la liste des débuts au meilleur score.
        Deux passes : sans critère de hauteur, puis avec la hauteur médiane du premier découpage."""
        first = self._split_dp(s, e, n, rec_ok, None, fixed16)
        if not first:
            return None
        loc = [get_local(self.raw[o:o + 8]) for o in first]
        med = tuple(sorted(c[k] for c in loc)[len(loc) // 2] for k in range(3))
        return self._split_dp(s, e, n, rec_ok, med, fixed16) or first

    def _split_dp(self, s, e, n, rec_ok, med, fixed16=False):
        """Même résultat que _split_dp_slow (mêmes égalités : plus petit indice), en O(n·m) grâce à un maximum
        glissant sur la fenêtre [o + 16, o + 2048] au lieu d'un balayage complet (40 s -> < 1 s sur 600 objets)."""
        import bisect
        from collections import deque
        d = self.raw
        i0, i1 = bisect.bisect_left(rec_ok, s), bisect.bisect_left(rec_ok, e)
        cand = rec_ok[i0:i1]
        if not cand or cand[0] != s:
            return None
        NEG = float('-inf')
        m = len(cand)
        pos = cand + [e]
        idx = {o: j for j, o in enumerate(pos)}
        L, x = self.L, self.x
        sc = [self._score(o, med) for o in cand]
        zero = [d[o + 15 + x] == 0 for o in cand]
        exact16 = [idx.get(o + L) for o in cand]
        only16 = [fixed16 and z for z in zero]
        prev = [NEG] * (m + 1)
        prev[m] = 0
        nxt = []
        for k in range(1, n + 1):
            cur = [NEG] * (m + 1)
            nk = [None] * (m + 1)
            dq = deque()            # indices, valeurs prev décroissantes ; avant = plus grand indice
            add = m                 # prochain indice à faire entrer dans la fenêtre (en descendant)
            for j in range(m - 1, -1, -1):
                o = pos[j]
                lo, hi = o + L, o + 2048
                while add > j and pos[add] >= lo:
                    v = prev[add]
                    if v > NEG:
                        while dq and prev[dq[-1]] <= v:
                            dq.pop()
                        dq.append(add)
                    add -= 1
                while dq and pos[dq[0]] > hi:
                    dq.popleft()
                ex = exact16[j]
                if only16[j]:
                    if ex is not None and prev[ex] > NEG:
                        cur[j], nk[j] = sc[j] + prev[ex], ex
                    continue
                if not dq:
                    continue
                best_i = dq[0]
                if zero[j]:
                    # octet 15 nul : 16 o sans pénalité, sinon -3 ; à égalité, le plus petit indice (o + 16)
                    w = prev[best_i] - (0 if best_i == ex else 3)
                    if ex is not None and prev[ex] > NEG and prev[ex] >= w:
                        cur[j], nk[j] = sc[j] + prev[ex], ex
                    else:
                        cur[j], nk[j] = sc[j] + w, best_i
                else:
                    cur[j], nk[j] = sc[j] + prev[best_i], best_i
            nxt.append(nk)
            prev = cur
        if prev[0] == NEG:
            return None
        out, j = [], 0
        for k in range(n, 0, -1):
            out.append(pos[j])
            j = nxt[k - 1][j]
        return out

    def _split_dp_slow(self, s, e, n, rec_ok, med, fixed16=False):
        import bisect
        d = self.raw
        i0, i1 = bisect.bisect_left(rec_ok, s), bisect.bisect_left(rec_ok, e)
        cand = rec_ok[i0:i1]
        if not cand or cand[0] != s:
            return None
        NEG = float('-inf')
        # best[k][j] : meilleur score pour couvrir [cand[j], e) avec k enregistrements
        idx = {o: j for j, o in enumerate(cand)}
        m = len(cand)
        best = [[NEG] * (m + 1) for _ in range(n + 1)]
        nxt = [[None] * (m + 1) for _ in range(n + 1)]
        best[0][m] = 0          # position e (indice m) avec 0 enregistrement restant
        pos = cand + [e]
        for k in range(1, n + 1):
            for j in range(m - 1, -1, -1):
                o = pos[j]
                L, x = self.L, self.x
                lo = o + L
                hi = o + L if (fixed16 and d[o + 15 + x] == 0) else o + 2048
                sc = self._score(o, med)
                zero = d[o + 15 + x] == 0
                jj = bisect.bisect_left(pos, lo)
                while jj <= m and pos[jj] <= hi:
                    if best[k - 1][jj] > NEG and (jj == m) == (k == 1):
                        # octet 15 nul : en général 16 o (sans données), mais pas toujours (état)
                        val = sc + best[k - 1][jj] - (3 if zero and pos[jj] - o != L else 0)
                        if val > best[k][j]:
                            best[k][j], nxt[k][j] = val, jj
                    jj += 1
        if best[n][0] == NEG:
            return None
        out, j = [], 0
        for k in range(n, 0, -1):
            out.append(pos[j]); j = nxt[k][j]
        return out

    def _relocate_moved(self):
        """nouveau format : objets (d'anciens plans) dont le modèle a changé de section -> section et rest du jeu actuel.
        Jamais un enregistrement lu dans la sauvegarde (Rec) ni un objet avec des données : le jeu range parfois ces
        modèles ailleurs, et les replacer effaçait leurs données (07/12 : 52 o perdus)."""
        by_hash = {s['hash']: s for s in self.sections}
        moved = []
        for sec in self.sections:
            if sec['hash'] != OLD_DECOR_SECTION:
                continue
            for g in sec['groups']:
                if g['special']:
                    continue
                keep = []
                for r in g['records']:
                    m = None if isinstance(r, Rec) or len(r) > 20 else MOVED_14.get(
                        self.templates[template_index(r)].hex())
                    if m and bytes.fromhex(m[0]) in by_hash:
                        moved.append((g['cell'], by_hash[bytes.fromhex(m[0])],
                                      bytes(r[:15]) + bytes.fromhex(m[1])))
                    else:
                        keep.append(r)
                g['records'] = keep
        for cell, sec, r in moved:
            tgt = next((g for g in sec['groups'] if g['cell'] == cell and not g['special']), None)
            if tgt is None:
                tgt = {'off': None, 'cell': cell, 'records': [], 'special': False}
                sec['groups'].append(tgt)
            tgt['records'].append(r)
        if moved:
            for sec in self.sections:
                sec['groups'] = [g for g in sec['groups'] if g['records'] or g['special']]
            self.groups = [g for sec in self.sections for g in sec['groups']]
        return len(moved)

    def serialize(self):
        if self.new:
            self._relocate_moved()
        out = bytearray(struct.pack('<H', self.nt))
        for t in self.templates:
            out += t
        out.append(len(self.sections))
        for sec in self.sections:
            if not self.new and sec['hash'] == NEW_SECTION:
                raise ValueError('objet du nouveau format (section 67b265b2) dans une sauvegarde à l\'ancien format')
            out += sec['hash'] + struct.pack('<H', len(sec['groups']))
            for g in sec['groups']:
                out += bytes(g['cell']) + struct.pack('<I', len(g['records']))
                for r in g['records']:
                    out += rec_to_new(r, sec['hash']) if self.new else r
        return bytes(out)

    def copy_box(self, lo_m, hi_m, shift_q, exclude_mobile=True, log=print):
        """Copie les entités (hors bases) dont la position monde est dans [lo_m, hi_m] (m),
        décalées de shift_q unités. Renvoie (nb copiées, nb exclues)."""
        todo, skipped = [], 0
        for gi, g in enumerate(self.groups):
            if g['special']:
                continue
            for ri, r in enumerate(g['records']):
                w = to_world(g['cell'], get_local(r))
                if all(a - 1e-6 <= c <= b + 1e-6 for a, c, b in zip(lo_m, w, hi_m)):
                    if exclude_mobile and has_own_float_position(g['cell'], r):
                        skipped += 1
                        log(f'  ignoré (PNJ/objet mobile) : modèle {template_index(r)} en '
                            f'({w[0]:.2f}, {w[1]:.2f}, {w[2]:.2f})')
                        continue
                    todo.append((gi, r))
        for gi, r in todo:
            src = self.groups[gi]
            sec = next(s for s in self.sections if any(g is src for g in s['groups']))
            ncell, nr = shift_record(src['cell'], r, shift_q)
            if ncell == src['cell']:
                tgt = src
            else:   # groupe de la même section pour la cellule cible, sinon nouveau groupe dans la section
                tgt = next((g for g in sec['groups'] if g['cell'] == ncell), None)
                if tgt is None:
                    tgt = {'off': None, 'cell': ncell, 'records': [], 'special': False}
                    sec['groups'].append(tgt)
                    self.groups.append(tgt)
            tgt['records'].append(nr)
            w0 = to_world(src['cell'], get_local(r))
            w1 = to_world(ncell, get_local(nr))
            extra = ' (identifiant/données à 8 o : drapeau 0x08)' if r[15] & 0x08 else ''
            log(f'  objet modèle {template_index(r):3d} ({len(r)} o) : ({w0[0]:.2f}, {w0[1]:.2f}, {w0[2]:.2f}) -> '
                f'({w1[0]:.2f}, {w1[1]:.2f}, {w1[2]:.2f}) m, cellule {ncell}{extra}')
        return len(todo), skipped

    def copy_transform(self, lo_m, hi_m, t, exclude_mobile=True, log=print, cut=False):
        """Comme copy_box, mais avec une transformation transform.Transform (rotation par quarts de tour) :
        position recalculée en unités entières, rotation de l'objet composée avec celle de la copie."""
        import transform
        todo, skipped = [], 0
        for gi, g in enumerate(self.groups):
            if g['special']:
                continue
            for ri, r in enumerate(g['records']):
                w = to_world(g['cell'], get_local(r))
                if all(a - 1e-6 <= c <= b + 1e-6 for a, c, b in zip(lo_m, w, hi_m)):
                    if exclude_mobile and has_own_float_position(g['cell'], r):
                        skipped += 1
                        log(f'  ignoré (PNJ/objet mobile) : modèle {template_index(r)} en '
                            f'({w[0]:.2f}, {w[1]:.2f}, {w[2]:.2f})')
                        continue
                    todo.append((gi, ri, r))
        originals = [(self.groups[gi], ri) for gi, ri, r in todo]
        for gi, ri, r in todo:
            src = self.groups[gi]
            sec = next(s for s in self.sections if any(g is src for g in s['groups']))
            v = struct.unpack_from('<Q', r, 0)[0]
            loc = (v & 0x1FFFFF, (v >> 21) & 0x1FFFFF, v >> 42)
            u = tuple(c * CELLQ + l for c, l in zip(src['cell'], loc))
            nu = t.units(u)
            ncell = tuple(c // CELLQ for c in nu)
            nl = [c - k * CELLQ for c, k in zip(nu, ncell)]
            if not all(0 <= c < 256 for c in ncell):
                raise ValueError(f'cellule hors limites {ncell}')
            nv = nl[0] | (nl[1] << 21) | (nl[2] << 42)
            nr = struct.pack('<Q', nv) + transform.rotate_rot5(r[8:13], t.k) + bytes(r[13:])
            if ncell == src['cell']:
                tgt = src
            else:   # groupe de la même section pour la cellule cible, sinon nouveau groupe dans la section
                tgt = next((g for g in sec['groups'] if g['cell'] == ncell), None)
                if tgt is None:
                    tgt = {'off': None, 'cell': ncell, 'records': [], 'special': False}
                    sec['groups'].append(tgt)
                    self.groups.append(tgt)
            tgt['records'].append(nr)
            w0 = to_world(src['cell'], get_local(r))
            w1 = to_world(ncell, get_local(nr))
            extra = ' (identifiant/données à 8 o : drapeau 0x08)' if r[15] & 0x08 else ''
            log(f'  objet modèle {template_index(r):3d} ({len(r)} o) : ({w0[0]:.2f}, {w0[1]:.2f}, {w0[2]:.2f}) -> '
                f'({w1[0]:.2f}, {w1[1]:.2f}, {w1[2]:.2f}) m, cellule {ncell}{extra}')
        if cut:   # couper-coller : on retire les originaux (les copies ont été ajoutées en fin de groupe)
            by_group = {}
            for g, ri in originals:
                by_group.setdefault(id(g), (g, []))[1].append(ri)
            for g, idx in by_group.values():
                for ri in sorted(idx, reverse=True):
                    del g['records'][ri]
            for sec in self.sections:   # un groupe vidé disparaît de sa section
                sec['groups'] = [g for g in sec['groups'] if g['records'] or g['special']]
            self.groups = [g for sec in self.sections for g in sec['groups']]
        return len(todo), skipped

    def clear_box(self, lo_m, hi_m, keep=None, dry=False):
        """« Vider la zone » : retire les objets dont la position (m) est dans [lo_m, hi_m], sauf les PNJ / objets
        mobiles et ceux pour lesquels keep(position) est vrai. dry=True : ne retire rien, compte seulement.
        Renvoie [(hash de section, enregistrement)] des objets retirés (ou à retirer)."""
        gone = []
        for sec in self.sections:
            if sec['hash'] not in CLEARABLE:      # jamais les autels, PNJ ni sections inconnues
                continue
            for g in sec['groups']:
                if g['special']:
                    continue
                kept = []
                for r in g['records']:
                    w = to_world(g['cell'], get_local(r))
                    if (all(a - 1e-6 <= c <= b + 1e-6 for a, c, b in zip(lo_m, w, hi_m))
                            and not has_own_float_position(g['cell'], r) and not (keep and keep(w))):
                        gone.append((sec['hash'], r))
                    else:
                        kept.append(r)
                if not dry:
                    g['records'] = kept
        if gone and not dry:
            for sec in self.sections:   # un groupe vidé disparaît de sa section
                sec['groups'] = [g for g in sec['groups'] if g['records'] or g['special']]
            self.groups = [g for sec in self.sections for g in sec['groups']]
        return gone

    def entities(self):
        """(index groupe, index enregistrement, cellule, position monde, modèle, octets)"""
        for gi, g in enumerate(self.groups):
            for ri, r in enumerate(g['records']):
                yield gi, ri, g['cell'], to_world(g['cell'], get_local(r)), \
                    (None if g['special'] else template_index(r)), r


CHEST_SECTION = bytes.fromhex('18473db2')   # coffres / mannequins (objets avec inventaire)
# sections que « vider la zone » peut retirer : décors simples, lumières / feux, ateliers, coffres, cultures (semis /
# plantes : sinon un plan recollé au même endroit empile ses semis — 19/11/2026)
CLEARABLE = {bytes.fromhex(h) for h in ('18a91d40', '91d9f3d9', 'adef0770', '18473db2', '3268c58d')}


def describe_gone(ec, gone, limit=12):
    """« Lit en bois brut ×1, Grand coffre magique ×90… » (noms du jeu) des objets d'une liste de clear_box"""
    import collections
    try:
        import noms_jeu
        name = noms_jeu.template_name
    except Exception:
        name = lambda g: None  # noqa: E731
    c = collections.Counter()
    for _h, r in gone:
        g = ec.templates[template_index(r)].hex()
        c[name(g) or f'objet {g[:8]}'] += 1
    import re
    top = [n for n, _k in c.most_common(limit)]
    beds = [n for n in c if n not in top and re.search(r'\b(Lit|Matelas)\b', n)]   # toujours cités (réapparition)
    parts = [f'{n} ×{c[n]}' for n in beds + top]
    if len(c) > len(top) + len(beds):
        parts.append(f'… (+{len(c) - len(top) - len(beds)} types)')
    return ', '.join(parts)


def inventory_size(rec):
    """nombre d'emplacements remplis d'un coffre (section CHEST_SECTION) : drapeaux, itemId, [id du nom 8 o],
    puis 03|04 n"""
    off = 20 + (8 if len(rec) > 15 and rec[15] & 0x08 else 0)
    if off + 1 < len(rec) and rec[off] in (3, 4):
        return rec[off + 1]
    return 0


def summarize_gone(gone):
    """(nb d'objets, nb de coffres non vides) d'une liste renvoyée par EntityChunk.clear_box"""
    full = sum(1 for h, r in gone if h == CHEST_SECTION and inventory_size(r) > 0)
    return len(gone), full


def name_ids(gone):
    """identifiants de nom (u64, bloc custom_strings) des objets nommés d'une liste renvoyée par clear_box"""
    return {struct.unpack_from('<Q', r, 20)[0] for _h, r in gone if len(r) >= 28 and r[15] & 0x08}


def drop_names(data, ids, log=print):
    """bloc custom_strings sans les noms `ids` (None si rien à retirer ou bloc absent)"""
    if not ids:
        return None
    try:
        head, entries = parse_custom_strings(section_block(data, 'custom_strings'))
    except (KeyError, ValueError):
        return None
    kept = [(s, t) for s, t in entries if s not in ids]
    if len(kept) == len(entries):
        return None
    log(f'noms retirés (objets supprimés) : {len(entries) - len(kept)}')
    blk = build_custom_strings(head, kept)
    parse_custom_strings(blk)
    return blk


# ---------------------------------------------------------------- noms donnés en jeu (coffres…)
# Bloc « custom_strings » (non compressé) : 'S2BH' + 10 o (constants : 02 00 00 00 04 00 02 00 00 00) + u32 nombre,
# puis {u64 identifiant, u32 longueur, texte UTF-8}. Un objet nommé : octet de drapeaux | 0x08, et l'identifiant
# (8 o) juste après l'itemId : `09 <itemId 4 o> <id 8 o> 03 …` (validé : coffre renommé en jeu le 18/11/2026).
def parse_custom_strings(blk):
    if blk[:4] != b'S2BH':
        raise ValueError('bloc custom_strings inconnu')
    n = struct.unpack_from('<I', blk, 14)[0]
    p, out = 18, []
    for _ in range(n):
        sid, ln = struct.unpack_from('<QI', blk, p)
        out.append((sid, blk[p + 12:p + 12 + ln].decode('utf-8')))
        p += 12 + ln
    if p != len(blk):
        raise ValueError('bloc custom_strings : longueur inattendue')
    return blk[:14], out


def build_custom_strings(head, entries):
    out = bytearray(head) + struct.pack('<I', len(entries))
    for sid, txt in entries:
        b = txt.encode('utf-8')
        out += struct.pack('<QI', sid, len(b)) + b
    return bytes(out)


def name_rest(rest, sid):
    """rest d'un objet (drapeaux + itemId + …) avec l'identifiant de nom `sid` (u64)"""
    rid = struct.pack('<Q', sid)
    if rest[0] & 0x08:
        return rest[:5] + rid + rest[13:]
    return bytes([rest[0] | 0x08]) + rest[1:5] + rid + rest[5:]


def load(path, nom='entity_chunk00'):
    d = open(path, 'rb').read()
    head, raw = unpack_block(section_block(d, nom))
    return d, head, EntityChunk(raw)


if __name__ == '__main__':
    d, head, ec = load(sys.argv[1])
    ok = ec.serialize() == ec.raw
    print(f'{len(ec.raw)} o, {ec.nt} modèles, {len(ec.sections)} sections, {len(ec.groups)} groupes, '
          f'{sum(len(g["records"]) for g in ec.groups)} entités, aller-retour identique : {ok}')
    gi = -1
    for si, sec in enumerate(ec.sections):
        print(f'section {si:2d} type {sec["hash"].hex()} : {len(sec["groups"])} groupe(s)')
        for g in sec['groups']:
            gi += 1
            print(f'  groupe {gi:2d} @{g["off"]:5d} cellule {g["cell"]} : {len(g["records"])} entités'
                  + (' (base)' if g['special'] else ''))
            if '-v' in sys.argv:
                for r in g['records']:
                    w = to_world(g['cell'], get_local(r))
                    t = '-' if g['special'] else template_index(r)
                    print(f'       ({w[0]:8.2f} {w[1]:7.2f} {w[2]:8.2f}) modèle {t!s:>3} rot {r[8:13].hex(" ")} '
                          f'{len(r):4d} o  {r[15:31].hex(" ")}')
