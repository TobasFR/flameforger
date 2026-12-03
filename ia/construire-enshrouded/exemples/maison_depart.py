"""Maison de départ (« Starter House ») d'après une image. py constructions/maison_depart.py
v2 : VRAIS TOITS DU JEU (pièces « pan droit » posées par batir.pan_toit : ligne de voxels de 1 d'épaisseur + pièce
de construction, décodés sur les toits posés en jeu) au lieu des escaliers de cubes pleins.
Lecture (SILHOUETTE D'ABORD, puis les 4 côtés) — façade = sud (y petit), vue de la photo : depuis le sud-ouest.
  Silhouette : maison en L, deux toits « ^ » à 45° en chaume foncé :
    - aile GAUCHE (ouest) : pignon tourné vers l'avant (faîtage avant-arrière), pignon en planches horizontales
      avec une petite fenêtre, bande de pierres sous le pignon ;
    - aile DROITE (est) : faîtage gauche-droite, son pignon (avec fenêtre) sur le côté est ; même hauteur de faîtage,
      les toits se rejoignent en noue.
  Côtés : aile gauche avant = porte au centre (auvent, 2 torches), 2 fenêtres à auvent, véranda devant ;
    aile droite avant = mur de rondins PLEIN ; côté est = 1 fenêtre + passerelle en bois ;
    côtés ouest / arrière : non visibles (1 fenêtre à l'ouest, arrière plein).
  Matériaux : rondins + poteaux (« Bloc de bois brut »), piliers de pierres rondes (« Bloc de pierre de silex brut »)
    du sol au haut des murs, maison SURÉLEVÉE (~1,5 m), pignons en planches (« Bloc de bois raffiné »).
  Véranda : plancher en bois, piliers de pierre bas avec une bougie, rambardes entre les piliers, escalier de pierre.
  Largeurs : 8 m par aile (= pan du jeu de 9 voxels de pente avec 0,5 m de débord de chaque côté)."""
import sys
sys.path.insert(0, 'tools')
import batir  # noqa: E402

b = batir.Chantier('Maison de départ (L, vrais toits en chaume)')
S, N, E, O = b.S, b.N, b.E, b.O
BRUT = b.mat('Bloc de bois brut')
PIERRE = b.mat('Bloc de pierre de silex brut')
PLANCHE = b.mat('Bloc de bois raffiné')
TOIT = b.mat('Bloc de paille goudronnée')
ITEM_TOIT = batir.item_bloc('Bloc de paille goudronnée')

F = 2                      # plancher (cubes z = F, dessus à 1,5 m)
Z0, Z1 = F + 1, F + 8      # murs : 4 m au-dessus du plancher
LX0, LX1, LY0, LY1 = 0, 15, 0, 19      # aile ouest : 8 × 10 m
RX0, RX1, RY0, RY1 = 16, 30, 0, 15     # aile est : 7,5 × 8 m, façade alignée sur l'aile ouest

# ---- planchers, soubassements, murs
b.box(LX0, LX1, LY0, LY1, F, F, PLANCHE)
b.box(RX0, RX1, RY0, RY1, F, F, PLANCHE)
b.murs(LX0, LX1, LY0, LY1, 0, F - 1, BRUT)
b.murs(LX1, RX1, RY0, RY1, 0, F - 1, BRUT)
b.murs(LX0, LX1, LY0, LY1, Z0, Z1, BRUT)
b.murs(LX1, RX1, RY0, RY1, Z0, Z1, BRUT)
b.clear(LX1, LX1, RY0 + 1, RY1 - 1, Z0, Z1)            # passage entre les ailes


def pilier(x, y, z1=Z1, z0=0):
    b.box(x, x + 1, y, y + 1, z0, z1, PIERRE)


for x, y in ((LX0, LY0), (4, LY0), (10, LY0), (LX1 - 1, LY0), (LX0, LY1 - 1), (LX1 - 1, LY1 - 1),
             (RX1 - 1, RY0), (RX1 - 1, RY1 - 1)):
    pilier(x, y)

# ---- VRAIS TOITS : pans du jeu (45°, 9 voxels de pente, 8 de long), bas des pans 1 voxel sous le haut des murs
# aile ouest : faîtage avant-arrière (nord), pans ouest (monte vers l'est, orient 2) et est (orient 0)
for y0 in (LY0 - 2, LY0 + 6, LY0 + 14):                # 3 pièces de 4 m : 1 m de débord devant et derrière
    b.pan_toit(LX0 - 1, y0, Z1, 2, TOIT, ITEM_TOIT)
    b.pan_toit(LX0 + 8, y0, Z1, 0, TOIT, ITEM_TOIT)
# aile est : faîtage est-ouest ; elle part du faîtage de l'aile ouest (noue) ; pans sud (orient 1) et nord (3).
# Les rangées y <= 0 au-dessus de l'aile ouest traverseraient le pignon avant : non écrites (la pièce reste).
devant_pignon = {(x, y, z) for x in range(LX0, LX1 + 1) for y in (RY0 - 1, RY0) for z in range(Z1, Z1 + 10)}
for x0 in (LX0 + 8, LX0 + 16, LX0 + 24):
    b.pan_toit(x0, RY0 - 1, Z1, 1, TOIT, ITEM_TOIT, passer=devant_pignon)
    b.pan_toit(x0, RY0 + 8, Z1, 3, TOIT, ITEM_TOIT)

# ---- pignons : bande de pierres puis planches, sous la ligne du toit
for y in (LY0, LY1):                                   # pignons avant / arrière de l'aile ouest
    for x in range(LX0, LX1 + 1):
        haut = Z1 + 1 + (x - LX0 if x <= LX0 + 7 else LX1 - x)     # voxel de toit au-dessus de cette colonne
        for z in range(Z1 + 1, haut):
            b.put(x, y, z, PIERRE if z == Z1 + 1 else PLANCHE)
for y in range(RY0, RY1 + 1):                          # pignon est de l'aile est
    haut = Z1 + 1 + (y - RY0 if y <= RY0 + 7 else RY1 - y)
    for z in range(Z1 + 1, haut):
        b.put(RX1, y, z, PIERRE if z == Z1 + 1 else PLANCHE)

# ---- ouvertures
b.ouverture(6, 9, LY0, LY0, Z0, Z0 + 4)                # porte (2 × 2,5 m)
for x in (2, 12):                                      # 2 fenêtres de façade (1 × 1,5 m)
    b.ouverture(x, x + 1, LY0, LY0, Z0 + 1, Z0 + 3)
b.ouverture(7, 8, LY0, LY0, Z1 + 3, Z1 + 5)            # fenêtre du pignon avant
b.ouverture(RX1, RX1, 7, 8, Z0 + 1, Z0 + 3)            # côté est
b.ouverture(RX1, RX1, 7, 8, Z1 + 3, Z1 + 5)            # pignon est
b.ouverture(LX0, LX0, 9, 10, Z0 + 1, Z0 + 3)           # côté ouest (non visible)
for x0, x1, z in ((1, 4, Z0 + 4), (11, 14, Z0 + 4), (5, 10, Z0 + 5)):   # auvents de chaume (1 rangée en saillie)
    b.box(x0, x1, LY0 - 1, LY0 - 1, z, z, TOIT)

# ---- véranda (2,5 m) devant l'aile ouest, escalier de pierre à gauche ; passerelle le long du côté est
PY0 = LY0 - 5
b.box(LX0 - 1, LX1 + 1, PY0, LY0 - 1, F, F, PLANCHE)
for x in (LX0 - 1, 4, 10, LX1):                        # piliers bas (1 m au-dessus du plancher)
    pilier(x, PY0, z1=F + 2)
b.escalier(LX0 + 1, PY0 - 3, 0, N, 3, PIERRE, larg=3)
b.box(RX1 + 1, RX1 + 3, RY0, RY1, F, F, PLANCHE)


def cube_libre(est, haut, nord):
    tx, ty, tz = int(est // 0.5), int(nord // 0.5), int(haut // 0.5)
    return min(((xx, yy, zz) for xx in range(tx - 2, tx + 3) for yy in range(ty - 2, ty + 3)
                for zz in range(max(0, tz - 2), tz + 3)
                if (xx, yy, zz) not in b.c and (xx, yy, zz) not in b.objets and (xx, yy, zz) not in b.sens),
               key=lambda p: (p[0] - tx) ** 2 + (p[1] - ty) ** 2 + (p[2] - tz) ** 2)


def poser(nom, est, haut, nord, face=None, quat=None):
    x, y, z = cube_libre(est, haut, nord)
    if face and quat is None:
        quat = batir.quat_incline(lacet={S: 180, N: 0, E: 90, O: 270}[face])
    b.obj(nom, x, y, z, quat=quat, decal=(est - (x * 0.5 + 0.25), haut - z * 0.5, nord - (y * 0.5 + 0.25)))


H = (F + 1) * 0.5                                      # dessus du plancher (m)
poser('Porte en bois brut', 4.0, H, 0.25, face=S)
for x in (1.5, 6.5):
    poser('Cadre de fenêtre en bois', x, H + 0.5, 0.25, face=S)
poser('Cadre de fenêtre en bois', 4.0, (Z1 + 3) * 0.5, 0.25, face=S)
poser('Cadre de fenêtre en bois', (RX1 + 0.5) * 0.5, H + 0.5, 4.0, face=E)
poser('Cadre de fenêtre en bois', (RX1 + 0.5) * 0.5, (Z1 + 3) * 0.5, 4.0, face=E)
poser('Cadre de fenêtre en bois', 0.25, H + 0.5, 5.0, face=O)
for x in (2.75, 5.25):                                 # torches sur les piliers de part et d'autre de la porte
    poser('Torche murale', x, H + 1.6, -0.05, face=S)
for x in (0.0, 2.5, 5.5, 8.0):                         # bougies sur les piliers de la véranda
    poser('Bougie', x, (F + 3) * 0.5, PY0 * 0.5 + 0.5)
for x in (4.0, 6.75):                                  # rambardes entre les piliers de l'avant
    poser('Barrière en bois de qualité', x, H, PY0 * 0.5 + 0.5, face=S)
poser('Barrière en bois de qualité', -0.25, H, -1.0, face=O)
poser('Barrière en bois de qualité', 8.25, H, -1.0, face=E)

pl = b.construire('maison_depart', categorie='Maisons', icone='🏡')
print('pièces de toit :', len(pl.get('pieces', [])))
