r"""04/12 (demande : « trouve un moyen de moins être embêté par les MAJ ») : TOUTE la remise à jour de Flameforger
après une mise à jour d'Enshrouded, en UNE commande (docs/FLAMEFORGER_MAJ_JEU.md, étapes 1 à 7).

    py tools/maj_jeu.py              tout ; s'arrête au moindre doute (rien n'est envoyé en ligne)
    py tools/maj_jeu.py --sans-jeu   seulement la partie sans le jeu (profil, contrat, données, installation)

1. profil (maj_profil.py) : arrêt si code ≠ 0 ou valeur AMBIGUË ;
2. contrat ECS (kfc-parser + contrat_ecs.py), données (maj_icones.py, recettes_objets.py) ;
3. installation dans le paquet et dans <jeu>\flameforger (copies d'avant dans flameforger/securite/avant-<build>) ;
4. JEU LANCÉ (annoncé à la voix ; on attend jusqu'à 30 min) : verifier_profil_jeu.py puis mesurer_curseur.py
   --ecrire (~1 s : case visée + triangles ; le fantôme les retrouve aussi seul chez les joueurs) ;
5. tests, version + 1 (1.0.2 -> 1.0.3), zip, dépôt préparé en local (preparer_depot.py).
Restent à demande : son accord pour l'envoi GitHub (commit + push), puis le zip sur Nexus.
Lecture seule de la mémoire du jeu ; le dossier Saved Games n'est jamais touché.
Code 0 = prêt à publier ; 1 = erreur ; 2 = doute (voir le message : essai à la main ou correction).
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
PAQUET = os.path.join(RACINE, 'flameforger', 'paquet', 'flameforger')
CLIENT = os.path.join('runtime', 'profiles', 'enshrouded', 'client')
FICHIERS = [os.path.join('runtime', 'ecs-contrat.txt'), os.path.join('runtime', 'recettes-objets.txt'),
            'kfc-runtime.dll']


def etape(titre):
    print(f'\n=== {titre} ===', flush=True)


def lancer(args, cwd=RACINE):
    print('>', ' '.join(os.path.basename(a) if i == 0 else a for i, a in enumerate(args)), flush=True)
    env = dict(os.environ, PYTHONIOENCODING='utf-8', COMPAGNON_INVISIBLE='1')
    return subprocess.call(args, cwd=cwd, env=env)


def py(script, *args):
    return lancer([sys.executable, os.path.join(HERE, script), *args])


def sha(f):
    return hashlib.sha256(open(f, 'rb').read()).hexdigest() if os.path.isfile(f) else None


def copier(src, dst, securite):
    """copie src -> dst si différent ; l'ancien dst va d'abord dans `securite`"""
    if sha(src) == sha(dst):
        return
    if os.path.isfile(dst):
        os.makedirs(securite, exist_ok=True)
        shutil.copy2(dst, os.path.join(securite, os.path.basename(dst)))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    print('  installé :', dst)


def attendre_jeu(minutes=30):
    import memoire_jeu as mj
    print('LANCE LE JEU, charge un monde, prends le MARTEAU en main (un bloc choisi), bouge la visée de temps en temps.',
          flush=True)
    try:
        mj.bip('Lance le jeu, charge un monde, et prends le marteau en main.')
    except Exception:
        pass
    fin = time.time() + minutes * 60
    while time.time() < fin:
        pid = mj.trouver_pid()
        if pid:
            p = mj.Processus(pid)
            try:
                a = mj.camera(p, log=lambda m: None)
                if a and mj.lire_camera(p, a) is not None:
                    print('jeu lancé, monde chargé', flush=True)
                    time.sleep(20)                       # le temps de prendre le marteau
                    return True
            except Exception:
                pass
            finally:
                p.fermer()
        time.sleep(10)
    return False


def monter_version(build):
    f = os.path.join(HERE, 'construire_appli.py')
    s = open(f, encoding='utf-8').read()
    m = re.search(r"^VERSION = '(\d+)\.(\d+)\.(\d+)'.*$", s, re.M)
    v = f'{m[1]}.{m[2]}.{int(m[3]) + 1}'
    note = f"# {time.strftime('%d/%m')} : jeu {build} (tools/maj_jeu.py)"
    s = s[:m.start()] + f"VERSION = '{v}'                 {note}" + s[m.end():]
    open(f, 'w', encoding='utf-8').write(s)
    return v


def main():
    import chemins
    import maj_profil
    jeu = chemins.JEU
    build = maj_profil.build_steam(jeu)
    if not build:
        print('build Steam introuvable')
        return 1

    etape('1. profil du mod')
    deja = [f for f in glob.glob(os.path.join(PAQUET, CLIENT, '*.json'))
            if json.load(open(f, encoding='utf-8'))['image']['sha256'] == sha(os.path.join(jeu, 'enshrouded.exe'))]
    if deja:
        profil = deja[0]
        print('profil déjà installé :', os.path.basename(profil))
    else:
        c = py('maj_profil.py')
        dossier = os.path.join(RACINE, 'flameforger', 'profils_maj', build)
        profil = os.path.join(dossier, f'{build}.json')
        if c == 1 or not os.path.isfile(profil):
            print('ÉCHEC du profil (voir ci-dessus)')
            return 1
        try:
            amb = [r['chemin'] for r in json.load(open(os.path.join(dossier, 'a_verifier_jeu_lance.json'),
                                                       encoding='utf-8')) if r.get('statut') == 'ambiguë']
        except (OSError, ValueError):
            amb = []
        if c != 0 or amb:
            print(f'DOUTE : code {c}, valeurs ambiguës {amb} -> voir {dossier}\\BILAN.md (rien installé)')
            return 2

    etape('2. contrat ECS et données')
    kfc = os.path.join(RACINE, 'kfc', 'bin')
    if (lancer([os.path.join(kfc, 'kfc-parser.exe'), 'extract-types', '-g', jeu], cwd=kfc)
            or py('contrat_ecs.py') or py('maj_icones.py') or py('recettes_objets.py')):
        print('ÉCHEC contrat / données')
        return 1

    etape('3. installation')
    securite = os.path.join(RACINE, 'flameforger', 'securite', f'avant-{build}')
    copier(profil, os.path.join(PAQUET, CLIENT, os.path.basename(profil)), os.path.join(securite, 'paquet'))
    profil = os.path.join(PAQUET, CLIENT, os.path.basename(profil))
    for f in [os.path.join(CLIENT, os.path.basename(profil))] + FICHIERS:
        copier(os.path.join(PAQUET, f), os.path.join(jeu, 'flameforger', f), os.path.join(securite, 'jeu'))
    if '--sans-jeu' in sys.argv:
        print('\nPartie sans le jeu terminée. Relance sans --sans-jeu pour la suite.')
        return 0

    etape('4. vérification jeu lancé')
    if not attendre_jeu():
        print('jeu pas lancé au bout de 30 min')
        return 1
    if py('verifier_profil_jeu.py', profil):
        print('DOUTE : le moteur ne concorde pas (voir ci-dessus, docs/FLAMEFORGER_MAJ_JEU.md étape 6)')
        return 2
    if py('mesurer_curseur.py', '--ecrire'):
        print('DOUTE : aperçu de construction introuvable (marteau en main ?). Relancer : '
              'py tools/mesurer_curseur.py --ecrire')
        return 2

    etape('5. tests, version, zip, dépôt')
    if py('lancer_tests.py'):
        print('ÉCHEC des tests')
        return 1
    v = monter_version(build)
    print('version', v)
    if py('construire_appli.py', '--zip') or py('preparer_depot.py'):
        print('ÉCHEC zip / dépôt')
        return 1
    print(f'\nPRÊT : dist\\Flameforger-{v}.zip ; dépôt préparé dans publication\\github\\flameforger.\n'
          'Reste : accord pour le commit + push GitHub, puis le zip sur Nexus.')
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.exit(main())
