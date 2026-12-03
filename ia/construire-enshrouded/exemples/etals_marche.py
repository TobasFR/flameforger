"""Deux étals de marché d'après une photo. Façade = sud (y petit). 1 cube = 0,5 m ; repère en m :
0 = bord ouest / sud du cube 0. py constructions/etals_marche.py
Historique : v1–v2 blocs ; v3 mâts de drapeau (barde) + toit « Mur en bois » penché ; v4 panneaux retournés ;
v5 toits « ^ » (2 pans) ; v7 : étal B ouvert derrière ; v8 : côtés de B bas (1 m), mâts arrière, supports sur pied ; v6 (retour du joueur : « plus fermés, plus de profondeur ») :
  A légumes : plus PROFOND que large (3,5 × 4,5 m), mâts sur les côtés, faîtage avant-arrière, 2 rangées de pans,
    muret de planches à droite et au fond (Mur en bois ENFONCÉ dans le sol : seul le haut dépasse), étagère haute ;
  B armes : 4,5 × 4 m, côtés fermés en planches jusqu'au toit, fond en pignon, 2 rangées de pans, une seule tête ;
  allée de 3 m ; dalle pavée élargie pour contenir TOUS les objets (sinon « Vider la zone » laisse les débords)."""
import math
import sys
sys.path.insert(0, 'tools')
import batir  # noqa: E402

b = batir.Chantier('Étals de marché (légumes et armes)')
S, N, E, O = b.S, b.N, b.E, b.O
PAVE = b.mat('Bloc de route pavée')
PLANCHER = b.mat('Bloc de bois raffiné')
PENTE = 35
TAN = math.tan(math.radians(PENTE))
RUN = 4 * math.cos(math.radians(PENTE))            # largeur horizontale d'un pan (panneau de 4 m)
X0, X1, Y0, Y1 = -5, 33, -4, 12                    # dalle (cubes) : contient tous les débords de toit
b.sol(X0, X1, Y0, Y1, 0, PAVE)


def cube_libre(est, haut, nord):
    """cube d'accroche libre au plus près du point (m), DANS l'emprise de la dalle et sous z 11"""
    tx, ty, tz = int(est // 0.5), int(nord // 0.5), int(haut // 0.5)
    tx, ty, tz = max(X0, min(X1, tx)), max(Y0, min(Y1, ty)), max(1, min(11, tz))
    return min(((xx, yy, zz) for xx in range(tx - 3, tx + 4) for yy in range(ty - 3, ty + 4) for zz in range(1, 12)
                if X0 <= xx <= X1 and Y0 <= yy <= Y1 and (xx, yy, zz) not in b.c and (xx, yy, zz) not in b.objets
                and (xx, yy, zz) not in b.sens),
               key=lambda p: (p[0] - tx) ** 2 + (p[1] - ty) ** 2 + (p[2] - tz) ** 2)


def poser(nom, est, haut, nord, quat=None, face=None):
    """objet dont l'ORIGINE est au point exact (est, haut, nord) en m"""
    x, y, z = cube_libre(est, haut, nord)
    if face and quat is None:                      # orientation : quaternion explicite (le cube SENS serait décalé)
        quat = batir.quat_incline(lacet={S: 180, N: 0, E: 90, O: 270}[face])
    b.obj(nom, x, y, z, quat=quat,
          decal=(est - (x * 0.5 + 0.25), haut - z * 0.5, nord - (y * 0.5 + 0.25)))


Q_E = batir.quat_incline(lacet=180, roulis=90 - PENTE)     # pan est : le haut monte vers l'ouest, planches dessus
Q_O = batir.quat_incline(lacet=0, roulis=-(90 - PENTE))    # pan ouest
Q_LONG_NORD = batir.quat_incline(lacet=0)                  # mur debout, sa longueur le long du nord
Q_LONG_EST = batir.quat_incline(lacet=90)                  # mur debout, sa longueur le long de l'est


def toit(xc, h_faite, rangs, murs=('Mur en bois I', 'Mur en bois II', 'Mur en bois III', 'Mur en bois IV')):
    """toit « ^ » : faîtage au-dessus de xc (m, le long du nord) à h_faite ; une rangée de pans (4 m) par centre
    nord dans `rangs` ; 2e couche 16 cm au-dessus (bouche les jours)"""
    hb = h_faite - RUN * TAN
    for k, nc in enumerate(rangs):
        for c, (dx, q) in enumerate(((RUN, Q_E), (-RUN, Q_O))):
            poser(murs[(k + c) % 4], xc + dx, hb, nc, quat=q)
            poser(murs[(k + c + 2) % 4], xc + dx, hb + 0.16, nc, quat=q)


def h_toit(xc, h_faite, x):
    return h_faite - abs(x - xc) * TAN


def muret(nom, a, b_, haut_visible, sol, long_nord):
    """mur en bois (4 m) debout, ENFONCÉ : seul son haut (haut_visible m) dépasse du sol `sol` ; centre (a, b_)"""
    poser(nom, a, sol + haut_visible - 4.0, b_, quat=Q_LONG_NORD if long_nord else Q_LONG_EST)


SOL = 0.5                                          # dessus de la dalle pavée

# ---------------------------------------------------------------- A : étal des légumes (3,5 × 4,5 m)
AX0, AX1, AY0, AY1 = 0.25, 3.25, 0.15, 4.55        # poteaux (m) : ouest / est, avant / arrière
XA = (AX0 + AX1) / 2
for x in (AX0, AX1):                               # mâts de drapeau sur les côtés (largeur 2,2 m le long du nord)
    poser('Mât de drapeau I', x, SOL, AY0 + 1.1, face=E)
    poser('Mât de drapeau II', x, SOL, AY1 - 1.1, face=E)
HA = SOL + 3.5 + (XA - AX0) * TAN                  # le toit passe sur le haut des mâts (3,5 m)
toit(XA, HA, (AY0 + 1.6, AY1 - 1.6))
muret('Mur en bois III', AX1 + 0.3, (AY0 + AY1) / 2, 1.3, SOL, True)    # muret à droite (est)
muret('Mur en bois I', XA, AY1 + 0.3, 1.5, SOL, False)                 # muret au fond
poser('Comptoir de taverne en bois', XA, SOL, 1.0, face=S)             # comptoir à l'avant
poser('Étagère basse en bois brut', XA, SOL, -0.2, face=S)             # étagère basse devant
poser('Étagère haute en bois brut', XA, SOL, AY1 - 0.4, face=S)        # étagère haute contre le fond
poser("Grande citrouille de Hollow's Eve I", XA + 0.4, SOL + 1.0, 1.0, face=S)
poser('Jarre en bois brut', AX0 + 0.6, SOL + 1.0, 1.0)
poser('Pot en argile I', XA - 0.3, SOL + 1.0, 1.2)
poser('Pot en argile II', XA - 0.3, SOL + 2.0, AY1 - 0.4)
poser('Pot en argile III', XA + 0.5, SOL + 2.0, AY1 - 0.4)
poser('Caisse en bois', XA + 0.7, SOL, -1.1, face=S)
poser('Panier I', XA - 0.6, SOL, -1.0, face=S)
poser('Panier II', AX0 - 0.9, SOL, 0.4, face=S)
poser('Panier III', AX0 - 0.9, SOL, 1.3, face=S)
poser('Lanterne de plafond suspendue', XA, HA - 0.4, AY0 + 0.6)        # pendue sous le faîtage, à l'avant

# ---------------------------------------------------------------- B : étal des armes (4,5 × 4 m), allée de 3 m
BX0 = AX1 + 1.8 + 3.0                              # bord ouest (m) : débord de A (≈ 1,8 m) + allée de 3 m
BX0 = round(BX0 * 2) / 2
BX1 = BX0 + 4.5
BY0, BY1 = 0.0, 4.0
XB = (BX0 + BX1) / 2
cx0, cx1, cy1 = int(BX0 / 0.5), int(BX1 / 0.5) - 1, int(BY1 / 0.5) - 1
b.box(cx0, cx1, 0, cy1, 1, 1, PLANCHER)           # plancher surélevé 0,5 m
b.box(cx0 + 1, cx1 - 1, -1, -1, 1, 1, PLANCHER)   # marche
FL = 1.0                                           # dessus du plancher
for xm, nom in ((XB - 1.1, 'Mât de drapeau II'), (XB + 1.1, 'Mât de drapeau I')):
    poser(nom, xm, FL, BY0 + 0.25, face=S)        # façade : poteaux + fanions (poteaux à XB ±2,2 m)
HB = FL + 3.5 + 2.2 * TAN
for cx in (cx0, cx1):                              # v8 : côtés BAS (1 m, comme la photo), arrière ouvert
    b.box(cx, cx, 1 + 1, cy1, 2, 3, PLANCHER)
for xm, nom in ((XB - 1.1, 'Mât de drapeau I'), (XB + 1.1, 'Mât de drapeau II')):
    poser(nom, xm, FL, BY1 - 0.25, face=S)        # arrière : poteaux (portent le toit, comme à l'avant)
toit(XB, HB, (BY0 + 0.9, BY1 - 0.9), murs=('Mur en bois II', 'Mur en bois I', 'Mur en bois IV', 'Mur en bois III'))
poser('Comptoir de taverne en bois', XB, FL, BY0 + 0.75, face=S)
poser("Support d'armes de mêlée à une main", XB - 1.4, FL, BY1 - 0.8, face=S)   # supports sur pied, au fond
poser('Support à boucliers et à épées', XB, FL, BY1 - 0.8, face=S)
poser("Support d'armes de mêlée à deux mains", XB + 1.4, FL, BY1 - 0.8, face=S)
poser('Lanterne I', XB + 1.2, FL + 1.0, BY0 + 0.75)                    # petite lanterne sur le comptoir
poser('Trophée de Reine des bestioles Déchu', XB, HB - 1.7, BY0 - 0.9, face=S)   # une tête, sous la pointe avant
poser('Caisse en bois', BX1 + 0.7, SOL, 2.5, face=O)

pl = b.construire('etals_marche', categorie='Constructions', icone='🏪')
print('A :', XA, 'm, faîtage', round(HA, 2), '| B :', BX0, '..', BX1, 'm, faîtage', round(HB, 2))
