"""Lecture SEULE de la mémoire d'Enshrouded (21/11) : retrouver la position de l'APERÇU DE CONSTRUCTION (le bloc
fantôme du jeu, en mode construction), pour que notre fantôme puisse le suivre en direct (option, décochée par défaut).

Idée : l'aperçu est SUR LA LIGNE DE VISÉE de la caméra (déjà trouvée : memoire_jeu.camera). On cherche les triplets
(float32 en m, ou int32 en voxels = m × 2) à moins de 30 m de la caméra et à moins de 2 m de la ligne de visée ;
puis le joueur vise ailleurs SANS bouger : on garde ce qui a bougé ET qui est encore sur la nouvelle ligne de visée.

Séance guidée à la voix (comme memoire_jeu guide) :
  avant : en jeu, en MODE CONSTRUCTION, un bloc en main, l'aperçu visible devant toi, personnage arrêté.
  « Vise un autre endroit » : bouge seulement la souris (l'aperçu se déplace), puis lâche ;
  « Ne bouge plus » : je mesure.
py tools/memoire_curseur.py guide   ->  analyse/tmp/memoire/curseur.json"""
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memoire_jeu as mj  # noqa: E402

RESULTAT = os.path.join(mj.DOSSIER, 'curseur.json')
PHRASES = {'depart': 'Retourne dans le jeu, en mode construction, un bloc en main. Début dans vingt secondes.',
           'mesure': 'Ne bouge plus. Je mesure.',
           'vise': 'Vise un autre endroit, sans bouger le personnage.',
           'stop': 'Stop. Ne bouge plus.',
           'fin': 'Terminé. Merci.',
           'rien': 'Je n\'ai rien trouvé. Terminé.'}


def dire(cle):
    mj.bip(PHRASES.get(cle, cle))


def sur_la_visee(P, cam, dmax=2.0, loin=30.0):
    """masque : points P (n, 3) en m devant la caméra, à moins de dmax de la ligne de visée"""
    d = P - cam['pos']
    t = d @ cam['regard']
    perp = np.linalg.norm(d - t[:, None] * cam['regard'][None, :], axis=1)
    return (t > 0.5) & (t < loin) & (perp < dmax)


def chercher(p, cam, log=print):
    """adresses de triplets (float m) et (int32 voxels) sur la ligne de visée -> (adresses f, adresses i)"""
    c = cam['pos']
    t0, af, ai, total = time.time(), [], [], 0
    for base, taille in p.regions():
        for o in range(0, taille, mj.MORCEAU):
            b = p.lire(base + o, min(mj.MORCEAU, taille - o))
            if not b or len(b) < 16:
                continue
            total += len(b)
            n4 = len(b) // 4 * 4
            f = np.frombuffer(b[:n4], dtype=np.float32)
            with np.errstate(invalid='ignore'):
                i = np.flatnonzero(np.abs(f[:-2] - c[0]) < 30)
                if len(i):
                    i = i[(np.abs(f[i + 1] - c[1]) < 30) & (np.abs(f[i + 2] - c[2]) < 30)]
                if len(i):
                    P = np.stack([f[i], f[i + 1], f[i + 2]], 1).astype(np.float64)
                    i = i[sur_la_visee(P, cam)]
                    af.append(np.uint64(base + o) + i.astype(np.uint64) * np.uint64(4))
            q = np.frombuffer(b[:n4], dtype=np.int32)
            cv = np.round(c * 2).astype(np.int64)
            j = np.flatnonzero(np.abs(q[:-2].astype(np.int64) - cv[0]) < 60)
            if len(j):
                j = j[(np.abs(q[j + 1].astype(np.int64) - cv[1]) < 60) & (np.abs(q[j + 2].astype(np.int64) - cv[2]) < 60)]
            if len(j):
                P = (np.stack([q[j], q[j + 1], q[j + 2]], 1).astype(np.float64) + 0.5) / 2
                j = j[sur_la_visee(P, cam, 2.5)]
                ai.append(np.uint64(base + o) + j.astype(np.uint64) * np.uint64(4))
            time.sleep(0.002)
    af = np.unique(np.concatenate(af)) if af else np.zeros(0, np.uint64)
    ai = np.unique(np.concatenate(ai)) if ai else np.zeros(0, np.uint64)
    log(f'  {total / 2**30:.1f} Go lus en {time.time() - t0:.0f} s -> {len(af)} triplets en m, {len(ai)} en voxels')
    return af, ai


# ------------------------------------------------------------------ structure trouvée le 21/11 (séance + 3 blocs posés)
# Outil de construction : floats [a, a, 0, 0] (a = 1 en général ; 0,9921 vu ; la structure est parfois en cours
# d'écriture : ~1 lecture sur 25 invalide -> on la garde) puis POINT VISÉ (x, y, z en m, sur la surface), 2 floats, puis la
# NORMALE de la face visée (+20 o après le point ; quantifiée en 1/127 : longueur 0,995 sur une pente -> tolérance 3 %). Bloc posé = floor((point + normale × 0,25) × 2) en
# voxels (vérifié sur 3 blocs : (8185, 1534, 5538), (8250, 1530, 5580), (8291, 1534, 5542)).
CURSEUR = os.path.join(mj.DOSSIER, 'curseur_adr.json')


def trouver_curseur(p, cam, log=print):
    """adresses du point visé, retrouvées PAR LA FORME (motif 1 1 0 0, normale unitaire, point à < 40 m de la
    caméra) ; la bonne est celle qui suit la visée (choisie ensuite par suivre_visee)"""
    c = cam['pos']
    t0, res = time.time(), []
    for base, taille in p.regions():
        for o in range(0, taille, mj.MORCEAU):
            b = p.lire(base + o, min(mj.MORCEAU, taille - o))
            if not b or len(b) < 64:
                continue
            f = np.frombuffer(b[:len(b) // 4 * 4], dtype=np.float32)
            with np.errstate(invalid='ignore', over='ignore'):
                # motif [a, a, 0, 0] avec 0 < a ≤ 1 (a = 1, ou 0,9921 en jeu : fondu de l'aperçu ?)
                i = np.flatnonzero((f[:-12] > 0) & (f[:-12] <= 1.0))
                i = i[(f[i + 1] == f[i]) & (f[i + 2] == 0.0) & (f[i + 3] == 0.0)] + 4      # i = point visé
                if not len(i):
                    continue
                P = np.stack([f[i], f[i + 1], f[i + 2]], 1).astype(np.float64)
                N = np.stack([f[i + 5], f[i + 6], f[i + 7]], 1).astype(np.float64)
                ok = (np.abs(np.linalg.norm(N, axis=1) - 1) < 0.03) & (np.abs(P - c).max(1) < 40)
                res += [base + o + 4 * int(k) for k in i[ok]]
            time.sleep(0.002)
    log(f'  aperçu de construction : {len(res)} structure(s) possible(s) en {time.time() - t0:.0f} s')
    return res


def lire_curseur(p, adr):
    """(point visé m, normale, voxel du bloc qui serait posé) ou None"""
    b = p.lire(adr - 16, 48)
    if not b or len(b) < 48:
        return None
    f = np.frombuffer(b, dtype=np.float32).astype(np.float64)
    # 21/11 : les 4 floats avant le point NE sont PAS un motif fixe ([1, 1, 0, 0] le plus souvent, mais aussi
    # [−1, −1, 0, 0], [0, −1, −1, 0], [1, −1, 0, 0]… selon la surface visée : escaliers, blocs construits) alors que
    # point et normale restent justes (enregistrement de 90 s : 99–100 % sur la visée). On ne les vérifie plus :
    # lecture valable = normale unitaire + point fini, dans le monde (coordonnées > 50 m).
    P, N = f[4:7], f[9:12]
    if (abs(np.linalg.norm(N) - 1) > 0.03 or not np.all(np.isfinite(P)) or np.abs(P).max() < 50
            or np.abs(P).max() > 1e5):
        return None
    return P, N, np.floor((P + N * 0.25) * 2).astype(int)


def lire_point(p, adr):
    """(point visé m, normale ou None si incohérente) — lecture la plus permissive (fantôme : ne jamais s'arrêter)"""
    b = p.lire(adr - 16, 48)
    if not b or len(b) < 48:
        return None
    f = np.frombuffer(b, dtype=np.float32).astype(np.float64)
    P, N = f[4:7], f[9:12]
    if not np.all(np.isfinite(P)) or not 50 < np.abs(P).max() < 1e5:
        return None
    return P, (N if np.all(np.isfinite(N)) and abs(np.linalg.norm(N) - 1) < 0.03 else None)


def choisir_curseur(p, adr_cam, cands, duree=90.0, arret=None, log=print):
    """la bonne structure = celle dont le point reste SUR LA VISÉE et bouge quand le joueur vise ailleurs ;
    échantillons toutes les 0,25 s jusqu'à un gagnant net (score ≥ 6 et ≥ 3 × le 2e) ou `duree` s"""
    score = {a: 0 for a in cands}
    avant = {}
    t_fin = time.time() + duree
    while time.time() < t_fin and score:
        if arret and arret():
            return None
        cam = mj.lire_camera(p, adr_cam)
        if cam is None:
            return None
        for a in list(score):
            r = lire_curseur(p, a)
            if r is None:
                del score[a]
                continue
            P = r[0]
            if not sur_la_visee(P[None, :], cam, 1.5, 60.0)[0]:
                score[a] -= 1
            elif a in avant and np.linalg.norm(P - avant[a]) > 0.3:
                score[a] += 1                              # a suivi un changement de visée
            avant[a] = P
        if score:
            s = sorted(score.items(), key=lambda kv: -kv[1])
            if s[0][1] >= 6 and (len(s) == 1 or s[0][1] >= 3 * max(s[1][1], 1)):
                log(f'  aperçu de construction trouvé : {hex(s[0][0])} (score {s[0][1]})')
                return s[0][0]
        time.sleep(0.25)
    return None


ECART_CAMERA = -0x909C0      # aperçu = caméra − 592 320 o (mesuré sur 2 lancements du jeu, 21/11)
# 04/12 (jeu 27093864, « le fantôme ne me suit pas ») : l'écart peut changer avec une mise à jour du jeu -> rangé dans le
# PROFIL du mod (section flameforgerGhostLayout.cursorFromCamera, mesurée par tools/mesurer_curseur.py jeu lancé) ;
# ECART_CAMERA = valeur par défaut (profils sans cette section)
_ecart = None


def ecart_camera():
    global _ecart
    if _ecart is None:
        _ecart = ECART_CAMERA
        try:
            import version_jeu
            v = ((version_jeu.profil_actif() or {}).get('flameforgerGhostLayout') or {}).get('cursorFromCamera')
            if isinstance(v, int) and abs(v) < 1 << 32:
                _ecart = v
        except Exception:
            pass
    return _ecart


def curseur(p, adr_cam, arret=None, log=print, complet=True):
    """adresse de l'aperçu de construction : écart fixe à la caméra (instantané), sinon gardée (même lancement),
    sinon retrouvée (forme + visée)"""
    if adr_cam is None:
        return None
    for _ in range(25 if complet else 3):        # la structure est parfois en cours d'écriture (~1 lecture sur 25)
        if (lire_curseur if complet else lire_point)(p, adr_cam + ecart_camera()) is not None:
            return adr_cam + ecart_camera()
        time.sleep(0.04 if complet else 0.002)    # (fantôme : ne pas figer l'affichage)
    if not complet:                             # (fantôme) pas de longue recherche : il réessaiera
        return None
    try:
        d = json.load(open(CURSEUR, encoding='utf-8'))
        if d.get('pid') == p.pid and lire_curseur(p, int(d['adr'], 16)) is not None:
            return int(d['adr'], 16)
    except (OSError, ValueError, KeyError):
        pass
    cam = mj.lire_camera(p, adr_cam)
    if cam is None:
        return None
    cands = trouver_curseur(p, cam, log)
    a = choisir_curseur(p, adr_cam, cands, arret=arret, log=log) if cands else None
    if a:
        os.makedirs(mj.DOSSIER, exist_ok=True)
        json.dump({'pid': p.pid, 'adr': hex(a)}, open(CURSEUR, 'w', encoding='utf-8'))
    return a


def lire_i32(p, adrs):
    v = p.lire_f32(adrs)                                  # 12 octets par adresse ; on réinterprète en int32
    return v.view(np.int32).astype(np.float64)


def valeurs(p, af, ai):
    Pf = p.lire_f32(af).astype(np.float64)
    Pi = (lire_i32(p, ai) + 0.5) / 2
    return Pf, Pi


def guide(log=mj.journal):
    pid = mj.trouver_pid()
    if not pid:
        log('Enshrouded n\'est pas lancé.')
        return
    p = mj.Processus(pid)
    try:
        adr_cam = mj.camera(p, log=log)
        if not adr_cam:
            log('caméra introuvable (es-tu dans ton monde ?)')
            return
        log(__doc__.split('Séance guidée')[1])
        dire('depart')
        time.sleep(20)
        dire('mesure')
        time.sleep(2.5)
        cam = mj.lire_camera(p, adr_cam)
        af, ai = chercher(p, cam, log)
        avant = valeurs(p, af, ai)
        for cycle in range(4):
            dire('vise')
            time.sleep(5)
            dire('stop')
            time.sleep(2)
            cam = mj.lire_camera(p, adr_cam)
            Pf, Pi = valeurs(p, af, ai)
            with np.errstate(invalid='ignore'):
                gf = (np.linalg.norm(Pf - avant[0], axis=1) > 0.4) & sur_la_visee(np.nan_to_num(Pf), cam)
                gi = (np.linalg.norm(Pi - avant[1], axis=1) > 0.4) & sur_la_visee(np.nan_to_num(Pi), cam, 2.5)
            af, ai = af[gf], ai[gi]
            avant = (Pf[gf], Pi[gi])
            log(f'  cycle {cycle + 1} : {len(af)} en m, {len(ai)} en voxels suivent la visée')
            if len(af) + len(ai) == 0:
                break
        res = {'pid': pid, 'camera': hex(adr_cam), 'date': time.strftime('%Y-%m-%d %H:%M:%S'),
               'metres': [{'adr': hex(int(a)), 'ecart_camera': int(a) - adr_cam, 'v': [float(x) for x in v]}
                          for a, v in zip(af[:50], avant[0][:50])],
               'voxels': [{'adr': hex(int(a)), 'ecart_camera': int(a) - adr_cam, 'v': [float(x) for x in v]}
                          for a, v in zip(ai[:50], avant[1][:50])]}
        os.makedirs(mj.DOSSIER, exist_ok=True)
        json.dump(res, open(RESULTAT, 'w', encoding='utf-8'), indent=1)
        log(f'résultat : {len(af)} en m, {len(ai)} en voxels -> {RESULTAT}')
        dire('fin' if len(af) + len(ai) else 'rien')
        time.sleep(3)
    finally:
        p.fermer()


if __name__ == '__main__':
    mj.priorite_basse()
    mj.console_sans_selection()
    if sys.argv[1:2] == ['guide']:
        guide()
    else:
        print(__doc__)
