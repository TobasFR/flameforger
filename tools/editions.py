"""24/12 (demande : les coffres dans un mod à part). Un seul moteur, deux mods : chaque paquet pose un marqueur
editions/<nom> et l'appli montre les fonctions des mods présents (les deux installés = tout).
Aucun marqueur (dépôt, ancienne installation) = tout, comme avant."""
import json
import os

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, 'editions')

# mod -> fonctions (noms de fonctions.LISTE) ; « Regrouper les coffres » suit « chercher »
EDITIONS = {
    'construction': ('plans', 'zone', 'fabrication', 'fantome_realiste'),
    'coffres': ('chercher', 'coffre_deplacer', 'suivis', 'fantome_realiste'),
}


NOMS_MODS = {'construction': 'Flameforger', 'coffres': 'Chest Finder'}   # choisi le 24/12 (noms de zips : sans l'espace)


def demarrage(travail, donnees=None, dossier=None):
    """appelé au lancement de l'appli, AVANT la préparation des données du jeu. -> True = prévenir le joueur
    Flameforger qui a perdu les coffres en mettant à jour (jusqu'à « Compris », voir avis_vu).
    Une ancienne installation (données du jeu déjà là au 1er lancement d'une édition) avait tout : en ajoutant le
    mod des coffres par-dessus, elle garde la construction."""
    dossier = dossier or DOSSIER
    donnees = donnees or os.path.join(RACINE, 'tools', 'data', 'objets_jeu.json')
    marques = [n for n in EDITIONS if os.path.isfile(os.path.join(dossier, n))]
    if not marques:
        return False
    etat = os.path.join(travail, 'avis_coffres.json')
    try:
        with open(etat, encoding='utf-8') as f:
            montrer = bool(json.load(f).get('montrer'))
    except (OSError, ValueError, AttributeError):
        ancien = os.path.isfile(donnees)
        # Flameforger installé mais jamais lancé : pas de données du jeu, seuls ses plans le signalent
        plans = os.path.join(travail, 'plans')
        avait = ancien or (os.path.isdir(plans) and any(n.endswith('.ecplan') for n in os.listdir(plans)))
        if avait and marques == ['coffres']:
            open(os.path.join(dossier, 'construction'), 'w').close()
            marques.append('construction')
        montrer = ancien and marques == ['construction']
        _ecrire_avis(etat, montrer)
    return montrer and 'coffres' not in marques


def _ecrire_avis(etat, montrer):
    os.makedirs(os.path.dirname(etat), exist_ok=True)
    with open(etat, 'w', encoding='utf-8') as f:
        json.dump({'montrer': montrer}, f)


def avis_vu(travail):
    _ecrire_avis(os.path.join(travail, 'avis_coffres.json'), False)


def presentes(dossier=None):
    """mods installés ; aucun marqueur = tous"""
    dossier = dossier or DOSSIER
    r = [n for n in EDITIONS if os.path.isfile(os.path.join(dossier, n))]
    return r or list(EDITIONS)


def disponible(fonction, dossier=None):
    return any(fonction in EDITIONS[n] for n in presentes(dossier))
