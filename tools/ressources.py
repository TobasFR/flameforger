"""Ressources nécessaires pour construire un plan (blocs + objets), d'après les VRAIES recettes du jeu.
py tools/ressources.py <plan.ecplan>        (sinon : appelé par le compagnon, bouton « Ressources… »)

Sources (lecture seule, extraites avec kfc-parser dans kfc/recettes/) :
  RecipeRegistryResource  : 2 542 recettes {atelier (workshopId), entrées (objet ou catégorie « au choix », nombre),
                            sorties (objet, nombre)} ; itemId = ItemInfo.itemId (noms : tools/data/objets_jeu.json)
  WorkshopRegistryResource: atelier / PNJ -> nom (clé de la table de langue du jeu)
Le résultat est mis en cache dans tools/data/recettes.json (reconstruit si absent).
Blocs : ESTIMATION 1 bloc par cube de 0,5 m du plan (y compris les voxels des pans de toit)."""
import collections
import glob
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CACHE = os.path.join(HERE, 'data', 'recettes.json')


def construire_cache():
    sys.path.insert(0, HERE)
    import kfc_lecture
    import noms_jeu
    reg = json.load(open(glob.glob(os.path.join(ROOT, 'kfc', 'recettes', 'RecipeRegistryResource', '*.json'))[0],
                         encoding='utf-8'))
    wsr = json.load(open(glob.glob(os.path.join(ROOT, 'kfc', 'recettes', 'WorkshopRegistryResource', '*.json'))[0],
                         encoding='utf-8'))
    loca = json.load(open(glob.glob(os.path.join(ROOT, 'kfc', 'loca', '**', '*.json'), recursive=True)[0],
                          encoding='utf-8'))
    h = next(lg for lg in loca['languages'] if lg['language'] == 'Fr_Fr')['data']['hash']
    textes = noms_jeu.loca_table(kfc_lecture.KFC().read_content(h['size'], h['hash0'], h['hash1'], h['hash2']))
    ateliers = {str(w['workshopId']['value']): textes.get(w['name']['value'], '') for w in wsr['workshops']}
    categories = {str(c['inputCategoryId']['value']): [str(i['itemId']['value']) for i in c['items']]
                  for c in reg['inputCategories']}
    recettes = collections.defaultdict(list)
    for r in reg['recipes']:
        entrees = []
        for e in r['input']:
            st, cat = e.get('itemStack') or {}, e.get('inputItemCategory') or {}
            if st.get('count'):
                entrees.append([str(st['item']['value']), st['count']])
            elif cat.get('count'):
                entrees.append(['cat:' + str(cat['category']['value']), cat['count']])
        for o in r['output']:
            recettes[str(o['item']['value'])].append({'atelier': str(r['workshopId']['value']), 'sortie': o['count'],
                                                      'entrees': entrees})
    data = {'ateliers': ateliers, 'categories': categories, 'recettes': recettes}
    json.dump(data, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False)
    return data


_D = None


def donnees():
    global _D
    if _D is None:
        _D = json.load(open(CACHE, encoding='utf-8')) if os.path.exists(CACHE) else construire_cache()
        db = json.load(open(os.path.join(HERE, 'data', 'objets_jeu.json'), encoding='utf-8'))
        _D['noms'] = db['objets']
        _D['infos'] = db['modeles_info']
        _D['mat'] = db['materiaux']
    return _D


def nom(iid):
    d = donnees()
    if iid.startswith('cat:'):
        items = d['categories'].get(iid[4:], [])
        return 'au choix : ' + ' / '.join(d['noms'].get(i, '?') for i in items[:4]) + (' / …' if len(items) > 4 else '')
    return d['noms'].get(iid, f'objet {iid}')


_POP = None


def recette(iid):
    """recette retenue pour un itemId, ou None : d'abord celles d'un atelier connu (les recettes « ? » sont des
    accidents, ex. nourriture brûlée -> goudron), puis le moins d'ingrédients, puis les ingrédients les plus courants"""
    global _POP
    d = donnees()
    if _POP is None:
        _POP = collections.Counter(e for rs in d['recettes'].values() for r in rs for e, _q in r['entrees'])
    rs = d['recettes'].get(str(iid))
    if not rs:
        return None
    return min(rs, key=lambda r: (not d['ateliers'].get(r['atelier']) and r['atelier'] != '0', len(r['entrees']),
                                  -sum(_POP[e] for e, _q in r['entrees'])))


def sans_choix(iid):
    """catégorie « au choix » -> son 1er objet (ex. n'importe quelle bûche -> Bûches)"""
    if iid.startswith('cat:'):
        items = donnees()['categories'].get(iid[4:], [])
        return items[0] if items else iid
    return iid


def atelier(r):
    n = donnees()['ateliers'].get(r['atelier'], '') if r else ''
    return n or ('fabrication manuelle' if r and r['atelier'] == '0' else '?')


def items_blocs():
    """guid de matériau -> itemId de son bloc (fiches ItemInfo : placeVoxelMaterial)"""
    sys.path.insert(0, HERE)
    import batir
    batir.item_bloc('Bloc de bois brut')            # remplit le cache de batir
    return {g: str(i) for g, i in batir._ITEMS_BLOCS.items()}


def besoins(pl):
    """-> (blocs, objets, terrain, total) ; blocs / objets : [(nom, nombre, recette, nb de fabrications)],
    terrain : [(nom, cubes)] (matériaux du sol : pas de recette), total : {ingrédient: quantité}"""
    sys.path.insert(0, HERE)
    import plans
    d = donnees()
    ib = items_blocs()
    blocs, terrain, total = [], [], collections.Counter()
    for idx, n in sorted(plans.material_counts(pl).items(), key=lambda kv: -kv[1]):
        g = pl['materials'][str(idx)]
        mnom = d['mat'].get(g, {}).get('nom', g)
        iid = ib.get(g)
        r = recette(iid) if iid else None
        if r is None:
            terrain.append((mnom, n))
            continue
        k = math.ceil(n / max(1, r['sortie']))
        blocs.append((mnom, n, r, k))
        for e, q in r['entrees']:
            total[e] += q * k
    par = collections.Counter()
    for e in pl['entities']:
        ids = d['infos'].get(e['template'], {}).get('ids') or []
        par[str(ids[0]) if ids else 'modele:' + e['template']] += 1
    objets = []
    for iid, n in sorted(par.items(), key=lambda kv: -kv[1]):
        r = recette(iid) if not iid.startswith('modele:') else None
        nm = d['noms'].get(iid) if not iid.startswith('modele:') else d['infos'].get(iid[7:], {}).get('nom', '?')
        k = math.ceil(n / max(1, r['sortie'])) if r else 0
        objets.append((nm or f'objet {iid}', n, r, k))
        if r:
            for e, q in r['entrees']:
                total[e] += q * k
    return blocs, objets, terrain, total


def matieres_premieres(total, dispo=None):
    """décompose récursivement les ingrédients fabriqués jusqu'aux matières premières (sans recette, ou recette
    qui reboucle). Fabrications arrondies au lot supérieur. -> ({matière: quantité}, {fabriqué: quantité})
    `dispo` (Counter nom: qté, CONSOMMÉ) : un ingrédient fabriqué déjà en coffre n'est pas décomposé"""
    besoin = collections.Counter()
    for e, q in total.items():
        besoin[sans_choix(e)] += q
    fabrique = collections.Counter()

    def chaine(iid, vus=()):                       # profondeur max d'un ingrédient (ordre de décomposition)
        r = recette(iid) if not iid.startswith('cat:') else None
        if not r or not r['entrees'] or iid in vus or len(vus) > 8:
            return 0
        return 1 + max(chaine(e, vus + (iid,)) for e, _q in r['entrees'])

    def brut(iid, vus=()):
        r = recette(iid) if not iid.startswith('cat:') else None
        if not r or not r['entrees']:
            return True
        return any(e == iid or e in vus for e, _q in r['entrees']) or len(vus) > 8

    for _ in range(50):
        a_faire = [i for i, q in besoin.items() if q > 0 and not brut(i)]
        if not a_faire:
            break
        # le plus « haut » d'abord : toute sa demande est connue avant de le décomposer
        iid = max(a_faire, key=lambda i: chaine(i))
        r = recette(iid)
        q = besoin.pop(iid)
        if dispo is not None:
            q -= prendre(iid, nom(iid), dispo, q)
            if q <= 0:
                continue
        k = math.ceil(q / max(1, r['sortie']))
        fabrique[iid] += q
        for e, qq in r['entrees']:
            besoin[sans_choix(e)] += qq * k
    return {i: q for i, q in besoin.items() if q > 0}, fabrique


def stock_par_zone(chemin):
    """objets des coffres du monde -> {zone de base (ou None): Counter(nom: quantité)} (lecture seule)"""
    sys.path.insert(0, HERE)
    import carte_base
    import inventaire
    zs = carte_base.zones(chemin)
    out = collections.defaultdict(collections.Counter)
    for c in inventaire.coffres(chemin):
        z = carte_base.zone_de(zs, c['pos'])
        for n, q in c['objets']:
            out[z][n] += q
    return dict(out)


def _equivalents(iid, nom_):
    """noms acceptés pour une ligne ; une ressource « au choix » (ex. Bûches = n'importe quel bois) compte aussi
    les autres objets de sa catégorie"""
    d = donnees()
    noms = [nom_]
    if iid:
        noms.append(d['noms'].get(iid, nom_))
        for items in d['categories'].values():
            if items and items[0] == iid:
                noms += [d['noms'].get(i, '') for i in items]
    return [n for n in dict.fromkeys(noms) if n]


def en_stock(iid, nom_, compte):
    """quantité dispo dans `compte` (Counter nom: qté) pour une ligne de besoin"""
    return sum(compte.get(n, 0) for n in _equivalents(iid, nom_))


def prendre(iid, nom_, dispo, q):
    """retire jusqu'à q de `dispo` (le vrai objet d'abord, puis ses équivalents) ; -> quantité prise"""
    pris = 0
    for n in _equivalents(iid, nom_):
        k = min(dispo.get(n, 0), q - pris)
        if k > 0:
            dispo[n] -= k
            pris += k
        if pris >= q:
            break
    return pris


def total_avec_stock(pl, dispo):
    """comme besoins()[3] mais les blocs / objets déjà en coffre ne sont pas à fabriquer (`dispo` CONSOMMÉ)"""
    blocs, objets, _terrain, _total = besoins(pl)
    d = donnees()
    par_nom = {}
    for i, n in d['noms'].items():
        par_nom.setdefault(n, i)
    total = collections.Counter()
    for nm, n, r, _k in blocs + objets:
        if not r:
            continue
        reste = n - prendre(par_nom.get(nm), nm, dispo, n)
        k = math.ceil(reste / max(1, r['sortie'])) if reste > 0 else 0
        for e, q in r['entrees']:
            total[e] += q * k
    return total


def bilan(pl, compte):
    """-> (sections, reste) : matières premières APRÈS déduction des blocs, objets et ingrédients fabriqués déjà
    dans les coffres (`compte` n'est pas modifié) ; reste = stock encore libre, à comparer aux matières premières"""
    dispo = collections.Counter(compte)
    return sections(pl, total_avec_stock(pl, dispo), dispo), dispo





def nom_court(iid):
    """« Bûches (ou autre bois…) » au lieu de la longue liste « au choix : … »"""
    if iid.startswith('cat:'):
        return nom(sans_choix(iid)) + ' (ou équivalent)'
    return nom(iid)


def fabrications(pl, compte=None):
    """liste de fabrication dans l'ordre où les faire (ingrédients d'abord, blocs / objets du plan à la fin) ;
    compte (Counter nom: qté des coffres) : ce qui est déjà en coffre n'est pas à fabriquer.
    -> [{'atelier', 'iid', 'nom', 'k' (fabrications), 'sortie', 'q' (quantité voulue), 'ing': [(nom, qté)]}]"""
    blocs, objets, _terrain, _total = besoins(pl)
    d = donnees()
    par_nom = {}
    for i, n in d['noms'].items():
        par_nom.setdefault(n, i)
    dispo = collections.Counter(compte) if compte is not None else None
    fin, total = [], collections.Counter()
    for nm, n, r, _k in blocs + objets:
        if not r:
            continue
        reste = n - (prendre(par_nom.get(nm), nm, dispo, n) if dispo is not None else 0)
        k = math.ceil(reste / max(1, r['sortie'])) if reste > 0 else 0
        if k:
            fin.append({'atelier': atelier(r), 'iid': par_nom.get(nm), 'nom': nm, 'k': k, 'sortie': r['sortie'],
                        'q': reste, 'ing': [(nom_court(e), q * k) for e, q in r['entrees']],
                        'ingr': [(e, nom_court(e), q * k) for e, q in r['entrees']]})
        for e, q in r['entrees']:
            total[e] += q * k
    _brutes, fab = matieres_premieres(total, dispo)

    def prof(iid, vus=()):                             # profondeur : 0 = fait de matières premières seulement
        r = recette(iid) if not iid.startswith('cat:') else None
        if not r or not r['entrees'] or iid in vus or len(vus) > 8:
            return -1
        return 1 + max(prof(sans_choix(e), vus + (iid,)) for e, _q in r['entrees'])
    inter = []
    for iid, q in fab.items():
        r = recette(iid)
        k = math.ceil(q / max(1, r['sortie']))
        inter.append((prof(iid), {'atelier': atelier(r), 'iid': iid, 'nom': nom(iid), 'k': k, 'sortie': r['sortie'],
                                  'q': q, 'ing': [(nom_court(e), qq * k) for e, qq in r['entrees']],
                                  'ingr': [(e, nom_court(e), qq * k) for e, qq in r['entrees']]}))
    inter.sort(key=lambda t: (t[0], t[1]['atelier'], t[1]['nom']))
    return [x for _p, x in inter] + fin


def premieres_restantes(pl, compte=None):
    """25/11 (le joueur, liste en jeu, vue « Matières premières ») : matières premières encore à réunir, une fois déduit
    ce qui est déjà en coffre (blocs, objets et ingrédients fabriqués compris, comme bilan(), puis les matières
    elles-mêmes) ; compte None = sans les coffres (tout). -> [(iid ou None, nom, quantité qui manque)], lignes
    complètes retirées, plus grosses quantités d'abord"""
    if compte is None:
        secs, reste = sections(pl), None
    else:
        secs, reste = bilan(pl, compte)
    par_nom = {}                                       # même nom 2 fois (ex. terre : terrain + ingrédient) -> 1 ligne
    for titre, _aide, lignes in secs:
        if not titre.startswith('Matières'):
            continue
        for iid, nm, q, _det in lignes:
            a = prendre(iid, nm, reste, q) if reste is not None else 0   # stock CONSOMMÉ : jamais compté 2 fois
            if q - a > 0:
                i0, q0 = par_nom.get(nm, (None, 0))
                par_nom[nm] = (i0 or iid, q0 + q - a)
    return sorted(((i, nm, q) for nm, (i, q) in par_nom.items()), key=lambda t: -t[2])


def a_retirer(pl, compte):
    """ce qu'il faut prendre dans les coffres pour construire le plan : d'abord les blocs, objets et ingrédients
    déjà fabriqués, puis l'équivalent en matières premières -> (Counter nom: qté à retirer, {nom: manque})"""
    dispo = collections.Counter(compte)
    total = total_avec_stock(pl, dispo)
    brutes, _fab = matieres_premieres(total, dispo)
    manque = {}
    for e, q in brutes.items():
        k = q - prendre(e, nom(e), dispo, q)
        if k > 0:
            manque[nom(e)] = k
    for mnom, n in besoins(pl)[2]:                     # terrain (sable, terre…) : pris tel quel s'il est en coffre
        k = n - prendre(None, mnom, dispo, n)
        if k > 0:
            manque[mnom] = k
    pris = collections.Counter({n: q - dispo.get(n, 0) for n, q in compte.items() if q - dispo.get(n, 0) > 0})
    return pris, manque


# octets en plus d'un objet de coffre selon ses drapeaux (vérifié sur world0 : 25 / 25 coffres lus pile jusqu'au bout)
DONNEES_OBJET = {0x01: 1, 0x02: 8, 0x04: 8, 0x10: 2}


def retirer_des_coffres(data, retrait, zone=None, avant=None):
    """retire `retrait` (Counter nom: qté) des coffres de `data` (sauvegarde entière, octets) ; zone = base choisie
    (None = toutes). Seuls les objets simples (drapeaux 0, 8 octets, position sûre) sont modifiés ; `avant` =
    sauvegarde d'avant le collage : seuls les coffres qui y existaient déjà sont touchés (pas ceux du plan collé).
    -> (nouveau bloc entity_chunk00, Counter nom: qté retirée) ; lève RuntimeError s'il en manque (rien d'écrit)"""
    import struct
    sys.path.insert(0, HERE)
    import carte_base
    import entites
    import noms_jeu
    head, raw = entites.unpack_block(entites.section_block(data))
    ec = entites.EntityChunk(raw)
    if ec.serialize() != raw:
        raise RuntimeError('relecture des objets non identique : coffres non modifiés par sécurité')
    anciens = None
    if avant is not None:
        ea = entites.EntityChunk(entites.unpack_block(entites.section_block(avant))[1])
        anciens = collections.Counter((bytes(g['cell']), bytes(r)) for sec in ea.sections
                                      if sec['hash'] == entites.CHEST_SECTION for g in sec['groups'] for r in g['records'])
    zs = None
    if zone is not None:
        from ksd_write import zones_exact
        zs = [(z.name, tuple(z.mn), tuple(z.mx)) for z in zones_exact(data)]
    reste = collections.Counter({n: q for n, q in retrait.items() if q > 0})
    fait = collections.Counter()
    for sec in ec.sections:
        if sec['hash'] != entites.CHEST_SECTION:
            continue
        for g in sec['groups']:
            if g['special']:
                continue
            for i, r in enumerate(g['records']):
                if not +reste:
                    break
                cle = (bytes(g['cell']), bytes(r))
                if anciens is not None:
                    if anciens[cle] <= 0:
                        continue
                    anciens[cle] -= 1
                rest = bytearray(r[15:])
                if len(rest) < 7:
                    continue
                off = 5 + (8 if rest[0] & 0x08 else 0)
                if rest[off] not in (3, 4):
                    continue
                if zone is not None:
                    w = entites.to_world(g['cell'], entites.get_local(r))
                    if carte_base.zone_de(zs, w) != zone:
                        continue
                n, p, modif = rest[off + 1], off + 2, False
                for _k in range(n):
                    if p + 8 > len(rest):
                        break
                    iid, q, fl = struct.unpack_from('<IHB', rest, p + 1)
                    nm = noms_jeu.item_name(iid)
                    if nm is None or fl & ~0x17:          # drapeau inconnu : longueur inconnue, on s'arrête là
                        break
                    if fl:                                # équipement… : on le saute (jamais modifié)
                        p += 8 + sum(v for bit, v in DONNEES_OBJET.items() if fl & bit)
                        continue
                    k = min(q, reste.get(nm, 0))
                    if k:
                        reste[nm] -= k
                        fait[nm] += k
                        modif = True
                        if k == q:                        # emplacement vidé : on retire ses 8 octets
                            del rest[p:p + 8]
                            rest[off + 1] -= 1
                            continue
                        struct.pack_into('<H', rest, p + 5, q - k)
                    p += 8
                if modif:
                    g['records'][i] = bytes(r[:15]) + bytes(rest)
    manque = {n: q for n, q in reste.items() if q > 0}
    if manque:
        raise RuntimeError('pas assez dans les coffres (ou rangé avec un équipement) : ' +
                           ', '.join(f'{q} {n}' for n, q in manque.items()))
    new_raw = ec.serialize()
    entites.EntityChunk(new_raw)                       # contrôle : la section se relit
    return entites.pack_block(head, new_raw), fait


def texte(pl):
    blocs, objets, terrain, total = besoins(pl)
    L = [f'Ressources pour « {pl["name"]} »', '']
    brutes, _fab = matieres_premieres(total)
    L.append('RÉCAP DES MATIÈRES PREMIÈRES (tout décomposé jusqu\'aux ressources à récolter ; « Bûches » = '
             'n\'importe quel bois, « Sable » / « Terre » = n\'importe lequel) :')
    for e, q in sorted(brutes.items(), key=lambda kv: -kv[1]):
        L.append(f'  {q:6d} × {nom(e)}')
    if terrain:
        L += [f'  {n:6d} × {mnom}  (terrain, à ramasser)' for mnom, n in terrain]
    L.append('')
    L.append('TOTAL DES INGRÉDIENTS (toutes les fabrications) :')
    for e, q in sorted(total.items(), key=lambda kv: -kv[1]):
        L.append(f'  {q:6d} × {nom(e)}')
    sous = []
    for e, q in sorted(total.items(), key=lambda kv: -kv[1]):
        r = recette(e) if not e.startswith('cat:') else None
        if r and r['entrees']:
            k = math.ceil(q / max(1, r['sortie']))
            ing = ', '.join(f'{qq * k} {nom(ee)}' for ee, qq in r['entrees'])
            sous.append(f'  {q:6d} × {nom(e)}  ->  {k} fabrication(s) de {r["sortie"]} [{atelier(r)}] : {ing}')
    if sous:
        L += ['', 'INGRÉDIENTS À FABRIQUER (1 niveau, quantités totales) :'] + sous
    L += ['', 'BLOCS (estimation : 1 bloc par cube de 0,5 m — à vérifier avec le compteur du jeu) :']
    for mnom, n, r, k in blocs:
        ing = ', '.join(f'{q} {nom(e)}' for e, q in r['entrees'])
        L.append(f'  {n:6d} × {mnom}  ->  {k} fabrication(s) de {r["sortie"]} [{atelier(r)}] : {ing}')
    if terrain:
        L += ['', 'MATÉRIAUX DE TERRAIN (à ramasser, pas de recette) :']
        L += [f'  {n:6d} × {mnom}' for mnom, n in terrain]
    L += ['', 'OBJETS :']
    for nm, n, r, k in objets:
        if r:
            ing = ', '.join(f'{q} {nom(e)}' for e, q in r['entrees'])
            L.append(f'  {n:4d} × {nm}  [{atelier(r)}] : {ing}' + (f'  (×{k} fabrications)' if k > 1 else ''))
        else:
            L.append(f'  {n:4d} × {nm}  — pas de recette connue (objet de décor non fabricable en jeu)')
    return '\n'.join(L)


def _fusion_terrain(brutes, terrain):
    """25/11 : même matière en ingrédient ET en blocs de terrain (ex. « Terre de Hautes pâtures » : 36 pour
    une recette + 2 069 blocs du plan) -> UNE tuile, quantité totale ; comptée sur le stock de CETTE matière exactement
    (iid None : pas d'équivalents, un bloc de terrain posé est une matière précise)"""
    out, vu = [], {}
    for e, n, q, det in brutes:
        vu[n] = len(out)
        out.append((e, n, q, det))
    for mnom, n in terrain:
        if mnom in vu:
            e, _n, q, _d = out[vu[mnom]]
            out[vu[mnom]] = (None, mnom, q + n, 'dont ' + f'{n:,}'.replace(',', ' ') + ' en terrain, à ramasser')
        else:
            out.append((None, mnom, n, 'terrain, à ramasser'))
    return out


def sections(pl, total_net=None, dispo=None):
    """pour la fenêtre à icônes : [(titre, aide, [(itemId ou None, nom, quantité, détail)])] ;
    total_net / dispo (voir bilan) : matières premières après déduction du stock"""
    blocs, objets, terrain, total = besoins(pl)
    brutes, _fab = matieres_premieres(total if total_net is None else total_net, dispo)
    d = donnees()
    out = [('Matières premières à réunir',
            "tout décomposé jusqu'aux ressources à récolter ; « Bûches » = n'importe quel bois" +
            (" ; déjà déduit : blocs, objets et ingrédients fabriqués présents dans les coffres"
             if total_net is not None else ''),
            _fusion_terrain([(e, nom(e), q, '') for e, q in sorted(brutes.items(), key=lambda kv: -kv[1])],
                            terrain))]
    fab = []
    for e, q in sorted(total.items(), key=lambda kv: -kv[1]):
        r = recette(e) if not e.startswith('cat:') else None
        if r and r['entrees']:
            k = math.ceil(q / max(1, r['sortie']))
            fab.append((e, nom(e), q, f'{k} × {r["sortie"]} · {atelier(r)}'))
    if fab:
        out.append(('Ingrédients à fabriquer', 'quantité totale, nombre de fabrications et atelier', fab))
    par_nom = {}
    for i, n in d['noms'].items():
        par_nom.setdefault(n, i)
    out.append(('Blocs', 'estimation : 1 bloc par cube de 0,5 m — à vérifier avec le compteur du jeu',
                [(par_nom.get(mnom), mnom, n, f'{k} × {r["sortie"]} · {atelier(r)}') for mnom, n, r, k in blocs]))
    out.append(('Objets', 'atelier ou artisan qui les fabrique',
                [(par_nom.get(nm), nm, n, atelier(r) if r else 'pas de recette (décor)') for nm, n, r, _k in objets]))
    return [s for s in out if s[2]]


if __name__ == '__main__':
    sys.path.insert(0, HERE)
    import plans
    print(texte(plans.load(sys.argv[1])))
