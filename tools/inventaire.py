"""« Chercher dans les coffres » (ex « Où est mon fer ? ») : contenu de tous les coffres d'un monde (lecture seule de la sauvegarde).

coffres(path) -> liste de {'nom', 'type', 'pos' (x, h, z en m), 'objets': [(nom, quantité)]}
chercher(liste, texte) -> [(objet, total, [(coffre, quantité)])], trié du plus abondant au moins abondant
Ligne de commande : py tools/inventaire.py <monde.ksd> [texte cherché]
"""
import os
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entites  # noqa: E402

_cache = {}


def _simple(s):
    """minuscules sans accents ni espaces insécables (« fér » = « Fer »)"""
    s = unicodedata.normalize('NFD', (s or '').replace('\xa0', ' ').replace(' ', ' ').lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')


def coffres(path):
    """coffres du monde ; gardé en mémoire tant que le fichier ne change pas"""
    import noms_jeu
    import vue3d
    st = os.stat(path)
    cle = (path, st.st_mtime_ns, st.st_size)
    if cle in _cache:
        return _cache[cle]
    d = open(path, 'rb').read()
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(d))[1])
    try:
        noms = dict(entites.parse_custom_strings(entites.section_block(d, 'custom_strings'))[1])
    except (KeyError, ValueError):
        noms = {}
    out = []
    for sec in ec.sections:
        if sec['hash'] != entites.CHEST_SECTION:
            continue
        for g in sec['groups']:
            if g['special']:
                continue
            for r in g['records']:
                rest = bytes(r[15:])
                if len(rest) < 7:
                    continue
                off = 5 + (8 if rest[0] & 0x08 else 0)
                if rest[off] not in (3, 4):
                    continue
                import struct
                sid = struct.unpack_from('<Q', rest, 5)[0] if rest[0] & 0x08 else None
                tpl = ec.templates[entites.template_index(r)].hex()
                typ = (noms_jeu.template_name(tpl) or noms_jeu.item_name(struct.unpack_from('<I', rest, 1)[0])
                       or 'Coffre')
                w = entites.to_world(g['cell'], entites.get_local(r))
                out.append({'nom': noms.get(sid) if sid is not None else None, 'type': typ,
                            'pos': (round(w[0], 1), round(w[1], 1), round(w[2], 1)),
                            'n': rest[off + 1], 'objets': vue3d._inventory(rest, off, rest[off + 1]),
                            'item': struct.unpack_from('<I', rest, 1)[0], 'pos_m': tuple(w)})   # 22/11 : FFMOV1
    _cache.clear()
    _cache[cle] = out
    return out


ATELIER_SECTION = bytes.fromhex('adef0770')     # ateliers à stock (forge, fonderie, four, séchoir, pépinière…)
_cache_at = {}


def _stock_atelier(rest):
    """(début, n) de l'inventaire d'un atelier : il est À LA FIN de l'enregistrement, « 02 n » + n × 8 o (case,
    itemId, quantité u16, drapeau) ; None si introuvable (objet unique avec octets en plus…)"""
    for n in range(0, 64):
        off = len(rest) - 2 - 8 * n
        if off < 5:
            return None
        if rest[off] == 2 and rest[off + 1] == n:
            return off, n
    return None


def ateliers(path):
    """26/11 (demande : « déplacer un atelier avec son stock ») : ateliers à stock du monde (section adef0770), même
    forme que coffres() + 'atelier': True. L'établi, la table de décoration… (section 18a91d40) n'ont pas de stock."""
    import struct
    import noms_jeu
    import vue3d
    st = os.stat(path)
    cle = (path, st.st_mtime_ns, st.st_size)
    if cle in _cache_at:
        return _cache_at[cle]
    d = open(path, 'rb').read()
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(d))[1])
    out = []
    for sec in ec.sections:
        if sec['hash'] != ATELIER_SECTION:
            continue
        for g in sec['groups']:
            if g['special']:
                continue
            for r in g['records']:
                rest = bytes(r[15:])
                ti = entites.template_index(r)
                if len(rest) < 5 or ti >= len(ec.templates):
                    continue
                s = _stock_atelier(rest)
                item = struct.unpack_from('<I', rest, 1)[0]
                typ = noms_jeu.template_name(ec.templates[ti].hex()) or noms_jeu.item_name(item) or 'Atelier'
                w = entites.to_world(g['cell'], entites.get_local(r))
                out.append({'nom': None, 'type': typ, 'pos': (round(w[0], 1), round(w[1], 1), round(w[2], 1)),
                            'n': s[1] if s else 0, 'objets': vue3d._inventory(rest, s[0], s[1]) if s else [],
                            'item': item, 'pos_m': tuple(w), 'atelier': True})
    _cache_at.clear()
    _cache_at[cle] = out
    return out


def chercher(liste, texte=''):
    """[(objet, total, [(coffre, quantité)])] des objets dont le nom contient `texte` (tous si vide)"""
    t = _simple(texte).strip()
    par_objet = {}
    for c in liste:
        for nom, q in c['objets']:
            if t and t not in _simple(nom):
                continue
            par_objet.setdefault(nom, {}).setdefault(id(c), [c, 0])[1] += q
    res = []
    for nom, cs in par_objet.items():
        lst = sorted(((c, q) for c, q in cs.values()), key=lambda cq: -cq[1])
        res.append((nom, sum(q for _c, q in lst), lst))
    res.sort(key=lambda r: (rang_mot(r[0], texte), -r[1], r[0].lower()))
    return res


def rang_mot(nom, texte):
    """0 = mot exact (« Fer »), 1 = début de mot (« Ferraille »), 2 = ailleurs dans le nom ; sert aussi à griser"""
    t = _simple(texte).strip()
    mots = _simple(nom).replace("'", ' ').replace('-', ' ').split()
    return 0 if not t or t in mots else 1 if any(m.startswith(t) for m in mots) else 2


def voisin(c, liste, rayon=8.0):
    """coffre NOMMÉ le plus proche de `c` (à moins de `rayon` m), pour situer un coffre sans nom ; None sinon"""
    best, bd = None, rayon * rayon
    for o in liste:
        if o is c or not o['nom']:
            continue
        d = sum((a - b) ** 2 for a, b in zip(o['pos'], c['pos']))
        if d <= bd:
            best, bd = o, d
    return best


def libelle(c):
    """« RESSOURCES (Grand coffre magique) » ou « Grand coffre magique » si sans nom"""
    return f'{c["nom"]} ({c["type"]})' if c['nom'] else c['type']


if __name__ == '__main__':
    lst = coffres(sys.argv[1])
    print(f'{len(lst)} coffres, {sum(1 for c in lst if c["n"])} non vides, '
          f'{sum(1 for c in lst if c["nom"])} nommés')
    for nom, tot, cs in chercher(lst, ' '.join(sys.argv[2:]))[:40]:
        print(f'{tot:6d}  {nom}')
        for c, q in cs[:6]:
            print(f'         {q:5d}  {libelle(c)}  @ x {c["pos"][0]} z {c["pos"][2]} h {c["pos"][1]}')
