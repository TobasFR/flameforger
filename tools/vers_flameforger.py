"""Plan .ecplan -> commande de collage Flameforger léger (.ffp), PROJET À PART de l'appli compagnon.

Le mod Flameforger (dossier <jeu>\\flameforger\\) surveille commandes\\ : il lit la zone actuelle (gardée dans
annulation\\), colle le plan, puis range la commande dans faits\\ et écrit resultats\\<nom>.txt.
Format .ffp : "FFPLAN1\\0", i32 x y z, u32 dx dy dz, puis les valeurs u16 (x puis y puis z),
valeur = (densité << 8) | matériau ; 0xFFFF = garder ce qu'il y a déjà (l'air du plan, sauf --vide).
Avec --objets, section « FFOBJ1 » ensuite : objets posés un par un par le mod (modèle, position en m,
quaternion x y z w, itemId). Les coffres arrivent VIDES et sans nom (contenu non géré).

py tools/vers_flameforger.py <plan.ecplan> --ici            (vise l'endroit en jeu : aperçu de construction)
py tools/vers_flameforger.py <plan.ecplan> --dest X Y Z     (voxel où va le bloc d'ancrage du plan)
   options : --rotation 0|90|180|270, --nom NOM, --vide, --objets, -o DOSSIER (défaut : <jeu>\\flameforger)
   --pieces (25/11) : pièces de toit posées EN DIRECT aussi (section FFPIE1 ; F9 les retire)
   --ressources MONDE.ksd (26/11) : ressources du plan prises EN DIRECT dans les coffres de la base (FFRES1) ;
       s'il en manque, le mod ne colle rien ; F9 les rend
py tools/vers_flameforger.py --annuler                     (remet la zone du dernier collage comme avant)
"""
import argparse
import base64
import math
import glob
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vers_shroudforge as vs   # noqa: E402  (lecture du plan, table des matériaux, visée)
import entites                   # noqa: E402
import snapping                  # noqa: E402
import noms_jeu                  # noqa: E402  (modèle -> itemId, d'après les ItemInfo du jeu)
import plans                     # noqa: E402
import transform                 # noqa: E402

DOSSIER_FF = os.path.join(vs.JEU, 'flameforger')
MAGIC = b'FFPLAN1\0'
GARDER = 0xFFFF
MAGIC_OBJ = b'FFOBJ1\0\0'
MAGIC_DEL2 = b'FFDEL2\0\0'    # objets à retirer, retrouvés par type + position (FFDEL2)
MAGIC_MOV = b'FFMOV1\0\0'     # objets EXISTANTS déplacés (coffres : remplacés avec leur contenu, 24/11)
MAGIC_PIE = b'FFPIE1\0\0'     # 25/11 : pièces de toit à poser (moteur modifié : KfcRuntimeSnappingAdd)
MAGIC_PDE = b'FFPDE1\0\0'     # 25/11 : pièces de toit à retirer (retrouvées par place + forme + taille)
UNITES_PAR_M = 2 * transform.VQ      # positions des objets : 1/8192 voxel, voxel = 0,5 m


def objets_places(plan, dest, k):
    """objets du plan -> ([(modèle u64×2, position m, quaternion xyzw, itemId)], [noms ignorés])."""
    tr = plans.transform_for(plan, tuple(dest), k)
    out, ignores = [], []
    for e in plan.get('entities', []):
        info = noms_jeu.template_info(e['template']) or {}
        ids = info.get('ids') or []
        nom = info.get('nom') or noms_jeu.template_name(e['template']) or e['template']
        if not ids:
            ignores.append(nom)
            continue
        rot = bytes.fromhex(e['rot'])
        if rot[4] != 0x80:
            ignores.append(nom + ' (taille changée)')
            continue
        q = transform.quat_decode(transform.rotate_rot5(rot, k))
        n = math.sqrt(sum(c * c for c in q)) or 1
        pos = [c / UNITES_PAR_M for c in tr.units(tuple(e['u']))]
        out.append((struct.unpack('<2Q', bytes.fromhex(e['template'])), pos, [c / n for c in q], ids[0]))
    return out, ignores


def marges(raw):
    """marges (3 bits) de la boîte d'accroche dans la pièce : (bas x y z), (haut x y z) — octets 16-18"""
    b16, b17, b18 = raw[16], raw[17], raw[18]
    return (b16 & 7, b16 >> 3 & 7, b17 & 7), (b17 >> 3 & 7, b18 & 7, b18 >> 3 & 7)


def pieces_placees(plan, dest, k):
    """25/11 : pièces de toit du plan -> [(coin minimum en voxels absolus, entrée de 20 o)], tournées de k quarts de
    tour comme les voxels : boîte, marges de la boîte d'accroche (bas / haut par axe) et orientation.
    ORIENTATION = (o − k) % 4 (et non o + k comme transform.orient) : c'est le seul sens où les marges tournées
    retombent sur celles que le JEU écrit (sauvegardes : pans 6a7a8d40 o2 -> o1 -> o0 -> o3 par quart de tour,
    noue 305bf088 o3 -> o2 ; vérifié par analyse/tmp/test_pieces_toit_direct.py)."""
    tr = plans.transform_for(plan, tuple(dest), k)
    out = []
    for pc in plan.get('pieces', []):
        raw = bytearray(bytes.fromhex(pc['raw']))
        mn, sz = tuple(pc['min']), tuple(pc['size'])
        bas, haut = marges(raw)
        nmn, nsz = tr.box(mn, sz)
        imn, isz = tr.box(tuple(m + b for m, b in zip(mn, bas)),
                          tuple(s - b - h for s, b, h in zip(sz, bas, haut)))
        nb = [i - n for i, n in zip(imn, nmn)]
        nh = [n + s - i - t for n, s, i, t in zip(nmn, nsz, imn, isz)]
        if min(nb + nh) < 0 or max(nb + nh) > 7:
            nb, nh = list(bas), list(haut)              # ne devrait pas arriver : marges d'origine gardées
        raw[16] = (raw[16] & 0xC0) | nb[0] | nb[1] << 3
        raw[17] = (raw[17] & 0xC0) | nb[2] | nh[0] << 3
        raw[18] = (raw[18] & 0xC0) | nh[1] | nh[2] << 3
        struct.pack_into('<H', raw, 8, nmn[1])
        raw[10], raw[11] = nmn[0] & 0x7F, nmn[2] & 0x7F
        raw[12], raw[13], raw[14] = nsz
        raw[15] = (raw[15] - k) % 4
        out.append((tuple(nmn), bytes(raw)))
    return out


def octets_pieces(liste, magic=MAGIC_PIE):
    """section FFPIE1 (à poser) ou FFPDE1 (à retirer) : u32 n, n × {i32 coin[3], 20 o}"""
    if not liste:
        return b''
    b = magic + struct.pack('<I', len(liste))
    for pos, raw in liste:
        b += struct.pack('<3i', *pos) + bytes(raw)
    return b


def lire_pieces(chemin, magic=MAGIC_PIE):
    """pièces d'une section FFPIE1 / FFPDE1 d'un .ffp (pour contrôle) -> [(coin, 20 o)]"""
    b = open(chemin, 'rb').read()
    i = b.find(magic, 32)
    if i < 0:
        return []
    n = struct.unpack_from('<I', b, i + 8)[0]
    return [(struct.unpack_from('<3i', b, i + 12 + 32 * j), b[i + 24 + 32 * j:i + 44 + 32 * j]) for j in range(n)]


def jeu_au_premier_plan(pid):
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    h = u32.GetForegroundWindow()
    p = wintypes.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return h and p.value == pid


def lire_visee(stable=1.0, limite=120.0, log=print):
    """voxel visé (aperçu de construction, lu en mémoire, lecture seule), SANS attente fixe : pris dès que le
    jeu est au premier plan et que la visée n'a pas bougé pendant « stable » secondes."""
    import memoire_jeu as mj
    import memoire_curseur as mc
    pid = mj.trouver_pid()
    if not pid:
        raise SystemExit("Le jeu n'est pas lancé.")
    p = mj.Processus(pid)
    try:
        log("Retourne dans le jeu, marteau en main, vise l'endroit et ne bouge plus une seconde.")
        mj.bip('Vise.')          # (lance aussi la voix tout de suite : « C'est noté » viendra sans retard)
        adr_cam0 = mj.camera(p, log)   # cherchée pendant qu'on retourne dans le jeu
        adr_cam, adr = adr_cam0, None
        dernier, depuis, t0 = None, None, time.time()
        while time.time() - t0 < limite:
            time.sleep(0.15)
            if not jeu_au_premier_plan(pid):
                dernier = None
                continue
            if adr is None:
                adr_cam = adr_cam or mj.camera(p, log)
                adr = mc.curseur(p, adr_cam, log=log) if adr_cam else None
                if adr is None:
                    continue
            r = mc.lire_curseur(p, adr)
            v = tuple(int(c) for c in r[2]) if r is not None else None
            if v is None or v != dernier:
                dernier, depuis = v, time.time()
            elif time.time() - depuis >= stable:
                mj.bip("C'est noté.")
                return v
    finally:
        p.fermer()
    mj.bip("Je n'ai pas trouvé la visée.")
    raise SystemExit('Aperçu de construction introuvable (marteau en main, bloc visé ?).')


def octets_objets(objets):
    b = MAGIC_OBJ + struct.pack('<I', len(objets))
    for m, pos, q, item in objets:
        b += struct.pack('<2Q3d4dI', *m, *pos, *q, item)
    return b


def octets_ffp(cases, vide=False):
    """cases {(x, y, z): valeur} -> (contenu .ffp, origine, dimensions) sur la boîte englobante."""
    lo = [min(p[a] for p in cases) for a in range(3)]
    hi = [max(p[a] for p in cases) for a in range(3)]
    d = [hi[a] - lo[a] + 1 for a in range(3)]
    defaut = 0 if vide else GARDER
    vals = [cases.get((x, y, z), defaut)
            for z in range(lo[2], hi[2] + 1) for y in range(lo[1], hi[1] + 1) for x in range(lo[0], hi[0] + 1)]
    return MAGIC + struct.pack('<3i3I', *lo, *d) + struct.pack(f'<{len(vals)}H', *vals), lo, d


CHEST_SECTION = '18473db2'     # entites.CHEST_SECTION : coffres / mannequins (objets avec inventaire)


def deplacer(chemin_plan, source, dest, k=0, nom=None, dossier=DOSSIER_FF, table=None, log=print, objets=False,
             marqueurs=(), pieces=False):
    """22/11 (demande : « en mode couper, F8 doit servir de déplacement ») : UNE commande qui colle la copie à dest
    ET retire l'original. source = voxel où était le bloc d'ancrage du plan (copie d'un cadre : bloc cadre du bas,
    plan non tourné). L'original perd ses voxels CONSTRUITS (la terre et la roche naturelles restent, comme
    « Déplacer » de l'appli) et les blocs repères (marqueurs) ; là où la copie arrive, elle gagne. Objets (si
    objets) : retirés à l'original (type + position, FFDEL2) puis posés à dest. 24/11 : les COFFRES / mannequins
    (objets avec inventaire) sont DÉPLACÉS par le mod avec leur contenu (section FFMOV1 : coffre neuf à dest, contenu
    passé rangée par rangée, ancien retiré ; nom personnalisé non repris). 25/11 : pieces -> pièces de toit retirées
    de l'original (FFPDE1) puis posées à dest (FFPIE1). Renvoie (nom de la commande, résumé)."""
    import vue3d
    plan = vs.plans.load(chemin_plan)
    table = table or vs.table_materiaux()
    coffres = [e for e in plan.get('entities', []) if e.get('section') == CHEST_SECTION]
    plan_ob = dict(plan, entities=[e for e in plan.get('entities', []) if e.get('section') != CHEST_SECTION])
    neuf, inconnus = vs.voxels_places(plan, dest, k, table)
    if inconnus:
        log(f'⚠ {len(inconnus)} matériau(x) du plan absent(s) de la table du jeu : ignoré(s).')
    sx, sy, sz = plan['size']
    vox = base64.b64decode(plan['voxels'])
    terrain = {int(a) for a, g in plan['materials'].items() if g in vue3d.TERRAIN}
    tr0 = plans.transform_for(plan, tuple(source), 0)
    efface = set(tuple(int(c) for c in m) for m in marqueurs)
    i = 0
    for z in range(sz):
        for y in range(sy):
            for x in range(sx):
                m = vox[2 * i]
                i += 1
                if m and m not in terrain:
                    efface.add(tr0.voxel((x, y, z)))
    cases = {p: 0 for p in efface}                         # 0 = air (densité 0, matériau 0)
    for p, v in neuf.items():
        cases[p] = v                                        # la copie gagne là où elle arrive
    if not cases:
        raise SystemExit('Rien à déplacer.')
    contenu, o, d = octets_ffp(cases, False)
    poses, retraits, ignores, anciens = [], [], [], []
    if objets and plan_ob['entities']:
        poses, ignores = objets_places(plan_ob, dest, k)
        anciens, _ = objets_places(plan_ob, source, 0)
        retraits = [(item, pos) for _m, pos, _q, item in anciens]
        contenu += octets_objets(poses)
        contenu += MAGIC_DEL2 + struct.pack('<QI', 0, len(retraits))
        for item, pos in retraits:
            contenu += struct.pack('<II3d', 0, item, *pos)
    mouvements = []
    if objets and coffres:                                   # 24/11 : coffres déplacés avec leur contenu
        mouvements, ign = coffres_deplaces(dict(plan, entities=coffres), source, dest, k)
        ignores = ignores + ign
        contenu += MAGIC_MOV + struct.pack('<I', len(mouvements))
        for item, de, vers, q in mouvements:
            contenu += struct.pack('<I3d3d4d', item, *de, *vers, *q)
    n_pieces = 0
    if pieces and plan.get('pieces'):                       # 25/11 : pièces de toit en direct
        contenu += octets_pieces(pieces_placees(plan, source, 0), MAGIC_PDE)
        contenu += octets_pieces(pieces_placees(plan, dest, k), MAGIC_PIE)
        n_pieces = len(plan['pieces'])
    base = vs.nom_fichier(nom or ('deplacer-' + os.path.splitext(os.path.basename(chemin_plan))[0]))
    f = deposer(contenu, base, dossier)
    resume = {'efface': len(efface - set(neuf)), 'colle': len(neuf), 'objets': len(poses),
              'anciens': anciens if retraits else [],
              'retires': len(retraits), 'coffres': len(mouvements), 'ignores': ignores, 'pieces': n_pieces}
    log(f'déplacement : {len(neuf)} voxels collés, {resume["efface"]} retirés, {len(poses)} objet(s), zone '
        f'{d[0]}×{d[1]}×{d[2]} en {o[0]},{o[1]},{o[2]} -> {f}')
    return base, resume


def coffres_deplaces(plan, source, dest, k=0):
    """24/11 : coffres du plan -> ([(itemId, position d'origine m, position d'arrivée m, quaternion xyzw)], [ignorés]).
    itemId = celui de la sauvegarde (octets 1-4 de la fin de l'enregistrement), sinon celui du modèle."""
    arrivee, ign = objets_places(plan, dest, k)
    depart, _ = objets_places(plan, source, 0)
    gardes = [e for e in plan.get('entities', []) if (noms_jeu.template_info(e['template']) or {}).get('ids')
              and bytes.fromhex(e['rot'])[4] == 0x80]          # mêmes objets, même ordre qu'objets_places
    out = []
    for e, (_m, vers, q, item), (_m2, de, _q2, _i2) in zip(gardes, arrivee, depart):
        rest = bytes.fromhex(e.get('rest', ''))
        if len(rest) >= 5:
            item = struct.unpack_from('<I', rest, 1)[0] or item
        out.append((item, de, vers, q))
    return out, ign


def commande_deplacer_coffre(item, de, vers, rotation=(0.0, 0.0, 0.0, 0.0)):
    """24/11 : .ffp qui déplace UN coffre existant avec son contenu (1 case « garder » + FFMOV1 ; quaternion nul =
    rotation gardée)"""
    o = [int(math.floor(c * 2)) for c in de]
    return (MAGIC + struct.pack('<3i3I', *o, 1, 1, 1) + struct.pack('<H', GARDER)
            + MAGIC_MOV + struct.pack('<I', 1) + struct.pack('<I3d3d4d', item, *de, *vers, *rotation))


def completer_annulation(base, objets, dossier=DOSSIER_FF):
    """22/11 : après un DÉPLACEMENT réussi, le fichier d'annulation écrit par le mod (voxels d'avant + objets posés
    à retirer) reçoit aussi les objets retirés de l'original (section FFOBJ1, acceptée après FFDEL2) : F9 les
    retire de la nouvelle place PUIS repose ceux d'origine. Renvoie le fichier complété (ou None)."""
    if not objets:
        return None
    liste = sorted(glob.glob(os.path.join(dossier, 'annulation', f'annuler-{base}-*.ffp')), key=os.path.getmtime)
    if not liste:
        return None
    f = liste[-1]
    b = open(f, 'rb').read()
    if MAGIC_OBJ in b[32:]:
        return None                                  # déjà complété
    with open(f + '.tmp', 'wb') as g:
        g.write(b + octets_objets(objets))
    os.replace(f + '.tmp', f)
    return f


def lire_ffp(chemin):
    with open(chemin, 'rb') as f:
        b = f.read()
    assert b[:8] == MAGIC, 'pas un fichier .ffp'
    o = struct.unpack_from('<3i', b, 8)
    d = struct.unpack_from('<3I', b, 20)
    n = d[0] * d[1] * d[2]
    assert len(b) == 32 + 2 * n
    return o, d, list(struct.unpack_from(f'<{n}H', b, 32))


def lire_objets(chemin):
    """objets de la section FFOBJ1 d'un .ffp (pour contrôle)."""
    with open(chemin, 'rb') as f:
        b = f.read()
    d = struct.unpack_from('<3I', b, 20)
    k = 32 + 2 * d[0] * d[1] * d[2]
    if b[k:k + 8] != MAGIC_OBJ:
        return []
    n = struct.unpack_from('<I', b, k + 8)[0]
    t = struct.calcsize('<2Q3d4dI')
    return [struct.unpack_from('<2Q3d4dI', b, k + 12 + i * t) for i in range(n)]


def deposer(contenu, nom, dossier=DOSSIER_FF):
    """écrit la commande d'un coup (.tmp puis renommage) pour que le mod ne lise jamais un fichier à moitié."""
    cmd = os.path.join(dossier, 'commandes')
    os.makedirs(cmd, exist_ok=True)
    final = os.path.join(cmd, nom + '.ffp')
    with open(final + '.tmp', 'wb') as f:
        f.write(contenu)
    os.replace(final + '.tmp', final)
    return final


# 02/12 (demande : « la première action dans un monde met toujours du temps, il faudrait un message pour attendre un
# peu la première fois ») : le mod se prépare à la 1re commande d'une partie (session de etat-monde.txt). Si la
# réponse tarde (PREMIERE_DELAI s) et qu'aucune commande n'a encore abouti dans cette session :
# si_premiere_attente() (en_jeu : bulle « première action dans ce monde… »), une fois.
si_premiere_attente = None
PREMIERE_DELAI = 2.0
_sessions_ok = set()


def _session(dossier):
    try:
        return open(os.path.join(dossier, 'etat-monde.txt'), encoding='utf-8').read().split()[0]
    except (OSError, IndexError):
        return None


PRISE_MAX = 10.0       # s : le mod prend une commande en moins d'une seconde quand il peut écrire


def _prise(dossier, depuis):
    """le mod a-t-il commencé un collage depuis `depuis` ? (son journal) ; sans journal : on ne sait pas -> oui"""
    try:
        with open(os.path.join(dossier, 'logs', 'flameforger-leger.log'), 'rb') as f:
            f.seek(max(0, f.seek(0, 2) - 200_000))
            lignes = f.read().splitlines()
    except OSError:
        return True
    for ligne in reversed(lignes):
        t, _, reste = ligne.partition(b' ')
        if t.isdigit() and int(t) < depuis - 3:
            return False
        if b'] Collage de ' in reste:
            return True
    return False


def retirer_commande(nom, dossier=DOSSIER_FF):
    """22/12 : une commande restée sans réponse ne doit pas s'exécuter plus tard, sans que le joueur le demande
    (une annulation d'un vieux collage est restée en file). Annulation : le collage redevient annulable"""
    try:
        os.remove(os.path.join(dossier, 'commandes', nom + '.ffp'))
    except OSError:
        return False
    utilise = os.path.join(dossier, 'annulation', nom + '.ffp.utilise')
    if nom.startswith('annuler-') and os.path.exists(utilise):
        os.replace(utilise, utilise[:-len('.utilise')])
    return True


def attendre_resultat(nom, dossier=DOSSIER_FF, delai=30.0, log=print):
    res = os.path.join(dossier, 'resultats', nom + '.txt')
    cmd = os.path.join(dossier, 'commandes', nom + '.ffp')
    t0 = time.time()
    if os.path.exists(res):
        os.remove(res)
    session = _session(dossier)
    prevenu = session in _sessions_ok or si_premiere_attente is None
    while time.time() - t0 < delai:
        if os.path.exists(res) and not os.path.exists(cmd):
            with open(res, encoding='utf-8') as f:
                r = f.read().strip()
            if session is not None:
                _sessions_ok.add(session)
            return r
        if not prevenu and time.time() - t0 > PREMIERE_DELAI:
            prevenu = True
            try:
                si_premiere_attente()
            except Exception:
                pass
        if time.time() - t0 > PRISE_MAX and os.path.exists(cmd) and not _prise(dossier, t0):
            if retirer_commande(nom, dossier):     # 22/12 : l'appli restait « occupée » 2 minutes
                log(f'Le mod ne prend pas la commande en {PRISE_MAX:.0f} s : elle est retirée.')
                return None
        time.sleep(0.05)       # 25/11 (accélérer) : 50 ms (avant 0,3 s : 0,15 s perdue en moyenne par commande)
    log(f'Pas de réponse du mod en {delai:.0f} s : le jeu est-il lancé avec Flameforger, monde chargé ?')
    if not _prise(dossier, t0) and retirer_commande(nom, dossier):
        log('(la commande est retirée : elle ne sera pas exécutée plus tard)')
    return None


# 22/12 : « Vider la zone » au collage EN DIRECT (avant : ignoré, seuls les collages par la sauvegarde vidaient)
SOUS_LE_PLAN = 4               # voxels (2 m) : plantes / palissades sur un terrain plus bas que le bloc visé
SUR_LE_PLAN = 2                # voxels (1 m)


def a_vider(plan, dest, k, chemin_monde):
    """Ce qui est sous le fantôme d'après la dernière sauvegarde : (objets [(modèle, position, quaternion, itemId)],
    pièces [(coin, entrée 20 o)]). Jamais : PNJ, animaux, autels, coffres NON VIDES (contenu impossible à rendre),
    objets que F9 ne saurait pas reposer (itemId inconnu, taille changée). Pièces : entièrement dans l'emprise."""
    tr = plans.transform_for(plan, tuple(dest), k)
    lo = [tr.D[0], tr.D[1] - SOUS_LE_PLAN, tr.D[2]]
    hi = [tr.D[0] + tr.size[0] - 1, tr.D[1] + tr.size[1] - 1 + SUR_LE_PLAN, tr.D[2] + tr.size[2] - 1]
    with open(chemin_monde, 'rb') as f:
        data = f.read()
    _h, raw = entites.unpack_block(entites.section_block(data))
    ec = entites.EntityChunk(raw)
    objets = []
    for section, r in ec.clear_box(tuple(v / 2 for v in lo), tuple((v + 1) / 2 for v in hi), dry=True):
        if section == entites.CHEST_SECTION and entites.inventory_size(r) > 0:
            continue
        modele = ec.templates[entites.template_index(r)]
        ids = (noms_jeu.template_info(modele.hex()) or {}).get('ids') or []
        rot = bytes(r[8:13])
        if not ids or rot[4] != 0x80:
            continue
        # position : celle de la cellule du groupe de CET enregistrement
        cellule = next(g['cell'] for g in ec.groups if any(x is r for x in g['records']))
        pos = [float(c) for c in entites.to_world(cellule, entites.get_local(r))]
        q = transform.quat_decode(rot)
        n = math.sqrt(sum(c * c for c in q)) or 1
        objets.append((struct.unpack('<2Q', modele), pos, [c / n for c in q], ids[0]))
    _h, raw = entites.unpack_block(entites.section_block(data, 'snapping'))
    sn = snapping.Snapping(raw)
    pieces = []
    for base in sn.bases:
        for e in base['entries']:
            mn, sz = sn.box(base, e)
            if all(a <= m and m + s - 1 <= b for a, m, s, b in zip(lo, mn, sz, hi)):
                pieces.append((tuple(mn), bytes(e)))
    return objets, pieces


def convertir(chemin_plan, dest, k=0, nom=None, vide=False, dossier=DOSSIER_FF, table=None, log=print,
              objets=False, pieces=False, ressources=b'', raser=None, retires=None):
    """ressources (26/11) : section de retirer_ressources() -> le mod prend les ressources dans les coffres (F9 rend)"""
    plan = vs.plans.load(chemin_plan)
    table = table or vs.table_materiaux()
    cases, inconnus = vs.voxels_places(plan, dest, k, table)
    if inconnus:
        log(f'⚠ {len(inconnus)} matériau(x) du plan absent(s) de la table du jeu : ignoré(s).')
    n_obj, n_pieces = len(plan.get('entities', [])), len(plan.get('pieces', []))
    liste = []
    if objets and n_obj:
        liste, ignores = objets_places(plan, dest, k)
        log(f'{len(liste)} objet(s) à poser (coffres vides, sans nom).')
        if ignores:
            log(f'⚠ {len(ignores)} objet(s) ignoré(s) : ' + ', '.join(sorted(set(ignores))[:8]))
    elif n_obj:
        log(f'⚠ {n_obj} objet(s) non collé(s) (ajouter --objets pour les poser).')
    liste_pieces = pieces_placees(plan, dest, k) if pieces and n_pieces else []
    if liste_pieces:
        log(f'{len(liste_pieces)} pièce(s) de toit à poser (mod à jour nécessaire).')
    elif n_pieces:
        log(f'⚠ {n_pieces} pièce(s) de toit non collée(s) (ajouter --pieces ; le toit en blocs est collé).')
    if not cases and liste:      # plan sans bloc : une case « garder » sous le 1er objet
        cases = {tuple(int(c // 0.5) for c in liste[0][1]): None}
    if not cases:
        raise SystemExit('Le plan ne contient aucun bloc.')
    cases = {p: (GARDER if v is None else v) for p, v in cases.items()}
    contenu, o, d = octets_ffp(cases, vide)
    if liste:
        contenu += octets_objets(liste)
    if raser:                    # raser = sauvegarde du monde ; retires = liste remplie pour completer_annulation
        anciens, vieilles = a_vider(plan, dest, k, raser)
        if anciens:
            contenu += MAGIC_DEL2 + struct.pack('<QI', 0, len(anciens))
            for _m, pos, _q, item in anciens:
                contenu += struct.pack('<II3d', 0, item, *pos)
        if vieilles:
            contenu += octets_pieces(vieilles, MAGIC_PDE)
        if retires is not None:
            retires.extend(anciens)
        log(f'vider la zone : {len(anciens)} objet(s), {len(vieilles)} pièce(s) à retirer.')
    contenu += octets_pieces(liste_pieces)
    contenu += ressources or b''
    base = vs.nom_fichier(nom or os.path.splitext(os.path.basename(chemin_plan))[0])
    f = deposer(contenu, base, dossier)
    log(f'{len(cases)} voxels, zone {d[0]}×{d[1]}×{d[2]} en {o[0]},{o[1]},{o[2]} -> {f}')
    return base


MAGIC_RES = b'FFRES1\0\0'     # 26/11 : ressources à prendre EN DIRECT dans les coffres au collage (F9 les rend)


def octets_ressources(besoins, boites, coffres=()):
    """section FFRES1 : besoins [(quantité, nom, [itemId…])], boîtes [(x0, y0, z0, x1, y1, z1) en m], types de
    coffres acceptés (itemId ; vide = tous)"""
    b = MAGIC_RES + struct.pack('<I', len(boites))
    for bt in boites:
        b += struct.pack('<6d', *bt)
    b += struct.pack('<I', len(coffres)) + b''.join(struct.pack('<I', c) for c in coffres)
    b += struct.pack('<I', len(besoins))
    for q, nom, ids in besoins:
        n = nom.encode('utf-8')
        b += struct.pack('<II', int(q), len(n)) + n + struct.pack('<I', len(ids)) + b''.join(struct.pack('<I', int(i)) for i in ids)
    return b


def retirer_ressources(plan, dest, chemin_monde, log=print):
    """26/11 (demande : « 📦 Retirer les ressources des coffres » aussi EN DIRECT au collage F8).
    plan : chemin .ecplan ou plan chargé ; dest : voxel d'arrivée ; chemin_monde : sauvegarde (world*.ksd, LECTURE).
    Coffres pris : ceux de la base où arrive le plan (sinon de toutes les bases). Ce qu'on prend (déjà fabriqué
    d'abord, puis matières premières) est décidé sur la sauvegarde, comme « Appliquer » ; le MOD vérifie EN DIRECT
    dans les coffres : s'il en manque, il ne colle rien et ne retire rien (message « ressources manquantes… »).
    F9 rend les ressources. -> (section FFRES1 à passer à convertir(…, ressources=…), résumé dict).
    Lève RuntimeError si une ressource manquante n'a pas de nom d'objet connu (rien à demander au mod)."""
    import collections
    import carte_base
    import inventaire
    import ressources as rs
    pl = vs.plans.load(plan) if isinstance(plan, str) else plan
    zs = carte_base.zones(chemin_monde)
    pos_m = tuple(c / 2 for c in dest)
    z = carte_base.zone_de(zs, pos_m)
    choisies = [x for x in zs if x[0] == z] if z is not None else zs
    if not choisies:
        raise RuntimeError("aucune base dans ce monde : pas de coffres où prendre les ressources")
    noms_z = {x[0] for x in choisies}
    stock, types = collections.Counter(), set()
    for c in inventaire.coffres(chemin_monde):
        types.add(c['item'])                      # types de coffres du monde entier (jamais « tout objet »)
        if carte_base.zone_de(zs, c['pos']) in noms_z:
            for n, q in c['objets']:
                stock[n] += q
    if not types:
        raise RuntimeError("aucun coffre dans ce monde : pas de ressources à prendre")
    pris, manque = rs.a_retirer(pl, stock)
    par_nom = collections.defaultdict(list)
    for iid, n in rs.donnees()['noms'].items():
        if str(iid).isdigit():
            par_nom[n].append(int(iid))
    besoins, inconnus = [], []
    for n, q in pris.items():
        if par_nom.get(n):
            besoins.append((q, n, sorted(par_nom[n])))
        else:
            inconnus.append(f'{q} {n}')
    for n, q in manque.items():          # manquants selon la sauvegarde (en retard) : le mod revérifie EN DIRECT
        ids = set()
        for iid in par_nom.get(n, []):   # « au choix » : les équivalents comptent aussi (ex. toutes les bûches)
            for n2 in rs._equivalents(str(iid), n):
                ids.update(par_nom.get(n2, []))
        if ids:
            besoins.append((q, n, sorted(ids)))
        else:
            inconnus.append(f'{q} {n}')
    try:                                  # 25/11 : vrai nom de la base (appli > autel de flamme > « Base 6 »)
        import fenetre_inventaire
        nom_b = fenetre_inventaire.nom_base(os.path.splitext(os.path.basename(chemin_monde))[0], z,
                                            chemin_monde) if z else 'toutes les bases'
    except Exception:
        nom_b = z or 'toutes les bases'
    if inconnus:
        raise RuntimeError(f'il manque dans les coffres de {nom_b} (sauvegarde) : ' + ', '.join(inconnus))
    boites = [(mn[0] / 2, -1000.0, mn[2] / 2, mx[0] / 2, 5000.0, mx[2] / 2) for _n, mn, mx in choisies]
    resume = {'base': z, 'nom_base': nom_b, 'pris': pris, 'manque_sauvegarde': manque, 'types_coffres': len(types)}
    if besoins:
        log(f'ressources à prendre dans les coffres ({nom_b}) : ' +
            ', '.join(f'{q} {n}' for q, n, _i in besoins))
    return (octets_ressources(besoins, boites, sorted(types)) if besoins else b''), resume


def annuler(dossier=DOSSIER_FF, log=print):
    # « annuler-annuler-… » = état d'avant une annulation (sert à refaire) : on ne remonte pas dessus.
    liste = sorted((f for f in glob.glob(os.path.join(dossier, 'annulation', 'annuler-*.ffp'))
                    if not os.path.basename(f).startswith('annuler-annuler-')), key=os.path.getmtime)
    if not liste:
        raise SystemExit('Aucun collage à annuler.')
    dernier = liste[-1]
    nom = os.path.splitext(os.path.basename(dernier))[0]
    cmd = os.path.join(dossier, 'commandes')
    os.makedirs(cmd, exist_ok=True)
    shutil.copyfile(dernier, os.path.join(cmd, nom + '.ffp.tmp'))
    os.replace(os.path.join(cmd, nom + '.ffp.tmp'), os.path.join(cmd, nom + '.ffp'))
    os.replace(dernier, dernier + '.utilise')   # le prochain --annuler remonte d'un cran
    log(f'Annulation envoyée : {nom}')
    return nom


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('plan', nargs='?')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--ici', action='store_true')
    g.add_argument('--dest', nargs=3, type=int)
    g.add_argument('--annuler', action='store_true')
    ap.add_argument('--rotation', type=int, default=0, choices=(0, 90, 180, 270))
    ap.add_argument('--nom')
    ap.add_argument('--vide', action='store_true')
    ap.add_argument('--objets', action='store_true', help='poser aussi les objets du plan')
    ap.add_argument('--pieces', action='store_true', help='poser aussi les pièces de toit (mod du 25/11)')
    ap.add_argument('--ressources', metavar='MONDE.ksd',
                    help='26/11 : prendre les ressources du plan dans les coffres (en direct ; F9 les rend)')
    ap.add_argument('--sans-attente', action='store_true')
    ap.add_argument('-o', '--dossier', default=DOSSIER_FF)
    a = ap.parse_args()
    if a.annuler:
        nom = annuler(a.dossier)
    else:
        if not a.plan or not (a.ici or a.dest):
            ap.error('donner un plan et --ici ou --dest X Y Z (ou --annuler)')
        dest = a.dest or lire_visee()
        sec = retirer_ressources(a.plan, dest, a.ressources)[0] if a.ressources else b''
        nom = convertir(a.plan, dest, a.rotation // 90, a.nom, a.vide, a.dossier, objets=a.objets, pieces=a.pieces,
                        ressources=sec)
    if not a.sans_attente:
        r = attendre_resultat(nom, a.dossier)
        if r:
            print('Résultat du mod :', r)


if __name__ == '__main__':
    main()
