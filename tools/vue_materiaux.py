"""Vue 3D RÉALISTE (Edge, three.js) de la fenêtre « Matériaux » d'un plan.

21/11 (demande : « quand je clique sur une ligne je ne vois pas les blocs ; je veux toujours la vue 3D rendu
réaliste ici, on est là pour changer les blocs ») : même page que la vue reliée (vue3d + vue_lien), avec son propre
serveur et sa propre fenêtre Edge accrochée dans la fenêtre Matériaux :
- les blocs avec les vraies surfaces du jeu, les objets en vrais modèles ;
- le matériau choisi dans la liste reste en couleur, les autres sont assombris ;
- un remplacement refait la page (≈ 1 s) : on voit le nouveau bloc tout de suite.
Sans Edge (ou en test invisible), la carte Tk de la fenêtre reste affichée.
"""
import os

import vue3d
import vue_integree
import vue_lien


class VueMateriaux:
    def __init__(self, cadre, dossier, titre, noms=None, log=print, edge=True):
        self.cadre, self.titre, self.noms, self.log = cadre, titre, dict(noms or {}), log
        self.lien = vue_lien.Lien(dossier, log=log)
        self.vint = vue_integree.VueIntegree(cadre, dossier, log=log) if edge else None
        self.n, self.cle, self.version = 0, None, None
        self.mat = None
        self.echec = ''
        self._demarrage = False
        self.lien.demarrer()

    def montrer(self, plan, guid_sel=None):
        """plan (matériaux déjà remplacés) + GUID du matériau mis en valeur (None = tout en couleur)"""
        cle = tuple(sorted(plan['materials'].items()))
        if cle != self.cle:
            self.cle = cle
            self.n += 1
            self.version = f'm{self.n}'
            self.lien.preparer(self.version, vue3d.cubes(plan, 0), self.titre, self.noms)
        self.mat = guid_sel
        self.lien.etat = {'version': self.version, 'occupe': self.lien.version_prete != self.version,
                          'realiste': True, 'alentours': True, 'objets': True, 'surligne': None, 'mat': guid_sel,
                          'sans_placement': True, 'apercu': True, 'rotation': 0,
                          'facades': ['nord', 'est', 'sud', 'ouest'], 'ancres': [], 'ancre': '', 'msg': '',
                          'figee': False, 'mv': [0, 0, 0], 'd': [0, 0, 0], 'sol': 0, 'lignes': [], 'zone': ''}

    def tick(self):
        """à appeler souvent (fil Tk) ; renvoie True quand la vue Edge est affichée"""
        try:
            while True:
                self.lien.actions.get_nowait()          # molette avant clic, etc. : rien à faire ici
        except Exception:
            pass
        if not self.vint or self.echec:
            return False
        if self.lien.version_prete and not self.vint.active() and not self._demarrage:
            self._demarrage = True

            def fini(ok, m_):
                self._demarrage = False
                if not ok:
                    self.echec = m_ or 'Edge impossible'
                    self.log(f'matériaux : vue 3D réaliste impossible ({self.echec}) : carte simple affichée')
            self.vint.demarrer(self.lien.url(), fini)
        if self.vint.active():
            self.vint.surveiller_clic()
            return True
        return False

    def arreter(self):
        if self.vint:
            self.vint.arreter()
        self.lien.arreter()


def dossier_de(travail, en_jeu=False):
    """25/11 : l'appli normale et le menu en jeu (F10) peuvent tourner EN MÊME TEMPS -> chacune son dossier (profil
    Edge + page) ; sinon ouvrir Matériaux dans l'une fermait la vue 3D Matériaux de l'autre"""
    return os.path.join(travail, 'materiaux_jeu' if en_jeu else 'materiaux')
