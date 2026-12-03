"""Icônes D'ORIGINE DU JEU (30/11 : « il faut vraiment qu'on ne dépende plus du wiki »).

Le jeu livre l'icône de chaque objet sous forme d'image : ressource keen::UiTextureResource (extraite par
kfc-parser dans kfc/ui/UiTextureResource), nommée « <ItemInfo.debugName>_icon » (3 995 objets) ou désignée
par ItemInfo.iconImage (blocs, pièces : 273 objets) -> les 4 268 objets du jeu ont la leur.
Formats : BC7 256 px avec mips (on lit directement le mip de 64 px) ou RGBA 512 px (réduit en moyenne).
Lecture seule du jeu (contenu lu par kfc_lecture).

Sortie : tools/data/icones_jeu/<itemId>.png (64 px) + index.json.
Usage : py tools/icones_jeu.py [--tout]   (sans --tout : seulement les manquantes)
Dans l'appli : chemin(iid), chemin_nom(nom français), chemin_modele(guid hex du modèle posé) -> PNG ou None.
"""
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
DOSSIER = os.path.join(HERE, 'data', 'icones_jeu')
ITEMS = os.path.join(ROOT, 'kfc', 'items')
UI = os.path.join(ROOT, 'kfc', 'ui')
TAILLE = 64


def chemin(iid):
    p = os.path.join(DOSSIER, f'{iid}.png')
    return p if os.path.exists(p) else None


_par_nom = None


def chemin_nom(nom):
    """icône d'après le nom français (plusieurs objets du même nom : le premier qui a une icône)"""
    global _par_nom
    if _par_nom is None:
        import noms_jeu
        _par_nom = {}
        for i, n in noms_jeu.load()['objets'].items():
            p = chemin(i)
            if p:
                _par_nom.setdefault(n, p)
    return _par_nom.get(nom)


_par_modele = None


def chemin_modele(guid_hex):
    """icône d'un objet posé (GUID du modèle d'entité) via ses itemIds"""
    global _par_modele
    if _par_modele is None:
        import noms_jeu
        _par_modele = {}
        for g, info in noms_jeu.load().get('modeles_info', {}).items():
            for i in info.get('ids', []):
                p = chemin(i)
                if p:
                    _par_modele[g] = p
                    break
    return _par_modele.get(guid_hex)


def correspondances():
    """{itemId: fiche UiTextureResource} : nom « <debugName>_icon », sinon iconImage"""
    textures, par_nom = {}, {}
    for f in glob.glob(os.path.join(UI, '**', '*.json'), recursive=True):
        d = json.load(open(f, encoding='utf-8'))
        textures[d.get('$guid')] = d
        par_nom.setdefault(str(d.get('debugName', '')).lower(), d)
    out = {}
    for f in glob.glob(os.path.join(ITEMS, '**', '*.json'), recursive=True):
        d = json.load(open(f, encoding='utf-8'))
        iid = (d.get('itemId') or {}).get('value')
        if iid is None:
            continue
        t = textures.get(d.get('iconImage')) if d.get('iconImage') else None
        if t is None:
            dn = str(d.get('debugName') or '')
            t = par_nom.get((dn + '_icon').lower()) or par_nom.get((dn.lstrip('_') + '_icon').lower())
        if t is not None:
            out[str(iid)] = t
    return out


def image(t, k=None):
    """fiche UiTextureResource -> tableau (64, 64, 4) uint8, ou None (format non lu)"""
    import numpy as np
    import kfc_lecture
    import bc7
    k = k or kfc_lecture.KFC()
    h = t['data']['hash']
    b = k.read_content(h['size'], h['hash0'], h['hash1'], h['hash2'])
    if not b:
        return None
    w, hh, fmt = t['size']['x'], t['size']['y'], t['format']
    if fmt.startswith('BC7'):
        o, n = 0, int(t.get('levelCount') or 1)
        while max(w, hh) > TAILLE and n > 1 and w > 4 and hh > 4:   # mip le plus proche de 64 px
            o += ((w + 3) // 4) * ((hh + 3) // 4) * 16
            w, hh, n = w // 2, hh // 2, n - 1
        px = bc7.decode_bc7(b[o:o + ((w + 3) // 4) * ((hh + 3) // 4) * 16], w, hh)
    elif fmt.startswith('R8G8B8A8'):
        px = b[:w * hh * 4]
    else:
        return None
    a = np.frombuffer(px, dtype=np.uint8).reshape(hh, w, 4).astype(np.float64)
    if w > TAILLE and w % TAILLE == 0 and hh % TAILLE == 0:          # réduction en moyenne (alpha prémultiplié)
        f = w // TAILLE
        al = a[:, :, 3:4] / 255
        c = (a[:, :, :3] * al).reshape(TAILLE, f, TAILLE, f, 3).mean((1, 3))
        al2 = al.reshape(TAILLE, f, TAILLE, f, 1).mean((1, 3))
        a = np.concatenate([np.where(al2 > 0, c / np.maximum(al2, 1e-6), 0), al2 * 255], 2)
    return np.clip(a, 0, 255).astype(np.uint8)


def ecrire(p, arr):
    import modeles3d
    h, w = arr.shape[:2]
    tmp = p + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(modeles3d._png_rgba(w, h, arr.tobytes()))
    os.replace(tmp, p)


def _dessiner(lot, k=None, log=print):
    """[(itemId, fiche)] -> (écrites, erreurs)"""
    import kfc_lecture
    k = k or kfc_lecture.KFC()
    n = err = 0
    for iid, t in lot:
        p = os.path.join(DOSSIER, f'{iid}.png')
        try:
            arr = image(t, k)
        except Exception as e:                      # contenu illisible : pas d'icône pour cet objet
            arr, err = None, err + 1
            log(f'  icône {iid} impossible : {e!r}')
        if arr is not None:
            ecrire(p, arr)
            n += 1
    return n, err


def _en_parallele(lot, nb, log=print):
    """01/12 (puissance du PC) : `nb` processus en PRIORITÉ BASSE se partagent le dessin -> (écrites, erreurs)"""
    import subprocess
    import tempfile
    import puissance
    procs, fichiers = [], []
    try:
        for i in range(nb):
            part = lot[i::nb]
            if not part:
                continue
            fd, f = tempfile.mkstemp(prefix='icones_lot_', suffix='.json')
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump({'dossier': DOSSIER, 'lot': part}, fh)
            fichiers.append(f)
            procs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), '--lot', f],
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                          creationflags=puissance.BASSE | puissance.SANS_FENETRE))
        n = err = 0
        for pr in procs:
            out, _ = pr.communicate(timeout=1800)
            try:
                a, b = json.loads(out.strip().splitlines()[-1])
            except Exception:                       # processus raté : ses icônes manquantes seront refaites
                a, b = 0, 0
            n, err = n + a, err + b
        return n, err
    finally:
        for pr in procs:
            if pr.poll() is None:
                pr.kill()
        for f in fichiers:
            try:
                os.remove(f)
            except OSError:
                pass


def construire(tout=False, ids=None, log=print, travailleurs=1, corr=None):
    """écrit les icônes manquantes (ou toutes, ou `ids`) -> nombre écrit. 01/12 : `travailleurs` > 1 = dessin
    partagé entre plusieurs processus (puissance.travailleurs()) ; `corr` = correspondances() déjà lues"""
    os.makedirs(DOSSIER, exist_ok=True)
    corr = corr if corr is not None else correspondances()
    t0 = time.time()
    lot = []
    for iid, t in sorted(corr.items()):
        p = os.path.join(DOSSIER, f'{iid}.png')
        if ids is not None:
            if iid not in ids:
                continue
        elif os.path.exists(p) and not tout:
            continue
        lot.append((iid, t))
    if travailleurs > 1 and len(lot) >= 200:
        n, err = _en_parallele(lot, travailleurs, log)
        reste = [(i, t) for i, t in lot if not os.path.exists(os.path.join(DOSSIER, f'{i}.png'))]
        if len(reste) > err:                        # un processus a échoué : le reste ici, comme avant
            a, b = _dessiner(reste, log=log)
            n, err = n + a, b
    else:
        n, err = _dessiner(lot, log=log)
    idx = {f[:-4]: f for f in os.listdir(DOSSIER) if f.endswith('.png')}
    with open(os.path.join(DOSSIER, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(idx, f)
    log(f'fini : {n} icône(s) écrite(s), {err} erreur(s), {len(idx)} en tout, {time.time() - t0:.0f} s')
    return n


if __name__ == '__main__':
    if '--lot' in sys.argv:                         # processus de dessin (voir _en_parallele)
        with open(sys.argv[sys.argv.index('--lot') + 1], encoding='utf-8') as fh:
            q = json.load(fh)
        DOSSIER = q['dossier']
        print(json.dumps(_dessiner([tuple(x) for x in q['lot']], log=lambda m_: None)))
    else:
        import puissance
        construire(tout='--tout' in sys.argv, travailleurs=puissance.travailleurs())
