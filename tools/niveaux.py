"""Base « niveau du joueur -> ressources / blocs / objets accessibles » (22/11 niveau ~20 :
« ne mets pas des choses que je ne devrais pas avoir à ce niveau »).

Palier d'un objet du jeu :
  1. son nom interne (fiche ItemInfo, debugName « …_T3_… ») : T0..T7 = biome où on le trouve / débloque ;
  2. sinon (et au plus haut) le palier de sa recette : le plus haut palier de ses ingrédients (récursif ;
     ingrédient « au choix » = la moins chère des options).
Paliers -> biomes et niveaux (fourchettes approximatives, sources web du 22/11 : pindrop.gg, primagames) :
  T0 départ, T1 Springlands 1-10, T2 Revelwood 10-18, T3 Nomad Highlands 15-25, T4 Kindlewastes 20-30,
  T5 Albaneve 25-35, T6 Veilwater 35-45, T7 Cinder's Cradle 45-50.
Limite connue : le DÉBLOCAGE d'une recette (amélioration d'artisan, quête) n'est pas lu, seulement ses ingrédients.

py tools/niveaux.py             -> écrit tools/data/niveaux.json + docs/FLAMEFORGER_NIVEAUX_RESSOURCES.md
py tools/niveaux.py <plan>      -> contrôle d'un plan .ecplan au niveau du joueur"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SORTIE = os.path.join(HERE, 'data', 'niveaux.json')
LISIBLE = os.path.join(ROOT, 'docs', 'FLAMEFORGER_NIVEAUX_RESSOURCES.md')



def _niveau_choisi(defaut=20):
    """29/11 (partage du kit IA) : niveau du joueur = FLAMEFORGER_NIVEAU, sinon compagnon/niveau.json
    {"niveau": 20}, sinon 20 (le joueur, 22/11/2026)"""
    try:
        if os.environ.get('FLAMEFORGER_NIVEAU'):
            return int(os.environ['FLAMEFORGER_NIVEAU'])
        f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon', 'niveau.json')
        return int(json.load(open(f, encoding='utf-8'))['niveau'])
    except (OSError, ValueError, KeyError, TypeError):
        return defaut


NIVEAU_JOUEUR = _niveau_choisi()
PALIERS = {  # palier : (biome, niveau mini, niveau maxi)
    0: ('Départ', 1, 1), 1: ('Springlands', 1, 10), 2: ('Revelwood', 10, 18), 3: ('Nomad Highlands', 15, 25),
    4: ('Kindlewastes', 20, 30), 5: ('Albaneve Summits', 25, 35), 6: ('Veilwater Basin', 35, 45),
    7: ("Cinder's Cradle", 45, 50),
}


# animaux de ferme : pas de palier dans leur nom interne -> biome le plus bas où on les apprivoise
# (enshrouded.wiki.gg, pages des 9 animaux lues le 22/11)
ANIMAUX = {
    'Animal_Farming_Goat': 1, 'Animal_Farming_Bunny': 1, 'Animal_Farming_Catdeer': 2, 'Animal_Farming_Turkey': 3,
    'Animal_Farming_SandDigger': 4, 'Animal_Farming_Bird_Desert': 4, 'Animal_Farming_Mountaingoat': 5,
    'Animal_Farming_Yak': 5, 'Animal_Farming_Capybara': 6,
}
ANIMAUX.update({k.replace('Animal_Farming_', 'Animal_Baby_').replace('SandDigger', 'Sanddigger'): v
                for k, v in ANIMAUX.items()})


def statut(palier, niveau=None):
    """'ok' (biome déjà atteint), 'limite' (biome qui commence à ce niveau), 'trop haut', ou '?' (inconnu)"""
    niveau = NIVEAU_JOUEUR if niveau is None else niveau
    if palier is None:
        return '?'
    mini = PALIERS[palier][1]
    if mini <= niveau - 3 or palier <= 1:
        return 'ok'
    return 'limite' if mini <= niveau else 'trop haut'


def palier_max(niveau=None):
    """plus haut palier sans réserve au niveau donné"""
    return max(p for p in PALIERS if statut(p, niveau) == 'ok')


def _fiches():
    """itemId -> debugName (fiches ItemInfo extraites du jeu)"""
    out = {}
    for f in glob.glob(os.path.join(ROOT, 'kfc', 'items', 'ItemInfo', '*.json')):
        t = open(f, encoding='utf-8').read()
        iid = re.search(r'"itemId": \{\s*"value": (\d+)', t) or re.search(r'"itemId": (\d+)', t)
        dn = re.search(r'"debugName": "([^"]*)"', t)
        if iid and dn:
            out[iid.group(1)] = dn.group(1)
    return out


def construire():
    sys.path.insert(0, HERE)
    import ressources
    d = ressources.donnees()
    fiches = _fiches()
    propre = {}
    for iid, dn in fiches.items():
        m = re.search(r'(?:^|_)T(\d)_', dn)          # 22/11 : aussi en tête du nom (T3_Seedling_…)
        propre[iid] = int(m.group(1)) if m else ANIMAUX.get(dn)
    memo = {}

    def palier(iid, pile=()):
        if iid.startswith('cat:'):
            opts = [palier(i, pile) for i in d['categories'].get(iid[4:], [])]
            opts = [o for o in opts if o is not None]
            return min(opts) if opts else None
        if iid in memo:
            return memo[iid]
        if iid in pile:                                  # recette circulaire : on s'arrête là
            return propre.get(iid)
        r = ressources.recette(iid)
        p = propre.get(iid)
        if r:
            ps = [palier(e, pile + (iid,)) for e, _q in r['entrees']]
            ps = [x for x in ps + [p] if x is not None]
            p = max(ps) if ps else None
        memo[iid] = p
        return p

    items = {}
    for iid in set(fiches) | set(d['recettes']):
        p = palier(iid)
        nom = d['noms'].get(iid)
        if not nom:
            continue
        r = ressources.recette(iid)
        items[iid] = {'nom': nom, 'palier': p, 'interne': fiches.get(iid, ''),
                      'atelier': ressources.atelier(r) if r else '', 'fabricable': bool(r)}
    data = {'niveau_joueur': NIVEAU_JOUEUR,
            'paliers': {str(k): {'biome': b, 'niveaux': [a, z]} for k, (b, a, z) in PALIERS.items()},
            'items': items}
    json.dump(data, open(SORTIE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    _lisible(data)
    return data


def _genre(it):
    n = it['interne']
    if n.startswith(('Block_', '_Block_')):
        return 'Blocs de construction'
    if n.startswith('Material_'):
        return 'Ressources et matières'
    if n.startswith(('Prop_', '_Flower', 'Build_', 'Animal_Farm_')):
        return 'Objets de décor et de base'
    if n.startswith('Animal_Farming_'):
        return 'Animaux de ferme (biome où on les apprivoise)'
    return None


def _lisible(data):
    L = [f'# Ressources, blocs et objets par niveau (généré par tools/niveaux.py — ne pas modifier à la main)', '',
         f'Niveau actuel de demande : **{data["niveau_joueur"]}**. ✅ = déjà accessible, ⚠️ = biome qui commence à ce '
         'niveau, ⛔ = trop haut. Palier = biome où l\'objet ou ses ingrédients se trouvent (le déblocage chez les '
         'artisans n\'est pas pris en compte). Seuls les objets fabricables sont listés.', '']
    par = {}
    for it in data['items'].values():
        g = _genre(it)
        if g and (it['fabricable'] or g.startswith('Animaux')) and it['palier'] is not None:
            par.setdefault(it['palier'], {}).setdefault(g, set()).add(it['nom'])
    for p in sorted(par):
        b, a, z = PALIERS[p]
        s = {'ok': '✅', 'limite': '⚠️', 'trop haut': '⛔'}[statut(p, data['niveau_joueur'])]
        L += [f'## {s} T{p} — {b} (niveaux {a}–{z})', '']
        for g in ('Animaux de ferme (biome où on les apprivoise)', 'Blocs de construction', 'Ressources et matières',
                  'Objets de décor et de base'):
            if par[p].get(g):
                L += [f'**{g}** ({len(par[p][g])}) : ' + ', '.join(sorted(par[p][g])), '']
    try:                    # 30/11 : docs/ absent chez un autre joueur -> seulement niveaux.json
        open(LISIBLE, 'w', encoding='utf-8').write('\n'.join(L))
    except OSError:
        pass


_DATA = None


def donnees():
    global _DATA
    if _DATA is None:
        _DATA = json.load(open(SORTIE, encoding='utf-8')) if os.path.exists(SORTIE) else construire()
    return _DATA


def palier_item(iid):
    it = donnees()['items'].get(str(iid))
    return it['palier'] if it else None


def controle(pl, niveau=None):
    """plan -> [(nom, nombre, palier, statut)] pour ses blocs et objets, du plus haut palier au plus bas"""
    sys.path.insert(0, HERE)
    import ressources
    blocs, objets, _terrain, _total = ressources.besoins(pl)
    d = donnees()['items']
    noms = {v['nom']: k for k, v in d.items()}
    out = []
    for nom, n, _r, _k in blocs + objets:
        iid = noms.get(nom)
        p = d[iid]['palier'] if iid else None
        out.append((nom, n, p, statut(p, niveau)))
    return sorted(out, key=lambda x: -(x[2] if x[2] is not None else -1))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        sys.path.insert(0, HERE)
        import plans
        for nom, n, p, s in controle(plans.load(sys.argv[1])):
            print(f'{s:9} T{p if p is not None else "?"}  {n:5} × {nom}')
    else:
        dd = construire()
        from collections import Counter
        print(len(dd['items']), 'objets ;', Counter(v['palier'] for v in dd['items'].values()))
