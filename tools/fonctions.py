"""07/12 (demande : « qu'ils puissent choisir les fonctionnalités », pour économiser la mémoire des petits PC) :
fonctions actives, choisies à l'installation ou dans la roue crantée ⚙ du menu en jeu (section « Fonctions »).
Tout est installé ; une fonction décochée n'est jamais lancée, ses raccourcis ne font rien et elle est cachée.
Fichier : compagnon/fonctions.json {nom: bool} (absent = tout coché). Jamais dans le paquet (choix du joueur gardé)."""
import json
import os

import editions

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FICHIER = os.environ.get('FONCTIONS_FICHIER') or os.path.join(RACINE, 'compagnon', 'fonctions.json')

# (nom, libellé, détail, Mo de mémoire environ) : dans l'ordre affiché (installateur et ⚙)
LISTE = [
    ('plans', 'Poser des plans', "Bibliothèque de plans, import, fantôme du plan et ses touches (coller, annuler, "
                                 "masquer, tourner, remettre à zéro, figer)."),
    ('zone', 'Copier-coller une zone', "Choisir une zone coin par coin et la recoller ailleurs."),
    ('coffre_deplacer', 'Déplacer un coffre ou un atelier', "Prendre un coffre ou un atelier avec son contenu et le "
                                                            "reposer ailleurs."),
    ('chercher', 'Chercher dans les coffres', "Retrouver un objet dans tous les coffres du monde."),
    ('fabrication', 'Liste de fabrication', "Liste des ingrédients à réunir, par-dessus le jeu."),
    ('suivis', 'Objets suivis', "Liste des objets suivis, par-dessus le jeu."),
    ('fantome_realiste', 'Fantôme réaliste (blocs et objets visibles)',
     "Décocher seulement si le PC manque de mémoire ou si le fantôme plante : on ne verra plus que les contours, "
     "sans les objets (environ 340 Mo de mémoire en moins)."),
]
NOMS = [n for n, _l, _d in LISTE]
FANTOME = ('plans', 'zone', 'coffre_deplacer')      # fonctions qui ont besoin du fantôme
# rôle de raccourci (en_jeu.ROLES) -> fonctions dont il dépend (une seule cochée suffit) ; absent = toujours actif
ROLES = {
    'touche_coller': FANTOME, 'touche_tourner': FANTOME,
    # annuler / masquer effacent aussi le repère « Montrer ce coffre en jeu » de la recherche
    'touche_annuler': FANTOME + ('chercher',), 'touche_masquer': FANTOME + ('chercher',),
    'touche_zero': FANTOME, 'touche_figer': FANTOME,
    **{k: FANTOME for k in ('touche_f_gauche', 'touche_f_droite', 'touche_f_avant', 'touche_f_arriere',
                            'touche_f_monter', 'touche_f_descendre', 'touche_f_accroche')},   # 20/12
    'touche_prendre_coffre': ('coffre_deplacer', 'zone'), 'touche_poser_coffre': ('coffre_deplacer',),
    'touche_coffres': ('chercher',),
    'touche_fabrication': ('fabrication',), 'touche_souris_liste': ('fabrication',),
    'touche_suivis': ('suivis',),
}
# mémoire moyenne relevée le 07/12 (jeu ouvert, monde) : menu en jeu (compagnon --en-jeu), fantôme
# (fantome.py, partagé par plans / zone / coffre), rendu texturé (fantome_rendu.py, seulement si le fantôme tourne)
MO_SOCLE, MO_FANTOME, MO_REALISTE = 280, 90, 340
TEXTE_MEMOIRE = {
    'plans': 'Environ 90 Mo, partagés avec les 2 suivantes (le fantôme)',
    'zone': 'Environ 90 Mo, partagés avec la précédente et la suivante (le fantôme)',
    'coffre_deplacer': 'Environ 90 Mo, partagés avec les 2 précédentes (le fantôme)',
    'chercher': 'Presque pas de mémoire en plus',
    'fabrication': 'Presque pas de mémoire en plus',
    'suivis': 'Presque pas de mémoire en plus',
    'fantome_realiste': 'Environ 340 Mo en plus, seulement si une des 3 premières est cochée',
}
_cache = [None, None]          # (mtime, dict)


def choix():
    """{nom: bool} choisi par le joueur ; relu seulement quand le fichier change"""
    try:
        m = os.path.getmtime(FICHIER)
    except OSError:
        m = None
    if _cache[1] is None or _cache[0] != m:
        d = {}
        if m is not None:
            try:
                d = json.load(open(FICHIER, encoding='utf-8-sig'))
            except (OSError, ValueError):
                d = {}
        _cache[0], _cache[1] = m, {n: bool(d.get(n, True)) if isinstance(d, dict) else True for n in NOMS}
    return dict(_cache[1])


def actives():
    """les choix, sans les fonctions des mods non installés (tools/editions.py)"""
    return {n: v and editions.disponible(n) for n, v in choix().items()}


def active(nom):
    return actives().get(nom, True)


def ecrire(d):
    r = choix()                      # jamais actives() : le choix d'un mod absent est gardé
    r.update({n: bool(v) for n, v in d.items() if n in NOMS})
    os.makedirs(os.path.dirname(FICHIER), exist_ok=True)
    with open(FICHIER, 'w', encoding='utf-8') as fh:
        json.dump(r, fh, ensure_ascii=False, indent=1)
    _cache[1] = None
    return r


def fantome_utile():
    """le fantôme ne sert qu'aux plans, aux zones et aux coffres déplacés"""
    a = actives()
    return any(a[n] for n in FANTOME)


def role_actif(role):
    deps = ROLES.get(role)
    if not deps:
        return True
    a = actives()
    return any(a[n] for n in deps)


def memoire(nouveaux=None):
    """Mo estimés pour ces choix ({nom: bool}, défaut : les choix enregistrés)"""
    a = actives()
    a.update({n: v and editions.disponible(n) for n, v in (nouveaux or {}).items()})
    fantome = any(a[n] for n in FANTOME)
    return MO_SOCLE + (MO_FANTOME if fantome else 0) + (MO_REALISTE if fantome and a['fantome_realiste'] else 0)
