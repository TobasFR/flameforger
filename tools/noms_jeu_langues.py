"""Noms du jeu (objets, blocs, matériaux) dans les 15 langues du jeu -> tools/data/langues/<code>_jeu.json
(28/11). Clé = nom français (celui de tools/data/objets_jeu.json, utilisé partout dans l'appli), valeur = nom
officiel du jeu dans la langue. langue.charger() les ajoute à la table de l'interface (sans écraser ses textes).
Lecture seule du jeu (comme noms_jeu.build). Usage : py tools/noms_jeu_langues.py kfc
"""
import glob
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import noms_jeu  # noqa: E402

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'langues')
CODES = {'en': 'En_Us', 'de': 'De_De', 'es': 'Es_Es', 'it': 'It_It', 'pl': 'Pl_Pl', 'pt_br': 'Pt_Br',
         'ru': 'Ru_Ru', 'uk': 'Uk_Ua', 'tr': 'Tr_Tr', 'ja': 'Ja_Jp', 'ko': 'Ko_Kr', 'zh_cn': 'Zh_Cn',
         'zh_tw': 'Zh_Tw', 'th': 'Th_Th'}


def tables(src):
    import kfc_lecture
    loca = json.load(open(glob.glob(src + '/loca/**/*.json', recursive=True)[0], encoding='utf-8'))
    k = kfc_lecture.KFC()
    out = {}
    for l in loca['languages']:
        h = l['data']['hash']
        out[l['language']] = noms_jeu.loca_table(k.read_content(h['size'], h['hash0'], h['hash1'], h['hash2']))
    return out


def main(src, log=print):
    t = tables(src)
    cles = set()
    for f in glob.glob(src + '/items/**/*.json', recursive=True):
        g = json.load(open(f, encoding='utf-8')).get('name')
        if g:
            cles.add(noms_jeu.fnv1a(uuid.UUID(g).bytes_le))
    fr = t['Fr_Fr']
    base = noms_jeu.load()          # seulement les noms que l'appli montre (objets, modèles, matériaux)
    montres = set(base.get('objets', {}).values()) | set(base.get('modeles', {}).values())
    montres |= {m.get('nom') for m in base.get('materiaux', {}).values()}
    for code, jeu in CODES.items():
        d = {}
        for c in cles:
            a, b = fr.get(c), t.get(jeu, {}).get(c)
            if a and b and a != b and a in montres:
                d.setdefault(a, b)           # même nom français pour plusieurs objets : le premier
        res = {'_': f"Noms officiels du jeu ({jeu}) : nom français -> nom traduit. Généré par tools/noms_jeu_langues.py"}
        res.update(sorted(d.items()))
        p = os.path.join(DOSSIER, code + '_jeu.json')
        with open(p + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(res, fh, ensure_ascii=False, indent=0)
        os.replace(p + '.tmp', p)
        log(f'{code} {len(d)} noms')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'kfc')
