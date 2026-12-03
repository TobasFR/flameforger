"""Plan .ecplan -> plan ShroudForge (World Editor, format SHROUDFORGE_WORLD_BLUEPRINT_V7), PROJET À PART de l'appli.

Étalonnage du 21/11 (NOTES « ÉTALONNAGE ») : valeur d'une case = (densité << 8) | index du matériau dans la table
des bases (même table dans toutes les zones), cases de 0,5 m, coordonnées = nos coordonnées de voxels.

PAS DE COORDONNÉES À SAISIR : la position ABSOLUE de destination est écrite dans le fichier (décalage du canal
voxel). En jeu, la cible du World Editor reste à ses valeurs par défaut (0, 0, 0) : F9 > World Editor >
« Effacer les marques du curseur » puis « Coller le plan actif ». (Le curseur F5 / F7 de ShroudForge 1.7.9 lit
mal la visée sur le build 26430625, d'où ce détour.)

Limite ShroudForge : 65 536 cases par fichier -> les grands plans sont découpés en morceaux <nom>-1, <nom>-2…,
tous à coller (ordre indifférent). Objets et pièces du plan : PAS encore pris en charge (signalés).

py tools/vers_shroudforge.py <plan.ecplan> --ici            (vise l'endroit en jeu : on lit l'aperçu de construction)
py tools/vers_shroudforge.py <plan.ecplan> --dest X Y Z     (voxel où va le bloc d'ancrage du plan)
   options : --rotation 0|90|180|270, --nom NOM, --vide (l'air du plan efface ce qu'il y a), -o DOSSIER
"""
import argparse
import base64
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plans       # noqa: E402

from chemins import JEU, SAUVEGARDES as _SAUV   # 30/11 : trouvés tout seuls
DOSSIER_SF = os.path.join(JEU, 'shroudforge', 'exports', 'world-editor', 'blueprints')
SAUVEGARDE = os.path.join(_SAUV, 'world0.ksd')
MAX_CASES = 65536
MORCEAU = 40                 # 40 × 40 × 40 = 64 000 cases
ENTETE = 'SHROUDFORGE_WORLD_BLUEPRINT_V7'


def table_materiaux(chemin=SAUVEGARDE):
    """{GUID hex: index} d'après la table des bases d'une sauvegarde (lecture seule)."""
    from ksd import load, zones
    zs = zones(load(chemin))
    t = zs[0].payload[1:1 + 4096]
    return {t[16 * m:16 * m + 16].hex(): m for m in range(256) if any(t[16 * m:16 * m + 16])}


def voxels_places(plan, dest, k, table):
    """{(x, y, z) absolu: valeur ShroudForge} pour les voxels non vides ; + liste des GUID inconnus."""
    sx, sy, sz = plan['size']
    vox = base64.b64decode(plan['voxels'])
    conv, inconnus = {}, []
    for idx, g in plan['materials'].items():
        if g in table:
            conv[int(idx)] = table[g]
        else:
            inconnus.append(g)
    tr = plans.transform_for(plan, tuple(dest), k)
    out = {}
    i = 0
    for z in range(sz):
        for y in range(sy):
            for x in range(sx):
                m, d = vox[2 * i], vox[2 * i + 1]
                i += 1
                if m == 0 or m not in conv:
                    continue
                out[tr.voxel((x, y, z))] = (d << 8) | conv[m]
    return out, inconnus


def morceaux(cases, vide_box=None):
    """découpe la boîte englobante en blocs ≤ MAX_CASES ; ignore les blocs sans voxel."""
    if not cases:
        return []
    lo = [min(p[a] for p in cases) for a in range(3)]
    hi = [max(p[a] for p in cases) for a in range(3)]
    res = []
    for z0 in range(lo[2], hi[2] + 1, MORCEAU):
        for y0 in range(lo[1], hi[1] + 1, MORCEAU):
            for x0 in range(lo[0], hi[0] + 1, MORCEAU):
                a = (x0, y0, z0)
                b = tuple(min(a[i] + MORCEAU - 1, hi[i]) for i in range(3))
                if any(a[0] <= p[0] <= b[0] and a[1] <= p[1] <= b[1] and a[2] <= p[2] <= b[2] for p in cases):
                    res.append((a, b))
    return res


def texte_sfbp(cases, a, b, vide=False):
    sx, sy, sz = (b[i] - a[i] + 1 for i in range(3))
    assert sx * sy * sz <= MAX_CASES
    vals, couv = [], []
    for z in range(a[2], b[2] + 1):
        for y in range(a[1], b[1] + 1):
            for x in range(a[0], b[0] + 1):
                v = cases.get((x, y, z))
                vals.append(v or 0)
                couv.append(2 if v else (1 if vide else 0))
    return '\n'.join([ENTETE, 'y', f'{sx * 0.5:.1f},{sy * 0.5:.1f},{sz * 0.5:.1f}', 'voxel', f'{sx},{sy},{sz}',
                      f'{a[0] * 0.5:.1f},{a[1] * 0.5:.1f},{a[2] * 0.5:.1f}', '0.5,0.5,0.5',
                      ','.join(map(str, vals)), ','.join(map(str, couv)), '0'])


def nom_fichier(nom):
    n = re.sub(r'[^A-Za-z0-9_-]+', '_', nom).strip('_')[:58] or 'plan'
    return n


def convertir(chemin_plan, dest, k=0, nom=None, vide=False, dossier=DOSSIER_SF, table=None, log=print):
    plan = plans.load(chemin_plan)
    table = table or table_materiaux()
    cases, inconnus = voxels_places(plan, dest, k, table)
    if inconnus:
        log(f'⚠ {len(inconnus)} matériau(x) du plan absent(s) de la table du jeu : ignoré(s).')
    n_obj, n_pieces = len(plan.get('entities', [])), len(plan.get('pieces', []))
    if n_obj or n_pieces:
        log(f'⚠ {n_obj} objet(s) et {n_pieces} pièce(s) : pas encore pris en charge (seuls les blocs sont copiés).')
    blocs = morceaux(cases)
    if not blocs:
        raise SystemExit('Le plan ne contient aucun bloc.')
    base = nom_fichier(nom or os.path.splitext(os.path.basename(chemin_plan))[0])
    os.makedirs(dossier, exist_ok=True)
    fichiers = []
    for j, (a, b) in enumerate(blocs, 1):
        f = os.path.join(dossier, (base if len(blocs) == 1 else f'{base}-{j}') + '.sfbp')
        with open(f, 'w', encoding='utf-8', newline='\n') as h:
            h.write(texte_sfbp(cases, a, b, vide))
        fichiers.append(f)
    log(f'{len(cases)} voxels, {len(fichiers)} fichier(s) ShroudForge :')
    for f in fichiers:
        log('   ' + os.path.basename(f))
    return fichiers


def lire_visee(attente=10.0, log=print):
    """voxel où le jeu poserait un bloc (aperçu de construction), lu en mémoire (lecture seule)."""
    import memoire_jeu as mj
    import memoire_curseur as mc
    pid = mj.trouver_pid()
    if not pid:
        raise SystemExit('Le jeu n\'est pas lancé.')
    p = mj.Processus(pid)
    mj.bip('Retourne dans le jeu, marteau en main, vise l\'endroit. Je lis dans dix secondes.')
    time.sleep(attente)
    adr_cam = mj.camera(p, log)
    adr = mc.curseur(p, adr_cam, log=log)
    r = mc.lire_curseur(p, adr) if adr else None
    p.fermer()
    if r is None:
        mj.bip('Je n\'ai pas trouvé la visée.')
        raise SystemExit('Aperçu de construction introuvable (marteau en main, bloc visé ?).')
    mj.bip('C\'est noté.')
    return tuple(int(c) for c in r[2])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('plan')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--ici', action='store_true')
    g.add_argument('--dest', nargs=3, type=int)
    ap.add_argument('--rotation', type=int, default=0, choices=(0, 90, 180, 270))
    ap.add_argument('--nom')
    ap.add_argument('--vide', action='store_true')
    ap.add_argument('-o', '--dossier', default=DOSSIER_SF)
    a = ap.parse_args()
    dest = lire_visee() if a.ici else tuple(a.dest)
    print(f'Destination (voxel du bloc d\'ancrage) : {dest}')
    convertir(a.plan, dest, a.rotation // 90, a.nom, a.vide, a.dossier)
    print('En jeu : F2 -> clique le plan ; F9 > World Editor > « Effacer les marques du curseur » puis '
          '« Coller le plan actif » (un morceau à la fois). Annuler : F4.')


if __name__ == '__main__':
    main()
