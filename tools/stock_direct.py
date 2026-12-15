"""30/11 (demande : voir le stock des coffres EN DIRECT, sans attendre la sauvegarde du jeu, ~30 s) : relevé des stocks
lu DANS LE JEU par le mod Flameforger (commande FFSTK1, lecture seule : rien n'est jamais écrit dans le jeu).

Commande : <jeu>\\flameforger\\commandes\\<nom>.stk (extension à part : traitée à chaque passage du mod, même pendant
un collage) = "FFSTK1\\0\\0", u32 nb, nb × f64 boîte[6] (x0 y0 z0 x1 y1 z1 en m), u32 nt, nt × u32 types (0 = tout
objet qui a un inventaire). Réponse : resultats\\<nom>.ffs = "FFSTKR1\\0", u32 n, n × {u32 itemId, u64 modèle[2],
f64 position[3] (m), u32 nc, nc × {u32 itemId, u32 quantité}}, puis resultats\\<nom>.txt (« OK … » / « ERREUR … »).

Boîtes envoyées : les zones des bases (carte_base.zones, toute la hauteur, comme le retrait des ressources) + une
petite boîte autour de chaque coffre / atelier de la sauvegarde hors des bases (les totaux restent comparables).
Un coffre tout neuf HORS base n'est donc vu qu'après la sauvegarde suivante.

lire(chemin_monde, log=print, attente=3.0) -> liste au MÊME FORMAT que inventaire.coffres() / ateliers()
  ({'nom': None, 'type', 'pos' (x, h, z arrondis 0,1), 'n', 'objets': [(nom, quantité)], 'item', 'pos_m',
  + 'atelier': True pour un atelier}), ou None (mod absent / ancien, jeu pas lancé, pas de monde, jeu occupé, pas de
  réponse en `attente` s). Ne lève jamais d'exception, ne bloque jamais plus que `attente` (+ lecture de la sauvegarde
  déjà en cache).
disponible() -> mod installé (DLL qui connaît FFSTK1) ET jeu lancé ; rapide (résultats gardés 2 s).
Coffre ou atelier : d'après la sauvegarde (section des coffres / des ateliers) ; type pas encore sauvegardé :
« Chest » dans le nom anglais du modèle = coffre, sinon atelier.
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MAGIC_STK = b'FFSTK1\0\0'
MAGIC_STKR = b'FFSTKR1\0'
from chemins import JEU as JEU_DEFAUT   # 30/11 : trouvé tout seul
DLL = 'flameforger-runtime.dll'
BOITES_MAX = 512                 # le mod en accepte 1 024
_cache = {'dll': None, 'jeu': (0.0, False), 'dernier_message': None}


def dossier_ff():
    """<jeu>\\flameforger (même dossier que vers_flameforger.DOSSIER_FF)"""
    try:
        import vers_shroudforge as vs
        return os.path.join(vs.JEU, 'flameforger')
    except Exception:
        return os.path.join(JEU_DEFAUT, 'flameforger')


def _dll_a_jour(dossier):
    """la DLL installée connaît-elle FFSTK1 ? (relue seulement quand le fichier change)"""
    chemin = os.path.join(dossier, DLL)
    try:
        st = os.stat(chemin)
    except OSError:
        return False
    cle = (chemin, st.st_mtime_ns, st.st_size)
    if not _cache['dll'] or _cache['dll'][0] != cle:
        try:
            with open(chemin, 'rb') as f:
                ok = MAGIC_STK in f.read()
        except OSError:
            return False
        _cache['dll'] = (cle, ok)
    return _cache['dll'][1]


def _jeu_lance():
    t, ok = _cache['jeu']
    if time.time() - t < 2.0:
        return ok
    try:
        import moteur
        ok = bool(moteur.processus_present('enshrouded.exe'))
    except Exception:
        ok = False
    _cache['jeu'] = (time.time(), ok)
    return ok


def disponible(dossier=None):
    """mod installé (version qui connaît le relevé des stocks) ET jeu lancé"""
    try:
        return _dll_a_jour(dossier or dossier_ff()) and _jeu_lance()
    except Exception:
        return False


def commande(boites, types=()):
    """octets de la commande FFSTK1 ; boites = [(x0, y0, z0, x1, y1, z1)] en m"""
    b = MAGIC_STK + struct.pack('<I', len(boites))
    for bt in boites:
        b += struct.pack('<6d', *bt)
    return b + struct.pack('<I', len(types)) + b''.join(struct.pack('<I', int(t)) for t in types)


def lire_reponse(octets):
    """[(itemId, modèle (u64, u64), position m (x, h, z), [(itemId, quantité)])] ; ValueError si illisible"""
    if octets[:8] != MAGIC_STKR:
        raise ValueError('relevé illisible (en-tête)')
    try:
        n = struct.unpack_from('<I', octets, 8)[0]
        k, out = 12, []
        for _ in range(n):
            item, m0, m1, x, y, z, nc = struct.unpack_from('<I2Q3dI', octets, k)
            k += 48
            cases = [struct.unpack_from('<II', octets, k + 8 * j) for j in range(nc)]
            k += 8 * nc
            out.append((item, (m0, m1), (x, y, z), cases))
    except struct.error as ex:
        raise ValueError(f'relevé tronqué ({ex})') from None
    if k != len(octets):
        raise ValueError('relevé : octets en trop')
    return out


def boites(chemin_monde, sauvegarde=None):
    """boîtes (m) : zones des bases + 1 m autour des coffres / ateliers de la sauvegarde hors base"""
    import carte_base
    zs = carte_base.zones(chemin_monde)
    out = [(mn[0] / 2, -1000.0, mn[2] / 2, mx[0] / 2, 5000.0, mx[2] / 2) for _n, mn, mx in zs]
    for c in sauvegarde or ():
        if len(out) >= BOITES_MAX:
            break
        p = c.get('pos_m') or c['pos']
        if carte_base.zone_de(zs, p) is None:
            out.append((p[0] - 1, p[1] - 1, p[2] - 1, p[0] + 1, p[1] + 1, p[2] + 1))
    return out


def _sauvegarde(chemin_monde):
    """coffres + ateliers de la sauvegarde (en cache dans inventaire tant qu'elle ne change pas) ; [] si illisible"""
    try:
        import inventaire
        return list(inventaire.coffres(chemin_monde)) + list(inventaire.ateliers(chemin_monde))
    except Exception:
        return []


def conteneurs(releve, sauvegarde=()):
    """réponse lue (lire_reponse) -> liste au format de inventaire.coffres() / ateliers()"""
    import noms_jeu
    types_coffre = {c['item'] for c in sauvegarde if not c.get('atelier')}
    types_atelier = {c['item'] for c in sauvegarde if c.get('atelier')}
    out = []
    for item, modele, pos, cases in releve:
        tpl = struct.pack('<2Q', *modele).hex() if modele != (0, 0) else None
        info = (noms_jeu.template_info(tpl) if tpl else None) or {}
        if item in types_atelier:
            atelier = True
        elif item in types_coffre:
            atelier = False
        else:                                       # type pas encore dans la sauvegarde
            atelier = 'chest' not in (info.get('en') or '').lower()
        typ = ((noms_jeu.template_name(tpl) if tpl else None) or noms_jeu.item_name(item)
               or ('Atelier' if atelier else 'Coffre'))
        objets = [(noms_jeu.item_name(i) or f'Objet {i}', q) for i, q in cases]
        c = {'nom': None, 'type': typ, 'pos': (round(pos[0], 1), round(pos[1], 1), round(pos[2], 1)),
             'n': len(objets), 'objets': objets, 'item': item, 'pos_m': tuple(pos),
             'ids': [tuple(x) for x in cases], 'tpl': tpl}     # 14/12 : tri_en_jeu (identifiants des objets)
        if atelier:
            c['atelier'] = True
        out.append(c)
    return out


def _signaler(log, texte):
    """un message d'échec seulement quand il change (l'appli relève toutes les quelques secondes)"""
    if texte != _cache['dernier_message']:
        _cache['dernier_message'] = texte
        if texte:
            try:
                log(texte)
            except Exception:
                pass


def _menage(res):
    """réponses d'anciens relevés jamais lus (appli fermée pendant l'attente…) : effacées après 1 min"""
    try:
        for f in os.listdir(res):
            if f.startswith('stock-') and f.endswith(('.ffs', '.txt', '.tmp')):
                p = os.path.join(res, f)
                if time.time() - os.path.getmtime(p) > 60:
                    os.remove(p)
    except OSError:
        pass


def lire(chemin_monde, log=print, attente=3.0, dossier=None):
    """relevé EN DIRECT des coffres et ateliers des bases ; None si impossible (voir l'en-tête)"""
    fin = time.time() + attente
    try:
        dossier = dossier or dossier_ff()
        if not disponible(dossier):
            return None
        sauve = _sauvegarde(chemin_monde)
        bt = boites(chemin_monde, sauve)
        if not bt:
            _signaler(log, 'Stock en direct : aucune base dans ce monde.')
            return None
        nom = f'stock-{int(time.time() * 1000)}'
        cmd_dir, res = os.path.join(dossier, 'commandes'), os.path.join(dossier, 'resultats')
        os.makedirs(cmd_dir, exist_ok=True)
        cmd = os.path.join(cmd_dir, nom + '.stk')
        f_txt, f_ffs = os.path.join(res, nom + '.txt'), os.path.join(res, nom + '.ffs')
        with open(cmd + '.tmp', 'wb') as f:
            f.write(commande(bt))
        os.replace(cmd + '.tmp', cmd)
        texte = None
        while time.time() < fin:
            if os.path.exists(f_txt) and not os.path.exists(cmd):
                try:
                    with open(f_txt, encoding='utf-8') as f:
                        texte = f.read().strip()
                    break
                except OSError:
                    pass
            time.sleep(0.03)
        try:
            if texte is None:
                _signaler(log, 'Stock en direct : pas de réponse du mod à temps (jeu occupé, monde pas chargé ?).')
                return None
            if not texte.startswith('OK'):
                _signaler(log, f'Stock en direct : {texte}')
                return None
            with open(f_ffs, 'rb') as f:
                liste = conteneurs(lire_reponse(f.read()), sauve)
            _signaler(log, None)
            return liste
        finally:
            for p in (cmd, f_txt, f_ffs):
                try:
                    os.remove(p)
                except OSError:
                    pass
            _menage(res)
    except Exception as ex:                         # jamais d'erreur pour un relevé manqué
        _signaler(log, f'Stock en direct impossible ({ex!r})')
        return None


if __name__ == '__main__':
    t0 = time.time()
    r = lire(sys.argv[1]) if len(sys.argv) > 1 else None
    print(f'disponible={disponible()} ; {"rien" if r is None else f"{len(r)} conteneur(s)"} en {time.time() - t0:.2f} s')
    for c in (r or [])[:20]:
        print(c['type'], c['pos'], 'atelier' if c.get('atelier') else 'coffre', c['objets'][:4])
