"""Lien modèle d'entité posable (GUID de la sauvegarde) -> vrais modèles 3D (RenderModel).

Chaîne : ItemInfo.placedEntity = GUID d'un ecs::TemplateResource (kfc/templates) ; ses composants
`keen::ecs::ModelResource` donnent `model` = GUID d'un keen::RenderModel (kfc/rendermodels, même GUID).
Sortie : tools/data/modeles3d.json  { clé bytes_le hex (comme objets_jeu.json 'modeles') : [debugName, ...] }.

Reconstruire (après une mise à jour du jeu, voir NOTES_DEUX_MODS.md 2026-11-19) :
  kfc/bin/kfc-parser.exe unpack -g "<jeu>" -o kfc/templates -f "tkeen::ecs::TemplateResource"
  kfc/bin/kfc-parser.exe unpack -g "<jeu>" -o kfc/rendermodels -f "tkeen::RenderModel"
  py tools/lien_modeles3d.py
"""
import glob
import json
import os
import re
import uuid

ICI = os.path.dirname(os.path.abspath(__file__))
KFC = os.path.join(ICI, '..', 'kfc')


def main():
    noms = {}
    for f in glob.glob(os.path.join(KFC, 'rendermodels', 'RenderModel', '*.json')):
        with open(f, encoding='utf-8') as fh:
            m = re.search(r'"debugName": "([^"]*)"', fh.read(400))
        noms[os.path.basename(f)[:36]] = m.group(1) if m else '?'
    with open(os.path.join(ICI, 'data', 'objets_jeu.json'), encoding='utf-8') as fh:
        modeles = json.load(fh)['modeles']
    rx = re.compile(r'"\$type": "keen::ecs::ModelResource",\s*"\$value": \{\s*"model": "([0-9a-f-]{36})"')
    sortie, manquants = {}, []
    for f in glob.glob(os.path.join(KFC, 'templates', 'TemplateResource', '*.json')):
        g = os.path.basename(f)[:36]
        key = uuid.UUID(g).bytes_le.hex()
        if key not in modeles:
            continue
        with open(f, encoding='utf-8') as fh:
            refs = rx.findall(fh.read())
        L = [noms[r] for r in dict.fromkeys(refs) if r in noms]
        if L:
            sortie[key] = L
        else:
            manquants.append(modeles[key])
    with open(os.path.join(ICI, 'data', 'modeles3d.json'), 'w', encoding='utf-8') as fh:
        json.dump(sortie, fh, ensure_ascii=False, indent=0, sort_keys=True)
    print(len(sortie), '/', len(modeles), 'modèles posables reliés ;', len(manquants), 'sans ModelResource')
    print('exemples sans modèle :', manquants[:15])


if __name__ == '__main__':
    main()
