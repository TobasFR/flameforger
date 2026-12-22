"""Calculs 3D hors de la fenêtre (22/12) : scène à la visée, scène d'un plan à coller et page de la vue 3D tournent
dans des processus à part, pour que les touches et la fenêtre répondent tout de suite. Un calcul en cours peut être
abandonné (`annuler` arrête le processus, relancé au calcul suivant).
Échange : longueur (8 o) + pickle ; entrée (tâche, arguments), sortie (réussi, résultat ou trace)."""
import os
import pickle
import struct
import subprocess
import sys
import threading
import traceback

ICI = os.path.dirname(os.path.abspath(__file__))
PRIORITE = 0x4000 | 0x08000000      # Windows : priorité « inférieure à la normale » (le jeu d'abord), sans console


class Annule(Exception):
    """calcul abandonné à la demande"""


class Echec(Exception):
    """le processus n'a pas pu faire le calcul (l'appelant le fait lui-même)"""


def _envoyer(f, objet):
    d = pickle.dumps(objet, protocol=pickle.HIGHEST_PROTOCOL)
    f.write(struct.pack('<Q', len(d)) + d)
    f.flush()


def _recevoir(f):
    n = f.read(8)
    if len(n) < 8:
        raise EOFError
    n = struct.unpack('<Q', n)[0]
    d = f.read(n)
    if len(d) < n:
        raise EOFError
    return pickle.loads(d)


class Ouvrier:
    """un processus gardé en vie (ses caches de textures resservent) ; un seul calcul à la fois"""

    def __init__(self, script=None):
        self.script = script or os.path.abspath(__file__)
        self.p, self.numero = None, 0
        self.verrou = threading.Lock()

    def appeler(self, tache, *args):
        numero = self.numero
        with self.verrou:
            if numero != self.numero:
                raise Annule
            try:
                if self.p is None or self.p.poll() is not None:
                    self.p = subprocess.Popen([sys.executable, self.script], stdin=subprocess.PIPE,
                                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                              creationflags=PRIORITE if os.name == 'nt' else 0)
                _envoyer(self.p.stdin, (tache, args))
                reussi, resultat = _recevoir(self.p.stdout)
            except Exception as ex:
                self._arreter()
                if numero != self.numero:
                    raise Annule
                raise Echec(repr(ex))
            if numero != self.numero:
                raise Annule
            if not reussi:
                raise Echec(resultat)
            return resultat

    def annuler(self):
        """abandonne le calcul en cours et ceux qui attendent ; un processus au repos est gardé"""
        self.numero += 1
        if self.verrou.locked():
            self._arreter()

    def _arreter(self):
        p = self.p
        if p is not None and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass


# ---------------------------------------------------------------------- côté processus
_mondes = {}


def _visee(data, chemin_plan, dest, k):
    import compagnon
    import hashlib
    h = hashlib.md5(data).hexdigest()
    if h not in _mondes:
        _mondes.clear()
        _mondes[h] = compagnon.copier.World(data)
    pl = compagnon.plans.load(chemin_plan)
    t = compagnon.plans.transform_for(pl, dest, k)
    return compagnon.Engine.make_scene_tentee(_mondes[h], t, pl), t


def _scene(world, t, model, decal):
    import compagnon
    return compagnon.Engine.make_scene(world, t, model, decal)


def _page(scene, chemin, titre, noms, extra):
    import vue3d
    vue3d.write_html_scene(scene, chemin, titre, names=noms, extra=extra)
    return True


TACHES = {'visee': _visee, 'scene': _scene, 'page': _page}


def principal(taches=TACHES):
    entree, sortie = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr                     # un print ne doit pas abîmer l'échange
    os.environ['COMPAGNON_INVISIBLE'] = '1'
    sys.path.insert(0, ICI)
    while True:
        try:
            tache, args = _recevoir(entree)
        except Exception:
            return
        try:
            _envoyer(sortie, (True, taches[tache](*args)))
        except Exception:
            _envoyer(sortie, (False, traceback.format_exc()))


if __name__ == '__main__':
    principal()
