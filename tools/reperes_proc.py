"""Processus séparé du compagnon : recherche des nouveaux blocs (calcul lourd) hors de la fenêtre.
Entrée (stdin) : pickle (données de la sauvegarde, [chemins des sauvegardes de départ]).
Sortie (stdout) : pour chaque chemin, dans l'ordre : longueur (8 o, petit-boutiste) + pickle {matériau: [blocs]}.
Le compagnon peut arrêter ce processus dès qu'il a trouvé ce qu'il cherche."""
import os
import pickle
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def principal():
    data, chemins = pickle.loads(sys.stdin.buffer.read())
    os.environ['COMPAGNON_INVISIBLE'] = '1'
    import compagnon
    monde = compagnon.copier.World(data)            # lu une seule fois pour toutes les sauvegardes de départ
    for p in chemins:
        r = pickle.dumps(compagnon.new_blocks(monde, open(p, 'rb').read()), protocol=pickle.HIGHEST_PROTOCOL)
        sys.stdout.buffer.write(struct.pack('<Q', len(r)) + r)
        sys.stdout.buffer.flush()


if __name__ == '__main__':
    principal()
