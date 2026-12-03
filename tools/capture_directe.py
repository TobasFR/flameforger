"""25/11 (demande : « copier en direct ») : la copie du cadre lue DANS LE JEU par le mod Flameforger (commande FFCAP1),
au lieu de la sauvegarde (qui retarde : une construction toute récente n'y est pas encore).

Le mod lit les voxels de la zone et les objets qui y sont posés (rien n'est changé) et répond par
resultats\\<nom>.ffc ; on en refait un plan .ecplan au même format que plans.extract :
  - voxels : valeur du jeu (densité << 8) | index de matériau -> (n° de matériau du plan, densité) ; GUID d'après la
    table des matériaux de la sauvegarde (même table que le jeu) ; blocs repères (cadre…) -> air ;
  - objets : position (m) -> u (1/8192 voxel, relatif au coin bas), quaternion -> rot (5 o) ; un objet qui était déjà
    dans la sauvegarde au même endroit (même modèle, < 10 cm) garde sa fiche complète (type, nom donné en jeu…) ;
    un objet neuf : type « coffre » si le mod lui a vu un inventaire (pour qu'un Déplacer emporte son contenu).
  - pièces de toit : 25/11, lues DANS LE JEU aussi si demandé (drapeau 2 : celles entièrement dans la boîte) ; sinon
    celles de la sauvegarde.
"""
import base64
import math
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transform  # noqa: E402

MAGIC_CAP = b'FFCAP1\0\0'
MAGIC_CAPR = b'FFCAPR1\0'
MAGIC_PIE = b'FFPIE1\0\0'
CHEST_SECTION = '18473db2'
OBJ = struct.Struct('<2Q3d4dII')


def commande(lo, hi, objets=True, pieces=False):
    """octets de la commande FFCAP1 pour la boîte de voxels [lo, hi] (inclus) ; drapeaux 1 = objets, 2 = pièces"""
    d = [h - l + 1 for l, h in zip(lo, hi)]
    return MAGIC_CAP + struct.pack('<3i3II', *lo, *d, (1 if objets else 0) | (2 if pieces else 0))


def lire_resultat(chemin):
    """(o, d, valeurs u16, [(modèle (u64, u64), position m, quaternion xyzw, itemId, drapeaux)], pièces) ;
    pièces = [(coin minimum voxels, 20 o)] ou None si le mod ne les a pas lues"""
    b = open(chemin, 'rb').read()
    if b[:8] != MAGIC_CAPR:
        raise ValueError('capture illisible (en-tête)')
    o = struct.unpack_from('<3i', b, 8)
    d = struct.unpack_from('<3I', b, 20)
    n = d[0] * d[1] * d[2]
    vals = struct.unpack_from(f'<{n}H', b, 32)
    k = 32 + 2 * n
    m = struct.unpack_from('<I', b, k)[0]
    k += 4
    objets = []
    for _ in range(m):
        t = OBJ.unpack_from(b, k)
        k += OBJ.size
        objets.append(((t[0], t[1]), t[2:5], t[5:9], t[9], t[10]))
    pieces = None
    if b[k:k + 8] == MAGIC_PIE:
        n = struct.unpack_from('<I', b, k + 8)[0]
        pieces = [(struct.unpack_from('<3i', b, k + 12 + 32 * j), b[k + 24 + 32 * j:k + 44 + 32 * j]) for j in range(n)]
    return o, d, vals, objets, pieces


def capturer(lo, hi, objets=True, dossier=None, delai=30.0, log=print, pieces=False):
    """envoie la capture au mod et attend sa réponse -> lire_resultat(...) ; None si pas de réponse / refus"""
    import vers_flameforger as vf
    dossier = dossier or vf.DOSSIER_FF
    nom = f'capture-{int(time.time() * 1000)}'
    res = os.path.join(dossier, 'resultats', nom + '.ffc')
    vf.deposer(commande(lo, hi, objets, pieces), nom, dossier)
    r = vf.attendre_resultat(nom, dossier=dossier, delai=delai, log=log)
    if not r or not r.startswith('OK') or not os.path.exists(res):
        log(f'capture en direct impossible : {r or "pas de réponse du mod"}')
        return None
    try:
        return lire_resultat(res)
    finally:
        try:
            os.remove(res)
        except OSError:
            pass


def plan_depuis_capture(cap, plan_save, table, markers=()):
    """plan (dict .ecplan) de la capture ; plan_save = plan de la MÊME boîte lu dans la sauvegarde (plans.extract :
    ancrage, nom, pièces de toit, fiches complètes des objets déjà enregistrés) ; table = {GUID hex: index} du jeu"""
    o, d, vals, objets = cap[:4]
    pieces = cap[4] if len(cap) > 4 else None
    if list(d) != list(plan_save['size']):
        raise ValueError(f"capture {tuple(d)} ≠ cadre {tuple(plan_save['size'])}")
    guid = {i: g for g, i in table.items()}
    markers = set(map(tuple, markers))
    mats, vox, inconnus = {}, bytearray(), set()
    i = 0
    for z in range(d[2]):
        for y in range(d[1]):
            for x in range(d[0]):
                v = vals[i]
                i += 1
                m, dens = v & 0xFF, v >> 8
                if m == 0 or (o[0] + x, o[1] + y, o[2] + z) in markers:
                    vox += b'\0\0'
                    continue
                g = guid.get(m)
                if g is None:
                    inconnus.add(m)
                    vox += b'\0\0'
                    continue
                if g not in mats:
                    mats[g] = len(mats) + 1
                vox += bytes((mats[g], dens))
    VQ = transform.VQ
    anciens = []
    for e in plan_save.get('entities', []):
        p = [(e['u'][a] / VQ + o[a]) / 2 for a in range(3)]
        anciens.append((e['template'], p, e))
    ents, pris = [], set()
    for modele, pos, q, item, drap in objets:
        tpl = struct.pack('<2Q', *modele).hex()
        u = [int(round((pos[a] * 2 - o[a]) * VQ)) for a in range(3)]
        proche = min(((math.dist(p, pos), k) for k, (t, p, _e) in enumerate(anciens) if t == tpl and k not in pris),
                     default=None)
        if proche and proche[0] <= 0.1:
            pris.add(proche[1])
            e = dict(anciens[proche[1]][2])
            e['u'] = u
            e['rot'] = transform.quat_encode(q, bytes.fromhex(e['rot'])[4]).hex()
        elif drap & 2:
            continue           # objet neuf à la taille changée : octet de taille inconnu, pas recopié
        else:
            e = {'u': u, 'rot': transform.quat_encode(q, 0x80).hex(), 'template': tpl,
                 'section': CHEST_SECTION if drap & 1 else '', 'rest': '', 'direct': True}
        ents.append(e)
    plan = dict(plan_save, materials={str(k): g for g, k in mats.items()},
                voxels=base64.b64encode(bytes(vox)).decode(), entities=ents, direct=True)
    if pieces is not None:      # 25/11 : pièces lues dans le jeu (repère du plan = coin bas de la boîte)
        plan['pieces'] = [{'min': [p[a] - o[a] for a in range(3)], 'size': list(raw[12:15]), 'raw': bytes(raw).hex()}
                          for p, raw in pieces]
    return plan, sorted(inconnus)


def rafraichir(plan_save, lo, hi, table, markers=(), objets=True, dossier=None, delai=30.0, log=print, pieces=False):
    """plan_save relu EN DIRECT (même boîte) ; (plan, message) — plan None si le mod n'a pas répondu"""
    cap = capturer(lo, hi, objets, dossier, delai, log, pieces=pieces)
    if cap is None:
        return None, 'pas de capture en direct (copie de la sauvegarde gardée)'
    plan, inconnus = plan_depuis_capture(cap, plan_save, table, markers)
    n_obj = len(plan['entities'])
    neufs = sum(1 for e in plan['entities'] if e.get('direct'))
    msg = f'copie lue en direct dans le jeu ({n_obj} objet(s), dont {neufs} pas encore dans la sauvegarde)'
    if pieces and len(cap) > 4 and cap[4] is not None:
        msg += f", {len(plan['pieces'])} pièce(s) de toit"
    if inconnus:
        msg += f' ; {len(inconnus)} matériau(x) tout neuf(s) ignoré(s) (pas encore dans la sauvegarde)'
    return plan, msg
