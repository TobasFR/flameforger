"""Mode « EN JEU » de l'appli compagnon (22/11 : « il faut l'appli mais dans le menu ») : l'appli entière
devient le menu de Flameforger, posée par-dessus le jeu (jeu en fenêtré / sans bordure).

Lancée par notre DLL au démarrage du jeu (flameforger\\config\\menu-jeu.txt -> compagnon.py --en-jeu PID) :
  - INVISIBLE tant qu'on n'appuie pas sur la touche du menu (F10 par défaut) ; aucun plan choisi au départ.
  - F10 (jeu ou appli au 1er plan) : montrer / cacher l'appli ; la souris est libérée, le jeu ne tourne plus la
    caméra ; un clic dans le jeu la cache.
  - F8 (jeu au 1er plan) : colle EN DIRECT (puis le plan est rangé : plus de fantôme ni de raccourcis) (Flameforger) le plan choisi dans l'appli, à la position montrée par le
    fantôme (compagnon/fantome_apercu.json : visée + ancrage + ajustements), sinon là où l'on vise ;
    rotation et « Copier aussi les meubles » de l'appli. F9 : abandonner le plan en cours de placement ; sans
    plan en cours : annuler le dernier collage.
  - Déconnexion du monde (flameforger\\etat-monde.txt écrit par la DLL : session 0) : le plan choisi est oublié.
  - Le jeu fermé : l'appli (et le fantôme qu'elle a lancé) se ferme aussi (sinon Steam reste « Arrêt en cours »).
  - F4 : masquer / réafficher le plan choisi (fantôme caché, sélection gardée ; masqué, F8 ne colle pas).
    Bouton « 🧹 Vider l'appli » (page Plans) : retour à l'état d'un lancement neuf.
Touches réglables (roue crantée ⚙ du bandeau, 22/11) : compagnon/menu_jeu.json {"touche_menu", "touche_coller", "touche_annuler", "touche_masquer"}.
"""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from ctypes import wintypes

import menu_jeu as mj_
import vers_flameforger as vf

RACINE = mj_.RACINE
PID_MENU = os.path.join(RACINE, 'compagnon', 'en_jeu_pid.txt')   # 24/11 : n° de l'appli « menu en jeu »
# 26/11 (demande : « F9 n'abandonne pas le plan choisi dans l'appli ») : l'appli normale qui a un plan / une zone / un
# coffre EN COURS écrit ici son n° -> le menu en jeu (qui n'a pas ce plan) se tait et c'est elle qui répond aux touches
PID_APPLI = os.path.join(RACINE, 'compagnon', 'en_jeu_appli_pid.txt')
u32 = ctypes.windll.user32
u32.GetAncestor.restype = wintypes.HWND                     # 26/11 : bulle seule rendue au jeu (appli)
u32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
GWL_EXSTYLE_, WS_EX_TOOLWINDOW_, WS_EX_APPWINDOW_ = -20, 0x80, 0x40000
DEFAUT = {'touche_menu': 'F10', 'touche_coller': 'F8', 'touche_annuler': 'F9', 'touche_masquer': 'F4',
          'touche_tourner': 'F7', 'touche_zero': 'F5', 'touche_figer': 'F6',
          'touche_prendre_coffre': 'MAJ+X', 'touche_poser_coffre': 'MAJ+V',
          'touche_coffres': 'CTRL+F', 'touche_fabrication': 'F3', 'touche_souris_liste': 'MAJ+F2',
          'touche_aide': 'F2', 'touche_suivis': 'MAJ+F3',
          'touche_vue_haut': 'PAGE PRÉC.', 'touche_vue_bas': 'PAGE SUIV.',
          # 20/12 (demande : « tous les raccourcis réglables ») : touches du fantôme, fixes avant
          'touche_f_gauche': 'FLÈCHE GAUCHE', 'touche_f_droite': 'FLÈCHE DROITE',
          'touche_f_avant': 'FLÈCHE HAUT', 'touche_f_arriere': 'FLÈCHE BAS',
          'touche_f_monter': 'PAGE PRÉC.', 'touche_f_descendre': 'PAGE SUIV.', 'touche_f_accroche': 'MAJ',
          'touche_terrain': '',
          # 17/12 (2) (demande : « une partie à part, avec des raccourcis ») : touches du MODE TERRAIN, lues
          # seulement quand il est allumé ; F11 (22/12 : Inser ouvre Kiln) et bloc Suppr / Origine / Fin
          'touche_t_appliquer': 'F11', 'touche_t_annuler': 'SUPPR',
          'touche_t_mat_prec': 'ORIGINE', 'touche_t_mat_suiv': 'FIN',
          'touche_t_outil_prec': 'MAJ+ORIGINE', 'touche_t_outil_suiv': 'MAJ+FIN',
          'touche_t_plus': 'MAJ+PAGE PRÉC.', 'touche_t_moins': 'MAJ+PAGE SUIV.'}   # 17/12 : pinceau de terrain, AUCUNE touche par défaut (le joueur)   # 17/12 : vue de dessus   # 30/11 : Maj + F3 = objets suivis ;
# 25/11 (demande : « sur F2 simple, F1 déjà utilisé en jeu ») ; Maj + F2 = souris
# roue crantée (22/11) : raccourcis réglables, dans l'ordre affiché
# 25/11 (demande : « enlève les icônes devant, écris juste la phrase du paramètre ») : libellés COURTS (aussi dans
# l'aide-mémoire des touches), détail au survol (DETAILS_ROLES), aucun nom de touche : des noms d'actions
ROLES = [('touche_menu', "Montrer / cacher l'appli"), ('touche_coller', 'Coller'),
         ('touche_annuler', 'Annuler'),
         ('touche_masquer', 'Masquer le plan'), ('touche_tourner', 'Tourner'),
         ('touche_zero', 'Remettre à zéro'), ('touche_figer', 'Figer'),
         ('touche_prendre_coffre', 'Prendre coffre / atelier'),
         ('touche_poser_coffre', 'Poser coffre / atelier'),
         ('touche_coffres', 'Chercher dans les coffres'),
         ('touche_fabrication', 'Liste de fabrication'),
         ('touche_souris_liste', 'Souris sur la liste'),
         ('touche_suivis', 'Objets suivis'),
         ('touche_aide', 'Aide-mémoire des touches'),
         ('touche_vue_haut', 'Vue plus haute'),
         ('touche_vue_bas', 'Vue plus basse'),
         ('touche_terrain', 'Mode Terrain'),
         ('touche_t_appliquer', "Appliquer l'outil"),
         ('touche_t_annuler', 'Défaire le dernier coup'),
         ('touche_t_mat_prec', 'Matière précédente'),
         ('touche_t_mat_suiv', 'Matière suivante'),
         ('touche_t_outil_prec', 'Outil précédent'),
         ('touche_t_outil_suiv', 'Outil suivant'),
         ('touche_t_plus', 'Pinceau plus grand'),
         ('touche_t_moins', 'Pinceau plus petit'),
         ('touche_f_gauche', 'Fantôme vers la gauche'),
         ('touche_f_droite', 'Fantôme vers la droite'),
         ('touche_f_avant', 'Fantôme vers l\'avant'),
         ('touche_f_arriere', 'Fantôme vers l\'arrière'),
         ('touche_f_monter', 'Monter le fantôme'),
         ('touche_f_descendre', 'Descendre le fantôme'),
         ('touche_f_accroche', 'Changer le bloc d\'accroche')]
DETAILS_ROLES = {
    'touche_menu': "Montre ou cache l'appli par-dessus le jeu ; un clic dans le jeu la cache aussi.",
    'touche_coller': "Colle le plan choisi (ou la zone, ou la copie du cadre) là où le fantôme le montre.",
    'touche_annuler': "Abandonne le plan, la zone ou le coffre en cours ; sans rien en cours : annule le dernier "
                      "collage.",
    'touche_masquer': "Cache ou réaffiche le fantôme du plan choisi ; masqué, « Coller » ne colle pas.",
    'touche_tourner': "Tourne le plan (ou le coffre pris, ou la zone) d'un quart de tour.",
    'touche_zero': "Remet à zéro l'ajustement du fantôme.",
    'touche_figer': "Fige le fantôme sur place ; un 2e appui reprend le suivi de la visée.",
    'touche_prendre_coffre': "Prend le coffre ou l'atelier visé (forge, fonderie, four, séchoir…) pour le déplacer "
                             "avec son contenu. Si on ne vise ni coffre ni atelier : coin d'une zone sans bloc.",
    'touche_poser_coffre': "Pose le coffre ou l'atelier pris là où l'on vise, avec son contenu.",
    'touche_coffres': "Ouvre la fenêtre « Chercher dans les coffres ».",
    'touche_fabrication': "Montre ou cache la liste de fabrication par-dessus le jeu.",
    'touche_souris_liste': "Libère la souris sur la liste de fabrication pour la déplacer ou l'agrandir ; le même "
                           "raccourci ou un clic dans le jeu rend la souris au jeu.",
    'touche_suivis': "Montre ou cache la liste des objets suivis par-dessus le jeu.",
    'touche_aide': "Montre ou cache un petit rappel discret des raccourcis par-dessus le jeu (mis à jour quand les "
                   "raccourcis changent).",
    'touche_vue_haut': "Vue de dessus (case des Paramètres) : la caméra de construction recule d'un cran de plus au-dessus "
                       "de la base. Sans effet si la case est décochée.",
    'touche_vue_bas': "Vue de dessus (case des Paramètres) : la caméra de construction se rapproche d'un cran. Sans "
                      "effet si la case est décochée.",
    'touche_terrain': "Pinceau de terrain (case des Paramètres) : allume ou coupe le mode Terrain (barre des "
                      "matières en bas du jeu, caméra un peu au-dessus). Aucune touche par défaut.",
    'touche_t_appliquer': "Mode Terrain : applique l'outil choisi là où l'on vise, en mode construction.",
    'touche_t_annuler': "Mode Terrain : défait le dernier coup du pinceau (et remet les coffres comme avant).",
    'touche_t_mat_prec': "Mode Terrain : choisit la matière d'avant dans la barre du bas.",
    'touche_t_mat_suiv': "Mode Terrain : choisit la matière suivante dans la barre du bas.",
    'touche_t_outil_prec': "Mode Terrain : outil d'avant (Monter, Creuser, Aplanir, Lisser, Peindre, Pipette).",
    'touche_t_outil_suiv': "Mode Terrain : outil suivant (Monter, Creuser, Aplanir, Lisser, Peindre, Pipette).",
    'touche_t_plus': "Mode Terrain : pinceau plus grand (jusqu'à 5 m).",
    'touche_t_moins': "Mode Terrain : pinceau plus petit (jusqu'à 1 m).",
    'touche_f_gauche': "Déplace le fantôme (plan, zone ou coffre pris) d'un bloc vers la gauche, vu de la caméra.",
    'touche_f_droite': "Déplace le fantôme (plan, zone ou coffre pris) d'un bloc vers la droite, vu de la caméra.",
    'touche_f_avant': "Déplace le fantôme (plan, zone ou coffre pris) d'un bloc vers l'avant, vu de la caméra.",
    'touche_f_arriere': "Déplace le fantôme (plan, zone ou coffre pris) d'un bloc vers l'arrière, vu de la caméra.",
    'touche_f_monter': "Monte le fantôme d'un bloc. Pendant un plan, une zone ou un coffre en cours, la vue de "
                       "dessus ne réagit pas à cette touche.",
    'touche_f_descendre': "Descend le fantôme d'un bloc. Pendant un plan, une zone ou un coffre en cours, la vue "
                          "de dessus ne réagit pas à cette touche.",
    'touche_f_accroche': "Touche à tenir : avec les touches de déplacement du fantôme, change le bloc du plan qui "
                         "suit la visée au lieu de déplacer le plan.",
}
# 17/12 : raccourcis de la vue de dessus, actifs seulement si sa case des Paramètres est cochée
ROLES_VUE = ('touche_vue_haut', 'touche_vue_bas')
# 17/12 : raccourci du pinceau de terrain, actif seulement si sa case des Paramètres est cochée ; peut rester VIDE
ROLES_MODE_TERRAIN = ('touche_t_appliquer', 'touche_t_annuler', 'touche_t_mat_prec', 'touche_t_mat_suiv',
                      'touche_t_outil_prec', 'touche_t_outil_suiv', 'touche_t_plus', 'touche_t_moins')         # 17/12 (2) : lues seulement quand le mode Terrain est allumé
ROLES_TERRAIN = ('touche_terrain',) + ROLES_MODE_TERRAIN
ROLES_OPTION = ROLES_VUE + ROLES_TERRAIN
# 20/12 : touches de déplacement du fantôme (colonne « Fantôme » de la fenêtre) ; accroche = touche TENUE
ROLES_FANTOME = ('touche_f_gauche', 'touche_f_droite', 'touche_f_avant', 'touche_f_arriere', 'touche_f_monter',
                 'touche_f_descendre', 'touche_f_accroche')
EXTERNES = {'CTRL+F11': 'Craft Anywhere'}          # combinaisons d'autres mods : Flameforger se tait
MAINTIEN = {'MAJ': 0x10, 'CTRL': 0x11, 'TAB': 0x09}
# mêmes touches permises pour 2 rôles : la vue de dessus se tait pendant un plan en cours (EnJeu.boucle)
PARTAGES = {frozenset(('touche_vue_haut', 'touche_f_monter')), frozenset(('touche_vue_bas', 'touche_f_descendre'))}
ROLES_VIDE = ROLES_TERRAIN                         # 17/12 (2) : on peut aussi vider une touche du mode


def role_utile(k):
    """raccourci en service : fonction cochée et, pour la vue de dessus, case cochée"""
    import fonctions
    if not fonctions.role_actif(k):
        return False
    if k in ROLES_VUE:
        import vue_dessus
        return vue_dessus.voulue()
    if k in ROLES_MODE_TERRAIN:                       # 17/12 (2) : seulement mode Terrain allumé
        import pinceau_terrain
        return pinceau_terrain.allume()
    if k in ROLES_TERRAIN:
        import pinceau_terrain
        return pinceau_terrain.voulu()
    return True
# touches du fantôme : nom interne (fantome.py) -> rôle
FANTOME = {'f7': 'touche_tourner', 'f5': 'touche_zero', 'f6': 'touche_figer',
           'gauche': 'touche_f_gauche', 'droite': 'touche_f_droite', 'haut': 'touche_f_avant',
           'bas': 'touche_f_arriere', 'pgup': 'touche_f_monter', 'pgdn': 'touche_f_descendre'}


def touches():
    r = dict(DEFAUT)
    try:
        d = json.load(open(mj_.REGLAGES, encoding='utf-8'))
        r.update({k: d[k] for k in DEFAUT if k in d and k != 'touche_menu'})
        r['touche_menu'] = d.get('touche_menu_appli', 'F10')       # F7 (ancien menu) tourne les pièces en jeu
    except (OSError, ValueError):
        pass
    if str(r['touche_t_appliquer']).endswith('INSER'):     # 22/12 : ancien réglage, Inser ouvre la fenêtre de Kiln
        r['touche_t_appliquer'] = DEFAUT['touche_t_appliquer']
    return r


def theme_voulu():
    """20/12 (demande : « laisse les couleurs façon Enshrouded, mets pas l'option ») : toujours oui"""
    return True


def bloquer_voulu():
    """24/11 : le jeu ne reçoit pas les touches des raccourcis (case de la roue ⚙, DÉCOCHÉE par défaut)"""
    try:
        return bool(json.load(open(mj_.REGLAGES, encoding='utf-8')).get('bloquer_touches_jeu', False))
    except (OSError, ValueError):
        return False


def ecrire_bloquer(oui):
    try:
        d = json.load(open(mj_.REGLAGES, encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    d['bloquer_touches_jeu'] = bool(oui)
    json.dump(d, open(mj_.REGLAGES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def nom_lisible(nom):
    """« MAJ+INSER » -> « Maj + Inser » (bulles) ; vide -> « - »"""
    if not nom:
        return '-'
    import aide_touches
    return aide_touches.nom_touche(nom)


def raccourcis_codes(t):
    """{rôle: 'MAJ+X'…} -> [(vk, [modificateurs])] (touches à cacher au jeu) ; 07/12 : sans les rôles des fonctions
    décochées (le jeu reçoit alors ces touches normalement)"""
    import fonctions
    return [c for c in (mj_.decoder(v) for k, v in t.items() if role_utile(k) and k != 'touche_f_accroche') if c[0]]


def ecrire_touches(t):
    """enregistre les raccourcis dans compagnon/menu_jeu.json (les autres réglages du fichier sont gardés)"""
    try:
        d = json.load(open(mj_.REGLAGES, encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    d.update({k: v for k, v in t.items() if k in DEFAUT and k != 'touche_menu'})
    d['touche_menu_appli'] = t['touche_menu']              # « touche_menu » = F7 de l'ancien menu (menu_jeu.py)
    json.dump(d, open(mj_.REGLAGES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def pour_fantome(t):
    """{'f7': [code, 'F7', [modificateurs]], …, 'coller': 'F8', …} écrit dans fantome.json : touches et textes"""
    r = {f: [(mj_.decoder(t[k])[0] or 0), t[k], mj_.decoder(t[k])[1]] for f, k in FANTOME.items()}
    r.update({k[7:]: t[k] for k in ('touche_coller', 'touche_masquer', 'touche_annuler', 'touche_poser_coffre',
                                       'touche_prendre_coffre')})
    r['maj_code'] = MAINTIEN.get(t.get('touche_f_accroche'), 0x10)   # 20/12 : touche tenue (jamais bloquée)
    r['theme'] = theme_voulu()                              # 24/11 : barre du fantôme aux couleurs du jeu
    r['bloquer'] = bloquer_voulu()                          # 24/11 : le fantôme voit aussi les touches avalées
    return r


# 25/11 : « 📍 Montrer ce coffre en jeu » (Chercher dans les coffres) -> <travail>/fantome_coffre.json
# {'pos': [x, haut, z] m, 'nom', 't'} ; le fantôme dessine une boîte orange 10 min ; F9 / F4 l'effacent (ici)
COFFRE_MONTRE, DUREE_COFFRE = 'fantome_coffre.json', 600
# 02/12 : bulle montrée si la 1re action d'une partie tarde (vers_flameforger.si_premiere_attente)
PREMIERE_ATTENTE = ("Première action dans ce monde : Flameforger se prépare, cela peut prendre quelques secondes. "
                    "Les suivantes seront rapides.")


def coffre_montre(dossier):
    """repère de coffre encore affiché par le fantôme (dict) ou None"""
    try:
        d = json.load(open(os.path.join(dossier, COFFRE_MONTRE), encoding='utf-8'))
        return d if d.get('pos') and time.time() - float(d.get('t', 0)) < DUREE_COFFRE else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def effacer_coffre_montre(dossier):
    try:
        os.remove(os.path.join(dossier, COFFRE_MONTRE))
    except OSError:
        pass


# 26/11 (demande : « une 2e page Paramètres généraux dans la roue ⚙ ») : cases générales utilisables en jeu, rangées
# dans compagnon/fantome_reglages.json (le même fichier que les cases de l'appli : synchronisé dans les deux sens).
# AJOUTER UNE CASE = une ligne ici (clé du fichier, texte, valeur par défaut ; nouveauté = False) ; pour la lire :
# reglage_general('cle'). L'appli relit le fichier toutes les secondes (compagnon.relire_reglages_generaux) : y
# ajouter la variable Tk de sa case si elle en a une.
REGLAGES_GENERAUX = [
    ('copier_meubles', 'Copier les meubles et objets', True),
    ('objets', 'Objets dans le fantôme', True),
    ('retirer_ressources', 'Prendre les ressources dans les coffres', False),     # 25/11 : sans icône
]
# 25/11 (demande : texte court, détail au survol, pas de nom de touche) : bulle de chaque case
DETAILS_GENERAUX = {
    'copier_meubles': "« Coller » pose aussi les meubles et coffres du plan. Décochée : seuls les blocs.",
    'objets': "Le fantôme montre aussi les meubles et objets du plan, pas seulement les blocs.",
    'retirer_ressources': "Au collage, les ressources du plan sont retirées des coffres de la base (rien n'est collé "
                          "s'il en manque) ; « Annuler » les remet dans les coffres.",
}


def infobulle(w, texte, delai=500, fond='#323844', encre='#e8e8e8'):
    """25/11 : détail affiché quand la souris reste sur w (fenêtre des raccourcis / paramètres généraux)"""
    st = {'job': None, 'win': None}

    def cacher_(_e=None):
        if st['job']:
            w.after_cancel(st['job'])
            st['job'] = None
        if st['win']:
            st['win'].destroy()
            st['win'] = None

    def montrer_():
        st['job'] = None
        if not w.winfo_exists():
            return
        tw = st['win'] = tk.Toplevel(w)
        tw.wm_overrideredirect(True)
        tw.attributes('-topmost', True)
        tk.Label(tw, text=texte, font=('Segoe UI', 9), fg=encre, bg=fond, justify='left', wraplength=400, padx=10,
                 pady=7, highlightthickness=1, highlightbackground='#8a6a3a').pack()
        tw.wm_geometry(f'+{w.winfo_pointerx() + 14}+{w.winfo_pointery() + 18}')

    def entrer_(_e=None):
        cacher_()
        st['job'] = w.after(delai, montrer_)
    w.bind('<Enter>', entrer_, add='+')
    w.bind('<Leave>', cacher_, add='+')
    w.bind('<ButtonPress>', cacher_, add='+')
    w._infobulle = texte                       # tests


def fichier_reglages(dossier=None):
    """dossier = engine.work de l'appli (tests : dossier à part) ; sinon compagnon/"""
    return os.path.join(dossier or os.path.join(RACINE, 'compagnon'), 'fantome_reglages.json')


def reglages_generaux(dossier=None):
    """{clé: bool} de REGLAGES_GENERAUX (valeur par défaut si absente)"""
    try:
        d = json.load(open(fichier_reglages(dossier), encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    return {k: bool(d.get(k, defaut)) for k, _t, defaut in REGLAGES_GENERAUX}


def reglage_general(cle, dossier=None):
    return reglages_generaux(dossier).get(cle, False)


def ecrire_reglages_generaux(v, dossier=None):
    """met à jour ces clés de fantome_reglages.json, garde les autres (opacité…)"""
    f = fichier_reglages(dossier)
    try:
        d = json.load(open(f, encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    d.update({k: bool(x) for k, x in v.items()})
    json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'))
    os.replace(f + '.tmp', f)


def separer(nom):
    """« CTRL+MAJ+E » -> ('Ctrl + Maj', 'E')"""
    s, mods = str(nom or '').upper(), []
    for m, lab in (('CTRL+', 'Ctrl'), ('MAJ+', 'Maj'), ('TAB+', 'Tab')):
        if s.startswith(m) and len(s) > len(m):
            mods.append(lab)
            s = s[len(m):]
    return (' + '.join(mods) or 'Aucun'), s


COMBOS = {'Aucun': '', 'Maj': 'MAJ+', 'Ctrl': 'CTRL+', 'Ctrl + Maj': 'CTRL+MAJ+', 'Tab': 'TAB+'}   # 24/11 : Tab
DEPLACEMENT = set('ZQSDWA')          # Maj = courir : Maj + une touche de déplacement partirait en courant


def prise_ailleurs(nom):
    """22/12 : raccourci déjà utilisé par un autre mod ou par le jeu -> par qui ; '' sinon"""
    base = str(nom).split('+')[-1]
    if base == 'INSER':
        return 'Kiln'
    if nom in EXTERNES:
        return EXTERNES[nom]
    return {'P': 'Planting QoL', 'F1': "l'aide du jeu"}.get(base, '')


def verifier(n):
    """n = {rôle: 'MAJ+A'…} -> message d'erreur, ou '' si tout va bien"""
    lab = dict(ROLES)
    vus, bases, vus_k = {}, {}, {}
    for k, _l in ROLES:
        nom = n[k]
        mod, base = separer(nom)
        if k in ROLES_VIDE and not base:              # 17/12 : aucune touche (permis pour ces rôles)
            continue
        if k == 'touche_f_accroche':                  # 20/12 : touche tenue, seule
            if nom not in MAINTIEN:
                return f'{lab[k]} : choisis Maj, Ctrl ou Tab.'
            continue
        if mj_.decoder(nom)[0] is None:
            return (f"{lab[k]} : une lettre ou un chiffre seul gênerait le jeu, ajoute Maj ou Ctrl."
                    if base in mj_.LETTRES else f'{lab[k]} : touche « {nom} » inconnue.')
        if mod == 'Maj' and base in DEPLACEMENT:
            return f'{lab[k]} : Maj sert à courir, Maj + {base} partirait en courant : prends Ctrl + {base}.'
        if prise_ailleurs(nom):
            return f'« {nom_lisible(nom)} » est déjà prise par {prise_ailleurs(nom)} : choisis une autre touche.'
        if nom in vus and frozenset((k, vus_k[nom])) not in PARTAGES:
            return f'« {nom_lisible(nom)} » sert deux fois : {vus[nom]} et {lab[k]}.'
        # 25/11 : seule ET avec Maj / Ctrl permis (EnJeu.masquee : la combinaison complète répond seule), SAUF pour
        # les touches lues aussi par le fantôme (tourner, zéro, figer : il ne connaît pas cette règle)
        if (base in bases and (mod == 'Aucun') != (bases[base][0] == 'Aucun')
                and (k in FANTOME.values() or bases[base][2] in FANTOME.values())
                and not (k in ROLES_MODE_TERRAIN or bases[base][2] in ROLES_MODE_TERRAIN)):   # 20/12
            return (f'{base} seule et avec Maj / Ctrl à la fois ({bases[base][1]} et {lab[k]}) : '
                    'prends une autre touche.')
        vus[nom], bases[base], vus_k[nom] = lab[k], (mod, lab[k], k), k
    return ''


def fenetre_raccourcis(root, apres=None, couleurs=None, dossier=None, sans_parametres=False):
    """roue crantée : par action, un modificateur (aucun, Maj, Ctrl, Ctrl + Maj) et une touche (F1-F12…, lettres et
    chiffres seulement avec Maj / Ctrl) ; Enregistrer refuse les doublons et les combinaisons gênantes"""
    from tkinter import ttk
    bg, fg, champ = couleurs or ('#1f242c', '#e8e8e8', '#2a3140')
    t = touches()
    fen = tk.Toplevel(root)
    fen.title('Réglages en jeu')
    fen.configure(bg=bg)
    fen.attributes('-topmost', True)
    fen.transient(root)
    fen.title('Raccourcis clavier')
    import fenetre_defilante as fd_                  # 24/12 : jamais plus haute que l'écran, contenu qui défile
    bas = tk.Frame(fen, bg=bg)                       # message + Enregistrer / Annuler : toujours visibles
    defil_ = fd_.Defilante(fen, bg, barre=getattr(root, '_barre_fine', None), bas=bas)
    corps = defil_.corps
    w = tk.Frame(corps, bg=bg)
    titre_ = tk.Label(w, text='Raccourcis en jeu', bg=bg, fg=fg, font=('Segoe UI', 10, 'bold'))
    titre_.grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 2))
    infobulle(titre_, "Touches lues quand le jeu est au 1er plan.")
    tk.Label(w, text='Lettres et chiffres : seulement avec Maj ou Ctrl.', bg=bg, fg='#9aa4b2',
             font=('Segoe UI', 9)).grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 8))
    import aide_touches as at_
    noms = [at_.touche_affichee(n_).upper() for n_ in list(mj_.VK) + list(mj_.LETTRES)]
    enregistre = {at_.touche_affichee(n_).upper(): n_ for n_ in at_._CLAVIER}     # nom affiché -> nom enregistré
    noms_vide = [''] + noms                           # 17/12 : rôles qui peuvent rester sans touche
    vars_, mods_, libelles_ = {}, {}, {}
    # 24/12 : les touches rares (et le fantôme) sous « Raccourcis avancés », fermé à l'ouverture ;
    # Terrain et vue de dessus : montrés seulement si leur case est cochée (jamais effacés : valeurs gardées)
    try:
        d_ = json.load(open(fichier_reglages(dossier), encoding='utf-8'))
    except (OSError, ValueError):
        d_ = {}
    terrain_on, vue_on = bool(d_.get('pinceau_terrain')), bool(d_.get('vue_dessus'))
    avances = ('touche_zero', 'touche_souris_liste', 'touche_suivis')
    cachees = (() if terrain_on else ROLES_TERRAIN) + (() if vue_on else ROLES_VUE)
    roles_g = [r_ for r_ in ROLES if r_[0] not in ROLES_MODE_TERRAIN + ROLES_FANTOME + avances + cachees]
    roles_a = [r_ for r_ in ROLES if r_[0] in avances]
    roles_f = [r_ for r_ in ROLES if r_[0] in ROLES_FANTOME]
    roles_d = [r_ for r_ in ROLES if r_[0] in ROLES_MODE_TERRAIN and terrain_on]
    av = tk.Frame(corps, bg=bg)               # raccourcis avancés (replié)
    hors = tk.Frame(fen, bg=bg)               # options décochées : jamais affiché
    if terrain_on:
        t_d = tk.Label(w, text='Mode Terrain', bg=bg, fg=fg, font=('Segoe UI', 10, 'bold'))
        t_d.grid(row=0, column=4, columnspan=3, sticky='w', padx=(24, 0), pady=(0, 2))
        infobulle(t_d, "Touches lues seulement quand le mode Terrain est allumé (page Terrain de l'appli).")
    places = {k: (w, i, 0) for i, (k, _l) in enumerate(roles_g, 2)}
    places.update({k: (w, i, 4) for i, (k, _l) in enumerate(roles_d, 2)})
    places.update({k: (av, i, 0) for i, (k, _l) in enumerate(roles_a, 1)})
    t_f = tk.Label(av, text='Fantôme', bg=bg, fg=fg, font=('Segoe UI', 10, 'bold'))
    t_f.grid(row=0, column=4, columnspan=3, sticky='w', padx=(24, 0), pady=(0, 2))
    infobulle(t_f, "Touches lues quand un plan, une zone ou un coffre pris est montré en fantôme.")
    places.update({k: (av, i, 4) for i, (k, _l) in enumerate(roles_f, 1)})
    for k, lab in ROLES:
        p_, i, c0 = places.get(k, (hors, len(vars_), 0))
        l_ = libelles_[k] = tk.Label(p_, text=lab, bg=bg, fg=fg, font=('Segoe UI', 9), anchor='w')
        l_.grid(row=i, column=c0, sticky='w', padx=(24 if c0 else 0, 12), pady=2)
        if DETAILS_ROLES.get(k):                      # 25/11 : libellé court, détail au survol
            infobulle(l_, DETAILS_ROLES[k])
        m0, b0 = separer(t[k])
        m, v = tk.StringVar(value=m0), tk.StringVar(value=at_.touche_affichee(b0).upper())
        ttk.Combobox(p_, textvariable=m, values=list(COMBOS), state='disabled' if k == 'touche_f_accroche' else
                     'readonly', width=10).grid(row=i, column=c0 + 1, padx=(0, 4), pady=2)
        ttk.Combobox(p_, textvariable=v, values=(list(MAINTIEN) if k == 'touche_f_accroche' else noms_vide if k in
                     ROLES_VIDE else noms), state='readonly', width=13).grid(row=i, column=c0 + 2, pady=2)
        vars_[k], mods_[k] = v, m
    # mêmes largeurs de colonnes de libellés en haut et dans « avancés » : listes alignées dans toutes les langues
    for c0, marge in ((0, 12), (4, 36)):
        large = max(l_.winfo_reqwidth() for k, l_ in libelles_.items() if k in places and places[k][2] == c0)
        for p_ in (w, av):
            p_.columnconfigure(c0, minsize=large + marge)
    bloq = tk.BooleanVar(value=bloquer_voulu())
    cb_bloq = tk.Checkbutton(av, text="Le jeu ne reçoit pas ces raccourcis", variable=bloq, bg=bg, fg=fg,
                             activebackground=bg, activeforeground=fg, selectcolor=champ, font=('Segoe UI', 9),
                             wraplength=380, justify='left')
    cb_bloq.grid(row=len(roles_f) + 1, column=0, columnspan=3, sticky='w', pady=(2, 0))
    infobulle(cb_bloq, "La touche d'un raccourci n'arrive plus au jeu : par exemple « Prendre coffre / atelier » ne "
                       "fait plus rien d'autre dans le jeu en même temps.")
    msg = tk.Label(bas, text='', bg=bg, fg='#e0a040', font=('Segoe UI', 9), wraplength=380, justify='left')
    msg.pack(side='top', anchor='w', pady=(6, 0))
    bas_b = tk.Frame(bas, bg=bg)
    bas_b.pack(side='right')
    w.pack(fill='x')

    def deplier(ouvrir=None):
        ouvrir = not av.winfo_manager() if ouvrir is None else ouvrir
        if ouvrir:
            av.pack(fill='x', pady=(6, 0), after=b_av)
        else:
            av.pack_forget()
    b_av = tk.Button(corps, text='Raccourcis avancés', command=deplier, bg=champ, fg=fg, activebackground='#3d7bd9',
                     relief='flat', padx=10, pady=3, cursor='hand2')
    b_av.pack(anchor='w', pady=(10, 0), after=w)
    fen._avance, fen._b_avance, fen._deplier = av, b_av, deplier               # tests

    def valeurs():
        return {k: (COMBOS.get(mods_[k].get(), '') + enregistre.get(vars_[k].get(), vars_[k].get()))
                if vars_[k].get() else '' for k in vars_}

    def enregistrer():
        n = valeurs()
        err = verifier(n)
        if err:
            msg.config(text=err)
            deplier(True)                  # la touche en cause peut être repliée
            return False
        try:
            ecrire_touches(n)
            ecrire_bloquer(bloq.get())
        except OSError as e:
            msg.config(text=f"Impossible d'enregistrer : {e}")
            return False
        fen.destroy()
        if apres:
            apres()
        return True

    def defaut():
        for k in vars_:
            m0, b0 = separer(DEFAUT[k])
            mods_[k].set(m0)
            vars_[k].set(at_.touche_affichee(b0).upper())
        msg.config(text='Touches par défaut : clique « Enregistrer » pour les garder.')
    for txt, cmd in (('Par défaut', defaut), ('Annuler', fen.destroy), ('Enregistrer', enregistrer)):
        tk.Button(bas_b, text=txt, command=cmd, bg=champ, fg=fg, activebackground='#3d7bd9', relief='flat',
                  padx=10, pady=3, cursor='hand2').pack(side='left', padx=(6, 0))
    fen._vars, fen._mods, fen._enregistrer, fen._msg = vars_, mods_, enregistrer, msg   # tests
    fen._bloq, fen._libelles = bloq, libelles_
    fen._defil, fen._bas = defil_, bas
    defil_.ajuster()
    return fen


NOMS_POSES = os.path.join(RACINE, 'compagnon', 'noms_coffres_poses.json')


def noms_poses_ajouter(pos, nom):
    """25/11 (demande : « pas de bulle pour le nom ») : un coffre déplacé par Maj + V n'a plus de nom dans le jeu ;
    on retient son ancien nom à sa nouvelle place (fichier) pour le rappeler aux déplacements suivants"""
    try:
        d = json.load(open(NOMS_POSES, encoding='utf-8'))
    except (OSError, ValueError):
        d = []
    d = [e for e in d if max(abs(a - b) for a, b in zip(e['pos'], pos)) > 0.3][-200:]
    d.append({'pos': [round(float(x), 3) for x in pos], 'nom': nom})
    try:
        with open(NOMS_POSES, 'w', encoding='utf-8') as fh:
            json.dump(d, fh, ensure_ascii=False)
    except OSError:
        pass


def noms_poses_trouver(pos):
    try:
        for e in json.load(open(NOMS_POSES, encoding='utf-8')):
            if max(abs(a - b) for a, b in zip(e['pos'], pos)) <= 0.3:
                return e['nom']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


# 01/12 (demande : multijoueur) : rôle du monde écrit par la DLL (2e nombre de etat-monde.txt) : 1 = monde modifiable
# (solo, ou c'est toi qui héberges), 2 = monde d'un autre (invité chez un ami, serveur dédié) : le jeu refuse alors
# toute modification venant de ce PC -> message clair au lieu d'un mod qui semble ne rien faire
INVITE = ("Flameforger est inactif dans ce monde : tu n'en es pas l'hôte (monde d'un ami ou serveur). Le mod ne peut "
          "modifier que ton propre monde, en solo ou quand c'est toi qui héberges.")


def role_monde():
    """1 = monde modifiable (solo / hôte), 2 = monde d'un autre (invité, serveur), 0 = inconnu ; None si la DLL ne
    l'écrit pas (ancienne version)"""
    try:
        return int(open(os.path.join(vf.DOSSIER_FF, 'etat-monde.txt'), encoding='utf-8').read().split()[1])
    except (OSError, ValueError, IndexError):
        return None


def session_monde():
    """n° de session du monde écrit par la DLL (0 = pas dans un monde), ou None si inconnu"""
    try:
        return int(open(os.path.join(vf.DOSSIER_FF, 'etat-monde.txt'), encoding='utf-8').read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


APPUI_PERIME = 8.0      # s : au-delà, un appui non traité est oublié


class EnJeu:
    def __init__(self, root, engine, pid, oublier_plan, avec_objets, fermer, log=print, masquer=None, masque=None,
                 cacher_fantome=None, appli=False):
        self.cacher_fantome = cacher_fantome or (lambda v: None)     # 22/11 : fantôme caché dès l'appui sur F8
        self.masquer, self.masque = masquer or (lambda: False), masque or (lambda: False)
        self.root, self.engine, self.pid = root, engine, pid
        self.oublier_plan, self.avec_objets, self.fermer, self.log = oublier_plan, avec_objets, fermer, log
        self.t = touches()
        self.bloquer, self.en_service = bloquer_voulu(), not appli
        self.codes = raccourcis_codes(self.t)
        self.visible, self.montre_a, self.appuyees, self.occupe = False, 0.0, set(), False
        self.bulle, self.bulle_id = None, None
        self.session = session_monde()
        # 17/12 (2) : le mode Terrain repart toujours coupé (caméra d'origine) ; 22/12 (3) : appli normale aussi,
        # si le jeu ne tourne pas (état resté allumé d'une partie quittée)
        if not appli or not (pid and mj_.jeu_vivant(pid)):
            try:
                import pinceau_terrain as _pt
                if _pt.etat()['actif']:
                    _pt.ecrire_etat(actif=False)
            except Exception:
                pass
        self.role = None                    # 01/12 : rôle du monde déjà annoncé (voir INVITE)
        # 02/12 : 1re commande d'une partie lente (le mod se prépare) -> bulle d'attente si la réponse tarde
        vf.si_premiere_attente = lambda: self.root.after(0, self.dire, PREMIERE_ATTENTE, 60000)
        # 24/11 (demande : « les raccourcis doivent être les mêmes entre appli et mod ») : appli lancée normalement
        # (Flameforger.bat) = mêmes raccourcis (coller, annuler, masquer ; fantôme : tourner, zéro, figer) quand le
        # jeu est au 1er plan ; l'appli reste une fenêtre normale (pas de menu F10, ne se ferme pas avec le jeu).
        self.appli, self.pid_cherche = appli, 0.0
        self.marque, self.cede, self.cede_vu = False, False, 0.0       # 26/11 : priorité appli normale / menu
        if not appli:
            try:                                                 # l'appli normale se tait tant que je vis
                with open(PID_MENU, 'w') as fh:
                    fh.write(str(os.getpid()))
            except OSError:
                pass
            root.withdraw()
            root.attributes('-topmost', True)
            root.protocol('WM_DELETE_WINDOW', self.cacher)       # la croix cache (l'appli vit avec le jeu)
            root.after(1500, lambda: self.dire(f"Flameforger prêt : {self.t['touche_menu']} = menu", 4000))
            # 25/11 (demande : « quand j'appuie sur Échap quand je suis sur F10 ça doit me remettre en jeu ») :
            # liaison Tk du menu lui-même -> seulement quand il a le focus clavier (pas un dialogue, pas une liste
            # déroulante, pas le jeu : le jeu reçoit toujours Échap quand il est devant, rien n'est intercepté)
            root.bind('<Escape>', self.echap, add='+')
            root.after(6000, self.verifier_version)                # mise à jour du jeu (version_jeu.alerte)
        self.version_vue, self.version_msg, self.version_a = not appli, None, 0.0
        if self.bloquer:
            self.demarrer_bloqueur()
        root.after(300, self.boucle)

    # ------------------------------------------------------------------ 25/11 : Échap dans le menu F10
    def echap(self, e=None):
        """Échap avec le menu en jeu au 1er plan -> rendu au jeu (cacher), sauf dialogue ouvert / liste déroulante"""
        if self.appli or not self.visible:
            return None
        try:
            if e is not None and e.widget.winfo_toplevel() is not self.root:
                return None                                # touche venue d'une fenêtre annexe
            if 'popdown' in str(self.root.tk.call('focus')):   # liste déroulante (Combobox) ouverte : elle se ferme
                return None
        except Exception:
            pass
        if self.dialogue_ouvert():
            self.journal('Échap : dialogue ouvert, menu gardé')
            return None
        self.journal('Échap : menu caché, retour au jeu')
        self.cacher()
        return 'break'

    # ------------------------------------------------------------------ 25/11 : mise à jour du jeu
    def alerte_version(self, cache=30.0):
        """message de version_jeu.alerte() (autre agent) ou None ; toute erreur (module absent…) -> None ;
        relu au plus toutes les `cache` s"""
        if time.time() - self.version_a < cache:
            return self.version_msg
        self.version_a = time.time()
        try:
            import version_jeu
            m = version_jeu.alerte()
            self.version_msg = str(m) if m else None
        except Exception as e:                              # ImportError ou autre : ignoré
            self.version_msg = None
            if not isinstance(e, ImportError):
                self.journal(f'version du jeu : {e!r}')
        return self.version_msg

    def verifier_version(self):
        """au démarrage (dans un fil : la lecture de la version peut prendre un instant) : message 10 s si besoin"""
        self.version_vue = True

        def fil():
            m = self.alerte_version(cache=0)
            if m:
                try:                                # 30/11 : bulle qui dit où est le lien de la mise à jour
                    import version_jeu
                    m = version_jeu.MESSAGE_EN_JEU
                except Exception:
                    pass
                self.root.after(0, self.dire, m, 15000)
        threading.Thread(target=fil, daemon=True).start()

    def souris_ignoree(self, raison):
        """journal (une fois par appui) : la touche « Souris sur la liste » est enfoncée mais je ne la traite pas"""
        try:
            bas = mj_.touche_bas(self.t.get('touche_souris_liste', ''))
        except Exception:
            bas = False
        if bas and not getattr(self, '_souris_ignoree', False):
            self.journal(f'touche souris liste ignorée : {raison}')
        self._souris_ignoree = bas

    def journal(self, m):
        """25/11 : journal des touches (diagnostic « Maj F2 fonctionne pas ») : self.log + compagnon/en_jeu_journal.txt
        (fichier remis à zéro au-delà de 200 ko)"""
        try:
            self.log(m)
        except Exception:
            pass
        if os.environ.get('COMPAGNON_INVISIBLE'):
            return
        try:
            f = os.path.join(RACINE, 'compagnon', 'en_jeu_journal.txt')
            mode = 'w' if os.path.exists(f) and os.path.getsize(f) > 200_000 else 'a'
            with open(f, mode, encoding='utf-8') as fh:
                fh.write(f"{time.strftime('%d/%m %H:%M:%S')} [{'appli' if self.appli else 'menu'} {os.getpid()}] {m}\n")
        except OSError:
            pass

    def demarrer_bloqueur(self):
        """24/11 : crochet clavier qui cache au jeu les touches des raccourcis (seulement si la case est cochée,
        si je suis l'appli qui répond et si le jeu est au 1er plan)"""
        import bloque_touches
        b = bloque_touches.demarrer(lambda: self.codes_vivants() if (self.bloquer and self.en_service) else [],
                                    lambda: self.pid)
        if b.erreur:
            self.log(f'bloque_touches : {b.erreur}')

    def codes_vivants(self):
        """07/12 : touches à cacher, recalculées (1 fois / s) si les fonctions cochées changent dans ⚙"""
        if time.time() - getattr(self, 'codes_t', 0) > 1:
            self.codes_t = time.time()
            self.codes = raccourcis_codes(self.t)
        return self.codes

    def en_cours(self):
        """26/11 : un plan, une zone, une copie du cadre ou un coffre pris attend une touche dans CETTE appli"""
        e = self.engine
        return bool(getattr(e, 'paste_plan', None) or getattr(self, 'coffre_pris', None)
                    or getattr(self, 'zone_a', None) is not None or self.zone()
                    or (self.copie() and not getattr(e, 'copie_rangee', False)))

    def marquer(self, oui):
        """26/11 : appli normale avec quelque chose en cours -> PID_APPLI (le menu en jeu lui laisse les touches)"""
        if oui == self.marque:
            return
        self.marque = oui
        try:
            if oui:
                with open(PID_APPLI, 'w') as fh:
                    fh.write(str(os.getpid()))
            elif int(open(PID_APPLI).read().strip() or 0) == os.getpid():
                os.remove(PID_APPLI)
        except (OSError, ValueError):
            pass

    def appli_prioritaire(self):
        """menu en jeu : l'appli normale a un plan en cours (PID_APPLI vivant) -> je me tais (relu toutes les 0,5 s)"""
        if time.time() - self.cede_vu > 0.5:
            self.cede_vu = time.time()
            try:
                autre = int(open(PID_APPLI).read().strip() or 0)
                self.cede = bool(autre and autre != os.getpid() and mj_.python_vivant(autre))
            except (OSError, ValueError):
                self.cede = False
        return self.cede

    def actif(self):
        """appli normale : raccourcis seulement si le jeu tourne (n° retrouvé toutes les 2 s)"""
        if not self.appli:
            return True
        try:                       # menu en jeu (lancé par le mod) vivant : c'est lui qui répond (pas de double F8)
            autre = int(open(PID_MENU).read().strip() or 0)
            # 26/11 : SAUF si j'ai un plan en cours (choisi dans l'appli) : le menu en jeu ne le connaît pas (F9
            # annulait alors le dernier collage au lieu d'abandonner le plan, F8 ne collait pas)
            if autre and autre != os.getpid() and mj_.python_vivant(autre) and not self.en_cours():
                return False
        except (OSError, ValueError):
            pass
        if self.pid and mj_.jeu_vivant(self.pid):
            return True
        if time.time() - self.pid_cherche > 2:
            self.pid_cherche = time.time()
            import memoire_jeu
            self.pid = memoire_jeu.trouver_pid() or None
        return bool(self.pid)

    def recharger(self):
        """après la roue crantée : nouvelles touches tout de suite"""
        self.t = touches()
        self.codes, self.bloquer = raccourcis_codes(self.t), bloquer_voulu()
        if self.bloquer:
            self.demarrer_bloqueur()
        self.appuyees.clear()
        getattr(self, 'appuis', {}).clear()
        try:                                                     # 25/11 : l'aide-mémoire suit les nouveaux raccourcis
            import aide_touches
            aide_touches.actualiser_ouverte(self.t)
        except Exception as e:
            self.journal(f'aide-mémoire : {e!r}')
        self.dire(f"Raccourcis enregistrés :{self.t['touche_menu']} menu · {self.t['touche_coller']} coller · "
                  f"{self.t['touche_masquer']} masquer · {self.t['touche_annuler']} annuler", 5000)

    def touche(self, nom):
        if not role_utile(nom):                            # 07/12 : fonction décochée -> raccourci sans effet
            self.appuyees.discard(nom)
            return False
        retard = getattr(self, 'appuis', {}).pop(nom, None)    # 22/12 : appui noté par veiller_touches
        if retard and time.time() - retard[0] > APPUI_PERIME:
            retard = None
        bas = mj_.touche_bas(self.t.get(nom, ''))          # « F8 », « MAJ+A », « CTRL+MAJ+5 »…
        if (bas or retard) and nom not in self.appuyees:
            self.appuyees.add(nom)
            if retard and time.time() - retard[0] > 0.3:      # délai gardé au journal, pour le mesurer
                self.journal(f'{self.t.get(nom, nom)} : appui pris après {time.time() - retard[0]:.1f} s (appli occupée)')
            return not (self.masquee(nom) if bas else retard[1])
        if not bas:
            self.appuyees.discard(nom)
        return False

    def noter_appuis(self, tenues):
        """22/12 (demande : « F9 ne veut pas enlever le plan ») : la boucle de la fenêtre peut rester bloquée plusieurs
        secondes pendant un calcul 3D, et un appui bref passait inaperçu. Un fil à part note chaque NOUVEL appui fait
        jeu au premier plan ; `touche` le reprend ensuite. `tenues` : raccourcis enfoncés au tour précédent"""
        fg = u32.GetForegroundWindow()
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
        jeu = bool(self.pid) and p.value == self.pid
        for nom, val in list(self.t.items()):
            if not nom.startswith('touche_'):
                continue
            if not mj_.touche_bas(val):
                tenues.discard(nom)
            elif nom not in tenues:
                tenues.add(nom)
                if jeu:
                    self.appuis[nom] = (time.time(), self.masquee(nom))

    def veiller_touches(self):
        tenues = set()
        while True:
            try:
                if self.en_service:
                    self.noter_appuis(tenues)
                else:
                    self.appuis.clear()
            except Exception:
                pass
            time.sleep(0.02)

    def masquee(self, nom):
        """25/11 (Maj + F3 à côté de F3) : la touche fait partie d'une COMBINAISON plus complète d'un autre rôle,
        enfoncée en ce moment -> c'est l'autre rôle qui répond, pas celui-ci"""
        vk, mods = mj_.decoder(self.t.get(nom, ''))
        if not vk:
            return False
        autres = list(self.t.items()) + [('touche_externe', v_) for v_ in EXTERNES]     # 22/12 : Ctrl + F11
        for k, v in autres:
            if k == nom or not k.startswith('touche_'):
                continue
            vk2, mods2 = mj_.decoder(v)
            if vk2 == vk and set(mods2) > set(mods) and mj_.touche_bas(v):
                return True
        return False

    # 25/11 (demande : « quand je fais F10 je vois le programme dans la barre des tâches, je veux qu'il soit invisible »)
    def _hors_barre_taches(self):
        """menu en jeu : WS_EX_TOOLWINDOW (jamais dans la barre des tâches ni Alt + Tab), posé AVANT l'affichage"""
        if self.appli:
            return
        try:
            self.root.update_idletasks()
            h = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            st = u32.GetWindowLongW(h, GWL_EXSTYLE_)
            voulu = (st | WS_EX_TOOLWINDOW_) & ~WS_EX_APPWINDOW_
            if voulu != st:
                u32.SetWindowLongW(h, GWL_EXSTYLE_, voulu)
        except Exception as e:
            self.log(f'en jeu : barre des tâches ({e!r})')

    # 25/11 (demande : « enregistre la dernière taille et position de l'utilisateur »)
    def _fichier_geo(self):
        return os.path.join(RACINE, 'compagnon', 'menu_geometrie.json')

    def _geo_retenue(self):
        try:
            g = json.load(open(self._fichier_geo(), encoding='utf-8'))
            w, h, x, y = (int(g[k]) for k in ('w', 'h', 'x', 'y'))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)               # bureau virtuel
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        if vw and vh:                          # écran changé : toujours au moins 120 × 60 px visibles
            x, y = max(vx - w + 120, min(x, vx + vw - 120)), max(vy, min(y, vy + vh - 60))
        return w, h, x, y

    def _retenir_geo(self):
        if self.appli or os.environ.get('COMPAGNON_INVISIBLE'):
            return
        try:
            r = self.root
            if not r.winfo_viewable():
                return
            d = {'w': r.winfo_width(), 'h': r.winfo_height(), 'x': r.winfo_x(), 'y': r.winfo_y()}
            if d['w'] > 50 and d['h'] > 50:
                f = self._fichier_geo()
                json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'))
                os.replace(f + '.tmp', f)
        except (OSError, tk.TclError):
            pass

    def montrer(self):
        _, rect = mj_.fenetre_jeu(self.pid)
        r = self.root
        self._hors_barre_taches()
        # 25/11 (demande : « quand j'ouvre F10 j'ai souvent un moment où j'ai du blanc ») : Windows montre en blanc
        # ce que Tk n'a pas encore dessiné -> l'appli est affichée TRANSPARENTE, dessinée entièrement, puis rendue
        # opaque (essai : rien n'est redessiné au passage à opaque ; hors de l'écran, Windows ne dessine RIEN)
        transparente = False
        try:
            r.attributes('-alpha', 0.0)
            transparente = True
        except tk.TclError:
            pass
        r.deiconify()
        r.update_idletasks()
        geo = self._geo_retenue()
        if geo:                                # dernière taille / position choisies
            r.geometry('%dx%d+%d+%d' % geo)
        elif rect:
            w = min(r.winfo_width(), rect[2] - rect[0] - 40)
            h = min(r.winfo_height(), rect[3] - rect[1] - 60)
            r.geometry(f'{w}x{h}+{rect[0] + 20}+{rect[1] + 40}')
        if transparente:
            try:
                r.update()                     # dessin complet, invisible
            except Exception as e:
                self.log(f'en jeu : dessin avant affichage ({e!r})')
            finally:
                r.attributes('-alpha', 1.0)    # jamais d'appli restée invisible
        self.root.lift()
        mj_.prendre_premier_plan(self.root)
        self.visible, self.montre_a = True, time.time()

    def cacher(self, rendre=True):
        self._retenir_geo()
        self.root.withdraw()
        self.visible = False
        h, _ = mj_.fenetre_jeu(self.pid)
        if h and rendre:
            u32.SetForegroundWindow(h)

    def est_a_moi(self, fg):
        """fenêtre au 1er plan à moi (ou possédée par une des miennes : vue 3D accrochée, boîte de dialogue…)"""
        try:
            for h in (fg, u32.GetAncestor(fg, 2), u32.GetAncestor(fg, 3)):      # elle, sa racine, son propriétaire
                p = wintypes.DWORD()
                u32.GetWindowThreadProcessId(h, ctypes.byref(p))
                if p.value == os.getpid():
                    return True
        except Exception:
            return True                        # dans le doute : ne pas cacher
        return False

    def dialogue_ouvert(self):
        return any(isinstance(w, tk.Toplevel) and w is not self.bulle and w.winfo_viewable()
                   and not getattr(w, '_superpose', False)          # 26/11 : liste de fabrication en jeu
                   for w in self.root.winfo_children())

    def boucle(self):
        if not hasattr(self, 'appuis'):
            self.appuis = {}
            threading.Thread(target=self.veiller_touches, daemon=True).start()
        try:
            if self.appli:
                self.marquer(self.en_cours())
                self.en_service = self.actif()
                vivant_ = bool(self.pid) and mj_.jeu_vivant(self.pid)
                if getattr(self, '_jeu_vu', False) and not vivant_:
                    self.terrain_fin_du_jeu()                  # 22/12 (3) : jeu quitté -> mode Terrain coupé
                self._jeu_vu = vivant_
                if not self.en_service:
                    self.souris_ignoree('appli normale en veille (le menu en jeu répond, ou jeu introuvable)')
                    self.root.after(500, self.boucle)
                    return
                if not self.version_vue:                       # 25/11 : jeu trouvé -> version vérifiée une fois
                    self.verifier_version()
            elif not mj_.jeu_vivant(self.pid):
                self.terrain_fin_du_jeu()                      # 22/12 (3) : jeu quitté -> mode Terrain coupé
                self.fermer()
                return
            else:
                self.en_service = not self.appli_prioritaire()
                if not self.en_service:                        # 26/11 : l'appli normale répond à ma place
                    self.souris_ignoree("menu en jeu muet : l'appli normale a un plan en cours et répond")
                    self.appuyees.clear()
                    self.root.after(200, self.boucle)
                    return
            s = session_monde()
            if s != self.session:
                if self.session and not s and not self.appli:  # déconnexion du monde : plan oublié
                    self.oublier_plan()
                    self.cacher(rendre=False)
                self.session = s
            r = role_monde()
            if r != self.role:                                 # 01/12 : invité / serveur -> prévenu une fois
                if r == 2:
                    self.journal("monde d'un autre joueur (invité ou serveur) : mod inactif")
                    self.dire(INVITE, 15000)
                self.role = r
            fg = u32.GetForegroundWindow()
            p = wintypes.DWORD()
            u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
            jeu_devant = p.value == self.pid
            moi_devant = p.value == os.getpid()
            if self.appli:
                pass                                           # appli normale : pas de menu F10
            elif (jeu_devant or moi_devant) and self.touche('touche_menu'):
                self.cacher() if self.visible else self.montrer()
            elif self.visible and jeu_devant and time.time() - self.montre_a > 0.5 and not self.dialogue_ouvert():
                self.cacher(rendre=False)                      # clic dans le jeu : l'appli disparaît
            elif self.visible and not jeu_devant and not self.est_a_moi(fg) and time.time() - self.montre_a > 0.5:
                # 25/11 (demande : « quand je change de page le mod ne doit pas rester ») : autre application devant
                # (Alt + Tab, navigateur…) -> le menu se cache (3 relevés de suite : pas sur un passage éclair)
                self.hors_jeu_n = getattr(self, 'hors_jeu_n', 0) + 1
                if self.hors_jeu_n >= 3:
                    self.hors_jeu_n = 0
                    self.cacher(rendre=False)
            if jeu_devant or moi_devant:
                self.hors_jeu_n = 0
            # 25/11 (demande : « une touche pour aller direct dans ce menu ») : « Chercher dans les coffres »
            if (jeu_devant or moi_devant) and self.touche('touche_coffres'):
                ouvrir_ = getattr(self.root, '_ouvrir_coffres', None)
                if ouvrir_:
                    if not self.appli and not self.visible:
                        self.montrer()
                    ouvrir_()
            if jeu_devant and self.touche('touche_masquer'):
                if coffre_montre(self.engine.work):            # 25/11 : repère du coffre montré : effacé d'abord
                    effacer_coffre_montre(self.engine.work)
                    self.dire('Repère du coffre effacé.', 3000)
                else:
                    self.masquer()
            if jeu_devant and self.touche('touche_terrain'):          # 17/12 : mode Terrain marche / arrêt
                self.pinceau_basculer()
            self.touches_terrain(jeu_devant)                   # 17/12 (2) : SES raccourcis, Coller / Annuler libres
            if jeu_devant and self.touche('touche_coller'):
                alerte_ = self.alerte_version()                # 25/11 : jeu mis à jour, mod pas prêt -> on le redit
                if alerte_:
                    self.journal(f'Coller : alerte de version ({alerte_})')
                    self.dire(alerte_, 10000)
                elif (self.engine.paste_plan or self.zone() or self.copie()) and self.masque():
                    self.dire(f"Plan masqué : {self.t['touche_masquer']} pour le réafficher avant de coller.", 3000)
                else:
                    self.coller()
            if jeu_devant and self.touche('touche_annuler'):
                if coffre_montre(self.engine.work):            # 25/11 : repère du coffre montré (jamais « annuler
                    effacer_coffre_montre(self.engine.work)    # le dernier collage » à la place)
                    self.dire('Repère du coffre effacé.', 3000)
                elif getattr(self, 'coffre_pris', None):       # 24/11 : coffre pris -> lâché
                    self.coffre_pris = None
                    self.engine.coffre_fantome = None
                    self.dire('Coffre lâché (il reste à sa place).', 3000)
                elif getattr(self, 'zone_a', None) is not None:   # 25/11 : sélection de zone abandonnée
                    self.fin_selection()
                    self.dire('Sélection de zone abandonnée.', 3000)
                elif self.zone():                                # 25/11 : zone capturée abandonnée
                    self.engine.zone_fantome = None
                    self.dire('Zone abandonnée.', 3000)
                elif self.engine.paste_plan:                     # plan en cours de placement : on l'abandonne
                    self.journal('Annuler : plan abandonné')
                    self.abandon_a = time.time()
                    self.oublier_plan()
                    self.dire('Plan abandonné.', 3000)
                elif self.copie():                             # copie du cadre : rangée jusqu'au prochain cadre
                    self.engine.copie_rangee = True
                    self.dire('Copie du cadre abandonnée (elle revient si tu changes le cadre).', 3000)
                elif time.time() - getattr(self, 'abandon_a', 0) < 6:
                    # 22/12 : 2e appui juste après l'abandon d'un plan = impatience, pas « annuler le dernier collage »
                    self.dire('Plan abandonné.', 3000)
                else:
                    self.annuler()
            if jeu_devant and self.touche('touche_prendre_coffre'):     # 24/11 : un coffre seul
                # 25/11 (demande : « même raccourci que le coffre ; si ce n'est pas un coffre, il demande un 2e point »)
                # 26/11 (demande : « Maj + X prend toujours une zone ») : le coffre visé est TOUJOURS testé d'abord,
                # même pendant une sélection de zone (avant : sélection en cours -> 2e coin, jamais le coffre)
                self.prendre_coffre()
            if jeu_devant and self.touche('touche_poser_coffre'):
                self.poser_coffre()
            if jeu_devant and self.touche('touche_tourner'):          # 24/11 : tourner le coffre pris (F7)
                self.tourner_coffre()
            if (jeu_devant or moi_devant) and self.touche('touche_souris_liste'):  # 25/11 : souris libre
                self.journal(f"touche souris liste ({self.t.get('touche_souris_liste')}) : jeu devant {jeu_devant}, "
                             f"moi devant {moi_devant}, menu visible {self.visible}")
                import fabrication_en_jeu
                fabrication_en_jeu.souris(self)
            elif not (jeu_devant or moi_devant):
                self.souris_ignoree(f'1er plan = processus {p.value} (jeu {self.pid}, moi {os.getpid()})')
            if (jeu_devant or moi_devant) and self.touche('touche_fabrication'):   # 26/11 : liste superposée
                import fabrication_en_jeu
                fabrication_en_jeu.raccourci(self)
            if (jeu_devant or moi_devant) and self.touche('touche_suivis'):       # 30/11 : objets suivis
                import suivis_en_jeu
                suivis_en_jeu.raccourci(self)
            for k_, sens_ in (('touche_vue_haut', 1), ('touche_vue_bas', -1)):      # 17/12 : vue de dessus
                # 20/12 : Page préc. / suiv. montent aussi le fantôme (fantome.py) : plan, zone ou coffre en cours ->
                # ces touches restent au fantôme, la caméra ne bouge pas
                # 22/12 (3) (demande : « je n'arrivais plus à reculer avec Page préc. / suiv. en mode Terrain ») :
                # aussi quand la visée à la souris a le 1er plan (le jeu n'est alors pas devant)
                if (jeu_devant or self.souris_devant()) and self.touche(k_) and not (self.t.get(k_) in (self.t.get('touche_f_monter'),
                                                                             self.t.get('touche_f_descendre'))
                                                           and self.en_cours()):
                    self.vue_dessus_cran(sens_)
            if (jeu_devant or moi_devant) and self.touche('touche_aide'):          # 25/11 : aide-mémoire
                import aide_touches
                r_ = aide_touches.basculer(self.root, None, self.journal, self.pid)
                self.journal(f'aide-mémoire : {r_}')
        except Exception as e:
            self.log(f'en jeu : {e!r}')
        self.root.after(40, self.boucle)

    # ------------------------------------------------------------------ pinceau de terrain (17/12)
    def pinceau_actif(self):
        import pinceau_terrain as pt
        return pt.voulu() and pt.etat()['actif']

    def pinceau_basculer(self, oui=None):
        """17/12 (2) : mode Terrain allumé / coupé : barre des matières en bas du jeu, caméra un peu au-dessus
        (vue_dessus.py) remise comme avant à l'arrêt"""
        import pinceau_terrain as pt
        if not pt.voulu():
            return
        e = pt.etat()
        oui = (not e['actif']) if oui is None else bool(oui)
        e = pt.ecrire_etat(actif=oui)
        self._souris_a_prendre = bool(oui and e.get('souris'))      # 22/12 : la souris au pinceau dès l'allumage
        if oui:
            self.dire(f"Mode Terrain : {pt.NOMS_OUTILS[e['outil']]}, {e['rayon']} m, {pt.NOMS_MODES[e['mode']]}. "
                      f"{nom_lisible(self.t.get('touche_t_appliquer'))} : appliquer", 5000)
        else:
            self.dire('Mode Terrain coupé.', 3000)
        self.terrain_camera(oui and e.get('camera', True))
        self.barre_terrain_maj()
        getattr(self.root, '_maj_pinceau', lambda: None)()

    def terrain_camera(self, oui):
        """caméra du mode Terrain : vue de dessus au cran HAUTEUR_CAMERA ; à l'arrêt, remise comme avant SEULEMENT
        si c'est le mode Terrain qui l'avait allumée (une vue de dessus déjà active reste comme elle était)"""
        import pinceau_terrain as pt
        import vue_dessus
        if not self.pid or os.environ.get('COMPAGNON_INVISIBLE'):
            if oui:
                self.camera_terrain = True
            return
        v = vue_dessus.vue(self.pid, log=self.journal)
        a_nous = getattr(self, 'camera_terrain', False)

        def travail():
            if oui:
                if v.actif():
                    return None                              # vue de dessus déjà là : on n'y touche pas
                return 'allumee' if v.activer(pt.HAUTEUR_CAMERA) else None
            if a_nous and v.actif():
                v.desactiver()
                return 'eteinte'
            return None

        def fini(r):
            if isinstance(r, Exception):
                self.journal(f'mode Terrain : caméra impossible ({r!r})')
                return
            if r == 'allumee':
                self.camera_terrain = True
            elif r == 'eteinte' or not oui:
                self.camera_terrain = False
            maj_ = getattr(self.root, '_maj_vue_dessus', None)
            if maj_:
                self.root.after(0, maj_)
        vue_dessus.en_fond(travail, fini)

    def barre_terrain_maj(self, montrer=None):
        """barre des matières en bas du jeu : montrée si le mode Terrain est allumé et le jeu (ou l'appli) devant,
        menu F10 fermé"""
        import pinceau_terrain as pt
        try:
            if getattr(self, 'barre_terrain', None) is None:
                if not pt.allume():
                    return None
                import barre_terrain
                self.barre_terrain = barre_terrain.Barre(self.root, self.pid, self.terrain_matiere,
                                                         rendre_focus=self.rendre_focus_au_jeu, journal=self.journal,
                                                         changer=self.terrain_changer)
            if montrer is None:
                montrer = (pt.allume() and bool(self.pid) and not getattr(self, 'visible', False)
                           and mj_.jeu_ou_moi_devant(self.pid))
            return self.barre_terrain.maj(montrer, aide=self.aide_souris())
        except Exception as x:
            self.journal(f'barre du mode Terrain : {x!r}')
            return None

    def terrain_fin_du_jeu(self):
        """22/12 (3) (demande : « quand je quitte le jeu, ça doit couper le mode Terrain ») : état écrit coupé, visée
        à la souris lâchée, barre cachée ; l'appli se remet à jour (bouton « Allumer le mode Terrain »)"""
        import pinceau_terrain as pt
        try:
            if pt.etat().get('actif'):
                pt.ecrire_etat(actif=False)
                self.journal('jeu quitté : mode Terrain coupé')
            self._souris_a_prendre = False
            s_ = getattr(self, '_souris_t', None)
            if s_ is not None:
                s_.lacher()
            b_ = getattr(self, 'barre_terrain', None)
            if b_ is not None:
                b_.cacher()
            getattr(self.root, '_maj_pinceau', lambda: None)()
        except Exception as x:
            self.journal(f'fin du jeu : mode Terrain ({x!r})')

    def aide_souris(self):
        """22/12 (2) (demande : « il faut que les raccourcis soient visibles quelque part ») : ligne d'aide de la
        barre du bas quand on vise à la souris ; None si l'option est décochée"""
        import pinceau_terrain as pt
        if not pt.etat().get('souris'):
            return None
        s = getattr(self, '_souris_t', None)
        if s is None or not s.pris:
            return 'Clic du milieu : souris au pinceau'
        # 22/12 (3) (demande : « il n'y a pas le zoom / dézoom de la vue ») : Page préc. / suiv. ajoutées
        return ('Clic gauche (maintenu) : appliquer · Molette : taille · Clic droit ou Échap : souris au jeu · {0} : défaire · '
                '{1} / {2} : matière · {3} / {4} : vue plus haute / plus basse · '
                'Clic sur la barre : matière, outil, taille').format(
            nom_lisible(self.t.get('touche_t_annuler')) or '-', nom_lisible(self.t.get('touche_t_mat_prec')) or '-',
            nom_lisible(self.t.get('touche_t_mat_suiv')) or '-', nom_lisible(self.t.get('touche_vue_haut')) or '-',
            nom_lisible(self.t.get('touche_vue_bas')) or '-')

    def terrain_changer(self, cle, sens):
        """22/12 (2) : clic sur l'outil / la taille de la barre du bas (clic = suivant, clic droit = précédent)"""
        import pinceau_terrain as pt
        e = pt.changer(cle, sens)
        s = getattr(self, '_souris_t', None)
        if cle == 'rayon' and s is not None:
            s.rayon_m = float(e['rayon'])
        self.barre_terrain_maj()
        getattr(self.root, '_maj_pinceau', lambda: None)()
        return e

    def terrain_matiere(self, m):
        """clic sur une matière de la barre du bas"""
        import pinceau_terrain as pt
        pt.ecrire_etat(materiau=m)
        self.barre_terrain_maj()
        getattr(self.root, '_maj_pinceau', lambda: None)()

    # ------------------------------------------------------------------ 22/12 viser à la souris (souris_terrain.py)
    def souris_terrain(self):
        s = getattr(self, '_souris_t', None)
        if s is None:
            import souris_terrain as st
            s = self._souris_t = st.Souris(self.root, self.pid, self.pinceau_souris, self.taille_souris,
                                           self.souris_rendue, self.journal)
            s.glisser = self.pinceau_glisse                    # 22/12 (4) : clic maintenu en glissant
        return s

    def souris_devant(self):
        s = getattr(self, '_souris_t', None)
        return bool(s is not None and s.devant())

    def souris_terrain_maj(self, jeu_devant):
        """surface « viser à la souris » : prise à l'allumage du mode et au clic du milieu dans le jeu ; lâchée si le
        mode est coupé, l'option décochée, le menu F10 ouvert ou une autre application devant"""
        import pinceau_terrain as pt
        s = getattr(self, '_souris_t', None)
        if getattr(self, 'appli', False) or not self.pid or not pt.allume() or getattr(self, 'visible', False):
            if s is not None and s.pris:
                s.lacher()
            if not pt.allume():
                self._souris_a_prendre = False
            return
        if s is not None and s.pris:
            fg = u32.GetForegroundWindow()
            p = wintypes.DWORD()
            u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
            if p.value != os.getpid():                    # Alt + Tab, jeu repris… : la surface ne bloque rien
                s.lacher()
                self.barre_terrain_maj()
                return
            b = getattr(self, 'barre_terrain', None)       # 22/12 (2) : la barre du bas reste cliquable : la
            r = b.rect() if b is not None else None        # surface ne la couvre pas (région découpée)
            s.exclure([r] if r else [])
            return
        import souris_terrain as st
        if getattr(self, '_kiln', None) is None:
            self._kiln = st.Kiln()
        kiln = self._kiln.relever(jeu_devant)
        milieu = jeu_devant and st.bouton_milieu()
        if not (milieu or getattr(self, '_souris_a_prendre', False)) or not jeu_devant:
            return
        if kiln:                                          # fenêtre de Kiln ouverte : pas de pinceau par-dessus
            if milieu:
                self.dire('Ferme d\'abord la fenêtre de Kiln (Inser), puis clic du milieu.', 4000)
            return
        if not pt.etat().get('souris'):
            self._souris_a_prendre = False
            return
        self._souris_a_prendre = False
        s = self.souris_terrain()
        s.pid = self.pid
        s.prendre(pt.etat().get('rayon'))
        b = getattr(self, 'barre_terrain', None)
        if b is not None:
            try:
                b.win.lift()                              # la barre reste cliquable au-dessus de la surface
                r = b.rect()
                s.exclure([r] if r else [])
            except Exception:
                pass
        self.barre_terrain_maj()                          # ligne d'aide de la souris
        self.dire('Souris au pinceau : clic = appliquer, molette = taille, clic droit = souris au jeu.', 4000)

    def pinceau_souris(self, x, y, l, h):
        """22/12 (4) (demande : « quand on reste clic gauche appuyé et qu'on bouge, ça doit faire l'action sur tout
        le mouvement de la souris ») : le clic gauche commence un GESTE ; glisser y ajoute des points
        (pinceau_glisse), relâcher le finit. Un fil à part lit la visée et écrit, par paquets, pendant que le rond
        suit la souris ; un clic simple = un geste d'un seul coup (comme avant). Pipette : un clic."""
        import queue
        import pinceau_terrain as pt
        e = pt.etat()
        if e['outil'] == 'pipette':
            self.pinceau(souris=(x, y, l, h))
            return
        if self.invite():
            return
        alerte_ = self.alerte_version()
        if alerte_:
            self.dire(alerte_, 10000)
            return
        g = {'file': queue.Queue(), 'fin': False, 'e': e, 'geste': pt.nouveau_geste(), 'envois': 0,
             'erreur': None, 'texte': None}
        g['file'].put((x, y, l, h))
        if not hasattr(self, '_gestes_v'):
            self._gestes_v, self._gestes, self._gestes_fil = threading.Lock(), queue.Queue(), False
        with self._gestes_v:
            if not self._gestes_fil:
                if self.occupe:                        # autre opération (collage…) en cours
                    self._geste_t = None
                    self.dire('Patiente : une opération est en cours.')
                    return
                self.occupe = self._gestes_fil = True
                threading.Thread(target=self.gestes_fil, daemon=True).start()
            self._geste_t = g
            self._gestes.put(g)                        # un geste encore en écriture : celui-ci attend son tour

    def pinceau_glisse(self, etape, x=None, y=None, l=None, h=None):
        g = getattr(self, '_geste_t', None)
        if g is None or g['fin']:
            return
        if etape == 'fin':
            g['fin'] = True
            g['file'].put(None)
        else:
            g['file'].put((x, y, l, h))

    def gestes_fil(self):
        import queue
        try:
            while True:
                with self._gestes_v:
                    try:
                        g = self._gestes.get_nowait()
                    except queue.Empty:
                        self._gestes_fil = self.occupe = False
                        return
                try:
                    self.geste_travail(g)
                except Exception as x:
                    self.journal(f'pinceau (geste) : {x!r}')
                    self.root.after(0, self.dire, f'✘ Erreur : {x}')
        finally:
            with self._gestes_v:
                if self._gestes_fil:
                    self._gestes_fil = self.occupe = False

    def geste_travail(self, g, limite=48):
        """points du geste -> visées (terrain gardé en morceaux) -> envois au mod, chacun une boîte d'au plus
        `limite` cases de côté ; les points à moins d'un demi-rayon du précédent sont sautés"""
        import math
        import queue
        import pinceau_terrain as pt
        import souris_terrain as st
        e, ge = g['e'], g['geste']
        s_ = self.souris_terrain()
        morc_ = s_.morceaux
        rv = pt.rayon_voxels(e['rayon'])
        pas = max(1.0, rv * 0.5)
        dernier, fini, total = None, False, 0
        self.root.after(0, self.dire, f"{pt.NOMS_OUTILS[e['outil']]}…", 30000)
        while not fini:
            try:
                lot = [g['file'].get(timeout=20)]
            except queue.Empty:                    # bouton relâché jamais vu : le geste s'arrête là
                break
            while True:
                try:
                    lot.append(g['file'].get_nowait())
                except queue.Empty:
                    break
            visees = []
            for it in lot:
                if it is None:
                    fini = True
                    continue
                try:
                    case, point, cam = st.visee(self.pid, *it, morc_)
                except RuntimeError as x:
                    g['erreur'] = str(x)
                    continue
                if point is None:
                    continue
                c_ = tuple(v * 2 for v in point)
                if dernier is not None and math.dist(c_, dernier) < pas:
                    continue
                dernier = c_
                visees.append((case, point, cam))
                s_.noter_distance(math.dist(point, cam))
            for paquet in pt.paquets(visees, rv, limite):
                try:
                    texte, _m, n_ = pt.appliquer(paquet[0], e['outil'], e['rayon'], e['materiau'], e['mode'],
                                                 getattr(self.engine, 'path', None), log=lambda *a: None,
                                                 capturer=morc_.lire, visees=paquet, geste=ge)
                except RuntimeError as x:
                    g['erreur'] = str(x)
                    continue
                if n_:
                    morc_.ecrire(ge.get('neuf') or {})          # le terrain gardé suit ce qui est posé
                    g['envois'] += 1
                    total += n_
                    g['texte'] = texte
                    self.noter_action(('plan', None))
                    getattr(self.engine, "apres_direct", lambda: None)()
        if ge['noms']:
            if not hasattr(self, 'gestes_terrain'):
                self.gestes_terrain = []
            self.gestes_terrain.append(list(ge['noms']))
        if g['envois'] > 1:
            texte = pt._tr(f"{pt.NOMS_OUTILS[e['outil']]} : {ge['cases']} case(s) changée(s)")
        else:
            texte = g['texte']
        if texte and g['envois']:
            texte += f" — {nom_lisible(self.t.get('touche_t_annuler'))} : annuler"
        elif g['erreur']:
            texte = f"Pinceau : rien changé : {g['erreur']}"
        else:
            texte = f"{pt.NOMS_OUTILS[e['outil']]} : rien à changer ici"
        self.root.after(0, self.dire, texte, 6000)

    def annuler_geste_terrain(self):
        """22/12 (4) : touche « défaire » du mode Terrain = TOUT le dernier geste (ses envois, du dernier au
        premier) ; sinon (rien d'autre fait entre-temps ?) une annulation normale"""
        h_ = getattr(self, 'gestes_terrain', [])
        noms = h_.pop() if h_ else None
        if not noms or len(noms) < 2 or self.invite():
            self.annuler()
            return
        import glob
        liste = sorted((f for f in glob.glob(os.path.join(vf.DOSSIER_FF, 'annulation', 'annuler-*.ffp'))
                        if not os.path.basename(f).startswith('annuler-annuler-')), key=os.path.getmtime)
        derniers = liste[-len(noms):]
        if len(derniers) < len(noms) or not all(any(os.path.basename(f).startswith(f'annuler-{n}-') for n in noms)
                                                for f in derniers):
            self.annuler()
            return

        def travail():
            self.root.after(0, self.dire, 'Annulation…', 60000)
            r = None
            for _ in noms:
                n = vf.annuler(dossier=vf.DOSSIER_FF, log=lambda *a: None)
                r = vf.attendre_resultat(n, dossier=vf.DOSSIER_FF, delai=120, log=lambda *a: None)
                if not (r and r.startswith('OK')):
                    break
                self.action_annulee()
            getattr(self.engine, "apres_direct", lambda: None)()
            self.root.after(0, self.dire, ('↺ ' + mj_.resume(r)) if r else '✘ Pas de réponse du mod', 8000)
        self.en_fond(travail)

    def taille_souris(self, sens):
        import pinceau_terrain as pt
        e = pt.changer('rayon', sens)
        self.barre_terrain_maj()
        getattr(self.root, '_maj_pinceau', lambda: None)()
        return e['rayon']

    def souris_rendue(self):
        """clic droit / Échap sur la surface : le jeu reprend la souris (clic du milieu en jeu pour revenir)"""
        h, _ = mj_.fenetre_jeu(self.pid)
        if h:
            try:
                u32.SetForegroundWindow(h)
            except Exception:
                pass
        self.barre_terrain_maj()
        self.dire('Souris rendue au jeu. Clic du milieu : souris au pinceau.', 3000)

    def touches_terrain(self, jeu_devant):
        """17/12 (2) : raccourcis du mode Terrain (role_utile : seulement mode allumé) ; barre tenue à jour"""
        import pinceau_terrain as pt
        self.souris_terrain_maj(jeu_devant)                      # 22/12 : viser à la souris (option)
        if jeu_devant or self.souris_devant():
            if self.touche('touche_t_appliquer'):
                self.pinceau()
            if self.touche('touche_t_annuler'):
                s_ = getattr(self, '_souris_t', None)
                if s_ is not None:
                    s_.morceaux.oublier()                        # 22/12 (3) : le terrain revient : tout relire
                self.annuler_geste_terrain()                     # 22/12 (4) : tout le dernier geste
            for k, cle, sens in (('touche_t_mat_prec', 'materiau', -1), ('touche_t_mat_suiv', 'materiau', 1),
                                 ('touche_t_outil_prec', 'outil', -1), ('touche_t_outil_suiv', 'outil', 1),
                                 ('touche_t_plus', 'rayon', 1), ('touche_t_moins', 'rayon', -1)):
                if self.touche(k):
                    e = pt.changer(cle, sens)
                    if cle == 'outil':
                        self.dire(pt.NOMS_OUTILS[e['outil']], 1500)
                    elif cle == 'rayon':
                        self.dire(f"{e['rayon']} m", 1500)
                    self.barre_terrain_maj()
                    getattr(self.root, '_maj_pinceau', lambda: None)()
        self.barre_n = getattr(self, 'barre_n', 0) + 1           # barre : 5 fois / s suffit (boucle à 25 / s)
        if self.barre_n % 5 == 0:
            self.barre_terrain_maj()

    def pinceau(self, outil=None, souris=None):
        """17/12 : applique l'outil du pinceau de terrain là où l'on vise (le mod capture, on calcule, le mod pose) ;
        22/12 : souris = (x, y, largeur, hauteur) dans la zone client du jeu -> là où pointe la souris"""
        import pinceau_terrain as pt
        if self.invite():
            return
        alerte_ = self.alerte_version()
        if alerte_:
            self.dire(alerte_, 10000)
            return
        e = pt.etat()
        if outil:                                              # raccourci Pipette : sans changer d'outil
            e['outil'] = outil

        def travail():
            self.root.after(0, self.dire, f"{pt.NOMS_OUTILS[e['outil']]}…", 30000)
            capt_ = morc_ = None
            if souris:
                import souris_terrain as st
                s_ = self.souris_terrain()
                morc_ = s_.morceaux                    # 22/12 (3) : terrain lu par morceaux, gardé pendant la visée
                try:
                    case, point, cam = st.visee(self.pid, *souris, morc_)
                except RuntimeError as x:
                    self.root.after(0, self.dire, f'Pinceau : rien changé : {x}', 6000)
                    return
                capt_ = morc_.lire
                import math
                s_.noter_distance(math.dist(point, cam))
            else:
                case, point, cam = self.lire_visee()
            if case is None:
                self.root.after(0, self.dire, 'Vise le terrain en mode construction.', 6000)
                return
            try:
                texte, m, n_ = pt.appliquer((case, point, cam), e['outil'], e['rayon'], e['materiau'], e['mode'],
                                        getattr(self.engine, 'path', None), log=lambda *a: None, capturer=capt_)
            except RuntimeError as x:
                self.root.after(0, self.dire, f'Pinceau : rien changé : {x}', 8000)
                return
            if m is not None:                                  # pipette : matière choisie
                pt.ecrire_etat(materiau=m)
                self.root.after(0, lambda: getattr(self.root, '_maj_pinceau', lambda: None)())
                self.root.after(0, self.barre_terrain_maj)
            elif n_:
                if morc_ is not None:                  # terrain changé : ses morceaux seront relus
                    c_ = tuple(int(math.floor(v * 2)) for v in point)
                    r_ = pt.rayon_voxels(e['rayon']) + 2
                    morc_.oublier(tuple(v - r_ for v in c_), tuple(v + r_ for v in c_))
                self.noter_action(('plan', None))
                getattr(self.engine, "apres_direct", lambda: None)()
                texte += f" — {nom_lisible(self.t.get('touche_t_annuler'))} : annuler"
            self.root.after(0, self.dire, texte, 6000)
        self.en_fond(travail)

    def vue_dessus_cran(self, sens):
        """17/12 : vue de dessus un cran plus haute (+1) / plus basse (-1) ; l'active si elle ne l'était pas"""
        import vue_dessus
        if not self.pid:
            return
        v = vue_dessus.vue(self.pid, log=self.journal)

        def travail():
            if not v.actif():
                return v.hauteur() if v.activer() else None
            return v.changer_hauteur(sens)

        def fini(h):
            if isinstance(h, Exception) or h is None:
                self.journal(f'vue de dessus : échec ({h!r})')
                self.root.after(0, self.dire, 'Vue de dessus impossible pour le moment.', 4000)
            else:
                if h < 1:
                    self.root.after(0, self.dire, 'Vue de dessus : vue normale', 2500)
                else:
                    self.root.after(0, self.dire, f'Vue de dessus : {h:.0f} m, avec le marteau en main', 3500)
                maj_ = getattr(self.root, '_maj_vue_dessus', None)
                if maj_:
                    self.root.after(0, maj_)
                s_ = getattr(self, '_souris_t', None)
                if s_ is not None and s_.pris:                 # 22/12 (3) : le rayon de la souris suit la caméra
                    self.root.after(0, s_.rafraichir_camera)
        vue_dessus.en_fond(travail, fini)

    # ------------------------------------------------------------------ bulle
    def dire(self, texte, duree=5000):
        if os.environ.get('COMPAGNON_INVISIBLE'):
            print('[bulle]', texte, flush=True)
            return
        if self.bulle is None:
            b = tk.Toplevel(self.root)
            b._flottante = True              # 25/11 : aide_touches.etat_premier_plan (la liste ne se cache pas)
            b.overrideredirect(True)
            b.attributes('-topmost', True)
            b.attributes('-alpha', 0.92)
            b.configure(bg='#11151b')
            self.bulle_txt = tk.Label(b, bg='#11151b', fg='#e8e8e8', font=('Segoe UI', 11), padx=16, pady=8)
            self.bulle_txt.pack()
            self.bulle = b
        self.bulle_txt.configure(text=texte)
        self.bulle.update_idletasks()
        _, rect = mj_.fenetre_jeu(self.pid)
        w = self.bulle.winfo_reqwidth()
        # 24/11 : sous la barre du fantôme (elle cachait « Déplacement du coffre… »)
        x, y = ((rect[0] + rect[2] - w) // 2, rect[1] + 130) if rect else (100, 130)
        self.bulle.geometry(f'+{x}+{y}')
        avant = u32.GetForegroundWindow()            # 26/11 : fenêtre active AVANT la bulle (appli normale : rendue)
        if mj_.jeu_ou_moi_devant(self.pid):          # 29/11 : pas par-dessus une autre fenêtre (Excel…)
            self.bulle.deiconify()
            self.bulle.lift()
            self.rendre_focus_au_jeu(avant)
        if self.bulle_id:
            self.root.after_cancel(self.bulle_id)
            self.bulle_id = None
        mj_.bulle_suivre(self.root, self.bulle, self.pid, duree)

    def progres_jeu(self, texte):
        """01/12 (demande : « la barre je la vois pas en continu, que quand je fais F10 ») : préparation des données
        du jeu montrée EN CONTINU en jeu, dans un petit bandeau à part (en bas à gauche de la fenêtre du jeu, les
        bulles restent libres) ; texte mis à jour à chaque pourcentage ; None -> caché. Caché si le jeu n'est pas
        devant ; disparaît tout seul 20 s sans nouvelle."""
        if os.environ.get('COMPAGNON_INVISIBLE'):
            print('[progres]', texte, flush=True)
            return
        b = getattr(self, 'barre_prep', None)
        if texte is None:
            if b is not None:
                b._jeton = getattr(b, '_jeton', 0) + 1
                b.withdraw()
            return
        neuf = b is None
        if neuf:
            b = tk.Toplevel(self.root)
            b._flottante = True
            b.overrideredirect(True)
            b.attributes('-topmost', True)
            b.attributes('-alpha', 0.9)
            b.configure(bg='#2b4a6b')
            self.barre_prep_txt = tk.Label(b, bg='#2b4a6b', fg='white', font=('Segoe UI', 10, 'bold'), padx=12,
                                           pady=6, justify='left', wraplength=620)
            self.barre_prep_txt.pack()
            self.barre_prep = b
        self.barre_prep_txt.configure(text=texte)
        b.update_idletasks()
        _, rect = mj_.fenetre_jeu(self.pid)
        x, y = (rect[0] + 20, rect[3] - b.winfo_reqheight() - 40) if rect else (40, 600)
        b.geometry(f'+{x}+{y}')
        if neuf or b.state() == 'withdrawn':
            avant = u32.GetForegroundWindow()
            if mj_.jeu_ou_moi_devant(self.pid):
                b.deiconify()
                b.lift()
                self.rendre_focus_au_jeu(avant)
        mj_.bulle_suivre(self.root, b, self.pid, 20000)

    @staticmethod
    def liste_souris_libre():
        """liste de fabrication de CE processus en « souris libre » (Maj + F2), ou None"""
        try:
            import fabrication_en_jeu
            f = fabrication_en_jeu.ouverte()
            return f if f is not None and f.souris_libre else None
        except Exception:
            return None

    def rendre_focus_au_jeu(self, avant=None):
        """24/11 (demande : « la 1re fois que je coupe un coffre, un petit retour Windows me sort du jeu ») : une
        bulle qui s'affiche peut prendre le 1er plan -> rendu aussitôt au jeu (sauf si l'appli est ouverte exprès)"""
        def rendre():
            if self.visible or not self.pid:
                return
            s_ = getattr(self, '_souris_t', None)
            if s_ is not None and s_.pris:                 # 22/12 : on vise à la souris : la surface reste devant
                try:
                    h_s = s_.hwnd()
                    if h_s and u32.GetAncestor(u32.GetForegroundWindow(), 2) != h_s:
                        u32.SetForegroundWindow(h_s)
                except Exception as e:
                    self.journal(f'souris terrain : 1er plan ({e!r})')
                return
            fg = u32.GetForegroundWindow()
            p = wintypes.DWORD()
            u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
            # 26/11 (demande : « Placer en jeu me renvoie dans le jeu avant que j'aie validé le message ») : appli
            # normale = fenêtre ouverte exprès (et ses messages) : on ne rend le jeu que si c'est la BULLE qui a pris
            # le 1er plan
            if self.appli and self.bulle is not None:
                try:
                    bulle = u32.GetAncestor(self.bulle.winfo_id(), 2)      # GA_ROOT
                except Exception:
                    bulle = None
                if not fg or u32.GetAncestor(fg, 2) != bulle:
                    return
                if avant and avant != fg and u32.IsWindow(avant):     # la bulle a pris le 1er plan : rendu à
                    u32.SetForegroundWindow(avant)                    # la fenêtre d'avant (appli, message ou jeu)
                    return
            if p.value == os.getpid():
                # 25/11 (demande : « Maj F2 fonctionne pas ») : CAUSE TROUVÉE. La liste de fabrication en « souris
                # libre » prend VOLONTAIREMENT le 1er plan ; la bulle « Souris libre… » affichée juste après rendait
                # aussitôt (et encore 60 ms plus tard) le 1er plan au jeu -> le jeu reprenait la souris, la liste
                # repassait en normal à la seconde suivante : rien de visible. Liste en souris libre = laissée devant
                # (si c'est la bulle qui a pris le 1er plan : rendu à la liste, pas au jeu).
                liste = self.liste_souris_libre()
                if liste is not None:
                    try:
                        h_liste = liste._hwnd()
                        if u32.GetAncestor(fg, 2) != h_liste:
                            u32.SetForegroundWindow(h_liste)
                    except Exception as e:
                        self.journal(f'bulle : 1er plan de la liste ({e!r})')
                    return
                h, _ = mj_.fenetre_jeu(self.pid)
                if h:
                    u32.SetForegroundWindow(h)
        rendre()
        self.root.after(60, rendre)

    # ------------------------------------------------------------------ collage en direct
    def en_fond(self, travail):
        if self.occupe:
            self.dire('Patiente : une opération est en cours.')
            return
        self.occupe = True

        def fil():
            try:
                travail()
            except SystemExit as e:
                self.root.after(0, self.dire, f'✘ {e}')
            except Exception as e:
                self.root.after(0, self.dire, f'✘ Erreur : {e}')
            finally:
                self.occupe = False
        threading.Thread(target=fil, daemon=True).start()

    def copie(self):
        """22/11 : plan provisoire de la copie du cadre (case « 👻 Voir la copie en fantôme » de l'appli), ou None"""
        c = getattr(self.engine, 'copie_fantome', None)
        return c if c and os.path.exists(c) else None

    def invite(self):
        """01/12 : True (et le message) si ce monde est celui d'un autre : rien ne peut y être modifié d'ici"""
        if role_monde() == 2:
            self.dire(INVITE, 8000)
            return True
        return False

    def coller(self):
        if self.invite():
            return
        plan = self.engine.paste_plan
        zone = None if plan else self.zone()          # 25/11 : zone sans bloc capturée (Maj + C)
        copie = not plan and not zone and self.copie()
        if copie:
            plan = copie
        if zone:
            plan = zone['chemin']
        if not plan or not os.path.exists(plan):
            self.dire(f"Choisis d'abord un plan dans l'appli ({self.t['touche_menu']}) puis « Coller ce plan ».")
            return
        nom = 'copie du cadre' if copie else zone['nom'] if zone else os.path.splitext(os.path.basename(plan))[0]
        k, objets = int(self.engine.rotation) % 4, bool(self.avec_objets())
        pieces = self.avec_pieces()        # 25/11 : pièces de toit toujours posées
        if zone:
            k = int(zone.get('rotation') or 0) % 4
        # 22/11 (demande : « en mode couper, F8 doit servir de déplacement ») : copie du cadre + « Déplacer »
        source = getattr(self.engine, 'copie_source', None) if copie and getattr(self.engine, 'cut', False) else None
        if zone and getattr(self.engine, 'cut', False):      # mode Déplacer : l'original de la zone est retiré
            source = {'ancre': tuple(zone['ancre']), 'marqueurs': []}
        if source:
            nom = 'déplacement de la zone' if zone else 'déplacement du cadre'

        dest = None                    # position montrée par le fantôme : lue AVANT de le cacher
        try:
            f = os.path.join(RACINE, 'compagnon', 'fantome_apercu.json')
            if time.time() - os.path.getmtime(f) < 600:
                d = json.load(open(f, encoding='utf-8')).get('dest')
                dest = tuple(int(c) for c in d) if d else None
        except (OSError, ValueError):
            dest = None
        if self.occupe:
            self.dire('Patiente : une opération est en cours.')
            return
        self.cacher_fantome(True)      # 22/11 : le fantôme disparaît dès l'appui sur F8

        def travail():
            plan_ = plan
            try:
                dest_ = dest or mj_.visee_immediate(self.pid)
                info_directe = None
                # 25/11 : « 📡 Copier en direct » retiré (copie_en_direct gardée, plus appelée ici)
                self.root.after(0, self.dire, f'Collage de « {nom} »…', 60000)
                resume = None
                sec_res = b''              # 26/11 : ressources prises en direct dans les coffres (pas en Déplacer)
                _r = None
                if not source and reglage_general('retirer_ressources', getattr(self.engine, 'work', None)):
                    try:
                        sec_res, _r = vf.retirer_ressources(plan_, dest_, self.engine.path, log=lambda *a: None)
                    except RuntimeError as e:
                        self.root.after(0, self.cacher_fantome, False)
                        self.root.after(0, self.dire, f'✘ Rien collé : {e}', 10000)
                        return
                if source:
                    base, resume = vf.deplacer(plan_, source['ancre'], dest_, k, objets=objets,
                                               marqueurs=source['marqueurs'], log=lambda *a: None, pieces=pieces)
                else:
                    retires = []           # 22/12 : « Vider la zone » aussi en direct ; F9 les repose
                    base = vf.convertir(plan_, dest_, k, None if plan_ == plan else 'copie-directe', False,
                                        objets=objets, log=lambda *a: None, pieces=pieces, ressources=sec_res,
                                        raser=self.engine.path if getattr(self.engine, 'clear_zone', False) else None,
                                        retires=retires)
                r = vf.attendre_resultat(base, delai=120, log=lambda *a: None)
                if not source and r and r.startswith('OK'):
                    vf.completer_annulation(base, retires)
            except BaseException:                              # erreur : le fantôme revient
                self.root.after(0, self.cacher_fantome, False)
                raise
            texte = mj_.resume(r) if r else '✘ Pas de réponse du mod (monde chargé ?)'
            if info_directe:
                texte += f' — {info_directe}'
            if sec_res and _r and _r.get('nom_base'):           # 25/11 : vrai nom de la base des coffres
                texte += f' — coffres de « {_r["nom_base"]} »'
            if r and r.startswith('OK') and resume and resume.get('anciens'):
                # F9 : remettre aussi les meubles retirés de l'original (si tous ont bien été retirés)
                import re as _re
                m = _re.search(r'(\d+) objet\(s\) retiré', r)
                if m and int(m.group(1)) == len(resume['anciens']):
                    vf.completer_annulation(base, resume['anciens'])
                else:
                    texte += " (F9 ne reposera pas les meubles de l'original : retrait incomplet)"
            if r and r.startswith('OK'):
                self.noter_action(('plan', None))
                getattr(self.engine, "apres_direct", lambda: None)()   # 02/12 : blocs collés ≠ blocs posés par le joueur
            if r and r.startswith('OK') and zone:              # zone collée : plus de fantôme
                self.engine.zone_fantome = None
                texte += f" — {self.t['touche_annuler']} : annuler"
                self.root.after(0, self.cacher_fantome, False)
            elif r and r.startswith('OK') and copie:             # copie du cadre : rangée jusqu'au prochain cadre
                self.engine.copie_rangee = True
                self.root.after(0, self.cacher_fantome, False)
                texte += f" — {self.t['touche_annuler']} : annuler"
                if resume and resume['coffres'] and 'non déplacé' in r:   # 24/11 : coffres déplacés par le mod
                    texte += ' (coffre(s) non déplacé(s) laissé(s) à leur place, avec leur contenu)'
            elif r and r.startswith('OK'):                     # posé : plus de fantôme ni de raccourcis
                self.root.after(0, self.oublier_plan)
                texte += f" — {self.t['touche_annuler']} : annuler"
            else:                                              # raté : le fantôme revient
                self.root.after(0, self.cacher_fantome, False)
            self.root.after(0, self.dire, texte, 8000)
        self.en_fond(travail)

    # ------------------------------------------------------------------ zone sans bloc (25/11)
    # demande : « créer une zone sans bloc comme avec le coffre ; quand je sélectionne un bout de la zone et que je me
    # déplace, je veux voir en direct ce que je vais capturer (avec le cadre jaune) ». Maj + C : 1er coin (bloc visé),
    # cadre jaune jusqu'au bloc visé (fantôme, compagnon/fantome_zone.json), Maj + C : coin opposé -> le mod capture la
    # zone EN DIRECT (capture_directe) -> elle suit la visée comme une copie : F8 colle (Déplacer : retire l'original),
    # F7 tourne, F9 abandonne.
    ZONE_JSON = os.path.join(RACINE, 'compagnon', 'fantome_zone.json')
    ZONE_MAX = 4_000_000                           # cases (≈ 64 × 32 × 64 m)

    def zone(self):
        """zone capturée qui attend d'être collée (dict de engine.zone_fantome), ou None"""
        z = getattr(self.engine, 'zone_fantome', None)
        return z if z and os.path.exists(z['chemin']) else None

    def fin_selection(self):
        self.zone_a = None
        self.engine.zone_selection = False
        try:
            os.remove(self.ZONE_JSON)
        except OSError:
            pass

    def zone_coin(self):
        if self.occupe:
            self.dire('Patiente : une opération est en cours.')
            return

        def lire():                                # lecture de la visée hors du fil Tk (recherche du curseur)
            try:
                v = mj_.visee_bloc(self.pid)
            except BaseException as e:
                self.root.after(0, self.dire, f'✘ {e}', 5000)
                return
            self.root.after(0, self.coin_lu, v)
        threading.Thread(target=lire, daemon=True).start()

    def coin_lu(self, v):
        t = self.t
        if getattr(self, 'zone_a', None) is None:
            self.zone_a = tuple(int(c) for c in v)
            self.engine.zone_selection = True
            try:
                json.dump({'a': list(self.zone_a), 't': time.time()}, open(self.ZONE_JSON, 'w'))
            except OSError:
                pass
            self.dire(f"1er coin de la zone posé : va au coin opposé (le cadre jaune suit), vise-le et appuie sur "
                      f"{t['touche_prendre_coffre']} — {t['touche_annuler']} : abandonner. (Un coffre tout neuf "
                      f"pas encore enregistré par le jeu n'est pas reconnu : il donne aussi un coin.)", 8000)
            return
        a, b = self.zone_a, tuple(int(c) for c in v)
        self.fin_selection()
        lo = tuple(min(p, q) for p, q in zip(a, b))
        hi = tuple(max(p, q) for p, q in zip(a, b))
        d = [h - l + 1 for l, h in zip(lo, hi)]
        if d[0] * d[1] * d[2] > self.ZONE_MAX:
            self.dire(f'✘ Zone trop grande ({d[0] / 2:g} × {d[1] / 2:g} × {d[2] / 2:g} m) : recommence plus petit.',
                      6000)
            return
        objets = bool(self.avec_objets())

        def travail():
            self.root.after(0, self.dire, 'Capture de la zone dans le jeu…', 60000)
            zf, msg = self.capturer_zone(a, lo, hi, objets, self.avec_pieces())
            if zf is None:
                self.root.after(0, self.dire, f'✘ Zone non capturée : {msg}', 8000)
                return
            self.engine.zone_fantome = zf
            mode = "DÉPLACER (l'original sera retiré)" if getattr(self.engine, 'cut', False) else 'coller'
            self.root.after(0, self.dire, f"✔ {zf['nom']} capturée ({msg}) : vise et appuie sur "
                                          f"{t['touche_coller']} pour la {mode} — {t['touche_tourner']} : tourner, "
                                          f"{t['touche_annuler']} : abandonner.", 10000)
        self.en_fond(travail)

    def capturer_zone(self, a, lo, hi, objets, pieces=False):
        """(engine.zone_fantome, message) ou (None, raison). Point d'ancrage = 1er coin, au BAS de la zone"""
        import datetime
        import capture_directe as cd
        import plans
        import vers_shroudforge as vs
        d = [h - l + 1 for l, h in zip(lo, hi)]
        nom = f'Zone {d[0] / 2:g} × {d[1] / 2:g} × {d[2] / 2:g} m'
        ancre = (a[0], lo[1], a[2])
        try:                     # fiches complètes (noms des coffres…) de ce qui est déjà dans la sauvegarde
            base = plans.extract(open(self.engine.path, 'rb').read(), lo, hi, ancre, nom, with_objects=objets,
                                 log=lambda *x: None)
        except BaseException:    # hors des zones de base, sauvegarde illisible… : rien de la sauvegarde
            base = {'format': plans.FORMAT, 'version': 1, 'name': nom,
                    'date': datetime.datetime.now().isoformat(timespec='seconds'), 'size': d,
                    'anchor': [p - q for p, q in zip(ancre, lo)], 'materials': {}, 'voxels': '', 'entities': [],
                    'pieces': []}
        try:
            table = vs.table_materiaux(self.engine.path)
            pl, msg = cd.rafraichir(base, lo, hi, table, (), objets=objets, delai=60, log=self.log, pieces=pieces)
        except Exception as e:
            self.log(f'zone : {e!r}')
            return None, str(e)
        if pl is None:
            return None, 'pas de réponse du mod (mis à jour ? monde chargé ?)'
        chemin = os.path.join(RACINE, 'compagnon', 'zone_fantome.ecplan')
        plans.save(pl, chemin + '.tmp')
        os.replace(chemin + '.tmp', chemin)
        n = len(pl['entities'])
        return {'chemin': chemin, 'v': time.time(), 'nom': nom, 'rotation': 0, 'ancre': ancre,
                'boite': (lo, hi)}, f'{n} objet(s)'

    def avec_pieces(self):
        """pièces de toit posées par « Coller » (mod du 25/11) et retirées par « Annuler » : TOUJOURS (25/11 :
        « c'est évident qu'on importe le toit tout le temps » ; avant : case « 🏠 Pièces de toit en direct », retirée)"""
        return True

    def copie_en_direct(self, plan, objets, pieces=False):
        """25/11 (demande : « copier en direct ») : la copie du cadre RELUE DANS LE JEU par le mod (capture_directe) ;
        -> (chemin du plan à coller, message) ; sans réponse du mod : la copie de la sauvegarde (plan inchangé)"""
        import capture_directe as cd
        import plans
        import vers_shroudforge as vs
        b = self.engine.copie_boite
        self.root.after(0, self.dire, 'Lecture de la copie dans le jeu…', 60000)
        try:
            table = vs.table_materiaux(self.engine.path)
            pl, msg = cd.rafraichir(plans.load(plan), b['lo'], b['hi'], table, b['marqueurs'], objets=objets,
                                    delai=30, log=self.log, pieces=pieces)
        except Exception as e:
            self.log(f'copie en direct : {e!r}')
            return plan, 'copie en direct impossible (copie de la sauvegarde)'
        if pl is None:
            return plan, msg
        chemin = os.path.join(RACINE, 'compagnon', 'copie_directe.ecplan')
        plans.save(pl, chemin + '.tmp')
        os.replace(chemin + '.tmp', chemin)
        self.log(msg)
        return chemin, msg

    # ------------------------------------------------------------------ un coffre seul (24/11)
    # demande : « une touche pour déplacer UNIQUEMENT UN coffre : Maj + X devant un coffre, puis Maj + V pour le poser
    # à un autre endroit ». Le coffre (avec son contenu) est remplacé par le mod (FFMOV1, rangée par rangée).
    def coffres_connus(self):
        """coffres de la sauvegarde, positions corrigées des déplacements faits depuis (la sauvegarde retarde)"""
        import inventaire
        bouges = getattr(self, 'coffres_bouges', {})
        out = []
        try:                    # 26/11 : ateliers à stock aussi (forge, fonderie, four, séchoir…)
            ats = inventaire.ateliers(self.engine.path)
        except Exception as e:
            self.log(f'ateliers : {e!r}')
            ats = []
        for c in inventaire.coffres(self.engine.path) + ats:
            pos = tuple(c['pos_m'])
            for _ in range(50):
                cle = (c['item'], tuple(round(x, 2) for x in pos))
                if cle not in bouges:
                    break
                pos = bouges[cle]
            d_ = dict(c, pos_m=pos, pos_save=tuple(c['pos_m']))
            if not d_.get('nom'):       # 25/11 : coffre posé par Maj + V (sans nom dans le jeu) : nom d'avant retenu
                d_['nom'] = noms_poses_trouver(pos)
            out.append(d_)
        return out

    def fantome_coffre(self, c):
        """24/11 : plan provisoire avec CE coffre seul (pris dans la sauvegarde, sans blocs) -> le fantôme de l'appli
        l'affiche et il suit la visée ; ancrage = case du coffre (engine.coffre_fantome, lu par compagnon)"""
        import base64
        import math
        import plans
        import inventaire
        ps = c['pos_save']
        a = tuple(int(math.floor(x * 2)) for x in ps)
        lo, hi = (a[0] - 1, a[1], a[2] - 1), (a[0] + 1, a[1] + 1, a[2] + 1)   # 24/11 : cadre jaune ~ taille du coffre
        quoi = 'Atelier' if c.get('atelier') else 'Coffre'
        pl = plans.extract(open(self.engine.path, 'rb').read(), lo, hi, a, f"{quoi} « {inventaire.libelle(c)} »",
                           with_objects=True, log=lambda *x: None)

        def ecart(e):
            return math.dist([lo[i] / 2 + e['u'][i] / 16384 for i in range(3)], ps)
        sec = inventaire.ATELIER_SECTION.hex() if c.get('atelier') else vf.CHEST_SECTION
        ents = [e for e in pl['entities'] if e.get('section') == sec]
        if not ents:
            return None
        pl['entities'] = [min(ents, key=ecart)]
        pl['pieces'] = []
        pl['voxels'] = base64.b64encode(bytes(len(base64.b64decode(pl['voxels'])))).decode()
        chemin = os.path.join(RACINE, 'compagnon', 'coffre_fantome.ecplan')
        plans.save(pl, chemin + '.tmp')
        os.replace(chemin + '.tmp', chemin)
        self.engine.coffre_fantome = {'chemin': chemin, 'v': time.time(), 'nom': pl['name'], 'rotation': 0,
                                      'decalage': [ps[i] - a[i] / 2 for i in range(3)],
                                      'origine': [float(x) for x in ps]}   # 02/12 : pas un obstacle pour lui-même
        return chemin

    COFFRE_VISE = 1.6          # m : au-delà, ce n'est pas un coffre qu'on vise (-> coin de zone)
    COFFRE_RAYON = 0.9         # m : coffre à moins de ça du rayon caméra -> point visé (26/11)
    ATELIER_VISE = 2.2         # 26/11 : un atelier est plus grand qu'un coffre (forge, fonderie : ~2 m)
    ATELIER_RAYON = 1.3

    @staticmethod
    def coffre_vise(coffres, p, cam=None):
        """26/11 (demande : « Maj + X prend toujours une zone ») : le curseur de construction TRAVERSE les objets
        (il touche le sol / le mur derrière le coffre) : seul le point visé ne suffisait pas (1,6 m). On prend le
        coffre le plus près du RAYON caméra -> point visé (le plus proche de la caméra s'ils sont alignés), sinon le
        plus proche du point visé (≤ COFFRE_VISE). p, cam : m. -> coffre ou None"""
        import math
        if not coffres:
            return None
        if cam is not None:
            d = [p[i] - cam[i] for i in range(3)]
            n = math.sqrt(sum(x * x for x in d))
            if n > 1e-6:
                u = [x / n for x in d]
                cand = []
                for c in coffres:
                    v = [c['pos_m'][0] - cam[0], c['pos_m'][1] + 0.4 - cam[1], c['pos_m'][2] - cam[2]]   # milieu
                    t = sum(v[i] * u[i] for i in range(3))
                    if 0 < t < n + 1.5:
                        perp = math.sqrt(max(0.0, sum(x * x for x in v) - t * t))
                        if perp <= (EnJeu.ATELIER_RAYON if c.get('atelier') else EnJeu.COFFRE_RAYON):
                            cand.append((perp, t, c))
                if cand:
                    pres = [x for x in cand if x[0] <= 0.6]
                    return (min(pres, key=lambda x: x[1]) if pres else min(cand, key=lambda x: x[0]))[2]
        c = min(coffres, key=lambda c: math.dist(c['pos_m'], p))
        return c if math.dist(c['pos_m'], p) <= (EnJeu.ATELIER_VISE if c.get('atelier') else EnJeu.COFFRE_VISE) else None

    def lire_visee(self):
        """(voxel où le jeu poserait, point visé m, position de la caméra m) en une lecture ; caméra None si
        illisible ; repli : visee_immediate (point = milieu de la case)"""
        try:
            import memoire_jeu as mj
            import memoire_curseur as mc
            p = mj.Processus(self.pid)
            try:
                adr_cam = mj.camera(p, lambda *a: None, complet=False)
                adr = mc.curseur(p, adr_cam, log=lambda *a: None) if adr_cam else None
                for _ in range(10):
                    r = mc.lire_curseur(p, adr) if adr else None
                    if r is not None:
                        cam = mj.lire_camera(p, adr_cam)
                        return (tuple(int(c) for c in r[2]), tuple(float(x) for x in r[0]),
                                tuple(float(x) for x in cam['pos']) if cam is not None else None)
                    time.sleep(0.03)
            finally:
                p.fermer()
        except BaseException:
            pass
        v = mj_.visee_immediate(self.pid)
        return v, tuple((c + 0.5) / 2 for c in v), None

    def apres_occupe(self, fn, *a):
        """26/11 : fn(*a) une fois l'opération en fond terminée (2e coin lu depuis le fil de prendre_coffre)"""
        if self.occupe:
            self.root.after(30, self.apres_occupe, fn, *a)
        else:
            fn(*a)

    def prendre_coffre(self):
        if self.invite():
            return

        def travail():
            import inventaire
            v, p, cam = self.lire_visee()
            import fonctions
            # 07/12 : « Déplacer un coffre » décoché -> Maj + X ne prend que des coins de zone
            liste = ([c for c in self.coffres_connus() if c.get('pos_m')]
                     if fonctions.active('coffre_deplacer') else [])
            c = self.coffre_vise(liste, p, cam)
            if c is None:
                # 25/11 : pas un coffre visé -> 1er coin d'une zone sans bloc (2e appui : coin opposé)
                try:
                    vb = mj_.visee_bloc(self.pid)
                except BaseException as e:
                    # 02/12 : plus de repli sur la case « où le jeu poserait » : sans marteau en main c'était un vieux
                    # point, derrière les blocs visés -> on dit pourquoi, aucun coin posé
                    self.root.after(0, self.dire, f'✘ {e}', 5000)
                    return
                self.root.after(0, self.apres_occupe, self.coin_lu, vb)
                return
            if getattr(self, 'zone_a', None) is not None:     # 26/11 : coffre visé pendant une sélection -> coffre
                self.root.after(0, self.fin_selection)
            self.coffre_pris = c
            try:
                self.fantome_coffre(c)                       # 24/11 : le coffre pris suit la visée en fantôme
            except Exception as e:
                self.log(f'fantôme du coffre : {e!r}')
            n = sum(q for _n, q in c['objets'])
            quoi = '🔨 Atelier' if c.get('atelier') else '📦 Coffre'
            self.root.after(0, self.dire, f"{quoi} « {inventaire.libelle(c)} » pris ({n} objet(s)) : vise sa "
                                          f"nouvelle place et appuie sur {self.t['touche_poser_coffre']}.", 8000)
        self.en_fond(travail)

    def tourner_coffre(self):
        """24/11 (demande : « je dois pouvoir tourner le coffre comme pour les plans ») : quart de tour du coffre pris
        (le fantôme le montre tourné ; Maj + V le pose avec cette rotation). Sans coffre pris : rien (le fantôme gère
        F7 pour les plans et les copies)"""
        cf = getattr(self.engine, 'coffre_fantome', None)
        if not getattr(self, 'coffre_pris', None) or not cf:
            zf = self.zone()                         # 25/11 : la zone capturée tourne pareil
            if zf and not getattr(self, 'coffre_pris', None):
                zf['rotation'] = (int(zf.get('rotation') or 0) + 1) % 4
            return
        cf['rotation'] = (int(cf.get('rotation') or 0) + 1) % 4
        self.dire(f"{'Atelier' if self.coffre_pris.get('atelier') else 'Coffre'} tourné : {90 * cf['rotation']}°", 1500)

    def poser_vers(self, cf, d_):
        """(position d'arrivée m, quaternion) du coffre pris posé avec le bloc d'ancrage en d_ (voxels) : même calcul
        que les objets d'un plan tourné (vf.objets_places) ; rotation 0 -> quaternion nul (rotation du jeu gardée)"""
        import plans
        k = int(cf.get('rotation') or 0) % 4
        try:
            poses, _ = vf.objets_places(plans.load(cf['chemin']), tuple(int(v) for v in d_), k)
        except Exception as e:
            self.log(f'coffre tourné : {e!r}')
            poses = []
        if poses:
            return tuple(poses[0][1]), (tuple(poses[0][2]) if k else (0.0, 0.0, 0.0, 0.0))
        return tuple(d_[i] / 2 + cf['decalage'][i] for i in range(3)), (0.0, 0.0, 0.0, 0.0)

    def poser_coffre(self):
        if self.invite():
            return
        c = getattr(self, 'coffre_pris', None)
        if not c:
            self.dire(f"Prends d'abord un coffre ou un atelier : vise-le et appuie sur {self.t['touche_prendre_coffre']}.", 4000)
            return

        cf = getattr(self.engine, 'coffre_fantome', None)
        d, bloque, exact = None, False, None       # position montrée par le fantôme (lue avant de le cacher)
        try:
            f = os.path.join(RACINE, 'compagnon', 'fantome_apercu.json')
            ap = json.load(open(f, encoding='utf-8')) if cf else {}
            # 27/11 : le fantôme écrit le n° de la prise ('v') -> position de CETTE prise même si elle n'a pas bougé
            # (avant : fichier plus vieux que la prise -> repli sur la visée du jeu, ailleurs que le fantôme) ;
            # ancien fantôme sans 'v' : le fichier doit dater d'après la prise
            if cf and (ap.get('v') == cf.get('v') if 'v' in ap
                       else os.path.getmtime(f) >= float(cf.get('v') or 0) - 1):
                d, bloque = ap.get('dest'), bool(ap.get('bloque'))
                # 27/11 : position EXACTE du coffre montré (milieu du dessous au point visé), si même rotation
                if ap.get('pos_coffre') and int(ap.get('k') or 0) == int(cf.get('rotation') or 0) % 4:
                    exact = tuple(float(x) for x in ap['pos_coffre'])
        except (OSError, ValueError):
            d = None
        if bloque:      # 25/11 (demande : « je peux mettre le coffre dans le sol, ça devrait bloquer »)
            self.dire(("⛔ Atelier" if c.get('atelier') else "⛔ Coffre") + " pas posé : vise le DESSUS d'un sol ou d'un bloc (le fantôme est rouge quand ça "
                      "bloque, il redevient normal sur une bonne place).", 5000)
            return

        # 24/11 (demande : « quand je colle le coffre, le fantôme reste parfois, il doit disparaître direct ») : caché
        # dès l'appui (position déjà lue) ; il revient seulement si le déplacement rate
        self.cacher_fantome(True)

        def travail():
            ok = False
            try:
                ok = poser(d or mj_.visee_immediate(self.pid))
            finally:      # réussi : coffre_fantome déjà vidé (plus rien à montrer) ; raté : le fantôme revient
                self.root.after(0, self.cacher_fantome, False)

        def poser(d_):
            q = (0.0, 0.0, 0.0, 0.0)
            if cf:                                  # là où le fantôme montre le coffre (et tourné comme lui)
                vers, q = self.poser_vers(cf, d_)
                if exact is not None and d_ is d:   # 27/11 : exactement là où le fantôme le dessine
                    vers = exact
            else:
                vers = ((d_[0] + 0.5) / 2, d_[1] / 2, (d_[2] + 0.5) / 2)     # au sol de la case visée, centré
            de = tuple(c['pos_m'])
            self.root.after(0, self.dire, "Déplacement de l'atelier…" if c.get('atelier') else 'Déplacement du coffre…',
                            60000)
            base = vf.deposer(vf.commande_deplacer_coffre(c['item'], de, vers, q), 'deplacer-un-coffre')
            r = vf.attendre_resultat(os.path.splitext(os.path.basename(base))[0], delai=60, log=lambda *a: None)
            ok = bool(r and r.startswith('OK') and ' 1 / 1 objet(s) déplacé' in r)
            if ok:
                if not hasattr(self, 'coffres_bouges'):
                    self.coffres_bouges = {}
                cle = (c['item'], tuple(round(x, 2) for x in de))
                self.coffres_bouges[cle] = vers
                if c.get('nom'):    # 25/11 : nom retenu pour le coffre neuf (sa sauvegarde n'en a pas)
                    noms_poses_ajouter(vers, c['nom'])
                self.noter_action(('coffre', cle))
                self.coffre_pris = None
                self.engine.coffre_fantome = None
            texte = (mj_.resume(r) if r else '✘ Pas de réponse du mod (monde chargé ?)')
            if ok:
                texte += f" — {self.t['touche_annuler']} : le remettre"
                if c.get('nom'):    # 27/11 : le jeu n'a pas de nom sur un coffre neuf (composant absent, cf. lib.rs)
                    texte += f" — ✏ Nom « {c['nom']} » à redonner en jeu (pas recopié sur le coffre neuf)"
            self.root.after(0, self.dire, texte, 8000)
            return ok
        if self.occupe:
            self.cacher_fantome(False)
        self.en_fond(travail)

    def noter_action(self, a):
        """24/11 : pile des actions faites par le mod (F9 les défait de la dernière à la première)"""
        if not hasattr(self, 'historique'):
            self.historique = []
        self.historique.append(a)

    def action_annulee(self):
        """24/11 (demande : « Aucun coffre à moins de 3 m » alors que le coffre est devant moi, après 2 F9) : un
        déplacement de coffre annulé par F9 le remet à son ancienne place -> on oublie la correction de position
        (sinon on le cherchait encore à sa nouvelle place)"""
        h = getattr(self, 'historique', [])
        if not h:
            return
        quoi, cle = h.pop()
        if quoi == 'coffre':
            getattr(self, 'coffres_bouges', {}).pop(cle, None)

    def annuler(self):
        if self.invite():
            return

        def travail():
            self.root.after(0, self.dire, 'Annulation…', 60000)
            n = vf.annuler(log=lambda *a: None)
            r = vf.attendre_resultat(n, delai=120, log=lambda *a: None)
            if r and r.startswith('OK'):
                self.action_annulee()
                getattr(self.engine, "apres_direct", lambda: None)()   # 02/12 : blocs retirés par Annuler ≠ blocs du joueur
            self.root.after(0, self.dire, ('↺ ' + mj_.resume(r)) if r else '✘ Pas de réponse du mod', 8000)
        self.en_fond(travail)
