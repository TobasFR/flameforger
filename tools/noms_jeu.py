"""Base des noms des objets du jeu (en français), construite à partir des fichiers du jeu (lecture seule).

Chaîne décodée le 2026-11-17 :
  modèle d'entité (GUID dans la sauvegarde) = ItemInfo.placedEntity  ;  identifiant d'objet (u32 dans la
  sauvegarde : objet posé, objets des coffres) = ItemInfo.itemId  ;  nom = ItemInfo.name (GUID de LocaTag) ;
  texte = table de la langue (LocaTagCollectionResource -> bloc de contenu), clé = FNV-1a 32 bits des 16 octets
  du GUID (ordre « bytes_le »).
  Table de langue : u32 8, u32 n, puis n entrées de 24 o {u32 clé, u32 position relative (au champ), u32 longueur,
  12 o}, puis les textes UTF-8.

Construction (après une mise à jour du jeu) :
  1. kfc-parser (https://github.com/Brabb3l/kfc-parser, v0.2.0, lecture seule) :
       kfc-parser.exe unpack -g "<jeu>" -o <sortie>/items -f "tkeen::ItemInfo"
       kfc-parser.exe unpack -g "<jeu>" -o <sortie>/loca  -f "tkeen::LocaTagCollectionResource"
  2. py tools/noms_jeu.py <sortie>   -> tools/data/objets_jeu.json
"""
import glob
import re
import json
import os
import struct
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'objets_jeu.json')


def fnv1a(bs):
    h = 0x811c9dc5
    for c in bs:
        h = ((h ^ c) * 0x1000193) & 0xFFFFFFFF
    return h


def loca_table(blob):
    _, n = struct.unpack_from('<II', blob, 0)
    out = {}
    for i in range(n):
        e = 8 + 24 * i
        key, off, ln = struct.unpack_from('<III', blob, e)
        t = blob[e + 4 + off:e + 4 + off + ln].decode('utf-8', 'replace')
        out[key] = re.sub(r'<[^>]+>', '', t).strip()        # balises de mise en forme du jeu
    return out


def build(src, lang='Fr_Fr'):
    import kfc_lecture
    loca = json.load(open(glob.glob(src + '/loca/**/*.json', recursive=True)[0], encoding='utf-8'))
    h = next(l for l in loca['languages'] if l['language'] == lang)['data']['hash']
    blob = kfc_lecture.KFC().read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    texts = loca_table(blob)
    he = next(l for l in loca['languages'] if l['language'] == 'En_Us')['data']['hash']
    texts_en = loca_table(kfc_lecture.KFC().read_content(he['size'], he['hash0'], he['hash1'], he['hash2']))

    def text(guid_str, table=None):
        if not guid_str:
            return None
        return (table or texts).get(fnv1a(uuid.UUID(guid_str).bytes_le))
    items, templates, infos, mats = {}, {}, {}, {}
    for f in glob.glob(src + '/items/**/*.json', recursive=True):
        d = json.load(open(f, encoding='utf-8'))
        name = text(d.get('name'))
        if not name:
            continue
        iid = d.get('itemId', {}).get('value')
        if iid is not None:
            items[str(iid)] = name
        raw = json.dumps(d)
        vm = re.search(r'"placeVoxelMaterial": "([0-9a-f-]{36})"', raw)
        if vm:      # bloc de matériau : GUID tel que stocké dans la table des matériaux des bases (bytes_le)
            key = uuid.UUID(vm.group(1)).bytes_le.hex()
            bv = re.search(r'"isBuildingVoxel": (true|false)', raw)
            if key not in mats or len(name) < len(mats[key]['nom']):
                mats[key] = {'nom': name, 'en': text(d.get('name'), texts_en),
                             'construction': bool(bv and bv.group(1) == 'true')}
        i = raw.find('"placedEntity": "')
        if i >= 0:
            g = raw[i + 17:i + 53]
            try:
                key = uuid.UUID(g).bytes_le.hex()
            except ValueError:
                continue
            templates[key] = name
            info = {'nom': name, 'cat': d.get('category'), 'en': text(d.get('name'), texts_en)}
            if iid is not None:     # appariement EXACT modèle <-> itemId (même fiche ItemInfo) : noms ambigus
                info.setdefault('ids', []).append(iid)
                if key in infos:    # plusieurs fiches pour le même modèle : on cumule leurs itemIds
                    info['ids'] = sorted(set(infos[key].get('ids', []) + info['ids']))
            mn = re.search(r'"placementAABBmin": \{"x": ([-\d.e]+), "y": ([-\d.e]+), "z": ([-\d.e]+)\}', raw)
            mx = re.search(r'"placementAABBmax": \{"x": ([-\d.e]+), "y": ([-\d.e]+), "z": ([-\d.e]+)\}', raw)
            if mn and mx:
                info['min'] = [round(float(v), 3) for v in mn.groups()]
                info['max'] = [round(float(v), 3) for v in mx.groups()]
            infos[key] = info
    return {'langue': lang, 'objets': items, 'modeles': templates, 'modeles_info': infos, 'materiaux': mats}


_cache = None


def load():
    """{'objets': {id: nom}, 'modeles': {guid hex: nom}} ou base vide si absente"""
    global _cache
    if _cache is None:
        try:
            _cache = json.load(open(OUT, encoding='utf-8'))
        except Exception:
            _cache = {'objets': {}, 'modeles': {}}
    return _cache


def item_name(item_id):
    return load()['objets'].get(str(item_id))


def template_name(guid_hex):
    return load()['modeles'].get(guid_hex)




def icon_path(guid_hex):
    """chemin du PNG de l'icône d'un modèle posé : icône d'origine du jeu (icones_jeu.py, 30/11 : plus de wiki)
    ou None"""
    try:
        import icones_jeu
        return icones_jeu.chemin_modele(guid_hex)
    except Exception:
        return None


def materials():
    """{guid hex (table des bases): {'nom', 'en', 'construction'}}"""
    return load().get('materiaux', {})


def template_info(guid_hex):
    """{'nom', 'cat', 'min', 'max'} (boîte d'encombrement en m, repère de l'objet) ou None"""
    return load().get('modeles_info', {}).get(guid_hex)


if __name__ == '__main__':
    db = build(sys.argv[1])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(db, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
    print(f'{len(db["objets"])} objets nommés, {len(db["modeles"])} modèles posables -> {OUT}')
