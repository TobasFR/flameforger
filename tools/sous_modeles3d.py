"""Sous-modèles 3D des objets posables : composant `keen::ecs::SubEntities` des gabarits (ex. pot de fleurs ->
la plante « Deco_Flower_medium_red_01_a » posée 0,38 m au-dessus). Sans eux, les vues 3D ne montraient que le pot.

Chaîne : TemplateResource (objet posable) -> subEntities[].templateRef (+ offset.localOffset / orientationOffset)
-> TemplateResource de la sous-entité -> ModelResource.model -> RenderModel (debugName).
Sortie : tools/data/sous_modeles3d.json { clé bytes_le hex : [[debugName, [x, y, z], [qx, qy, qz, qw]], ...] }.
Reconstruire après une mise à jour du jeu (après lien_modeles3d.py) : py tools/sous_modeles3d.py
"""
import glob
import json
import os
import re
import uuid

ICI = os.path.dirname(os.path.abspath(__file__))
KFC = os.path.join(ICI, '..', 'kfc')
RX_MODELE = re.compile(r'"\$type": "keen::ecs::ModelResource",\s*"\$value": \{\s*"model": "([0-9a-f-]{36})"')


def main():
    noms = {}
    for f in glob.glob(os.path.join(KFC, 'rendermodels', 'RenderModel', '*.json')):
        with open(f, encoding='utf-8') as fh:
            m = re.search(r'"debugName": "([^"]*)"', fh.read(400))
        noms[os.path.basename(f)[:36]] = m.group(1) if m else '?'
    with open(os.path.join(ICI, 'data', 'objets_jeu.json'), encoding='utf-8') as fh:
        modeles = json.load(fh)['modeles']
    gab = {os.path.basename(f)[:36]: f for f in glob.glob(os.path.join(KFC, 'templates', 'TemplateResource', '*.json'))}
    cache = {}

    def modeles_de(g):
        """debugNames des ModelResource du gabarit g"""
        if g not in cache:
            L = []
            if g in gab:
                with open(gab[g], encoding='utf-8') as fh:
                    L = [noms[r] for r in dict.fromkeys(RX_MODELE.findall(fh.read())) if r in noms]
            cache[g] = L
        return cache[g]

    sortie = {}
    for g, f in gab.items():
        key = uuid.UUID(g).bytes_le.hex()
        if key not in modeles:
            continue
        with open(f, encoding='utf-8') as fh:
            d = json.load(fh)
        subs = []
        for comp in d.get('$value', {}).get('components', []) if isinstance(d.get('$value'), dict) else []:
            pass
        # composants : parcours générique (la structure exacte varie) -> tout dict de type SubEntities
        pile = [d]
        while pile:
            o = pile.pop()
            if isinstance(o, dict):
                if o.get('$type') == 'keen::ecs::SubEntities':
                    for se in (o.get('$value') or {}).get('subEntities', []):
                        ref = se.get('templateRef')
                        off = (se.get('offset') or {}).get('localOffset') or {}
                        q = (se.get('offset') or {}).get('orientationOffset') or {}
                        for nom in modeles_de(ref) if ref else []:
                            subs.append([nom, [round(off.get(c, 0.0), 4) for c in 'xyz'],
                                         [round(q.get(c, 0.0 if c != 'w' else 1.0), 5) for c in 'xyzw']])
                    continue
                pile.extend(o.values())
            elif isinstance(o, list):
                pile.extend(o)
        if subs:
            sortie[key] = subs
    with open(os.path.join(ICI, 'data', 'sous_modeles3d.json'), 'w', encoding='utf-8') as fh:
        json.dump(sortie, fh, ensure_ascii=False, indent=0, sort_keys=True)
    print(len(sortie), 'objets posables avec sous-modèles 3D (plantes des pots…)')


if __name__ == '__main__':
    main()
