"""« 🧺 Regrouper les coffres » (25/11, demande), dans « 🔎 Chercher dans les coffres » :

1. CONSEILS (lecture seule de la sauvegarde) : pour une base, les objets éparpillés dans plusieurs coffres (même
   objet en piles dans 2 coffres ou plus), avec pour chacun le coffre où tout rassembler (celui qui en a déjà le
   plus ET a la place : tailles de pile du jeu, nombre de cases du coffre) et ce qu'il faut déplacer d'où.
   Seulement de vrais coffres (jamais mannequin, support d'armes, mangeoire, gamelle…) ; seulement des PILES
   (jamais d'arme / armure / objet unique, ni d'objet avec des données en plus).
2. EN DIRECT par le mod Flameforger (section FFTRA1, flameforger/leger/src/lib.rs « transferer ») : le mod
   retrouve les coffres (type + position : un coffre bougé -> rien changé), calcule tout en mémoire, puis écrit
   tout ou rien (objet manquant, plus de place, jeu occupé -> rien changé). F9 = mouvement inverse.

coffres(chemin) -> coffres du monde (comme inventaire.coffres + 'cases' [(case, itemId, qté, drapeau)], 'capacite',
                   'tpl', 'special' si pas un vrai coffre)
proposer(coffres, texte='') -> [proposition] (voir proposer)
commande(propositions) -> octets .ffp ; envoyer(propositions) -> (ok, texte) ; lancer(root, …) en fond
Ligne de commande : py tools/regrouper.py <monde.ksd> [zone] (conseils seulement)
"""
import glob
import json
import math
import os
import re
import struct
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entites  # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DONNEES = os.path.join(RACINE, 'tools', 'data', 'regrouper.json')     # tailles de pile + cases des coffres
MAGIC_TRA = b'FFTRA1\0\0'
NOM_COMMANDE = 'regrouper-coffres'
EXCLUS = ('autel', 'etabli', 'reserve', 'mannequin', 'support', 'mangeoire', 'gamelle')
_D = None
_cache = {}


def _simple(s):
    import unicodedata
    s = unicodedata.normalize('NFD', (s or '').replace('\xa0', ' ').lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')


def construire_donnees():
    """tailles de pile (ItemInfo.maxStackSize) et nombre de cases des coffres (genericSlotCount de leur modèle),
    lues dans les fichiers du jeu extraits (kfc/) -> tools/data/regrouper.json"""
    import uuid
    piles = {}
    for f in glob.glob(os.path.join(RACINE, 'kfc', 'items', 'ItemInfo', '*.json')):
        try:
            d = json.load(open(f, encoding='utf-8'))
            piles[str(d['itemId']['value'])] = int(d.get('maxStackSize') or 1)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    cases = {}
    import noms_jeu
    for tpl, nom in noms_jeu.load()['modeles'].items():
        if 'coffre' not in _simple(nom):
            continue
        try:
            u = str(uuid.UUID(bytes_le=bytes.fromhex(tpl)))
        except ValueError:
            continue
        for f in glob.glob(os.path.join(RACINE, 'kfc', 'templates', 'TemplateResource', u + '*.json')):
            m = re.search(r'"genericSlotCount": (\d+)', open(f, encoding='utf-8').read())
            if m:
                cases[tpl] = int(m.group(1))
    d = {'piles': piles, 'cases': cases}
    os.makedirs(os.path.dirname(DONNEES), exist_ok=True)
    with open(DONNEES + '.tmp', 'w', encoding='utf-8') as fh:
        json.dump(d, fh)
    os.replace(DONNEES + '.tmp', DONNEES)
    return d


def donnees():
    global _D
    if _D is None:
        try:
            _D = json.load(open(DONNEES, encoding='utf-8'))
        except (OSError, ValueError):
            _D = construire_donnees()
    return _D


def pile_max(iid):
    """taille de pile du jeu (1 = objet non empilable, None = inconnu)"""
    return donnees()['piles'].get(str(iid))


def est_coffre(nom_type):
    """vrai coffre de rangement (pas un autel, un établi, une réserve liée, un mannequin, un support…)"""
    s = _simple(nom_type)
    return 'coffre' in s and not any(x in s for x in EXCLUS)


def _cases(rest, off, n):
    """[(case, itemId, quantité, drapeau, sur)] d'un inventaire « 03/04 n » de la sauvegarde. Une entrée = case (1 o),
    itemId (4), quantité (2), drapeau (1) ; drapeau non nul = données en plus (arme, armure…) : on se recale sur
    l'entrée suivante comme vue3d._inventory ; sur = False si l'entrée n'a pas été lue proprement (jamais déplacée)."""
    import noms_jeu
    out, p, slot = [], off + 2, -1
    while len(out) < n and p + 8 <= len(rest):
        s_, iid = rest[p], struct.unpack_from('<I', rest, p + 1)[0]
        q, fl = struct.unpack_from('<H', rest, p + 5)[0], rest[p + 7]
        if noms_jeu.item_name(iid) is None or s_ <= slot:
            nq = next((k for k in range(p + 1, min(len(rest) - 7, p + 64))
                       if slot < rest[k] <= slot + 8 and noms_jeu.item_name(struct.unpack_from('<I', rest, k + 1)[0])),
                      None)
            if nq is None:
                break
            if out:                                   # l'entrée d'avant avait des octets en plus : pas sûre
                out[-1] = out[-1][:4] + (False,)
            p = nq
            continue
        out.append((s_, iid, q, fl, fl == 0))
        slot = s_
        p += 8
    return out


def coffres(chemin):
    """coffres du monde (lecture seule) ; gardé en mémoire tant que le fichier ne change pas"""
    import noms_jeu
    import vue3d
    st = os.stat(chemin)
    cle = (chemin, st.st_mtime_ns, st.st_size)
    if cle in _cache:
        return _cache[cle]
    d = open(chemin, 'rb').read()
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
                if len(rest) < off + 2 or rest[off] not in (3, 4):
                    continue
                sid = struct.unpack_from('<Q', rest, 5)[0] if rest[0] & 0x08 else None
                tpl = ec.templates[entites.template_index(r)].hex()
                item = struct.unpack_from('<I', rest, 1)[0]
                typ = noms_jeu.template_name(tpl) or noms_jeu.item_name(item) or 'Coffre'
                w = entites.to_world(g['cell'], entites.get_local(r))
                cs = _cases(rest, off, rest[off + 1])
                cap = donnees()['cases'].get(tpl)
                if cap is not None:
                    cap = max(cap, max((c[0] + 1 for c in cs), default=0))
                out.append({'nom': noms.get(sid) if sid is not None else None, 'type': typ,
                            'pos': (round(w[0], 1), round(w[1], 1), round(w[2], 1)), 'n': rest[off + 1],
                            'objets': vue3d._inventory(rest, off, rest[off + 1]), 'item': item, 'pos_m': tuple(w),
                            'tpl': tpl, 'cases': cs, 'capacite': cap,
                            'special': not est_coffre(typ) or cap is None})
    _cache.clear()
    _cache[cle] = out
    return out


def cle_coffre(c):
    """identité d'un coffre (type + position) : la même dans inventaire.coffres et ici"""
    return c['item'], tuple(round(v, 3) for v in c['pos_m'])


def proposer(liste, texte='', choix=None):
    """objets éparpillés dans plusieurs coffres de `liste` (UNE base) -> [proposition], les regroupables d'abord :
    {'iid', 'nom', 'pile', 'total', 'detenteurs': [(coffre, qté)], 'cible': coffre ou None,
     'sources': [(coffre, qté à prendre)], 'qte_cible' (déjà dans la cible), 'a_deplacer', 'cases_neuves',
     'raison' (None si regroupable), 'conseille' (coffre conseillé ou None), 'choisi' (cible = choix),
     'options': [{'coffre', 'qte', 'neuves', 'libres', 'ok', 'detient', 'conseille'}]}.
    25/11 : choix = {itemId: cle_coffre} = coffre de destination choisi (sinon le conseillé : celui qui
    en a le plus ET a la place) ; un coffre choisi sans assez de place -> cible None + raison (jamais envoyé).
    options = coffres qui en ont (même pleins : grisés) puis autres vrais coffres de la base qui ont la place.
    Calcul fait DANS L'ORDRE de la liste avec les cases libres consommées par les objets précédents (les cases que
    vident les sources ne sont PAS comptées) : chaque proposition marche seule ET « tout regrouper » aussi."""
    import noms_jeu
    t = _simple(texte).strip()
    ok_coffres = [c for c in liste if not c['special']]
    par_objet = {}
    for c in ok_coffres:
        for _s, iid, q, _fl, sur in c['cases']:
            if not sur or q <= 0:
                continue
            m = pile_max(iid)
            if not m or m <= 1:
                continue
            par_objet.setdefault(iid, {}).setdefault(id(c), [c, 0])[1] += q
    libres = {id(c): c['capacite'] - len(c['cases']) for c in ok_coffres}
    candidats = []
    for iid, d in par_objet.items():
        if len(d) < 2:
            continue
        nom = noms_jeu.item_name(iid) or f'objet {iid}'
        if t and t not in _simple(nom):
            continue
        dets = sorted((tuple(v) for v in d.values()), key=lambda cq: (-cq[1], cle_coffre(cq[0])))
        candidats.append((iid, nom, dets))
    candidats.sort(key=lambda x: (-len(x[2]), -sum(q for _c, q in x[2]), x[1].lower()))
    from inventaire import libelle
    choix = choix or {}
    props = []
    for iid, nom, dets in candidats:
        m = pile_max(iid)
        total = sum(q for _c, q in dets)
        p = {'iid': iid, 'nom': nom, 'pile': m, 'total': total, 'detenteurs': dets, 'cible': None, 'sources': [],
             'a_deplacer': 0, 'cases_neuves': 0, 'raison': None, 'qte_cible': 0, 'options': [], 'conseille': None,
             'choisi': False}

        def option(c, q, detient):
            """25/11 : ce que coûterait de tout rassembler dans `c` (q = déjà dedans)"""
            piles_c = [qq for _s, i2, qq, _f, sur in c['cases'] if i2 == iid and sur]
            complement = sum(max(0, m - qq) for qq in piles_c)
            neuves = max(0, math.ceil((total - q - complement) / m))
            return {'coffre': c, 'qte': q, 'neuves': neuves, 'libres': libres[id(c)],
                    'ok': neuves <= libres[id(c)], 'detient': detient, 'conseille': False}
        opts = [option(c, q, True) for c, q in dets]       # coffres qui en ont, celui qui en a le plus d'abord
        dans = {id(c) for c, _q in dets}
        autres = [option(c, 0, False) for c in ok_coffres if id(c) not in dans]
        cle_ch = choix.get(iid)
        # autres coffres de la base : seulement ceux qui ont la place (+ celui choisi, même plein)
        opts += sorted((o for o in autres if o['ok'] or cle_coffre(o['coffre']) == cle_ch),
                       key=lambda o: (-o['libres'], cle_coffre(o['coffre'])))
        conseil = next((o for o in opts if o['detient'] and o['ok']), None)
        if conseil is not None:
            conseil['conseille'] = True
            p['conseille'] = conseil['coffre']
        p['options'] = opts
        vise = next((o for o in opts if cle_ch is not None and cle_coffre(o['coffre']) == cle_ch), None)
        if vise is not None:
            p['choisi'] = vise is not conseil
        else:
            vise = conseil                                # pas de choix (ou coffre disparu) : le conseillé
        if vise is not None and vise['ok']:
            c = vise['coffre']
            p.update(cible=c, sources=[(c2, q2) for c2, q2 in dets if c2 is not c], a_deplacer=total - vise['qte'],
                     cases_neuves=vise['neuves'], qte_cible=vise['qte'])
            libres[id(c)] -= vise['neuves']
        elif vise is not None:                            # coffre choisi trop plein : refusé (rien d'envoyé)
            p['raison'] = (f'« {libelle(vise["coffre"])} » n\'a pas la place (il manque '
                           f'{vise["neuves"] - vise["libres"]} case(s)) : choisis un autre coffre')
        else:
            o = min((o for o in opts if o['detient']), key=lambda o: o['neuves'] - o['libres'])
            p['raison'] = (f'aucun coffre n\'a la place (il manque {o["neuves"] - o["libres"]} case(s) dans '
                           f'« {libelle(o["coffre"])} »)' + (' : choisis un autre coffre' if any(
                               x['ok'] for x in opts) else ''))
        props.append(p)
    props.sort(key=lambda p: p['cible'] is None)
    return props


def transferts(props):
    """[(itemId, pile, type source, pos source, type cible, pos cible, qté)] des propositions regroupables"""
    out = []
    for p in props:
        if p['cible'] is None:
            continue
        for c, q in p['sources']:
            out.append((p['iid'], p['pile'], c['item'], tuple(c['pos_m']), p['cible']['item'],
                        tuple(p['cible']['pos_m']), q))
    return out


def octets_transferts(liste):
    b = MAGIC_TRA + struct.pack('<I', len(liste))
    for iid, pile, ts, ps, tc, pc, q in liste:
        b += struct.pack('<III3dI3dI', iid, pile, ts, *ps, tc, *pc, q)
    return b


def lire_transferts(octets):
    """section FFTRA1 d'un .ffp (contrôle, tests) -> liste comme transferts()"""
    d = struct.unpack_from('<3I', octets, 20)
    k = 32 + 2 * d[0] * d[1] * d[2]
    if octets[k:k + 8] != MAGIC_TRA:
        raise ValueError('section FFTRA1 absente')
    n = struct.unpack_from('<I', octets, k + 8)[0]
    out = []
    for i in range(n):
        v = struct.unpack_from('<III3dI3dI', octets, k + 12 + 68 * i)
        out.append((v[0], v[1], v[2], tuple(v[3:6]), v[6], tuple(v[7:10]), v[10]))
    return out


def commande(props):
    """commande .ffp : 1 case « garder » (rien d'écrit dans le terrain) au pied du 1er coffre cible + FFTRA1"""
    import vers_flameforger as vf
    liste = transferts(props)
    if not liste:
        raise ValueError('rien à regrouper')
    o = [int(math.floor(c * 2)) for c in liste[0][5]]
    return (vf.MAGIC + struct.pack('<3i3I', *o, 1, 1, 1) + struct.pack('<H', vf.GARDER)
            + octets_transferts(liste))


def texte_resultat(r):
    """réponse du mod -> texte pour la bulle / la fenêtre (itemId remplacés par les noms)"""
    import noms_jeu
    if r is None:
        return '✘ Pas de réponse du mod en 60 s (jeu lancé avec Flameforger, monde chargé ?) : rien fait.'

    def nom(m):
        return f'{m.group(1)} {noms_jeu.item_name(int(m.group(2))) or "objet " + m.group(2)}'
    r = re.sub(r'(objet\(s\)) (\d{3,})', nom, r)
    if r.startswith('OK'):
        m = re.search(r'(\d+) objet\(s\) passé\(s\)[^,]*', r)
        return '✔ Coffres regroupés : ' + (m.group(0) if m else r[3:].rsplit(' en ', 1)[0])
    if 'section inconnue' in r:
        return ('✘ Le mod en jeu n\'est pas à jour : jeu fermé, Paramètres > « Installer / mettre à jour le mod », puis '
                'réessaie. Rien changé.')
    return '✘ Rien regroupé : ' + r.replace('ERREUR ', '')


def envoyer(props, dossier=None, delai=60.0, log=print):
    """dépose la commande et attend la réponse du mod -> (ok, texte). Sans réponse : la commande est RETIRÉE (elle
    ne doit pas s'exécuter plus tard, à un moment où le joueur ne l'attend plus)."""
    import time
    import vers_flameforger as vf
    dossier = dossier or vf.DOSSIER_FF
    if not os.path.isdir(dossier):
        return False, '✘ Flameforger n\'est pas installé dans le jeu : rien fait.'
    contenu = commande(props)
    res = os.path.join(dossier, 'resultats', NOM_COMMANDE + '.txt')
    if os.path.exists(res):                              # vieille réponse : jamais prise pour celle-ci
        os.remove(res)
    f = vf.deposer(contenu, NOM_COMMANDE, dossier)
    r = vf.attendre_resultat(NOM_COMMANDE, dossier, delai=delai, log=log)
    if r is None:
        try:
            os.remove(f)
        except OSError:
            pass
        time.sleep(1.5)                                  # le mod l'avait peut-être prise juste avant
        if os.path.exists(res) and not os.path.exists(f):
            r = open(res, encoding='utf-8').read().strip()
    return bool(r and r.startswith('OK')), texte_resultat(r)


def lancer(root, props, fini=None, log=print, envoi=None):
    """en fond (la fenêtre reste utilisable) ; menu en jeu / appli avec raccourcis : bulle + F9 annule.
    fini(ok, texte) appelé dans le fil de Tk. envoi : remplace envoyer (tests). -> False si déjà occupé."""
    ej = getattr(root, '_en_jeu', None)
    envoi = envoi or envoyer

    sortie = []                                           # résultat du fil -> lu par Tk (jamais Tk hors du fil)

    def travail():
        try:
            ok, txt = envoi(props, log=log)
        except Exception as ex:                           # ne jamais laisser la fenêtre « en cours »
            ok, txt = False, f'✘ Erreur : {ex}'
        if ok and ej is not None:
            ej.noter_action(('regrouper', None))          # F9 : défait CE regroupement (historique du menu)
        log(f'regrouper les coffres : {txt}')
        sortie.append((ok, txt))

    def relever():
        if not sortie:
            root.after(150, relever)
            return
        ok, txt = sortie[0]
        if ok and ej is not None:
            txt = f"{txt} — {ej.t['touche_annuler']} : annuler"
        if ej is not None:
            ej.dire(txt, 8000)
        if fini is not None:
            fini(ok, txt)
    if ej is not None:
        if ej.occupe:
            ej.dire('Patiente : une opération est en cours.')
            return False
        ej.en_fond(travail)
    else:
        threading.Thread(target=travail, daemon=True).start()
    root.after(150, relever)
    return True


if __name__ == '__main__':
    import carte_base
    import inventaire
    ch = sys.argv[1]
    lst = coffres(ch)
    zs = carte_base.zones(ch)
    for c in lst:
        c['zone'] = carte_base.zone_de(zs, c['pos'])
    zone = sys.argv[2] if len(sys.argv) > 2 else None
    for z in sorted({c['zone'] for c in lst if c['zone']} if zone is None else {zone}):
        props = proposer([c for c in lst if c['zone'] == z])
        print(f'== {z} : {len(props)} objet(s) éparpillé(s)')
        for p in props:
            if p['cible'] is None:
                print(f'  ✘ {p["nom"]} ({p["total"]}) : {p["raison"]}')
                continue
            src = ', '.join(f'{q} de « {inventaire.libelle(c)} »' for c, q in p['sources'])
            print(f'  {p["nom"]} ({p["total"]}, pile {p["pile"]}) -> « {inventaire.libelle(p["cible"])} » : {src}')
