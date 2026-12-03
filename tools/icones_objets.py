"""Icônes des objets (itemId -> PNG 64 px) : ICÔNES D'ORIGINE DU JEU (tools/icones_jeu.py).

30/11 (demande : « il faut vraiment qu'on ne dépende plus du wiki ») : plus aucune image du wiki ni icône dessinée ;
ce module garde seulement les noms utilisés par l'appli (chemin, chemin_nom). Ancienne version (téléchargement
depuis le wiki) : analyse/tmp/archives_wiki/icones_objets_wiki.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def chemin(iid):
    import icones_jeu
    return icones_jeu.chemin(iid)


def chemin_nom(nom):
    """icône d'après le nom français (plusieurs objets du même nom : le premier qui a une icône)"""
    import icones_jeu
    return icones_jeu.chemin_nom(nom)
