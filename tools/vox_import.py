"""MagicaVoxel (.vox) <-> plan Enshrouded (.ecplan).

Lecture : chunks MAIN / SIZE + XYZI (un ou plusieurs modèles) / RGBA (palette) / nTRN + nGRP + nSHP (scène :
position des modèles). Axes : MagicaVoxel x (droite) = est (x du jeu), y (fond) = nord (z du jeu), z (haut) = haut
(y du jeu) -> aucune inversion (même sens de rotation que dans le jeu).
Couleur -> matériau : couleur exacte de la palette Enshrouded (fichier palette_enshrouded.vox), sinon matériau de
couleur la plus proche.
Échelle : 1 cube MagicaVoxel = `scale` voxels du jeu par côté (1 = 0,5 m, 2 = 1 m).

Usage :
  py tools/vox_import.py maison.vox [--nom "Ma maison"] [--echelle 2] [--sortie dossier]
  py tools/vox_import.py --palette palette_enshrouded.vox      (fichier modèle avec les couleurs des matériaux)
"""
import argparse
import base64
import datetime
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plans  # noqa: E402

# couleurs 1 à 7 fixes (modèles déjà faits), puis tous les autres matériaux du jeu (noms_jeu.materials())
FIXED = [
    ('add9b90304d7b346ae972dc40e1677fd', (155, 107, 63)),     # bois brut
    ('13cb9f16d4a13d468a3c8f97ee491e7a', (194, 104, 63)),     # briques cuites
    ('e86509bf22b40346a0bb97f5553f3c34', (159, 163, 166)),    # pierres brutes
    ('4191bf194f363d44846f8ef72e2c8629', (74, 79, 87)),       # toit en tuiles goudronnées
    ('20bec789463a2d488668fdc3217f44db', (185, 162, 122)),    # bloc calcaire (clair)
    ('c22a12d054e7466da4f68ef1e3844253', (111, 143, 78)),     # terre
    ('d756f3328b1d488fb78a78a7c6270ae9', (138, 138, 134)),    # pierre (roche)
]
KEYWORD_COLORS = [   # premier mot-clé trouvé dans le nom français
    ('luminescent blanc', (240, 240, 228)), ('luminescent jaune', (240, 220, 90)),
    ('luminescent vert', (120, 230, 120)), ('lumineu', (150, 225, 235)), ('luminescent', (180, 230, 240)),
    ('lumière étoilée', (200, 210, 255)), ('or des', (230, 190, 60)), ("d'or", (235, 200, 70)),
    ('cuivre', (184, 115, 51)), ('bronze', (160, 110, 60)), ('en fer', (110, 110, 118)), ('métal', (140, 140, 152)),
    ('obsidienne', (40, 30, 52)), ("d'os", (225, 215, 190)), ('ectoplasme', (140, 230, 200)),
    ('marbre rouge', (170, 60, 60)), ('tapis rouge', (180, 30, 40)), ('paille', (210, 180, 90)),
    ('goudronn', (66, 58, 50)), ('feuilles de palmier', (110, 140, 60)), ('fibre végétale', (125, 130, 62)),
    ('feuillage', (70, 130, 50)), ('mousse', (90, 130, 60)), ('champignon', (200, 170, 180)),
    ('mycélium', (150, 110, 160)), ('tuiles', (150, 72, 52)), ('bardeaux', (128, 96, 80)), ('toit', (110, 80, 70)),
    ('granit', (150, 140, 146)), ('basalte', (60, 60, 66)), ('cendre', (80, 70, 70)), ('grès', (205, 170, 120)),
    ('calcaire', (220, 210, 185)), ('brique', (194, 104, 63)), ('bambou', (190, 170, 100)),
    ('conifère', (120, 80, 45)), ('palmier', (170, 130, 80)), ('bois', (155, 107, 63)), ('écorce', (90, 65, 45)),
    ('duramen', (110, 70, 40)), ('neige', (240, 245, 250)), ('glace', (180, 220, 240)), ('sable', (220, 200, 150)),
    ('agricole', (90, 70, 50)), ('terre', (111, 90, 60)), ('boue', (80, 70, 55)), ('décombres', (120, 115, 105)),
    ('route', (130, 125, 115)), ('drak', (100, 90, 80)), ('désert', (210, 180, 130)), ('anciens', (170, 170, 150)),
    ('pierre', (159, 163, 166)),
]


def _guess_color(name, guid):
    n = name.lower().replace('’', "'")
    for k, c in KEYWORD_COLORS:
        if k in n:
            return c
    h = int(guid[:6], 16)
    return (80 + h % 150, 80 + (h >> 8) % 150, 80 + (h >> 16) % 150)


def _materials():
    """[(nom, guid, (r, g, b), plein)] ; index de palette = position + 1 ; couleurs toutes différentes"""
    try:
        import noms_jeu
        db = noms_jeu.materials()
    except Exception:
        db = {}
    out, seen = [], set()

    def add(g, rgb):
        info = db.get(g, {})
        base, rgb, n = tuple(rgb), tuple(rgb), 0
        while rgb in seen:                       # chaque couleur doit être unique : on varie la clarté, pas la teinte
            n += 1
            f = 1 + 0.08 * ((n + 1) // 2) * (1 if n % 2 else -1)
            rgb = tuple(min(255, max(0, int(c * f) + (n // 12))) for c in base)
        seen.add(rgb)
        out.append((info.get('nom', g[:8]), g, rgb, not info.get('construction', False)))
    for g, rgb in FIXED:
        add(g, rgb)
    fixed = {g for g, _ in FIXED}
    rest = sorted((g for g in db if g not in fixed), key=lambda g: (not db[g]['construction'], db[g]['nom']))
    for g in rest[:255 - len(out)]:
        add(g, _guess_color(db[g]['nom'], g))
    return out


MATERIALS = _materials()


# ---------------------------------------------------------------- objets fabriqués (jamais posés dans le monde)
# Décor simple : section 18a91d40, rest = 01 + itemId (u32 LE) de l'ItemInfo de même nom (validé en jeu le
# 18/11/2026). Les autres types (lumières, coffres, artisanat, animaux…) ont des données en plus : liste blanche.
SIMPLE_SECTION = '18a91d40'
SIMPLE_ROT = '0000004080'          # rotation de l'exemplaire de Banc (seul l'octet d'échelle 0x80 sert)
THEMES = [   # (nom de palette, mots du nom)
    ('mobilier', r'\btable|chaise|tabouret|\bbanc|bancs\b|buffet|canapé|fauteuil|étagère|bureau|comptoir|'
                 r'séparateur|sous-verre|paillasson|tapis'),
    ('murs_bannieres', r'bannière|emblème|enseigne|auvent|bâche|cadre de fenêtre|fenêtre en bambou|'
                       r'fenêtre haute|chaîne de plafond|entretoise'),
    ('pierre_statues', r'statue|colonne|\barc\b|buste|crâne|fossile|ammonite|chondrite|achondrite|mésosidérite|'
                       r'trilobite|gastéropode|dent de requin|couronne|coupe|globe|vase|urne|jarre|cristal|'
                       r'balise de prière|dôme|empreinte'),
    ('rangement_jardin', r'caisse|tonneau|baril|panier|\bsac|chariot|charrue|cage|boîte décorative|\bbol\b|'
                         r'flasque|flacon|fiole|bouilloire|citrouille|arbre décoré|cercueil|coussin pour animal|'
                         r'fleur|plante|bananier|arbuste|buisson|fougère|champignon|rocher|barrière|clôture|'
                         r'palissade|barricade'),
]
_DENY = (r'^plant d|lampe|lanterne|bougie|torche|chandel|lustre|applique|flambeau|brasero|\bfeu|foyer|chemin[ée]e|\bfour\b|'
         r'forge|fonderie|établi|station|atelier|coffre|armoire|cabinet|placard|commode|malle|\bporte|portail|trappe|'
         r'\blit\b|matelas|hamac|semis|graine|pousse|\bbac\b|bac à|pépinière|ruche|mangeoire|gamelle|abreuvoir|nid\b|'
         r'autel|flamme|téléport|cible|mannequin|piège|pompe|puits|cuve|chaudron|distill|brasserie|athanor|creuset|'
         r'centrifugeuse|baratte|métier|rouet|fuseau|moulin|séchoir|séchage|scie|enclume|mortier|tambour|luth|harpe|'
         r'cloche|gong|bouton|commutat|sparkwork|robot|roue à eau|herse|escalier|faux passage|cuisine|bébé|'
         r'capybara|chèvre|cerf|yack|hophare|tatou|navire|rougequeue|moustaches|\bikko\b|bonhomme|baignoire|'
         r'toilette|distributeur|haut fourneau|fontaine|mausolée|bras |présentoir|support')

# « Trophées et divers » : tout le reste (ni THEMES ni _DENY) est un décor simple, sauf les spéciaux ci-dessous
# (validé en jeu le 18/11/2026 sur 31 modèles jamais posés : trophées des 4 rangs, tableau, vaisselle, tombe,
# trône, totem, télescope, échelle, échafaudage, rampe, mur en bois, douche, siphon, vanne, soufflets, laboratoire…).
DIVERS_EXCL = (r'^levier|plaque de pression|trampoline|point d.apparition|roquette|totem de glace|totem électrique|'
               r'misérable creux|paquet de ressources|édition deluxe|précommande|brochette|grillade')
DIVERS_THEMES = [
    ('animaux', r'^pompom|^tyger$|^froufrous$'),
    ('trophees', r'^trophée|pierre tombale|totem|trône|tête à perruque|nain de jardin'),
    ('structures', r'échelle|échafaudage|main courante|rampe|promenade|mur en bois|mât de drapeau|grille|vanne|'
                   r'réservoir|poulie|ancre|panneau|poteau|siphon|douche|évier|plafonnier|suspension|mobile'),
]


# PORTES (portes, doubles portes, portails, trappes, herses, portes de donjon) : comme les lumières, section
# 91d9f3d9 et `01 01 <itemId>` (le jeu recrée son bloc de 4 o) ; fausses portes et cadre de porte : décor simple.
# Validé en jeu le 18/11/2026 sur 53 portes jamais posées (lots essai_portes A, B, C).
DOOR_RX = r'\bportes?\b|portail|trappe|herse|cadre de porte'
DOOR_EXCLUDE = r'porte-|faux passage'
DOOR_SIMPLE = r'fausse porte|cadre de porte'


# FAMILLES SPÉCIALES (validées en jeu le 18/11/2026, lots essai_speciaux S1, S2, F, C3, C1) : testées AVANT _DENY.
# (thème, regex, format) ; format : 'simple' 18a91d40 `01 <id>` ; 'light' 91d9f3d9 `01 01 <id>` ;
# 'store' 18473db2 `01 <id> 03 00` (rangement vide, comme les coffres) ; 'display' 18473db2 `01 <id> 01 00`
# (présentoir / mannequin / mangeoire vide : inventaire version 01, comme les exemplaires du monde) ;
# 'crop' semis 3268c58d `01 03 <id> ff <minuteur i64>` : stade 1 (0 = supprimé en silence par le jeu), minuteur
# négatif d'une camomille du monde -> le jeu fait pousser (stade 2, minuteur positif…) jusqu'au stade final de
# la plante (3 en général, russule 4, citrouille 5). Poser les semis sur du Sol agricole.
# ANIMAUX (validés 18/11/2026, essai_animaux A1 / A2) : section 7d6b8b34, SANS itemId ; enregistrement copié d'une
# chèvre adulte / d'un chevreau du monde, modèle changé ; plans.paste écrit la position float (entites.animal_set_pos).
ANIMAL_SECTION = '7d6b8b34'
ANIMAL_REST = 'be06010000d4674500c0524400d8b6441192cfbacaf3ffffff92cfbacaf3ffffffadae043c9a010000'
ANIMAL_REST_BABY = 'a20400d4694500c0524400b8b6440392cfbacaf3ffffff92cfbacaf3ffffff2b570aa981000000'
CROP_SECTION = '3268c58d'
CROP_TIMER = 'fe33ba2cbbfeffff'    # minuteur d'une camomille mûre du monde (le jeu le réécrit)
SPECIAL_EXCLUDE = r"séchage pour poisson"
SPECIAL = [
    ('animaux', r'^(bébé )?(chèvre commune|chèvre frisée|capybara|cerf fae|hophare|navire à bec rond|'
                r'rougequeue à front blanc|tatou des dunes|yack)$', 'animal'),
    ('animaux', r'^ikko$|^capitaine moustaches$', 'simple'),   # le jeu en fait lui-même des animaux
    ('cultures', r'^semis', 'crop'),
    ('mecanismes', r'levier|bouton|plaque de pression|commutation|zone de déclenchement|bras robotique|'
                   r"trampoline|point d.apparition|roquette|piège|totem de (feu|glace)|totem électrique|"
                   r'misérable creux', 'light'),                     # validés 18/11 (essai_reste L1, T1)
    ('maison', r"mannequin d.entraînement|abreuvoir|almanach|instruments scientifiques|emblème du sang|"
               r'tome du premier|support de culture|autel vukah', 'simple'),   # validés 18/11 (essai_reste D1)        # semis : section 3268c58d, stade 1 (validé 18/11, essai_semis_variantes)
    ('cultures', r'\bbac\b|^plant d', 'simple'),       # bacs, « Plant de … » (validés 18/11, essai_cultures B, P)
    ('rangements', r'^mannequin «|^mangeoire|^support (d.|mural|à)|^présentoir|^gamelle|^ruche', 'display'),
    ('rangements', r'coffre|cabinet|placard|armoire', 'store'),
    ('maison', r'^chemin[ée]e|bol à feu|feu de camp|feu de joie', 'light'),
    ('maison', r'^(grand )?lit\b|^lit |matelas|toilette|baignoire|mortier|^établi( de décoration)?$|empilage|'
               r'décorati|coussin|bonhomme|feuilles de palmier|brouette|nain de jardin avec|miroir|grille de fer|'
               r'support simple|outils de forge|porte-instruments|gong|enfumoir|cruche', 'simple'),
    ('maison', r'escalier|^cuve|fontaine|distributeur|puits|roue à eau|moulin à vent|^station de|baratte|'
               r'torréfacteur|centrifugeuse|mausolée|faux passage|cible', 'simple'),
]


def special_of(name):
    """(thème, format) d'une famille spéciale validée, ou None"""
    import re
    n = _norm_name(name)
    if re.search(SPECIAL_EXCLUDE, n, re.I):
        return None
    return next(((t, k) for t, rx, k in SPECIAL if re.search(rx, n, re.I)), None)


# LUMIÈRES (lanternes, lampes, torches, lustres, braseros, bougies…) : section 91d9f3d9 ; enregistrement fabriqué
# `01 01 <itemId>` (objet seul) : le jeu recrée lui-même son bloc de 4 octets (valeur par exemplaire) — validé en jeu
# le 18/11/2026 sur 11 modèles jamais posés (Lanterne I, Lampe sur pied en acier, Lumière de sol orange I, Petit
# brasero en pierre, Torche murale en bronze, Lampe murale en acier, Lanterne de plafond, Bougie, Applique murale
# orange I, Lustre en bronze, + Lanterne en papier I). NE PAS écrire le bloc à zéro (refus probable).
LIGHT_SECTION = '91d9f3d9'
LIGHT_RX = (r'lanterne|\blampe|bougie|\btorche|chandelier|lustre|applique|flambeau|brasero|lampadaire|'
            r'lumière de sol|^lumière$')
LIGHT_EXCLUDE = r'nain de jardin|racine|éclat|^torche en (cire|résine)'

# ATELIERS : section adef0770 ; état complet obligatoire (le jeu REFUSE `01 <id>` ou `01 <id> 00`), mais il accepte
# un atelier AU REPOS, SANS recette choisie et stock vide, et complète lui-même recette et horloge (validé en jeu le
# 18/11/2026 : Forge, puis les 11 ateliers jamais posés ci-dessous). Les ateliers du monde sont aussi recréés VIDES
# (copier un exemplaire dupliquerait son stock). Pépinière : autre format -> exclue. Four / Chaudron : 2 modèles et
# 2 itemIds chacun, appariés par les fiches ItemInfo -> les 4 validés en jeu le 18/11/2026 (essai_ambigus W).
WORKSHOP_SECTION = 'adef0770'
WORKSHOP_CLOCK = '21bc1ef9f2ffffff'        # horloge par défaut (celle d'une forge du monde ; le jeu la réécrit)
WORKSHOPS = ('Enclume', 'Rouet', 'Athanor', 'Brasserie de café', 'Métier à tisser', 'Métier à filer', 'Distillerie',
             'Établi ancien', 'Cuisine', "Station d'alchimie", 'Haut fourneau',                    # validés jamais posés
             'Forge', 'Fonderie', 'Four à charbon', 'Banc de scie', 'Fuseau', 'Moulins', 'Séchoir',
             'Support de séchage',                                                               # format du monde
             'Four', 'Chaudron',
             'Support de séchage pour poisson', 'Forge de pierres précieuses Positionnable', 'Établi du Sparkwork',
             "Autel d'infusion", 'Creuset',                                     # validés 18/11 (essai_reste W2)
             'Pépinière')                  # format à part : PEP_REST (pépinière du monde, stock vidé ; essai_reste PE)
PEP_REST = ('01884720ab010016000080250000010000000000e2497e37003923f46118f4ffff00000000000000000000'
            '0200')                                       # 2 modèles chacun (appariement ItemInfo)


def workshop_rest(item_hex, clock=WORKSHOP_CLOCK):
    """atelier au repos, sans recette, stock vide : 01 id 00 | 01 | 0 | 00 | 0 | 00 | horloge | 10 × 00 | 02 00"""
    return '01' + item_hex + '00' + '01' + '00000000' + '00' + '00000000' + '00' + clock + '00' * 10 + '0200'


def _norm_name(s):
    return s.replace('\xa0', ' ').replace('’', "'").strip()


def fabricable(log=print):
    """{modèle: {'nom', 'id', 'theme', 'section', 'rest'}} : décors simples et lumières qu'on sait fabriquer sans
    exemplaire (nom de modèle = un seul itemId, boîte non nulle, thème connu)"""
    import collections
    import re
    import struct as _st
    import noms_jeu
    db = noms_jeu.load()
    norm = lambda s: s.replace('\xa0', ' ').strip()   # noqa: E731
    ids = collections.defaultdict(list)
    for i, n in db.get('objets', {}).items():
        ids[norm(n)].append(int(i))
    out = {}
    for g, n in db.get('modeles', {}).items():
        nn = norm(n)
        inf = db.get('modeles_info', {}).get(g) or {}
        mn, mx = inf.get('min'), inf.get('max')
        if not mn or not mx or (all(abs(b - a) < 1e-3 for a, b in zip(mn, mx)) and not nn.startswith('Semis')):
            continue
        if inf.get('cat') in ('Weapons', 'Consumables', 'Ammunition') and not (
                inf.get('cat') == 'Ammunition' and (special_of(nn) or ('', ''))[0] == 'mecanismes'):     # armes, nourriture, pièges
            continue
        # itemId : appariement EXACT de la fiche ItemInfo (modeles_info[g]['ids']) ; plusieurs fiches pour le même
        # modèle -> celle qui porte le même nom ; base ancienne sans 'ids' -> nom unique seulement
        cand = inf.get('ids') or (ids[nn] if len(ids.get(nn, [])) == 1 else [])
        same = [i for i in cand if norm(db['objets'].get(str(i), '')) == nn]
        if len(same) == 1 or len(cand) == 1:
            iid_n = same[0] if len(same) == 1 else cand[0]
        elif inf.get('ids'):     # plusieurs fiches (même nom ou non) pour ce modèle : la 1re (validé en jeu 18/11)
            iid_n = (same or cand)[0]
        else:
            continue
        th = theme_of(nn)
        if not th:
            continue
        ids[nn] = [iid_n]
        iid = _st.pack('<I', iid_n).hex()
        if th == 'ateliers':
            out[g] = {'nom': n, 'id': ids[nn][0], 'theme': th, 'section': WORKSHOP_SECTION,
                      'rest': PEP_REST if nn == 'Pépinière' else workshop_rest(iid)}
            continue
        sp = special_of(nn) if th in ('maison', 'rangements', 'cultures', 'animaux', 'mecanismes') else None
        if sp and sp[1] == 'animal':
            out[g] = {'nom': n, 'id': ids[nn][0], 'theme': th, 'section': ANIMAL_SECTION,
                      'rest': ANIMAL_REST_BABY if nn.startswith('Bébé') else ANIMAL_REST}
            continue
        if sp and sp[1] == 'crop':
            out[g] = {'nom': n, 'id': ids[nn][0], 'theme': th, 'section': CROP_SECTION,
                      'rest': '0103' + iid + 'ff' + CROP_TIMER}
            continue
        if sp and sp[1] in ('store', 'display'):
            out[g] = {'nom': n, 'id': ids[nn][0], 'theme': th, 'section': CHEST_SECTION,
                      'rest': '01' + iid + ('0300' if sp[1] == 'store' else '0100')}
            continue
        light = (th == 'eclairage' or (th == 'portes' and not re.search(DOOR_SIMPLE, nn, re.I))
                 or (sp is not None and sp[1] == 'light'))
        out[g] = {'nom': n, 'id': ids[nn][0], 'theme': th,
                  'section': LIGHT_SECTION if light else SIMPLE_SECTION,
                  'rest': ('0101' if light else '01') + iid}
    return out


def theme_of(name):
    """thème de palette d'un objet (None = ni décor simple sûr, ni lumière)"""
    import re
    n = name.replace('\xa0', ' ').strip()
    if _norm_name(n) in WORKSHOPS:
        return 'ateliers'
    if re.search(LIGHT_RX, n, re.I) and not re.search(LIGHT_EXCLUDE, n, re.I):
        return 'eclairage'
    if re.search(DOOR_RX, n, re.I) and not re.search(DOOR_EXCLUDE, n, re.I):
        return 'portes'
    if re.search(_DENY, n, re.I):               # familles spéciales : seulement pour les noms de la liste noire
        sp = special_of(n)
        return sp[0] if sp else None
    th = next((t for t, k in THEMES if re.search(k, n, re.I)), None)
    if th:
        return th
    if re.search(DIVERS_EXCL, n, re.I):          # spéciaux : seulement les familles validées
        sp = special_of(n)
        return sp[0] if sp else None
    return next((t for t, k in DIVERS_THEMES if re.search(k, n, re.I)), 'divers')


def add_fabricated(cat, log=print):
    """ajoute au catalogue les décors simples et lumières absents du monde (marqués 'fabrique')"""
    n = 0
    for g, f in fabricable(log).items():
        # ateliers et rangements / présentoirs (section des coffres) du monde : remplacés par la version fabriquée
        # VIDE validée (pas de stock copié ; et un exemplaire mal découpé du monde ne peut pas se propager)
        if g in cat and f['theme'] != 'ateliers' and not (
                f['section'] == CHEST_SECTION and cat[g]['ex'].get('rest') != f['rest']):
            continue
        old = cat.get(g)
        cat[g] = {'nom': f['nom'], 'n': old['n'] if old else 0, 'plein': False, 'fabrique': True, 'theme': f['theme'],
                  'ex': {'u': [0, 0, 0], 'rot': old['ex']['rot'] if old else SIMPLE_ROT, 'template': g,
                         'section': f['section'], 'rest': f['rest']}}
        n += 1
    return n


CHEST_SECTION = '18473db2'
CHESTS = {   # coffres fabriqués VIDES : rest = 01 + itemId + inventaire « 03 00 » (0 objet)
    '2fa35b95ea084d41bd98ac75990aef04': ('Petit coffre magique', '517714f1'),
    '2b8d25353e39044d9392bd990be5ae61': ('Coffre magique de taille moyenne', '5f2dd992'),
    'f12592431d195c41a335013419b202e7': ('Grand coffre magique', '12c66adb'),
    '90a8ba652a024b459cb7b92cb8c06cd4': ('Petit coffre', 'a876c00c'),
    '8a7dddb0691e1845b52fe94cfa769ebc': ('Coffre moyen', '26ac19d9'),
    'a9d6ebbd599e654cb056ad0070db97dc': ('Grand coffre', 'f1e9a0fa'),
}


def add_chests(cat):
    """coffres vides fabriqués (remplace aussi un exemplaire seulement plein du catalogue)"""
    n = 0
    for g, (nom, iid) in CHESTS.items():
        c = cat.get(g)
        if c and not c['plein']:
            continue
        rot = c['ex']['rot'] if c else SIMPLE_ROT
        cat[g] = {'nom': nom, 'n': c['n'] if c else 0, 'plein': False, 'fabrique': True, 'theme': None,
                  'ex': {'u': [0, 0, 0], 'rot': rot, 'template': g, 'section': CHEST_SECTION,
                         'rest': '01' + iid + '0300'}}
        n += 1
    return n


DIR_COLOR = (255, 0, 255)          # cube « sens » : collé à un cube d'objet, du côté où l'objet regarde
MAX_OBJECTS = 255 - len(MATERIALS) - 1


def _entity_examples_from_save(data):
    import entites
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
    for sec in ec.sections:
        for g in sec['groups']:
            if g['special']:
                continue
            for r in g['records']:
                if entites.has_own_float_position(g['cell'], r):
                    continue
                yield {'u': [0, 0, 0], 'rot': bytes(r[8:13]).hex(),
                       'template': ec.templates[entites.template_index(r)].hex(),
                       'section': sec['hash'].hex(), 'rest': bytes(r[15:]).hex()}


def object_catalog(save_data=None, plan_dir=None, log=print, fabricated=True):
    """{modèle: {'nom', 'ex': entité exemple, 'n': nombre vu, 'plein': coffre non vide seulement}} :
    objets existant déjà dans le monde ou dans les plans (on sait les recopier, pas les inventer)"""
    import glob
    import noms_jeu
    import vue3d
    examples = []
    if plan_dir:
        for f in glob.glob(os.path.join(plan_dir, '*.ecplan')):
            try:
                examples += plans.load(f).get('entities', [])
            except Exception:
                pass
    if save_data:
        try:
            examples += list(_entity_examples_from_save(save_data))
        except Exception as e:      # noqa: BLE001
            log(f'objets du monde illisibles : {e}')
    cat = {}
    for e in examples:
        t = e['template']
        nom = noms_jeu.template_name(t)
        if not nom:
            continue
        try:
            info = vue3d.entity_info(e)
        except Exception:
            continue
        full = bool(info.get('items'))
        c = cat.get(t)
        if c is None:
            cat[t] = {'nom': nom, 'ex': e, 'n': 1, 'plein': full}
        else:
            c['n'] += 1
            if c['plein'] and not full:          # on préfère un exemplaire vide (coffres)
                c['ex'], c['plein'] = e, False
    if fabricated:                                # + décors simples fabriqués (jamais posés)
        try:
            add_fabricated(cat, log)
            add_chests(cat)
        except Exception as e:      # noqa: BLE001
            log(f'décors fabriqués indisponibles : {e}')
    return cat


def object_color(tpl, taken):
    import hashlib
    h = hashlib.md5(tpl.encode()).digest()
    rgb = (h[0], h[1], h[2])
    while rgb in taken or rgb == DIR_COLOR:
        rgb = ((rgb[0] + 11) % 256, (rgb[1] + 3) % 256, rgb[2])
    taken.add(rgb)
    return rgb


def object_colors(catalog):
    """{(r, g, b): modèle} pour TOUT le catalogue (couleurs stables : dérivées du GUID du modèle)"""
    taken = {m[2] for m in MATERIALS}
    return {object_color(t, taken): t for t in sorted(catalog)}


def _chunks(d, pos, end):
    while pos < end:
        cid, n, m = d[pos:pos + 4].decode('ascii', 'replace'), *struct.unpack_from('<II', d, pos + 4)
        yield cid, d[pos + 12:pos + 12 + n], pos + 12 + n, pos + 12 + n + m
        pos += 12 + n + m


def _dict(b, p):
    n, = struct.unpack_from('<I', b, p)
    p += 4
    out = {}
    for _ in range(n):
        out_k = []
        for _ in range(2):
            ln, = struct.unpack_from('<I', b, p)
            out_k.append(b[p + 4:p + 4 + ln].decode('utf-8', 'replace'))
            p += 4 + ln
        out[out_k[0]] = out_k[1]
    return out, p


def read_vox(path, with_origin=False):
    """[(x, y, z, index couleur)] en coordonnées MagicaVoxel (z en haut), palette {index: (r, g, b)}"""
    d = open(path, 'rb').read()
    if d[:4] != b'VOX ':
        raise ValueError("ce n'est pas un fichier MagicaVoxel (.vox)")
    cid, _, cstart, cend = next(_chunks(d, 8, len(d)))
    if cid != 'MAIN':
        raise ValueError('fichier .vox inattendu (pas de MAIN)')
    models, size, palette, nodes = [], None, None, {}
    for cid, c, _, _ in _chunks(d, cstart, cend):
        if cid == 'SIZE':
            size = struct.unpack_from('<III', c)
        elif cid == 'XYZI':
            n, = struct.unpack_from('<I', c)
            models.append((size, [tuple(c[4 + 4 * i:8 + 4 * i]) for i in range(n)]))
        elif cid == 'RGBA':
            palette = {i + 1: tuple(c[4 * i:4 * i + 3]) for i in range(255)}
        elif cid in ('nTRN', 'nGRP', 'nSHP'):
            nid, = struct.unpack_from('<I', c)
            _, p = _dict(c, 4)
            if cid == 'nTRN':
                child, _r, _l, nf = struct.unpack_from('<iiiI', c, p)
                fr, _ = _dict(c, p + 16) if nf else ({}, 0)
                t = tuple(int(v) for v in fr.get('_t', '0 0 0').split())
                nodes[nid] = ('T', child, t)
            elif cid == 'nGRP':
                n, = struct.unpack_from('<I', c, p)
                nodes[nid] = ('G', struct.unpack_from(f'<{n}i', c, p + 4))
            else:
                n, = struct.unpack_from('<I', c, p)
                ids, q = [], p + 4
                for _ in range(n):
                    ids.append(struct.unpack_from('<i', c, q)[0])
                    _, q = _dict(c, q + 4)
                nodes[nid] = ('S', ids)
    if palette is None:            # palette par défaut de MagicaVoxel : on garde l'index (couleur inconnue)
        palette = {}
    placed = []                    # (modèle, translation)
    if nodes and 0 in nodes:
        def walk(nid, off):
            nd = nodes.get(nid)
            if nd is None:
                return
            if nd[0] == 'T':
                walk(nd[1], tuple(a + b for a, b in zip(off, nd[2])))
            elif nd[0] == 'G':
                for ch in nd[1]:
                    walk(ch, off)
            else:
                for mid in nd[1]:
                    placed.append((mid, off))
        walk(0, (0, 0, 0))
    else:
        placed = [(i, (0, 0, 0)) for i in range(len(models))]
    vox = {}
    for mid, (tx, ty, tz) in placed:
        (sx, sy, sz), pts = models[mid]
        for x, y, z, ci in pts:        # MagicaVoxel : la translation donne le centre du modèle
            vox[(x + tx - sx // 2, y + ty - sy // 2, z + tz - sz // 2)] = ci
    # coin (0,0,0) de la boîte du modèle (plus petit sur plusieurs modèles) : point d'ancrage stable
    origin = tuple(min(t[i] - models[m][0][i] // 2 for m, t in placed) for i in range(3)) if placed else (0, 0, 0)
    if with_origin:
        return [(x, y, z, ci) for (x, y, z), ci in vox.items()], palette, origin
    return [(x, y, z, ci) for (x, y, z), ci in vox.items()], palette


def material_for(rgb):
    if rgb is None:
        return MATERIALS[0]
    for m in MATERIALS:
        if m[2] == tuple(rgb):
            return m
    return min(MATERIALS, key=lambda m: sum((a - b) ** 2 for a, b in zip(m[2], rgb)))


def to_plan(path, name=None, scale=1, log=print, catalog=None):
    import math
    import transform
    pts, palette, origin = read_vox(path, with_origin=True)
    if not pts:
        raise ValueError('le fichier ne contient aucun cube')
    mn = [min(p[i] for p in pts) for i in range(3)]
    # MagicaVoxel (x, y, z haut) -> jeu (x est, y haut, z nord)
    cubes = {(x - mn[0], z - mn[2], y - mn[1]): ci for x, y, z, ci in pts}
    by_color = object_colors(catalog) if catalog else {}
    dirs, objs = set(), {}
    for p_, ci in list(cubes.items()):
        rgb = tuple(palette.get(ci, ())) or None
        if rgb == DIR_COLOR:
            dirs.add(p_)
            del cubes[p_]
        elif rgb in by_color:
            objs[p_] = by_color[rgb]
            del cubes[p_]
    entities, skipped = [], []
    for (x, y, z), t in sorted(objs.items()):
        c = catalog[t]
        if c['plein']:
            skipped.append(c['nom'])
            continue
        fwd = next(((dx, dz) for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + dx, y, z + dz) in dirs),
                   (0, -1))                       # sans cube « sens » : l'objet regarde vers le sud
        yaw = math.degrees(math.atan2(fwd[0], fwd[1]))
        q = [0.0, math.sin(math.radians(yaw) / 2), 0.0, math.cos(math.radians(yaw) / 2)]
        ex = c['ex']
        rot = transform.quat_encode(q, bytes.fromhex(ex['rot'])[4]).hex()
        import noms_jeu
        ti = noms_jeu.template_info(t) or {}
        # objet suspendu : accroché sous le bloc du dessus (boîte nulle, ex. semis : posé au sol)
        hang = ti.get('max') is not None and ti['max'][1] <= 0.02 and ti['min'][1] < -0.02
        u = [int((x * scale + scale / 2) * transform.VQ), (y + (1 if hang else 0)) * scale * transform.VQ,
             int((z * scale + scale / 2) * transform.VQ)]
        entities.append({'u': u, 'rot': rot, 'template': t, 'section': ex['section'], 'rest': ex['rest']})
    if not cubes:
        raise ValueError('le modèle ne contient que des objets : il faut au moins un bloc')
    every = list(cubes) + list(objs) + list(dirs)        # la place des objets est vidée au collage
    sx = (max(c[0] for c in every) + 1) * scale
    sy = (max(c[1] for c in every) + 1) * scale
    sz = (max(c[2] for c in every) + 1) * scale
    mats, idx_of, used = {}, {}, {}
    for ci in set(cubes.values()):
        m = material_for(palette.get(ci))
        if m[1] not in idx_of:
            idx_of[m[1]] = len(idx_of) + 1
            mats[str(idx_of[m[1]])] = m[1]
        used[ci] = m
    grid = bytearray(2 * sx * sy * sz)
    for (x, y, z), ci in cubes.items():
        m = used[ci]
        v = (idx_of[m[1]], 255 if m[3] else 0)
        for dx in range(scale):
            for dy in range(scale):
                for dz in range(scale):
                    X, Y, Z = x * scale + dx, y * scale + dy, z * scale + dz
                    i = 2 * (X + sx * (Y + sy * Z))
                    grid[i:i + 2] = bytes(v)
    name = name or os.path.splitext(os.path.basename(path))[0]
    plan = {'format': plans.FORMAT, 'version': 1, 'name': name,
            'date': datetime.datetime.now().isoformat(timespec='seconds'), 'source': 'MagicaVoxel',
            # ancrage = coin 0,0,0 de la BOÎTE du modèle MagicaVoxel, PAS le coin des cubes utilisés : ajouter ou
            # retirer des cubes au bord ne décale plus le collage (« Recoller au même endroit » dérivait)
            'size': [sx, sy, sz], 'anchor': [(origin[0] - mn[0]) * scale, (origin[2] - mn[2]) * scale,
                                               (origin[1] - mn[1]) * scale], 'materials': mats,
            'voxels': base64.b64encode(bytes(grid)).decode(), 'entities': entities, 'pieces': []}
    from collections import Counter
    cnt = Counter(used[ci][0] for ci in cubes.values())
    log(f'« {name} » : {len(cubes)} cubes MagicaVoxel -> {sx / 2:g} × {sy / 2:g} × {sz / 2:g} m '
        f'(1 cube = {scale / 2:g} m) ; matériaux : ' + ', '.join(f'{n} ×{k}' for n, k in cnt.most_common()))
    if entities or skipped:
        oc = Counter(catalog[e['template']]['nom'] for e in entities)
        log(f'{len(entities)} objet(s) : ' + ', '.join(f'{n} ×{k}' for n, k in oc.most_common()))
    if skipped:
        log(f'NON créés (seuls des exemplaires PLEINS existent : pose un exemplaire vide en jeu) : '
            + ', '.join(sorted(set(skipped))))
    if dirs and not entities:
        log('cubes « sens » ignorés : aucun objet à côté')
    return plan


def write_vox(path, cubes, size=None, extra=(), base=None):
    """écrit un .vox : cubes = {(x, y, z MagicaVoxel): index palette} ; palette Enshrouded (index 1..n),
    extra = couleurs suivantes (objets, sens)"""
    if size is None:
        size = tuple(max(c[i] for c in cubes) + 1 for i in range(3))
    xyzi = struct.pack('<I', len(cubes)) + b''.join(struct.pack('<BBBB', *p, ci) for p, ci in cubes.items())
    pal = bytearray()
    cols = [m[2] for m in (MATERIALS if base is None else base)] + list(extra)
    for i in range(256):
        pal += bytes(cols[i] if i < len(cols) else (40, 40, 40)) + b'\xff'

    def chunk(cid, content):
        return cid.encode() + struct.pack('<II', len(content), 0) + content
    body = chunk('SIZE', struct.pack('<III', *size)) + chunk('XYZI', xyzi) + chunk('RGBA', bytes(pal))
    open(path, 'wb').write(b'VOX ' + struct.pack('<I', 150) + b'MAIN' + struct.pack('<II', 0, len(body)) + body)
    return path


def palette_objects(catalog, theme=None):
    """[(modèle, nom, couleur)] des objets mis dans une palette. Sans thème : objets du monde (les plus
    fréquents, MAX_OBJECTS). Avec thème : tous les objets du thème (monde + fabriqués), par nom."""
    cols = object_colors(catalog)
    inv = {t: c for c, t in cols.items()}
    if theme is None:
        top = sorted((t for t, c in catalog.items() if not c['plein'] and (not c.get('fabrique') or t in CHESTS)),
                     key=lambda t: (-catalog[t]['n'], catalog[t]['nom']))[:MAX_OBJECTS]
    else:
        top = sorted((t for t, c in catalog.items() if not c['plein'] and theme_of(c['nom']) == theme),
                     key=lambda t: catalog[t]['nom'].lower())[:255 - len(CONSTRUCTION) - 1]
    return [(t, catalog[t]['nom'], inv[t]) for t in top]


CONSTRUCTION = [m for m in MATERIALS if not m[3]]
THEME_TITLES = {'mobilier': 'Mobilier (tables, chaises, bancs, buffets, canapés, séparateurs, tapis…)',
                'murs_bannieres': 'Murs et bannières (bannières, emblèmes, cadres de fenêtre, auvents…)',
                'pierre_statues': 'Pierre et statues (statues, colonnes, arcs, vases, urnes, fossiles, trophées…)',
                'rangement_jardin': 'Rangement et jardin (caisses, tonneaux, paniers, fleurs, plantes, barrières…)',
                'eclairage': 'Éclairage (lanternes, lampes, torches, appliques, lustres, braseros, bougies…)',
                'ateliers': 'Ateliers (forge, enclume, haut fourneau, métiers, cuisine, alchimie… posés VIDES)',
                'trophees': 'Trophées (monstres en normal / bronze / fer / or, trônes, totems, tombes, nains…)',
                'structures': 'Structures et salle d\'eau (échelles, échafaudages, rampes, mâts, éviers, douches, '
                              'suspensions…)',
                'mecanismes': 'Mécanismes et défenses (leviers, boutons, plaque de pression, Sparkwork, trampolines, '
                              "point d'apparition, roquettes, pièges, totems)",
                'animaux': 'Animaux (chèvres, capybaras, cerfs Fae, yacks, hophares, tatous, oiseaux, leurs bébés, '
                           'animaux de compagnie) — prévoir un enclos',
                'cultures': 'Cultures (semis à poser sur du Sol agricole : ils poussent ; bacs à plantes, plants…)',
                'maison': 'Maison et cour (lits, toilettes, baignoires, cheminées, escaliers, fontaines, puits, '
                          'roues à eau, établis, mortiers, coussins…)',
                'rangements': 'Rangements et présentoirs (cabinets, placards, armoires, coffres, mannequins, '
                              "supports d'armes, présentoirs, mangeoires) — posés VIDES",
                'portes': 'Portes (portes, doubles portes, portes rondes, portails, trappes, herses, portes de '
                          'donjon, fausses portes…)',
                'divers': 'Divers (vaisselle, tableaux, livres, télescopes, microscopes, améliorations d\'atelier…)'}


def write_palette(path, catalog=None, theme=None):
    """modèle : un cube par matériau puis par objet, rangées de 10 + cube « sens » ;
    légende texte (même nom, .txt) : numéro de couleur -> matériau / objet.
    theme : palette d'objets d'un thème (matériaux de construction seulement, pour faire de la place)"""
    mats = MATERIALS if theme is None else CONSTRUCTION
    objs = palette_objects(catalog, theme) if catalog else []
    extra = [o[2] for o in objs] + ([DIR_COLOR] if objs else [])
    cubes = {}
    n_all = len(mats) + len(extra)
    for i in range(n_all):
        row = i // 10 + (2 if i >= len(mats) else 0)        # les objets un peu plus loin
        cubes[(2 * (i % 10), 2 * row, 0)] = i + 1
    write_vox(path, cubes, extra=extra, base=mats)
    lines = ['Palette Enshrouded pour MagicaVoxel : numéro de couleur -> matériau ou objet du jeu'
             + (f' — {THEME_TITLES.get(theme, theme)}' if theme else ''),
             '(dans le modèle : rangées de 10 cubes, en partant du coin avant gauche)',
             "Astuce : n'importe quelle couleur de n'importe quelle palette marche dans n'importe quel modèle :",
             '  dans MagicaVoxel, choisis une case libre de la palette et tape le code #xxxxxx de la légende.', '']
    cat = None
    for i, (n, g, rgb, terrain) in enumerate(mats):
        c = 'MATÉRIAUX naturels (terrain)' if terrain else 'MATÉRIAUX de construction'
        if (theme is not None or i >= 7) and c != cat:
            lines += ['', '== ' + c + ' ==']
            cat = c
        lines.append(f'{i + 1:3d}  #{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}  {n}')
    if objs:
        if theme is None:
            lines += ['', '== OBJETS (1 cube = 1 objet, posé au sol au centre du cube ; la place autour doit rester libre) ==',
                      "   Ce sont les objets déjà présents dans ton monde ou tes plans : l'appli recopie un exemplaire",
                      '   (les coffres arrivent vides). Refaire la palette après avoir posé de nouveaux objets en jeu.',
                      '   Plus de 400 décors en plus : palettes palette_mobilier, palette_murs_bannieres,',
                      '   palette_pierre_statues, palette_rangement_jardin.']
        else:
            lines += ['', '== OBJETS (1 cube = 1 objet, posé au sol au centre du cube ; la place autour doit rester libre) ==',
                      "   Décors simples fabriqués par l'appli : pas besoin de les avoir déjà posés en jeu."]
            if theme == 'ateliers':
                lines += ['   Ateliers posés VIDES et au repos (le jeu choisit lui-même leur recette) : laisser de la place',
                          '   autour (les plus grands font 3 à 4 m). Validé en jeu sur 12 ateliers (18/11/2026).',
                          '   Four et Chaudron : 2 modèles chacun (taille entre crochets). Pas possible : Pépinière.']
            if theme == 'eclairage':
                lines += ['   Lumières SUSPENDUES (lustres, lanternes de plafond…) : le cube de la lumière doit être juste',
                          '   SOUS un bloc (plafond, poutre) : elle est accrochée dessous. Lumières MURALES (appliques,',
                          '   torches murales…) : cube collé au mur, cube SENS du côté opposé au mur.',
                          '   Validé en jeu sur 11 modèles (18/11/2026) ; les autres de la même famille suivent le même format.']
        dup = {n for n, k in __import__('collections').Counter(o[1] for o in objs).items() if k > 1}
        for j, (t, n, rgb) in enumerate(objs):
            if n in dup:      # même nom pour plusieurs modèles : taille (largeur × hauteur × profondeur) pour choisir
                import noms_jeu
                ti = noms_jeu.template_info(t) or {}
                if ti.get('min'):
                    n += ' [' + ' × '.join(f'{b - a:.1f}' for a, b in zip(ti['min'], ti['max'])) + ' m]'
            lines.append(f'{len(mats) + j + 1:3d}  #{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}  {n}')
        lines += ['', f"{len(mats) + len(objs) + 1:3d}  #ff00ff  SENS : à coller contre un cube d'objet, du côté où "
                  "l'objet doit regarder (sans lui : vers le sud). Il n'est pas construit."]
    open(os.path.splitext(path)[0] + '.txt', 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    return path


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('vox', nargs='?')
    ap.add_argument('--nom')
    ap.add_argument('--echelle', type=int, default=1, help='voxels du jeu par cube (1 = 0,5 m, 2 = 1 m)')
    ap.add_argument('--sortie', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                     'compagnon', 'plans'))
    ap.add_argument('--palette')
    a = ap.parse_args()
    if a.palette:
        print('palette écrite :', write_palette(a.palette))
        print(len(MATERIALS), 'matériaux, légende :', os.path.splitext(a.palette)[0] + '.txt')
    if a.vox:
        pl = to_plan(a.vox, a.nom, a.echelle)
        os.makedirs(a.sortie, exist_ok=True)
        out = os.path.join(a.sortie, os.path.splitext(os.path.basename(a.vox))[0] + '.ecplan')
        plans.save(pl, out)
        print('plan écrit :', out)
