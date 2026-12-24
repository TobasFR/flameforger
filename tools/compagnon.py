"""Flameforger (ex-« compagnon ») : copier-coller pour Enshrouded (fenêtre à laisser ouverte à côté du jeu).

Utilisation (tout est expliqué dans la fenêtre) :
  1. Point de départ : clique « Je pose mes blocs maintenant » juste avant de poser les repères
     (sinon le compagnon compare automatiquement avec les sauvegardes précédentes).
  2. En jeu, dans une base : 2 blocs « cadre » du MÊME matériau aux coins opposés de la construction
     (un en bas, un en haut à l'opposé) + 1 bloc « destination » d'un AUTRE matériau.
  3. Attends une sauvegarde du jeu : la fenêtre montre les blocs trouvés et prépare la copie
     (voxels + objets + pièces de construction), avec la rotation choisie (sens horaire vu du dessus).
  4. Quitte le jeu (ou reviens au menu principal), clique « Appliquer la copie », relance le monde.

Le compagnon garde dans compagnon/ : historique/ (chaque sauvegarde du jeu vue), avant_copie/ (le monde
avant chaque copie appliquée). Il n'écrit dans le dossier du jeu QUE sur clic « Appliquer » / « Annuler »,
et seulement quand le jeu n'est pas en partie.

Monde : choisi par son nom dans la liste « Monde » en haut de la fenêtre (gardé dans compagnon/monde.json).
Options : --dossier <dossier des sauvegardes> --monde world0 --journal <enshrouded.log> --travail <dossier>
"""
import calc_3d
import argparse
import collections
import datetime
import hashlib
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import copier  # noqa: E402
import plans  # noqa: E402
import vue3d  # noqa: E402

import moteur  # noqa: E402
from moteur import *  # noqa: E402,F401,F403  (Engine, DEF_DIR, mondes, md5, now… : moteur.py)
from moteur import _TOOLS, _CODE_MTIMES  # noqa: E402,F401


def surveiller_blocage(root, seuil=5.0):
    """détecteur de blocage : si la fenêtre ne répond plus depuis `seuil` s, écrit la pile de TOUS les fils
    (où le code est coincé) dans compagnon/blocage.txt (une fois par blocage)"""
    import time
    import traceback
    etat = {'t': time.time(), 'ecrit': False}

    def battement():
        etat['t'] = time.time()
        etat['ecrit'] = False
        root.after(500, battement)

    def veille():
        main_id = threading.main_thread().ident
        while True:
            time.sleep(1.0)
            bloque = time.time() - etat['t']
            if bloque > seuil and not etat['ecrit']:
                etat['ecrit'] = True
                lignes = [f'{now()} — fenêtre bloquée depuis {bloque:.0f} s\n']
                for tid, fr in sys._current_frames().items():
                    lignes.append(f'\n=== fil {"PRINCIPAL (fenêtre)" if tid == main_id else tid} ===\n')
                    lignes += traceback.format_stack(fr)
                try:
                    with open(os.path.join(DEF_WORK, 'blocage.txt'), 'a', encoding='utf-8') as f:
                        f.writelines(lignes)
                except OSError:
                    pass
    root.after(500, battement)
    threading.Thread(target=veille, daemon=True).start()


A_FERMER = []          # fonctions appelées juste avant os._exit (ex. fermer la vue 3D intégrée, Edge)


def fermer_annexes():
    for f in A_FERMER:
        try:
            f()
        except Exception:
            pass


def relancer(monde):
    """enregistre le monde choisi et relance l'appli dessus (même arguments, --monde remplacé)"""
    import json as _json
    _json.dump({'monde': monde}, open(CHOIX_MONDE, 'w', encoding='utf-8'))
    args, skip = [], False
    for a in sys.argv[1:]:
        if skip:
            skip = False
            continue
        if a == '--monde':
            skip = True
            continue
        args.append(a)
    subprocess.Popen([sys.executable, os.path.abspath(sys.argv[0])] + args + ['--monde', monde])
    fermer_annexes()
    os._exit(0)


def notify(title, msg, root=None, ok=True):
    """Son + bulle de notification Windows (sans module externe) + clignotement de la fenêtre."""
    if os.environ.get('COMPAGNON_INVISIBLE'):      # tests automatiques : jamais de son ni de bulle
        return
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK if ok else winsound.MB_ICONHAND)
    except Exception:
        pass
    try:
        t = title.replace("'", "''")
        m = msg.replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
              "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
              f"$n.BalloonTipTitle = 'Copier-coller : {t}'; $n.BalloonTipText = '{m}'; $n.Visible = $true; "
              "$n.ShowBalloonTip(8000); Start-Sleep -Seconds 9; $n.Dispose()")
        subprocess.Popen(['powershell', '-NoProfile', '-WindowStyle', 'Hidden', '-Command', ps],
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception:
        pass
    try:
        if root is not None:
            import ctypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [('cbSize', ctypes.c_uint), ('hwnd', ctypes.c_void_p), ('dwFlags', ctypes.c_uint),
                            ('uCount', ctypes.c_uint), ('dwTimeout', ctypes.c_uint)]
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 3 | 12, 5, 0)   # légende + barre des tâches
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
    except Exception:
        pass


# ================================================================ interface
# thème sombre (doux pour les yeux)
BG = '#1b1e24'        # fond
CARD = '#252a33'      # cartes
EDGE = '#343b47'      # bordures
INK = '#e6e3dc'       # texte
MUTED = '#9aa1ad'     # texte secondaire
ACCENT = '#3d6f91'    # bleu (boutons, numéros)
OK = '#5cb85c'        # vert (texte)
OKBTN = '#2f7d3a'     # vert (bouton)
WARN = '#e0a03a'      # orange
BAD = '#e05a5a'
FIELD = '#2e3440'     # champs / boutons secondaires
OFF = '#3a404b'       # bouton désactivé
FONT = 'Segoe UI'
ANCRE_VUE = '🎯 Bloc choisi dans la vue 3D'      # « Bloc destination = » : bloc du plan cliqué (plans.accroche_de)


def ancre_json(a):
    """engine.ancre -> valeur pour fantome.json : [avant, droite], {'bloc': [x, y, z]} ou None"""
    if isinstance(a, dict):
        return {'bloc': [int(c) for c in a['bloc']]}
    return list(a) if a else None


calc_scene, calc_page = calc_3d.Ouvrier(), calc_3d.Ouvrier()    # 22/12 : calculs 3D hors de la fenêtre


def gui(engine):
    import tkinter as tk
    from tkinter import scrolledtext, messagebox, ttk, simpledialog

    q = queue.Queue()
    engine.log = lambda m: q.put(('log', m))
    busy = {'v': False}
    import langue                  # 26/11 : interface traduite à l'affichage (tools/langue.py)
    langue.installer()
    root = tk.Tk()
    import icone_appli                          # 01/12 : icône FLAMME (fenêtres + barre des tâches)
    icone_appli.appliquer(root)
    if True:                       # 22/11 : « façon Enshrouded » (couleurs traduites à la volée) ; 25/11 : appli aussi
        import theme_enshrouded
        if theme_enshrouded.actif():
            theme_enshrouded.styler_ttk(root)
    import journal_erreurs                      # 21/11 : erreurs gardées dans <travail>/erreurs.log
    journal_erreurs.installer(engine.work, root)
    root.title('Flameforger — copier-coller de constructions')
    sh = root.winfo_screenheight()
    root.geometry(f'840x{min(1000, sh - 90)}+40+20')
    root.minsize(700, 640)
    root.configure(bg=BG)
    if os.environ.get('COMPAGNON_INVISIBLE'):   # tests automatiques : fenêtre jamais affichée
        root.withdraw()
    # 25/11 (le joueur, menu F10 : « la barre en haut pour fermer / réduire, je veux pas ça, je veux que ce soit bien
    # un mod intégré au jeu ») : MENU EN JEU sans cadre Windows (overrideredirect : Tk garde la main sur le style,
    # la fenêtre reste activable -> clavier OK une fois passée au 1er plan par en_jeu.EnJeu.montrer /
    # menu_jeu.prendre_premier_plan) ; à la place, bandeau du thème (poignée pour déplacer, ✕ = rendre le jeu) et
    # coin ◢ pour la taille (plus bas). L'appli normale (Flameforger.bat) garde son cadre Windows : fenêtre de bureau
    # (barre des tâches, Alt + Tab, agrandir).
    sans_cadre = bool(EN_JEU['pid'])
    if sans_cadre:
        root.overrideredirect(True)
    root._sans_cadre = sans_cadre                # tests invisibles
    def dark_title(win):
        """barre de titre Windows sombre (Windows 10 20H1+ / 11)"""
        try:
            import ctypes
            win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            val = ctypes.c_int(1)
            for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (nouvelle puis ancienne valeur)
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val),
                                                              ctypes.sizeof(val)) == 0:
                    break
        except Exception:
            pass
    dark_title(root)
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except tk.TclError:
        pass
    style.configure('TCombobox', fieldbackground=FIELD, background=FIELD, foreground=INK, arrowcolor=INK,
                    bordercolor=EDGE, lightcolor=FIELD, darkcolor=FIELD)
    style.map('TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', INK)],
              selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', INK)],
              background=[('active', EDGE)])
    root.option_add('*TCombobox*Listbox.background', FIELD)
    root.option_add('*TCombobox*Listbox.foreground', INK)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
    root.option_add('*TCombobox*Listbox.selectForeground', 'white')
    style.configure('Dark.Vertical.TScrollbar', background='#3a4250', troughcolor=FIELD, bordercolor=FIELD,
                    arrowcolor=MUTED, lightcolor='#3a4250', darkcolor='#3a4250', gripcount=0)
    style.map('Dark.Vertical.TScrollbar', background=[('active', '#4a5466')])

    def barre_fine(parent, vue, fond=BG, largeur=8):
        """25/11 (demande : « je vois encore la barre de défilement Windows ») : barre fine dessinée dans le thème
        (comme la liste de fabrication en jeu) : clic = va là, glisser = suit la souris ; la molette ne change pas.
        `vue` = Canvas ou Text (yview / yview_moveto) ; renvoie le Canvas de la barre (méthode .set comme une
        Scrollbar)"""
        b = tk.Canvas(parent, bg=fond, width=largeur, highlightthickness=0, bd=0, cursor='hand2')
        st = {'a': 0.0, 'z': 1.0, 'prise': None, 'survol': False}

        def dessiner():
            b.delete('all')
            h = b.winfo_height()
            a, z = st['a'], st['z']
            if z - a < 0.999 and h > 4:
                y0 = round(a * h)
                b.create_rectangle(1, y0, largeur - 1, max(y0 + 16, round(z * h)), outline='',
                                   fill=MUTED if (st['survol'] or st['prise'] is not None) else '#4a5262')

        def regler(a, z):
            st['a'], st['z'] = float(a), float(z)
            dessiner()

        def presse(e):
            h = max(1, b.winfo_height())
            a, z = st['a'], st['z']
            if a * h <= e.y <= z * h:                   # sur le curseur : on le tient là où on l'a pris
                st['prise'] = e.y / h - a
            else:                                       # à côté : le curseur vient sous la souris
                st['prise'] = (z - a) / 2
                vue.yview_moveto(max(0.0, e.y / h - st['prise']))
            dessiner()

        def glisse(e):
            if st['prise'] is not None:
                vue.yview_moveto(max(0.0, e.y / max(1, b.winfo_height()) - st['prise']))

        def lache(_e):
            st['prise'] = None
            dessiner()
        b.set = regler
        vue.configure(yscrollcommand=regler)
        b.bind('<Configure>', lambda e: dessiner())
        b.bind('<ButtonPress-1>', presse)
        b.bind('<B1-Motion>', glisse)
        b.bind('<ButtonRelease-1>', lache)
        b.bind('<Enter>', lambda e: (st.update(survol=True), dessiner()))
        b.bind('<Leave>', lambda e: (st.update(survol=False), dessiner()))
        return b
    root._barre_fine = barre_fine                 # tests invisibles

    outer_canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
    vbar = barre_fine(root, outer_canvas)
    vbar.pack(side='right', fill='y', padx=(2, 2))
    outer_canvas.pack(side='left', fill='both', expand=True)
    main = tk.Frame(outer_canvas, bg=BG)
    main_id = outer_canvas.create_window((0, 0), window=main, anchor='nw')
    main.bind('<Configure>', lambda e: outer_canvas.configure(scrollregion=outer_canvas.bbox('all')))
    outer_canvas.bind('<Configure>', lambda e: outer_canvas.itemconfigure(main_id, width=e.width))
    wheel_target = {'w': None}          # liste survolée (qui défile elle-même) ; sinon toute la fenêtre
    root._wheel_target = wheel_target   # tests invisibles

    def on_wheel(e):
        try:                                   # molette dans une autre fenêtre (Ressources, Coffres…) : pas ici
            if e.widget.winfo_toplevel() is not root:
                return
        except Exception:                      # widget détruit / liste déroulante : ignorer
            return
        w = wheel_target['w']
        if w is not None and hasattr(w, 'on_wheel'):        # vue 3D survolée : zoom
            w.on_wheel(e)
        elif w is not None and w.can_scroll():
            w.cv.yview_scroll(int(-e.delta / 120), 'units')
        else:
            outer_canvas.yview_scroll(int(-e.delta / 120), 'units')
    root.bind_all('<MouseWheel>', on_wheel)

    def label(parent, text='', size=10, bold=False, fg=INK, bg=CARD, **kw):
        return tk.Label(parent, text=text, font=(FONT, size, 'bold' if bold else 'normal'), fg=fg, bg=bg,
                        justify='left', anchor='w', **kw)

    def button(parent, text, cmd, color=ACCENT, size=10, **kw):
        b = tk.Button(parent, text=text, command=cmd, font=(FONT, size, 'bold'), fg='white', bg=color,
                      activebackground=color, activeforeground='white', relief='flat', bd=0,
                      padx=14, pady=6, cursor='hand2', disabledforeground='#7d8490', **kw)

        def light(c, k=0.18):                     # couleur éclaircie (survol)
            try:
                r_, g_, b_ = (int(c[i:i + 2], 16) for i in (1, 3, 5))
            except (ValueError, TypeError):
                return c
            return '#%02x%02x%02x' % tuple(int(v + (255 - v) * k) for v in (r_, g_, b_))

        def on(_e):
            if str(b['state']) != 'disabled':
                b._base = b.cget('bg')
                b.config(bg=light(b._base))

        def off(_e):
            if getattr(b, '_base', None) and str(b['state']) != 'disabled':
                b.config(bg=b._base)
            b._base = None
        b.bind('<Enter>', on, add='+')
        b.bind('<Leave>', off, add='+')
        return b

    # ---------------------------------------------------------- infobulles (souris immobile 2 s sur un bouton)
    TIPS = {
        # 17/12 : pinceau de terrain (tools/pinceau_terrain.py), case des Paramètres + cadre de la page Copier
        'Pinceau de terrain': "Modifie le terrain là où l'on vise, en mode construction : Monter, Creuser, Aplanir, "
                              "Lisser, Peindre (change la matière sans changer la forme) et Pipette (lit la matière "
                              "visée). Mode allumé : ses propres raccourcis appliquent l'outil et défont le dernier "
                              "coup, les matières s'affichent en bas de l'écran du jeu. Créatif : gratuit. Pinceau "
                              "(coffres) : la matière est prise dans les coffres de la base et celle qui est enlevée y "
                              "est rendue. Les constructions ne sont jamais touchées.",
        # 17/12 (demande : vue au-dessus « comme un city builder ») : bouton de la page Copier, case des Paramètres
        'Vue de dessus': "Marteau en main, « Vue plus haute » et « Vue plus basse » font monter et descendre la caméra au-dessus de la base (15 à 80 m ; le cran le plus bas rend la vue normale). La hauteur ne se voit qu'en mode construction, et la caméra peut regarder presque droit vers le bas. Touches modifiables dans les raccourcis. Réglé seulement dans la mémoire du jeu en marche : rien n'est écrit sur le disque, et tout revient d'origine au bouton, à la fermeture de l'appli ou du jeu.",
        '📡  Copier en direct': "Au moment où « Coller » pose la copie du cadre, le mod Flameforger relit la zone DANS LE JEU "
                               "(blocs et objets tels qu'ils sont maintenant) au lieu de la dernière sauvegarde : ce "
                               "que tu viens de construire est copié tout de suite. Le cadre (2 blocs) doit quand "
                               "même avoir été vu dans une sauvegarde. Sans réponse du mod : copie de la sauvegarde. "
                               "Les pièces de toit sont relues aussi.",
        'Voir la copie en fantôme': "Dès que les 2 blocs cadre sont trouvés, la copie s'affiche en transparence "
                                       "par-dessus le jeu et suit le bloc que tu vises (Maj + flèches : bloc "
                                       "d'accroche). En jeu, « Coller » la pose en direct (en mode Déplacer : "
                                       "colle ET retire l'original ; les coffres restent à leur place), « Annuler » "
                                       "l'abandonne.",
        '📍  Je pose mes blocs maintenant': "Prend la dernière sauvegarde du jeu comme point de départ : seuls les "
                                            "blocs posés APRÈS ce clic seront cherchés.",
        '🧹  Oublier les blocs': "Oublie les blocs repères déjà trouvés (et le décalage) : la dernière sauvegarde "
                                "devient le point de départ.",
        'Automatique': "Compare avec les sauvegardes précédentes, sans point de départ fixe.",
        '0°': "Pas de rotation.", '90°': "Tourne la copie d'un quart de tour (sens horaire, vu du dessus).",
        '180°': "Tourne la copie d'un demi-tour.", '270°': "Tourne la copie de trois quarts de tour (sens horaire).",
        'Copier (dupliquer)': "L'original reste en place : on obtient une 2e construction identique.",
        'Déplacer (couper-coller)': "L'original est retiré (blocs construits, meubles, coffres avec leur contenu, "
                                    "pièces) ; le terrain naturel reste.",
        'Coller sans le vide': "Ne pose que les blocs pleins : l'air du cadre ne creuse pas et n'efface rien à la "
                               "destination.",
        'Vider la zone': "Avant de coller, supprime les meubles, objets, coffres et pièces déjà présents dans la boîte "
                         "de destination (pas les PNJ). Pratique pour recoller une nouvelle version au même endroit. "
                         "Les coffres pleins sont signalés et une confirmation est demandée.",
        'Me prévenir': "Son + notification Windows quand une copie est prête ou impossible.",
        'Copier aussi les meubles': "Décoché : seuls les blocs (voxels) sont copiés, sans meubles ni pièces.",
        '⟲': "Tourner la vue 3D d'un quart de tour (sens inverse des aiguilles d'une montre).",
        '⟳': "Tourner la vue 3D d'un quart de tour (sens des aiguilles d'une montre).",
        '⌂': "Recentrer la vue 3D (annule le zoom et le déplacement).",
        '＋': "Zoomer la vue 3D (ou molette, souris sur la vue).",
        '－': "Dézoomer la vue 3D (ou molette, souris sur la vue).",
        '🌐  Vue interactive (navigateur)': "Ouvre la vue 3D dans le navigateur. Avec une copie prête : la vue RELIÉE "
                                            "(panneau « 📐 Placement » en haut à droite pour changer la place).",
        '◀ Gauche': "Décale le bâtiment de 50 cm vers ta gauche quand tu es devant sa façade (Maj + clic : 1 m).",
        'Droite ▶': "Décale le bâtiment de 50 cm vers ta droite quand tu es devant sa façade (Maj + clic : 1 m).",
        '▲ Arrière': "Recule le bâtiment de 50 cm (vers le fond, à l'opposé de la façade) (Maj + clic : 1 m).",
        '▼ Avant': "Avance le bâtiment de 50 cm du côté de sa façade (Maj + clic : 1 m). Pour une copie, la "
                   "façade = le côté qui était au nord de l'original.",
        '⤒ Monter': "Monte la destination de 50 cm (Maj + clic : 1 m).",
        '⤓ Descendre': "Descend la destination de 50 cm (Maj + clic : 1 m).",
        '✔ Valider la position': "La copie a été déplacée sur l'aperçu (copie figée, sans calcul). Valider refait "
                                  "le vrai calcul à cette position (constructions écrasées, zone) ; « Coller » "
                                  "redevient possible ensuite.",
        '⟲ Au bloc posé': "Annule l'ajustement : la copie retombe sur le bloc destination posé en jeu.",
        'Montrer les alentours': "Affiche aussi 10 m autour de la copie dans la vue 3D, en couleurs atténuées.",
        'Rendu réaliste': "Vue 3D avec les vrais modèles des objets et les vraies textures des blocs (formes "
                          "lissées). L'image en cubes s'affiche d'abord, le rendu réaliste la remplace après "
                          "quelques secondes. Décocher pour revenir aux cubes colorés (plus rapide).",
        '✔  Appliquer la copie': "Écrit la copie dans le monde (jeu fermé ou au menu). Le monde d'avant est gardé "
                                "dans « Mondes sauvegardés ».",
        '↺  Annuler la dernière copie': "Remet le monde tel qu'il était avant la dernière copie appliquée.",
        'Dossier de Flameforger': "Ouvre le dossier de travail de l'appli (historique, plans, mondes gardés).",
        '💾  Enregistrer le cadre comme plan': "Enregistre la construction entre les 2 blocs cadre dans un fichier "
                                              ".ecplan, pour la recoller plus tard ou la partager.",
        '🚀  Vue 3D fluide (dans l\'appli)': "Affiche ICI la vue 3D dessinée par la carte graphique (fluide), dès "
                                              "qu'une copie est prête : rotation, bloc destination, ◀ ▶ ▲ ▼, ✋ glisser la "
                                              "copie et « ✔ Valider » directement dedans. Utilise Microsoft Edge (déjà "
                                              "dans Windows), en local (127.0.0.1) : rien ne sort du PC. Choix gardé.",
        '🖥  Vue 3D simple': "Revient à la vue 3D simple de l'appli (dessinée sans la carte graphique, moins fluide). "
                            "Choix gardé.",
        '📍  Même endroit / blocs récents…': "Où coller le plan choisi SANS retourner en jeu : 1re ligne (en vert) = "
                                            "le même endroit que sa dernière copie (même rotation) ; ensuite les "
                                            "blocs destination déjà posés, datés.",
        '🕘  Blocs récents…': "Choisis un bloc destination déjà posé (liste datée, le plus récent en haut) : le "
                             "plan choisi y est collé sans retourner en jeu. Le point posé suit « Bloc destination = ».",
        '📋  Coller ce plan': "Passe en mode plan : pose ensuite 1 seul bloc destination en jeu et attends une "
                             "sauvegarde.",
        "Suivre l'aperçu de construction (le plan suit le bloc que tu vises)":
            "Option : en jeu, le fantôme suit EN DIRECT l'aperçu du mode construction (le bloc que le jeu va poser), "
            "au même ancrage que l'appli ; pose le bloc là où tu veux le plan. « Figer » en jeu : figer / reprendre. La 1re "
            "fois après le lancement du jeu, ~1 min de recherche (vise le sol en mode construction). Lecture seule.",
        'Objets': "Affiche aussi les OBJETS du plan (lits, établis, lanternes, plantes…) avec leurs vrais modèles dans "
                   "le fantôme texturé. Décoche pour ne voir que les blocs.",
        '👻  Placer en jeu (fantôme)': "Passe en « coller ce plan » et affiche la copie EN TRANSPARENCE PAR-DESSUS LE "
                                       "JEU (jeu en fenêtré) : pose 1 bloc destination en jeu, le plan apparaît "
                                       "dessus, exactement là où « Coller » le posera ; pose un autre bloc pour le "
                                       "déplacer. « Masquer » : le cacher. Lit la caméra du jeu en mémoire (lecture seule).",
        '📍  Recoller au même endroit': "Recolle le plan choisi là où il a été collé la dernière fois "
                                                 "(même rotation), sans poser de bloc.",
        'Copie normale': "Quitte le mode plan : retour à la copie avec 2 blocs cadre + 1 bloc destination.",
        '⚙': "Paramètres : TOUS les réglages de l'appli, rangés par thème (Copier-coller : meubles, vider la zone, "
             "sans le vide, 📦 retrait des ressources au collage ; Fantôme en jeu : "
             "copie en fantôme, suivre l'aperçu, objets, opacité ; Vue 3D : alentours, rendu réaliste ; Affichage : "
             "notifications, couleurs façon Enshrouded). Bouton « ⌨ Raccourcis clavier… » : "
             "changer les raccourcis en jeu (menu, coller, annuler, masquer, tourner, ajustement à zéro, figer, "
             "prendre un coffre / le poser ailleurs : « Prendre coffre / atelier » devant un coffre, puis « Poser coffre / atelier » là où on vise ; il garde "
             "son contenu ; pareil pour un atelier à stock : forge, fonderie, four, séchoir… ; zone sans bloc : « Zone » sur un coin, le cadre jaune suit la visée, « Zone » sur le coin "
             "opposé = zone lue en direct dans le jeu, puis « Coller » la pose, « Tourner » la tourne, « Annuler » l'abandonne). Les mêmes dans l'appli et dans le menu en jeu. Deux actions ne peuvent pas avoir la même "
             "touche. Case « Le jeu ne reçoit pas les touches… » (décochée) : la touche d'un raccourci "
             "n'arrive plus au jeu (« Prendre coffre / atelier » ne fait plus que prendre le coffre). Enregistré dans "
             "compagnon/menu_jeu.json.",
        '🙈  Masquer le plan': "En jeu : cache le fantôme du plan choisi SANS l'abandonner (sélection, rotation et "
                              "ajustements gardés). Recliquer (ou « Masquer » en jeu) le réaffiche. Masqué, « Coller » ne colle pas.",
        "🧹  Vider l'appli": "En jeu : revient à l'état d'un lancement neuf : plus de plan choisi, rotation 0°, "
                            "« Bloc destination » et décalages remis par défaut, fantôme vide.",
        '📥  Importer…': "Ajoute un plan .ecplan (d'un ami…) ou convertit un modèle MagicaVoxel .vox en plan.",
        '🤖  Construire avec une IA…': "Fais créer une construction par une IA (ChatGPT, Gemini, Claude…) d'après "
                                      "une photo ou une description : 1) crée le guide (à ton niveau) et joins-le à "
                                      "l'IA avec ta demande ; 2) colle sa réponse ici -> le plan arrive dans la "
                                      "liste. Avec Claude Code / Claude Desktop ouvert sur ce dossier, demande "
                                      "simplement : le skill « construire-enshrouded » s'en charge.",
        '🎨  Palettes MagicaVoxel': "Écrit les palettes MagicaVoxel : couleur = matériau ou objet du jeu, avec leur "
                                   "légende.",
        '🧱  Matériaux…': "Change les matériaux du plan choisi ; le résultat est enregistré comme NOUVEAU plan.",
        '🪵  Ressources…': "Liste les ressources à réunir pour construire le plan choisi (recettes du jeu) : ingrédients, blocs, objets et leur atelier. Dedans : comparer avec les coffres d'une base, 🛠 liste de fabrication, 📦 retirer les ressources des coffres au collage en jeu (même case que la roue ⚙).",
        '🛠  Liste de fabrication': "Quoi fabriquer à quel atelier, ingrédients d'abord ; ce qui est déjà en coffre (si « Comparer » est coché) n'est pas listé. Les cases cochées sont gardées.",
        '📌  Afficher en jeu': "Petite liste de fabrication par-dessus le jeu (sans prendre le clavier) : quantités qui restent, mises à jour à chaque sauvegarde du jeu ; une ligne finie ou cochée disparaît. ⇄ dans sa barre : objets transformés (planches… avec leur composition) ou matières premières restantes (bois, pierre… stock des coffres déduit) ; ▦ : icônes seules. Glisse sa barre du haut pour la déplacer (position retenue) ; ✕ ou le raccourci « Liste de fabrication » (⌨ Raccourcis clavier) pour la cacher ; « Souris libre sur la liste » pour la régler sans ouvrir le menu.",
        '📦  Retirer ces ressources des coffres à l’application': "Au collage en jeu de CE plan, les ressources sont retirées des coffres de la base choisie (rien n'est collé s'il en manque). « Annuler » les remet dans les coffres.",
        '📂': "Ouvre ce dossier dans l'Explorateur Windows.",
        '📦  Coffres': "Coffres du monde choisi : « Objets suivis » (stock des objets que tu choisis, mis à jour en "
                   "direct, seuil facultatif, petite liste par-dessus le jeu) et « Chercher » (où est un objet, carte "
                   "de la base, regrouper les coffres).",
        'Suivre cet objet': "Ajoute l'objet choisi aux objets suivis (gardés pour tous les mondes).",
        '🔎  Chercher dans les coffres': "Cherche un objet (fer, ferraille, bois…) dans les coffres d'UNE base ou de "
                                       "TOUTES les bases du monde choisi : total, base et coffre de chaque objet, "
                                       "et carte de la base avec le coffre surligné. Lecture seule ; suit les "
                                       "sauvegardes du jeu.",
        'Montrer ce coffre en jeu': "Montre en jeu le coffre choisi (pour un objet : celui qui en a le plus) : "
                                       "boîte ORANGE et colonne au-dessus, par le fantôme, pendant 10 min. Dans le "
                                       "menu en jeu, te renvoie directement dans le jeu. « Annuler » ou « Masquer » en jeu : l'effacer.",
        'Renommer la base': "Donne à cette base un nom dans l'appli (vide = reprendre le nom donné en jeu à "
                              "l'autel de flamme). Ne change rien dans le jeu.",
        # 25/11 : « 🧺 Regrouper les coffres » (tools/regrouper.py, fenetre_inventaire.py, mod : section FFTRA1)
        'Regrouper les coffres': "Liste les objets éparpillés dans plusieurs coffres de la base choisie, avec "
                                    "le coffre conseillé où tout rassembler (celui qui en a le plus ET a la place : "
                                    "tailles de pile et cases du coffre ; jamais un mannequin, un support…) et ce "
                                    "qu'il faut déplacer d'où. Clic sur une ligne = coffres sur la carte (VERT = où "
                                    "rassembler, ORANGE = à vider). Lecture seule de la sauvegarde.",
        'Revenir à la recherche': "Revient à la recherche d'objets dans les coffres.",
        'Regrouper en jeu (cet objet)': "Regroupe l'objet choisi EN DIRECT par le mod Flameforger (jeu lancé, "
                                           "près de la base) : pris dans les coffres à vider, déposé dans le coffre "
                                           "conseillé. Tout ou rien : rien n'est changé si un coffre a bougé, s'il "
                                           "manque quelque chose ou si la place manque. « Annuler » en jeu annule.",
        'Tout regrouper en jeu': "Regroupe EN DIRECT tous les objets regroupables de la liste (demande "
                                    "confirmation). Tout ou rien, « Annuler » en jeu annule tout le regroupement.",
        '⚠ Journal d\'erreurs': "Ouvre compagnon/erreurs.log : toutes les erreurs de l'appli, datées, gardées d'une "
                                "session à l'autre (à envoyer si quelque chose ne marche pas).",
        '📦  Coffres…': "Liste les coffres du plan choisi : en renommer un ou plusieurs d'un coup (le nom s'affiche "
                       "en jeu après le collage).",
        '✏  Renommer la sélection': "Donne ce nom à tous les coffres sélectionnés (groupe = tous ses coffres).",
        '⌫  Effacer le nom': "Retire le nom des coffres sélectionnés.",
        'Enregistrer dans le plan': "Écrit les nouveaux noms dans ce plan.",
        'Enregistrer comme nouveau plan…': "Garde le plan d'origine et crée une copie avec les nouveaux noms.",
        'Tout sélectionner': "Sélectionne tous les coffres.",
        'Aucun': "Vide la sélection.",
        '🏷  Catégorie…': "Range le plan choisi dans une catégorie (existante ou nouvelle) et choisis son icône.",
        'Enregistrer': "Enregistre la catégorie et l'icône.",
        '🗑': "Supprime le plan choisi (fichier .ecplan).",
        'Tout': "Afficher tous les mondes sauvegardés.",
        'Copies': "Seulement les mondes gardés autour des copies, restaurations et annulations.",
        'Sauvegardes du jeu': "Seulement les dernières sauvegardes faites par le jeu.",
        '▸ Afficher le journal détaillé': "Affiche le journal technique de l'appli.",
        '▾ Masquer le journal détaillé': "Cache le journal technique.",
        '⟲  Remettre ce monde dans le jeu': "Remplace le monde du jeu par celui choisi dans la liste (jeu fermé ou "
                                           "au menu). Le monde actuel est gardé avant.",
        '↻  Actualiser': "Relit la liste des mondes sauvegardés.",
        '💾  Enregistrer comme nouveau plan…': "Enregistre une copie du plan avec les matériaux choisis.",
        'Annuler': "Ferme cette fenêtre sans rien changer.",
        'Télécharger la mise à jour': "Ouvre la page Nexus Mods de Flameforger dans le navigateur : télécharge la "
                                      "nouvelle version puis, jeu fermé, décompresse-la dans le dossier du jeu en "
                                      "remplaçant les fichiers.",
        'Installer / mettre à jour le mod': "Jeu fermé : copie le mod en jeu dans le dossier du jeu (ou le remplace "
                                            "par la nouvelle version). Un autre chargeur de mods (ShroudForge…) est "
                                            "mis de côté, jamais supprimé. Nécessaire pour coller, déplacer et "
                                            "suivre les coffres en direct.",
        'Retirer le mod': "Jeu fermé : enlève le mod en jeu (fichiers à la Corbeille, récupérables) et remet "
                          "l'autre chargeur de mods s'il avait été mis de côté. L'appli continue de marcher jeu "
                          "fermé.",
        'Dossier du jeu…': "Le dossier du jeu est trouvé tout seul (Steam). S'il ne l'est pas, choisis ici le dossier "
                           "qui contient enshrouded.exe.",
        'Faire le ménage…': "Libère de la place : vieux fichiers du mod dans le dossier du jeu (commandes déjà "
                               "faites, anciennes annulations), caches de la vue 3D, mondes d'avant les anciennes "
                               "copies, anciennes sauvegardes vues. Toujours gardés : les 30 dernières annulations "
                               "(« Annuler » marche toujours), les collages en attente, de quoi « Annuler la dernière "
                               "copie », le point de départ, les réglages. Montre d'abord ce qui partirait et sa "
                               "taille, puis demande une 2e confirmation ; tout va à la Corbeille (récupérable). "
                               "Jeu et vue 3D fermés pour leurs dossiers.",
    }

    def tip_text(w):
        try:
            t = w.cget('text')
        except tk.TclError:
            return None
        if t in TIPS:
            return TIPS[t]
        best = max((k for k in TIPS if len(k) > 3 and t.startswith(k)), key=len, default=None)
        return TIPS[best] if best else None

    def add_tip(w, delay=1000, text=None, wrap=380):
        """infobulle après `delay` ms immobile sur w ; text = texte fixe, sinon TIPS d'après le texte du widget"""
        if getattr(w, '_tip', False):
            return
        w._tip = True
        st = {'job': None, 'win': None}

        def hide(_e=None):
            if st['job']:
                w.after_cancel(st['job'])
                st['job'] = None
            if st['win']:
                st['win'].destroy()
                st['win'] = None

        def show():
            st['job'] = None
            txt_ = getattr(w, '_tip_fixe', None) or text or tip_text(w)
            if not txt_ or not w.winfo_exists():
                return
            tw = tk.Toplevel(w)
            tw.wm_overrideredirect(True)
            tw.attributes('-topmost', True)
            tk.Label(tw, text=txt_, font=(FONT, 9), fg=INK, bg='#323844', justify='left', wraplength=wrap,
                     padx=10, pady=7, highlightthickness=1, highlightbackground=ACCENT).pack()
            x, y = w.winfo_pointerx() + 14, w.winfo_pointery() + 18
            tw.update_idletasks()
            x = min(x, w.winfo_screenwidth() - tw.winfo_reqwidth() - 8)
            if y + tw.winfo_reqheight() > w.winfo_screenheight() - 40:
                y = w.winfo_pointery() - tw.winfo_reqheight() - 10
            tw.wm_geometry(f'+{x}+{y}')
            st['win'] = tw

        def enter(_e=None):
            hide()
            st['job'] = w.after(getattr(w, '_tip_delai', delay), show)
        w.bind('<Enter>', enter, add='+')
        w.bind('<Leave>', hide, add='+')
        w.bind('<ButtonPress>', hide, add='+')

    def attach_tips(parent):
        for w in parent.winfo_children():
            if isinstance(w, (tk.Button, tk.Checkbutton, tk.Radiobutton)) and tip_text(w):
                add_tip(w)
            attach_tips(w)

    def help_icon(parent, text, bg=CARD, caption='ⓘ  Aide', on_click=None):
        """petite pastille d'aide : survol = bulle (0,4 s), clic = on_click (déplier l'aide dans la carte)"""
        w = tk.Label(parent, text=caption, font=(FONT, 9), fg='#8fb8d8', bg=bg, cursor='hand2', padx=6)
        import theme_enshrouded as _th
        fg_ = '#8fb8d8'
        if _th.actif():                        # 25/11 : pastille façon touche du jeu (« ESPACE »)
            import tkinter.font as _tkf
            f_ = _tkf.Font(root=w, font=w.cget('font'))
            bw_, bh_ = f_.measure(caption) + 14, f_.metrics('linespace') + 6
            fg_ = '#e8dfc8'
            w.config(image=_th.badge_tk(w, bw_, bh_), compound='center', padx=0, pady=0, fg=fg_)
        w.bind('<Enter>', lambda e: w.config(fg='white'), add='+')
        w.bind('<Leave>', lambda e: w.config(fg=fg_), add='+')
        add_tip(w, 400, text, wrap=520)
        if on_click:
            w.bind('<Button-1>', lambda e: on_click(), add='+')
        return w

    CARTES = {}                                   # numéro d'origine -> cadre extérieur (rangé dans une page)

    def card(title, number, help_text=None):
        """carte numérotée ; help_text : aide repliée (ⓘ : survol = bulle, clic = dépliée dans la carte)"""
        outer = tk.Frame(main, bg=BG)
        outer.pack(fill='x', padx=14, pady=(0, 12))
        CARTES[number] = outer
        f = tk.Frame(outer, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
        f.pack(fill='x')
        tk.Frame(f, bg=ACCENT, height=3).pack(fill='x')             # liseré de couleur en haut de la carte
        head = tk.Frame(f, bg=CARD)
        head.pack(fill='x', padx=12, pady=(10, 6))
        outer._num = tk.Label(head, text=str(number), font=(FONT, 10, 'bold'), fg='white', bg=ACCENT, width=3,
                              pady=1)
        outer._num.pack(side='left')
        label(head, '  ' + title, 12, True).pack(side='left')
        body = tk.Frame(f, bg=CARD)
        body.pack(fill='x', padx=16, pady=(0, 14))
        if help_text:
            hp = tk.Frame(f, bg='#2c323d', highlightthickness=0)
            tk.Label(hp, text=help_text, font=(FONT, 9), fg='#c4c9d2', bg='#2c323d', justify='left',
                     anchor='w', wraplength=720, padx=12, pady=8).pack(fill='x')
            shown_ = {'v': False}
            ico = None

            def toggle():
                shown_['v'] = not shown_['v']
                if shown_['v']:
                    hp.pack(fill='x', padx=14, pady=(0, 8), before=body)
                    ico.config(text='ⓘ  Masquer l\'aide')
                else:
                    hp.pack_forget()
                    ico.config(text='ⓘ  Aide')
            ico = help_icon(head, help_text, on_click=toggle)
            ico.pack(side='right')
        return body

    def segmented(parent, options, var, command=None):
        """boutons collés (un seul choisi) : options [(valeur, texte)], var tk.Variable"""
        fr = tk.Frame(parent, bg=EDGE, padx=1, pady=1)
        btns = {}

        def paint(*_a):
            for v, b in btns.items():
                on = var.get() == v
                b.config(bg=ACCENT if on else FIELD, fg='white' if on else '#c4c9d2',
                         activebackground=ACCENT if on else EDGE, font=(FONT, 9, 'bold' if on else 'normal'))

        def pick(v):
            if var.get() != v:
                var.set(v)
                if command:
                    command()
        for i, (v, t) in enumerate(options):
            b = tk.Button(fr, text=t, command=lambda v=v: pick(v), relief='flat', bd=0, padx=12, pady=4,
                          cursor='hand2', activeforeground='white')
            b.pack(side='left', padx=(0 if i == 0 else 1, 0))
            btns[v] = b
        var.trace_add('write', paint)
        paint()
        fr.btns = btns                   # pour changer les libellés (flèches de rotation)
        return fr

    def switch(parent, text, var, command=None, tip=None):
        """interrupteur on/off (dessiné) + libellé cliquable ; .invoke() pour les tests"""
        fr = tk.Frame(parent, bg=CARD, cursor='hand2')
        cv = tk.Canvas(fr, width=36, height=20, bg=CARD, highlightthickness=0, cursor='hand2')
        cv.pack(side='left')
        lb = tk.Label(fr, text=text, font=(FONT, 10), fg=INK, bg=CARD, cursor='hand2', padx=6)
        lb.pack(side='left')

        import theme_enshrouded as _th
        if _th.actif():                        # 25/11 : thème du jeu -> case à cocher dessinée comme le jeu
            cv.config(width=22)

        def paint(*_a):
            cv.delete('all')
            on = bool(var.get())
            if _th.actif():
                cv.create_image(11, 10, image=_th.case_tk(cv, on))
                lb.config(fg=INK if on else '#aab0bb')
                return
            col = OKBTN if on else '#4a5160'
            cv.create_oval(2, 3, 16, 17, fill=col, outline=col)
            cv.create_oval(20, 3, 34, 17, fill=col, outline=col)
            cv.create_rectangle(9, 3, 27, 17, fill=col, outline=col)
            x = 27 if on else 9
            cv.create_oval(x - 6, 4, x + 6, 16, fill='white', outline='white')
            lb.config(fg=INK if on else '#aab0bb')

        def flip(_e=None):
            var.set(not var.get())
            if command:
                command()
        for w_ in (fr, cv, lb):
            w_.bind('<Button-1>', flip)
            if tip:
                add_tip(w_, 1000, tip)
        var.trace_add('write', paint)
        paint()
        fr.invoke = flip
        return fr

    # ---------------------------------------------------------- boîtes de dialogue au thème de l'appli
    class Dialogs:
        """remplace tkinter.messagebox / simpledialog (mêmes noms de fonctions) ; en test invisible, délègue aux
        fonctions de tkinter (que les tests remplacent)"""
        COLORS = {'info': ACCENT, 'ok': OKBTN, 'warn': WARN, 'error': BAD, 'ask': ACCENT}
        ICONS = {'info': 'i', 'ok': '✔', 'warn': '!', 'error': '✖', 'ask': '?'}

        @staticmethod
        def _invisible():
            return bool(os.environ.get('COMPAGNON_INVISIBLE'))

        def _show(self, title, msg, kind, buttons, parent=None, entry=None):
            """buttons [(texte, valeur, principal)] de gauche à droite ; Entrée = principal, Échap = 1er bouton"""
            parent = parent or root
            win = tk.Toplevel(parent)
            win.withdraw()
            win.title(title)
            win.configure(bg=CARD)
            win.transient(parent)
            win.resizable(False, False)
            col = self.COLORS[kind]
            tk.Frame(win, bg=col, height=4).pack(fill='x')
            body = tk.Frame(win, bg=CARD)
            body.pack(fill='both', expand=True, padx=22, pady=(18, 16))
            ic = tk.Canvas(body, width=40, height=40, bg=CARD, highlightthickness=0)
            ic.create_oval(2, 2, 38, 38, fill=col, outline=col)
            ic.create_text(20, 20, text=self.ICONS[kind], fill='white', font=(FONT, 15, 'bold'))
            ic.pack(side='left', anchor='n', padx=(0, 16))
            right = tk.Frame(body, bg=CARD)
            right.pack(side='left', fill='both', expand=True)
            tk.Label(right, text=title, font=(FONT, 12, 'bold'), fg=INK, bg=CARD, anchor='w').pack(anchor='w')
            if msg:
                tk.Label(right, text=msg, font=(FONT, 10), fg='#c4c9d2', bg=CARD, justify='left', anchor='w',
                         wraplength=470).pack(anchor='w', pady=(6, 0))
            var = ent = None
            if entry is not None:
                var = tk.StringVar(value=entry)
                ent = tk.Entry(right, textvariable=var, font=(FONT, 10), bg=FIELD, fg=INK, insertbackground=INK,
                               relief='flat', highlightthickness=1, highlightbackground=EDGE, highlightcolor=ACCENT,
                               width=42)
                ent.pack(anchor='w', fill='x', pady=(12, 0), ipady=5)
            res = {'v': buttons[0][1]}

            def close(v):
                res['v'] = var.get() if (entry is not None and v is True) else v
                win.grab_release()
                win.destroy()
            bar = tk.Frame(win, bg='#20242c')
            bar.pack(fill='x')
            prim = None
            for lab, val, primary in reversed(buttons):
                b = button(bar, lab, lambda v=val: close(v), col if primary else '#4a5262', 9)
                b.pack(side='right', padx=(0, 10), pady=10)
                if primary:
                    prim = val
            win.bind('<Return>', lambda e: close(prim))
            win.bind('<Escape>', lambda e: close(buttons[0][1]))
            win.protocol('WM_DELETE_WINDOW', lambda: close(buttons[0][1]))
            win.update_idletasks()
            w_, h_ = win.winfo_reqwidth(), win.winfo_reqheight()
            px, py, pw = parent.winfo_rootx(), parent.winfo_rooty(), parent.winfo_width()
            x = max(0, min(px + (pw - w_) // 2, win.winfo_screenwidth() - w_ - 10))
            y = max(0, min(py + 140, win.winfo_screenheight() - h_ - 60))
            win.geometry(f'+{x}+{y}')
            win.deiconify()
            dark_title(win)
            if kind in ('warn', 'error'):
                win.bell()
            if ent is not None:
                ent.focus_set()
                ent.select_range(0, 'end')
            else:
                win.focus_set()
            win.grab_set()
            parent.wait_window(win)
            return res['v']

        def showinfo(self, title, msg, parent=None, **_k):
            if self._invisible():
                return tk.messagebox.showinfo(title, msg)
            self._show(title, msg, 'ok' if '✔' in msg else 'info', [('OK', True, True)], parent)

        def showwarning(self, title, msg, parent=None, **_k):
            if self._invisible():
                return tk.messagebox.showwarning(title, msg)
            self._show(title, msg, 'warn', [('OK', True, True)], parent)

        def askyesno(self, title, msg, parent=None, icon=None, **_k):
            if self._invisible():
                return tk.messagebox.askyesno(title, msg)
            return bool(self._show(title, msg, 'warn' if icon == 'warning' else 'ask',
                                   [('Non', False, False), ('Oui', True, True)], parent))

        def askyesnocancel(self, title, msg, parent=None, **_k):
            if self._invisible():
                return tk.messagebox.askyesnocancel(title, msg)
            return self._show(title, msg, 'ask', [('Annuler', None, False), ('Non', False, False),
                                                  ('Oui', True, True)], parent)

        def choose(self, title, msg, options, parent=None):
            """options [(texte, valeur, principal)] ; le 1er = annuler (Échap)"""
            if self._invisible():                  # tests : réponse imposée par TEST_CHOOSE, sinon le bouton principal
                hook = globals().get('TEST_CHOOSE')
                return hook(title, msg, options) if hook else options[-1][1]
            return self._show(title, msg, 'ask', options, parent)

        def askstring(self, title, prompt, parent=None, initialvalue='', **_k):
            if self._invisible():
                return tk.simpledialog.askstring(title, prompt, parent=parent, initialvalue=initialvalue)
            r = self._show(title, prompt, 'ask', [('Annuler', None, False), ('OK', True, True)], parent,
                           entry=initialvalue or '')
            return r if isinstance(r, str) else None

    messagebox = simpledialog = Dialogs()
    root._dialogs = messagebox           # pour les tests
    import tkinter.messagebox      # noqa: E402,F401  (tk.messagebox / tk.simpledialog pour le mode test)
    import tkinter.simpledialog    # noqa: E402,F401

    # ---------------------------------------------------------- liste en lignes (plans, mondes sauvegardés)
    class RowList(tk.Frame):
        """liste stylée : lignes {title, sub, icon, badges [(texte, couleur texte, fond)]} ; API proche de Listbox
        (curselection, selection_set, selection_clear, get, size)"""
        is_rowlist = True
        SEL, HOV = '#2f4558', '#323946'

        def __init__(self, parent, rows=5, row_h=50, on_select=None, on_double=None, empty=''):
            super().__init__(parent, bg=EDGE, padx=1, pady=1)
            self.cv = tk.Canvas(self, bg=FIELD, highlightthickness=0, height=rows * row_h)
            self.sb = barre_fine(self, self.cv, fond=FIELD)    # 25/11 : barre fine du thème (comme la fenêtre)
            self.cv.pack(side='left', fill='both', expand=True)
            self.inner = tk.Frame(self.cv, bg=FIELD)
            self.win = self.cv.create_window((0, 0), window=self.inner, anchor='nw')
            self.inner.bind('<Configure>', self._sync)
            self.cv.bind('<Configure>', lambda e: (self.cv.itemconfigure(self.win, width=e.width), self._sync()))
            self.on_select, self.on_double, self.empty = on_select, on_double, empty
            self.items, self.rows, self.sel, self.hover = [], [], None, None
            self.bind('<Enter>', lambda e: wheel_target.update(w=self))
            self.bind('<Leave>', lambda e: wheel_target.update(w=None))

        def can_scroll(self):
            return self.inner.winfo_reqheight() > self.cv.winfo_height() + 2

        def _sync(self, _e=None):
            self.cv.configure(scrollregion=(0, 0, self.cv.winfo_width(), self.inner.winfo_reqheight()))
            if self.can_scroll():
                if not self.sb.winfo_ismapped():
                    self.sb.pack(side='right', fill='y')
            elif self.sb.winfo_ismapped():
                self.sb.pack_forget()

        def set_items(self, items, keep_key=None):
            for w in self.inner.winfo_children():
                w.destroy()
            self.items, self.rows, self.hover = list(items), [], None
            old = self.sel
            self.sel = None
            if not items and self.empty:
                tk.Label(self.inner, text=self.empty, font=(FONT, 9, 'italic'), fg=MUTED, bg=FIELD,
                         pady=14).pack(fill='x')
            for i, it in enumerate(items):
                r = tk.Frame(self.inner, bg=FIELD, cursor='hand2')
                r.pack(fill='x')
                bar = tk.Frame(r, bg=FIELD, width=4)
                bar.pack(side='left', fill='y')
                ic = tk.Label(r, text=it.get('icon', ''), font=(FONT, 15), bg=FIELD, fg=INK, width=2)
                ic.pack(side='left', padx=(8, 6))
                plain = [r, ic]
                if 'image' in it:                      # miniature (ou case vide de même taille en attendant)
                    im = tk.Label(r, bg=FIELD, bd=0, image=it['image'] or self._blank(64, 46))
                    im.pack(side='left', padx=(0, 8), pady=2)
                    plain.append(im)
                tx = tk.Frame(r, bg=FIELD)
                tx.pack(side='left', fill='x', expand=True, pady=6)
                t = tk.Label(tx, text=it.get('title', ''), font=(FONT, 10, 'bold'), fg=INK, bg=FIELD, anchor='w')
                t.pack(anchor='w')
                s = tk.Label(tx, text=it.get('sub', ''), font=(FONT, 9), fg=MUTED, bg=FIELD, anchor='w')
                s.pack(anchor='w')
                plain += [tx, t, s]
                for btxt, bfg, bbg in reversed(it.get('badges', [])):
                    tk.Label(r, text=btxt, font=(FONT, 8, 'bold'), fg=bfg, bg=bbg, padx=7,
                             pady=2).pack(side='right', padx=(0, 10))
                tk.Frame(self.inner, bg='#2a303a', height=1).pack(fill='x')
                for w in set(plain) | set(r.winfo_children()):
                    w.bind('<Button-1>', lambda e, i=i: self.select(i))
                    w.bind('<Double-Button-1>', lambda e, i=i: self.on_double and self.on_double(i))
                    w.bind('<Enter>', lambda e, i=i: self._hover(i), add='+')
                    w.bind('<Leave>', lambda e, i=i: self._hover(None), add='+')
                self.rows.append((plain, bar))
            if keep_key is not None:
                k = next((j for j, it in enumerate(items) if it.get('key') == keep_key), None)
                if k is not None:
                    self.select(k, notify=False)
            elif old is not None and old < len(items):
                self.select(old, notify=False)
            if self.on_select:
                self.on_select(self.sel)
            self.after_idle(self._sync)

        def _blank(self, w, h):
            if getattr(self, '_blank_img', None) is None or self._blank_img.width() != w:
                self._blank_img = tk.PhotoImage(width=w, height=h)
            return self._blank_img

        def _paint(self, i):
            plain, bar = self.rows[i]
            bg = self.SEL if i == self.sel else self.HOV if i == self.hover else FIELD
            for w in plain:
                w.config(bg=bg)
            bar.config(bg=ACCENT if i == self.sel else bg)

        def _hover(self, i):
            old, self.hover = self.hover, i
            for j in {old, i} - {None}:
                if j < len(self.rows):
                    self._paint(j)

        def select(self, i, notify=True):
            old, self.sel = self.sel, i
            for j in {old, i} - {None}:
                if j is not None and j < len(self.rows):
                    self._paint(j)
            if notify and self.on_select:
                self.on_select(i)

        # --- API façon Listbox
        def curselection(self):
            return () if self.sel is None else (self.sel,)

        def selection_set(self, i, *_a):
            self.select(int(i))

        def selection_clear(self, *_a):
            self.select(None)

        def size(self):
            return len(self.items)

        def get(self, first, last=None):
            titles = [it.get('title', '') for it in self.items]
            if last is None:
                return titles[int(first)]
            return tuple(titles[int(first):] if last == 'end' else titles[int(first):int(last) + 1])

    class ZoomPan:
        """carte 3D rapide (vue3d.RasterView : cubes dans UNE image, objets en polygones) + souris :
        clic sur la carte = elle prend la molette (cadre bleu) ; molette = zoom vers la souris (nouvelle image) ;
        glisser (clic gauche ou milieu) = la vue bouge (scan_dragto : seule l'image se déplace, fluide) ; l'image
        est refaite si on sort de la zone déjà dessinée. Événements regroupés (une mise à jour / 15 ms).
        self.view.set_scene(...) pour dessiner ; reset() / ⌂ pour recentrer ; dragged() : le dernier clic était
        un glisser ou le clic d'activation (à ignorer par les objets)."""

        def __init__(self, cv, swallow_first=False):
            self.cv = cv
            self.view = vue3d.RasterView(cv, bg=cv.cget('bg'))
            self.swallow_first, self._activating = swallow_first, False   # clic d'activation ignoré par les objets
            self.press, self.moved, self._dragged = None, 0, False
            self.pend_move, self.pend_zoom, self.job = None, None, None
            self.active = False                   # la molette ne zoome qu'après un clic sur la carte
            self.edge = cv.cget('highlightbackground')
            cv.bind('<Leave>', self._leave, add='+')
            for b_ in ('1', '2'):
                cv.bind(f'<ButtonPress-{b_}>', self._down, add='+')
                cv.bind(f'<B{b_}-Motion>', self._move, add='+')
                cv.bind(f'<ButtonRelease-{b_}>', self._up, add='+')
            cv.bind('<Double-Button-2>', lambda e: self.reset(), add='+')
            # (20/11 : la priorité normale au survol est RETIRÉE après un crash du jeu : l'appli reste derrière le jeu)
            # 20/11 : PAS de zoom au simple survol (la page doit défiler sans s'arrêter sur la vue) ;
            # la molette zoome seulement après un clic sur la vue (cadre bleu), jusqu'à ce que la souris en sorte
            # clic droit glissé : tourner (gauche / droite) et incliner (haut / bas) librement ; relâché près de la
            # vue normale -> retour aux cubes (survol, clic) ; on_turn(n) : quarts de tour gardés par l'appli
            self.on_turn, self._orb, self._orb_job = None, None, None
            # drag_copy(event, 'down' | 'move' | 'up') : à l'appui, True = ce glisser déplace la COPIE (pas la vue)
            self.drag_copy, self._copy = None, False
            cv.bind('<ButtonPress-3>', self._orb_down, add='+')
            cv.bind('<B3-Motion>', self._orb_move, add='+')
            cv.bind('<ButtonRelease-3>', self._orb_up, add='+')

        def _enter(self, _e=None):
            self.active = True
            wheel_target['w'] = self
            self.cv.config(highlightbackground=ACCENT)

        def _orb_down(self, e):
            self._orb = (e.x, e.y)

        def _pivot_centre(self):
            """point de la scène (m) visé par le CENTRE de l'image (au sol, à mi-hauteur basse) : la rotation au
            clic droit tourne autour de lui (et non plus autour du centre de la scène)"""
            v = self.view
            try:
                W, H = v._wh()
                cx, cy = self.cv.canvasx(W / 2), self.cv.canvasy(H / 2)
                y0 = v.size[1] * 0.25
                x_, z_ = v.size[0] / 2, v.size[2] / 2
                for _ in range(3):                           # projection presque linéaire : 3 pas de Newton
                    p0, pe, pn = v.proj(x_, y0, z_), v.proj(x_ + 1, y0, z_), v.proj(x_, y0, z_ + 1)
                    E, N = (pe[0] - p0[0], pe[1] - p0[1]), (pn[0] - p0[0], pn[1] - p0[1])
                    det = E[0] * N[1] - E[1] * N[0]
                    if abs(det) < 1e-9:
                        return None
                    dx, dy = cx - p0[0], cy - p0[1]
                    x_ += (dx * N[1] - dy * N[0]) / det
                    z_ += (E[0] * dy - E[1] * dx) / det
                return (x_, y0, z_), (cx, cy)
            except Exception:
                return None

        def _recaler(self, piv):
            """après un changement d'angle : le point pivot revient au centre de l'image"""
            if not piv:
                return
            (x_, y_, z_), (cx, cy) = piv
            v = self.view
            try:
                nx, ny = v.proj(x_, y_, z_)
                v.ox += int(round(cx - nx))
                v.oy += int(round(cy - ny))
            except Exception:
                pass

        def _orb_move(self, e):
            if self._orb is None or not self.view.k:
                return
            dx, dy = e.x - self._orb[0], e.y - self._orb[1]
            self._orb = (e.x, e.y)
            lib = self.view.libre
            piv = self._pivot_centre()
            lib[0] += dx * 0.5                               # 2 px = 1°
            lib[1] = max(8.0, min(85.0, lib[1] + dy * 0.3))  # vers le haut = caméra plus basse
            self._recaler(piv)
            self.view.glisse = True
            if self._orb_job is None:
                self._orb_job = self.cv.after(30, self._orb_flush)

        def _orb_flush(self):
            self._orb_job = None
            self.view.hide_tip()
            self.view.redraw()

        def _orb_up(self, _e=None):
            if self._orb is None:
                return
            self._orb = None
            if self._orb_job is not None:
                self.cv.after_cancel(self._orb_job)
                self._orb_job = None
            v, lib = self.view, self.view.libre
            v.glisse = False
            n = int(round(lib[0] / 90))
            if abs(lib[0] - 90 * n) < 8 and abs(lib[1] - 30) < 6 and (n % 4 == 0 or self.on_turn):
                piv = self._pivot_centre()
                lib[0], lib[1] = 0.0, 30.0                   # près de la vue normale : on y revient (cubes)
                if n % 4 == 0:
                    self._recaler(piv)
            elif n and self.on_turn:
                lib[0] -= 90 * n                             # même angle, quarts de tour gardés par l'appli
            else:
                n = 0
            if n % 4 and self.on_turn:
                self.on_turn(n)                              # l'appli redessine (nouvelle vue)
            else:
                v.redraw()                                   # pleine résolution

        def zoom_button(self, f):
            W, H = self.view._wh()
            self.pend_zoom = (f, self.cv.canvasx(W / 2), self.cv.canvasy(H / 2))
            self._later(10)

        def can_scroll(self):
            return False

        def _later(self, ms=15):
            if self.job is None:
                self.job = self.cv.after(ms, self._flush)

        def _flush(self):
            self.job = None
            if self.pend_move:
                x, y = self.pend_move
                self.pend_move = None
                self.cv.scan_dragto(x, y, gain=1)
                self.view.ensure_cover()          # image refaite seulement si on sort de la zone dessinée
            if self.pend_zoom:
                f, mx, my = self.pend_zoom
                self.pend_zoom = None
                if self.view.k:
                    self.view.zoom_at(f, mx, my)

        def on_wheel(self, e):
            f = 1.25 if e.delta > 0 else 1 / 1.25
            tot = (self.pend_zoom[0] if self.pend_zoom else 1.0) * f
            self.pend_zoom = (tot, self.cv.canvasx(e.x), self.cv.canvasy(e.y))
            self._later(30)

        def _down(self, e):
            self.press, self.moved, self._dragged = (e.x, e.y), 0, False
            self._copy = bool(self.drag_copy and e.num == 1 and self.drag_copy(e, 'down'))
            self.cv.scan_mark(e.x, e.y)
            if not self.active:                   # clic = la carte prend la molette (cadre bleu)
                self.active = True
                self._activating = self.swallow_first
                wheel_target['w'] = self
                self.cv.config(highlightbackground=ACCENT)

        def _leave(self, _e=None):
            if self.press:                        # glisser en cours : on garde la main jusqu'au relâchement
                return
            self.active = False
            if wheel_target['w'] is self:
                wheel_target['w'] = None
            self.cv.config(highlightbackground=self.edge)

        def _move(self, e):
            if not self.press:
                return
            self.moved += abs(e.x - self.press[0]) + abs(e.y - self.press[1])
            self.press = (e.x, e.y)
            if self._copy:                        # glisser de la copie : la vue ne bouge pas
                if self.moved > 4:
                    self._dragged = True
                    self.view.hide_tip()
                    self.drag_copy(e, 'move')
                return
            if self.moved > 4 and not self._dragged:
                self._dragged = True
                self.cv.config(cursor='fleur')
                self.view.hide_tip()
            self.pend_move = (e.x, e.y)
            self._later()

        def _up(self, e):
            if self._copy:
                self._copy = False
                self.drag_copy(e, 'up')
            if self.press and self.pend_move:
                self._flush()
            self.press = None
            if not (0 <= e.x < self.cv.winfo_width() and 0 <= e.y < self.cv.winfo_height()):
                self._leave()                     # relâché hors de la carte
            if self._dragged:
                self.cv.config(cursor='')
            self.cv.after_idle(lambda: (setattr(self, '_dragged', False),        # après le « clic » éventuel
                                        setattr(self, '_activating', False)))   # sur un objet

        def dragged(self):
            return self._dragged or self._activating

        def apply(self):
            pass

        def recenter(self):
            """vue ramenée à l'origine ; la prochaine scène est recadrée (sans redessiner)"""
            ox, oy = self.cv.canvasx(0), self.cv.canvasy(0)
            if ox or oy:
                self.cv.scan_mark(0, 0)
                self.cv.scan_dragto(int(ox), int(oy), gain=1)
            self.view.k = 0
            self.pend_move = self.pend_zoom = None

        def reset(self):
            self.view.libre = [0.0, 30.0]          # ⌂ : aussi retour à la vue normale
            self.recenter()
            if hasattr(self, 'redraw'):
                self.redraw()

    def set_enabled(btns, on):
        """active / grise des boutons [(bouton, couleur)]"""
        for b_, col in btns:
            b_.config(state='normal' if on else 'disabled', bg=col if on else OFF)

    # ---------------------------------------------------------- en-tête
    head = tk.Frame(main, bg=BG)
    head.pack(fill='x', padx=14, pady=(14, 10))
    trow = tk.Frame(head, bg=BG)
    trow.pack(fill='x')
    l_titre_page = label(trow, 'Copier-coller de constructions', 17, True, bg=BG)   # 30/11 : titre de la page
    l_titre_page.pack(side='left')
    # choix du monde (nom exact affiché par le jeu) : changer = enregistrer le choix et relancer l'appli
    liste_mondes = mondes(engine.game_dir)
    # 03/12 : valeurs d'une liste déroulante non traduites à l'affichage -> traduites ici (« sauvé le » en anglais)
    libelles = [langue.tr(f'{nm}   ({wid}, sauvé le {dt})') for wid, nm, dt in liste_mondes]
    mf = tk.Frame(head, bg=BG)                         # 20/11 : sur sa propre ligne (fenêtre non plein écran)
    mf.pack(anchor='w', after=trow, pady=(2, 0))
    label(mf, '🌍  Monde :', 11, True, bg=BG).pack(side='left')
    monde_var = tk.StringVar()
    cb_monde = ttk.Combobox(mf, textvariable=monde_var, values=libelles, state='readonly', width=36,
                            font=(FONT, 10, 'bold'))
    cb_monde.pack(side='left', padx=(6, 0))
    cb_monde.is_world_chooser = True
    ids_mondes = [w[0] for w in liste_mondes]
    if engine.world in ids_mondes:
        cb_monde.current(ids_mondes.index(engine.world))
        root.title(f'Flameforger — copier-coller de constructions — monde « {liste_mondes[ids_mondes.index(engine.world)][1]} »')
    else:
        monde_var.set(f'{engine.world} (introuvable)')

    def changer_monde(_e=None):
        i = cb_monde.current()
        if i < 0 or ids_mondes[i] == engine.world:
            return
        wid, nm, _dt = liste_mondes[i]
        if engine.plan is not None and not messagebox.askyesno(
                'Changer de monde', 'Une copie est prête et sera perdue. Changer quand même de monde ?'):
            cb_monde.current(ids_mondes.index(engine.world)) if engine.world in ids_mondes else None
            return
        if not messagebox.askyesno('Changer de monde',
                                   f'Travailler sur le monde « {nm} » ({wid}) ?\n\nL\'appli se relance sur ce monde '
                                   '(le choix est gardé pour les prochaines fois).'):
            cb_monde.current(ids_mondes.index(engine.world)) if engine.world in ids_mondes else None
            return
        relancer(wid)
    cb_monde.bind('<<ComboboxSelected>>', changer_monde)

    def montrer_coffre_en_jeu(c):
        """« 📍 Montrer ce coffre en jeu » : compagnon/fantome_coffre.json + fantôme lancé s'il ne tourne pas"""
        import inventaire
        import json
        import time
        nom_c = inventaire.libelle(c)
        f_c = os.path.join(engine.work, 'fantome_coffre.json')
        with open(f_c + '.tmp', 'w', encoding='utf-8') as fh_:
            json.dump({'pos': [float(v_) for v_ in c['pos']], 'nom': nom_c, 't': time.time()}, fh_, ensure_ascii=False)
        os.replace(f_c + '.tmp', f_c)
        # 25/11 : même lancement que « Placer en jeu » (n° du jeu, fantôme de l'autre appli gardé) ; avant : fantôme
        # relancé sans n° du jeu, qui tuait celui du menu en jeu
        ej_ = getattr(root, '_en_jeu', None)
        if ej_ is not None and not EN_JEU['pid'] and not ej_.pid:
            try:
                import memoire_jeu as _mjeu
                ej_.pid = _mjeu.trouver_pid() or None
            except Exception:
                pass
        ecrire_fantome()
        lancer_fantome()
        texte_ = f'Coffre « {nom_c} » montré en jeu (orange)'
        log(f'fantôme : {texte_} — 10 min, {getattr(ej_, "t", {}).get("touche_annuler", "F9")} ou '
            f'{getattr(ej_, "t", {}).get("touche_masquer", "F4")} pour l\'effacer')
        if EN_JEU['pid']:            # menu en jeu : comme « Placer en jeu », retour direct au jeu
            fen_ = getattr(root, '_fen_inventaire', None)
            if isinstance(fen_, tk.Toplevel) and fen_.winfo_exists():
                fen_.withdraw()
            root._en_jeu.cacher()
            root._en_jeu.dire(texte_ + f" — {root._en_jeu.t['touche_annuler']} : l'effacer.", 6000)
        elif ej_ is not None and ej_.pid:
            ej_.dire(texte_ + ' : retourne dans le jeu.', 6000)

    def page_coffres():
        """30/11 (demande : « avant Mondes sauvegardés ») : page « Coffres » de l'appli (onglets « Objets suivis » et
        « Chercher », tools/fenetre_inventaire.construire) ; construite à la 1re ouverture, refaite si le monde a
        changé. -> le cadre (root._fen_inventaire)"""
        import fenetre_inventaire
        cadre_ = root._page_coffres
        fen_ = getattr(root, '_fen_inventaire', None)
        if fen_ is not None and fen_.winfo_exists() and getattr(fen_, '_chemin', None) == engine.path:
            return fen_
        if fen_ is not None and fen_.winfo_exists():
            fen_.destroy()
        fen_ = tk.Frame(cadre_, bg=CARD)
        fen_.pack(fill='both', expand=True, padx=14, pady=(0, 12))

        class _Molette:                        # la liste / la carte gèrent la molette elles-mêmes
            def on_wheel(self, e):
                pass
        _m = _Molette()

        def molette_(w_):
            w_.bind('<Enter>', lambda e: wheel_target.__setitem__('w', _m), add='+')
            w_.bind('<Leave>', lambda e: wheel_target.__setitem__('w', None), add='+')
        fenetre_inventaire.construire(fen_, root, engine.path, log=log, montrer=montrer_coffre_en_jeu,
                                      onglet=getattr(root, '_coffres_onglet', None), large=False, molette=molette_,
                                      dossier=engine.work,
                                      pid_jeu=lambda: EN_JEU['pid'] or getattr(getattr(root, '_en_jeu', None), 'pid', None))
        root._fen_inventaire = fen_
        attach_tips(fen_)
        return fen_

    def inventaire_ui(onglet=None):
        """page « Coffres » (30/11), sur l'onglet demandé (None : le dernier ouvert)"""
        root._pages[0](2)
        fen_ = page_coffres()
        if onglet:
            fen_._onglet(onglet)
        return fen_
    root._inventaire_ui = inventaire_ui        # tests invisibles
    root._page_coffres_ui = page_coffres

    def ouvrir_coffres():
        """25/11 : raccourci « Ouvrir Chercher dans les coffres » (Ctrl + F par défaut, comme « Rechercher » partout ; F11 avant le 07/12) ; 30/11 : page « Coffres »,
        onglet « Chercher »"""
        inventaire_ui('chercher')
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            root.deiconify()
            root.lift()
    root._ouvrir_coffres = ouvrir_coffres
    # 30/11 : un bandeau PAR PAGE : titre de la page + son propre « Comment ça marche ? »
    AIDES_PAGES = [
        "Comment ça marche ?\n\n"
        "Laisse cette fenêtre ouverte pendant que tu joues : elle lit les sauvegardes du jeu.\n\n"
        "Copier : 1) clique « Je pose mes blocs maintenant » ; 2) en jeu, pose 2 blocs cadre (même "
        "matériau, coins opposés) et 1 bloc destination (autre matériau) ; 3) attends une sauvegarde : "
        "la copie se prépare toute seule ; 4) en jeu, « Coller » pose la copie (« Annuler » la retire).\n\n"
        "Déplacer : pareil, mais l'original est retiré (blocs construits, meubles, coffres avec leur contenu).\n\n"
        "Chaque carte a son « ⓘ Aide », et chaque bouton s'explique si tu laisses la souris dessus 1 seconde.",
        "Comment ça marche ?\n\n"
        "Bibliothèque de plans : tes constructions enregistrées, celles d'amis (fichiers .ecplan), les modèles "
        "MagicaVoxel importés et celles faites par une IA.\n\n"
        "Coller un plan : choisis-le, puis « Placer en jeu » (la copie s'affiche en transparence dans le jeu, tu la "
        "places et tu colles) ou « Coller ce plan » et pose 1 seul bloc destination en jeu.\n\n"
        "Ressources : ce qu'il faut réunir pour le construire, comparé à tes coffres, et la liste de fabrication.\n\n"
        "Chaque carte a son « ⓘ Aide », et chaque bouton s'explique si tu laisses la souris dessus 1 seconde.",
        "Comment ça marche ?\n\n"
        "Objets suivis : choisis les objets à surveiller ; leur stock dans les coffres et les ateliers s'affiche "
        "pour une base ou toutes, en direct quand le jeu tourne avec le mod (sinon à chaque sauvegarde). Seuil "
        "facultatif (orange en dessous, rouge à zéro). « Afficher en jeu » : petite liste par-dessus le jeu, "
        "visible aussi dans ce menu.\n\n"
        "Chercher : où est un objet (total, coffre par coffre, carte de la base), « Montrer ce coffre en jeu », "
        "et « Regrouper les coffres » pour rassembler les objets éparpillés.\n\n"
        "Tout est en lecture seule, sauf « Regrouper en jeu » (fait par le mod, annulable).",
        "Comment ça marche ?\n\n"
        "L'appli garde les dernières sauvegardes du jeu.\n\n"
        "Pour revenir en arrière : choisis un monde puis « Remettre ce monde dans le jeu » (jeu fermé ou au menu "
        "principal). Le monde actuel est gardé avant d'être remplacé.",
        "Comment ça marche ?\n\n"
        "Choisis l'outil, la taille et le mode, puis « Allumer le mode Terrain ». En jeu, marteau en main : vise le "
        "sol et applique l'outil avec son raccourci ; « Défaire le dernier coup » le retire.\n\n"
        "Pendant le mode, les matières s'affichent en bas de l'écran du jeu (clic ou raccourcis pour en changer) et "
        "la caméra recule un peu au-dessus. Coller et Annuler gardent leur rôle habituel.\n\n"
        "Créatif : gratuit, toutes les matières. Pinceau (coffres) : la matière posée est prise dans les coffres de "
        "la base et celle qui est enlevée y est rendue. Les constructions ne sont jamais touchées.",
    ]
    aides_pages = [help_icon(trow, t_, bg=BG, caption='ⓘ  Comment ça marche ?') for t_ in AIDES_PAGES]
    aides_pages[0].pack(side='right', before=l_titre_page)
    TITRES_PAGES = ['Copier-coller de constructions', 'Plans et import', 'Coffres', 'Mondes sauvegardés',
                    'Mode Terrain']
    # 21/11 : barre d'état FIXE en haut de la fenêtre (ne défile pas) : jeu, copie, « Appliquer »
    # bandeau fixe = barre d'état + onglets des pages (21/11 : « la barre des pages qui reste quand je descends »)
    bandeau = tk.Frame(root, bg='#161a20')
    bandeau.pack(side='top', fill='x', before=vbar)
    tk.Frame(bandeau, bg=ACCENT, height=2).pack(side='bottom', fill='x')     # liseré : fin du bandeau fixe
    if sans_cadre:
        # 25/11 menu en jeu sans cadre Windows : bandeau discret façon jeu (glisser = déplacer, ✕ = cacher le menu
        # et rendre le jeu) + coin ◢ en bas à droite (glisser = taille)
        BARRE_JEU = '#12151b'
        barre_jeu = tk.Frame(root, bg=BARRE_JEU, cursor='fleur')
        barre_jeu.pack(side='top', fill='x', before=bandeau)
        poignee = tk.Label(barre_jeu, text='⠿  Flameforger', font=(FONT, 9), fg=MUTED, bg=BARRE_JEU, padx=10,
                           pady=3, cursor='fleur')
        poignee.pack(side='left')
        b_fermer_jeu = tk.Label(barre_jeu, text='✕', font=(FONT, 11), fg=MUTED, bg=BARRE_JEU, padx=12, pady=1,
                                cursor='hand2')
        b_fermer_jeu.pack(side='right')
        dep_ = {'x': 0, 'y': 0, 'w': 0, 'h': 0}

        def deplacer_debut(e):
            dep_['x'], dep_['y'] = e.x_root - root.winfo_x(), e.y_root - root.winfo_y()

        def deplacer(e):
            root.geometry(f"+{e.x_root - dep_['x']}+{e.y_root - dep_['y']}")
        for w_ in (barre_jeu, poignee):
            w_.bind('<ButtonPress-1>', deplacer_debut)
            w_.bind('<B1-Motion>', deplacer)

        def cacher_menu(_e=None):
            ej_ = getattr(root, '_en_jeu', None)
            if ej_ is not None:
                ej_.cacher()                       # rend le jeu (comme la croix Windows avant)
            else:
                root.withdraw()
        b_fermer_jeu.bind('<Button-1>', cacher_menu)
        b_fermer_jeu.bind('<Enter>', lambda e: b_fermer_jeu.config(fg='white', bg=BAD))
        b_fermer_jeu.bind('<Leave>', lambda e: b_fermer_jeu.config(fg=MUTED, bg=BARRE_JEU))
        poignee._tip_fixe, poignee._tip_delai = 'Glisse pour déplacer le menu.', 500
        b_fermer_jeu._tip_fixe, b_fermer_jeu._tip_delai = 'Cacher le menu et revenir au jeu.', 500

        coin_ = tk.Label(root, text='◢', font=(FONT, 10), fg=MUTED, bg=BG, cursor='size_nw_se', padx=1, pady=0)
        coin_.place(relx=1.0, rely=1.0, anchor='se')

        def taille_debut(e):
            dep_.update(x=e.x_root, y=e.y_root, w=root.winfo_width(), h=root.winfo_height())

        def taille(e):
            mw_, mh_ = root.minsize()
            w_ = max(mw_, dep_['w'] + e.x_root - dep_['x'])
            h_ = max(mh_, dep_['h'] + e.y_root - dep_['y'])
            root.geometry(f'{w_}x{h_}')
        coin_.bind('<ButtonPress-1>', taille_debut)
        coin_.bind('<B1-Motion>', taille)
        coin_._tip_fixe, coin_._tip_delai = 'Glisse pour changer la taille du menu.', 500
        for w_ in (poignee, b_fermer_jeu, coin_):
            add_tip(w_, 500)
        root._barre_jeu, root._coin_jeu = (barre_jeu, poignee, b_fermer_jeu, cacher_menu), coin_   # tests
        root._gestes_jeu = (deplacer_debut, deplacer, taille_debut, taille)                      # tests
    status = tk.Frame(bandeau, bg='#2a3140', highlightbackground=EDGE, highlightthickness=1)
    status.pack(side='top', fill='x', padx=8, pady=(6, 4))
    root._bandeau = bandeau                     # tests invisibles
    st_game = tk.Label(status, text='Jeu : …', font=(FONT, 10, 'bold'), fg=INK, bg='#2a3140', padx=10, pady=6)
    st_game.pack(side='left')
    st_apply = tk.Button(status, text='✔  Appliquer', command=lambda: b_apply.invoke(), font=(FONT, 9, 'bold'),
                         fg='white', bg=OFF, activebackground=OKBTN, activeforeground='white', relief='flat', bd=0,
                         padx=12, pady=4, cursor='hand2', disabledforeground='#7d8490', state='disabled')
    # 01/12 (demande : « retire-le ») : plus de bouton « Appliquer » (écriture monde fermé) : tout se colle EN JEU
    # par le mod. Les boutons existent encore (code d'écriture gardé, tests), mais ne sont plus affichés.
    st_copie = tk.Label(status, text='', font=(FONT, 9, 'bold'), fg=MUTED, bg='#2a3140', padx=8)
    st_copie.pack(side='right')
    st_save = tk.Label(status, text='', font=(FONT, 9), fg=MUTED, bg='#2a3140', padx=10)
    st_save.pack(side='left')
    # 25/11 : jeu mis à jour depuis l'installation du mod ? tools/version_jeu.alerte() -> None (OK) ou message court,
    # montré dans une ligne d'ALERTE sous la barre d'état (pas de boîte bloquante) ; au lancement et quand le jeu
    # est vu lancé. Module absent ou en erreur : rien.
    # 30/11 : + bouton « Télécharger la mise à jour » (page Nexus du mod, version_jeu.NEXUS_URL) à droite de la ligne
    f_alerte = tk.Frame(bandeau, bg=WARN)
    st_alerte = tk.Label(f_alerte, text='', font=(FONT, 9, 'bold'), fg='#1b1e24', bg=WARN, anchor='w',
                         justify='left', padx=10, pady=3)
    root._st_alerte = st_alerte                 # tests invisibles

    def ouvrir_page_maj():
        try:
            import version_jeu
            ok_, url_ = version_jeu.ouvrir_page_maj(), version_jeu.url_maj()
        except Exception:
            ok_, url_ = False, 'https://www.nexusmods.com/enshrouded/mods/565'
        if not ok_:
            messagebox.showinfo('Flameforger', 'Page de téléchargement : ' + url_)
    b_alerte_maj = button(f_alerte, 'Télécharger la mise à jour', ouvrir_page_maj, '#4a5262', 9)
    b_alerte_maj.pack(side='right', padx=6, pady=3)
    add_tip(b_alerte_maj, 500, wrap=440)
    root._b_alerte_maj = b_alerte_maj           # tests invisibles
    # 30/11 (publication) : préparation des données du jeu au 1er lancement / après une mise à jour du jeu
    # (tools/maj_icones.py, en arrière-plan) : ligne d'information sous la barre d'état, cachée à la fin
    st_prep = tk.Label(bandeau, text='', font=(FONT, 9, 'bold'), fg='white', bg=ACCENT, anchor='w',
                       justify='left', padx=10, pady=3)
    root._st_prep = st_prep                     # tests invisibles

    # 24/12 : les coffres sont passés dans un autre mod ; dit au joueur Flameforger qui met à jour, jusqu'à « Compris »
    import editions
    if editions.demarrage(engine.work):
        f_avis = tk.Frame(bandeau, bg=WARN)

        def avis_compris():
            editions.avis_vu(engine.work)
            f_avis.pack_forget()
        t_avis = (f"La recherche, le regroupement, le déplacement et le suivi des coffres sont maintenant dans un mod à "
                  f"part : {editions.NOMS_MODS['coffres']}. Installe-le pour les retrouver, tes réglages sont gardés.")
        button(f_avis, 'Compris', avis_compris, '#4a5262', 9).pack(side='right', padx=6, pady=3)

        def page_coffres():
            import webbrowser, version_jeu
            webbrowser.open(version_jeu.URL_COFFRES)
        b_cf = button(f_avis, editions.NOMS_MODS['coffres'], page_coffres, ACCENT, 9)    # nom propre : pas traduit
        b_cf.pack(side='right', padx=(6, 0), pady=3)
        tk.Label(f_avis, text=t_avis, font=(FONT, 9, 'bold'), fg='#1b1e24', bg=WARN, anchor='w', justify='left',
                 wraplength=520, padx=10, pady=3).pack(side='left', fill='x', expand=True)
        f_avis.pack(side='top', fill='x', padx=8, pady=(0, 4), after=status)

        def avis_en_jeu():
            ej_ = getattr(root, '_en_jeu', None)
            if EN_JEU['pid'] and ej_ is not None:
                ej_.dire(t_avis, 15000)
        root.after(12000, avis_en_jeu)

    def montrer_preparation(m):
        # 01/12 (mod classique, « je n'ai pas eu la ligne bleue ») : en jeu le menu est caché -> la ligne seule ne se
        # voit pas ; BULLE en jeu au début (1re étape) et à la fin (message sans « … ») ; l'appli est relancée par
        # le jeu -> « relance le jeu »
        # 01/12 (2) : pourcentage (« … 47 % ») ; fin = données relues sans relancer (maj_icones.oublier_caches) ->
        # tables de langue rechargées ici (fil de l'interface)
        en_cours = bool(m) and '…' in m
        if m and not en_cours and m.startswith('Données du jeu prêtes'):
            try:
                import langue as _lg
                _lg.charger(_lg.langue())
            except Exception:
                pass
        if EN_JEU['pid']:
            debut = bool(m) and not st_prep.winfo_manager()
            ej_ = getattr(root, '_en_jeu', None)
            if ej_ is not None:
                try:                       # 01/12 (3) : bandeau de progression EN CONTINU en jeu (pas que F10)
                    ej_.progres_jeu(f'{m} Ne ferme pas le jeu pendant ce temps.' if en_cours else None)
                    if m and (debut or not en_cours):
                        ej_.dire(f'{m} Ne ferme pas le jeu pendant ce temps.' if debut and en_cours else m, 12000)
                except Exception:
                    pass
        if m:
            st_prep.config(text=m, wraplength=max(300, root.winfo_width() - 40))
            if not st_prep.winfo_manager():
                st_prep.pack(side='top', fill='x', padx=8, pady=(0, 4), after=status)
        elif st_prep.winfo_manager():
            st_prep.pack_forget()
    root._montrer_preparation = montrer_preparation
    etat_jeu_vu = {'v': 'démarrage'}

    def montrer_alerte_version(m):
        if m:
            st_alerte.config(text=f'⚠  {m}', wraplength=max(300, root.winfo_width() - 260))
            if not st_alerte.winfo_manager():
                f_alerte.pack(side='top', fill='x', padx=8, pady=(0, 4), after=status)
                st_alerte.pack(side='left', fill='x', expand=True)
        elif st_alerte.winfo_manager():
            st_alerte.pack_forget()
            f_alerte.pack_forget()

    def verifier_version():
        def fil_():
            try:
                import version_jeu
                m_ = version_jeu.alerte()
            except Exception:              # module absent (ImportError) ou en erreur : on ne dit rien
                m_ = None
            q.put(('version', str(m_).strip() if m_ else None))
        threading.Thread(target=fil_, daemon=True).start()
    root._verifier_version, root._montrer_alerte_version = verifier_version, montrer_alerte_version
    root.after(800, verifier_version)
    # 30/11 (demande : « oui automatiser les icônes ») : jeu mis à jour -> ré-extraction + icônes des nouveaux objets,
    # en arrière-plan (tools/maj_icones.py : icônes d'origine du jeu + 30/11 données du jeu : noms, recettes, niveaux)
    if not os.environ.get('COMPAGNON_INVISIBLE'):
        def maj_icones_():
            try:
                import maj_icones
                maj_icones.en_arriere_plan(log=lambda m_: q.put(('log', m_)),
                                           progres=lambda m_: q.put(('prep', m_)))
            except Exception:
                pass
        root.after(5000, maj_icones_)
    if True:                  # 22/11 : roue crantée (raccourcis) ; 24/11 : aussi dans l'appli normale
        def raccourcis_ui():
            import en_jeu as _ej
            root._fen_raccourcis = _ej.fenetre_raccourcis(
                root, apres=lambda: (getattr(root, '_relire_reglages', lambda: None)(),
                                     getattr(root, '_en_jeu', None) and root._en_jeu.recharger()),
                couleurs=(CARD, INK, FIELD), dossier=engine.work, sans_parametres=True)
        root._raccourcis_ui = raccourcis_ui

        # 25/11 (demande : « tous les boutons de réglage doivent seulement être dans les paramètres, triés par
        # thème ») : fenêtre ⚙ Paramètres créée cachée au lancement ; chaque case de l'appli y est rangée par
        # thème (PARAM[…]) là où elle est créée plus bas ; les raccourcis clavier restent dans leur fenêtre.
        win_param = tk.Toplevel(root)
        win_param.withdraw()
        win_param.title('Paramètres')
        win_param.configure(bg=BG)
        win_param.protocol('WM_DELETE_WINDOW', win_param.withdraw)
        import fenetre_defilante as _fd            # 24/12 : jamais plus haute que l'écran, contenu qui défile
        defil_param = _fd.Defilante(win_param, BG, barre=barre_fine)
        cp_ = defil_param.corps
        root._defil_param = defil_param                          # tests invisibles
        hp_ = tk.Frame(cp_, bg=BG)
        hp_.pack(fill='x', pady=(0, 8))
        label(hp_, 'Paramètres', 13, True, bg=BG).pack(side='left')
        button(hp_, 'Raccourcis clavier…', raccourcis_ui, '#4a5262', 9).pack(side='right')
        PARAM = {}
        av_param = tk.Frame(cp_, bg=BG)             # 24/12 : « Options avancées », en bas, repliées
        for cle_, titre_, ou_ in (('copier', 'Copier-coller', cp_),
                                  ('terrain', 'Terrain', cp_),         # 17/12 : terrain à part
                                  ('fantome', 'Fantôme en jeu', cp_),
                                  ('appli', 'Affichage et notifications', cp_),
                                  ('mod', 'Mod en jeu', cp_),
                                  ('copier_av', 'Copier-coller', av_param),
                                  ('fantome_av', 'Fantôme en jeu', av_param),
                                  ('vue', 'Vue 3D', av_param), ('entretien', 'Entretien', av_param)):
            sec_ = tk.Frame(ou_, bg=CARD, highlightbackground=EDGE, highlightthickness=1)
            sec_.pack(fill='x', pady=(0, 10))
            tk.Frame(sec_, bg=ACCENT, height=3).pack(fill='x')
            label(sec_, titre_, 11, True).pack(anchor='w', padx=12, pady=(8, 2))
            PARAM[cle_] = tk.Frame(sec_, bg=CARD)
            PARAM[cle_].pack(fill='x', padx=16, pady=(0, 10))
        root._win_param, root._param = win_param, PARAM          # tests invisibles

        def deplier_param():
            if av_param.winfo_manager():
                av_param.pack_forget()
            else:
                av_param.pack(fill='x', pady=(10, 0))
        b_av_ = button(cp_, 'Options avancées', deplier_param, '#4a5262', 9)
        b_av_.pack(anchor='w')
        root._av_param, root._b_av_param = av_param, b_av_       # tests invisibles

        # 07/12 (demande : « qu'ils puissent choisir les fonctionnalités ») : fonctions choisies à l'installation,
        # re-cochables ; effet immédiat (raccourcis, onglets, fantôme relus en direct), sans redémarrer.
        # 07/12 (demande : « une petite fenêtre où on peut cliquer sur les fonctions », avec la RAM de chacune) :
        # fenêtre « Fonctions » à part (bouton à côté de ⚙), mémoire sous chaque case + total estimé en direct
        import fonctions as _fct
        win_fct = tk.Toplevel(root)
        win_fct.withdraw()
        win_fct.title('Fonctions')
        win_fct.configure(bg=BG, padx=14, pady=12)
        win_fct.resizable(False, False)
        win_fct.protocol('WM_DELETE_WINDOW', win_fct.withdraw)
        label(win_fct, 'Fonctions', 13, True, bg=BG).pack(anchor='w')
        label(win_fct, "Une fonction décochée ne prend plus de mémoire : elle n'est pas lancée, ses raccourcis ne "
                       "font rien et elle est cachée. Effet immédiat.", 9, fg=MUTED, bg=BG,
              wraplength=430).pack(anchor='w', pady=(2, 8))
        cadre_fct = tk.Frame(win_fct, bg=CARD, highlightbackground=EDGE, highlightthickness=1, padx=12, pady=8)
        cadre_fct.pack(fill='x')
        fct_vars = {}
        l_total = label(win_fct, '', 10, True, bg=BG)
        l_total.pack(anchor='w', pady=(10, 0))
        l_total_d = label(win_fct, '', 9, fg=MUTED, bg=BG, wraplength=430)
        l_total_d.pack(anchor='w')

        def fct_total():
            mo_ = _fct.memoire({n_: v_.get() for n_, v_ in fct_vars.items()})
            l_total.config(text=f'Mémoire estimée : environ {mo_} Mo')
            l_total_d.config(text=f'Dont le menu en jeu, toujours actif : environ {_fct.MO_SOCLE} Mo. Valeurs '
                                  'moyennes, elles varient selon le PC et le monde.')

        def fct_changee(n_):
            try:
                _fct.ecrire({n_: fct_vars[n_].get()})
                log(f"fonction « {n_} » {'cochée' if fct_vars[n_].get() else 'décochée'}")
            except OSError as e_:
                messagebox.showerror('Fonctions', f"Impossible d'enregistrer : {e_}", parent=win_fct)
            fct_total()
        for n_, txt_, det_ in _fct.LISTE:
            if not _fct.editions.disponible(n_):     # 24/12 : fonction d'un autre mod
                continue
            fct_vars[n_] = tk.BooleanVar(value=_fct.active(n_))
            cb_ = tk.Checkbutton(cadre_fct, text=txt_, variable=fct_vars[n_],
                                 command=lambda n_=n_: fct_changee(n_), bg=CARD, font=(FONT, 10, 'bold'),
                                 activebackground=CARD, fg=INK, activeforeground=INK, selectcolor=FIELD,
                                 cursor='hand2', anchor='w')
            cb_.pack(anchor='w', pady=(4, 0))
            cb_._tip_fixe, cb_._tip_delai = det_, 500          # détail au survol (0,5 s), comme les autres cases
            add_tip(cb_, 500, wrap=440)
            label(cadre_fct, _fct.TEXTE_MEMOIRE[n_], 9, fg=MUTED, wraplength=400).pack(anchor='w', padx=(26, 0))
        fct_total()

        def fct_relire():
            for n_, v_ in _fct.actives().items():       # changées ailleurs (installateur) : cases à jour
                if n_ in fct_vars and fct_vars[n_].get() != v_:
                    fct_vars[n_].set(v_)
            fct_total()

        def ouvrir_fonctions():
            fct_relire()
            if os.environ.get('COMPAGNON_INVISIBLE'):
                return
            win_fct.transient(root)
            if EN_JEU['pid']:
                win_fct.attributes('-topmost', True)
            win_fct.deiconify()
            win_fct.lift()
            win_fct.focus_force()
        root._fct_vars, root._win_fct, root._ouvrir_fonctions = fct_vars, win_fct, ouvrir_fonctions   # tests
        root._fct_total = l_total

        # 25/11 : « Faire le ménage » (tools/menage.py) : 1re boîte = ce qui partirait (tailles), 2e =
        # confirmation finale ; tout va à la Corbeille Windows ; ce qui sert encore est gardé (voir menage.py)
        def menage_ui():
            import menage
            garder_ = [engine.reference]
            if getattr(engine, 'last_apply', None):
                garder_.append(engine.last_apply[0])
            try:
                bil_ = menage.bilan(travail=engine.work, garder=garder_)
            except Exception as e:
                messagebox.showerror('Faire le ménage', f'Bilan impossible : {e}', parent=win_param)
                return
            texte_ = menage.texte_bilan(bil_)
            if not bil_['n']:
                messagebox.showinfo('Faire le ménage', texte_.rsplit('\n\n', 1)[0] + '\n\nRien à enlever pour '
                                    'l\'instant.', parent=win_param)
                return
            if not messagebox.askyesno('Faire le ménage (1 / 2)', 'Voici ce qui partirait à la Corbeille :\n\n'
                                       + texte_ + '\n\nContinuer ?', parent=win_param):
                return
            if not messagebox.askyesno('Faire le ménage (2 / 2)',
                                       f"Dernière confirmation : mettre {bil_['n']} élément(s) "
                                       f"({menage.lisible(bil_['total'])}) à la Corbeille ?",
                                       icon='warning', default='no', parent=win_param):
                return
            b_menage.config(state='disabled', text='Ménage en cours…')
            res_ = {}

            def fil_():
                try:
                    res_['r'] = menage.nettoyer(bil_, log=lambda m: q.put(('log', m)))
                except Exception as e:
                    res_['r'] = {'n': 0, 'octets': 0, 'erreurs': [repr(e)], 'refus': []}

            def attendre_():
                if 'r' not in res_:
                    win_param.after(200, attendre_)
                    return
                r_ = res_['r']
                b_menage.config(state='normal', text='Faire le ménage…')
                t_ = f"{r_['n']} élément(s), {menage.lisible(r_['octets'])} mis à la Corbeille."
                if r_['refus']:
                    t_ += '\n\nNon touché (lancé entre-temps) : ' + ', '.join(r_['refus'])
                if r_['erreurs']:
                    t_ += '\n\nProblèmes :\n' + '\n'.join(r_['erreurs'][:8])
                    messagebox.showwarning('Faire le ménage', t_, parent=win_param)
                else:
                    messagebox.showinfo('Faire le ménage', t_, parent=win_param)
            threading.Thread(target=fil_, daemon=True).start()
            win_param.after(200, attendre_)
        b_menage = button(PARAM['entretien'], 'Faire le ménage…', menage_ui, '#4a5262', 9)
        b_menage.pack(side='left')
        l_menage = label(PARAM['entretien'], 'Libère de la place ; garde ce qui sert encore.', 9, fg=MUTED)
        l_menage.pack(side='left', padx=(10, 0))
        for w_ in (b_menage, l_menage):                     # détail au survol (0,5 s), comme les autres Paramètres
            w_._tip_fixe, w_._tip_delai = TIPS['Faire le ménage…'], 500
            add_tip(w_, 500, wrap=440)
        root._menage_ui, root._b_menage = menage_ui, b_menage   # tests invisibles

        # 30/11 (publication) : installer / mettre à jour / retirer le mod en jeu depuis l'appli (tools/
        # installation_mod.py, remplace les .bat de Raccourcis\) + dossier du jeu choisi à la main (tools/chemins.py)
        import installation_mod as _im
        import chemins as _ch
        f_mod1 = tk.Frame(PARAM['mod'], bg=CARD)
        f_mod1.pack(fill='x')
        l_mod_etat = label(f_mod1, '', 9, bg=CARD)
        l_mod_etat.pack(side='left')
        f_mod2 = tk.Frame(PARAM['mod'], bg=CARD)
        f_mod2.pack(fill='x', pady=(6, 0))
        f_mod3 = tk.Frame(PARAM['mod'], bg=CARD)
        f_mod3.pack(fill='x', pady=(6, 0))
        l_mod_jeu = label(f_mod3, '', 8, fg=MUTED, bg=CARD)

        def mod_rafraichir():
            try:
                e_ = _im.etat()
            except Exception as ex:
                e_ = {'jeu': None, 'mod': 'absent', 'autre': [], 'lance': False}
                q.put(('log', f'État du mod illisible : {ex!r}'))
            l_mod_etat.config(text=_im.texte_etat(e_), wraplength=520, justify='left',
                              fg=(OK if e_['mod'] in ('a_jour', 'classique') else WARN if e_['jeu'] else BAD))
            if e_['mod'] == 'classique':           # 01/12 : appli dans le mod, rien à installer ni à choisir
                f_mod2.pack_forget()
                f_mod3.pack_forget()
                return e_
            b_mod_inst.config(state='normal' if e_['jeu'] and e_['mod'] != 'a_jour' else 'disabled')
            b_mod_ret.config(state='normal' if e_['mod'] != 'absent' else 'disabled')
            l_mod_jeu.config(text=(e_['jeu'] or '—'))
            return e_

        def mod_installer():
            e_ = mod_rafraichir()
            if e_['autre'] and not messagebox.askyesno(
                    'Mod en jeu', 'Un autre chargeur de mods est installé (ShroudForge ou autre). Il sera mis de '
                    'côté, sans rien supprimer, et pourra être remis en retirant Flameforger.\n\nContinuer ?',
                    parent=win_param):
                return
            try:
                ok_, m_ = _im.installer(log=lambda m: q.put(('log', m)))
            except Exception as ex:
                ok_, m_ = False, f'Installation impossible : {ex}'
            mod_rafraichir()
            (messagebox.showinfo if ok_ else messagebox.showwarning)('Mod en jeu', m_, parent=win_param)

        def mod_retirer():
            if not messagebox.askyesno('Mod en jeu', 'Retirer le mod en jeu ? Ses fichiers vont à la Corbeille '
                                       '(récupérables). Les fonctions en direct ne marcheront plus.',
                                       icon='warning', default='no', parent=win_param):
                return
            try:
                ok_, m_ = _im.retirer(log=lambda m: q.put(('log', m)))
            except Exception as ex:
                ok_, m_ = False, f'Retrait impossible : {ex}'
            mod_rafraichir()
            (messagebox.showinfo if ok_ else messagebox.showwarning)('Mod en jeu', m_, parent=win_param)

        def mod_choisir_jeu():
            from tkinter import filedialog
            d_ = filedialog.askdirectory(parent=win_param, title='Dossier du jeu (celui qui contient enshrouded.exe)')
            if not d_:
                return
            if not os.path.isfile(os.path.join(d_, 'enshrouded.exe')):
                messagebox.showwarning('Mod en jeu', "Ce dossier ne contient pas enshrouded.exe.", parent=win_param)
                return
            _ch.regler(jeu=os.path.normpath(d_))
            mod_rafraichir()
            messagebox.showinfo('Mod en jeu', "Dossier du jeu gardé. Relance l'appli pour qu'il serve partout.",
                                parent=win_param)
        b_mod_inst = button(f_mod2, 'Installer / mettre à jour le mod', mod_installer, '#4a5262', 9)
        b_mod_inst.pack(side='left')
        b_mod_ret = button(f_mod2, 'Retirer le mod', mod_retirer, '#4a5262', 9)
        b_mod_ret.pack(side='left', padx=(8, 0))
        b_mod_jeu = button(f_mod3, 'Dossier du jeu…', mod_choisir_jeu, '#4a5262', 9)
        b_mod_jeu.pack(side='left')
        l_mod_jeu.pack(side='left', padx=(10, 0))
        for w_, k_ in ((b_mod_inst, 'Installer / mettre à jour le mod'), (b_mod_ret, 'Retirer le mod'),
                       (b_mod_jeu, 'Dossier du jeu…')):
            w_._tip_fixe, w_._tip_delai = TIPS[k_], 500
            add_tip(w_, 500, wrap=440)
        mod_rafraichir()
        root._mod_rafraichir, root._b_mod_inst, root._b_mod_ret = mod_rafraichir, b_mod_inst, b_mod_ret  # tests

        # 26/11 (demande : « plusieurs langues, commence par l'anglais ») : langue de l'interface (tools/langue.py),
        # prise en compte au prochain lancement ; noms des langues jamais traduits (« English » reste « English »)
        f_lg = tk.Frame(PARAM['appli'], bg=CARD)
        f_lg.pack(fill='x', pady=(0, 6))
        label(f_lg, 'Langue / Language', 9, bg=CARD).pack(side='left')
        v_lg = tk.StringVar(value=langue.langue())

        # 28/11 : 15 langues (celles du jeu) -> liste déroulante au lieu des boutons ronds
        mb_lg = tk.Menubutton(f_lg, text=langue.LANGUES.get(v_lg.get(), v_lg.get()) + '  ▾', bg=BG, fg=INK,
                              activebackground=CARD, activeforeground=INK, relief='flat', bd=0, padx=8, pady=2,
                              font=('Segoe UI', 9), cursor='hand2')
        m_lg = tk.Menu(mb_lg, tearoff=0, bg=CARD, fg=INK, activebackground=BG, activeforeground=INK,
                       selectcolor=INK, font=('Segoe UI', 9))
        mb_lg['menu'] = m_lg
        mb_lg.pack(side='left', padx=(10, 0))

        def langue_changee():
            langue.choisir(v_lg.get())
            mb_lg.config(text=langue.LANGUES.get(v_lg.get(), v_lg.get()) + '  ▾')
            messagebox.showinfo('Langue / Language', 'Relance l\'appli pour changer de langue.\n'
                                'Restart the app to change the language.', parent=win_param)
        for code_, nom_ in langue.LANGUES.items():
            m_lg.add_radiobutton(label=nom_, value=code_, variable=v_lg, command=langue_changee)
        root._v_langue, root._mb_langue = v_lg, mb_lg            # tests invisibles

        def ouvrir_parametres():
            if os.environ.get('COMPAGNON_INVISIBLE'):
                return
            try:
                root._mod_rafraichir()          # 30/11 : état du mod relu à chaque ouverture
            except Exception:
                pass
            win_param.transient(root)
            if EN_JEU['pid']:
                win_param.attributes('-topmost', True)
            win_param.deiconify()
            defil_param.ajuster(True)
            win_param.lift()
            win_param.focus_force()
        root._ouvrir_parametres = ouvrir_parametres   # 26/11 : bouton ⚙ de la fenêtre 🪵 Ressources
        b_roue = tk.Button(status, text='⚙', command=ouvrir_parametres, font=(FONT, 12), fg=INK, bg='#2a3140',
                           activebackground=EDGE, activeforeground=INK, relief='flat', bd=0, padx=8,
                           cursor='hand2')
        b_roue.pack(side='right', padx=(4, 0), before=st_game)   # placée en 1er : jamais rognée
        root._b_roue = b_roue
        b_fct = tk.Button(status, text='Fonctions', command=ouvrir_fonctions, font=(FONT, 9), fg=INK,
                          bg='#2a3140', activebackground=EDGE, activeforeground=INK, relief='flat', bd=0, padx=8,
                          pady=3, cursor='hand2')
        b_fct.pack(side='right', padx=(4, 0), before=st_game)
        b_fct._tip_fixe, b_fct._tip_delai = ("Choisir les fonctions actives et voir la mémoire que chacune "
                                             "utilise."), 500
        add_tip(b_fct, 500)
        root._b_fct = b_fct

    # ---------------------------------------------------------- 1. point de départ
    b1 = card('Point de départ', 1,
              "Flameforger compare la sauvegarde du jeu avec ce point de départ pour trouver les blocs que tu as "
              "posés. Clique « Je pose mes blocs maintenant » juste AVANT de poser tes blocs.\n"
              "Tu peux aussi choisir une ancienne sauvegarde dans la liste, ou « Automatique » (comparaison avec "
              "les sauvegardes précédentes).")
    row = tk.Frame(b1, bg=CARD)
    row.pack(fill='x')
    ref_lbl = label(row, '', 10, True)
    ref_lbl.pack(side='left')
    row2 = tk.Frame(b1, bg=CARD)
    row2.pack(fill='x', pady=(8, 0))

    def ref_now():
        s = engine.snapshots()
        if not s:
            messagebox.showinfo('Point de départ', 'Aucune sauvegarde vue pour l\'instant : charge ton monde '
                                                   'et attends une sauvegarde du jeu.')
            return
        engine.set_reference(s[0][0])
        refresh_refs()

    def ref_auto():
        engine.set_reference(None)
        refresh_refs()

    button(row2, '📍  Je pose mes blocs maintenant', ref_now, size=10).pack(side='left')
    label(row2, '   ou :', 9, fg=MUTED).pack(side='left')
    ref_var = tk.StringVar()
    ref_box = ttk.Combobox(row2, textvariable=ref_var, state='readonly', width=18, font=(FONT, 9))
    ref_box.pack(side='left', padx=(6, 6))
    ref_paths = {}

    def ref_pick(_e=None):
        p = ref_paths.get(ref_var.get())
        if p:
            engine.set_reference(p)
            refresh_refs()
            reanalyse()
    ref_box.bind('<<ComboboxSelected>>', ref_pick)
    def forget():
        engine.forget()
        refresh_refs()
    button(row2, '🧹  Oublier les blocs', forget, '#5a606b', 9).pack(side='right')
    tk.Button(row2, text='Automatique', command=ref_auto, font=(FONT, 9), relief='flat', bg=FIELD, fg=INK,
              activebackground=EDGE, activeforeground=INK,
              cursor='hand2').pack(side='left')

    def refresh_refs():
        snaps = engine.snapshots()
        ref_paths.clear()
        for p, _ in snaps:
            ref_paths[snap_time(p)] = p
        ref_box['values'] = list(ref_paths)
        ref_var.set(snap_time(engine.reference) if engine.reference else '— heure —')
        if engine.reference:
            ref_lbl.config(text=f'✔ Point de départ : sauvegarde du {snap_time(engine.reference)}', fg=OK)
        else:
            ref_lbl.config(text='Automatique : comparaison avec les sauvegardes précédentes', fg=INK)

    # ---------------------------------------------------------- 2. blocs posés
    b2 = card('Blocs repères posés en jeu', 2,
              "À poser dans une base :\n"
              "•  CADRE : 2 blocs du MÊME matériau, aux coins opposés de la construction — un en bas, l'autre en "
              "haut au coin opposé. Tout ce qui est entre les deux sera copié.\n"
              "•  DESTINATION : 1 bloc d'un AUTRE matériau. Le bloc du bas du cadre atterrira à sa place.\n"
              "•  Ne construis rien d'autre en même temps, puis attends une sauvegarde du jeu.\n"
              "•  Toutes les tailles de blocs marchent : avec des blocs de 0,5 m, le cadre et la destination sont "
              "précis au demi-mètre (les repères eux-mêmes sont retirés, pas copiés).")
    blk = tk.Frame(b2, bg=CARD)
    blk.pack(fill='x')
    l_cadre = label(blk, '', 11)
    l_cadre.pack(anchor='w')
    l_dest = label(blk, '', 11)
    l_dest.pack(anchor='w')
    l_next = label(blk, '', 10, True, wraplength=740)
    l_next.pack(anchor='w', pady=(6, 0))
    # 22/11 : la copie du cadre en fantôme, qui suit la visée (case DÉCOCHÉE par défaut)
    try:
        import json as _js
        _rgc = _js.load(open(os.path.join(engine.work, 'fantome_reglages.json'), encoding='utf-8'))
    except (OSError, ValueError):
        _rgc = {}
    # 01/12 : cochée par défaut le matin, puis demande : « Annule le cadre avec les blocs, ça fait n'importe quoi et
    # c'est pas pratique » -> de nouveau DÉCOCHÉE par défaut (la zone se choisit avec Maj + C)
    copie_var = tk.BooleanVar(value=bool(_rgc.get('copie_fantome', False)))

    def sauver_reglage_fantome(**kv):
        """fantome_reglages.json : met à jour les clés données, garde les autres"""
        import json as _js
        f_ = os.path.join(engine.work, 'fantome_reglages.json')
        try:
            d_ = _js.load(open(f_, encoding='utf-8'))
        except (OSError, ValueError):
            d_ = {}
        d_.update(kv)
        try:
            _js.dump(d_, open(f_, 'w', encoding='utf-8'))
        except OSError:
            pass
    tk.Checkbutton(PARAM['fantome_av'], text='Voir la copie en fantôme dès que le cadre est trouvé (elle suit le bloc '
                                          'que tu vises ; en jeu, « Coller » la pose)', variable=copie_var,
                   command=lambda: sauver_reglage_fantome(copie_fantome=copie_var.get()), bg=CARD, font=(FONT, 9),
                   activebackground=CARD, fg=INK, activeforeground=INK, selectcolor=FIELD,
                   cursor='hand2').pack(anchor='w', pady=2)
    # 25/11 : « 📡 Copier en direct » RETIRÉ (demande : « enlève, ça sert à rien » : ne copiait pas les blocs neufs)
    engine.copie_directe = False

    # ---------------------------------------------------------- 3. réglages
    b3 = card('Réglages', 3,
              "•  Rotation : la copie tourne autour du bloc cadre du bas, sens horaire vu du dessus.\n"
              "•  Copier : l'original reste en place. Déplacer : l'original est retiré (blocs construits, meubles, "
              "coffres avec leur contenu, pièces) ; la terre et la roche naturelles restent.\n"
              "•  Coller sans le vide : seuls les blocs pleins sont posés (l'air du cadre ne creuse pas et n'efface "
              "rien à la destination).\n"
              "•  Vider la zone : supprime d'abord les objets et pièces déjà présents à la destination (évite les "
              "doublons quand on recolle au même endroit ; jamais les PNJ ni les autels).\n"
              "•  Meubles et objets : décoché, seuls les blocs sont copiés.\n"
              "•  Notifications : son + bulle Windows quand la copie est prête ou impossible.")
    grid3 = tk.Frame(b3, bg=CARD)
    grid3.pack(fill='x')
    grid3.columnconfigure(1, weight=1)
    rot = tk.IntVar(value=0)

    pending = {'v': False}
    appliquer_apres = {'v': False}
    recalcul_vu = {'v': False}          # calcul demandé (rotation, ancrage, valider) : le fantôme affiche « calcul »
    fantome_prov = {'v': None}          # rotation : état provisoire envoyé au fantôme pendant le calcul                  # « Appliquer » demandé pendant un déplacement non validé

    def reanalyse():
        if engine.last_data is None:
            return
        if busy['v']:                 # une analyse tourne : on relancera à la fin avec les nouveaux réglages
            pending['v'] = True
            return
        busy['v'] = True
        threading.Thread(target=worker, args=(engine.last_data,), daemon=True).start()

    def rot_changed():
        engine.rotation = rot.get() // 90
        recalcul_vu['v'] = True
        try:                                # fantôme : nouvelle rotation tout de suite, au bon ancrage (même calcul)
            p_, der_ = engine.plan, fantome_etat['dernier']
            if p_ and p_.get('plan_file') and p_.get('dbloc') and der_ and der_.get('dest'):
                d_ = deplacement() or (0, 0, 0)
                base_ = tuple(a + b for a, b in zip(p_['dbloc'], d_))
                sh_ = (0, 0, 0)
                if engine.ancre and not (engine.blocks or {}).get('last'):
                    sh_ = engine.ancre_decal(plans.transform_for(p_['model'], base_, engine.rotation), base_)
                fantome_prov['v'] = dict(der_, rotation=engine.rotation, etat='pret', d=[0, 0, 0],
                                         dbloc=list(base_), dest=[int(a + b) for a, b in zip(base_, sh_)])
        except Exception:
            fantome_prov['v'] = None
        # 20/11 : la vue 3D NE tourne PLUS avec le bâtiment : on le voit tourner, et les boutons disent
        # vers où pointe sa façade dans cette vue
        log(f'rotation {rot.get()}° (façade vers {fleche_facade(engine.rotation, vue_3d())} dans la vue 3D) : '
            'nouveau calcul de la copie…')
        reanalyse()

    def vue_3d():
        try:
            return v3['view']
        except NameError:                          # vue 3D pas encore créée
            return 0

    def maj_fleches_rot():
        """libellés des boutons de rotation : flèche = façade du bâtiment dans la vue 3D actuelle"""
        for d_, b_ in seg_rot.btns.items():
            b_.config(text=f'Façade {fleche_facade(d_ // 90, vue_3d())}')

    def row_label(r, text):
        label(grid3, text, 10, True).grid(row=r, column=0, sticky='nw', padx=(0, 16), pady=5)
    mode = tk.StringVar(value='copier')

    def mode_changed():
        engine.cut = mode.get() == 'deplacer'
        log('mode : ' + ('déplacer (couper-coller)' if engine.cut else 'copier (dupliquer)'))
        reanalyse()
    # 25/11 (demande : « enlève le 2 Réglages, il n'y a plus d'option dessus » + « pour le menu copier-coller mets
    # les boutons tout en haut ») : carte « Réglages » retirée des pages (cases dans ⚙ Paramètres) ; « Copier /
    # Déplacer » posé en haut de la page Copier (voir mode_haut, après la création des pages)
    opts = PARAM['copier']          # 25/11 : options rangées dans ⚙ Paramètres > Copier-coller
    no_air = tk.BooleanVar(value=False)

    def air_changed():
        engine.skip_air = no_air.get()
        reanalyse()
    clear_var = tk.BooleanVar(value=False)

    def clear_changed():
        engine.clear_zone = clear_var.get()
        log('vider la zone : ' + ('oui' if engine.clear_zone else 'non'))
        reanalyse()
    notify_on = tk.BooleanVar(value=True)
    notified = {'id': None}
    with_obj = tk.BooleanVar(value=bool(_rgc.get('copier_meubles', True)))   # 26/11 : gardée (roue ⚙ page 2)
    engine.with_objects = with_obj.get()

    def obj_changed():
        engine.with_objects = with_obj.get()
        sauver_reglage_fantome(copier_meubles=with_obj.get())
        reanalyse()
        draw3d()
    for i, (txt_, var_, cmd_, key_, sec_) in enumerate((
            ('Meubles, objets et pièces', with_obj, obj_changed, 'Copier aussi les meubles', 'copier'),
            ('Vider la zone', clear_var, clear_changed, 'Vider la zone', 'copier'),
            ('Coller sans le vide', no_air, air_changed, 'Coller sans le vide', 'copier_av'),
            ('Notifications', notify_on, None, 'Me prévenir', 'appli'))):
        # 25/11 (demande : « les boutons des réglages ne sont pas alignés ») : de simples cases comme les autres
        cb_ = tk.Checkbutton(PARAM[sec_], text=txt_, variable=var_, command=cmd_ or (lambda: None), bg=CARD,
                             font=(FONT, 9), activebackground=CARD, fg=INK, activeforeground=INK, selectcolor=FIELD,
                             cursor='hand2', anchor='w')
        cb_.pack(anchor='w', pady=2)
        add_tip(cb_, 1000, TIPS[key_])
    # 25/11 : 📦 retrait des ressources au F8 (était seulement dans la roue, page 2) et couleurs du thème
    retirer_var = tk.BooleanVar(value=bool(_rgc.get('retirer_ressources', False)))
    tk.Checkbutton(PARAM['copier'], text="Retirer les ressources des coffres au collage : « Coller » prend les "
                                         "ressources du plan dans les coffres de la base (rien collé s'il en "
                                         "manque), « Annuler » les rend", variable=retirer_var,
                   command=lambda: sauver_reglage_fantome(retirer_ressources=retirer_var.get()), bg=CARD,
                   font=(FONT, 9), activebackground=CARD, fg=INK, activeforeground=INK, selectcolor=FIELD,
                   cursor='hand2', wraplength=640, justify='left').pack(anchor='w', pady=2)
    # 14/12 (demande : « juste une commande pour trier ») : bouton « Trier la banque en jeu » (page Chercher dans
    # les coffres), DÉCOCHÉ par défaut
    tri_var = tk.BooleanVar(value=bool(_rgc.get('tri_banque', False)))

    def tri_change():
        sauver_reglage_fantome(tri_banque=tri_var.get())
        try:
            getattr(root, '_maj_tri_banque', lambda: None)()
        except tk.TclError:
            pass
    cb_tri = tk.Checkbutton(PARAM['copier'], text='Bouton « Trier la banque en jeu »', variable=tri_var,
                            command=tri_change, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                            activeforeground=INK, selectcolor=FIELD, cursor='hand2', anchor='w')
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tri_en_jeu.py')):
        cb_tri.pack(anchor='w', pady=2)                 # mod perso seulement (absent du paquet publié)
    add_tip(cb_tri, 500, "Ajoute « Trier la banque en jeu » dans Chercher dans les coffres : en un clic, jeu lancé, "
                         "les autres coffres de la base (butin…) sont vidés dans les coffres triés « SECTION - BRUT » "
                         "/ « SECTION - FABRIQUÉ », les plus proches de l'entrée d'abord. Annuler le défait.")
    # 17/12 (demande : « une vue au-dessus, un peu comme un city builder ») : case DÉCOCHÉE par défaut ; cochée, la
    # page Copier (= menu en jeu) montre le bouton « Activer la vue de dessus » ; décochée : caméras d'origine remises
    vue_var = tk.BooleanVar(value=bool(_rgc.get('vue_dessus', False)))

    def vue_change():
        sauver_reglage_fantome(vue_dessus=vue_var.get())
        if not vue_var.get():
            vue_dessus_basculer(False)
        try:
            getattr(root, '_maj_vue_dessus', lambda: None)()
        except tk.TclError:
            pass
    cb_vue = tk.Checkbutton(PARAM['appli'], text='Vue de dessus', variable=vue_var, command=vue_change, bg=CARD,
                            font=(FONT, 9), activebackground=CARD, fg=INK, activeforeground=INK, selectcolor=FIELD,
                            cursor='hand2', anchor='w')
    cb_vue.pack(anchor='w', pady=2)
    cb_vue._tip_fixe = ("Ajoute le bouton « Activer la vue de dessus » en haut de la page Copier (aussi dans le menu "
                        "en jeu). " + TIPS['Vue de dessus'])
    cb_vue._tip_delai = 500
    add_tip(cb_vue, 500, cb_vue._tip_fixe)

    # 17/12 : pinceau de terrain, case DÉCOCHÉE par défaut ; cochée : cadre « Pinceau de terrain » de la page
    # Copier (= menu en jeu) + raccourci « Pinceau de terrain » (aucune touche par défaut)
    pinceau_var = tk.BooleanVar(value=bool(_rgc.get('pinceau_terrain', False)))

    def pinceau_change():
        sauver_reglage_fantome(pinceau_terrain=pinceau_var.get())
        if not pinceau_var.get():
            try:
                import pinceau_terrain as pt_
                pt_.ecrire_etat(actif=False)
            except Exception:
                pass
        try:
            getattr(root, '_maj_pinceau', lambda: None)()
            getattr(root, '_maj_onglets', lambda r=False: None)(False)
            ej_ = getattr(root, '_en_jeu', None)
            if ej_ is not None and not pinceau_var.get():
                ej_.terrain_camera(False)
                ej_.barre_terrain_maj(False)
        except tk.TclError:
            pass
    cb_pinceau = tk.Checkbutton(PARAM['terrain'], text='Pinceau de terrain', variable=pinceau_var,
                                command=pinceau_change, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                                activeforeground=INK, selectcolor=FIELD, cursor='hand2', anchor='w')
    cb_pinceau.pack(anchor='w', pady=2)
    cb_pinceau._tip_fixe = ("Ajoute la page « Terrain » à l'appli (aussi dans le menu en jeu) et ses raccourcis. "
                            + TIPS['Pinceau de terrain'])
    cb_pinceau._tip_delai = 500
    add_tip(cb_pinceau, 500, cb_pinceau._tip_fixe)
    root._pinceau_var = pinceau_var                     # tests invisibles

    def vue_dessus_pid():
        if EN_JEU['pid']:
            return EN_JEU['pid']
        try:
            import memoire_jeu as _mj
            return _mj.trouver_pid()
        except Exception:
            return None

    def vue_dessus_basculer(oui=None):
        """active (oui=True) / désactive (False) / bascule (None) la vue de dessus du jeu en marche, en tâche de fond"""
        import vue_dessus
        pid_ = vue_dessus_pid()
        if not pid_:
            if oui:
                log('vue de dessus : jeu introuvable')
            return
        v_ = vue_dessus.vue(pid_, log=log)
        if oui is None:
            oui = not v_.actif()
        if not oui and not v_.actif():
            return
        try:
            root._b_vue_dessus.config(text='Recherche de la caméra du jeu…' if oui else 'Retour à la caméra normale…')
        except (AttributeError, tk.TclError):
            pass

        def travail():
            try:
                return v_.activer() if oui else v_.desactiver()
            except OSError as e_:
                if not oui:
                    return True                     # jeu fermé : sa caméra est déjà d'origine
                raise e_

        def fini(r_):
            if isinstance(r_, Exception) or not r_:
                log(f'vue de dessus : échec ({r_!r})')
            root.after(0, lambda: getattr(root, '_maj_vue_dessus', lambda: None)())
        vue_dessus.en_fond(travail, fini)
    root._vue_dessus_basculer = vue_dessus_basculer     # tests invisibles

    def vue_dessus_fermeture():
        import vue_dessus
        vue_dessus.restaurer_tout(log)
    A_FERMER.append(vue_dessus_fermeture)
    # 30/11 : plus d'option « Icônes dessinées par l'appli » : toujours les icônes d'origine du jeu (icones_jeu.py)

    # ---------------------------------------------------------- 4. appliquer
    b4 = card('Aperçu de la copie', 4,
              "•  Aperçu vu du dessus (repliable, ▸) : bleu = original, vert = copie, rouge = construction existante écrasée.\n"
              "•  Vue 3D : souris sur la vue + molette = zoom (cadre bleu ; la molette refait défiler la page dès que "
              "la souris sort de la vue), ＋ － = zoom, glisser = déplacer, clic droit glissé ou ⟲ ⟳ = tourner, "
              "⌂ = recentrer et revenir à la vue normale ; clic droit glissé gauche / droite = tourner librement, "
              "haut / bas = voir plus ou moins du dessus (rendu réaliste, image plus floue pendant le glisser ; "
              "relâché près de la vue normale = retour aux cubes) ; la vue ne tourne pas avec le bâtiment, "
              "curseur « coupe » pour voir l'intérieur, survol = détails (nom des coffres), clic sur un objet = "
              "nommer ce type d'objet.\n"
              "•  Ajuster la position : pas de 50 cm (Maj + clic : 1 m). Au clavier, après un clic sur la vue 3D : "
              "flèches = gauche / droite / arrière / avant (avant = côté façade, en bas de l'aperçu ; ça suit la rotation), Page préc. / Page suiv. = monter / descendre.\n"
              "•  À la souris : allume « ✋ Déplacer à la souris » (cadre Placement), puis glisse dans la vue 3D : la copie suit au sol "
              "(sans le bouton : Ctrl + glisser). Bouton éteint : glisser déplace la vue. Puis « ✔ Valider la position ».\n"
              "•  Bloc destination = : choisis quel point de la copie se pose sur ton bloc (centre, milieu d'un "
              "côté, coin…). Rotation, bloc destination, ajustements et validation sont tous dans le cadre "
              "« 📐 Placement de la copie ».\n"
              "•  En jeu, « Coller » pose la copie (« Annuler » la retire).")
    l_plan = label(b4, '', 11, True, wraplength=740)
    l_plan.pack(anchor='w')
    l_plan2 = label(b4, '', 9, fg=MUTED, wraplength=740)
    l_plan2.pack(anchor='w', pady=(2, 4))
    l_alerts = label(b4, '', 10, fg=WARN, wraplength=740)
    l_alerts.pack(anchor='w', pady=(0, 4))
    # 20/11 (demande : « les réglages de la zone à poser au même endroit ») : cadre Placement de la copie
    place_fr = tk.Frame(b4, bg=CARD, highlightthickness=1, highlightbackground=EDGE, padx=10, pady=6)
    place_fr.pack(fill='x', pady=(0, 8))
    place_hdr = label(place_fr, '', 10, True, cursor='hand2')
    place_hdr.pack(anchor='w', fill='x')
    place_ouvert = {'v': False}            # 21/11 : replié à l'ouverture (la vue 3D Edge a son menu)

    def plier_placement(ouvrir=None):
        place_ouvert['v'] = (not place_ouvert['v']) if ouvrir is None else ouvrir
        place_hdr.config(text=('▾' if place_ouvert['v'] else '▸') + '  📐  Placement de la copie' +
                         ('' if place_ouvert['v'] else '   (clic pour afficher — aussi dans le menu de la vue 3D)'),
                         fg=INK if place_ouvert['v'] else MUTED)
        if place_ouvert['v']:
            place_fr.pack_propagate(True)
            place_fr.config(height=0)
        else:
            place_fr.update_idletasks()
            place_fr.pack_propagate(False)
            place_fr.config(height=place_hdr.winfo_reqheight() + 2 * 6 + 2)
    place_hdr.bind('<Button-1>', lambda e: plier_placement())
    root._plier_placement = (plier_placement, place_ouvert)   # tests invisibles
    rr = tk.Frame(place_fr, bg=CARD)
    rr.pack(fill='x', pady=(4, 2))
    label(rr, 'Rotation :', 10, True).pack(side='left', padx=(0, 8))
    seg_rot = segmented(rr, [(d, f'{d}°') for d in (0, 90, 180, 270)], rot, rot_changed)
    seg_rot.pack(side='left')
    for d_, b_ in seg_rot.btns.items():
        add_tip(b_, text=f"Tourne le bâtiment ({d_}° dans le sens horaire, vu du dessus) : sa façade (côté avant) "
                         "pointe vers la flèche, telle que tu la vois dans la vue 3D en dessous. Les flèches suivent "
                         "la vue si tu la tournes (⟲ ⟳).")
    maj_fleches_rot()
    label(rr, '  (flèche = façade, vue 3D)', 9, fg=MUTED).pack(side='left')
    rr2 = tk.Frame(place_fr, bg=CARD)                  # « Bloc destination = » sur sa propre ligne
    rr2.pack(fill='x', pady=(2, 2))
    ANCRES = [("Bloc d'ancrage du plan (comme avant)", None), ('Centre', (0, 0)),
              ("Milieu de l'avant (façade)", (1, 0)), ("Milieu de l'arrière", (-1, 0)),
              ('Milieu du côté gauche', (0, -1)), ('Milieu du côté droit', (0, 1)),
              ('Coin avant gauche', (1, -1)), ('Coin avant droit', (1, 1)),
              ('Coin arrière gauche', (-1, -1)), ('Coin arrière droit', (-1, 1)),
              (ANCRE_VUE, 'vue')]
    ancre_var = tk.StringVar(value="Milieu de l'arrière")      # 20/11 : par défaut
    accroche_vue = {'p': None}    # copie d'un cadre (pas de fichier plan) : bloc choisi, gardé pour la séance

    def ancre_moteur():
        """valeur de engine.ancre pour le choix affiché ; « 🎯 » : le bloc choisi dans la vue 3D pour CE plan"""
        a_ = dict(ANCRES)[ancre_var.get()]
        if a_ != 'vue':
            return a_
        if engine.paste_plan:
            return plans.accroche_de(engine.paste_plan)
        return {'bloc': list(accroche_vue['p'])} if accroche_vue['p'] else None

    def ancre_changed(*_a):
        engine.ancre = ancre_moteur()
        if dict(ANCRES)[ancre_var.get()] == 'vue' and engine.ancre is None:
            log("🎯 aucun bloc choisi pour ce plan : clique 🎯 dans la vue 3D puis sur un bloc du plan "
                "(en attendant : bloc d'ancrage du plan)")
        recalcul_vu['v'] = True
        log(f'point posé sur le bloc destination : {ancre_var.get()} : nouveau calcul de la copie…')
        reanalyse()
    label(rr2, 'Bloc destination =', 10, True).pack(side='left')
    om = tk.OptionMenu(rr2, ancre_var, *[a_ for a_, _ in ANCRES], command=ancre_changed)
    om.config(bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK, relief='flat', highlightthickness=0,
              font=(FONT, 9), cursor='hand2')
    om['menu'].config(bg=FIELD, fg=INK, font=(FONT, 9))
    om.pack(side='left', padx=(4, 0))
    add_tip(om, text="Quel point de la copie se pose sur ton bloc destination : le bloc d'ancrage (comme avant), le "
                     "centre, le milieu d'un côté ou un coin (avant = façade ; gauche / droite vues face à la façade). "
                     "La copie garde le bas au niveau du bloc. « Recoller au même endroit » n'en tient pas compte. "
                     "« 🎯 Bloc choisi dans la vue 3D » : clique 🎯 dans la vue 3D puis sur un bloc du plan ; ce bloc "
                     "se pose sur le bloc destination (gardé pour ce plan, aussi dans le menu en jeu F7).")
    # ---- (3) aperçu vu du dessus : repliable, replié par défaut (la vue 3D suffit le plus souvent)
    prev_vis = {'on': False}

    def basculer_prev():
        prev_vis['on'] = not prev_vis['on']
        if prev_vis['on']:
            prev.pack(fill='x', pady=(0, 8), after=b_prev)
            drawn['id'] = None                      # redessiné au prochain rafraîchissement
            if engine.plan and engine.plan.get('preview'):
                draw_preview(engine.plan['preview'])
                drawn['id'] = id(engine.plan)
        else:
            prev.pack_forget()
        b_prev.config(text=('▾' if prev_vis['on'] else '▸') + '  Aperçu vu du dessus (2D)')
    b_prev = tk.Button(b4, text='▸  Aperçu vu du dessus (2D)', command=basculer_prev, font=(FONT, 9, 'bold'),
                       fg=INK, bg=CARD, activebackground=CARD, activeforeground=INK, relief='flat', bd=0,
                       cursor='hand2', anchor='w')
    b_prev.pack(anchor='w', pady=(0, 4))
    prev = tk.Canvas(b4, height=180, bg='#1f232a', highlightthickness=1, highlightbackground=EDGE)
    drawn = {'id': None}

    def draw_preview(pv):
        """aperçu vu du dessus, tourné pour que la façade du bâtiment soit EN BAS (comme si tu étais devant) :
        gauche / droite / avant / arrière de l'aperçu = boutons « Ajuster la position » ; un panneau par base"""
        prev.delete('all')
        m_rot = (2 - engine.rotation) % 4      # façade (avant) -> bas de l'écran

        def rc(lo, hi):
            """boîte (voxels lo..hi inclus) -> (xmin, zmin, xmax, zmax) continue, tournée"""
            pts = [tourner_2d(x, z, m_rot) for x in (lo[0], hi[0] + 1) for z in (lo[2], hi[2] + 1)]
            return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
        W = max(prev.winfo_width(), 700)
        H = 180
        if pv['src'] is None:            # plan collé : pas d'original dans ce monde
            pv = dict(pv, src=pv['dst'], plan_only=True)
        (s_lo, s_hi), (d_lo, d_hi) = pv['src'], pv['dst']

        def zone_of(lo, hi):
            for name, mn, mx in pv['zones']:
                if mn[0] <= lo[0] and hi[0] < mx[0] and mn[2] <= lo[2] and hi[2] < mx[2]:
                    return name, mn, mx
            return None
        zs = zone_of(s_lo, s_hi)
        db = pv.get('dest_block')
        zd = zone_of(db, db) if db else zone_of(d_lo, d_hi)
        same = zs is not None and zd is not None and zs[0] == zd[0]
        if pv.get('plan_only'):
            zs = zd
            same = True
        panels = [('Plan collé', zd, False, True)] if pv.get('plan_only') else \
                 [('Original et copie', zs, True, True)] if same else \
                 [('Original', zs, True, False), ('Copie', zd, False, True)]
        pw = W / len(panels)
        for i, (title, z, show_s, show_d) in enumerate(panels):
            x0 = i * pw
            boxes = []
            if show_s:
                boxes.append((s_lo, s_hi))
            if show_d:
                boxes.append((d_lo, d_hi))
            if z:
                boxes.append((z[1], tuple(c - 1 for c in z[2])))
            rcs = [rc(lo_, hi_) for lo_, hi_ in boxes]
            minx = min(r[0] for r in rcs) - 4
            maxx = max(r[2] for r in rcs) + 4
            minz = min(r[1] for r in rcs) - 4
            maxz = max(r[3] for r in rcs) + 4
            sc = min((pw - 30) / (maxx - minx), (H - 40) / (maxz - minz))
            ox = x0 + (pw - (maxx - minx) * sc) / 2
            oy = 26 + (H - 34 - (maxz - minz) * sc) / 2

            def P(x, z):
                return ox + (x - minx) * sc, oy + (maxz - z) * sc

            def rect(lo, hi, **kw):
                r = rc(lo, hi)
                a = P(r[0], r[3])
                b = P(r[2], r[1])
                prev.create_rectangle(a[0], a[1], b[0], b[1], **kw)
            prev.create_text(x0 + 10, 12, text=title, anchor='w', fill=INK, font=(FONT, 9, 'bold'))
            if z:
                rect(z[1], tuple(c - 1 for c in z[2]), outline='#6b7380', dash=(4, 3), width=1)
                rz_ = rc(z[1], tuple(c - 1 for c in z[2]))
                prev.create_text(P(rz_[0], rz_[3])[0] + 4, P(rz_[0], rz_[3])[1] + 8, anchor='w',
                                 text='zone de la base', fill=MUTED, font=(FONT, 8))
            if show_s:
                rect(s_lo, s_hi, outline='#5fa8e8', fill='#2b4a66', width=2)
            if show_d and pv.get('error'):
                rect(d_lo, d_hi, outline=BAD, fill='#4a2a2a', width=2)
                if z:   # partie dans la zone, plus claire
                    ilo = (max(d_lo[0], z[1][0]), d_lo[1], max(d_lo[2], z[1][2]))
                    ihi = (min(d_hi[0], z[2][0] - 1), d_hi[1], min(d_hi[2], z[2][2] - 1))
                    if ilo[0] <= ihi[0] and ilo[2] <= ihi[2]:
                        rect(ilo, ihi, outline='', fill='#3a4a3a')
                if db:
                    rect(db, (db[0] + 1, db[1], db[2] + 1), outline='white', fill='white')
            elif show_d:
                rect(d_lo, d_hi, outline='#6fcf75', fill='#2d5236', width=2)
                for (x, zz) in pv['over']:
                    rect((x, 0, zz), (x + 1, 0, zz + 1), outline='', fill=BAD)
            # repères : avant (façade) en bas, gauche / droite ; petite flèche du nord
            nx, ny = x0 + pw - 22, 40
            ndx, ndz = tourner_2d(0, 1, m_rot)
            prev.create_line(nx - ndx * 9, ny + ndz * 9, nx + ndx * 9, ny - ndz * 9, arrow='last', fill=MUTED,
                             width=2)
            prev.create_text(nx + ndx * 17, ny - ndz * 17, text='N', fill=MUTED, font=(FONT, 8, 'bold'))
            if show_d:
                prev.create_text(x0 + pw / 2, H - 22, text='▼ avant (façade)', fill=ACCENT, font=(FONT, 8, 'bold'))
                prev.create_text(x0 + pw / 2, 26, text='▲ arrière', fill=MUTED, font=(FONT, 8))
                prev.create_text(x0 + 6, H / 2 + 6, text='◀ gauche', anchor='w', fill=MUTED, font=(FONT, 8))
                prev.create_text(x0 + pw - 6, H / 2 + 6, text='droite ▶', anchor='e', fill=MUTED, font=(FONT, 8))
        prev.create_text(W - 8, H - 8, anchor='se', fill=MUTED, font=(FONT, 8),
                         text=('bleu : original · rouge : copie qui DÉPASSE de la zone · blanc : bloc destination'
                               if pv.get('error') else
                               'bleu : original · vert : copie · rouge : construction existante écrasée'))

    v3 = {'model': None, 'k': 0, 'view': 0, 'title': '', 'key': None}
    integ = {'on': False, 'montree': False, 'demarrage': False, 'echec': ''}    # vue 3D intégrée (Edge, 21/11)
    v3row = tk.Frame(b4, bg=CARD)
    v3row.pack(fill='x', pady=(0, 4))
    label(v3row, 'Vue 3D :', 10, True).pack(side='left')
    iso = tk.Canvas(b4, height=440, bg='#1f232a', highlightthickness=1, highlightbackground=EDGE)
    zp_main = ZoomPan(iso, swallow_first=True)
    zp_main.redraw = lambda: draw3d()
    zp_key = {'k': None}
    root._debug_vue = {'v3': lambda: v3, 'zp': zp_main}     # tests invisibles : état de la vue 3D
    cut_var = tk.IntVar(value=0)

    around = tk.BooleanVar(value=True)
    reel_var = tk.BooleanVar(value=False)      # rendu réaliste (20/11 : décoché par défaut, plus fluide)

    def deplacement():
        """décalage (voxels) pas encore validé de la copie figée ; None s'il n'y a pas de copie figée"""
        p_ = engine.plan
        if not p_ or p_.get('scene') is None or 'decal' not in p_ or busy['v']:
            return None
        return tuple(a - b for a, b in zip(engine.offset, p_['decal']))

    def zone_copie():
        """(zone (nom, mn, mx) de la base, boîte décalée (lo, hi) en voxels, {côté: dépassement en m}) ou None"""
        p_ = engine.plan
        pv_ = (p_ or {}).get('preview') or (engine.error_preview if not p_ and engine.error_scene else None)
        if not pv_ or not pv_.get('zones'):
            return None
        d_ = deplacement() or (0, 0, 0)
        lo0, hi0 = pv_['dst']
        ref_ = pv_.get('dest_block') or lo0
        z_ = next(((n_, mn_, mx_) for n_, mn_, mx_ in pv_['zones']
                   if all(mn_[q] <= ref_[q] < mx_[q] for q in (0, 2))), None)
        if z_ is None:                           # bloc hors de toute zone : la zone la plus proche (si < 64 m)
            def ecart(zz):
                return max(max(zz[1][q] - ref_[q], 0, ref_[q] - zz[2][q] + 1) for q in (0, 2))
            z_ = min(pv_['zones'], key=ecart, default=None)
            if z_ is None or ecart(z_) > 128:
                return None
        lo_ = tuple(a + b for a, b in zip(lo0, d_))
        hi_ = tuple(a + b for a, b in zip(hi0, d_))
        # vraie limite = morceaux de monde (8 voxels) qui couvrent la zone : la copie y est acceptée
        mn_ = tuple(v // 8 * 8 for v in z_[1])
        mx_ = tuple(-(-v // 8) * 8 for v in z_[2])
        z_ = (z_[0], mn_, mx_)
        dx_ = {'ouest': mn_[0] - lo_[0], 'est': hi_[0] - (mx_[0] - 1), 'sud': mn_[2] - lo_[2],
               'nord': hi_[2] - (mx_[2] - 1), 'bas': mn_[1] - lo_[1], 'haut': hi_[1] - (mx_[1] - 1)}
        return z_, (lo_, hi_), {k_: v_ / 2 for k_, v_ in dx_.items() if v_ > 0}

    def cote_relatif(cote):
        """'est' / 'nord'… -> 'à droite', 'devant'… selon la rotation du bâtiment"""
        if cote in ('haut', 'bas'):
            return 'en haut' if cote == 'haut' else 'en bas'
        v_ = {'est': (1, 0), 'ouest': (-1, 0), 'nord': (0, 1), 'sud': (0, -1)}[cote]
        f_, r_ = reperes_batiment(engine.rotation)
        if v_ == f_:
            return "à l'avant"
        if v_ == (-f_[0], -f_[1]):
            return "à l'arrière"
        return 'à droite' if v_ == r_ else 'à gauche'

    MARQUEUR = '#ff3df5'                      # couleur du bloc destination dans la vue 3D (magenta)

    def marqueur_bloc(c0):
        """bloc destination (là où tombe le point d'ancrage) : cube de 1 m en magenta + mât de 12 m et losange,
        visible même caché par la copie (lignes dessinées par-dessus) ; reste en place quand on glisse la copie"""
        pv_ = ((engine.plan or {}).get('preview')
               or (engine.error_preview if not engine.plan and engine.error_scene else None) or {})
        db = pv_.get('dest_block')
        if c0 is None or not db:
            return []
        bx, by, bz = (db[q] / 2 - c0[q] for q in range(3))
        x0, y0, z0, x1, y1, z1 = bx - 0.25, by, bz - 0.25, bx + 0.75, by + 0.75, bz + 0.75   # 1 m autour du bloc
        aretes = []
        for y in (y0, y1):
            for (a, b), (c, d) in (((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)), ((x1, z1), (x0, z1)),
                                   ((x0, z1), (x0, z0))):
                aretes.append(((a, y, b), (c, y, d)))
        for a, b in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
            aretes.append(((a, y0, b), (a, y1, b)))
        xm, zm = bx + 0.25, bz + 0.25
        mat = ((xm, y1, zm), (xm, y1 + 12, zm))                               # mât pour le repérer de loin
        h = y1 + 12
        losange = [((xm - 1, h, zm), (xm, h + 1.2, zm)), ((xm, h + 1.2, zm), (xm + 1, h, zm)),
                   ((xm + 1, h, zm), (xm, h - 1.2, zm)), ((xm, h - 1.2, zm), (xm - 1, h, zm))]
        out_ = [(p1, p2, '#000000', 7, None) for p1, p2 in aretes + [mat] + losange]   # liseré sombre (contraste)
        out_ += [(p1, p2, MARQUEUR, 4, None) for p1, p2 in aretes + losange]
        out_.append((mat[0], mat[1], MARQUEUR, 3, None))
        return out_

    def lignes_scene(cu, sz):
        """limite de la zone de construction (orange, rouge si dépassée) + place de départ de la copie (gris)
        + bloc destination (magenta)"""
        c0 = getattr(cu, 'c0', None)
        zc = zone_copie()
        if c0 is None or zc is None:
            return marqueur_bloc(c0), None
        (_, mn_, mx_), (lo_, hi_), dep = zc
        sx_, sy_, sz_ = sz
        out_ = []

        def m(v, q):
            return v / 2 - c0[q]

        def rect(x1, z1, x2, z2, y, col, w, dash, clip=True):
            for (a, b), (c, d) in (((x1, z1), (x2, z1)), ((x2, z1), (x2, z2)), ((x2, z2), (x1, z2)),
                                   ((x1, z2), (x1, z1))):
                if clip:                       # segment parallèle à un axe : coupé au bord de la scène
                    if a == c:
                        if not 0 <= a <= sx_:
                            continue
                        b, d = max(0, min(b, d)), min(sz_, max(b, d))
                    else:
                        if not 0 <= b <= sz_:
                            continue
                        a, c = max(0, min(a, c)), min(sx_, max(a, c))
                    if a == c and b == d:
                        continue
                out_.append(((a, y, b), (c, y, d), col, w, dash))
        yb, yt = m(lo_[1], 1), m(hi_[1] + 1, 1)
        colz = BAD if dep else '#e8a33a'
        for y in (yb, yt):                     # limite de la zone : en bas et en haut de la copie
            rect(m(mn_[0], 0), m(mn_[2], 2), m(mx_[0], 0), m(mx_[2], 2), y, colz, 3 if y == yb else 1, None)
        d_ = deplacement()
        if d_ and any(d_):                     # place de départ (copie calculée)
            lo0, hi0 = engine.plan['preview']['dst']
            rect(m(lo0[0], 0), m(lo0[2], 2), m(hi0[0] + 1, 0), m(hi0[2] + 1, 2), m(lo0[1], 1), '#9aa1ad', 1,
                 (4, 3), clip=False)
        return out_ + marqueur_bloc(c0), dep

    def draw3d(*_a):
        if not v3['model']:
            iso.delete('all')
            zp_main.recenter()
            iso.create_text(max(iso.winfo_width(), 600) / 2, 135, fill=MUTED, font=(FONT, 9), tags=('placeholder',),
                            text='La vue 3D apparaîtra ici quand une copie sera prête '
                                 '(ou choisis un plan et clique « Coller ce plan »).')
            return
        if around.get() and v3.get('scene'):
            cu, en, sz = v3['scene']
        else:
            cu, en, sz = vue3d.cubes(v3['model'], v3['k'])
        if not with_obj.get():                     # 21/11 : « Meubles… » décoché -> aucun objet dans les vues
            en = []
        l_objs.config(text=('Objets : ' + vue3d.summary(en, engine.names)) if en else 'Aucun objet.')
        fill_icons(en)
        ymax = cut_var.get() or None
        cut_scale.config(to=sz[1])
        vk = v3.get('vue_key') or v3['key']      # même copie simplement décalée : la vue NE bouge PAS
        if zp_key['k'] != vk:                      # autre copie / autre plan : vue recentrée
            zp_key['k'] = vk
            zp_main.recenter()
        iso.delete('placeholder')
        mv_, lig_ = None, []
        if around.get() and v3.get('scene') and (
                (engine.plan and v3.get('scene') is engine.plan.get('scene'))
                or (not engine.plan and engine.error_scene and v3.get('scene') is engine.error_scene[0])):
            d_ = deplacement()
            if d_ and any(d_):
                mv_ = tuple(v / 2 for v in d_)
            lig_, _ = lignes_scene(cu, sz)
        if integ['montree']:                     # vue intégrée (carte graphique) affichée : rien à dessiner ici
            return
        zp_main.view.set_scene(cu, en, sz, view=v3['view'], y_max=ymax, keep_view=True, title=v3['title'],
                               names=engine.names, on_click=name_object,
                               realiste=reel_var.get() and not mv_,    # copie déplacée : cubes, instantané
                               move=mv_, lignes=lig_,
                               legend='molette : zoom · glisser : déplacer la vue (✋ ou Ctrl : la copie) · '
                                      'clic droit glissé : tourner / incliner · '
                                      'magenta : bloc destination · survol : détails · clic : '
                                      "nommer ce type d'objet · orange rangement, bleu artisanat, violet lits, "
                                      'jaune éclairage, vert mobilier')

    def name_object(info):
        if zp_main.dragged():                    # c'était un glisser, pas un clic
            return
        cur = engine.names.get(info['tpl'], '')
        nm = simpledialog.askstring('Nommer ce type d\'objet',
                                    f'Nom pour tous les objets de ce type ({vue3d.entity_label(info, engine.names)}) :\n'
                                    '(vide = enlever le nom)', initialvalue=cur, parent=root)
        if nm is None:
            return
        engine.set_name(info['tpl'], nm.strip())
        draw3d()

    def turn(d):
        v3['view'] = (v3['view'] + d) % 4
        maj_fleches_rot()
        draw3d()
    zp_main.on_turn = turn

    web_job = {'actif': False}

    def open_browser():
        # 20/11 (demande : « je ne vois rien pour changer la place ») : copie prête (ou tentative) -> vue RELIÉE
        # (placement dans la page) ; sinon (aperçu d'un plan seul) : page simple comme avant
        if scene_courante()[0] is not None:
            ouvrir_lien()
            return
        if not v3['model']:
            messagebox.showinfo('Vue 3D', 'Rien à afficher pour l\'instant.')
            return
        if web_job['actif']:
            return
        os.makedirs(os.path.join(engine.work, 'vue3d'), exist_ok=True)
        path = os.path.join(engine.work, 'vue3d', 'vue3d.html')
        scene_, model_, k_, titre_ = (v3['scene'] if around.get() and v3.get('scene') else None), v3['model'],             v3['k'], v3['title']
        names_ = dict(engine.names)
        res = {}

        def travail():          # page générée HORS du fil de l'interface (l'appli reste réactive)
            try:
                if scene_ is not None:
                    vue3d.write_html_scene(scene_, path, titre_ or 'Copie', names=names_)
                else:
                    vue3d.write_html(model_, k_, path, title=titre_ or None, names=names_)
                res['ok'] = True
            except Exception as ex:
                res['err'] = repr(ex)

        def suivre():
            if th.is_alive():
                root.after(150, suivre)
                return
            web_job['actif'] = False
            b_web.config(text='🌐  Vue interactive (navigateur)')
            if res.get('ok'):
                os.startfile(path)
            else:
                messagebox.showerror('Vue 3D', "La vue interactive n'a pas pu être préparée :\n" + res.get('err', '?'))
        import threading
        web_job['actif'] = True
        b_web.config(text='⏳  Préparation de la vue…')
        th = threading.Thread(target=travail, daemon=True)
        th.start()
        root.after(150, suivre)
    for txt_, d in (('⟲', -1), ('⟳', 1)):
        tk.Button(v3row, text=txt_, command=lambda d=d: turn(d), font=(FONT, 11, 'bold'), width=3, relief='flat',
                  bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK, cursor='hand2').pack(side='left',
                                                                                                    padx=(6, 0))
    label(v3row, '   coupe :', 9, fg=MUTED).pack(side='left')
    cut_scale = tk.Scale(v3row, from_=0, to=10, orient='horizontal', variable=cut_var, command=draw3d,
                         showvalue=False, length=140, bg=CARD, fg=INK, troughcolor=FIELD, highlightthickness=0,
                         sliderrelief='flat', activebackground=ACCENT)
    cut_scale.pack(side='left')
    label(v3row, '(0 = tout)', 8, fg=MUTED).pack(side='left')
    for txt_, f_ in (('＋', 1.5), ('－', 1 / 1.5)):
        tk.Button(v3row, text=txt_, command=lambda f_=f_: zp_main.zoom_button(f_), font=(FONT, 11, 'bold'), width=3,
                  relief='flat', bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK,
                  cursor='hand2').pack(side='left', padx=(6, 0))
    tk.Button(v3row, text='⌂', command=zp_main.reset, font=(FONT, 11, 'bold'), width=3, relief='flat', bg=FIELD,
              fg=INK, activebackground=EDGE, activeforeground=INK, cursor='hand2').pack(side='left', padx=(8, 0))
    v3row2 = tk.Frame(b4, bg=CARD)                     # boutons « navigateur » sur leur propre ligne
    v3row2.pack(fill='x', pady=(0, 4), after=v3row)
    b_web = button(v3row2, '🌐  Vue interactive (navigateur)', open_browser, '#5a606b', 9)
    b_web.pack(side='left')
    # décalage de la copie par rapport au bloc destination posé en jeu
    orow = tk.Frame(place_fr, bg=CARD)
    orow.pack(fill='x', pady=(2, 2))
    orow2 = tk.Frame(place_fr, bg=CARD)                # ✋ Déplacer, ✔ Valider, texte du décalage
    orow2.pack(fill='x', pady=(2, 2))
    label(orow, 'Ajuster :', 10, True).pack(side='left')
    off_job = {'id': None}
    def off_text():
        """décalage dit par rapport au bâtiment (avant = façade, droite = ta droite devant la façade)"""
        if not any(engine.offset):
            return 'au bloc posé en jeu'
        (fx, fz), (rx, rz) = reperes_batiment(engine.rotation)
        ox_, oy_, oz_ = engine.offset
        av, dr, dy = (ox_ * fx + oz_ * fz) / 2, (ox_ * rx + oz_ * rz) / 2, oy_ / 2
        parts = []
        if av:
            parts.append(f'{abs(av):g} m ' + ("vers l'avant" if av > 0 else "vers l'arrière"))
        if dr:
            parts.append(f'{abs(dr):g} m ' + ('à droite' if dr > 0 else 'à gauche'))
        if dy:
            parts.append(f'{abs(dy):g} m {"plus haut" if dy > 0 else "plus bas"}')
        return 'décalage : ' + ', '.join(parts)
    l_off = label(orow2, '', 9, fg=MUTED)

    def nudge(sens, step, ev=None):
        """sens : 'avant', 'droite', 'haut' (step +1 / -1) ou None = retour au bloc posé"""
        if engine.last_data is None or engine._offset_dest is None:
            l_off.config(text='pose d\'abord le bloc destination en jeu', fg=WARN)
            return 'break'
        if ev is not None and (ev.state & 0x1):          # Maj : 1 m au lieu d'un demi-mètre
            step *= 2
        if sens is None:
            engine.offset = [0, 0, 0]
        elif sens == 'haut':
            engine.offset[1] += step
        else:
            f_, r_ = reperes_batiment(engine.rotation)
            dx_, dz_ = f_ if sens == 'avant' else r_
            engine.offset[0] += dx_ * step
            engine.offset[2] += dz_ * step
        if deplacement() is not None:                    # copie figée : on la déplace, aucun calcul
            maj_figee()
            return 'break'
        l_off.config(text=off_text() + '   (calcul…)', fg=ACCENT)
        if off_job['id']:
            root.after_cancel(off_job['id'])

        def go():
            off_job['id'] = None
            log(f'position ajustée : {off_text()} : nouveau calcul de la copie…')
            reanalyse()
        off_job['id'] = root.after(450, go)          # on attend la fin des clics avant de recalculer
        return 'break'
    for txt_, axis, step in (('◀ Gauche', 'droite', -1), ('Droite ▶', 'droite', 1), ('▲ Arrière', 'avant', -1),
                             ('▼ Avant', 'avant', 1), ('⤒ Monter', 'haut', 1), ('⤓ Descendre', 'haut', -1)):
        b_ = tk.Button(orow, text=txt_, font=(FONT, 9, 'bold'), fg='white', bg='#3d4554', activebackground=ACCENT,
                       activeforeground='white', relief='flat', bd=0, padx=8, pady=3, cursor='hand2')
        b_.bind('<ButtonRelease-1>', lambda ev, a=axis, st=step: nudge(a, st, ev))
        b_.pack(side='left', padx=2)
    tk.Button(orow, text='⟲ Au bloc posé', font=(FONT, 9), fg=INK, bg=CARD, activebackground=CARD, relief='flat',
              bd=0, padx=6, cursor='hand2', command=lambda: nudge(None, 0)).pack(side='left', padx=(6, 0))
    mode_dep = tk.BooleanVar(value=False)        # True : clic gauche glissé dans la vue 3D = déplacer la copie

    def peindre_mode_dep():
        on = mode_dep.get()
        b_dep.config(text='✋ Déplacer à la souris : OUI' if on else '✋ Déplacer à la souris',
                     bg=ACCENT if on else '#3d4554')
        iso.config(cursor='fleur' if on else '')

    def basculer_dep():
        if not mode_dep.get() and deplacement() is None:
            l_off.config(text="d'abord une copie prête (bloc destination posé ou choisi)", fg=WARN)
            return
        mode_dep.set(not mode_dep.get())
        peindre_mode_dep()
    b_dep = tk.Button(orow2, text='✋ Déplacer à la souris', font=(FONT, 9, 'bold'), fg='white', bg='#3d4554',
                      activebackground=ACCENT, activeforeground='white', relief='flat', bd=0, padx=8, pady=3,
                      cursor='hand2', command=basculer_dep)
    b_dep.pack(side='left')
    add_tip(b_dep, text="Allumé : dans la vue 3D, le clic gauche glissé DÉPLACE LA COPIE au sol (par 50 cm) ; "
                        "éteint : il déplace la vue. Raccourci sans le bouton : Ctrl + glisser. Ensuite « ✔ Valider "
                        "la position ». Le bloc destination (magenta) reste en place.")

    def valider():
        recalcul_vu['v'] = True
        b_valid.pack_forget()
        log(f'position validée : {off_text()} : nouveau calcul de la copie…')
        l_off.config(text=off_text() + '   (calcul…)', fg=ACCENT)
        reanalyse()
    b_valid = tk.Button(orow2, text='✔ Valider la position', font=(FONT, 9, 'bold'), fg='white', bg=OKBTN,
                        activebackground=ACCENT, activeforeground='white', relief='flat', bd=0, padx=8, pady=3,
                        cursor='hand2', command=valider)
    l_off.pack(side='left', padx=8)
    l_zone = label(place_fr, '', 9, fg=MUTED, wraplength=760)
    l_zone.pack(anchor='w', after=orow2)

    def texte_zone():
        zc = zone_copie()
        if zc is None:
            return '', MUTED
        dep = zc[2]
        if dep:
            return ('⛔ La copie DÉPASSE de la zone de construction de la base (ligne rouge) : '
                    + ', '.join(f'{v:g} m {cote_relatif(k)}' for k, v in dep.items())
                    + '. Ramène-la avant de valider.'), BAD
        (_, mn_, mx_), (lo_, hi_), _ = zc
        marge = min(lo_[0] - mn_[0], (mx_[0] - 1) - hi_[0], lo_[2] - mn_[2], (mx_[2] - 1) - hi_[2]) / 2
        return (f'Dans la zone de construction ✔ (ligne orange dans la vue 3D ; marge la plus petite : {marge:g} m)',
                OK)

    def maj_figee():
        """copie figée déplacée : vue 3D + aperçu redessinés tout de suite ; « Valider » refait le vrai calcul"""
        d_ = deplacement()
        moving = bool(d_ and any(d_))
        zp_main.view.rapide()                    # image immédiate ; tri exact + scène entière 0,5 s après
        draw3d()
        p_ = engine.plan
        if p_ and p_.get('preview'):
            pv_ = dict(p_['preview'])
            if moving:
                lo0, hi0 = pv_['dst']
                pv_['dst'] = (tuple(a + b for a, b in zip(lo0, d_)), tuple(a + b for a, b in zip(hi0, d_)))
                pv_['over'] = []                 # constructions écrasées : connues après « Valider »
                zc = zone_copie()
                if zc and zc[2]:
                    pv_['error'] = True
                    pv_.setdefault('dest_block', None)
            draw_preview(pv_)
            drawn['id'] = id(p_)                 # le rafraîchissement ne remet pas l'aperçu non décalé
        t_, c_ = texte_zone()
        l_zone.config(text=t_, fg=c_)
        if moving:
            l_off.config(text=off_text() + '   — pas encore validé', fg=WARN)
            if not b_valid.winfo_ismapped():
                b_valid.pack(side='left', padx=(8, 0), before=l_off)
        else:
            l_off.config(text=off_text(), fg=MUTED)
            b_valid.pack_forget()
    glis = {'xy': None, 'off': None, 'base': None, 'job': None}

    def sol_vers_scene(v_, ex, ey, y_):
        """point du canevas -> (x, z) de la scène (m) sur le plan horizontal de hauteur y_ (vue localement linéaire)"""
        cx_, cz_ = v_.size[0] / 2, v_.size[2] / 2
        p0, pe, pn = v_.proj(cx_, y_, cz_), v_.proj(cx_ + 1, y_, cz_), v_.proj(cx_, y_, cz_ + 1)
        E, N = (pe[0] - p0[0], pe[1] - p0[1]), (pn[0] - p0[0], pn[1] - p0[1])
        det = E[0] * N[1] - E[1] * N[0]
        if abs(det) < 1e-9:
            return None, (E, N, det)
        dx, dy = ex - p0[0], ey - p0[1]
        return (cx_ + (dx * N[1] - dy * N[0]) / det, cz_ + (E[0] * dy - E[1] * dx) / det), (E, N, det)

    def drag_copy(e, phase):
        """glisser commencé SUR la copie figée (ou Ctrl + glisser) : la copie suit la souris au sol (pas de 0,5 m),
        sans calcul ; « ✔ Valider la position » refait ensuite le vrai calcul"""
        v_ = zp_main.view
        if phase == 'down':
            glis['xy'] = None
            p_ = engine.plan
            if (deplacement() is None or not v_.k or not around.get() or not v3.get('scene')
                    or v3.get('scene') is not p_.get('scene')):
                return False
            cu = v3['scene'][0]
            c0 = getattr(cu, 'c0', None)
            if c0 is None:
                return False
            d_ = deplacement()
            lo0, hi0 = p_['preview']['dst']
            lo_ = [(a + b) / 2 - c for a, b, c in zip(lo0, d_, c0)]
            hi_ = [(a + b + 1) / 2 - c for a, b, c in zip(hi0, d_, c0)]
            ex, ey = iso.canvasx(e.x), iso.canvasy(e.y)
            # 20/11 (demande : « le clic gauche sert déjà à déplacer la vue ») : la copie ne se glisse QUE en mode
            # « ✋ Déplacer la copie » (bouton) ou avec Ctrl ; sinon le clic gauche déplace toujours la vue
            if not (mode_dep.get() or e.state & 0x4):
                return False
            _, base = sol_vers_scene(v_, ex, ey, lo_[1])
            if abs(base[2]) < 1e-9:
                return False
            glis.update(xy=(e.x, e.y), off=list(engine.offset), base=base)
            iso.config(cursor='fleur')
            return True
        if glis['xy'] is None:
            return
        if phase == 'move':
            (E, N, det), (x0, y0) = glis['base'], glis['xy']
            dx, dy = e.x - x0, e.y - y0
            a_, b_ = (dx * N[1] - dy * N[0]) / det, (E[0] * dy - E[1] * dx) / det    # m vers l'est, vers le nord
            new = [glis['off'][0] + round(2 * a_), glis['off'][1], glis['off'][2] + round(2 * b_)]
            if new != engine.offset:
                engine.offset = new
                if glis['job'] is None:                   # une image toutes les 50 ms au plus
                    def go():
                        glis['job'] = None
                        maj_figee()
                    glis['job'] = root.after(50, go)
            return
        glis['xy'] = None                                 # 'up'
        iso.config(cursor='fleur' if mode_dep.get() else '')
        if glis['job'] is not None:
            root.after_cancel(glis['job'])
            glis['job'] = None
        maj_figee()
        log(f'copie glissée à la souris : {off_text()} (pas encore validé)')
    zp_main.drag_copy = drag_copy

    # ---------------------------------------------------------- vue 3D RELIÉE (navigateur, carte graphique)
    # 20/11 (demande : « une vraie solution » pour la fluidité) : la page three.js de la copie, servie en local
    # (tools/vue_lien.py) ; la copie y bouge tout de suite ; ses boutons appellent nudge / rot / ancre / valider.
    import vue_lien
    lien = vue_lien.Lien(engine.work, log=lambda m_: q.put(('log', m_)))

    def page_ailleurs(scene_, chemin_, titre_, noms_, extra_):
        try:
            calc_page.appeler('page', scene_, chemin_, titre_, noms_, extra_)
        except calc_3d.Echec as ex_:
            q.put(('log', f'page 3D à part impossible, faite ici : {ex_}'))
            import vue3d
            vue3d.write_html_scene(scene_, chemin_, titre_, names=noms_, extra=extra_)

    def scene_ailleurs(monde_, t_, modele_, decal_):
        try:
            return calc_scene.appeler('scene', monde_, t_, modele_, decal_)
        except calc_3d.Annule:
            return None
        except Exception as ex_:
            q.put(('log', f'calcul 3D à part impossible, fait ici : {ex_}'))
            return engine.make_scene(monde_, t_, modele_, decal_)
    if os.environ.get('COMPAGNON_SANS_PROCESSUS') != '1':
        lien.ecrire, engine.scene_ailleurs = page_ailleurs, scene_ailleurs
    lien_c = {'n': 0, 'actif': False}
    CARDINAL = {(0, 1): 'nord', (1, 0): 'est', (0, -1): 'sud', (-1, 0): 'ouest'}
    # 27/11 (demande : « je vois la maison, mais pas les alentours ; il faudrait les voir quand je fais F6 ») : plan
    # qui SUIT LA VISÉE en jeu -> quand le fantôme est figé (F6) ou immobile (VISEE_ARRET s), la vue 3D montre le plan
    # à SA place avec le terrain / les constructions autour (sauvegarde lue), calculé dans un fil, une fois par place.
    # En mouvement : la dernière scène reste affichée (pas de recalcul ni de rechargement de la page).
    VISEE_ARRET = 1.2
    visee_sc = {'mt': None, 'j': None, 'cle': None, 'sc': None, 'calc': None, 'pl': (None, None, None), 'titre': ''}

    def scene_visee():
        """(scène, titre) du plan suivi à la place du fantôme, avec alentours ; (None, '') sinon"""
        import time
        der_ = fantome_etat['dernier'] or {}
        chemin_ = engine.paste_plan
        if (not chemin_ or not der_.get('suivre_apercu') or der_.get('plan_file') != os.path.basename(chemin_)
                or der_.get('copie') or plan_masque['v']):
            visee_sc.update(cle=None, sc=None)
            return None, ''
        f_ = os.path.join(engine.work, 'fantome_apercu.json')
        try:
            mt_ = os.path.getmtime(f_)
            if mt_ != visee_sc['mt']:
                import json as _js
                with open(f_, encoding='utf-8') as fh_:
                    visee_sc['j'] = _js.load(fh_)
                visee_sc['mt'] = mt_
        except (OSError, ValueError):
            return (visee_sc['sc'], visee_sc['titre']) if visee_sc['sc'] else (None, '')
        j_ = visee_sc['j'] or {}
        if (j_.get('dest') and j_.get('k') is not None and j_.get('plan_file') == os.path.basename(chemin_)
                and time.time() - visee_sc['mt'] >= (0.5 if j_.get('fige') else VISEE_ARRET)):   # F7, flèches : 0,5 s
            mw_ = getattr(engine, '_monde_cache', None)
            cle_ = (chemin_, tuple(int(v) for v in j_['dest']), int(j_['k']) % 4, bool(with_obj.get()),
                    id(mw_[1]) if mw_ else id(engine.last_data))
            # 22/12 : UN seul calcul à la fois (visée qui bouge : jusqu'à 7 fils empilés, fenêtre figée) ; la
            # place la plus récente est calculée au tour suivant
            if cle_ != visee_sc['cle'] and visee_sc['calc'] is None and (mw_ or engine.last_data is not None):
                visee_sc['calc'] = cle_

                def calcul(cle_=cle_, mw_=mw_, fige_=bool(j_.get('fige'))):
                    try:
                        t0_ = time.time()
                        mtp_ = os.path.getmtime(chemin_)
                        if visee_sc['pl'][:2] != (chemin_, mtp_):
                            visee_sc['pl'] = (chemin_, mtp_, plans.load(chemin_))
                        pl_ = visee_sc['pl'][2]
                        w_ = mw_[1] if mw_ else copier.World(engine.last_data)
                        tt_ = plans.transform_for(pl_, cle_[1], cle_[2])
                        try:                 # 22/12 : hors de la fenêtre (touches lentes pendant le calcul)
                            sc_, tt_ = calc_scene.appeler('visee', w_.data, chemin_, cle_[1], cle_[2])
                        except calc_3d.Annule:
                            return
                        except calc_3d.Echec as ex_:
                            q.put(('log', f'calcul 3D à part impossible, fait ici : {ex_}'))
                            sc_ = engine.make_scene_tentee(w_, tt_, pl_)
                        if sc_:
                            sc_[0]._visee_t = tt_
                            visee_sc.update(cle=cle_, sc=sc_, titre=f'Plan « {pl_["name"]} » à la visée '
                                            + ('(figé)' if fige_ else '(arrêt)') + f' — rotation {90 * cle_[2]}°')
                            q.put(('log', f'vue 3D : plan à la visée avec ses alentours ({time.time() - t0_:.1f} s)'))
                    except Exception:
                        q.put(('log', 'vue 3D (alentours de la visée) : ' + traceback.format_exc()))
                    finally:
                        visee_sc['calc'] = None
                threading.Thread(target=calcul, daemon=True).start()
        if visee_sc['sc'] and visee_sc['cle'] and visee_sc['cle'][0] == chemin_:
            return visee_sc['sc'], visee_sc['titre']
        return None, ''

    def scene_courante():
        sv_ = scene_visee()
        if sv_[0] is not None:
            return sv_
        p_ = engine.plan
        if not p_ and busy['v']:
            # 21/11 (demande : la vue se rechargeait à chaque sauvegarde) : pendant l'analyse d'une sauvegarde la copie
            # est remise à None ; on garde l'ancienne affichée (⏳) au lieu de masquer puis réafficher la vue
            p_ = getattr(engine, '_ancien_plan', None)
        if p_ and p_.get('scene'):
            return p_['scene'], ((f'Plan « {p_["plan_name"]} »' if p_.get('plan_name') else 'Copie')
                                 + f' — rotation {90 * p_["rotation"]}°')
        if not p_ and engine.error_scene:
            es_ = engine.error_scene
            return es_[0], f'Plan « {es_[3]} » — ✖ IMPOSSIBLE ICI (hors zone en rouge)'
        # 21/11 (demande : « on passe tout par Edge ») : l'aperçu 3D d'un plan choisi passe aussi par la vue reliée
        if not p_ and v3.get('model') and isinstance(v3.get('key'), tuple) and v3['key'][0] == 'plan':
            ck = (v3['key'], v3['k'])
            if v3.get('_lien_apercu', (None,))[0] != ck:
                if busy['v']:       # 26/11 : pendant une analyse, l'aperçu déjà prêt reste affiché (plus de clignotement)
                    if v3.get('_lien_apercu'):
                        return v3['_lien_apercu'][1], v3.get('title') or 'Aperçu du plan'
                    return None, ''
                # 22/11 (demande : pas les vraies textures) : GUID des matériaux -> textures du jeu dans la page
                sc_ = vue3d.cubes(v3['model'], v3['k'], with_mat=True)
                try:
                    sc_[0]._apercu_plan = True
                except AttributeError:
                    return None, ''
                v3['_lien_apercu'] = (ck, sc_)
            return v3['_lien_apercu'][1], v3.get('title') or 'Aperçu du plan'
        return None, ''

    def texte_accroche():
        a_ = ancre_moteur() if dict(ANCRES)[ancre_var.get()] == 'vue' else None
        if a_:
            return (f"🎯 bloc choisi : {a_['bloc'][0] / 2:g} m × {a_['bloc'][2] / 2:g} m du coin du plan, "
                    f"hauteur {a_['bloc'][1] / 2:g} m")
        if engine.paste_plan and plans.accroche_de(engine.paste_plan):
            return '🎯 un bloc est déjà choisi pour ce plan'
        return ''

    def choisir_accroche(pm):
        """22/11 : bloc cliqué dans la vue 3D (point en m, repère de la scène, AVANT décalage de la copie)
        -> voxel du plan (relatif au coin min du cadre non tourné) ; gardé pour ce plan ; « Bloc destination = 🎯 »"""
        if len(pm) != 3:
            return
        sc_, _t = scene_courante()
        if not sc_:
            return
        cu_ = sc_[0]
        if getattr(cu_, '_apercu_plan', False):          # aperçu du plan (pas de copie) : repère du plan tourné
            chemin_ = v3['key'][1]
            pv_ = plans.voxel_plein(v3['model'], vue3d.voxel_apercu(v3['model'], v3['k'], pm))
        elif getattr(cu_, '_visee_t', None) is not None:  # 27/11 : plan à la visée (scène avec alentours)
            v_ = tuple(int(math.floor(2 * (c + o))) for c, o in zip(pm, cu_.c0))
            pv_ = plans.cadre_inverse(cu_._visee_t, v_)
            try:
                pv_ = plans.voxel_plein(visee_sc['pl'][2], pv_)
            except Exception:
                pass
            chemin_ = engine.paste_plan
        else:
            p_ = engine.plan
            c0_ = getattr(cu_, 'c0', None)
            if not p_ or not p_.get('t') or c0_ is None:
                return
            v_ = tuple(int(math.floor(2 * (c + o))) for c, o in zip(pm, c0_))
            pv_ = plans.cadre_inverse(p_['t'], v_)
            if p_.get('model'):
                try:
                    pv_ = plans.voxel_plein(p_['model'], pv_)
                except Exception:
                    pass
            chemin_ = engine.paste_plan
        fixer_accroche(pv_, chemin_)

    def fixer_accroche(pv_, chemin_, source='choisi dans la vue 3D'):
        """bloc d'accroche pv_ (voxel du plan) gardé pour ce plan (ou la séance) et « Bloc destination = 🎯 »"""
        if chemin_:
            try:
                plans.garder_accroche(chemin_, pv_)
            except OSError as ex:
                log(f'🎯 bloc choisi non enregistré : {ex}')
        else:
            accroche_vue['p'] = pv_
        log(f"🎯 bloc d'accroche {source} : {pv_[0] / 2:g} m × {pv_[2] / 2:g} m du coin du plan, "
            f"hauteur {pv_[1] / 2:g} m"
            + (f' (« {os.path.basename(chemin_)[:-7]} », gardé)' if chemin_ else ''))
        if ancre_var.get() != ANCRE_VUE:
            ancre_var.set(ANCRE_VUE)
        if engine.paste_plan == chemin_ or not chemin_:
            ancre_changed()

    def lien_action(a):
        k_ = a.get('a')
        if k_ == 'nudge' and a.get('sens') in ('avant', 'droite', 'haut'):
            nudge(a['sens'], max(-2, min(2, int(a.get('pas', 1)))))
        elif k_ == 'bloc':
            nudge(None, 0)
        elif k_ == 'decal':
            if deplacement() is not None:
                d_ = [int(v) for v in (a.get('d') or (0, 0, 0))][:3]
                engine.offset = [b_ + v for b_, v in zip(engine.plan['decal'], d_)]
                maj_figee()
        elif k_ == 'rot':
            kk = int(a.get('k', 0)) % 4
            if kk != engine.rotation:
                rot.set(90 * kk)
                rot_changed()
        elif k_ == 'ancre':
            nom_ = a.get('nom')
            if nom_ in dict(ANCRES) and nom_ != ancre_var.get():
                ancre_var.set(nom_)
                ancre_changed()
        elif k_ == 'accroche':                # 22/11 : 🎯 clic sur un bloc du plan dans la vue 3D
            choisir_accroche([float(v) for v in (a.get('p') or ())][:3])
        elif k_ == 'accroche_bloc':           # 22/11 : Maj + flèches / Maj + Pg↑ Pg↓ en jeu (fantôme)
            pv_ = [int(v) for v in (a.get('p') or ())][:3]
            if len(pv_) == 3:
                fixer_accroche(tuple(pv_), engine.paste_plan, 'changé en jeu')
        elif k_ == 'defiler':                 # molette sur la vue pas encore cliquée : la fenêtre défile
            n_ = float(a.get('n', 0))
            if n_:
                outer_canvas.yview_scroll(int(n_ / 100) or (1 if n_ > 0 else -1), 'units')
        elif k_ == 'valider':
            d_ = deplacement()
            if d_ and any(d_):
                valider()

    def lien_tick():
        try:
            while True:
                lien_action(lien.actions.get_nowait())
        except queue.Empty:
            pass
        except Exception:
            log('vue reliée : ' + traceback.format_exc())
        try:
            sc_, titre_ = scene_courante()
            e_ = {'occupe': bool(busy['v']), 'rotation': engine.rotation, 'realiste': bool(reel_var.get()),
                  'alentours': bool(around.get()), 'objets': bool(with_obj.get()), 'surligne': survol_ic['t'],
                  'facades': [CARDINAL[reperes_batiment(k)[0]] for k in range(4)],
                  'ancres': [a_ for a_, _ in ANCRES], 'ancre': ancre_var.get(), 'accroche': texte_accroche(),
                  'msg': engine.error or '', 'figee': False, 'mv': [0, 0, 0], 'd': [0, 0, 0], 'sol': 0, 'lignes': []}
            if sc_:
                cu_ = sc_[0]
                if not hasattr(cu_, '_lien_v'):
                    lien_c['n'] += 1
                    cu_._lien_v = f'v{lien_c["n"]}'
                lien.preparer(cu_._lien_v, sc_, titre_, dict(engine.names))
            if sc_ and getattr(sc_[0], '_apercu_plan', False):      # simple aperçu : pas de placement
                e_.update(version=cu_._lien_v, apercu=True, zone='Aperçu du plan (pas encore de copie)')
            elif sc_ and getattr(sc_[0], '_visee_t', None) is not None:   # 27/11 : plan à la visée + alentours
                e_.update(version=cu_._lien_v, alentours=True,
                          zone='Plan à la place du fantôme (alentours lus dans la dernière sauvegarde)')
            elif sc_:
                d_ = deplacement()
                dd = list(d_) if d_ else [0, 0, 0]
                pv_ = (engine.plan or {}).get('preview') or engine.error_preview or {}
                c0_ = getattr(cu_, 'c0', None)
                lig_, _ = lignes_scene(cu_, sc_[2])
                t_, c_ = texte_zone()
                e_.update(version=cu_._lien_v, mv=[v / 2 for v in dd], d=dd, figee=d_ is not None,
                          sol=(pv_['dst'][0][1] / 2 - c0_[1]) if (c0_ and pv_.get('dst')) else 0,
                          lignes=[[list(a_), list(b_), col_] for a_, b_, col_, *_r in lig_], zone=t_, zone_col=c_,
                          off=off_text() if engine._offset_dest is not None else '',
                          peut_valider=bool(d_ and any(d_)))
            lien.etat = e_
        except Exception:
            log('vue reliée : ' + traceback.format_exc())
        try:
            maj_integ()
            if integ['montree']:
                vint.surveiller_clic()
        except Exception:
            log('vue intégrée : ' + traceback.format_exc())
        root.after(150, lien_tick)

    def activer_lien(muet=False):
        try:
            lien.demarrer()
        except OSError as ex:
            if not muet:
                messagebox.showwarning('Vue 3D', f'Vue reliée impossible :\n{ex}')
            return False
        if not lien_c['actif']:
            lien_c['actif'] = True
            lien_tick()
        return True

    def ouvrir_lien():
        if not activer_lien():
            return
        log(f'vue 3D reliée : {lien.url()} (navigateur, carte graphique)')
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            import webbrowser
            webbrowser.open(lien.url())
    root._lien = lien                                    # tests invisibles
    root._ouvrir_lien = ouvrir_lien

    # ---------------------------------------------------------- vue 3D INTÉGRÉE (21/11 : « très fluide direct
    # dans l'application ») : la même page reliée, dans une fenêtre Edge accrochée à un cadre Tk (tools/vue_integree.py).
    # Affichée à la place de la vue Tk dès qu'une copie (ou tentative) est prête ; sinon la vue Tk (aperçu d'un plan).
    import vue_integree
    cadre3d = tk.Frame(b4, height=560, bg='#1b1e24', highlightthickness=1, highlightbackground=EDGE)
    cadre3d.pack_propagate(False)
    vint = vue_integree.VueIntegree(cadre3d, engine.work, log=lambda m_: q.put(('log', m_)))
    A_FERMER.append(vint.arreter)
    PREF_INT = os.path.join(engine.work, 'vue_integree.json')

    def pref_integ():
        if os.environ.get('COMPAGNON_INVISIBLE') and not os.environ.get('COMPAGNON_TEST_INTEGREE'):
            return False
        try:
            import json as _js
            _js.load(open(PREF_INT, encoding='utf-8'))
            return True                                   # 21/11 : toujours la vue Edge (bouton retiré)
        except (OSError, ValueError, AttributeError):
            return True                                   # par défaut : intégrée

    def maj_integ():
        voir = (integ['on'] and not integ['echec'] and scene_courante()[0] is not None
                and lien.version_prete is not None)
        if voir and not integ['demarrage'] and not vint.active():
            integ['demarrage'] = True

            def fini(ok, m_):
                integ['demarrage'] = False
                if not ok:
                    integ['echec'] = m_
                    log(f'vue 3D intégrée impossible ({m_}) : vue simple affichée')
                    maj_bouton_integ()
            vint.demarrer(lien.url(), fini)
        voir = voir and vint.active()
        if voir != integ['montree']:
            integ['montree'] = voir
            if voir:
                cadre3d.pack(fill='x', pady=(0, 2), after=iso)
                iso.pack_forget()
                v3row.pack_forget()                  # commandes de l'ancienne vue Tk (tourner, coupe, zoom) masquées
                root.after(50, vint.ajuster)
            else:
                v3row.pack(fill='x', pady=(0, 4), before=v3row2)
                iso.pack(fill='x', pady=(0, 2), before=cadre3d)
                cadre3d.pack_forget()
                draw3d()

    def maj_bouton_integ():
        b_lien.config(text='🖥  Vue 3D simple' if integ['on'] and not integ['echec']
                      else '🚀  Vue 3D fluide (dans l\'appli)')

    def basculer_integ():
        integ['on'] = not (integ['on'] and not integ['echec'])
        integ['echec'] = ''
        try:
            import json as _js
            _js.dump({'active': integ['on']}, open(PREF_INT, 'w', encoding='utf-8'))
        except OSError:
            pass
        if integ['on']:
            if not activer_lien():
                integ['on'] = False
        else:
            vint.arreter()
        maj_integ()
        maj_bouton_integ()
    root._vue_integree = (vint, integ, basculer_integ)   # tests invisibles
    b_lien = button(v3row2, '🚀  Vue 3D fluide (dans l\'appli)', basculer_integ, OKBTN, 9)
    # 21/11 (demande : « je ne comprends plus ce bouton ») : plus affiché ; vue Edge toujours (Tk si Edge impossible)
    integ['on'] = pref_integ()
    maj_bouton_integ()
    if integ['on']:
        root.after(800, lambda: activer_lien(muet=True))

    for key_, axis, step in (('<Left>', 'droite', -1), ('<Right>', 'droite', 1), ('<Up>', 'avant', -1),
                             ('<Down>', 'avant', 1), ('<Prior>', 'haut', 1), ('<Next>', 'haut', -1)):
        iso.bind(key_, lambda ev, a=axis, st=step: nudge(a, st, ev))
    iso.bind('<Button-1>', lambda ev: iso.focus_set(), add='+')

    def refresh_off():
        if mode_dep.get() and deplacement() is None and not busy['v']:   # plus de copie prête : mode éteint
            mode_dep.set(False)
            peindre_mode_dep()
        d_ = deplacement()
        if d_ and any(d_):                       # copie figée déplacée : on garde le message « pas encore validé »
            return
        b_valid.pack_forget()
        if not off_job['id']:
            l_off.config(text=off_text() if engine._offset_dest is not None else '', fg=MUTED)
        t_, c_ = texte_zone() if engine.plan and not busy['v'] else ('', MUTED)
        if l_zone.cget('text') != t_:
            l_zone.config(text=t_, fg=c_)
    cb_around = tk.Checkbutton(PARAM['vue'], text='Montrer les alentours (10 m autour de la copie, en couleurs atténuées)',
                               variable=around, command=draw3d, bg=CARD, font=(FONT, 9), activebackground=CARD,
                               fg=INK, activeforeground=INK, selectcolor=FIELD, cursor='hand2')
    cb_around.pack(anchor='w')

    def maj_alentours():
        """21/11 : la case n'existe que s'il y a une destination (copie ou tentative) ; cochée en apparaissant"""
        # 25/11 : la case est dans ⚙ Paramètres > Vue 3D (toujours visible) ; cochée quand une destination apparaît
        a_ = bool(engine.plan or engine.error_scene)
        if a_ and not alent_vu['v']:
            around.set(True)
            draw3d()
        alent_vu['v'] = a_
    alent_vu = {'v': False}
    cb_reel = tk.Checkbutton(PARAM['vue'], text='Rendu réaliste (vrais modèles et textures du jeu, calculé en quelques secondes)',
                   variable=reel_var, command=draw3d, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                   activeforeground=INK, selectcolor=FIELD, cursor='hand2')
    cb_around.pack(anchor='w', pady=2)
    cb_reel.pack(anchor='w', pady=2)
    iso.pack(fill='x', pady=(0, 2))
    l_objs = label(b4, '', 9, fg=MUTED, wraplength=760)
    # 21/11 (demande : « enlève ce détail de l'appli ») : la longue liste « Objets : … » n'est plus affichée
    strip = tk.Frame(b4, bg=CARD)
    strip.pack(anchor='w', fill='x', pady=(0, 8))
    strip_key = {'k': None}

    survol_ic = {'t': None}                       # icône survolée -> objet surligné dans la vue 3D (Edge)

    def fill_icons(en):
        lst = vue3d.counts(en, engine.names)
        key = tuple((t, n, c) for t, n, c in lst)
        if key == strip_key['k']:
            return
        strip_key['k'] = key
        for w in strip.winfo_children():
            w.destroy()
        for i, (t, n, c) in enumerate(lst[:30]):
            ph = vue3d.icon_photo(t, half=True)
            if not ph:
                continue
            w = tk.Label(strip, image=ph, text=f'×{c}', compound='left', bg=CARD, fg=INK, font=(FONT, 9), padx=4)
            w.grid(row=len(strip.grid_slaves()) // 10, column=len(strip.grid_slaves()) % 10, sticky='w')
            add_tip(w, 250, f'{n} ×{c}')                 # 21/11 : nom de l'objet au survol…
            w.bind('<Enter>', lambda e, t=t, w=w: (survol_ic.update(t=t), w.config(bg=ACCENT)), add='+')
            w.bind('<Leave>', lambda e, w=w: (survol_ic.update(t=None), w.config(bg=CARD)), add='+')
    iso.bind('<Configure>', lambda e: draw3d())

    arow = tk.Frame(b4, bg=CARD)
    arow.pack(fill='x')
    b_apply = button(arow, '✔  Appliquer la copie', None, OKBTN, 11)      # 01/12 : plus affiché (voir st_apply)
    b_undo = button(arow, '↺  Annuler la dernière copie', None, '#5a606b', 10)
    b_undo.pack(side='left')            # gardé : remet le monde d'avant une restauration (page Mondes sauvegardés)
    tk.Button(arow, text='Dossier de Flameforger', command=lambda: os.startfile(engine.work), font=(FONT, 9),
              relief='flat', bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK,
              cursor='hand2').pack(side='right')

    # ---------------------------------------------------------- 5. bibliothèque de plans
    from tkinter import filedialog
    b5 = card('Bibliothèque de plans', 5,
              "Enregistre une construction (délimitée par les 2 blocs cadre) pour la recoller plus tard, plusieurs "
              "fois, dans n'importe quel monde, ou l'envoyer à un ami (fichier .ecplan).\n"
              "•  Coller : choisis un plan, « Coller ce plan », puis pose 1 seul bloc destination en jeu.\n"
              "•  Recoller à la dernière destination : même endroit et même rotation que la dernière fois, sans bloc.\n"
              "•  MagicaVoxel : importe un modèle .vox ; les palettes donnent une couleur par matériau ou objet.")
    # bandeau « mode plan » (visible seulement en mode plan)
    mode_bar = tk.Frame(b5, bg='#23402b', highlightbackground='#2f7d3a', highlightthickness=1)
    mode_lbl = tk.Label(mode_bar, text='', font=(FONT, 9, 'bold'), fg='#bfe6c2', bg='#23402b', anchor='w',
                        padx=10, pady=6)
    mode_lbl.pack(side='left', fill='x', expand=True)
    # 21/11 (demande : « je ne sais pas si j'ai un bloc sélectionné ») : état du bloc destination, sur la page Plans
    mode_dest = tk.Label(mode_bar, text='', font=(FONT, 10, 'bold'), fg=WARN, bg='#23402b', anchor='w', padx=10,
                         pady=4, justify='left', wraplength=700)
    mode_dest.pack(side='bottom', fill='x', before=mode_lbl)
    prow = tk.Frame(b5, bg=CARD)               # actions sur le plan choisi
    prow.pack(fill='x', pady=(0, 8))
    plan_btns = []

    indice_plan = {'w': None}           # 25/11 : petit texte gris tant qu'aucun plan n'est choisi (créé plus bas)

    def plan_selected(i):
        set_enabled(plan_btns, i is not None)
        w_ = indice_plan['w']
        if w_ is not None:
            if i is None and not w_.winfo_manager():
                w_.pack(side='left', padx=(4, 0))
            elif i is not None and w_.winfo_manager():
                w_.pack_forget()
    # filtre par catégorie (pastilles reconstruites à chaque rafraîchissement)
    NONE_CAT = '\x00aucune'
    # recherche par nom (sans tenir compte des majuscules ni des accents)
    srow = tk.Frame(b5, bg=CARD)
    srow.pack(fill='x', pady=(4, 6))
    search_var = tk.StringVar()
    sbox = tk.Frame(srow, bg=FIELD, highlightthickness=1, highlightbackground=EDGE)
    sbox.pack(side='left')
    tk.Label(sbox, text='🔎', font=(FONT, 10), bg=FIELD, fg=MUTED, padx=6).pack(side='left')
    s_ent = tk.Entry(sbox, textvariable=search_var, font=(FONT, 10), bg=FIELD, fg=INK, insertbackground=INK,
                     relief='flat', width=32, highlightthickness=0)
    s_ent.pack(side='left', ipady=4)
    s_clear = tk.Label(sbox, text='✕', font=(FONT, 9), bg=FIELD, fg=MUTED, padx=6, cursor='hand2')
    s_clear.pack(side='left')
    s_clear.bind('<Button-1>', lambda e: search_var.set(''))
    s_hint = label(srow, '  Rechercher un plan (nom ou catégorie)', 9, fg=MUTED)
    s_hint.pack(side='left')
    s_ent.bind('<FocusIn>', lambda e: sbox.config(highlightbackground=ACCENT), add='+')
    s_ent.bind('<FocusOut>', lambda e: sbox.config(highlightbackground=EDGE), add='+')
    search_job = {'id': None}

    def on_search(*_a):
        if search_job['id']:
            root.after_cancel(search_job['id'])
        search_job['id'] = root.after(150, lambda: (search_job.update(id=None), refresh_plans()))
    search_var.trace_add('write', on_search)

    def norm_txt(s):
        import unicodedata
        return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')
    cat_row = tk.Frame(b5, bg=CARD)
    cat_row.pack(fill='x', pady=(0, 8))
    # miniatures : PNG en cache dans plans/miniatures/<fichier>.<date du plan>.png, faites en arrière-plan
    thumbs = {'img': {}, 'busy': False}
    mini_dir = os.path.join(engine.plans_dir, 'miniatures')

    def thumb_path(path):
        try:
            mt = int(os.path.getmtime(path))
        except OSError:
            return None
        return os.path.join(mini_dir, f'{os.path.basename(path)[:-7]}.{mt}.png')

    def thumb_image(path):
        tp = thumb_path(path)
        if not tp or not os.path.exists(tp):
            return None
        if tp not in thumbs['img']:
            try:
                thumbs['img'][tp] = tk.PhotoImage(file=tp)
            except tk.TclError:
                return None
        return thumbs['img'][tp]

    def make_thumbs(paths):
        """génère les miniatures manquantes (fil d'arrière-plan) puis demande un rafraîchissement"""
        todo = [p for p in paths if thumb_path(p) and not os.path.exists(thumb_path(p))
                and thumb_path(p) not in thumbs.setdefault('failed', set())]
        if not todo or thumbs['busy']:
            return
        thumbs['busy'] = True

        def run():
            try:
                os.makedirs(mini_dir, exist_ok=True)
                for p in todo:
                    tp = thumb_path(p)
                    base = os.path.basename(p)[:-7] + '.'
                    try:
                        vue3d.thumbnail_png(plans.load(p), tp)
                    except Exception as e:      # noqa: BLE001
                        thumbs['failed'].add(tp)
                        q.put(('log', f'miniature de {os.path.basename(p)} impossible : {e}'))
                        continue
                    for f in os.listdir(mini_dir):     # anciennes miniatures du même plan
                        if f.startswith(base) and f.endswith('.png') and os.path.join(mini_dir, f) != tp \
                                and f[len(base):-4].isdigit():
                            try:
                                os.remove(os.path.join(mini_dir, f))
                            except OSError:
                                pass
            finally:
                thumbs['busy'] = False
                q.put(('thumbs', None))
        threading.Thread(target=run, daemon=True).start()
    cat_filter = {'v': engine.library().get('filtre', '')}     # '' = tout, NONE_CAT = sans catégorie

    def set_filter(v):
        cat_filter['v'] = v
        try:
            lib = engine.library()
            lib['filtre'] = v
            engine.save_library(lib)
        except OSError:
            pass
        refresh_plans()

    def draw_chips(counts, total):
        for w in cat_row.winfo_children():
            w.destroy()
        label(cat_row, 'Catégorie :', 9, True, fg=MUTED).grid(row=0, column=0, sticky='w', padx=(0, 8), pady=2)
        chips = [('', f'Tout  {total}')] + [(c, f'{c}  {n}') for c, n in sorted(counts.items(),
                                                                                    key=lambda kv: kv[0].lower())
                                              if c] + ([(NONE_CAT, f'Sans catégorie  {counts[""]}')]
                                                       if counts.get('') and len(counts) > 1 else [])
        for k, (v, t) in enumerate(chips):
            on = cat_filter['v'] == v
            b_ = tk.Button(cat_row, text=t, command=lambda v=v: set_filter(v), relief='flat', bd=0, padx=10,
                           pady=3, cursor='hand2', font=(FONT, 9, 'bold' if on else 'normal'),
                           bg=ACCENT if on else FIELD, fg='white' if on else '#c4c9d2',
                           activebackground=ACCENT, activeforeground='white')
            b_.grid(row=k // 6, column=1 + k % 6, sticky='w', padx=(0, 4), pady=2)
            add_tip(b_, 1000, 'Tous les plans' if v == '' else 'Plans sans catégorie' if v == NONE_CAT
                    else f'Seulement les plans de la catégorie « {v} »')
    plan_list = RowList(b5, rows=4, on_select=plan_selected, on_double=lambda i: preview_plan(),
                        empty='Aucun plan ici : enregistre un cadre, importe un fichier ou change de catégorie.')
    plan_list.pack(fill='x')
    plan_paths = []

    def refresh_plans():
        sel = plan_list.curselection()
        keep = plan_paths[sel[0]] if sel and sel[0] < len(plan_paths) else None
        plan_paths.clear()
        try:
            import json as _json
            dests = (_json.load(open(engine.last_dest_path, encoding='utf-8')).get(engine.world) or {}).get('plans', {})
        except Exception:
            dests = {}
        meta = engine.library()['plans']
        all_ = engine.list_plans()
        counts = {}
        for path, _n, _s in all_:
            c = (meta.get(os.path.basename(path)) or {}).get('categorie', '')
            counts[c] = counts.get(c, 0) + 1
        f_ = cat_filter['v']
        if (f_ and f_ != NONE_CAT and f_ not in counts) or (f_ == NONE_CAT and len(counts) < 2):
            # catégorie disparue (ou plus aucune catégorie) : retour à « Tout »
            f_ = cat_filter['v'] = ''
        draw_chips(counts, len(all_))
        items = []
        words = norm_txt(search_var.get()).split()
        for path, name, summ in all_:
            m = meta.get(os.path.basename(path)) or {}
            cat = m.get('categorie', '')
            if (f_ == NONE_CAT and cat) or (f_ and f_ != NONE_CAT and cat != f_):
                continue
            hay = norm_txt(f'{name} {cat} {os.path.basename(path)}')
            if not all(w in hay for w in words):
                continue
            badges = []
            if engine.paste_plan == path:
                badges.append(('EN COURS', 'white', OKBTN))
            if cat and not f_:
                badges.append((cat, '#d8dce3', '#45506a'))
            d = dests.get(os.path.basename(path))
            if d:
                try:
                    dd = datetime.datetime.strptime(d['date'], '%Y-%m-%d %H:%M:%S').strftime('%d/%m %H:%M')
                except (ValueError, KeyError):
                    dd = '?'
                badges.append((f'📍 collé le {dd}', '#c4c9d2', '#3a4250'))
            icon = m.get('icone') or '🏠'
            items.append({'title': name, 'sub': summ, 'icon': icon, 'badges': badges, 'key': path,
                          'image': thumb_image(path)})
            plan_paths.append(path)
        plan_list.empty = ('Aucun plan ne correspond à la recherche.' if words else
                           'Aucun plan ici : enregistre un cadre, importe un fichier ou change de catégorie.')
        plan_list.set_items(items, keep_key=keep)
        make_thumbs([p for p, _n, _s in all_])
        if engine.paste_plan:
            nm = os.path.basename(engine.paste_plan)[:-7]
            mode_lbl.config(text=f'📋  Mode plan : « {nm} » — ' + (
                f'collage au bloc du {engine.bloc_choisi.get("date", "?")}' if engine.at_last_dest and engine.bloc_choisi
                else 'collage à la dernière destination' if engine.at_last_dest else
                                                                   'pose 1 bloc destination en jeu'))
            if not mode_bar.winfo_ismapped():
                mode_bar.pack(fill='x', pady=(0, 8), before=prow)
        elif mode_bar.winfo_ismapped():
            mode_bar.pack_forget()

    def save_plan_ui():
        name = simpledialog.askstring('Enregistrer un plan', 'Nom du plan :', parent=root)
        if not name:
            return
        try:
            path_ = engine.save_plan(name)
            new_plan_meta(path_)
            messagebox.showinfo('Plan', f'Plan « {name} » enregistré ✔\n\nPense à retirer les blocs cadre en jeu.')
        except Exception as e:
            messagebox.showwarning('Plan', f'Impossible d\'enregistrer :\n{e}')
        refresh_plans()

    def paste_ui():
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        if not engine.paste_plan:     # point de départ de la copie d'un cadre gardé pour la page Copier
            etats_mode['copie'] = {c: getattr(engine, c, None) for c in CHAMPS_COPIE}
        engine.paste_plan = plan_paths[sel[0]]
        engine.ancre = ancre_moteur()     # « 🎯 » : bloc choisi pour CE plan
        engine.at_last_dest = False
        engine.bloc_choisi = None
        engine.forget()               # on ne cherche que le bloc posé à partir de maintenant
        engine.bloc_repli = None      # (le fantôme, lui, repart du dernier bloc connu)
        log(f'mode plan : {os.path.basename(engine.paste_plan)} — pose 1 bloc destination en jeu')
        engine.error_scene = engine.error_preview = None
        engine.error = None
        refresh_plans()
        refresh_refs()
        preview_plan(engine.paste_plan)   # 21/11 : la vue 3D montre CE plan, pas l'ancienne copie

    def recoller(chemin_plan, ld):
        """plan collé à la destination mémorisée `ld` (dernière copie de ce plan), même rotation"""
        engine.paste_plan = chemin_plan
        engine.at_last_dest = True
        engine.bloc_choisi = None
        engine._offset_dest = None     # décalage remis à zéro
        engine.rotation = int(ld.get('rotation', 0)) % 4      # même rotation que la dernière copie
        rot.set(engine.rotation * 90)
        engine.plan = None
        engine.blocks = None
        engine.error = None
        if engine.last_data is None:
            try:
                engine.last_data = open(engine.path, 'rb').read()
            except OSError as e:
                messagebox.showwarning('Plan', f'Monde illisible :\n{e}')
                return
        log(f'mode plan : {os.path.basename(engine.paste_plan)} — à la dernière destination '
            f'({vox_m(ld["dest"])}, copie « {ld["plan"]} » du {ld["date"]}) : aucun bloc à poser')
        refresh_plans()
        reanalyse()

    def blocs_ui():
        """choisir un bloc destination récent (avec sa date) : le plan choisi y est collé sans retourner en jeu"""
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        bl = engine.blocs_recents()
        # 21/11 (demande : « Recoller au même endroit et Blocs récents se répètent ») : un seul bouton ; la
        # destination de la dernière copie de ce plan est la 1re ligne de la liste
        ld = engine.last_dest(os.path.basename(plan_paths[sel[0]]))
        if not bl and not ld:
            messagebox.showinfo('Plan', 'Aucun endroit mémorisé pour ce monde : la destination est enregistrée à '
                                        'chaque collage, et chaque bloc destination trouvé (avec sa date).')
            return
        try:
            bases = bases_du_monde(open(engine.path, 'rb').read())
        except Exception:
            bases = []

        def ligne(b_):
            try:
                dd = datetime.datetime.strptime(b_['date'], '%Y-%m-%d %H:%M:%S').strftime('%d/%m %H:%M')
            except (ValueError, KeyError):
                dd = '?'
            dm = [c * 0.5 for c in b_['bloc']]
            ou = f'{dm[0]:.0f} / {dm[2]:.0f} m, haut {dm[1]:.0f} m'
            if bases:
                d_, k_ = min((math.dist((dm[0], dm[2]), (b[0], b[2])), k) for k, b in enumerate(bases))
                ou += f' · base n° {k_ + 1} ({d_:.0f} m)'
            return f'{dd}   {b_.get("quoi", "")}   —   {ou}'

        def ligne_meme():
            dm = [c * 0.5 for c in ld['dest']]
            ou = f'{dm[0]:.0f} / {dm[2]:.0f} m, haut {dm[1]:.0f} m'
            if bases:
                d_, k_ = min((math.dist((dm[0], dm[2]), (b[0], b[2])), k) for k, b in enumerate(bases))
                ou += f' · base n° {k_ + 1} ({d_:.0f} m)'
            quoi = ('position du 👻 fantôme' if ld.get('fantome') else f'copie « {ld["plan"]} »') + \
                (f', annulée le {ld["annulee"]}' if ld.get('annulee') else '')
            return (f'📍 MÊME ENDROIT que la dernière fois ({ld["date"]}, {quoi}, rotation '
                    f'{90 * int(ld.get("rotation", 0))}°)   —   {ou}')
        hook = globals().get('TEST_BLOC')
        if hook is not None and bl:              # tests invisibles : choix imposé parmi les blocs
            choix = hook([ligne(b_) for b_ in bl])
        elif os.environ.get('COMPAGNON_INVISIBLE') and ld:     # tests invisibles : « même endroit »
            choix = 'meme'
        else:
            choix = None
            top = tk.Toplevel(root, bg=CARD, padx=14, pady=12)
            top.title('Blocs destination récents')
            top.transient(root)
            label(top, 'Choisis où coller le plan, sans retourner en jeu : en vert, le même endroit que la '
                       'dernière copie de ce plan ; puis les blocs destination déjà posés (le plus récent en haut).', 9, wraplength=620).pack(
                anchor='w', pady=(0, 8))
            lbx = tk.Listbox(top, height=min(15, len(bl) + bool(ld)), width=110, bg=FIELD, fg=INK,
                             font=(FONT, 9), selectbackground=ACCENT, relief='flat', highlightthickness=0,
                             activestyle='none')
            if ld:
                lbx.insert('end', ligne_meme())
                lbx.itemconfig(0, fg='#8fd19e')
            for b_ in bl:
                lbx.insert('end', ligne(b_))
            lbx.selection_set(0)
            lbx.pack(fill='both', expand=True)
            res = {'i': None}

            def ok(_e=None):
                s_ = lbx.curselection()
                if s_:
                    res['i'] = 'meme' if (ld and s_[0] == 0) else s_[0] - bool(ld)
                top.destroy()
            br = tk.Frame(top, bg=CARD)
            br.pack(fill='x', pady=(10, 0))
            button(br, 'Coller ici', ok, OKBTN, 9).pack(side='right')
            button(br, 'Annuler', top.destroy, '#4a5262', 9).pack(side='right', padx=6)
            lbx.bind('<Double-Button-1>', ok)
            top.bind('<Return>', ok)
            top.bind('<Escape>', lambda e: top.destroy())
            top.grab_set()
            root.wait_window(top)
            choix = res['i']
        if choix is None:
            return
        if choix == 'meme':
            recoller(plan_paths[sel[0]], ld)
            return
        bc = bl[choix]
        engine.paste_plan = plan_paths[sel[0]]
        engine.ancre = ancre_moteur()
        engine.at_last_dest = True
        engine.bloc_choisi = bc
        engine._offset_dest = None     # décalage remis à zéro
        engine.plan = None
        engine.blocks = None
        engine.error = None
        if engine.last_data is None:
            try:
                engine.last_data = open(engine.path, 'rb').read()
            except OSError as e:
                messagebox.showwarning('Plan', f'Monde illisible :\n{e}')
                return
        log(f'mode plan : {os.path.basename(engine.paste_plan)} — au bloc destination du {bc.get("date", "?")} '
            f'({vox_m(bc["bloc"])}, {bc.get("quoi", "")}) : aucun bloc à poser')
        refresh_plans()
        reanalyse()

    def stop_paste():
        plan_masque['v'] = False     # 25/11 : plan collé (F8) ou abandonné : l'état « masqué » ne doit pas rester
        engine.bloc_choisi = None
        engine.at_last_dest = False
        engine.paste_plan = None
        engine.plan = None
        engine.blocks = None
        engine.error = None
        calc_scene.annuler()         # 22/12 : le calcul du plan abandonné s'arrête
        calc_page.annuler()
        try:                         # 25/11 : le fantôme du plan posé disparaît tout de suite ; 22/12 : AVANT de
            ecrire_fantome()         # refaire la liste (F9 : fantôme encore là 6 s quand des calculs 3D tournent)
        except NameError:
            pass
        refresh_plans()
        reanalyse()

    def delete_plan():
        sel = plan_list.curselection()
        if not sel:
            return
        path = plan_paths[sel[0]]
        if messagebox.askyesno('Plan', f'Supprimer le plan « {os.path.basename(path)} » ?'):
            if engine.paste_plan == path:
                stop_paste()
            os.remove(path)
            engine.forget_plan_meta(path)
            refresh_plans()

    def new_plan_meta(path):
        """nouveau plan : rangé dans la catégorie affichée (si une catégorie précise est choisie)"""
        if cat_filter['v'] and cat_filter['v'] != NONE_CAT:
            engine.set_plan_meta(path, categorie=cat_filter['v'])

    ICONS = ('🏠 🏡 🏰 🏯 🛖 ⛪ 🏛 🗼 🌉 🏟 ⛺ 🧱 🪵 🪨 ⛰ 🌋 🌳 🌲 🌴 🌸 🌾 🍄 ⛲ 🗿 🪦 '
             '⚒ 🛠 ⚔ 🛡 🏹 🔥 🕯 💡 📦 🧰 🛏 🪑 🍳 🍺 🧪 ⚗ 📚 🐄 🐔 🐎 🚪 🪜 🌊 ⛵ ⚓ '
             '⭐ ❤ 💎 👑 🎨 🧊 🌙 ☀ 🎯 ❓').split()

    def meta_ui():
        """fenêtre : catégorie (existante ou nouvelle) + icône du plan choisi"""
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        path = plan_paths[sel[0]]
        lib = engine.library()
        m = lib['plans'].get(os.path.basename(path)) or {}
        cats = sorted({v.get('categorie', '') for v in lib['plans'].values()} - {''}, key=str.lower)
        win = tk.Toplevel(root)
        win.title('Catégorie et icône')
        win.configure(bg=CARD)
        win.transient(root)
        win.resizable(False, False)
        win.withdraw()
        tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
        body = tk.Frame(win, bg=CARD)
        body.pack(fill='both', padx=20, pady=(14, 12))
        label(body, plan_list.get(sel[0]), 12, True).pack(anchor='w')
        label(body, 'Catégorie', 10, True).pack(anchor='w', pady=(12, 4))
        cat_var = tk.StringVar(value=m.get('categorie', ''))
        cb = ttk.Combobox(body, textvariable=cat_var, values=cats, width=34, font=(FONT, 10))
        cb.pack(anchor='w')
        label(body, 'Choisis-en une dans la liste ou tape un nouveau nom (vide = sans catégorie).', 8,
              fg=MUTED).pack(anchor='w', pady=(3, 0))
        if cats:                                   # raccourcis : pastilles des catégories existantes
            qrow = tk.Frame(body, bg=CARD)
            qrow.pack(anchor='w', pady=(6, 0))
            for k, c in enumerate(cats[:12]):
                tk.Button(qrow, text=c, command=lambda c=c: cat_var.set(c), relief='flat', bd=0, padx=8,
                          pady=2, font=(FONT, 8), bg=FIELD, fg='#c4c9d2', activebackground=EDGE,
                          activeforeground='white', cursor='hand2').grid(row=k // 6, column=k % 6, padx=(0, 4),
                                                                         pady=2, sticky='w')
        label(body, 'Icône', 10, True).pack(anchor='w', pady=(14, 4))
        icon_var = tk.StringVar(value=m.get('icone') or '🏠')
        grid_ = tk.Frame(body, bg=CARD)
        grid_.pack(anchor='w')
        ibtns = {}

        def paint_icons(*_a):
            for e_, b_ in ibtns.items():
                on = icon_var.get() == e_
                b_.config(bg=ACCENT if on else FIELD, highlightbackground=ACCENT if on else EDGE)
        for k, e_ in enumerate(ICONS):
            b_ = tk.Button(grid_, text=e_, command=lambda e_=e_: icon_var.set(e_), font=(FONT, 14), width=2,
                           relief='flat', bd=0, cursor='hand2', fg=INK, activebackground=EDGE,
                           highlightthickness=1)
            b_.grid(row=k // 12, column=k % 12, padx=2, pady=2)
            ibtns[e_] = b_
        icon_var.trace_add('write', paint_icons)
        paint_icons()

        def save():
            engine.set_plan_meta(path, categorie=cat_var.get(), icone=icon_var.get())
            log(f'plan {os.path.basename(path)} : catégorie « {cat_var.get().strip() or "aucune"} », '
                f'icône {icon_var.get()}')
            win.destroy()
            refresh_plans()
        bar = tk.Frame(win, bg='#20242c')
        bar.pack(fill='x')
        button(bar, 'Enregistrer', save, ACCENT, 9).pack(side='right', padx=(0, 10), pady=10)
        button(bar, 'Annuler', win.destroy, '#4a5262', 9).pack(side='right', padx=(0, 10), pady=10)
        win.bind('<Return>', lambda e: save())
        win.bind('<Escape>', lambda e: win.destroy())
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + 120
        win.geometry(f'+{max(0, x)}+{max(0, y)}')
        root._meta_win = win                       # pour les tests
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            win.deiconify()
            dark_title(win)
            cb.focus_set()
            win.grab_set()

    def import_plan():
        f = filedialog.askopenfilename(title='Importer un plan ou un modèle MagicaVoxel',
                                       filetypes=[('Plans et MagicaVoxel', '*.ecplan *.vox'), ('Plans', '*.ecplan'),
                                                  ('MagicaVoxel', '*.vox')])
        if not f:
            return
        if code_changed():
            messagebox.showwarning('Appli à relancer',
                                   'L\'appli a été mise à jour depuis son lancement ('
                                   + ', '.join(code_changed()) + ').\n\nFerme-la et relance-la avant d\'importer, '
                                   'sinon l\'import utiliserait l\'ancien code.')
            return
        try:
            if f.lower().endswith('.vox'):
                import vox_import
                big = messagebox.choose(
                    'Taille d\'un cube MagicaVoxel', '1 m = comme les blocs normaux du jeu.\n'
                                                     '0,5 m = deux fois plus de détails (construction 2 fois plus petite).',
                    [('Annuler', None, False), ('0,5 m', False, False), ('1 m', True, True)])
                if big is None:
                    return
                name = simpledialog.askstring('MagicaVoxel', 'Nom du plan :', parent=root,
                                              initialvalue=os.path.splitext(os.path.basename(f))[0])
                if not name:
                    return
                msgs = []
                pl = vox_import.to_plan(f, name, 2 if big else 1, log=msgs.append, catalog=catalog())
                out = os.path.join(engine.plans_dir, os.path.splitext(os.path.basename(f))[0] + '.ecplan')
                if os.path.exists(out) and not messagebox.askyesno(
                        'MagicaVoxel', f'Le plan « {os.path.basename(out)} » existe déjà.\n\nLe remplacer ?'):
                    return
                plans.save(pl, out)
                new_plan_meta(out)
                for m in msgs:
                    log(m)
                messagebox.showinfo('MagicaVoxel', 'Plan créé ✔\n\n' + '\n'.join(msgs) +
                                    '\n\nChoisis-le dans la liste puis « Coller ce plan ».')
            else:
                plans.load(f)
                shutil.copy2(f, os.path.join(engine.plans_dir, os.path.basename(f)))
                new_plan_meta(os.path.join(engine.plans_dir, os.path.basename(f)))
        except Exception as e:
            messagebox.showwarning('Plan', f'Fichier invalide :\n{e}')
        refresh_plans()

    def catalog():
        """objets recopiables : ceux du monde (dernière sauvegarde, lecture seule) et des plans"""
        import vox_import
        data = engine.last_data
        if data is None:
            try:
                data = open(engine.path, 'rb').read()
            except OSError:
                data = None
        root.config(cursor='watch')
        root.update_idletasks()
        try:
            return vox_import.object_catalog(data, engine.plans_dir, log=log)
        finally:
            root.config(cursor='')

    def vox_palette():
        import vox_import
        path = os.path.join(engine.plans_dir, 'palette_enshrouded.vox')
        cat = catalog()
        import glob
        dirs = [engine.plans_dir] + glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
            __file__))), 'MagicaVoxel', '*', 'vox'))                    # aussi dans la liste de MagicaVoxel
        for d in dirs:
            vox_import.write_palette(os.path.join(d, 'palette_enshrouded.vox'), cat)
            for th in vox_import.THEME_TITLES:                          # palettes de décors fabriqués
                vox_import.write_palette(os.path.join(d, f'palette_{th}.vox'), cat, th)
        counts = {th: len(vox_import.palette_objects(cat, th)) for th in vox_import.THEME_TITLES}
        log(f'palette MagicaVoxel : {len(vox_import.MATERIALS)} matériaux, '
            f'{len(vox_import.palette_objects(cat))} objets du monde ; palettes de décors : '
            + ', '.join(f'{th} {n}' for th, n in counts.items()))
        messagebox.showinfo('MagicaVoxel', 'Palettes écrites dans ' + engine.plans_dir + ' et dans la liste de '
                            'MagicaVoxel :\n\n• palette_enshrouded : les ' + str(len(vox_import.MATERIALS)) +
                            f' matériaux + {len(vox_import.palette_objects(cat))} objets de ton monde (lumières, '
                            'coffres, établis…)\n' +
                            ''.join(f'• palette_{th} : {n} décors\n' for th, n in counts.items()) +
                            '\nLes palettes de décors ont les 74 matériaux de construction (pas de terrain) ; leurs '
                            "objets n'ont pas besoin d'exister dans ton monde. Les couleurs marchent dans n'importe "
                            'quel modèle : tape un code #xxxxxx de la légende dans une case libre de la palette.\n\n'
                            "La légende s'ouvre ; la couleur SENS (rose vif) donne la direction d'un objet.")
        os.startfile(os.path.splitext(path)[0] + '.txt')
        os.startfile(engine.plans_dir)

    def preview_plan(chemin=None):
        if chemin is None:
            sel = plan_list.curselection()
            if not sel:
                messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
                return
            chemin = plan_paths[sel[0]]
        try:
            pl = plans.load(chemin)
        except Exception as e:
            messagebox.showwarning('Plan', f'Plan illisible :\n{e}')
            return
        v3.update(key=('plan', chemin), model=pl, k=engine.rotation, view=0, scene=None, vue_key=None,
                  title=f'Plan « {pl["name"]} » — façade {fleche_facade(engine.rotation, 0)}')
        maj_fleches_rot()                        # rotation choisie appliquée : façade où dit la flèche
        draw3d()
        log(f'aperçu 3D du plan « {pl["name"]} »')

    def resources_ui():
        """ressources nécessaires pour construire le plan choisi (recettes du jeu) : tuiles à icônes
        (tools/fenetre_ressources.py) + détail texte, copie, .txt"""
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', "Choisis d'abord un plan dans la liste.")
            return
        try:
            pl = plans.load(plan_paths[sel[0]])
            import fenetre_ressources
            root.config(cursor='watch')
            root.update_idletasks()
            win = fenetre_ressources.ouvrir(root, pl, plan_paths[sel[0]], log=log,
                                            chemin_monde=getattr(engine, 'path', None), moteur=engine,
                                            en_jeu=True,    # 01/12 : plus d'« Appliquer » : retrait au collage en jeu
                                            parametres=getattr(root, '_ouvrir_parametres', None))
        except Exception as e:
            messagebox.showwarning('Ressources', f'Calcul impossible : {e}')
            return
        finally:
            root.config(cursor='')
        root._fen_ressources = win                # tests invisibles
        if os.environ.get('COMPAGNON_INVISIBLE'):
            win.withdraw()
        else:
            dark_title(win)

    def materials_ui():
        """Choisir d'autres matériaux pour un plan -> enregistré comme nouveau plan ; carte 3D recolorée en direct"""
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        # 25/11 (demande : « quand je clique dans Matériaux, ça fait bugger la page ») : UNE seule fenêtre Matériaux.
        # Deux fenêtres = deux Edge sur le même profil : la 2e fermait la vue 3D de la 1re (trou noir).
        ancienne = getattr(root, '_mat_win', None)
        if ancienne:
            try:
                if ancienne[0].winfo_exists():
                    if getattr(ancienne[0], '_plan_chemin', None) == plan_paths[sel[0]]:
                        ancienne[0].deiconify()
                        ancienne[0].lift()
                        ancienne[0].focus_force()
                        return
                    ancienne[0].destroy()             # autre plan : l'ancienne fenêtre (et son Edge) est fermée
            except tk.TclError:
                pass
        try:
            pl = plans.load(plan_paths[sel[0]])
        except Exception as e:
            messagebox.showwarning('Plan', f'Plan illisible :\n{e}')
            return
        import vox_import
        info = {g: (n, rgb, nat) for n, g, rgb, nat in vox_import.MATERIALS}
        natural = {g for g, (n, rgb, nat) in info.items() if nat}
        label_of = {g: n + (' (terrain)' if nat else '') for g, (n, rgb, nat) in info.items()}
        choices = ([label_of[g] for g, v in sorted(info.items(), key=lambda kv: kv[1][0].lower()) if not v[2]] +
                   [label_of[g] for g, v in sorted(info.items(), key=lambda kv: kv[1][0].lower()) if v[2]])
        guid_of = {lab: g for g, lab in label_of.items()}
        counts = plans.material_counts(pl)
        win = tk.Toplevel(root)
        win.withdraw()
        win._plan_chemin = plan_paths[sel[0]]
        win.title(f'Matériaux du plan « {pl["name"]} »')
        win.configure(bg=CARD)
        win.transient(root)
        tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
        top = tk.Frame(win, bg=CARD)
        top.pack(fill='x', padx=16, pady=(12, 6))
        label(top, f'🧱  Matériaux du plan « {pl["name"]} »', 12, True).pack(anchor='w')
        label(top, 'Clique sur une ligne : elle est surlignée et SEUL ce matériau reste en couleur sur la carte '
                   '(re-clic = tout voir). Choisis le nouveau matériau dans sa liste : la carte change en direct. Les objets ne changent pas ; le résultat est enregistré sous un '
                   'nouveau nom (l\'original reste intact).', 9, fg=MUTED, wraplength=1000).pack(anchor='w', pady=(2, 0))
        panes = tk.Frame(win, bg=CARD)
        panes.pack(fill='both', expand=True, padx=16)
        rows = tk.Frame(panes, bg=CARD)
        rows.pack(side='left', fill='y', anchor='n')
        # ---- carte 3D (à droite)
        mapf = tk.Frame(panes, bg=CARD)
        mapf.pack(side='left', fill='both', expand=True, padx=(14, 0))
        # bandeau « Tu modifies » : le matériau sélectionné, en grand, avec son remplaçant
        ebar = tk.Frame(mapf, bg='#2f4558', highlightbackground=ACCENT, highlightthickness=1)
        ebar.pack(fill='x', pady=(0, 6))
        e_lbl = tk.Label(ebar, text='', font=(FONT, 10, 'bold'), fg='white', bg='#2f4558', padx=10, pady=8)
        e_lbl.pack(side='left')
        e_sw1 = tk.Label(ebar, text='      ', bg='#2f4558', bd=0)
        e_sw1.pack(side='left', pady=6)
        e_n1 = tk.Label(ebar, text='', font=(FONT, 10, 'bold'), fg='white', bg='#2f4558', padx=6)
        e_n1.pack(side='left')
        e_ar = tk.Label(ebar, text='', font=(FONT, 12, 'bold'), fg='#ffd84a', bg='#2f4558', padx=4)
        e_ar.pack(side='left')
        e_sw2 = tk.Label(ebar, text='      ', bg='#2f4558', bd=0)
        e_sw2.pack(side='left', pady=6)
        e_n2 = tk.Label(ebar, text='', font=(FONT, 10), fg='#d8dce3', bg='#2f4558', padx=6)
        e_n2.pack(side='left')
        mrow = tk.Frame(mapf, bg=CARD)
        mrow.pack(fill='x', pady=(0, 4))
        mcv = tk.Canvas(mapf, width=520, height=440, bg='#1f232a', highlightthickness=1, highlightbackground=EDGE)
        mcv.pack(fill='both', expand=True)
        # 21/11 : vue 3D RÉALISTE (Edge) à la place de la carte dès qu'elle est prête (tools/vue_materiaux.py)
        import vue_materiaux
        cadre_vm = tk.Frame(mapf, bg='#1b1e24', height=520, highlightthickness=1, highlightbackground=EDGE)
        cadre_vm.pack_propagate(False)
        try:
            vm = vue_materiaux.VueMateriaux(
                cadre_vm, vue_materiaux.dossier_de(engine.work, bool(EN_JEU['pid'])), f'Matériaux du plan « {pl["name"]} »',
                engine.names, log=lambda m_: q.put(('log', m_)),
                edge=not (os.environ.get('COMPAGNON_INVISIBLE') and not os.environ.get('COMPAGNON_TEST_INTEGREE')))
        except Exception as ex:
            vm = None
            log(f'matériaux : vue 3D réaliste impossible ({ex!r})')
        cu_, en_, sz_ = vue3d.cubes(pl, 0)
        orig_col = {i: vue3d.color(pl['materials'][str(i)]) for i in counts}
        cur = {c: c for c in orig_col.values()}    # couleur d'origine -> couleur affichée
        mst = {'view': 0, 'sel': None, 'hover': None, 'job': None, 'rjob': None}
        m_cut = tk.IntVar(value=0)
        zp_m = ZoomPan(mcv)
        name_of = {}                               # couleur d'origine -> (nom, nombre de cubes)

        var_of = {}                                # couleur d'origine -> variable de la liste de remplacement

        def legend_m():
            f_ = mst['sel']
            if f_ is None:
                return 'clique sur une ligne pour voir où est ce matériau · clic puis molette : zoom · glisser : déplacer'
            nm, n = name_of.get(f_, ('?', 0))
            return f'quadrillage jaune : {nm} ({n} cubes) · les autres matériaux sont grisés'

        def update_banner():
            c = mst['sel']
            if c is None:
                e_lbl.config(text='👈  Clique sur un matériau de la liste pour le modifier')
                for w_ in (e_sw1, e_sw2):
                    w_.config(bg='#2f4558')
                for w_ in (e_n1, e_ar, e_n2):
                    w_.config(text='')
                return
            nm, n = name_of.get(c, ('?', 0))
            e_lbl.config(text='✏  Tu modifies :')
            e_sw1.config(bg=c)
            e_n1.config(text=f'{nm} ({n} cubes)')
            changed = cur[c] != c
            e_ar.config(text='➜')
            e_sw2.config(bg=cur[c])
            e_n2.config(text=(var_of[c].get() if changed else 'inchangé (choisis le remplaçant dans sa liste)'),
                        fg='white' if changed else '#aab0bb', font=(FONT, 10, 'bold' if changed else 'normal'))

        def plan_modifie():
            """le plan avec les remplacements choisis (aperçu seulement ; l'enregistrement fait replace_materials)"""
            pl2 = dict(pl, materials=dict(pl['materials']))
            for i_, (g_, v_, _s, _c) in boxes.items():
                ng = guid_of.get(v_.get())
                if ng:
                    pl2['materials'][str(i_)] = ng
            return pl2

        def maj_vm():
            if vm is None:
                return
            pl2 = plan_modifie()
            g_sel = None
            if mst['sel'] is not None:
                i_sel = next((i_ for i_, oc_ in orig_col.items() if oc_ == mst['sel']), None)
                g_sel = pl2['materials'].get(str(i_sel)) if i_sel is not None else None
            vm.montrer(pl2, g_sel)

        def tick_vm():
            if not win.winfo_exists() or vm is None:
                return
            try:
                maj_vm()
                if vm.tick():
                    if not cadre_vm.winfo_manager():
                        mcv.pack_forget()
                        mrow.pack_forget()                 # tourner / coupe : propres à la carte Tk
                        cadre_vm.pack(fill='both', expand=True)
                        win.after(50, vm.vint.ajuster)
                elif cadre_vm.winfo_manager():
                    # 25/11 : Edge fermé / planté -> la carte Tk revient au lieu d'un trou noir (Edge relancé au tick)
                    cadre_vm.pack_forget()
                    mrow.pack(fill='x', pady=(0, 4))
                    mcv.pack(fill='both', expand=True)
                    redraw_m()
                mst.pop('err_vm', None)
            except Exception:
                tb_ = traceback.format_exc()
                if mst.get('err_vm') != tb_:          # 25/11 : même erreur toutes les 150 ms -> écrite une fois
                    mst['err_vm'] = tb_
                    log('matériaux : ' + tb_)
            win.after(150, tick_vm)

        def update_map(flash=None):
            """couleurs / mise en valeur -> nouvelle image des cubes (objets inchangés)"""
            mst['rjob'] = None
            v = zp_m.view
            if not v.k:
                return
            v.opts.update(color_map=dict(cur), focus=mst['sel'], focus_edge='#ffd84a', flash=flash,
                          legend=legend_m())
            v.render_image()
            v.draw_hud()

        def flash_sel(step=0, token=None):
            """clignotement jaune du matériau choisi (2 fois) pour attirer l'œil"""
            if token is None:
                mst['flash'] = token = object()
            if mst.get('flash') is not token or mst['sel'] is None:
                return
            update_map('#ffd84a' if step % 2 == 0 else None)
            if step < 3:
                win.after(170, lambda: flash_sel(step + 1, token))

        def update_later(ms=40):
            if mst['rjob']:
                win.after_cancel(mst['rjob'])
            mst['rjob'] = win.after(ms, update_map)

        def draw_m():
            mst['job'] = None
            zp_m.view.set_scene(cu_, en_, sz_, view=mst['view'], y_max=m_cut.get() or None, keep_view=True,
                                names=engine.names, click_hint='', color_map=dict(cur),
                                focus=mst['sel'], focus_edge='#ffd84a', legend=legend_m())

        def redraw_m(*_a):
            if mst['job']:
                win.after_cancel(mst['job'])
            mst['job'] = win.after(60, draw_m)
        zp_m.redraw = redraw_m
        mcv.bind('<Configure>', lambda e: redraw_m(), add='+')

        def turn_m(d):
            mst['view'] = (mst['view'] + d) % 4
            redraw_m()
        for t_, d_ in (('⟲', -1), ('⟳', 1)):
            tk.Button(mrow, text=t_, command=lambda d_=d_: turn_m(d_), font=(FONT, 11, 'bold'), width=3,
                      relief='flat', bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK,
                      cursor='hand2').pack(side='left', padx=(0, 4))
        label(mrow, '  coupe :', 9, fg=MUTED).pack(side='left')
        tk.Scale(mrow, from_=0, to=sz_[1], orient='horizontal', variable=m_cut, command=redraw_m, showvalue=False,
                 length=150, bg=CARD, fg=INK, troughcolor=FIELD, highlightthickness=0, sliderrelief='flat',
                 activebackground=ACCENT).pack(side='left')
        tk.Button(mrow, text='⌂', command=zp_m.reset, font=(FONT, 11, 'bold'), width=3, relief='flat', bg=FIELD,
                  fg=INK, activebackground=EDGE, activeforeground=INK, cursor='hand2').pack(side='left', padx=(8, 0))
        # ---- lignes (à gauche) : une ligne = un cadre ; clic = sélection (surlignée + seule en couleur sur la carte)
        SELBG, HOVBG = '#2f4558', '#2a303a'
        head_ = tk.Frame(rows, bg=CARD)
        head_.pack(fill='x', pady=(0, 4))
        tk.Label(head_, text='Matériau du plan', font=(FONT, 9, 'bold'), fg=MUTED, bg=CARD, width=36,
                 anchor='w').pack(side='left', padx=(28, 0))
        tk.Label(head_, text='Remplacer par', font=(FONT, 9, 'bold'), fg=MUTED, bg=CARD).pack(side='left', padx=(22, 0))
        boxes, row_w = {}, {}

        def paint_row(c):
            fr_, bar_, plain_, nl_, ar_ = row_w[c]
            on, hov = mst['sel'] == c, mst['hover'] == c
            bg_ = SELBG if on else HOVBG if hov else CARD
            for w_ in plain_:
                w_.config(bg=bg_)
            bar_.config(bg=ACCENT if on else bg_)
            nl_.config(fg='white' if on else INK, font=(FONT, 9, 'bold' if on else 'normal'))
            ar_.config(fg=ACCENT if cur[c] != c else MUTED, text='➜' if cur[c] != c else '→',
                       font=(FONT, 10, 'bold') if cur[c] != c else (FONT, 9))

        def select_row(c, toggle=True):
            old = mst['sel']
            mst['sel'] = None if (toggle and old == c) else c
            for c_ in {old, c} - {None}:
                paint_row(c_)
            update_banner()
            if mst['sel'] is not None and mst['sel'] != old:
                flash_sel()                        # nouveau matériau choisi : il clignote en jaune
            else:
                mst['flash'] = None
                update_later(0)

        def hover_row(c):
            """survol : ligne teintée seulement (la carte ne change qu'au clic, pour ne pas tromper)"""
            old = mst['hover']
            if old == c:
                return
            mst['hover'] = c
            for c_ in {old, c} - {None}:
                paint_row(c_)
        for i, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            g = pl['materials'][str(i)]
            name, _rgb, _nat = info.get(g, (f'matériau inconnu {g[:8]}', (128, 128, 128), False))
            oc = orig_col[i]
            name_of[oc] = (name, n)
            fr_ = tk.Frame(rows, bg=CARD, cursor='hand2')
            fr_.pack(fill='x', pady=1)
            bar_ = tk.Frame(fr_, bg=CARD, width=4)
            bar_.pack(side='left', fill='y')
            sw = tk.Label(fr_, text='   ', bg=oc, bd=1, relief='flat')
            sw.pack(side='left', padx=(8, 8), pady=4)
            nl = tk.Label(fr_, text=f'{name}  ({n} cubes)', font=(FONT, 9), fg=INK, bg=CARD, anchor='w', width=36)
            nl.pack(side='left')
            ar = tk.Label(fr_, text='→', font=(FONT, 9), fg=MUTED, bg=CARD, width=2)
            ar.pack(side='left', padx=4)
            var = tk.StringVar(value=label_of.get(g, ''))
            cb = ttk.Combobox(fr_, textvariable=var, values=choices, state='readonly', width=30, font=(FONT, 9))
            cb.pack(side='left', pady=3)
            sw2 = tk.Label(fr_, text='   ', bg=oc)
            sw2.pack(side='left', padx=(8, 8))
            row_w[oc] = (fr_, bar_, (fr_, nl, ar), nl, ar)
            var_of[oc] = var
            for w_ in (fr_, sw, nl, ar, sw2):
                w_.bind('<Button-1>', lambda e, c=oc: select_row(c), add='+')
                w_.bind('<Enter>', lambda e, c=oc: hover_row(c), add='+')
                w_.bind('<Leave>', lambda e: hover_row(None), add='+')
            cb.bind('<Button-1>', lambda e, c=oc: select_row(c, toggle=False), add='+')   # liste ouverte = ligne choisie

            def on_pick(_e=None, v=var, s=sw2, c=oc):
                gg = guid_of.get(v.get())
                if gg:
                    cur[c] = vue3d.color(gg)
                    s.config(bg=cur[c])
                    paint_row(c)
                    select_row(c, toggle=False)
                    update_banner()
                    update_later(0)
                    l_changed.config(text=f'{sum(1 for k, v_ in cur.items() if v_ != k)} matériau(x) changé(s)')
            cb.bind('<<ComboboxSelected>>', on_pick)
            boxes[i] = (g, var, sw2, oc)

        def reset_all():
            for i, (g, var, s2, oc) in boxes.items():
                var.set(label_of.get(g, ''))
                cur[oc] = oc
                s2.config(bg=oc)
                paint_row(oc)
            l_changed.config(text='aucun matériau changé')
            update_banner()
            update_later(0)
        update_banner()
        foot = tk.Frame(rows, bg=CARD)
        foot.pack(fill='x', pady=(10, 0))
        l_changed = label(foot, 'aucun matériau changé', 9, True, fg=ACCENT)
        l_changed.pack(side='left', padx=(8, 0))
        tk.Button(foot, text='↺  Tout remettre', command=reset_all, relief='flat', bd=0, padx=8, pady=2,
                  font=(FONT, 8), bg=FIELD, fg='#c4c9d2', activebackground=EDGE, activeforeground='white',
                  cursor='hand2').pack(side='right')

        def save_new():
            repl = {i: guid_of[v.get()] for i, (g, v, _s, _c) in boxes.items()
                    if v.get() in guid_of and guid_of[v.get()] != g}
            if not repl:
                messagebox.showinfo('Matériaux', 'Aucun matériau changé.', parent=win)
                return
            name = simpledialog.askstring('Matériaux', 'Nom du nouveau plan :', parent=win,
                                          initialvalue=pl['name'] + ' (perso)')
            if not name:
                return
            fname = re.sub(r'[^\w\- ]', '_', name).strip() or 'plan'
            out = os.path.join(engine.plans_dir, fname + '.ecplan')
            if os.path.exists(out) and not messagebox.askyesno('Matériaux', f'« {fname} » existe déjà. Le remplacer ?',
                                                               parent=win):
                return
            new = plans.replace_materials(pl, repl, natural)
            new['name'] = name
            plans.save(new, out)
            src_meta = engine.library()['plans'].get(os.path.basename(plan_paths[sel[0]])) or {}
            if src_meta:                          # même catégorie et même icône que l'original
                engine.set_plan_meta(out, src_meta.get('categorie', ''), src_meta.get('icone'))
            log(f'plan « {name} » enregistré avec {len(repl)} matériau(x) changé(s)')
            win.destroy()
            refresh_plans()
            if out in plan_paths:
                plan_list.selection_clear(0, 'end')
                plan_list.selection_set(plan_paths.index(out))
                preview_plan()
        bot = tk.Frame(win, bg='#20242c')
        bot.pack(fill='x', pady=(12, 0))
        button(bot, '💾  Enregistrer comme nouveau plan…', save_new, OKBTN, 9).pack(side='right', padx=(0, 12),
                                                                                   pady=10)
        button(bot, 'Annuler', win.destroy, '#4a5262', 9).pack(side='right', padx=(0, 8))
        win.bind('<Escape>', lambda e: win.destroy())
        attach_tips(win)
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
        win.geometry(f'+{max(0, x)}+{max(0, root.winfo_rooty() + 40)}')
        root._mat_win = (win, mcv, draw_m, boxes, select_row, cur, zp_m, update_map, mst)      # pour les tests
        root._mat_vm = vm
        draw_m()
        if vm is not None:
            A_FERMER.append(vm.arreter)
            win.bind('<Destroy>', lambda e: vm.arreter() if e.widget is win else None, add='+')
            tick_vm()
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            win.deiconify()
            dark_title(win)
    style.configure('Dark.Treeview', background=FIELD, fieldbackground=FIELD, foreground=INK, rowheight=24,
                    bordercolor=EDGE, lightcolor=FIELD, darkcolor=FIELD, font=(FONT, 9))
    style.map('Dark.Treeview', background=[('selected', ACCENT)], foreground=[('selected', 'white')])
    style.configure('Dark.Treeview.Heading', background='#20242c', foreground=MUTED, relief='flat',
                    font=(FONT, 9, 'bold'), bordercolor=EDGE, lightcolor='#20242c', darkcolor='#20242c')
    style.map('Dark.Treeview.Heading', background=[('active', EDGE)])

    def chests_ui():
        """fenêtre « Coffres du plan » : liste groupée par nom, sélection multiple, renommage en lot"""
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        path = plan_paths[sel[0]]
        try:
            pl = plans.load(path)
        except Exception as e:
            messagebox.showwarning('Plan', f'Plan illisible :\n{e}')
            return
        ch = plans.chests(pl)
        if not ch:
            messagebox.showinfo('Coffres', f'Le plan « {pl["name"]} » ne contient aucun coffre.')
            return
        infos = {i: vue3d.entity_info(e) for i, e in ch}
        state = {'dirty': False}
        win = tk.Toplevel(root)
        win.withdraw()
        win.title(f'Coffres du plan « {pl["name"]} »')
        win.configure(bg=CARD)
        win.transient(root)
        win.minsize(1080, 600)
        tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
        top = tk.Frame(win, bg=CARD)
        top.pack(fill='x', padx=18, pady=(12, 6))
        label(top, f'📦  Coffres du plan « {pl["name"]} »', 12, True).pack(anchor='w')
        l_count = label(top, '', 9, fg=MUTED)
        l_count.pack(anchor='w', pady=(2, 0))
        label(top, 'Liste : clic sur un groupe = tous ses coffres · Ctrl + clic = ajouter / retirer · Maj + clic = '
                   'plage.   Carte : clic sur un coffre = le choisir · Ctrl + clic = ajouter / retirer · clic puis molette = '
                   'zoom · glisser = déplacer', 8, fg=MUTED, wraplength=1000).pack(anchor='w', pady=(4, 0))
        panes = tk.Frame(win, bg=CARD)
        panes.pack(fill='both', expand=True, padx=18)
        mid = tk.Frame(panes, bg=EDGE, padx=1, pady=1)
        mid.pack(side='left', fill='both', expand=True)
        # carte 3D des coffres (à droite)
        mapf = tk.Frame(panes, bg=CARD)
        mapf.pack(side='left', fill='both', padx=(12, 0))
        mrow = tk.Frame(mapf, bg=CARD)
        mrow.pack(fill='x', pady=(0, 4))
        mcv = tk.Canvas(mapf, width=470, height=400, bg='#1f232a', highlightthickness=1, highlightbackground=EDGE)
        mcv.pack(fill='both', expand=True)
        cu_, en_, sz_ = vue3d.cubes(pl, 0)
        chest_idx = {i for i, _e in ch}
        tops = [ey + (inf['aabb'][1][1] if inf.get('aabb') else 1) for _x, ey, _z, inf in en_
                if inf['idx'] in chest_idx]
        mstate = {'view': 0, 'press_state': 0, 'job': None}
        m_cut = tk.IntVar(value=min(sz_[1], int(max(tops) + 1.999)) if tops else 0)
        zp_map = ZoomPan(mcv)
        mcv.bind('<Configure>', lambda e: redraw_map(), add='+')

        SEL_ST, OTH_ST = ('#ffd84a', '#ffffff', 2), ('#b8742e', None, 1)
        mstate.update(items={}, shown=set())

        def style_(inf):
            if inf['idx'] not in chest_idx:
                return None
            return SEL_ST if inf['idx'] in mstate['shown'] else OTH_ST

        def raise_sel():                                       # sélection au premier plan (après chaque dessin)
            for idx in mstate['shown']:
                for iid, _f in mstate['items'].get(idx, ()):
                    mcv.tag_raise(iid)

        def legend_txt():
            return (f'jaune : sélection ({len(mstate["shown"])}) · orange : autres coffres · coupe à '
                    f'{m_cut.get() or sz_[1]} m · clic puis molette : zoom · glisser : déplacer')

        def draw_map():
            mstate['job'] = None
            mstate['shown'] = set(selected())
            for _x, _y, _z, inf in en_:
                if inf['idx'] in chest_idx:
                    inf['name'] = pl['entities'][inf['idx']].get('name')
            zp_map.view.set_scene(cu_, en_, sz_, view=mstate['view'], y_max=m_cut.get() or None, keep_view=True,
                                  names=engine.names, on_click=map_click, dim_cubes=0.32, ent_style=style_,
                                  hide_covered=False, click_hint='(clic : choisir · Ctrl + clic : ajouter / retirer)',
                                  ent_items=mstate['items'], on_entities=raise_sel, legend=legend_txt())

        def recolor_map(sel_=None):
            """sélection mise en valeur SANS redessiner : seules les faces des coffres changés sont recolorées"""
            sel_ = set(selected()) if sel_ is None else sel_
            for _x, _y, _z, inf in en_:                            # noms à jour pour l'infobulle
                if inf['idx'] in chest_idx:
                    inf['name'] = pl['entities'][inf['idx']].get('name')
            changed = sel_ ^ mstate['shown']
            mstate['shown'] = set(sel_)
            for idx in changed:
                col, ol, ow = SEL_ST if idx in sel_ else OTH_ST
                for iid, f in mstate['items'].get(idx, ()):
                    mcv.itemconfigure(iid, fill=vue3d.shade(col, f), outline=ol or vue3d.shade(col, 0.45),
                                      width=ow)
            raise_sel()
            zp_map.view.opts['legend'] = legend_txt()
            zp_map.view.draw_hud()

        def redraw_map(*_a):
            if mstate['job']:
                win.after_cancel(mstate['job'])
            mstate['job'] = win.after(60, draw_map)
        zp_map.redraw = redraw_map
        mcv.bind('<ButtonPress-1>', lambda e: mstate.update(press_state=e.state), add='+')

        def map_click(inf):
            if zp_map.dragged():
                return
            iid = f'c{inf["idx"]}'
            if not tv.exists(iid):
                return
            if mstate['press_state'] & 0x4:                     # Ctrl : ajouter / retirer
                (tv.selection_remove if iid in tv.selection() else tv.selection_add)(iid)
            else:
                tv.selection_set(iid)
            tv.see(iid)

        def turn_map(d):
            mstate['view'] = (mstate['view'] + d) % 4
            redraw_map()
        for t_, d_ in (('⟲', -1), ('⟳', 1)):
            tk.Button(mrow, text=t_, command=lambda d_=d_: turn_map(d_), font=(FONT, 11, 'bold'), width=3,
                      relief='flat', bg=FIELD, fg=INK, activebackground=EDGE, activeforeground=INK,
                      cursor='hand2').pack(side='left', padx=(0, 4))
        label(mrow, '  coupe :', 9, fg=MUTED).pack(side='left')
        tk.Scale(mrow, from_=0, to=sz_[1], orient='horizontal', variable=m_cut, command=redraw_map,
                 showvalue=False, length=150, bg=CARD, fg=INK, troughcolor=FIELD, highlightthickness=0,
                 sliderrelief='flat', activebackground=ACCENT).pack(side='left')
        tk.Button(mrow, text='⌂', command=zp_map.reset, font=(FONT, 11, 'bold'), width=3, relief='flat', bg=FIELD,
                  fg=INK, activebackground=EDGE, activeforeground=INK, cursor='hand2').pack(side='left', padx=(8, 0))
        tv = ttk.Treeview(mid, columns=('type', 'pos', 'contenu'), selectmode='extended', style='Dark.Treeview',
                          height=14)
        for col_, txt_, w_ in (('#0', 'Nom', 200), ('type', 'Type', 140), ('pos', 'Position (m)', 150),
                               ('contenu', 'Contenu', 70)):
            tv.heading(col_, text=txt_, anchor='w')
            tv.column(col_, width=w_, anchor='w', stretch=col_ == '#0')
        sb = ttk.Scrollbar(mid, orient='vertical', command=tv.yview, style='Dark.Vertical.TScrollbar')
        tv.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        tv.pack(side='left', fill='both', expand=True)
        tv.tag_configure('group', foreground='#f0c674', font=(FONT, 9, 'bold'))
        tv.tag_configure('noname', foreground=MUTED)
        tv.bind('<Enter>', lambda e: wheel_target.update(w=None))

        def pos_key(i):
            u = pl['entities'][i]['u']
            return (-round(u[1] / 16384, 1), round(u[0] / 16384, 1), round(u[2] / 16384, 1))

        def fill(keep=()):
            opened = {iid for iid in tv.get_children('') if tv.item(iid, 'open')}
            tv.delete(*tv.get_children(''))
            groups = {}
            for i, e in ch:
                groups.setdefault(e.get('name') or '', []).append(i)
            for nm in sorted(groups, key=lambda s: (s == '', s.lower())):
                ids = sorted(groups[nm], key=pos_key)
                gid = 'g:' + nm
                tv.insert('', 'end', iid=gid, text=f'{nm or "(sans nom)"}   ·   {len(ids)} coffre(s)',
                          open=(gid in opened or len(ch) <= 40 or any(f'c{i}' in keep for i in ids)),
                          tags=('group',))
                for i in ids:
                    inf = infos[i]
                    u = pl['entities'][i]['u']
                    pos = f'x {u[0] / 16384:.1f} · z {u[2] / 16384:.1f} · h {u[1] / 16384:.1f}'
                    cont = 'vide' if not inf.get('items') else f'{inf["items"]} empl.'
                    tv.insert(gid, 'end', iid=f'c{i}', text=pl['entities'][i].get('name') or '(sans nom)',
                              values=(inf.get('game_name') or 'Coffre', pos, cont),
                              tags=() if pl['entities'][i].get('name') else ('noname',))
            keep_ = [k for k in keep if tv.exists(k)]
            if keep_:
                tv.selection_set(keep_)
                tv.see(keep_[0])
            named = sum(1 for _i, e in ch if e.get('name'))
            l_count.config(text=f'{len(ch)} coffre(s), dont {named} nommé(s)' +
                                ('   ·   modifications non enregistrées' if state['dirty'] else ''),
                           fg=WARN if state['dirty'] else MUTED)
            sel_changed()

        def selected():
            out = []
            for iid in tv.selection():
                kids = tv.get_children(iid) if iid.startswith('g:') else (iid,)
                out += [int(k[1:]) for k in kids]
            return sorted(set(out), key=pos_key)

        def sel_changed(_e=None):
            ids = selected()
            n = len(ids)
            cur_names = {pl['entities'][i].get('name') or '' for i in ids}
            if not n:
                txt_ = 'Aucun coffre sélectionné'
            elif len(cur_names) == 1:
                txt_ = (f'{n} coffre(s) sélectionné(s)  ·  nom actuel : '
                        f'{next(iter(cur_names)) or "(sans nom)"}')
            else:
                txt_ = f'{n} coffre(s) sélectionné(s)  ·  noms actuels différents ({len(cur_names)})'
            l_sel.config(text=txt_)
            set_enabled(act_btns, n > 0)
            if mstate['items']:
                recolor_map()
            else:
                redraw_map()
            # le champ suit la sélection (nom actuel commun) tant qu'on n'y a rien tapé soi-même
            if not state.get('typed'):
                state['prog'] = True
                name_var.set(next(iter(cur_names)) if len(cur_names) == 1 else '')
                state['prog'] = False
        tv.bind('<<TreeviewSelect>>', sel_changed)
        # renommage
        bot = tk.Frame(win, bg=CARD)
        bot.pack(fill='x', padx=18, pady=(10, 4))
        l_sel = label(bot, '', 9, True, fg=ACCENT)
        l_sel.grid(row=0, column=0, columnspan=3, sticky='w')
        label(bot, 'Nouveau nom à donner aux coffres sélectionnés :', 9, fg=MUTED).grid(
            row=1, column=0, columnspan=3, sticky='w', pady=(8, 0))
        name_var = tk.StringVar()
        ent = tk.Entry(bot, textvariable=name_var, font=(FONT, 10), bg=FIELD, fg=INK, insertbackground=INK,
                       relief='flat', highlightthickness=1, highlightbackground=EDGE, highlightcolor=ACCENT,
                       width=30)
        ent.grid(row=2, column=0, sticky='w', ipady=4, pady=(4, 0))
        # toute modification du champ qui ne vient pas de l'appli (frappe, collage…) = saisie de l'utilisateur
        name_var.trace_add('write', lambda *_a: None if state.get('prog') else state.update(typed=True))
        num_var = tk.BooleanVar(value=False)
        act_btns = []

        def rename(clear=False):
            ids = selected()
            if not ids:
                return
            nm = '' if clear else name_var.get().strip()
            if not clear and not nm:
                messagebox.showinfo('Coffres', 'Tape d\'abord un nom.', parent=win)
                return
            for k, i in enumerate(ids, 1):
                plans.set_chest_name(pl['entities'][i], f'{nm} {k}' if (nm and num_var.get() and len(ids) > 1)
                                     else nm)
            state['dirty'] = True
            state['typed'] = False                 # le champ suit de nouveau la sélection
            fill(keep=[f'c{i}' for i in ids])
        b_ren = button(bot, '✏  Renommer la sélection', rename, ACCENT, 9)
        b_ren.grid(row=2, column=1, padx=(8, 0), pady=(4, 0))
        b_clr = button(bot, '⌫  Effacer le nom', lambda: rename(True), '#4a5262', 9)
        b_clr.grid(row=2, column=2, padx=(6, 0), pady=(4, 0))
        act_btns += [(b_ren, ACCENT), (b_clr, '#4a5262')]
        sw = switch(bot, 'Numéroter (NOM 1, NOM 2…)', num_var, None,
                    'Ajoute un numéro à chaque coffre renommé, dans l\'ordre : du plus haut au plus bas, puis '
                    'd\'ouest en est.')
        sw.grid(row=3, column=0, columnspan=3, sticky='w', pady=(8, 0))
        qs = tk.Frame(bot, bg=CARD)
        qs.grid(row=0, column=3, rowspan=4, sticky='ne', padx=(20, 0))
        bot.columnconfigure(3, weight=1)
        for txt_, fn in (('Tout sélectionner', lambda: tv.selection_set(tv.get_children(''))),
                         ('Aucun', lambda: tv.selection_remove(tv.selection()))):
            tk.Button(qs, text=txt_, command=fn, relief='flat', bd=0, padx=8, pady=2, font=(FONT, 8), bg=FIELD,
                      fg='#c4c9d2', activebackground=EDGE, activeforeground='white',
                      cursor='hand2').pack(side='top', anchor='e', pady=(0, 4))
        ent.bind('<Return>', lambda e: rename())

        def write(new=False):
            out = path
            if new:
                nm = simpledialog.askstring('Coffres', 'Nom du nouveau plan :', parent=win,
                                            initialvalue=pl['name'] + ' (coffres nommés)')
                if not nm:
                    return
                fname = re.sub(r'[^\w\- ]', '_', nm).strip() or 'plan'
                out = os.path.join(engine.plans_dir, fname + '.ecplan')
                if os.path.exists(out) and not messagebox.askyesno('Coffres', f'« {fname} » existe déjà. Le '
                                                                   'remplacer ?', parent=win):
                    return
                pl2 = dict(pl, name=nm)
                plans.save(pl2, out)
                src = engine.library()['plans'].get(os.path.basename(path)) or {}
                if src:
                    engine.set_plan_meta(out, src.get('categorie', ''), src.get('icone'))
            else:
                plans.save(pl, out)
            named = sum(1 for _i, e in ch if e.get('name'))
            log(f'plan {os.path.basename(out)} : {named} coffre(s) nommé(s) sur {len(ch)}')
            state['dirty'] = False
            win.destroy()
            refresh_plans()
            if engine.paste_plan == out:
                reanalyse()

        def close():
            if state['dirty'] and not messagebox.askyesno('Coffres', 'Fermer sans enregistrer les nouveaux '
                                                          'noms ?', parent=win, icon='warning'):
                return
            win.destroy()
        bar = tk.Frame(win, bg='#20242c')
        bar.pack(fill='x', pady=(10, 0))

        def nommer_monde():
            """09/12 : plan déjà posé en jeu (coffres sans nom) -> noms du plan écrits dans le monde"""
            if state['dirty']:
                messagebox.showinfo('Coffres', "Enregistre d'abord les noms dans le plan.", parent=win)
                return
            if not messagebox.askyesno(
                    'Coffres', "Donner aux coffres de ce plan, déjà posé dans ton monde, les noms du plan ? Le jeu "
                    "doit être au menu principal ou fermé. Le monde actuel est gardé avant (« Annuler la dernière "
                    "copie » le remet).", parent=win):
                return
            try:
                r_ = engine.nommer_coffres(path)
            except Exception as e:      # noqa: BLE001
                messagebox.showwarning('Coffres', f'Impossible :\n{e}', parent=win)
                log(f'noms des coffres : {e}')
                return
            messagebox.showinfo('Coffres', f"Coffres nommés : {r_['nommes']} (déjà nommés : {r_['deja']}, "
                                f"retrouvés : {r_['trouves']} sur {r_['plan']}).\n\nRelance ton monde dans le jeu.",
                                parent=win)
        b_nm = button(bar, 'Nommer ces coffres dans mon monde', nommer_monde, '#4a5262', 9)
        b_nm.pack(side='left', padx=(12, 0), pady=10)
        add_tip(b_nm, 500, "Le plan est déjà posé en jeu (coffres sans nom) : retrouve ses coffres dans la sauvegarde "
                           "et leur donne les noms du plan. Jeu au menu principal ou fermé.", wrap=420)
        button(bar, 'Enregistrer dans le plan', write, OKBTN, 9).pack(side='right', padx=(0, 12), pady=10)
        button(bar, 'Enregistrer comme nouveau plan…', lambda: write(True), '#4a5262', 9).pack(side='right',
                                                                                               padx=(0, 8))
        button(bar, 'Annuler', close, '#4a5262', 9).pack(side='right', padx=(0, 8))
        win.protocol('WM_DELETE_WINDOW', close)
        win.bind('<Escape>', lambda e: close())
        fill()
        attach_tips(win)
        win.update_idletasks()
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
        win.geometry(f'+{max(0, x)}+{max(0, root.winfo_rooty() + 60)}')
        root._chests_win = (win, tv, name_var, num_var, rename, write, mcv, draw_map, map_click, en_)  # tests
        root._zp_map = zp_map
        root._wheel_target = wheel_target
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            win.deiconify()
            dark_title(win)
            ent.focus_set()

    # 21/11 FANTÔME : la copie PRÉPARÉE s'affiche PAR-DESSUS LE JEU (tools/fantome.py, caméra du jeu lue en mémoire,
    # lecture seule). demande : « le plan doit bouger QUE si je place un bloc » -> le fantôme ne décide rien : le
    # compagnon (mode « coller un plan ») détecte le bloc destination posé en jeu, prépare la copie, et écrit
    # compagnon/fantome.json (plan, rotation, dest = point d'ancrage réellement collé, état) ; le fantôme suit.
    fantome_p = {'p': None}
    fantome_etat = {'dernier': None}
    plan_masque = {'v': False}            # 22/11 : plan choisi masqué (fantôme vide, sélection gardée)
    REGL_F = os.path.join(engine.work, 'fantome_reglages.json')
    try:
        import json as _js
        _rg0 = _js.load(open(REGL_F, encoding='utf-8'))
    except (OSError, ValueError):
        _rg0 = {}
    opac_var = tk.IntVar(value=max(10, min(100, int(_rg0.get('opacite', 60)))))
    objets_var = tk.BooleanVar(value=bool(_rg0.get('objets', True)))    # 21/11 : objets dans le fantôme
    apercu_var = tk.BooleanVar(value=bool(_rg0.get('suivre_apercu', False)))   # 21/11 : DÉCOCHÉE par défaut

    def sauver_opacite():
        try:
            import json as _js
            sauver_reglage_fantome(opacite=opac_var.get(), objets=objets_var.get(), suivre_apercu=apercu_var.get())
        except OSError:
            pass

    def zone_et_ecrase(d_):
        """pour le fantôme : zone de la base (voxels, arrondie aux morceaux de 8 comme la vraie limite) et
        colonnes (2 × 2 voxels) de constructions existantes écrasées, décalées du déplacement non validé"""
        out_ = {}
        try:
            zc_ = zone_copie()
            if zc_:
                (_n, mn_, mx_), (lo_, _hi), dep_ = zc_
                out_['zone'] = {'mn': [mn_[0], mn_[2]], 'mx': [mx_[0], mx_[2]], 'y': lo_[1], 'depasse': bool(dep_)}
            pv_ = (engine.plan or {}).get('preview') or {}
            pz_ = pv_ or (engine.error_preview or {})
            # toutes les zones de bases (fantôme : contrôle de la position suivie, même sur une autre base)
            out_['zones'] = [{'mn': [v // 8 * 8 for v in (zz[1][0], zz[1][2])],
                              'mx': [-(-v // 8) * 8 for v in (zz[2][0], zz[2][2])]} for zz in pz_.get('zones') or []]
            if pv_.get('over') and not any(d_):          # après un déplacement : connues au prochain calcul
                (lo0, hi0) = pv_['dst']
                out_['ecrase'] = [list(q) for q in pv_['over'][:3000]]
                out_['ecrase_y'] = [lo0[1], hi0[1] + 1]
        except Exception:
            pass
        return out_

    # 22/11 (demande : « voir le patron que j'ai copié bouger en fonction de là où je vise ») : COPIE D'UN CADRE ->
    # dès que les 2 blocs cadre sont trouvés, leur contenu devient un plan provisoire (compagnon/copie_fantome.ecplan,
    # hors de la liste des plans) que le fantôme affiche comme un plan : il suit la visée, Maj + flèches changent le
    # bloc d'accroche, et en jeu F8 le colle en direct (Flameforger) ; ensuite il est rangé jusqu'au prochain cadre.
    COPIE_F = os.path.join(engine.work, 'copie_fantome.ecplan')
    copie_f = {'cle': None, 'pl': None, 'v': 0, 'cours': False, 'rangee': None}
    engine.copie_fantome = None          # chemin du plan provisoire prêt (en_jeu.py : F8 le colle)
    engine.copie_rangee = False          # en_jeu.py : collée / abandonnée -> plus de fantôme pour ce cadre
    engine.copie_source = None           # {'ancre', 'marqueurs'} de l'original (F8 en mode Déplacer)

    def copie_pour_fantome():
        """chemin du plan provisoire de la copie du cadre détecté (None : pas de cadre, plan choisi, en calcul…)"""
        r_ = engine.blocks
        if engine.copie_rangee:
            engine.copie_rangee = False
            copie_f['rangee'] = copie_f['cle'] and copie_f['cle'][0]
        if (not copie_var.get() or engine.paste_plan or not r_ or not r_.get('cadre')
                or engine.last_data is None):
            engine.copie_fantome = None
            return None
        cl_ = r_['cadre'][1]
        cadre_ = tuple(sorted(tuple(map(tuple, copier.bbox(c))) for c in cl_))
        if copie_f['rangee'] == cadre_:
            engine.copie_fantome = None
            return None
        copie_f['rangee'] = None
        cle_ = (cadre_, bool(engine.with_objects), id(engine.last_data), bool(engine.cut))
        if cle_ != copie_f['cle'] and not copie_f['cours']:
            copie_f['cours'] = True
            bl_, data_ = r_, engine.last_data

            def extraire():
                try:
                    # 24/11 : nom affiché par le fantôme = le mode choisi (Copier / Déplacer)
                    pl_ = engine.extraire_cadre('Déplacer' if engine.cut else 'Copie', log=lambda *a: None,
                                                blocks=bl_, data=data_)
                    neuf_ = copie_f['pl'] is None or any(pl_.get(c) != copie_f['pl'].get(c) for c in
                                                         ('size', 'voxels', 'entities', 'pieces', 'materials',
                                                          'name'))
                    if neuf_:
                        plans.save(pl_, COPIE_F + '.tmp')
                        os.replace(COPIE_F + '.tmp', COPIE_F)
                        copie_f['v'] += 1
                        copie_f['pl'] = pl_
                    # F8 en mode Déplacer (en_jeu.py) : où était le bloc d'ancrage + blocs repères à retirer
                    (l1_, _h1), (l2_, _h2) = copier.bbox(bl_['cadre'][1][0]), copier.bbox(bl_['cadre'][1][1])
                    low_ = bl_['cadre'][1][0] if l1_[1] <= l2_[1] else bl_['cadre'][1][1]
                    copie_f['src'] = {'ancre': tuple(copier.bbox(low_)[0]),
                                      'marqueurs': [tuple(q) for c in bl_['cadre'][1] for q in c]}
                    # 25/11 : boîte du cadre + repères (pour la relire en direct à F8 : capture_directe)
                    copie_f['boite'] = {
                        'lo': tuple(min(a, b) for a, b in zip(l1_, l2_)),
                        'hi': tuple(max(a, b) for a, b in zip(_h1, _h2)),
                        'marqueurs': [tuple(q) for c in bl_['cadre'][1] for q in c]
                        + [tuple(q) for q in (bl_['dest'][1] if bl_.get('dest') else ())]}
                except Exception:
                    copie_f['err'] = 'fantôme (copie du cadre) : ' + traceback.format_exc()   # journal : fil Tk
                    copie_f['pl'] = None
                copie_f['cle'] = cle_
                copie_f['cours'] = False
            threading.Thread(target=extraire, daemon=True).start()
        if copie_f.get('err'):
            log(copie_f.pop('err'))
        ok_ = copie_f['pl'] is not None and copie_f['cle'] and copie_f['cle'][0] == cadre_
        avant_ = engine.copie_fantome
        engine.copie_fantome = COPIE_F if ok_ else None
        engine.copie_source = copie_f.get('src') if ok_ else None
        engine.copie_boite = copie_f.get('boite') if ok_ else None
        if engine.copie_fantome and not avant_:          # nouvelle copie prête : fantôme + canal des raccourcis
            activer_lien(muet=True)
            lancer_fantome()
            ej_ = getattr(root, '_en_jeu', None)
            ej_ = ej_ if ej_ and ej_.pid else None        # 24/11 : aussi l'appli normale, jeu lancé
            log('fantôme : copie du cadre affichée — elle suit le bloc que tu vises'
                + (f" ; {ej_.t['touche_coller']} la colle" if ej_ else ''))
            if ej_:
                root._en_jeu.dire(f"Copie du cadre prête : vise et appuie sur {root._en_jeu.t['touche_coller']} "
                                  + ("pour la DÉPLACER (l'original sera retiré)." if engine.cut else
                                     "pour la coller."), 6000)
        return engine.copie_fantome

    def etat_copie(c_):
        """état du fantôme pour la copie du cadre (plan provisoire c_) : à sa destination si la copie est prête"""
        base_ = {'plan_file': os.path.basename(c_), 'chemin': c_, 'v': copie_f['v'], 'copie': True,
                 'plan': 'copie du cadre', 'rotation': engine.rotation, 'port': lien.port if lien_c['actif'] else None,
                 'ancre': ancre_json(engine.ancre)}
        p_ = engine.plan
        if p_ and p_.get('t') is not None and not p_.get('plan_file'):
            try:                             # même position que la copie préparée (transformation réelle)
                t0_ = plans.transform_for(copie_f['pl'], (0, 0, 0), p_['rotation'])
                dv_ = deplacement()
                d_ = dv_ or (0, 0, 0)
                dest_ = [int(a - b + c) for a, b, c in zip(p_['t'].D, t0_.D, d_)]
                return dict(base_, rotation=p_['rotation'], dest=dest_, etat='pret', d=[int(v) for v in d_],
                            figee=dv_ is not None, port=lien.port,
                            dbloc=[int(v) for v in p_['dbloc']] if p_.get('dbloc') else None,
                            message=texte_zone()[0] if p_.get('preview') else '', **zone_et_ecrase(d_))
            except Exception:
                log('fantôme (copie du cadre) : ' + traceback.format_exc())
        return dict(base_, dest=None, etat='attente', message='')

    def etat_fantome():
        """{'plan_file', 'plan', 'rotation', 'dest', 'etat', 'message'} de la copie en cours (ou en attente)"""
        p_ = engine.plan
        cf_ = getattr(engine, 'coffre_fantome', None)     # 24/11 : coffre pris (Maj + X) : il suit la visée
        # 24/11 (demande : « après un 1er déplacement le fantôme du coffre met du temps à venir ») : le coffre pris ne
        # dépend pas de l'analyse de la sauvegarde -> montré même pendant qu'elle tourne (le jeu vient d'enregistrer)
        if cf_ and not engine.paste_plan and os.path.exists(cf_['chemin']):
            if not cf_.get('lance'):
                cf_['lance'] = True
                activer_lien(muet=True)
                lancer_fantome()
            return {'plan_file': os.path.basename(cf_['chemin']), 'chemin': cf_['chemin'], 'v': cf_['v'],
                    'copie': True, 'coffre': True, 'plan': cf_['nom'], 'rotation': int(cf_.get('rotation') or 0), 'dest': None, 'etat': 'attente', 'message': '',
                    'coffre_origine': cf_.get('origine')}
        # 25/11 : zone sans bloc (Maj + C) : fantôme lancé dès le 1er coin (cadre jaune), puis la zone capturée suit
        # la visée comme le coffre pris (pas besoin de l'analyse de la sauvegarde)
        zf_ = getattr(engine, 'zone_fantome', None)
        if (zf_ or getattr(engine, 'zone_selection', False)) and not engine.paste_plan:
            pr_ = fantome_p['p']
            if pr_ is None or pr_.poll() is not None:
                activer_lien(muet=True)
                lancer_fantome()
        if zf_ and not engine.paste_plan and os.path.exists(zf_['chemin']):
            return {'plan_file': os.path.basename(zf_['chemin']), 'chemin': zf_['chemin'], 'v': zf_['v'],
                    'copie': True, 'plan': zf_['nom'], 'rotation': int(zf_.get('rotation') or 0), 'dest': None,
                    'etat': 'attente', 'message': ''}
        if not busy['v'] and not engine.paste_plan:
            c_ = copie_pour_fantome()
            if c_:
                return etat_copie(c_)
        if busy['v']:
            der_ = fantome_etat['dernier']
            # 26/11 (demande : « toujours un peu lent, en fonction des sauvegardes automatiques ») : chaque sauvegarde
            # du jeu relance l'analyse (quelques secondes) et le fantôme était FIGÉ pendant ce temps (plan choisi,
            # F8, F7 attendaient la fin). Jeu lancé = le plan suit la visée : rien à attendre de l'analyse.
            suit_ = bool(pid_jeu_() or apercu_var.get())
            if suit_ and engine.paste_plan:
                return {'plan_file': os.path.basename(engine.paste_plan), 'rotation': engine.rotation, 'dest': None,
                        'etat': 'attente', 'message': '', 'port': lien.port if lien_c['actif'] else None,
                        'ancre': ancre_json(engine.ancre)}
            if not engine.paste_plan and (engine.copie_rangee or not engine.copie_fantome):
                return {'plan_file': None, 'etat': 'rien'}       # plan posé / copie collée : disparaît tout de suite
            if suit_ and der_ and der_.get('copie'):
                return dict(der_, rotation=engine.rotation)
            if fantome_prov['v']:                            # rotation : position provisoire exacte, tout de suite
                return fantome_prov['v']
            if recalcul_vu['v'] and der_ and der_.get('dest'):   # ancrage, valider… : « calcul » (rendu masqué)
                return dict(der_, etat='calcul')
            # 25/11 (demande : « les plans fantômes ont du mal à tourner rapidement ») : plan / copie qui SUIT LA VISÉE
            # (pas de destination calculée) : la rotation ne dépend pas de l'analyse -> envoyée tout de suite (avant :
            # rien jusqu'à la fin de l'analyse relancée par la rotation)
            if der_ and der_.get('plan_file') and der_.get('dest') is None and der_.get('rotation') != engine.rotation:
                return dict(der_, rotation=engine.rotation)
            return None                                      # sauvegarde automatique : le fantôme ne bouge pas
        if p_ and p_.get('plan_file') and p_.get('dest_lo') is not None:
            dv_ = deplacement()
            d_ = dv_ or (0, 0, 0)                            # décalage pas encore validé : visible tout de suite
            # raccourcis du fantôme (flèches, Pg↑/Pg↓, F7, F9, F5) -> /action de la vue reliée (port ci-dessous)
            return {'plan_file': p_['plan_file'], 'plan': p_.get('plan_name'), 'rotation': p_['rotation'],
                    'dest': [int(a + b) for a, b in zip(p_['dest_lo'], d_)], 'etat': 'pret',
                    'message': texte_zone()[0] if p_.get('preview') else '', 'd': [int(v) for v in d_],
                    'figee': dv_ is not None, 'port': lien.port,
                    # rotation F7 affichée tout de suite par le fantôme : même ancrage que l'appli (ancre_decal)
                    'dbloc': [int(v) for v in p_['dbloc']] if p_.get('dbloc') else None,
                    'ancre': (ancre_json(engine.ancre) if not (engine.blocks or {}).get('last')
                              else None),     # « Recoller au même endroit » : destination exacte, pas d'ancrage
                    **zone_et_ecrase(d_)}
        ep_ = engine.error_preview or {}
        if not p_ and engine.error and ep_.get('dest_lo') is not None:
            return {'plan_file': ep_.get('plan_file'), 'rotation': ep_.get('rotation', 0),
                    'dest': [int(v) for v in ep_['dest_lo']], 'etat': 'erreur', 'message': engine.error,
                    'dbloc': [int(v) for v in ep_['dest_block']] if ep_.get('dest_block') else None,
                    'ancre': ancre_json(engine.ancre), 'port': lien.port, 'd': [0, 0, 0],
                    **zone_et_ecrase((0, 0, 0))}   # zone de la base (rouge : la copie tentée dépasse)
        if engine.paste_plan:
            # 22/11 : 'port' aussi en attente (aucun bloc connu) : sinon F7 du fantôme ne parvenait pas à l'appli
            # (contours tournés, rendu 3D et collage F8 restés à l'ancienne rotation)
            # 22/11 : l'ancrage choisi aussi en attente (le fantôme suit la visée : sinon bloc d'ancrage du plan)
            return {'plan_file': os.path.basename(engine.paste_plan), 'rotation': engine.rotation, 'dest': None,
                    'etat': 'attente', 'message': '', 'port': lien.port if lien_c['actif'] else None,
                    'ancre': ancre_json(engine.ancre)}
        return {'plan_file': None, 'etat': 'rien'}

    def ecrire_fantome():
        """état du fantôme -> compagnon/fantome.json (si changé) ; appelé par le tick ET tout de suite à F8 / Appliquer"""
        try:
            if not busy['v']:
                fantome_prov['v'] = None
                recalcul_vu['v'] = False
            e_ = etat_fantome()
            if e_ is not None and plan_masque['v'] and (engine.paste_plan or e_.get('copie')):
                e_ = {'plan_file': None, 'etat': 'rien'}       # 22/11 : plan masqué (gardé), fantôme vide
            if e_ is not None:
                e_['opacite'] = opac_var.get() / 100           # jauge « Opacité du fantôme »
                e_['objets'] = objets_var.get() or bool(e_.get('coffre'))   # case « Objets » (coffre pris : toujours)
                e_['suivre_apercu'] = apercu_var.get() or bool(e_.get('copie'))   # copie du cadre : suit la visée
                if EN_JEU['pid']:
                    e_['par_menu'] = True                      # fantôme : F8 = coller (Flameforger), pas masquer
                    e_['suivre_apercu'] = True                 # en jeu : le plan suit toujours la visée
                    import en_jeu as _ej
                    e_['touches'] = _ej.pour_fantome(root._en_jeu.t)   # roue crantée : touches du fantôme
                elif getattr(root, '_en_jeu', None) and root._en_jeu.pid:
                    # 24/11 : appli normale, jeu lancé : mêmes raccourcis qu'en jeu (F8 coller, F4 masquer…)
                    import en_jeu as _ej
                    e_['par_menu'] = True
                    e_['suivre_apercu'] = True                 # 26/11 : comme en jeu, le plan suit la visée (F8 y colle)
                    e_['touches'] = _ej.pour_fantome(root._en_jeu.t)
            if e_ is not None and e_ != fantome_etat['dernier']:
                fantome_etat['dernier'] = e_
                import json as _js
                f_ = os.path.join(engine.work, 'fantome.json')
                _js.dump(dict(e_, monde=engine.world), open(f_ + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False)
                os.replace(f_ + '.tmp', f_)
        except Exception:
            log('fantôme : ' + traceback.format_exc())

    def fantome_tick():
        ecrire_fantome()
        # 25/11 (demande : « les fantômes ont du mal à apparaître rapidement ») : jeu lancé -> le fantôme (et son rendu
        # texturé, caméra trouvée) tourne D'AVANCE, sans rien afficher tant qu'il n'y a pas de plan ; avant, il était
        # démarré au 1er plan choisi (démarrage Python + rendu + caméra : plusieurs secondes)
        try:
            ej_ = getattr(root, '_en_jeu', None)
            # 26/11 : seulement l'appli qui répond aux touches (menu en jeu OU appli normale avec un plan en cours)
            import fonctions as _fct            # 07/12 : fantôme lancé d'avance seulement s'il sert (plans, zone, coffre)
            if ej_ is not None and ej_.pid and getattr(ej_, 'en_service', True) and _fct.fantome_utile():
                pr_ = fantome_p['p']
                if pr_ is None or pr_.poll() is not None:
                    activer_lien(muet=True)
                    lancer_fantome()
        except Exception:
            pass
        root.after(80, fantome_tick)
    root.after(1000, fantome_tick)

    def cacher_fantome(v):
        """en_jeu.py : True = fantôme caché dès l'appui sur F8 (écrit TOUT DE SUITE, sans attendre le tick)"""
        plan_masque['v'] = bool(v)
        ecrire_fantome()
    root._etat_fantome = etat_fantome                     # tests invisibles

    def pid_jeu_():
        ej_ = getattr(root, '_en_jeu', None)
        return EN_JEU['pid'] or (ej_.pid if ej_ is not None and ej_.pid else None)

    def autre_fantome():
        """26/11 : un fantôme lancé par l'AUTRE appli (menu en jeu / appli normale) tourne déjà : il lit le même
        fantome.json -> on le garde (en relancer un le tuait, et la fenêtre neuve volait le 1er plan)"""
        try:
            n_ = int(open(os.path.join(engine.work, 'fantome_pid.txt')).read().strip() or 0)
            pr_ = fantome_p['p']
            if not n_ or (pr_ is not None and pr_.pid == n_):
                return False
            import menu_jeu as _mj
            return bool(_mj.python_vivant(n_))
        except (OSError, ValueError, ImportError):
            return False

    def lancer_fantome():
        pr_ = fantome_p['p']
        if (pr_ is None or pr_.poll() is not None) and not os.environ.get('COMPAGNON_INVISIBLE')                 and not autre_fantome():
            fantome_p['p'] = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                            'fantome.py')]
                                              + (['--pid', str(pid_jeu_()), '--avec-jeu'] if pid_jeu_() else []),
                                              creationflags=0x08000000 | 0x4000)   # sans console, priorité basse

    def placer_en_jeu():
        sel = plan_list.curselection()
        if not sel:
            messagebox.showinfo('Plan', 'Choisis d\'abord un plan dans la liste.')
            return
        fichier = os.path.basename(plan_paths[sel[0]])
        plan_masque['v'] = False
        try:
            b_masq.config(text='🙈  Masquer le plan')
        except NameError:
            pass
        if not (engine.paste_plan and os.path.basename(engine.paste_plan) == fichier):
            paste_ui()                                       # mode « coller ce plan » : attend le bloc destination
            # 21/11 : en attendant un NOUVEAU bloc, le plan se pose sur le dernier bloc destination connu (vert)
            recents = [b_ for b_ in engine.blocs_recents(5) if b_.get('quoi', '').startswith('bloc posé')]
            engine.bloc_repli = recents[0] if recents else None
            if engine.bloc_repli:
                try:
                    engine.last_data = open(engine.path, 'rb').read()      # lecture seule de la sauvegarde
                    reanalyse()
                except OSError:
                    pass
        activer_lien(muet=True)                              # canal des raccourcis du fantôme (127.0.0.1)
        # 26/11 (demande : « Placer en jeu me renvoie dans le jeu avant que j'aie validé le message ») : appli
        # normale et jeu lancé avec Flameforger -> plus de message à valider (il décrivait l'ancien mode « pose un
        # bloc destination ») : le plan suit la visée comme dans le menu en jeu ; simple bulle, sans changer de fenêtre
        ej_ = getattr(root, '_en_jeu', None)
        jeu_ = None
        if ej_ is not None and not EN_JEU['pid']:
            jeu_ = ej_.pid
            if not jeu_:
                try:
                    import memoire_jeu as _mjeu
                    jeu_ = _mjeu.trouver_pid() or None
                except Exception:
                    jeu_ = None
                if jeu_:
                    ej_.pid = jeu_                            # raccourcis + « par_menu » du fantôme tout de suite
            if jeu_:
                ecrire_fantome()
        lancer_fantome()
        if not jeu_:
            log(f'fantôme : plan « {fichier} » — pose 1 bloc destination en jeu, le plan s\'affichera dessus')
        if jeu_:
            t_ = ej_.t
            texte_ = (f"Plan « {os.path.splitext(fichier)[0]} » prêt : retourne dans le jeu, il suit ta visée — "
                      f"{t_['touche_coller']} : coller, {t_['touche_tourner']} : tourner, "
                      f"{t_['touche_annuler']} : abandonner.")
            log('fantôme : ' + texte_)
            ej_.dire(texte_, 8000)
        elif EN_JEU['pid']:          # menu en jeu : le plan suit la visée, F8 le colle ; retour direct au jeu
            root._en_jeu.cacher()
            root._en_jeu.dire(f'Plan « {os.path.splitext(fichier)[0]} » : vise et appuie sur '
                              f"{root._en_jeu.t['touche_coller']} pour le coller.")
        elif not os.environ.get('COMPAGNON_INVISIBLE'):
            messagebox.showinfo(
                'Placer en jeu (fantôme)',
                'Retourne dans le jeu (mode fenêtré ou fenêtré sans bordure) et POSE 1 BLOC DESTINATION là où tu '
                'veux le plan : dès que le jeu a sauvegardé, le plan apparaît dessus en fantôme, exactement là où '
                '« Coller » le posera.\n\nPour le déplacer : pose un autre bloc, ou ajuste EN JEU :\n'
                '← → ↑ ↓ : 0,5 m (selon ta caméra)\nPg↑ / Pg↓ : monter / descendre\nMaj + ← → ↑ ↓ / Maj + Pg↑ Pg↓ : prendre le '
                'bloc voisin comme bloc d\'accroche\nF7 : tourner de 90°\n'
                'F5 : revenir au bloc posé\nF9 : valider la position (nouveau calcul)\nF8 : masquer le fantôme\n\n'
                '(La 1re fois, la caméra du jeu est cherchée pendant ~1 minute.)')

    def fermer_fantome():
        pr_ = fantome_p['p']
        if pr_ is not None and pr_.poll() is None:
            pr_.terminate()
    A_FERMER.append(fermer_fantome)

    def masquer_plan(muet=False):
        """22/11 : cacher le fantôme du plan choisi sans l'abandonner ; 2e appel = le réafficher"""
        if not (engine.paste_plan or engine.copie_fantome):
            plan_masque['v'] = False
            if getattr(root, '_en_jeu', None) and not muet:
                root._en_jeu.dire('Aucun plan choisi à masquer.', 3000)
            return False
        plan_masque['v'] = not plan_masque['v']
        nm_ = (os.path.splitext(os.path.basename(engine.paste_plan))[0] if engine.paste_plan
               else 'copie du cadre')
        tm_ = root._en_jeu.t['touche_masquer'] if getattr(root, '_en_jeu', None) else 'F4'
        txt_ = (f'Plan « {nm_} » masqué (gardé) : {tm_} pour le réafficher.' if plan_masque['v'] else
                f'Plan « {nm_} » réaffiché.')
        log(txt_)
        try:
            b_masq.config(text='👁  Réafficher le plan' if plan_masque['v'] else '🙈  Masquer le plan')
        except NameError:
            pass
        if getattr(root, '_en_jeu', None) and not muet:
            root._en_jeu.dire(txt_, 3000)
        return plan_masque['v']

    def vider_appli():
        """22/11 : état d'un lancement neuf (plus de plan, sélection / rotation / ajustements par défaut)"""
        plan_masque['v'] = False
        fantome_prov['v'] = None
        engine.bloc_repli = None
        engine.offset = [0, 0, 0]
        engine.rotation = 0
        rot.set(0)
        ancre_var.set("Milieu de l'arrière")
        engine.ancre = dict(ANCRES)[ancre_var.get()]
        with_obj.set(True)
        try:
            b_masq.config(text='🙈  Masquer le plan')
        except NameError:
            pass
        plan_list.selection_clear()
        stop_paste()                       # plus de plan en cours, fantôme vide (refresh_plans + reanalyse)
        log("appli vidée : état d'un lancement neuf")
        if EN_JEU['pid']:
            root._en_jeu.dire('Appli vidée : aucun plan choisi.', 3000)
    root._masquer_plan, root._vider_appli = masquer_plan, vider_appli       # tests invisibles

    # actions sur le plan choisi (grisées sans sélection), sur 3 lignes : utiliser / en jeu / modifier
    pr1, pr2, pr3 = tk.Frame(prow, bg=CARD), tk.Frame(prow, bg=CARD), tk.Frame(prow, bg=CARD)
    # 25/11 (demande : « Placer en jeu doit être plus gros et en premier, ça reste le mode principal ; Coller ce plan
    # et Même endroit plus petits ») : ligne « En jeu » d'abord
    pr3.pack(fill='x')
    pr1.pack(fill='x', pady=(8, 0))
    pr2.pack(fill='x', pady=(6, 0))
    for fr_, lab_ in ((pr1, 'Utiliser'), (pr3, 'En jeu'), (pr2, 'Modifier')):
        label(fr_, lab_, 9, True, fg=MUTED, width=8).pack(side='left')
    # 25/11 : réglages du fantôme et des pièces de toit rangés dans ⚙ Paramètres
    tk.Checkbutton(PARAM['fantome_av'], text="Suivre l'aperçu de construction (le plan suit le bloc que tu vises)",
                   variable=apercu_var, command=sauver_opacite, bg=CARD, font=(FONT, 9), activebackground=CARD,
                   fg=INK, activeforeground=INK, selectcolor=FIELD, cursor='hand2').pack(anchor='w', pady=2)
    # 25/11 : case « 🏠 Pièces de toit en direct » RETIRÉE (demande : « c'est évident qu'on importe le toit tout le
    # temps ») : « Coller » pose toujours les pièces de toit (en_jeu.EnJeu.avec_pieces)

    def relire_reglages_generaux(boucle=False):
        """26/11 : roue ⚙ page « Paramètres généraux » (en_jeu.REGLAGES_GENERAUX, même fichier fantome_reglages.json) :
        cases de l'appli mises à jour si le fichier a changé (roue ⚙ de cette appli ou de l'autre : menu en jeu)"""
        try:
            import en_jeu as _ej
            v_ = _ej.reglages_generaux(engine.work)
            for cle_, var_ in (('objets', objets_var),
                               ('copier_meubles', with_obj), ('retirer_ressources', retirer_var)):
                if var_.get() != v_[cle_]:
                    var_.set(v_[cle_])
                    if cle_ == 'copier_meubles':
                        engine.with_objects = v_[cle_]
                        reanalyse()
            engine.copie_directe = False
            # 22/12 : réglages aussi modifiables dans la Config de Kiln (édition Kiln) : les autres cases suivent
            import json as _js
            d_ = _js.load(open(os.path.join(engine.work, 'fantome_reglages.json'), encoding='utf-8'))
            for cle_, var_, cmd_ in (('copie_fantome', copie_var, None), ('suivre_apercu', apercu_var, None),
                                     ('vue_dessus', vue_var, vue_change), ('pinceau_terrain', pinceau_var, pinceau_change),
                                     ('opacite', opac_var, None)):
                if cle_ in d_ and var_.get() != d_[cle_]:
                    var_.set(d_[cle_])
                    if cmd_:
                        cmd_()
        except (OSError, ValueError):
            pass
        except Exception:
            log('réglages : ' + traceback.format_exc())
        if boucle:
            root.after(1000, relire_reglages_generaux, True)
    root._relire_reglages = relire_reglages_generaux
    root.after(1000, relire_reglages_generaux, True)
    tk.Checkbutton(PARAM['fantome_av'], text='Objets (le fantôme montre aussi les meubles)', variable=objets_var,
                   command=sauver_opacite, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                   activeforeground=INK, selectcolor=FIELD, cursor='hand2').pack(anchor='w', pady=2)
    opac_fr = tk.Frame(PARAM['fantome'], bg=CARD)          # 25/11 : jauge sur sa propre ligne (alignement)
    opac_fr.pack(anchor='w', fill='x', pady=(4, 2))
    label(opac_fr, 'Opacité du fantôme', 9, fg=INK).pack(side='left', padx=(4, 10))
    tk.Scale(opac_fr, from_=10, to=100, orient='horizontal', variable=opac_var, length=150, showvalue=True,
             resolution=5, bg=CARD, fg=INK, troughcolor=FIELD, highlightthickness=0, bd=0, font=(FONT, 8),
             activebackground=ACCENT, command=lambda _v: sauver_opacite()).pack(side='left')
    # 25/11 (demande : « réduis le texte des paramètres, le détail doit être quand je passe la souris » + « pas de
    # nom de touche comme F8 mais le terme derrière ») : texte court + détail en bulle (0,5 s)
    textes_param = {
        'Meubles, objets et pièces': ('Copier les meubles et objets',
                                      "Copie aussi les meubles, coffres (avec leur contenu) et pièces du cadre ou du "
                                      "plan. Décoché : seuls les blocs sont copiés. Vaut aussi pour « Coller » en jeu."),
        'Vider la zone': ("Vider la zone d'arrivée", None),
        'Bouton « Trier la banque en jeu »': ('Bouton « Trier la banque en jeu »',
                                            "Ajoute « Trier la banque en jeu » dans Chercher dans les coffres : en un clic, "
                                            "jeu lancé, les autres coffres de la base (butin…) sont vidés dans les coffres "
                                            "triés « SECTION - BRUT » / « SECTION - FABRIQUÉ », les plus proches de "
                                            "l'entrée d'abord. Annuler le défait."),
        'Coller sans le vide': ('Coller sans le vide', None),
        'Retirer les ressources': ('Prendre les ressources dans les coffres',
                                      "Au collage en jeu, les ressources du plan sont retirées des coffres de la base "
                                      "(rien n'est collé s'il en manque). « Annuler » les remet dans les coffres."),
        'Voir la copie en fantôme': ('Voir la copie en fantôme', None),
        "Suivre l'aperçu de construction": ("Suivre l'aperçu de construction", None),
        'Objets (le fantôme': ('Objets dans le fantôme', None),
        'Montrer les alentours': ('Montrer les alentours', None),
        'Rendu réaliste': ('Rendu réaliste', None),
        'Notifications': ('Notifications', None),
    }
    details_param = {'Vider la zone': 'Vider la zone', 'Coller sans le vide': 'Coller sans le vide',
                     'Voir la copie en fantôme': 'Voir la copie en fantôme',
                     "Suivre l'aperçu de construction": "Suivre l'aperçu de construction (le plan suit le bloc que tu vises)",
                     'Objets (le fantôme': 'Objets', 'Montrer les alentours': 'Montrer les alentours',
                     'Rendu réaliste': 'Rendu réaliste', 'Notifications': 'Me prévenir'}

    def raccourcir_parametres(parent):
        for w_ in parent.winfo_children():
            raccourcir_parametres(w_)
            if not isinstance(w_, tk.Checkbutton):
                continue
            t_ = str(w_.cget('text'))
            cle_ = next((k for k in textes_param if t_.startswith(k)), None)
            if cle_ is None:
                continue
            court_, det_ = textes_param[cle_]
            det_ = det_ or TIPS.get(details_param.get(cle_, ''), '') or t_
            w_.config(text=court_, wraplength=0)
            w_._tip_fixe, w_._tip_delai = det_, 500
            add_tip(w_, 500, det_, wrap=420)
    for sec_ in PARAM.values():
        raccourcir_parametres(sec_)
    for w_ in opac_fr.winfo_children():
        w_._tip_fixe, w_._tip_delai = ("Transparence du fantôme en jeu : 10 = presque invisible, 100 = opaque."), 500
        add_tip(w_, 500, w_._tip_fixe)
    for fr_, txt_, cmd, col in ((pr1, '📋  Coller ce plan', paste_ui, OKBTN),
                                (pr1, '📍  Même endroit / blocs récents…', blocs_ui, OKBTN),
                                (pr3, '👻  Placer en jeu (fantôme)', placer_en_jeu, OKBTN),
                                (pr2, '📦  Coffres…', lambda: chests_ui(), '#4a5262'),
                                (pr2, '🏷  Catégorie…', meta_ui, '#4a5262'),
                                (pr2, '🧱  Matériaux…', materials_ui, '#4a5262'),
                                (pr2, '🪵  Ressources…', resources_ui, '#4a5262')):
        principal_ = fr_ is pr3
        b_ = button(fr_, txt_, cmd, col, 12 if principal_ else (8 if fr_ is pr1 else 9))
        if principal_:
            b_.config(padx=24, pady=10)
        elif fr_ is pr1:
            b_.config(padx=9, pady=3)
        b_.pack(side='left', padx=(0, 6))
        plan_btns.append((b_, col))
    b_del = button(pr2, '🗑', delete_plan, '#6b3a3a', 10)
    b_del.config(padx=10)
    b_del.pack(side='right')
    plan_btns.append((b_del, '#6b3a3a'))
    button(mode_bar, 'Copie normale', stop_paste, '#3d5a44', 9).pack(side='right', padx=6, pady=4)
    if True:             # menu en jeu : masquer / vider (22/11) ; 25/11 aussi dans l'appli normale (mêmes boutons)
        button(pr3, "🧹  Vider l'appli", vider_appli, '#4a5262', 9).pack(side='left', padx=(0, 6))
        b_masq = button(mode_bar, '🙈  Masquer le plan', masquer_plan, '#3d5a44', 9)
        b_masq.pack(side='right', padx=(6, 0), pady=4)
    # 25/11 : « Placer en jeu » & co grisés sans plan choisi -> indice très discret, caché dès qu'un plan
    # est choisi (plan_selected)
    indice_plan['w'] = tk.Label(pr3, text='↓ choisis un plan dans la liste', font=(FONT, 8, 'italic'), fg=MUTED,
                                bg=CARD)
    root._indice_plan = indice_plan['w']          # tests invisibles
    plan_selected(plan_list.curselection()[0] if plan_list.curselection() else None)
    # outils de la bibliothèque
    prow2 = tk.Frame(b5, bg=CARD)
    prow2.pack(fill='x', pady=(10, 0))
    b_save_plan = button(prow2, '💾  Enregistrer le cadre comme plan', save_plan_ui, ACCENT, 9)
    b_save_plan.pack(side='left')
    button(prow2, '📥  Importer…', import_plan, '#4a5262', 9).pack(side='left', padx=6)

    # 29/11 (demande : partager la connaissance de construction avec n'importe quelle IA) : guide + import JSON
    def ia_ui():
        import ia_guide
        import ia_import
        import json
        import niveaux as _nv
        win = tk.Toplevel(root)
        win.title('Construire avec une IA')
        win.configure(bg=CARD, padx=14, pady=12)
        win.transient(root)
        label(win, "1. Ton niveau, puis crée le guide et joins-le à l'IA (ChatGPT, Gemini…) avec ta photo ou ta "
                   "demande.", 9, bg=CARD).pack(anchor='w')
        r1 = tk.Frame(win, bg=CARD)
        r1.pack(fill='x', pady=(4, 10))
        label(r1, 'Niveau :', 9, bg=CARD).pack(side='left')
        v_niv = tk.StringVar(value=str(_nv.NIVEAU_JOUEUR))
        tk.Spinbox(r1, from_=1, to=50, width=4, textvariable=v_niv, font=(FONT, 9), bg=FIELD, fg=INK,
                   buttonbackground=CARD, relief='flat').pack(side='left', padx=(6, 10))

        def niveau_():
            try:
                n_ = max(1, min(50, int(v_niv.get())))
            except ValueError:
                n_ = _nv.NIVEAU_JOUEUR
            _nv.NIVEAU_JOUEUR = n_
            try:
                with open(os.path.join(os.path.dirname(engine.plans_dir), 'niveau.json'), 'w', encoding='utf-8') as f_:
                    json.dump({'niveau': n_}, f_)
            except OSError:
                pass
            return n_

        def guide_():
            root.config(cursor='watch')
            win.update()
            try:
                p_, nm_, no_ = ia_guide.ecrire(niveau_())
            finally:
                root.config(cursor='')
            log(f"guide pour l'IA : {p_} ({nm_} matériaux, {no_} objets)")
            subprocess.Popen(['explorer', '/select,', os.path.normpath(p_)])
        button(r1, '📄  Créer le guide', guide_, ACCENT, 9).pack(side='left')
        label(win, "2. Colle ici la réponse de l'IA (son bloc JSON), puis Construire.", 9, bg=CARD).pack(anchor='w')
        zone = scrolledtext.ScrolledText(win, width=90, height=16, font=('Consolas', 9), bg=FIELD, fg=INK,
                                         insertbackground=INK, relief='flat')
        zone.pack(fill='both', expand=True, pady=(4, 6))
        res = tk.Label(win, text='', font=(FONT, 9), bg=CARD, fg=INK, justify='left', wraplength=640, anchor='w')

        def construire_():
            niveau_()
            texte_ = zone.get('1.0', 'end')
            if not texte_.strip():
                return
            lignes_ = []
            root.config(cursor='watch')
            win.update()
            try:
                pl_, err_ = ia_import.importer(texte_, log=lambda m_: (lignes_.append(m_), log(m_)))
            except Exception as e:
                pl_, err_ = None, [f'erreur : {e!r}']
            finally:
                root.config(cursor='')
            if err_:
                msg_ = '\n'.join('- ' + e_ for e_ in err_)
                res.config(fg='#e0a040', text="À corriger — copie ce message à l'IA :\n" + msg_)
                win.clipboard_clear()
                win.clipboard_append("Corrige ces erreurs et redonne le JSON complet :\n" + msg_)
            else:
                res.config(fg='#8fd18f', text='✔ ' + (lignes_[-2] if len(lignes_) > 1 else 'plan créé') + '\n'
                           + (lignes_[-1] if lignes_ else '') + "\nIl est dans la liste des plans : choisis-le puis "
                           "« Placer en jeu ».")
                refresh_plans()
        r2 = tk.Frame(win, bg=CARD)
        r2.pack(fill='x')
        button(r2, '🏗  Construire', construire_, ACCENT, 9).pack(side='left')
        label(r2, "(en cas d'erreur, le message à renvoyer à l'IA est copié)", 8, bg=CARD, fg=MUTED).pack(side='left',
                                                                                                    padx=8)
        res.pack(fill='x', pady=(8, 0))
        root._ia_zone, root._ia_construire, root._ia_res = zone, construire_, res   # tests invisibles
    button(prow2, '🤖  Construire avec une IA…', ia_ui, '#4a5262', 9).pack(side='left', padx=(0, 6))
    root._ia_ui = ia_ui
    button(prow2, '🎨  Palettes MagicaVoxel', vox_palette, '#4a5262', 9).pack(side='left')
    button(prow2, '📂', lambda: os.startfile(engine.plans_dir), '#4a5262', 10).pack(side='right')
    refresh_plans()

    # ---------------------------------------------------------- journal
    jrow = tk.Frame(main, bg=BG)
    jrow.pack(fill='x', padx=14)
    txt = scrolledtext.ScrolledText(main, height=8, font=('Consolas', 9), bg='#20242b', fg=INK, relief='flat',
                                    insertbackground=INK, highlightthickness=1, highlightbackground=EDGE)
    try:                     # 25/11 : barre fine du thème au lieu de la barre de défilement Windows du journal
        txt.vbar.pack_forget()
        txt.frame.config(bg=BG)
        barre_fine(txt.frame, txt, fond=BG).pack(side='right', fill='y', padx=(2, 0), before=txt)
    except (AttributeError, tk.TclError):
        pass
    shown = {'v': False}

    def toggle_log():
        shown['v'] = not shown['v']
        if shown['v']:
            txt.pack(fill='both', expand=True, padx=14, pady=(4, 12))
            tbtn.config(text='▾ Masquer le journal détaillé')
        else:
            txt.pack_forget()
            tbtn.config(text='▸ Afficher le journal détaillé')
    tbtn = tk.Button(jrow, text='▸ Afficher le journal détaillé', command=toggle_log, font=(FONT, 9),
                     relief='flat', bg=BG, fg='#7fb0d4', cursor='hand2', activebackground=BG,
                     activeforeground='#a9cbe6')
    tbtn.pack(side='left')

    def ouvrir_erreurs():
        p_ = journal_erreurs.chemin()
        if p_ and os.path.exists(p_):
            os.startfile(p_)
        else:
            messagebox.showinfo('Journal d\'erreurs', 'Aucune erreur enregistrée. 👍')
    tk.Button(jrow, text='⚠ Journal d\'erreurs', command=ouvrir_erreurs, font=(FONT, 9), relief='flat', bg=BG,
              fg='#7fb0d4', cursor='hand2', activebackground=BG, activeforeground='#a9cbe6').pack(side='right')

    journal_f = os.path.join(engine.work, 'journal.txt')

    def log(m):
        txt.insert('end', f'[{now()}] {m}\n')
        txt.see('end')
        # 01/12 : journal gardé dans <travail>/journal.txt (appli lancée par le jeu : rien d'autre ne le garde ;
        # diagnostic chez un joueur) ; > 2 Mo -> journal.ancien.txt
        try:
            if os.path.exists(journal_f) and os.path.getsize(journal_f) > 2_000_000:
                os.replace(journal_f, os.path.join(engine.work, 'journal.ancien.txt'))
            with open(journal_f, 'a', encoding='utf-8') as f_:
                f_.write(f'{datetime.datetime.now():%d/%m %H:%M:%S} {"[jeu] " if EN_JEU["pid"] else ""}{m}\n')
        except Exception:
            pass
        if journal_erreurs.est_erreur(m):
            journal_erreurs.noter(m)

    def worker(data):
        try:
            engine.analyse(data)
        except BaseException:
            q.put(('log', 'ERREUR pendant l\'analyse :\n' + traceback.format_exc()))
        q.put(('done', None))

    # ---------------------------------------------------------- rafraîchissement
    def show_blocks():
        r = engine.blocks
        b_save_plan.config(state='normal' if (r and r.get('cadre') and not busy['v']) else 'disabled')
        if engine.paste_plan and not busy['v']:
            name = os.path.basename(engine.paste_plan)[:-7]
            l_cadre.config(text=f'📋  Mode plan : « {name} » — pas besoin de cadre', fg=ACCENT)
            if r and r.get('last'):
                l_dest.config(text=f'✔  Destination : la dernière mémorisée — à {vox_m(r["last"]["dest"])}', fg=OK)
                l_next.config(text=r['next'], fg=OK)
            elif r and r.get('bloc'):                   # bloc choisi dans « 🕘 Blocs récents… »
                bc = engine.bloc_choisi or {}
                l_dest.config(text=f'✔  Destination : bloc du {bc.get("date", "?")} — à {vox_m(r["bloc"])}', fg=OK)
                l_next.config(text=r['next'], fg=OK)
            elif engine.at_last_dest and engine.bloc_choisi:
                l_dest.config(text=f'☐  Destination : bloc du {engine.bloc_choisi.get("date", "?")} — '
                                   + (engine.error or 'calcul…'), fg=BAD if engine.error else WARN)
                l_next.config(text='', fg=WARN)
            elif engine.at_last_dest:
                l_dest.config(text='☐  Destination : la dernière mémorisée — ' + (engine.error or 'calcul…'),
                              fg=WARN)
                l_next.config(text='', fg=WARN)
            elif r and r.get('visee'):                  # 01/12 : plan à la visée, sans bloc (avant : plantage,
                l_dest.config(text='✔  Destination : position du fantôme en jeu', fg=OK)   # « Analyse… » figé)
                l_next.config(text=r['next'], fg=OK)
            elif r and r.get('ok') and r.get('dest'):
                l_dest.config(text=f'✔  Destination : {mat(r["dest"][0])} — à {vox_m(copier.bbox(r["dest"][1])[0])}',
                              fg=OK)
                l_next.config(text=r['next'], fg=OK)
            else:
                l_dest.config(text='☐  Destination : pose 1 seul bloc (n\'importe quel matériau)', fg=WARN)
                l_next.config(text=(r['next'] if r else 'Pose le bloc destination, puis attends une sauvegarde.'),
                              fg=WARN)
            return
        if busy['v']:
            l_cadre.config(text='⏳ Analyse de la sauvegarde…', fg=MUTED)
            l_dest.config(text='')
            l_next.config(text='')
            return
        if r is None:
            l_cadre.config(text='☐  Cadre : en attente (2 blocs du même matériau)', fg=MUTED)
            l_dest.config(text='☐  Destination : en attente (1 bloc d\'un autre matériau)', fg=MUTED)
            l_next.config(text='Pose tes blocs, puis attends que le jeu sauvegarde.', fg=INK)
            return
        if r['cadre']:
            m, cl = r['cadre']
            los = sorted((copier.bbox(c)[0] for c in cl), key=lambda p: p[1])
            l_cadre.config(text=f'✔  Cadre : {mat(m)} × 2\n        en bas : {vox_m(los[0])}\n'
                                f'        en haut : {vox_m(los[1])}', fg=OK)
        else:
            l_cadre.config(text='☐  Cadre : pas encore trouvé (2 blocs du même matériau)', fg=WARN)
        if r['dest'] and r['cadre'] and r['dest'][0] != r['cadre'][0]:
            m, c = r['dest']
            l_dest.config(text=f'✔  Destination : {mat(m)} — à {vox_m(copier.bbox(c)[0])}', fg=OK)
        else:
            l_dest.config(text='☐  Destination : pas encore trouvée (1 bloc d\'un autre matériau)', fg=WARN)
        l_next.config(text=r['next'], fg=OK if r['ok'] else WARN)

    def show_plan(s):
        p = engine.plan
        if (not p and not engine.error) or busy['v']:
            l_alerts.config(text='')
            if drawn['id'] is not None:
                prev.delete('all')
                drawn['id'] = None
        if busy['v']:
            l_plan.config(text='⏳ Préparation de la copie…', fg=MUTED)
            l_plan2.config(text='')
        elif p:
            t = p['t']
            sz = t.size
            extra = f' · ⚠ {p["impossibles"]} pièce(s) hors zone' if p['impossibles'] else ''
            quoi = f'Plan « {p["plan_name"]} » prêt' if p.get('plan_name') else \
                ('Déplacement prêt' if p['cut'] else 'Copie prête')
            l_plan.config(text=f'✔ {quoi} : {sz[0] / 2:g} × {sz[1] / 2:g} × {sz[2] / 2:g} m, '
                               f'rotation {90 * p["rotation"]}° ↻', fg=OK)
            if (v3['key'] != id(p) or v3.get('scene') is not p.get('scene')) and p.get('model'):
                v3.update(key=id(p), model=p['model'], k=p['rotation'], scene=p.get('scene'),
                          vue_key=(p.get('plan_name') or 'copie', p['rotation'], tuple(p.get('dest0') or ())),
                          title=(f'Plan « {p["plan_name"]} »' if p.get('plan_name') else 'Copie') + f' — façade {fleche_facade(p["rotation"], v3["view"])}'
                          + f' — rotation {90 * p["rotation"]}°')
                draw3d()
            al = p.get('alerts') or []
            l_alerts.config(text='\n'.join('⚠  ' + a for a in al) if al else '✔  Aucun problème détecté.',
                            fg=WARN if al else OK)
            if drawn['id'] != id(p) and p.get('preview'):
                drawn['id'] = id(p)
                draw_preview(p['preview'])
            l_plan2.config(text=f'{p["objets"]} objet(s) · {p["pieces"]} pièce(s) de construction{extra}'
                                + (" · l'original sera retiré" if p['cut'] else '') + '.  '
                                + 'En jeu, « Coller » pose la copie (« Annuler » la retire).')
        elif engine.last_apply:
            l_plan.config(text='✔ Copie appliquée : relance ton monde pour la voir.', fg=OK)
            l_plan2.config(text='En cas de souci : jeu fermé, « Annuler la dernière copie » remet le monde '
                                'comme avant (seulement si tu n\'as pas rejoué depuis).')
        elif engine.error:
            l_alerts.config(text='')
            l_plan.config(text='✖ Copie impossible à cet endroit', fg=BAD)
            l_plan2.config(text=engine.error)
            ep = engine.error_preview
            es = engine.error_scene
            if es and v3.get('scene') is not es[0]:          # vue 3D : la tentative (pas l'ancienne copie)
                v3.update(key=id(es[0]), model=es[1], k=es[2], scene=es[0],
                          vue_key=(es[3], es[2], tuple(engine._offset_dest or ())),
                          title=f'Plan « {es[3]} » — rotation {90 * es[2]}° — ✖ IMPOSSIBLE ICI (hors zone en rouge)')
                draw3d()
            elif not es and v3.get('scene') is not None and v3.get('key') not in (('plan', engine.paste_plan),):
                v3.update(key=None, model=None, scene=None, title='')   # pas d'ancienne copie trompeuse
                draw3d()
            if ep and drawn['id'] != id(ep):
                drawn['id'] = id(ep)
                draw_preview(ep)
                if os.environ.get('COMPAGNON_INVISIBLE'):
                    print('APERÇU ERREUR DESSINÉ :', len(prev.find_all()), 'éléments', flush=True)
        else:
            l_plan.config(text='Pas encore de copie prête.', fg=MUTED)
            l_plan2.config(text='Elle apparaîtra ici dès que les 3 blocs repères seront trouvés.')

    visee_m = {'mt': None}

    def retenir_visee():
        """25/11 (demande : « après Appliquer, pas de maison ») : dernière place où le fantôme montrait le plan choisi
        (fantome_apercu.json, écrit par le fantôme ; dest à None quand on quitte le monde) -> engine.visee, que
        « Appliquer » (monde fermé) utilise s'il n'y a pas de nouveau bloc destination (moteur._analyse_paste)"""
        if not engine.paste_plan:
            return
        f_ = os.path.join(engine.work, 'fantome_apercu.json')
        try:
            mt_ = os.path.getmtime(f_)
        except OSError:
            return
        if mt_ == visee_m['mt']:
            return
        visee_m['mt'] = mt_
        import time as _t
        if _t.time() - mt_ > 600:              # vieux fichier (autre session) : pas une visée actuelle
            return
        try:
            import json as _js
            with open(f_, encoding='utf-8') as fh_:
                j_ = _js.load(fh_)
        except (OSError, ValueError):
            return
        if (j_.get('dest') and j_.get('k') is not None and not j_.get('bloque')
                and j_.get('plan_file') == os.path.basename(engine.paste_plan)):
            engine.visee = {'plan_file': j_['plan_file'], 'dest': tuple(int(v_) for v_ in j_['dest']),
                            'k': int(j_['k']) % 4, 'offset': tuple(engine.offset)}

    def tick():
        try:
            retenir_visee()
        except Exception:
            pass
        try:                                    # 01/12 : une seule appli à la fois (tools/une_appli.py)
            import une_appli
            une_appli.signaler(engine.work, EN_JEU['pid'])
            dem_ = une_appli.demande(engine.work)
            if dem_ == 'quitter':               # le jeu a lancé sa propre appli : celle-ci lui laisse la place
                fermer()
            elif dem_ == 'montrer' and not os.environ.get('COMPAGNON_INVISIBLE'):
                root.deiconify()
                root.lift()
                root.focus_force()
        except Exception:
            pass
        while not q.empty():
            k, v = q.get()
            if k == 'log':
                log(v)
            elif k == 'thumbs':
                refresh_plans()
            elif k == 'version':                   # 25/11 : jeu mis à jour ? (tools/version_jeu.py)
                montrer_alerte_version(v)
            elif k == 'prep':                      # 30/11 : préparation des données du jeu (maj_icones)
                montrer_preparation(v)
            elif k == 'done':
                busy['v'] = False
                if pending['v']:
                    pending['v'] = False
                    reanalyse()
        if not busy['v']:
            try:
                data = engine.poll()
            except Exception as e:
                data = None
                log(f'lecture de la sauvegarde impossible : {e}')
            if data is not None:
                log(f'nouvelle sauvegarde du jeu ({len(data)} o) : analyse…')
                refresh_refs()
                busy['v'] = True
                threading.Thread(target=worker, args=(data,), daemon=True).start()
        s = getattr(engine, 'state_cache', 'inconnu')
        if s in ('menu', 'partie') and etat_jeu_vu['v'] not in ('menu', 'partie', 'démarrage'):
            verifier_version()                     # le jeu vient d'être lancé : sa version a pu changer
        etat_jeu_vu['v'] = s
        st_game.config(text={'partie': '●  Jeu en partie',
                             'menu': '●  Jeu au menu principal', 'fermé': '●  Jeu fermé',
                             'inconnu': '●  État du jeu inconnu'}[s],
                       fg={'partie': WARN, 'menu': OK, 'fermé': OK, 'inconnu': MUTED}[s])
        snaps = engine.snapshots()
        st_save.config(text=f'Dernière sauvegarde vue : {snap_time(snaps[0][0])}' if snaps else
                       'Aucune sauvegarde vue')
        show_blocks()
        if engine.paste_plan:                 # même état que la carte « Blocs repères » (page Copier)
            t_ = l_dest.cget('text') or ('⏳ Analyse de la sauvegarde…' if busy['v'] else '')
            if l_next.cget('text'):
                t_ += '\n' + l_next.cget('text')
            mode_dest.config(text=t_, fg=l_dest.cget('fg') if l_dest.cget('text') else MUTED)
        show_plan(s)
        key = id(engine.plan) if engine.plan else (engine.error if engine.error else None)
        if key and key != notified['id'] and not busy['v']:
            notified['id'] = key
            if notify_on.get():
                if engine.plan:
                    notify('Copie prête ✔', 'En jeu, « Coller » pose la copie (« Annuler » la retire).', root)
                else:
                    notify('Copie impossible ✖', engine.error[:200], root, ok=False)
        d_fig = deplacement()
        can = engine.plan and not busy['v'] and s != 'partie'
        if appliquer_apres['v'] and not busy['v']:      # « Appliquer » après déplacement : calcul fini -> on colle
            if s == 'partie':
                # 25/11 : le monde a été relancé pendant le calcul -> on n'écrit pas (avant : fenêtre « Appliquer
                # impossible » cachée derrière le jeu, fantôme resté masqué « calcul », rien de collé)
                appliquer_apres['v'] = False
                recalcul_vu['v'] = False
                log('Appliquer : le monde a été relancé avant la fin du calcul -> copie NON appliquée. '
                    'Quitte le monde et clique de nouveau « Appliquer ».')
                notify('Copie NON appliquée ✖', 'Le monde a été relancé avant la fin du calcul : quitte-le, puis '
                       'clique de nouveau « Appliquer ».', root, ok=False)
            elif engine.plan and not (d_fig and any(d_fig)):
                appliquer_apres['v'] = False
                root.after(10, apply_ui)
            elif engine.error:
                appliquer_apres['v'] = False
                log('position impossible : copie non appliquée (' + engine.error[:120] + ')')
        b_apply.config(state='normal' if can else 'disabled', bg=OKBTN if can else OFF)
        st_apply.config(state='normal' if can else 'disabled', bg=OKBTN if can else OFF)
        if busy['v']:
            st_copie.config(text='⏳ analyse…', fg=MUTED)
        elif engine.plan:
            st_copie.config(text='✔ copie prête', fg=OK)
        elif engine.error:
            st_copie.config(text='✖ copie impossible', fg=BAD)
        else:
            st_copie.config(text='pas de copie prête', fg=MUTED)
        maj_etapes(s)
        maj_alentours()
        cu = s != 'partie' and engine.can_undo()     # aussi après un relancement de l'appli
        b_undo.config(state='normal' if cu else 'disabled', bg='#5a606b' if cu else OFF)
        refresh_off()
        root.after(1500, tick)

    # ---------------------------------------------------------- 6. mondes sauvegardés
    b6 = card('Mondes sauvegardés', 6,
              "Les dernières sauvegardes du jeu (et les mondes gardés par l'appli). "
              "Choisis-en un puis « Remettre ce monde dans le jeu » (jeu fermé ou au menu). Le monde actuel est "
              "gardé avant d'être remplacé : « Annuler la dernière copie » le remet si tu changes d'avis.")
    KINDS = {   # type -> (icône, badge, couleur du badge, explication)
        'AVANT la copie': ('⏮', 'AVANT LA COPIE', '#a0662a', "Le monde tel qu'il était juste avant une copie"),
        'JUSTE APRÈS la copie': ('⏭', 'JUSTE APRÈS', '#2f7d3a', 'Le monde juste après une copie appliquée'),
        'sauvegarde du jeu': ('💾', 'SAUVEGARDE DU JEU', '#3a4250', 'Une sauvegarde automatique du jeu'),
        'avant une restauration': ('↩', 'AVANT RESTAURATION', '#6a4c93', 'Le monde remplacé par une restauration'),
        'avant une annulation': ('↩', 'AVANT ANNULATION', '#6a4c93', 'Le monde remplacé par une annulation'),
    }
    bk_filter = tk.StringVar(value='tout')
    frow = tk.Frame(b6, bg=CARD)
    frow.pack(fill='x', pady=(0, 8))
    label(frow, 'Afficher :', 9, True, fg=MUTED).pack(side='left', padx=(0, 8))
    segmented(frow, [('tout', 'Tout'), ('copies', 'Copies'), ('jeu', 'Sauvegardes du jeu')], bk_filter,
              lambda: refresh_backups()).pack(side='left')
    bk_btns = []

    def bk_selected(i):
        ok_ = i is not None and i < len(bk_rows) and not bk_rows[i]['current']
        set_enabled(bk_btns, ok_)
    bk_list = RowList(b6, rows=5, row_h=50, on_select=bk_selected,
                      empty="Aucun monde sauvegardé pour l'instant.")
    bk_list.pack(fill='x', pady=(0, 10))
    bk_paths = []
    bk_rows = []

    def when_text(w):
        if not w:
            return '?'
        today = datetime.date.today()
        day = ("Aujourd'hui" if w.date() == today else 'Hier' if (today - w.date()).days == 1 else
               w.strftime('%d/%m/%Y'))
        day = langue.tr(day)            # 03/12 : « Hier » restait en français dans la liste des mondes gardés
        return f'{day}  {w.strftime("%H:%M:%S")}'

    def refresh_backups():
        sel = bk_list.curselection()
        keep = bk_paths[sel[0]] if sel and sel[0] < len(bk_paths) else None
        bk_paths.clear()
        bk_rows.clear()
        try:
            rows = engine.backup_rows()
        except Exception as e:      # noqa: BLE001
            rows = []
            log(f'liste des mondes sauvegardés : {e}')
        f_ = bk_filter.get()
        items = []
        for r in rows:
            game = r['kind'] == 'sauvegarde du jeu'
            if (f_ == 'copies' and game) or (f_ == 'jeu' and not game):
                continue
            icon, badge, col, sub = KINDS.get(r['kind'], ('•', r['kind'].upper(), '#3a4250', ''))
            badges = [(badge, 'white' if col != '#3a4250' else '#c4c9d2', col)]
            if r['current']:
                badges.append(('●  MONDE ACTUEL', 'white', ACCENT))
            items.append({'title': when_text(r['when']), 'sub': sub, 'icon': icon, 'badges': badges,
                          'key': r['path']})
            bk_paths.append(r['path'])
            bk_rows.append(r)
        bk_list.set_items(items, keep_key=keep)

    def restore_ui():
        sel = bk_list.curselection()
        if not sel or sel[0] >= len(bk_paths):
            messagebox.showinfo('Mondes sauvegardés', "Choisis d'abord un monde dans la liste.")
            return
        r = bk_rows[sel[0]]
        lab = f'{when_text(r["when"])} — {r["kind"]}'
        if r.get('current'):
            messagebox.showinfo('Mondes sauvegardés', f'{lab}\n\nC\'est déjà le monde actuel du jeu : rien à remettre.')
            return
        new_s, cur_s = engine.world_stats(bk_paths[sel[0]]), engine.world_stats(engine.path)
        msg = f'{lab}\n\n'
        warn = False
        if new_s and cur_s:
            def line(t, s):
                return f'{t} : {s["objets"]} objets, dont {s["coffres"]} coffres et {s["lumieres"]} lumières'
            msg += line('Monde choisi', new_s) + '\n' + line('Monde actuel', cur_s) + '\n'
            d_obj, d_ch = cur_s['objets'] - new_s['objets'], cur_s['coffres'] - new_s['coffres']
            if d_obj >= 10 or d_ch >= 3:
                warn = True
                msg += (f'\n⚠ ATTENTION : le monde choisi a {d_obj} objet(s) en MOINS'
                        + (f', dont {d_ch} coffre(s)' if d_ch > 0 else '')
                        + ' que le monde actuel. Des constructions récentes (base, maison collée…) n\'y sont '
                          'sans doute pas. Vérifie que c\'est bien la bonne ligne.\n')
            elif d_obj <= -10:
                msg += f'\nLe monde choisi a {-d_obj} objet(s) en plus que le monde actuel.\n'
        msg += '\nLe monde actuel sera gardé (« Annuler la dernière copie » pour revenir).'
        if not messagebox.askyesno('⚠ Remettre un monde plus ancien ?' if warn else 'Remettre ce monde dans le jeu ?',
                                   msg, icon='warning'):
            return
        if warn and not messagebox.askyesno('Confirmer', 'Tu es sûr ? Le monde choisi contient beaucoup moins '
                                                         'd\'objets que ton monde actuel.', icon='warning'):
            return
        try:
            engine.restore(bk_paths[sel[0]])
            messagebox.showinfo('Mondes sauvegardés', 'Monde remis ✔\n\nRelance ton monde dans le jeu.')
        except Exception as e:      # noqa: BLE001
            messagebox.showwarning('Mondes sauvegardés', f'Impossible :\n{e}')
            log(f'restauration impossible : {e}')
        refresh_backups()
        refresh_refs()

    bkrow = tk.Frame(b6, bg=CARD)
    bkrow.pack(fill='x')
    b_restore = button(bkrow, '⟲  Remettre ce monde dans le jeu', restore_ui, OKBTN, 10)
    b_restore.pack(side='left')
    bk_btns.append((b_restore, OKBTN))
    button(bkrow, '📂', lambda: os.startfile(engine.bak), '#4a5262', 10).pack(side='right')
    button(bkrow, '↻  Actualiser', refresh_backups, '#4a5262', 9).pack(side='right', padx=6)
    refresh_backups()

    def do(fn, label_):
        try:
            # 25/11 : le message dit OÙ la copie est collée (place du fantôme, bloc posé, dernier bloc connu…)
            ou_ = str((engine.blocks or {}).get('next') or '').split(' ✔')[0] if fn == engine.apply else ''
            pd_ = (engine.plan or {}).get('dest_lo') if fn == engine.apply else None
            fn()
            if fn == engine.apply:
                if ou_ or pd_:
                    log(f'copie collée : {ou_ or "?"} ; position {tuple(pd_) if pd_ else "?"}')
                # 25/11 (demande : « posé depuis l'appli monde fermé, au retour dans le monde le fantôme est toujours
                # là ») : ce qui vient d'être collé n'est plus montré en fantôme
                if engine.paste_plan:
                    stop_paste()
                elif engine.copie_fantome:
                    engine.copie_rangee = True
                    ecrire_fantome()
                messagebox.showinfo('Copier-coller', 'Copie appliquée ✔' + (f'\nPlace : {ou_}.' if ou_ else '')
                                    + '\n\nRelance ton monde dans le jeu pour la voir.')
        except Exception as e:
            messagebox.showwarning('Copier-coller', f'{label_} impossible :\n{e}')
            log(f'{label_} impossible : {e}')
            if 'recalculée' in str(e):
                engine.plan = None
                engine.last_seen = None
        refresh_refs()
        refresh_backups()

    def apply_ui():
        # 21/11 (demande : « obligé de recalculer à chaque mouvement ? c'est long ») : on déplace librement (fantôme,
        # flèches, glisser : instantané) ; le vrai calcul n'est fait QU'UNE fois, ici, s'il reste un déplacement
        d_fig = deplacement()
        if d_fig and any(d_fig):
            appliquer_apres['v'] = True
            log('Appliquer : calcul de la copie à la nouvelle position, puis collage…')
            valider()
            return
        p = engine.plan or {}
        if p.get('chests_lost') and not messagebox.askyesno(
                'Vider la zone', f'{p["chests_lost"]} coffre(s) NON VIDE(S) se trouvent dans la zone à vider : '
                                 'ils seront supprimés AVEC LEUR CONTENU.\n\nAppliquer quand même ?', icon='warning'):
            return
        do(engine.apply, 'Appliquer')
    b_apply.config(command=apply_ui)
    def undo_ui():
        """confirmation (quelle copie, quel monde revient) -> annulation -> message de résultat"""
        try:
            ok, why = engine.can_write()
            if not ok:
                raise RuntimeError(why)
            bak, written = engine.undo_target()
            cur_md5 = md5(open(engine.path, 'rb').read())
        except Exception as e:
            messagebox.showwarning('Annuler la dernière copie', f'Annulation impossible :\n{e}')
            log(f'Annuler impossible : {e}')
            return
        when = os.path.basename(bak)[len(engine.world) + 1:].split('_')[0].split('.')[0]
        try:
            when = datetime.datetime.strptime(when, '%Y%m%d-%H%M%S').strftime('%d/%m à %H:%M:%S')
        except ValueError:
            pass
        ld = engine.last_dest() or {}
        what = f'« {ld["plan"]} »' if ld.get('plan') else 'la dernière copie'
        if 'avant_restauration' in os.path.basename(bak):        # dernière action = une restauration
            what = 'la dernière restauration de monde'
        saved_since = cur_md5 != written
        msg = (f'Annuler {what}, appliquée le {when} ?\n\n'
               f'Le monde redeviendra exactement celui d\'avant cette copie.')
        if saved_since:
            msg += ('\n\n⚠ Le jeu a sauvegardé depuis cette copie : ce que tu as fait en jeu depuis sera retiré '
                    'du monde.')
        msg += '\n\nLe monde actuel est gardé : tu pourras le remettre depuis « Mondes sauvegardés ».'
        if not messagebox.askyesno('Annuler la dernière copie ?', msg, icon='warning'):
            log('annulation abandonnée')
            return
        try:
            engine.undo(force=saved_since)
            back = md5(open(engine.path, 'rb').read())
            same = back == md5(open(bak, 'rb').read())
            messagebox.showinfo('Annuler la dernière copie',
                                f'Copie annulée ✔\n\nLe monde est revenu à celui d\'avant la copie du {when}'
                                + (' (vérifié : le fichier du jeu a été relu, identique).' if same else '.')
                                + '\n\nRelance ton monde dans le jeu.')
            log(f'copie annulée : monde d\'avant le {when} remis' + (' (vérifié)' if same else ''))
        except Exception as e:
            messagebox.showwarning('Annuler la dernière copie', f'Annulation impossible :\n{e}')
            log(f'Annuler impossible : {e}')
        refresh_refs()
        refresh_backups()

    b_undo.config(command=undo_ui)
    sys.setswitchinterval(0.002)      # la fenêtre garde la main pendant les calculs en arrière-plan
    engine.start_state_watcher()
    log(f'surveillance de {engine.path}')
    refresh_refs()
    snaps0 = engine.snapshots()
    if snaps0:                      # au démarrage : analyser tout de suite la dernière sauvegarde connue
        busy['v'] = True
        threading.Thread(target=worker, args=(open(snaps0[0][0], 'rb').read(),), daemon=True).start()
    # ---------------------------------------------------------- pages (onglets)
    # 21/11 (demande : « bien ranger l'application pour qu'elle soit lisible pour tout le monde ») : 3 pages ; les
    # cartes Réglages et Aperçu servent aux deux premières (elles suivent la page affichée). Numéros refaits par page.
    PAGES = [('✂  Copier / couper-coller', [1, 2, 4]),
             ('📚  Plans et import', [5, 4]),
             ('📦  Coffres', []),             # 30/11 : avant « Mondes sauvegardés », avec son icône
             ('💾  Mondes sauvegardés', [6]),
             ('Terrain', [])]                # 17/12 (2) (demande : « une partie à part ») : case Pinceau de terrain
    PREF_PAGE = os.path.join(engine.work, 'page.json')
    onglets = tk.Frame(bandeau, bg='#161a20')      # dans le bandeau fixe : toujours visibles
    onglets.pack(side='top', fill='x', padx=8, pady=(0, 6))
    pages_fr = [tk.Frame(main, bg=BG) for _ in PAGES]
    root._page_coffres = pages_fr[2]
    # 25/11 : « Copier / Déplacer » tout en haut de la page Copier (était dans la carte « Réglages », retirée)
    mode_haut = tk.Frame(pages_fr[0], bg=BG)
    mode_haut.pack(fill='x', padx=14, pady=(0, 8))
    l_mode = label(mode_haut, 'Mode', 10, True, bg=BG)
    l_mode.pack(side='left', padx=(0, 12))
    seg_mode = segmented(mode_haut, [('copier', 'Copier (dupliquer)'), ('deplacer', 'Déplacer (couper-coller)')],
                         mode, mode_changed)
    seg_mode.pack(side='left')
    for w_ in [l_mode, seg_mode] + list(getattr(seg_mode, 'btns', {}).values()):
        add_tip(w_, 600, "Copier : l'original reste en place. Déplacer : l'original est retiré (blocs construits, "
                         "meubles, coffres avec leur contenu, pièces) ; la terre et la roche naturelles restent.")
    # 17/12 : bouton « Activer / Désactiver la vue de dessus » (case « Vue de dessus » des Paramètres cochée)
    b_vue = tk.Button(mode_haut, text='Activer la vue de dessus', font=(FONT, 9), bg='#4a5262', fg=INK,
                      relief='flat', activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=8,
                      command=lambda: vue_dessus_basculer(None))
    add_tip(b_vue, 600, TIPS['Vue de dessus'])
    root._b_vue_dessus = b_vue

    def maj_vue_dessus():
        import vue_dessus
        if not vue_var.get():
            b_vue.pack_forget()
            return
        pid_ = vue_dessus_pid()
        v_ = vue_dessus.vue(pid_, log=log) if pid_ else None
        if v_ and v_.actif():
            if v_.hauteur() < 1:
                b_vue.config(text='Désactiver la vue de dessus (vue normale)', bg=ACCENT)
            else:
                b_vue.config(text=f'Désactiver la vue de dessus ({v_.hauteur():.0f} m)', bg=ACCENT)
        else:
            b_vue.config(text='Activer la vue de dessus', bg='#4a5262')
        if not b_vue.winfo_ismapped():
            b_vue.pack(side='left', padx=(16, 0))
    root._maj_vue_dessus = maj_vue_dessus
    maj_vue_dessus()
    # 17/12 : cadre « Pinceau de terrain » (case des Paramètres cochée) : marche / arrêt, outil, taille, mode, matière
    import pinceau_terrain as pt_
    cadre_p = tk.Frame(pages_fr[4], bg=CARD, padx=10, pady=6)     # 17/12 (2) : page Terrain à part
    e_p = pt_.etat()
    p_outil, p_rayon, p_mode = tk.StringVar(value=e_p['outil']), tk.StringVar(value=str(e_p['rayon'])), \
        tk.StringVar(value=e_p['mode'])
    l_p = tk.Frame(cadre_p, bg=CARD)
    l_p.pack(fill='x')
    label(l_p, 'Mode Terrain', 10, True).pack(side='left', padx=(0, 12))
    b_p = tk.Button(l_p, text='Allumer le mode Terrain', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                    activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=8)
    b_p.pack(side='left')
    add_tip(b_p, 600, TIPS['Pinceau de terrain'])
    l_p2 = tk.Frame(cadre_p, bg=CARD)
    l_p2.pack(fill='x', pady=(6, 0))

    def p_sauver():
        try:
            avant_ = pt_.etat()['mode']
            pt_.ecrire_etat(outil=p_outil.get(), rayon=int(p_rayon.get()), mode=p_mode.get())
            if avant_ != p_mode.get():                   # 17/12 : Créatif = toutes les matières, coffres = niveau
                maj_pinceau()
        except (OSError, ValueError):
            pass
    segmented(l_p2, [(o_, pt_.NOMS_OUTILS[o_]) for o_ in pt_.OUTILS], p_outil, p_sauver).pack(side='left')
    l_p3 = tk.Frame(cadre_p, bg=CARD)
    l_p3.pack(fill='x', pady=(6, 0))
    label(l_p3, 'Taille', 9).pack(side='left', padx=(0, 6))
    segmented(l_p3, [(str(r_), f'{r_} m') for r_ in pt_.RAYONS], p_rayon, p_sauver).pack(side='left')
    seg_pm = segmented(l_p3, [(m_, pt_.NOMS_MODES[m_]) for m_ in pt_.MODES], p_mode, p_sauver)
    seg_pm.pack(side='left', padx=(16, 0))
    for w_ in [seg_pm] + list(seg_pm.btns.values()):
        add_tip(w_, 600, "Créatif : gratuit, toutes les matières. Pinceau (coffres) : la matière posée est prise dans "
                         "les coffres de la base (comme un collage) et celle qui est enlevée (creusée ou repeinte) y "
                         "est rendue ; Annuler remet tout.")
    l_p4 = tk.Frame(cadre_p, bg=CARD)
    l_p4.pack(fill='x', pady=(6, 0))
    label(l_p4, 'Matière', 9).pack(side='left', padx=(0, 6))
    p_mat = tk.StringVar()
    cb_mat = ttk.Combobox(l_p4, textvariable=p_mat, state='readonly', width=34)
    cb_mat.pack(side='left')
    add_tip(cb_mat, 600, "Matière posée par Monter et Peindre (Créatif : toutes ; Pinceau (coffres) : celles de ton "
                         "niveau). « Matière du terrain visé » : "
                         "Monter reprend celle du sol. La Pipette la choisit en visant le terrain.")
    # 17/12 (2) : caméra un peu au-dessus pendant le mode (vue_dessus.py), touches du mode rappelées
    p_cam = tk.BooleanVar(value=bool(e_p.get('camera', True)))

    def p_cam_change():
        try:
            pt_.ecrire_etat(camera=bool(p_cam.get()))
        except OSError:
            pass
    cb_cam = tk.Checkbutton(cadre_p, text='Caméra un peu au-dessus pendant le mode', variable=p_cam,
                            command=p_cam_change, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                            activeforeground=INK, selectcolor=FIELD, cursor='hand2', anchor='w')
    cb_cam.pack(anchor='w', pady=(6, 0))
    add_tip(cb_cam, 600, "Allumer le mode recule la caméra de construction un peu au-dessus du terrain ; elle "
                         "revient comme avant quand on le coupe. Pris en compte au prochain allumage.")
    # 22/12 (demande : « qu'on ait la souris, pour poser là où on met la souris ») : option, décochée par défaut
    p_souris = tk.BooleanVar(value=bool(pt_.etat().get('souris', False)))

    def p_souris_change():
        try:
            pt_.ecrire_etat(souris=bool(p_souris.get()))
        except OSError:
            pass
    cb_souris = tk.Checkbutton(cadre_p, text='Viser à la souris pendant le mode', variable=p_souris,
                               command=p_souris_change, bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK,
                               activeforeground=INK, selectcolor=FIELD, cursor='hand2', anchor='w')
    cb_souris.pack(anchor='w', pady=(2, 0))
    add_tip(cb_souris, 600, "Le pinceau s'applique là où pointe la souris, pas là où vise le personnage. Pendant le "
                            "mode : clic gauche = appliquer, molette = taille, clic droit ou Échap = la souris "
                            "revient au jeu pour marcher et tourner, clic du milieu dans le jeu = la souris revient "
                            "au pinceau. Fenêtre de Kiln ouverte : la souris reste au jeu.")
    root._p_souris = p_souris                       # tests invisibles
    l_p5 = tk.Frame(cadre_p, bg=CARD)
    l_p5.pack(fill='x', pady=(8, 0))
    label(l_p5, 'Raccourcis du mode', 9, True).pack(anchor='w')
    l_touches_t = tk.Label(l_p5, text='', font=(FONT, 9), fg='#c4c9d2', bg=CARD, anchor='w', justify='left')
    l_touches_t.pack(anchor='w')
    add_tip(l_touches_t, 600, "Lus seulement quand le mode Terrain est allumé. À changer dans la fenêtre des "
                              "raccourcis (colonne « Mode Terrain »).")

    def p_touches():
        try:
            import en_jeu as ej__
            import langue as lg__
            t_ = ej__.touches()
            lab_ = dict(ej__.ROLES)
            lignes_ = []
            for k_ in ej__.ROLES_MODE_TERRAIN:
                import aide_touches as at__
                lignes_.append(f"{at__.nom_touche(t_[k_]) if t_.get(k_) else '-'}   {lg__.tr(lab_[k_])}")
            l_touches_t.config(text='\n'.join(lignes_))
        except Exception as x:
            log(f'mode Terrain : raccourcis illisibles ({x!r})')
    p_choix = {}
    p_liste_mode = [None]                                # mode pour lequel la liste des matières a été faite

    def p_mats():
        try:
            ms_ = pt_.matieres(mode=p_mode.get())
        except Exception as x:
            log(f'pinceau : matières illisibles ({x!r})')
            ms_ = []
        p_choix.clear()
        p_liste_mode[0] = p_mode.get()
        p_choix['Matière du terrain visé'] = None
        for m_, n_, _i in ms_:
            p_choix[n_] = m_
        cb_mat.config(values=list(p_choix))

    def p_mat_change(_e=None):
        try:
            pt_.ecrire_etat(materiau=p_choix.get(p_mat.get()))
        except OSError:
            pass
    cb_mat.bind('<<ComboboxSelected>>', p_mat_change)

    def p_basculer():
        e_ = pt_.etat()
        ej_ = getattr(root, '_en_jeu', None)
        if ej_ is not None and hasattr(ej_, 'pinceau_basculer'):
            ej_.pinceau_basculer(not e_['actif'])
        else:
            pt_.ecrire_etat(actif=not e_['actif'])
        maj_pinceau()
    b_p.config(command=p_basculer)

    def maj_pinceau():
        if not pinceau_var.get():
            cadre_p.pack_forget()
            return
        e_ = pt_.etat()
        p_outil.set(e_['outil'])
        p_rayon.set(str(e_['rayon']))
        p_mode.set(e_['mode'])
        if not p_choix or p_liste_mode[0] != e_['mode']:    # 17/12 : Créatif = toutes les matières
            p_mats()
        nom_ = next((n_ for n_, m_ in p_choix.items() if m_ == e_['materiau']), None)
        if nom_ is None and e_['materiau']:                  # pipette : matière hors liste (niveau, pas du sol)
            nom_ = pt_.toutes_matieres().get(e_['materiau'], ('?', None))[0]
        p_mat.set(nom_ or 'Matière du terrain visé')
        b_p.config(text='Couper le mode Terrain' if e_['actif'] else 'Allumer le mode Terrain',
                   bg=ACCENT if e_['actif'] else '#4a5262')
        p_cam.set(bool(e_.get('camera', True)))
        p_touches()
        if not cadre_p.winfo_manager():
            cadre_p.pack(fill='x', padx=14, pady=(0, 8))
    root._maj_pinceau = maj_pinceau
    root._pinceau_cadre = cadre_p                        # tests invisibles
    maj_pinceau()

    def suivre_pinceau(vu=[None]):
        """22/12 (3) (demande : « je pouvais cliquer sur Couper le mode Terrain alors qu'il n'était pas actif, et
        ça l'a allumé ») : l'état est changé aussi par l'AUTRE fenêtre (menu en jeu F10 / appli) ou par le jeu
        quitté -> la page suit le fichier d'état (relu quand il change)"""
        try:
            m_ = os.path.getmtime(pt_.ETAT)
        except OSError:
            m_ = None
        if m_ != vu[0]:
            if vu[0] is not None or m_ is not None:
                try:
                    maj_pinceau()
                except Exception:
                    pass
            vu[0] = m_
        root.after(700, suivre_pinceau)
    root._suivre_pinceau = suivre_pinceau
    root.after(700, suivre_pinceau)
    etapes = tk.Frame(pages_fr[0], bg=BG)        # 21/11 : où on en est, étape en cours allumée
    etapes.pack(fill='x', padx=14, pady=(0, 10))
    ETAPES = ['Point de départ', 'Poser les blocs', 'Vérifier l\'aperçu', 'Coller en jeu']
    l_etapes = []
    for k_, t_ in enumerate(ETAPES):
        if k_:
            tk.Label(etapes, text='→', font=(FONT, 11), fg=MUTED, bg=BG).pack(side='left', padx=2)
        l_ = tk.Label(etapes, text=f'{"①②③④"[k_]}  {t_}', font=(FONT, 10), padx=10, pady=5)
        l_.pack(side='left')
        l_etapes.append(l_)
    l_conseil = tk.Label(pages_fr[0], text='', font=(FONT, 9), fg='#c4c9d2', bg=BG, anchor='w', justify='left',
                         wraplength=760)
    l_conseil.pack(fill='x', padx=18, pady=(0, 8), after=etapes)
    root._etapes = (l_etapes, l_conseil)          # tests invisibles

    def maj_etapes(s_jeu):
        """étape en cours de la copie d'un cadre (page Copier) d'après l'état de l'appli"""
        r_ = engine.blocks or {}
        if engine.paste_plan:
            cur, txt_ = 1, ('Un plan est en cours de collage (page « 📚 Plans et import ») : clique « Copie normale » '
                            'dans cette page pour revenir à la copie d\'un cadre.')
        elif not engine.snapshots():
            cur, txt_ = 0, 'Lance le jeu, charge ton monde et attends une sauvegarde (toutes les 30 s environ).'
        elif engine.plan:                  # 01/12 : plus d'« Appliquer » : la copie se colle en jeu
            cur, txt_ = 3, 'Copie prête : vérifie-la dans la vue 3D, puis en jeu, « Coller » la pose.'
        elif engine.error:
            cur, txt_ = 1, '✖ ' + engine.error[:200]
        elif r_.get('cadre'):
            cur, txt_ = 1, 'Cadre trouvé ✔ — pose maintenant 1 bloc destination (un AUTRE matériau), puis attends une sauvegarde.'
        else:
            cur, txt_ = 1, ('Clique « Je pose mes blocs maintenant », puis en jeu : 2 blocs cadre (même matériau, coins '
                            'opposés) + 1 bloc destination (autre matériau). Attends ensuite une sauvegarde.')
        for k_, l_ in enumerate(l_etapes):
            if k_ < cur:
                l_.config(bg='#23402b', fg='#8fd19e', font=(FONT, 10))
            elif k_ == cur:
                l_.config(bg=ACCENT, fg='white', font=(FONT, 10, 'bold'))
            else:
                l_.config(bg=FIELD, fg=MUTED, font=(FONT, 10))
        l_conseil.config(text=txt_, fg=BAD if txt_.startswith('✖') else '#c4c9d2')
    page_cour = {'i': None}
    b_onglets = []
    # 21/11 (demande : « il faudrait que les deux soient séparés ») : le mode SUIT LA PAGE. Chaque page garde son
    # état : la copie d'un cadre (point de départ, rotation, décalage) et le plan en cours (plan, destination, bloc
    # choisi, rotation) ; passer d'une page à l'autre range l'un et reprend l'autre (une seule analyse à la fois :
    # pas plus de calcul qu'avant).
    etats_mode = {'copie': None, 'plan': None}
    CHAMPS_PLAN = ('paste_plan', 'at_last_dest', 'bloc_choisi', '_offset_dest', 'rotation', 'offset')
    CHAMPS_COPIE = ('reference', 'rotation', 'offset')

    def basculer_mode(vers):
        """vers = 0 (copie d'un cadre) ou 1 (plan) ; rien pour la page Mondes"""
        if vers == 1 and not engine.paste_plan and etats_mode['plan']:
            etats_mode['copie'] = {c: getattr(engine, c, None) for c in CHAMPS_COPIE}
            for c, v in etats_mode['plan'].items():
                setattr(engine, c, v)
            log(f'page Plans : reprise du plan « {os.path.basename(engine.paste_plan)[:-7]} »')
        elif vers == 0 and engine.paste_plan:
            etats_mode['plan'] = {c: getattr(engine, c, None) for c in CHAMPS_PLAN}
            engine.paste_plan, engine.at_last_dest, engine.bloc_choisi = None, False, None
            engine._offset_dest = None
            for c, v in (etats_mode['copie'] or {}).items():
                setattr(engine, c, v)
            log('page Copier : copie d\'un cadre (le plan en cours est gardé dans la page Plans)')
        else:
            return
        rot.set(engine.rotation * 90)
        engine.plan = engine.blocks = engine.error = None
        engine.error_scene = engine.error_preview = None
        if vers == 1:
            preview_plan(engine.paste_plan)          # la vue montre le plan en cours (simple / réaliste)
        else:
            v3.update(key=None, model=None, scene=None, vue_key=None, title='')   # rien tant que pas de copie
            draw3d()
        if engine.last_data is None:
            try:
                engine.last_data = open(engine.path, 'rb').read()
            except OSError:
                pass
        refresh_plans()
        refresh_refs()
        reanalyse()
    root._etats_mode = etats_mode                # tests invisibles

    def montrer_page(i, garder=True):
        if page_cour['i'] == i:
            return
        if page_cour['i'] is not None and i in (0, 1):
            basculer_mode(i)
        page_cour['i'] = i
        l_titre_page.config(text=TITRES_PAGES[i])        # 30/11 : bandeau propre à la page
        for k, a_ in enumerate(aides_pages):
            if k != i:
                a_.pack_forget()
        aides_pages[i].pack(side='right', before=l_titre_page)
        for k, fr_ in enumerate(pages_fr):
            if k != i:
                fr_.pack_forget()
        pages_fr[i].pack(fill='x', after=head)
        for n_, num in enumerate(PAGES[i][1]):
            o_ = CARTES[num]
            o_.pack_forget()
            o_.pack(in_=pages_fr[i], fill='x', padx=14, pady=(0, 12))
            o_.lift()                              # au-dessus du cadre de la page (créé après la carte)
            o_._num.config(text=str(n_ + 1) if len(PAGES[i][1]) > 1 else '•')
        for k, b_ in enumerate(b_onglets):
            on = k == i
            b_.config(bg=ACCENT if on else FIELD, fg='white' if on else '#c4c9d2',
                      activebackground=ACCENT if on else EDGE, font=(FONT, 11, 'bold' if on else 'normal'))
        outer_canvas.yview_moveto(0)
        if i == 2:
            try:
                page_coffres()
            except Exception as e_:
                log(f'page Coffres : impossible ({e_!r})')
        if garder:
            try:
                import json as _js
                _js.dump({'page': i, 'v': 2}, open(PREF_PAGE, 'w', encoding='utf-8'))
            except OSError:
                pass
    for k, (titre_, _n) in enumerate(PAGES):
        b_ = tk.Button(onglets, text=titre_, command=lambda k=k: montrer_page(k), relief='flat', bd=0, padx=16,
                       pady=8, cursor='hand2')
        b_.pack(side='left', padx=(0, 2))
        b_onglets.append(b_)
    try:                                  # 22/12 : icône du jeu sur l'onglet Terrain (texte seul si absente)
        import icones_jeu
        p_ = icones_jeu.chemin_nom('Pioche en fer')
        if p_:
            b_onglets[4]._icone = tk.PhotoImage(file=p_).subsample(3)
            if hasattr(b_onglets[4], 'icone'):       # thème du jeu (menu en jeu) : image= sert au dessin du bouton
                b_onglets[4].config(text='       Terrain')
                b_onglets[4].icone(b_onglets[4]._icone)
            else:
                b_onglets[4].config(image=b_onglets[4]._icone, compound='left', text='  Terrain')
    except Exception as e_:
        log(f'onglet Terrain : icône illisible ({e_!r})')
    for o_ in CARTES.values():
        o_.pack_forget()
    try:
        import json as _js
        d_ = _js.load(open(PREF_PAGE, encoding='utf-8'))
        p0 = int(d_.get('page', 0))
        if p0 == 2 and d_.get('v') != 2:          # 30/11 : « Mondes sauvegardés » passe de 2 à 3 (Coffres)
            p0 = 3
    except (OSError, ValueError, AttributeError, TypeError):
        p0 = 0
    # 07/12 (fonctions choisies, tools/fonctions.py) : onglet caché si sa fonction est décochée (relu toutes les 1,5 s :
    # une case cochée dans ⚙ le fait revenir sans redémarrer) ; « Mondes sauvegardés » toujours là
    FONCTIONS_PAGES = {0: ('zone',), 1: ('plans',), 2: ('chercher', 'suivis')}

    def pages_visibles():
        import fonctions as _fct
        a_ = _fct.actives()
        vis_ = [k for k in range(len(PAGES)) if any(a_[n] for n in FONCTIONS_PAGES.get(k, ())) or k not in FONCTIONS_PAGES]
        if not pinceau_var.get():                    # 17/12 (2) : page Terrain seulement case cochée
            vis_ = [k for k in vis_ if k != 4]
        return sorted(vis_, key=lambda k: 2.5 if k == 4 else k)     # 22/12 : Terrain avant « Mondes sauvegardés »

    def maj_onglets(repeter=True):
        try:
            vis_ = pages_visibles()
            if vis_ != getattr(maj_onglets, 'vus', None):
                maj_onglets.vus = vis_
                for b_ in b_onglets:
                    b_.pack_forget()
                for k in vis_:
                    b_onglets[k].pack(side='left', padx=(0, 2))
                if page_cour['i'] not in vis_:
                    montrer_page(vis_[0], garder=False)
        except Exception as e_:
            log(f'onglets : {e_!r}')
        if repeter:
            root.after(1500, maj_onglets)
    vis0 = pages_visibles()
    montrer_page(p0 if p0 in vis0 else vis0[0], garder=False)
    maj_onglets()
    root._maj_onglets = maj_onglets
    root._pages = (montrer_page, page_cour)      # tests invisibles

    plier_placement(False)
    attach_tips(root)
    root.after(200, tick)
    surveiller_blocage(root)

    def fermer():
        """fermeture immédiate : détruire un à un des milliers d'éléments Tk pouvait figer l'appli
        (blocage.txt du 19/11). Les écritures du monde se font dans le fil de la fenêtre : aucune n'est en cours ici."""
        try:
            root.withdraw()
        except Exception:
            pass
        fermer_annexes()
        os._exit(0)
    root.protocol('WM_DELETE_WINDOW', fermer)
    if EN_JEU['pid']:              # lancée par Flameforger : l'appli EST le menu en jeu (F10), voir en_jeu.py
        import en_jeu
        root._en_jeu = en_jeu.EnJeu(root, engine, EN_JEU['pid'], stop_paste, with_obj.get, fermer, log,
                                    masquer=masquer_plan, masque=lambda: plan_masque['v'],
                                    cacher_fantome=cacher_fantome)
    elif not os.environ.get('COMPAGNON_INVISIBLE'):
        # 24/11 (demande : « les raccourcis doivent être les mêmes entre appli et mod ») : appli normale, jeu lancé
        # avec Flameforger -> mêmes raccourcis (coller en direct, annuler, masquer) quand le jeu est au 1er plan
        import en_jeu
        import vers_flameforger as _vf
        if os.path.isdir(_vf.DOSSIER_FF):
            root._en_jeu = en_jeu.EnJeu(root, engine, None, stop_paste, with_obj.get, fermer, log,
                                        masquer=masquer_plan, masque=lambda: plan_masque['v'],
                                        cacher_fantome=cacher_fantome, appli=True)
    root.mainloop()


EN_JEU = {'pid': None}     # n° du jeu quand l'appli est lancée par Flameforger comme menu en jeu


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dossier', default=DEF_DIR, help='dossier des sauvegardes du jeu')
    ap.add_argument('--monde', default=None, help="world0, world1… (défaut : le dernier monde choisi dans l'appli)")
    ap.add_argument('--journal', default=DEF_LOG, help='enshrouded.log')
    ap.add_argument('--travail', default=DEF_WORK)
    ap.add_argument('--en-jeu', type=int, default=None, help='n° du jeu : menu en jeu de Flameforger (F10)')
    a = ap.parse_args()
    EN_JEU['pid'] = a.en_jeu
    priorite_basse()
    if True:          # 25/11 (demande : appli et mod identiques) : même thème partout, réglé par la roue ⚙
        import en_jeu
        if en_jeu.theme_voulu():
            import theme_enshrouded
            theme_enshrouded.activer()
    import une_appli                 # 01/12 : jamais 2 appli sur la même sauvegarde
    if not une_appli.demarrer(a.travail, a.en_jeu):
        return
    eng = Engine(a.dossier, a.monde or monde_choisi(), a.journal, a.travail)
    gui(eng)


if __name__ == '__main__':
    main()
