"""Outils partagés du menu en jeu (20/12 : l'ancien menu F7 est retiré, remplacé par le menu F10 de en_jeu.py) :
touches (VK, decoder, touche_bas), fenêtre du jeu, premier plan, bulle, visée. Réglages des touches : compagnon/menu_jeu.json."""
import ctypes
import os
import sys
import time
import tkinter as tk
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGLAGES = os.path.join(RACINE, 'compagnon', 'menu_jeu.json')
INVISIBLE = bool(os.environ.get('COMPAGNON_INVISIBLE'))
VK = {f'F{i}': 0x6F + i for i in range(1, 13)}
# 22/11 : autres touches possibles pour les raccourcis (roue crantée de l'appli en jeu) ; noms en MAJUSCULES
VK.update({'INSER': 0x2D, 'SUPPR': 0x2E, 'ORIGINE': 0x24, 'FIN': 0x23, 'PAUSE': 0x13, 'PAVÉ *': 0x6A,
           'PAVÉ +': 0x6B, 'PAVÉ -': 0x6D, 'PAVÉ /': 0x6F, **{f'PAVÉ {i}': 0x60 + i for i in range(10)}})
# 17/12 : Page préc. / Page suiv. (vue de dessus : plus haute / plus basse)
VK.update({'PAGE PRÉC.': 0x21, 'PAGE SUIV.': 0x22})
# 20/12 (demande : « tous les raccourcis réglables ») : flèches (déplacement du fantôme)
VK.update({'FLÈCHE GAUCHE': 0x25, 'FLÈCHE HAUT': 0x26, 'FLÈCHE DROITE': 0x27, 'FLÈCHE BAS': 0x28})
# 22/11 : lettres et chiffres, SEULEMENT avec Maj ou Ctrl (roue crantée) : « MAJ+A », « CTRL+5 », « CTRL+MAJ+E »
LETTRES = {**{chr(c): c for c in range(0x41, 0x5B)}, **{str(i): 0x30 + i for i in range(10)}}
MODS = {'CTRL': 0x11, 'MAJ': 0x10, 'TAB': 0x09}   # 24/11 : Tab + touche (Maj / Ctrl laissent passer la touche au jeu)


def decoder(nom):
    """« CTRL+MAJ+E » -> (code de la touche, [codes des modificateurs]) ; (None, []) si inconnu ; lettre seule refusée"""
    s, mods = str(nom or '').upper().strip(), []
    for m in ('CTRL+', 'MAJ+', 'TAB+'):
        if s.startswith(m) and len(s) > len(m):
            mods.append(MODS[m[:-1]])
            s = s[len(m):]
    if s in VK:
        return VK[s], mods
    if s in LETTRES and mods:
        return LETTRES[s], mods
    return None, []


def touche_bas(nom):
    """vrai si la touche (avec ses modificateurs) est enfoncée"""
    import bloque_touches                     # 24/11 : touche peut-être avalée par le crochet (jeu sans la touche)
    vk, mods = decoder(nom)
    return bool(vk and bloque_touches.bas(vk) and all(u32.GetAsyncKeyState(m) & 0x8000 for m in mods))
BG, CARTE, TEXTE, BLEU = '#1b1f26', '#252b34', '#e8e8e8', '#3d7bd9'
u32 = ctypes.windll.user32


def fenetre_jeu(pid):
    """(handle, rectangle) de la plus grande fenêtre visible du jeu, ou (None, None)"""
    best = []
    ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _l):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            best.append(((r.right - r.left) * (r.bottom - r.top), h, (r.left, r.top, r.right, r.bottom)))
        return True
    u32.EnumWindows(ENUM(cb), 0)
    if not best:
        return None, None
    _, h, r = max(best)
    return h, r


def jeu_vivant(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wintypes.DWORD()
    ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return bool(ok) and code.value == 259                            # STILL_ACTIVE


def python_vivant(pid):
    """29/11 : n° lu dans un fichier *_pid.txt = une de NOS fenêtres (python*.exe) encore vivante ? Windows réutilise
    les n° : celui d'un fantôme du 25/11 était devenu Greenshot -> l'appli croyait le fantôme lancé et ne le
    lançait plus (demande : « je ne voyais pas le marché en fantôme »)"""
    if not pid or not jeu_vivant(pid):
        return False
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if not ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return True                                              # nom illisible : on garde l'ancien comportement
        return os.path.basename(buf.value).lower().startswith('python')
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def jeu_ou_moi_devant(pid_jeu):
    """29/11 : la fenêtre active est-elle le jeu ou une de nos fenêtres (ce processus) ? Sinon les bulles se cachent
    (demande : « ces indications apparaissent même quand j'ai mis une autre fenêtre devant mon jeu »)"""
    fg = u32.GetForegroundWindow()
    if not fg:
        return False
    p = wintypes.DWORD()
    u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
    return p.value in (pid_jeu, os.getpid()) if pid_jeu else p.value == os.getpid()


def bulle_suivre(root, bulle, pid_jeu, duree):
    """montre la bulle `duree` ms, seulement quand le jeu (ou nous) est devant ; cachée sinon, revient si le jeu
    repasse devant avant la fin"""
    jeton = getattr(bulle, '_jeton', 0) + 1
    bulle._jeton = jeton
    import time as _t
    fin = _t.time() + duree / 1000

    def tour():
        if getattr(bulle, '_jeton', 0) != jeton:
            return                                   # une bulle plus récente a pris le relais
        try:
            if _t.time() >= fin:
                bulle.withdraw()
                return
            if jeu_ou_moi_devant(pid_jeu):
                if bulle.state() == 'withdrawn':
                    bulle.deiconify()
                    bulle.lift()
            elif bulle.state() != 'withdrawn':
                bulle.withdraw()
        except tk.TclError:
            return
        root.after(200, tour)
    tour()


def prendre_premier_plan(root):
    """passe VRAIMENT le menu au premier plan (Windows refuse souvent à un programme en arrière-plan) : on
    s'accroche un instant au fil de la fenêtre active (le jeu) ; le jeu perd alors le focus, lâche la souris et
    arrête de tourner la caméra."""
    root.update_idletasks()
    h = u32.GetParent(root.winfo_id()) or root.winfo_id()
    k32 = ctypes.windll.kernel32
    fg = u32.GetForegroundWindow()
    t_fg = u32.GetWindowThreadProcessId(fg, None)
    t_moi = k32.GetCurrentThreadId()
    if t_fg and t_fg != t_moi:
        u32.AttachThreadInput(t_moi, t_fg, True)
    try:
        u32.BringWindowToTop(h)
        u32.SetForegroundWindow(h)
        u32.SetFocus(h)
    finally:
        if t_fg and t_fg != t_moi:
            u32.AttachThreadInput(t_moi, t_fg, False)
    root.focus_force()
    u32.ClipCursor(None)          # la souris peut sortir de la zone où le jeu l'enfermait


def resume(r):
    """« OK 8 morceaux écrits, 17 / 17 objet(s) posé(s) en 2000 ms » -> texte court pour la bulle"""
    if r.startswith('OK'):
        return '✔ ' + r[3:].rsplit(' en ', 1)[0]
    return '✘ ' + r.replace('ERREUR ', '')


def visee_immediate(pid):
    """voxel visé MAINTENANT (aperçu de construction, lecture mémoire seule)"""
    import memoire_jeu as mj
    import memoire_curseur as mc
    p = mj.Processus(pid)
    try:
        cam = mj.camera(p, lambda *a: None)
        adr = mc.curseur(p, cam, log=lambda *a: None) if cam else None
        for _ in range(10):
            r = mc.lire_curseur(p, adr) if adr else None
            if r is not None:
                return tuple(int(c) for c in r[2])
            time.sleep(0.03)
    finally:
        p.fermer()
    raise SystemExit('Visée introuvable : marteau en main, vise un endroit (aperçu de construction visible).')


def curseur_sur_visee(P, cam, tol=0.5):
    """02/12 : le point du curseur de construction est-il sur la visée de la caméra (devant elle, à moins de `tol` m
    du rayon) ? Caméra illisible : on ne peut pas dire -> vrai (ancien comportement)"""
    import numpy as np
    if cam is None or P is None:
        return True
    C, F = np.asarray(cam['pos'], dtype=float), np.asarray(cam['regard'], dtype=float)
    d = np.asarray(P, dtype=float) - C
    t = float(d @ F)
    return t > 0 and float(np.linalg.norm(d - t * F)) < tol


def visee_bloc(pid):
    """25/11 : bloc VISÉ maintenant (celui qu'on touche, pas la case où le jeu poserait le suivant) : coins d'une zone"""
    import numpy as np
    import memoire_jeu as mj
    import memoire_curseur as mc
    p = mj.Processus(pid)
    try:
        cam = mj.camera(p, lambda *a: None)
        adr = mc.curseur(p, cam, log=lambda *a: None) if cam else None
        for _ in range(10):
            r = mc.lire_curseur(p, adr) if adr else None
            # 02/12 (demande : « ça prend derrière les blocs devant moi », sans le marteau en main) : sans outil de
            # construction le jeu ne met plus son curseur à jour -> vieux point. Gardé seulement s'il est SUR la
            # visée de la caméra (même règle que le fantôme, fantome.visee_sure)
            if r is not None and not curseur_sur_visee(r[0], mj.lire_camera(p, cam)):
                r = None
            if r is not None:
                return tuple(int(c) for c in np.floor((r[0] - r[1] * 0.25) * 2))
            time.sleep(0.03)
    finally:
        p.fermer()
    raise SystemExit('Visée introuvable : marteau en main, vise un bloc (aperçu de construction visible).')
