"""UNE SEULE appli Flameforger à la fois (01/12/2026 : essai du zip, appli ouverte depuis l'Explorateur PUIS celle
lancée par le jeu -> 2 appli sur la même sauvegarde : mode plan dans l'une, bloc analysé « en copie » par l'autre).

<travail>/appli_pid.txt : « pid jeu » (jeu = n° du jeu pour l'appli lancée par le jeu, 0 sinon), rafraîchi toutes les
1,5 s par l'appli en marche (vivante = fichier de moins de 10 s ET processus présent).
<travail>/appli_demande.txt : demande à l'appli en marche : « montrer » ou « quitter ».

Au démarrage (demarrer) :
- une appli tourne déjà et on lance l'appli à la main -> elle est montrée, la nouvelle s'arrête ;
- une appli NORMALE tourne et le jeu lance la sienne (--en-jeu) -> l'ancienne se ferme, celle du jeu prend la main
  (c'est elle qui porte le menu en jeu F10) ;
- l'appli d'un jeu encore ouvert tourne et le jeu en relance une -> la nouvelle s'arrête.
Tests automatiques (COMPAGNON_INVISIBLE) : rien de tout ça.
"""
import os
import time

VIVANTE_S = 10.0


def _chemins(travail):
    return os.path.join(travail, 'appli_pid.txt'), os.path.join(travail, 'appli_demande.txt')


def processus_vivant(pid):
    if not pid:
        return False
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259                # STILL_ACTIVE
    except Exception:
        return False


def en_marche(travail):
    """(pid, n° du jeu) de l'appli en marche, ou None"""
    f, _ = _chemins(travail)
    try:
        if time.time() - os.path.getmtime(f) > VIVANTE_S:
            return None
        pid, jeu = (int(v) for v in open(f, encoding='utf-8').read().split()[:2])
    except (OSError, ValueError):
        return None
    if pid == os.getpid() or not processus_vivant(pid):
        return None
    return pid, jeu


def signaler(travail, jeu):
    """à appeler régulièrement par l'appli en marche"""
    f, _ = _chemins(travail)
    try:
        with open(f + '.tmp', 'w', encoding='utf-8') as g:
            g.write(f'{os.getpid()} {int(jeu or 0)}\n')
        os.replace(f + '.tmp', f)
    except OSError:
        pass


def demande(travail):
    """demande en attente pour l'appli en marche (lue puis effacée), ou None"""
    _, f = _chemins(travail)
    try:
        d = open(f, encoding='utf-8').read().strip()
        os.remove(f)
        return d or None
    except OSError:
        return None


def _demander(travail, quoi):
    _, f = _chemins(travail)
    try:
        with open(f, 'w', encoding='utf-8') as g:
            g.write(quoi + '\n')
    except OSError:
        pass


def demarrer(travail, jeu=None, log=print, attente_s=8.0):
    """Renvoie True si CETTE appli doit continuer, False si elle doit s'arrêter (une autre est montrée)."""
    if os.environ.get('COMPAGNON_INVISIBLE'):
        return True
    os.makedirs(travail, exist_ok=True)
    autre = en_marche(travail)
    if autre is None:
        demande(travail)                          # vieille demande orpheline : effacée
        signaler(travail, jeu)
        return True
    pid, jeu_autre = autre
    if not jeu or (jeu_autre and processus_vivant(jeu_autre)):
        _demander(travail, 'montrer')
        log(f'Flameforger est déjà ouvert (n° {pid}) : fenêtre montrée, ce 2e lancement s\'arrête.')
        return False
    _demander(travail, 'quitter')                 # appli normale (ou d'un jeu fermé) : celle du jeu prend la main
    t0 = time.time()
    while time.time() - t0 < attente_s and processus_vivant(pid):
        time.sleep(0.2)
    log(f'appli déjà ouverte (n° {pid}) ' + ('fermée' if not processus_vivant(pid) else 'TOUJOURS ouverte')
        + ' : l\'appli du jeu prend la main.')
    signaler(travail, jeu)
    return True
