"""02/12 (demande : coffre / atelier pris qu'on monte, descend ou déplace : « si il y a un bloc ça doit mettre en
rouge », « pareil pour toutes les possibilités ») : BLOCS DU MONDE autour d'un point, lus dans la DERNIÈRE
SAUVEGARDE du jeu (copier.World : zones de base, terrain compris). Relue en fond quand le fichier change (le fantôme
ne s'arrête jamais pour ça). Limites : blocs posés depuis la dernière sauvegarde inconnus ; hors des zones de base :
« on ne sait pas » (None).
02/12 (« on peut bloquer le coffre et les ateliers quand ils vont dans un objet déjà présent ? ») : + OBJETS de la
sauvegarde (meubles, coffres, ateliers…) à leur taille réelle (boîte d'encombrement du jeu, noms_jeu.template_info),
tournée comme l'objet (même convention que vue3d)."""
import os
import threading
import time

import numpy as np


class Occupation:
    def __init__(self, chemin):
        """chemin() -> fichier .ksd du monde (ou None)"""
        self.chemin = chemin
        self.monde = None
        self.cle = None
        self.t_vu = 0.0
        self.cours = False
        self.obj_lo = self.obj_hi = self.obj_pos = None

    def _charger(self, f, cle):
        try:
            import copier
            data = open(f, 'rb').read()
            monde = copier.World(data)
            try:
                objets = objets_du_monde(data)
            except Exception:
                objets = (None, None, None)
            # tout lu, puis publié ensemble (le monde en dernier : « lu » = blocs ET objets prêts)
            self.obj_lo, self.obj_hi, self.obj_pos = objets
            self.monde = monde
            self.cle = cle
        except Exception:
            self.cle = cle                         # illisible : on ne réessaie qu'au prochain changement
        finally:
            self.cours = False

    def tenir_a_jour(self):
        """à appeler souvent : relit la sauvegarde en fond si elle a changé (contrôle au plus toutes les 2 s)"""
        now = time.time()
        if self.cours or now - self.t_vu < 2:
            return
        self.t_vu = now
        try:
            f = self.chemin()
            st = os.stat(f)
        except (OSError, TypeError):
            return
        cle = (f, st.st_mtime, st.st_size)
        if cle != self.cle:
            self.cours = True
            threading.Thread(target=self._charger, args=(f, cle), daemon=True).start()

    def bloc_dans(self, lo_m, hi_m):
        """un bloc plein dans la boîte [lo_m, hi_m] (mètres) ? True / False ; None si on ne sait pas (sauvegarde
        pas encore lue, ou boîte hors des zones de base)"""
        w = self.monde
        if w is None:
            return None
        lo = np.floor(np.asarray(lo_m, dtype=float) * 2).astype(int)
        hi = np.floor(np.asarray(hi_m, dtype=float) * 2).astype(int)
        inconnu = False
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    try:
                        v = w.get((x, y, z))
                    except Exception:
                        v = None
                    if v is None:
                        inconnu = True
                    elif v[0]:
                        return True
        return None if inconnu else False

    def objet_dans(self, lo_m, hi_m, sauf=None, rayon_sauf=0.3):
        """un objet de la sauvegarde chevauche la boîte [lo_m, hi_m] (m) ? True / False ; None si pas encore lue.
        sauf : position (m) d'un objet à ignorer (le coffre pris lui-même, encore à sa place dans la sauvegarde)"""
        if self.obj_lo is None:
            return None
        lo, hi = np.asarray(lo_m, dtype=float), np.asarray(hi_m, dtype=float)
        m = np.all(self.obj_lo < hi, axis=1) & np.all(self.obj_hi > lo, axis=1)
        if sauf is not None and m.any():
            m &= np.linalg.norm(self.obj_pos - np.asarray(sauf, dtype=float), axis=1) > rayon_sauf
        return bool(m.any())


def boite_monde(pos, info):
    """boîte (lo, hi) en m, axes du monde, d'un objet en `pos` (m) ; info = vue3d.entity_info (aabb, yaw)"""
    import math
    mn, mx = info['aabb'][:2]
    t = math.radians(info.get('yaw') or 0)
    ax, az = (math.cos(t), -math.sin(t)), (math.sin(t), math.cos(t))      # axes x et z locaux (vue3d)
    xs, zs = [], []
    for lx in (mn[0], mx[0]):
        for lz in (mn[2], mx[2]):
            xs.append(pos[0] + lx * ax[0] + lz * az[0])
            zs.append(pos[2] + lx * ax[1] + lz * az[1])
    return (np.array([min(xs), pos[1] + mn[1], min(zs)]), np.array([max(xs), pos[1] + mx[1], max(zs)]))


def objets_du_monde(data):
    """(lo (N, 3), hi (N, 3), pos (N, 3)) des objets de la sauvegarde (mêmes enregistrements que plans.extract)"""
    import entites
    import vue3d
    ec = entites.EntityChunk(entites.unpack_block(entites.section_block(data))[1])
    los, his, poss = [], [], []
    for sec in ec.sections:
        for g in sec['groups']:
            if g['special']:
                continue
            for r in g['records']:
                if entites.has_own_float_position(g['cell'], r):
                    continue
                try:
                    w = entites.to_world(g['cell'], entites.get_local(r))
                    e = {'template': ec.templates[entites.template_index(r)].hex(), 'rot': bytes(r[8:13]).hex(),
                         'rest': ''}
                    lo, hi = boite_monde(w, vue3d.entity_info(e))
                except Exception:
                    continue
                los.append(lo)
                his.append(hi)
                poss.append(w)
    if not los:
        z = np.zeros((0, 3))
        return z, z, z
    return np.array(los), np.array(his), np.array(poss, dtype=float)
