"""Lecture (seule) des blocs de contenu des archives du jeu Enshrouded 1.0 (enshrouded.kfc + enshrouded_NNN.dat).

Format KFC4 d'après le code source libre de kfc-parser (Brabb3l, crates/kfc-base/src/container/header.rs) :
  u32 magic 'KFC4', u32 size, u32 unk (12), 4 o de bourrage, puis 16 emplacements {u32 offset RELATIF à la
  position du champ, u32 count} : version, containers, unused0, unused1, resource_locations, resource_indices,
  content_buckets, content_keys, content_values, resource_buckets, resource_keys, resource_values,
  resource_bundle_buckets, resource_bundle_keys, resource_bundle_values, resource_chunks.
  content_keys[i] = ContentHash 16 o (u32 size, u32 hash0, hash1, hash2) ;
  content_values[i] = {u32 offset, u16 flags, u16 container_index, 8 o} -> bloc brut de `size` octets à
  `offset` dans enshrouded_{container_index:03}.dat.
"""
import os
import struct

from chemins import JEU as GAME   # 30/11 : trouvé tout seul (tools/chemins.py)
FIELDS = ['version', 'containers', 'unused0', 'unused1', 'resource_locations', 'resource_indices',
          'content_buckets', 'content_keys', 'content_values', 'resource_buckets', 'resource_keys',
          'resource_values', 'resource_bundle_buckets', 'resource_bundle_keys', 'resource_bundle_values',
          'resource_chunks']


class KFC:
    def __init__(self, game=GAME, name='enshrouded'):
        self.game, self.name = game, name
        d = open(os.path.join(game, name + '.kfc'), 'rb').read()
        if d[:4] != b'KFC4':
            raise ValueError(f'format inattendu {d[:4]!r}')
        self.loc = {}
        pos = 16
        for f in FIELDS:
            off, cnt = struct.unpack_from('<II', d, pos)
            self.loc[f] = (pos + off, cnt)
            pos += 8
        ko, n = self.loc['content_keys']
        vo, n2 = self.loc['content_values']
        assert n == n2
        self.content = {}
        for i in range(n):
            key = d[ko + 16 * i:ko + 16 * i + 16]
            off, flags, cont = struct.unpack_from('<IHH', d, vo + 16 * i)
            self.content[key] = (off, flags, cont)

    def read_content(self, size, h0, h1, h2):
        key = struct.pack('<IIII', size, h0, h1, h2)
        if key not in self.content:
            return None
        off, flags, cont = self.content[key]
        with open(os.path.join(self.game, f'{self.name}_{cont:03}.dat'), 'rb') as f:
            f.seek(off)
            return f.read(size)


if __name__ == '__main__':
    k = KFC()
    print(len(k.content), 'blocs de contenu indexés')
