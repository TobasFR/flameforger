"""09/12 (le joueur, choix A) : « Nommer les coffres » d'un plan déjà posé en jeu.

Le mod pose les coffres sans nom (le jeu ne sait pas en ajouter en direct, voir NOTES « NOMS DE COFFRES EN DIRECT »).
Jeu au menu principal, on retrouve dans la sauvegarde les coffres du plan (même dessin de positions, quelle que soit
la rotation et l'endroit) et on leur donne les noms du plan (bloc custom_strings + identifiant dans l'objet).
Lecture seule tant que le joueur ne clique pas : preparer() calcule, l'écriture passe par moteur.Engine.
"""
import collections
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entites          # noqa: E402
import plans            # noqa: E402
from ksd_write import rebuild_file   # noqa: E402

TOL = 0.35              # m : écart toléré entre la place prévue et la place réelle d'un coffre


def fnv1a64(txt):
    """n° d'un texte comme le jeu le calcule (CustomPlayerStringsSystem : FNV-1a 64 de l'UTF-8)"""
    h = 0xcbf29ce484222325
    for c in txt.encode('utf-8'):
        h = ((h ^ c) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def _coffres_plan(plan):
    out = []
    for _i, e in plans.chests(plan):
        if e.get('name'):
            out.append((e, e['template']))
    return out


def _coffres_monde(ec):
    """[(position m, modèle hex, groupe, index dans le groupe)]"""
    out = []
    for sec in ec.sections:
        if sec['hash'] != entites.CHEST_SECTION:
            continue
        for g in sec['groups']:
            if g['special']:
                continue
            for j, r in enumerate(g['records']):
                if len(r) < 20:
                    continue
                w = entites.to_world(g['cell'], entites.get_local(r))
                out.append((w, ec.templates[entites.template_index(r)].hex(), g, j))
    return out


def _grille(monde):
    gr = collections.defaultdict(list)
    for m in monde:
        gr[tuple(int(c // 1.0) for c in m[0])].append(m)
    return gr


def _proche(gr, p, tpl):
    best, bd = None, TOL
    cx, cy, cz = (int(c // 1.0) for c in p)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for m in gr.get((cx + dx, cy + dy, cz + dz), ()):
                    if m[1] != tpl:
                        continue
                    d = max(abs(a - b) for a, b in zip(m[0], p))
                    if d <= bd:
                        best, bd = m, d
    return best


def trouver(plan, monde):
    """meilleure pose du plan dans le monde : (rotation k, [(entité du plan, coffre du monde)]) ou (None, [])"""
    nommes = _coffres_plan(plan)
    if not nommes or not monde:
        return None, []
    gr = _grille(monde)
    best = (None, [])
    for k in range(4):
        t = plans.transform_for(plan, (0, 0, 0), k)
        rel = [tuple(c / entites.Q for c in t.units(tuple(e['u']))) for e, _ in nommes]
        e0, tpl0 = nommes[0]
        p0 = rel[0]
        vus = set()
        for w, tpl, _g, _j in monde:
            if tpl != tpl0:
                continue
            dec = tuple(round(a - b, 2) for a, b in zip(w, p0))
            if dec in vus:
                continue
            vus.add(dec)
            paires = []
            for (e, tp), p in zip(nommes, rel):
                m = _proche(gr, tuple(a + b for a, b in zip(p, dec)), tp)
                if m is not None:
                    paires.append((e, m))
            if len(paires) > len(best[1]):
                best = (k, paires)
    return best


def preparer(chemin_monde, chemin_plan, log=print):
    """(octets du monde nommé, résumé) ; RuntimeError si les coffres du plan ne sont pas dans ce monde"""
    plan = plans.load(chemin_plan)
    nommes = _coffres_plan(plan)
    if not nommes:
        raise RuntimeError("ce plan n'a aucun coffre nommé")
    d = open(chemin_monde, 'rb').read()
    head, raw = entites.unpack_block(entites.section_block(d))
    ec = entites.EntityChunk(raw)
    k, paires = trouver(plan, _coffres_monde(ec))
    if len(paires) < max(1, (len(nommes) + 1) // 2):
        raise RuntimeError(f'coffres du plan introuvables dans la sauvegarde ({len(paires)} sur {len(nommes)} '
                           'retrouvés) : le plan est-il posé et le jeu a-t-il sauvegardé (retour au menu) ?')
    s_head, entrees = entites.parse_custom_strings(entites.section_block(d, 'custom_strings'))
    par_id = dict(entrees)
    deja, faits = 0, 0
    pris = set()
    for e, (_w, _tpl, g, j) in paires:
        if (id(g), j) in pris:
            continue
        pris.add((id(g), j))
        nom = e['name'][:64]
        sid = fnv1a64(nom)
        if sid in par_id and par_id[sid] != nom:      # collision (improbable) : autre n°
            sid = (sid + 1) & 0xFFFFFFFFFFFFFFFF
        r = bytes(g['records'][j])
        rest = r[15:]
        if rest[0] & 0x08 and struct.unpack_from('<Q', rest, 5)[0] == sid:
            deja += 1
            continue
        if sid not in par_id:
            par_id[sid] = nom
            entrees.append((sid, nom))
        g['records'][j] = r[:15] + entites.name_rest(rest, sid)
        faits += 1
    resume = {'plan': len(nommes), 'trouves': len(paires), 'nommes': faits, 'deja': deja, 'rotation': k * 90}
    if not faits:
        return None, resume
    new_raw = ec.serialize()
    entites.EntityChunk(new_raw)
    blk = entites.build_custom_strings(s_head, entrees)
    entites.parse_custom_strings(blk)
    out = rebuild_file(d, {'entity_chunk00': entites.pack_block(head, new_raw), 'custom_strings': blk})
    return out, resume


if __name__ == '__main__':          # essai à blanc : python nommer_coffres.py monde.ksd plan.ecplan
    _out, _r = preparer(sys.argv[1], sys.argv[2])
    print(_r, 'octets' if _out else 'rien à écrire', len(_out or b''))
