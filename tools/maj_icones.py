"""30/11 (demande : « oui automatiser les icônes ») : après une MISE À JOUR DU JEU, ré-extraire les fichiers utiles
aux icônes puis écrire celles des nouveaux objets (et des objets dont l'image a changé).
30/11 (2) : la même extraction met aussi à jour les DONNÉES DU JEU (noms 15 langues, recettes, niveaux, cache des
blocs) : voir donnees().
Icônes D'ORIGINE DU JEU (tools/icones_jeu.py ; plus de wiki ni d'icônes dessinées, 30/11). Toujours actif.
Signature du jeu = taille + date de enshrouded.kfc, retenue dans kfc/signature_jeu.json après une extraction réussie.
Extraction : kfc/bin/kfc-parser.exe unpack (LECTURE SEULE du jeu ; jamais repack / restore) dans kfc/_maj, puis
échange des dossiers (l'ancien est gardé dans kfc/_ancien jusqu'à la fin). Tout échec : l'existant reste tel quel.

30/11 (publication) : sert aussi au PREMIER LANCEMENT chez un joueur (kfc/ vide) : extrait aussi gabarits, modèles 3D,
matériaux, monde des voxels (fantôme texturé, vue 3D réaliste, regrouper) et reconstruit modeles3d.json /
sous_modeles3d.json. kfc-parser : kfc/bin (projet) ou outils/kfc-parser (appli autonome, GPL, livré à part).
`progres` (facultatif) reçoit un texte court à MONTRER au joueur pendant l'extraction, puis None à la fin.

Usage : py tools/maj_icones.py [--forcer]      (sinon : lancé en arrière-plan par le compagnon au démarrage)
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
KFC = os.path.join(ROOT, 'kfc')
# kfc-parser (Brabb3l, GPL-3.0, NON modifié) : kfc/bin dans le projet, outils/kfc-parser dans l'appli autonome
PARSERS = [os.path.join(KFC, 'bin', 'kfc-parser.exe'), os.path.join(ROOT, 'outils', 'kfc-parser', 'kfc-parser.exe')]
PARSER = next((p for p in PARSERS if os.path.isfile(p)), PARSERS[0])
SIGNATURE = os.path.join(KFC, 'signature_jeu.json')
# copie de kfc-parser à part : extract-types écrit reflection_data.json À CÔTÉ de l'exe ; celui de kfc/bin (lu par
# contrat_ecs.py) n'est donc jamais touché ici
OUTIL = os.path.join(KFC, 'outil_maj')
# dossier de kfc/ -> type(s) extrait(s) : icônes (icones_jeu.py) ; 30/11 : aussi noms (loca), recettes
DOSSIERS = {'items': 'tkeen::ItemInfo', 'ui': 'tkeen::UiTextureResource', 'loca': 'tkeen::LocaTagCollectionResource',
            'recettes': 'tkeen::RecipeRegistryResource,tkeen::WorkshopRegistryResource',
            # 30/11 : premier lancement chez un joueur : tout ce que l'appli lit dans kfc/
            'templates': 'tkeen::ecs::TemplateResource', 'rendermodels': 'tkeen::RenderModel',
            'RenderMaterialResource': 'tkeen::RenderMaterialResource', 'voxworld': 'tkeen::VoxelWorldResource',
            'voxmat': 'tkeen::BuildingMaterialBlendingResource,tkeen::SimpleWorldMaterialResource'}
# nom montré au joueur pendant l'extraction
NOMS = {'types du jeu': 'types du jeu', 'items': 'objets', 'ui': 'icônes', 'loca': 'noms', 'recettes': 'recettes',
        'templates': 'gabarits', 'rendermodels': 'modèles 3D', 'RenderMaterialResource': 'matériaux',
        'voxworld': 'monde', 'voxmat': 'blocs', 'icones': 'icônes',
        # 01/12 : sans « , » (partie variable d'un texte traduit, voir langue._regex)
        'donnees': 'noms et modèles 3D'}
# 01/12 (« tout le long du téléchargement on voit un compteur en pourcentage ») : {1} = pourcentage de TOUT
# 01/12 (3) (demande : « préciser que c'est juste pour que l'application ait les textures du jeu à jour, ça peut
# faire peur de voir qu'on télécharge quelque chose ») : on LIT les fichiers du jeu sur ce PC, rien n'est téléchargé
PREMIERE = ("Préparation des icônes et textures du jeu pour l'appli (lecture des fichiers du jeu sur ce PC, rien "
            "n'est téléchargé ; première fois, quelques minutes) : {0}… {1} %")
MAJ = ("Mise à jour des icônes et textures du jeu pour l'appli (le jeu a été mis à jour ; lecture des fichiers du jeu "
       "sur ce PC, rien n'est téléchargé) : {0}… {1} %")
# durée de chaque étape en secondes : poids du pourcentage. Mesuré chez le joueur le 01/12 (16 cœurs) : 3 min 40 en
# tout avant, ~1 min depuis l'adaptation à la puissance du PC (puissance.py) ; « icones » = préchauffage + lecture
# des fiches, « donnees » = noms, recettes, niveaux, modèles 3D PENDANT le dessin des icônes
POIDS = {'types du jeu': 2, 'items': 3, 'ui': 4, 'loca': 1, 'recettes': 1, 'templates': 10, 'rendermodels': 8,
         'RenderMaterialResource': 2, 'voxworld': 1, 'voxmat': 12, 'icones': 10, 'donnees': 14}
PRETES = 'Données du jeu prêtes (icônes, noms, recettes, modèles 3D).'


class Avancement:
    """01/12 : pourcentage CONTINU pendant la préparation : chaque étape vaut POIDS[étape] ; pendant une étape, le
    pourcentage avance avec le temps écoulé (au plus 97 % de l'étape tant qu'elle n'est pas finie), relu chaque
    seconde par un fil ; ne recule jamais, 99 % au plus avant la fin. Appelé comme une fonction (texte) : message
    final (échec, fin) et arrêt du fil."""

    def __init__(self, progres, modele, poids=None):
        self.progres, self.modele, self.poids = progres, modele, dict(poids or POIDS)
        self.total = float(sum(self.poids.values())) or 1.0
        self.fait, self.cle, self.t0, self.dernier = 0.0, None, 0.0, -1
        self._stop = threading.Event()
        threading.Thread(target=self._tic, daemon=True, name='maj_pourcentage').start()

    def __call__(self, texte):
        self.arreter()
        self.progres(texte)

    def arreter(self):
        self._stop.set()

    def pourcentage(self):
        if self.cle is None:
            return 0
        w = self.poids.get(self.cle, 1)
        part = min(0.97, (time.time() - self.t0) / w) if w else 0.0
        return max(self.dernier, min(99, int((self.fait + w * part) * 100 / self.total)))

    def phase(self, cle):
        if self.cle is not None:
            self.fait += self.poids.get(self.cle, 1)
        self.cle, self.t0 = cle, time.time()
        self._montrer(force=True)

    def _montrer(self, force=False):
        p = self.pourcentage()
        if (force or p != self.dernier) and not self._stop.is_set():
            self.dernier = p
            nom = NOMS.get(self.cle, self.cle)
            try:
                self.progres(self.modele.format(nom, p))
            except Exception:
                pass

    def _tic(self):
        while not self._stop.wait(1.0):
            if self.cle is not None:
                self._montrer()


def oublier_caches():
    """01/12 : données du jeu relues sans relancer l'appli : vide les caches des modules déjà chargés (fichiers
    absents au démarrage -> caches vides gardés)"""
    caches = {'ressources': ('_D', '_POP'), 'niveaux': ('_DATA',), 'noms_jeu': ('_cache',),
              'icones_jeu': ('_par_nom', '_par_modele'), 'batir': ('_CAT', '_ITEMS_BLOCS'),
              'modeles3d': ('_kfc', '_index', '_lien', '_sous', '_blend', '_monde')}
    for mod, noms in caches.items():
        m = sys.modules.get(mod)
        for n in noms if m else ():
            if hasattr(m, n):
                setattr(m, n, None)
    m = sys.modules.get('modeles3d')
    for n in ('_cache_web', '_cache_tex', '_cache_bloc', '_toits'):
        if m is not None and isinstance(getattr(m, n, None), dict):
            getattr(m, n).clear()
# 30/11 : version du contenu extrait ; plus haute que celle retenue -> nouvelle extraction (même jeu inchangé)
VERSION_DONNEES = 2
_en_cours = threading.Lock()


def _jeu():
    try:
        import version_jeu
        return version_jeu.dossier_jeu()
    except Exception:
        from kfc_lecture import GAME
        return GAME if os.path.isfile(os.path.join(GAME, 'enshrouded.kfc')) else None


def signature(jeu):
    st = os.stat(os.path.join(jeu, 'enshrouded.kfc'))
    return {'taille': st.st_size, 'date': int(st.st_mtime)}


def _lire_signature():
    try:
        return json.load(open(SIGNATURE, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _ecrire_signature(sig):
    sig = dict(sig, donnees=VERSION_DONNEES)
    tmp = SIGNATURE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(sig, f)
    os.replace(tmp, SIGNATURE)


def _empreintes():
    """{itemId: contenu de l'image d'icône (hash du jeu)} des fiches extraites actuelles"""
    import icones_jeu
    return {i: json.dumps(t.get('data', {}).get('hash'), sort_keys=True) for i, t in icones_jeu.correspondances().items()}


def a_faire(jeu=None):
    """'' si rien à faire, sinon la raison. 1re fois : extraction plus récente que le jeu -> on retient seulement"""
    jeu = jeu or _jeu()
    if not jeu or not os.path.isfile(PARSER):
        return ''
    sig = signature(jeu)
    vu = _lire_signature()
    if vu is None:
        ds = [os.path.join(KFC, d) for d in DOSSIERS]
        if all(os.path.isdir(d) for d in ds) and min(os.stat(d).st_mtime for d in ds) > sig['date']:
            _ecrire_signature(sig)                  # extraction déjà faite après la dernière mise à jour du jeu
            return ''
        return 'première vérification'
    if (vu.get('taille'), vu.get('date')) != (sig['taille'], sig['date']):
        return 'jeu mis à jour'
    if vu.get('donnees', 1) < VERSION_DONNEES or not all(os.path.isdir(os.path.join(KFC, d)) for d in DOSSIERS):
        return 'données du jeu à compléter'
    return ''


def extraire(jeu, log=print, progres=None, modele=MAJ):
    """kfc-parser unpack de chaque type dans kfc/_maj/<dossier>, puis échange. -> True si tout est en place"""
    maj, ancien = os.path.join(KFC, '_maj'), os.path.join(KFC, '_ancien')
    for d in (maj, ancien):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(maj)
    os.makedirs(OUTIL, exist_ok=True)
    exe = os.path.join(OUTIL, 'kfc-parser.exe')
    if not os.path.isfile(exe) or os.path.getsize(exe) != os.path.getsize(PARSER):
        shutil.copy2(PARSER, exe)

    import puissance
    nb = str(puissance.travailleurs())          # 01/12 : cœurs selon le PC, priorité basse (le jeu d'abord)

    def lancer(*args):
        return subprocess.run([exe, '-t', nb, *args], cwd=OUTIL, capture_output=True, text=True, errors='replace',
                              timeout=1800, creationflags=puissance.BASSE | puissance.SANS_FENETRE)
    etapes = [('types du jeu', ['extract-types', '-g', jeu], os.path.join(OUTIL, 'reflection_data.json'))]
    etapes += [(t, ['unpack', '-g', jeu, '-o', os.path.join(maj, d), '-f', t], os.path.join(maj, d))
               for d, t in DOSSIERS.items()]
    total = len(etapes) + 1                     # + reconstruction des données (donnees())
    for i, (nom, args, sortie) in enumerate(etapes, 1):   # types d'abord : ils peuvent avoir changé
        log(f'icônes : extraction {nom}…')
        if progres:
            cle = os.path.basename(sortie) if sortie.startswith(maj) else 'types du jeu'
            if hasattr(progres, 'phase'):           # 01/12 : pourcentage continu (Avancement)
                progres.phase(cle)
            else:
                progres(modele.format(NOMS.get(cle, cle), round(100 * (i - 1) / total)))
        r = lancer(*args)
        if r.returncode or not os.path.exists(sortie):
            log(f'icônes : extraction impossible ({nom}) : {(r.stderr or r.stdout)[-300:]}')
            shutil.rmtree(maj, ignore_errors=True)
            return False
    os.makedirs(ancien)
    for dossier in DOSSIERS:
        if os.path.isdir(os.path.join(KFC, dossier)):
            os.replace(os.path.join(KFC, dossier), os.path.join(ancien, dossier))
        os.replace(os.path.join(maj, dossier), os.path.join(KFC, dossier))
    shutil.rmtree(maj, ignore_errors=True)
    shutil.rmtree(ancien, ignore_errors=True)
    return True


def mettre_a_jour(forcer=False, log=print, progres=None):
    """-> nombre d'icônes dessinées, ou None si rien n'a été fait"""
    import icones_jeu
    if not _en_cours.acquire(blocking=False):
        return None
    try:
        jeu = _jeu()
        raison = 'demandé' if forcer else a_faire(jeu)
        if not jeu or not raison:
            return None
        log(f'icônes : {raison}, mise à jour des fichiers du jeu (quelques minutes, en arrière-plan)')
        premiere = not os.path.isdir(os.path.join(KFC, 'items'))
        modele = PREMIERE if premiere else MAJ
        if progres:
            progres = av = Avancement(progres, modele)
        import puissance
        puissance.priorite_basse()              # 01/12 : ce fil passe après le jeu
        sig = signature(jeu)
        avant = {} if premiere else _empreintes()   # 1re fois : tout est neuf, rien à comparer
        if not extraire(jeu, log, progres, modele):
            if progres:
                progres('Données du jeu pas préparées (extraction impossible) : nouvel essai au prochain lancement.')
            return None
        if hasattr(progres, 'phase'):
            progres.phase('icones')
        prechauffer()
        corr = icones_jeu.correspondances()
        apres = {i: json.dumps(t.get('data', {}).get('hash'), sort_keys=True) for i, t in corr.items()}
        changes = [i for i, e in apres.items() if avant.get(i) != e] if avant else []
        icones_jeu._par_nom = icones_jeu._par_modele = None
        for i in changes:                               # image changée : réécrite (les manquantes aussi)
            p = os.path.join(icones_jeu.DOSSIER, f'{i}.png')
            if os.path.exists(p):
                os.remove(p)
        # 01/12 : icônes dessinées (processus à part, selon le PC) PENDANT la reconstruction des données
        res = {}
        fil = threading.Thread(target=lambda: res.update(n=icones_jeu.construire(
            log=lambda m_: None, travailleurs=puissance.travailleurs(), corr=corr)), daemon=True, name='icones')
        fil.start()
        if hasattr(progres, 'phase'):
            progres.phase('donnees')
        ok = donnees(log)
        fil.join()
        n = res.get('n', 0)
        if premiere:                            # 01/12 : « 0 objet(s) changés » trompeur au 1er lancement
            log(f'icônes : {n} dessinées')
        else:
            log(f'icônes : à jour ({len(changes)} objet(s) nouveaux ou changés)')
        if not ok:
            if progres:
                progres('Données du jeu pas préparées (reconstruction impossible) : nouvel essai au prochain '
                        'lancement.')
            return None                         # signature non retenue : on réessaiera au prochain lancement
        _ecrire_signature(sig)
        oublier_caches()                        # 01/12 : relues tout de suite, plus besoin de relancer
        if progres:
            progres(PRETES if premiere else None)
        if premiere:
            log('données du jeu : prêtes (icônes, noms, recettes, modèles 3D)')
        return max(n, 0)
    finally:
        if 'av' in locals():
            av.arreter()
        _en_cours.release()


def prechauffer():
    """01/12 : lit une fois EN PARALLÈLE les fichiers tout juste extraits (fils selon le PC) : l'antivirus les vérifie
    et Windows les garde en mémoire ; les lectures suivantes, une par une, deviennent rapides (mesuré : 12 269
    gabarits lus un par un à froid 51 s, en parallèle < 2 s)"""
    import glob
    import puissance
    fichiers = []
    for d in ('items', 'ui', 'templates', 'rendermodels'):
        fichiers += glob.glob(os.path.join(KFC, d, '**', '*.json'), recursive=True)

    def lire(f):
        try:
            with open(f, 'rb') as fh:
                while fh.read(1 << 20):
                    pass
        except OSError:
            pass
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(puissance.fils_lecture()) as ex:
        list(ex.map(lire, fichiers, chunksize=64))


def donnees(log=print):
    """30/11 (demande : données du jeu à jour automatiquement) : après l'extraction, reconstruit noms des objets
    (objets_jeu.json), noms dans les 15 langues (<code>_jeu.json), recettes (recettes.json), niveaux (niveaux.json),
    cache des blocs (items_blocs.json). Chaque fichier est écrit à côté puis échangé : un échec laisse l'ancien.
    -> True si tout a été reconstruit"""
    import noms_jeu
    import noms_jeu_langues
    import ressources
    import niveaux
    import batir
    import lien_modeles3d
    import sous_modeles3d
    data = os.path.join(HERE, 'data')
    log('données du jeu : reconstruction (noms, recettes, niveaux)…')
    sauve = {}
    for f in ('objets_jeu.json', 'recettes.json', 'niveaux.json', 'items_blocs.json', 'modeles3d.json',
              'sous_modeles3d.json'):
        p = os.path.join(data, f)
        if os.path.exists(p):
            shutil.copy2(p, p + '.avant')
            sauve[f] = p
    try:
        db = noms_jeu.build(KFC)
        if len(db['objets']) < 100:                 # extraction incomplète : on garde l'existant
            raise ValueError(f"{len(db['objets'])} noms seulement")
        tmp = noms_jeu.OUT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(db, fh, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, noms_jeu.OUT)
        noms_jeu._cache = None
        ressources.construire_cache()
        ressources._D = None
        batir._ITEMS_BLOCS = None
        if os.path.exists(batir.CACHE_ITEMS_BLOCS):
            os.remove(batir.CACHE_ITEMS_BLOCS)      # refait au prochain besoin (le dossier des fiches a changé)
        niveaux._DATA = None
        niveaux.construire()
        import regrouper                            # 30/11 : tailles de pile / cases des coffres refaites
        if os.path.exists(regrouper.DONNEES):
            os.remove(regrouper.DONNEES)
        regrouper._D = None
        noms_jeu_langues.main(KFC, log=lambda m_: None)
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):    # 30/11 : modèles 3D des objets posables (fantôme, vue 3D)
            lien_modeles3d.main()
            sous_modeles3d.main()
    except Exception as e:
        for f, p in sauve.items():                  # retour aux fichiers d'avant
            os.replace(p + '.avant', p)
        noms_jeu._cache = ressources._D = niveaux._DATA = batir._ITEMS_BLOCS = None
        log(f'données du jeu : reconstruction impossible ({e!r}), anciennes données gardées')
        return False
    for p in sauve.values():
        if os.path.exists(p + '.avant'):
            os.remove(p + '.avant')
    try:                                            # 20/12 : refait ici (arrière-plan), pas au 1er affichage du pinceau
        batir._ITEMS_BLOCS = batir._items_blocs_charger() or None
    except Exception as e:
        log(f'cache des blocs : sera refait au prochain besoin ({e!r})')
    log(f"données du jeu : à jour ({len(db['objets'])} objets nommés)")
    return True


def en_arriere_plan(log=print, progres=None):
    """appelé au démarrage du compagnon : ne bloque jamais l'appli ; toute erreur -> journal"""
    def run():
        try:
            mettre_a_jour(log=log, progres=progres)
        except Exception as e:
            log(f'icônes : mise à jour impossible ({e!r})')
            if progres:
                progres('Données du jeu pas préparées : nouvel essai au prochain lancement.')
    t = threading.Thread(target=run, daemon=True, name='maj_icones')
    t.start()
    return t


if __name__ == '__main__':
    print(mettre_a_jour(forcer='--forcer' in sys.argv))
