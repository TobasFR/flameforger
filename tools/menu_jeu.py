"""Menu EN JEU de Flameforger : fenêtre posée par-dessus le jeu (jeu en fenêtré / sans bordure), comme le World
Editor de ShroudForge. Lancé tout seul par notre DLL au démarrage du jeu (flameforger\\config\\menu-jeu.txt) ;
se ferme quand le jeu se ferme. Rien n'est écrit dans les sauvegardes : il dépose des commandes pour le mod.

Touches (seulement quand le jeu est au premier plan ; réglables dans compagnon/menu_jeu.json) :
  F7  ouvrir / fermer le menu        F8  coller le plan choisi là où on vise (marteau en main)
  F9  annuler le dernier collage
Pages : « 📚 Plans et import » (choix du plan, rotation, objets, import .ecplan / .vox) ;
        « ✂ Copier-coller » (phase 2 : copie en direct dans le jeu, à venir).

py tools/menu_jeu.py [--pid PID]     (COMPAGNON_INVISIBLE=1 : rien à l'écran, pour les tests)
"""
import argparse
import ctypes
import glob
import json
import os
import shutil
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import filedialog, messagebox, simpledialog

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vers_flameforger as vf   # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANS = os.path.join(RACINE, 'compagnon', 'plans')
MINIS = os.path.join(PLANS, 'miniatures')
REGLAGES = os.path.join(RACINE, 'compagnon', 'menu_jeu.json')
INVISIBLE = bool(os.environ.get('COMPAGNON_INVISIBLE'))
DEFAUT = {'touche_menu': 'F7', 'touche_coller': 'F8', 'touche_annuler': 'F9',
          'plan': None, 'rotation': 0, 'objets': True, 'fantome': True,
          'ancre': "Bloc d'ancrage du plan (comme avant)"}
# 22/11 (demande : « pour le marché il est pris sur le bord gauche, pas facile à placer ») : quel point du plan se
# pose sur le bloc visé — même liste et même calcul que « Bloc destination = » de l'appli (compagnon.ANCRES,
# Engine.ancre_decal, fantome.dest_ancree) ; (avant, arrière) / (gauche, droite) vus face à la façade
ANCRES = [("Bloc d'ancrage du plan (comme avant)", None), ('Centre', (0, 0)),
          ("Milieu de l'avant (façade)", (1, 0)), ("Milieu de l'arrière", (-1, 0)),
          ('Milieu du côté gauche', (0, -1)), ('Milieu du côté droit', (0, 1)),
          ('Coin avant gauche', (1, -1)), ('Coin avant droit', (1, 1)),
          ('Coin arrière gauche', (-1, -1)), ('Coin arrière droit', (-1, 1)),
          ("🎯 Bloc choisi dans la vue 3D de l'appli", 'vue')]     # compagnon/accroches.json (par plan)
VK = {f'F{i}': 0x6F + i for i in range(1, 13)}
# 22/11 : autres touches possibles pour les raccourcis (roue crantée de l'appli en jeu) ; noms en MAJUSCULES
VK.update({'INSER': 0x2D, 'SUPPR': 0x2E, 'ORIGINE': 0x24, 'FIN': 0x23, 'PAUSE': 0x13, 'PAVÉ *': 0x6A,
           'PAVÉ +': 0x6B, 'PAVÉ -': 0x6D, 'PAVÉ /': 0x6F, **{f'PAVÉ {i}': 0x60 + i for i in range(10)}})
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


def lire_reglages():
    r = dict(DEFAUT)
    try:
        r.update(json.load(open(REGLAGES, encoding='utf-8')))
    except (OSError, ValueError):
        pass
    return r


def ecrire_reglages(r):
    try:
        json.dump(r, open(REGLAGES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except OSError:
        pass


def liste_plans():
    return sorted(glob.glob(os.path.join(PLANS, '*.ecplan')), key=lambda f: os.path.basename(f).lower())


def miniature(plan):
    """dernière miniature de l'appli (compagnon/plans/miniatures/<nom>.<horodatage>.png) ou None"""
    nom = os.path.splitext(os.path.basename(plan))[0]
    l = sorted(glob.glob(os.path.join(MINIS, glob.escape(nom) + '.*.png')))
    return l[-1] if l else None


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


class Menu:
    def __init__(self, pid):
        self.pid = pid
        self.r = lire_reglages()
        import langue              # 26/11 : textes traduits (tools/langue.py)
        langue.installer()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title('Flameforger')
        self.root.configure(bg=BG)
        self.root.attributes('-topmost', True)
        self.root.protocol('WM_DELETE_WINDOW', self.cacher)
        self.visible = False
        self.appuyees = set()
        self.occupe = False
        self.images = {}
        self.bulle = None
        self.montre_a = 0.0
        self.fantome = None
        self.construire()
        self.root.after(50, self.boucle)

    # ------------------------------------------------------------------ fenêtre
    def construire(self):
        r = self.root
        haut = tk.Frame(r, bg=BG)
        haut.pack(fill='x', padx=10, pady=(8, 4))
        tk.Label(haut, text='Flameforger', bg=BG, fg=TEXTE, font=('Segoe UI', 14, 'bold')).pack(side='left')
        tk.Label(haut, text=f"   {self.r['touche_menu']} : fermer   {self.r['touche_coller']} : coller où je vise   "
                            f"{self.r['touche_annuler']} : annuler", bg=BG, fg='#9aa4b2',
                 font=('Segoe UI', 9)).pack(side='left')
        onglets = tk.Frame(r, bg=BG)
        onglets.pack(fill='x', padx=10)
        self.pages = {}
        self.b_onglets = {}
        for cle, titre in (('plans', '📚  Plans et import'), ('copie', '✂  Copier-coller')):
            b = tk.Button(onglets, text=titre, relief='flat', bd=0, padx=14, pady=5, fg=TEXTE, bg=CARTE,
                          activebackground=BLEU, font=('Segoe UI', 10), command=lambda c=cle: self.page(c))
            b.pack(side='left', padx=(0, 4))
            self.b_onglets[cle] = b
            self.pages[cle] = tk.Frame(r, bg=BG)
        self.page_plans(self.pages['plans'])
        self.page_copie(self.pages['copie'])
        self.page('plans')

    def page(self, cle):
        for c, f in self.pages.items():
            f.pack_forget()
            self.b_onglets[c].configure(bg=BLEU if c == cle else CARTE)
        self.pages[cle].pack(fill='both', expand=True, padx=10, pady=8)

    def page_plans(self, f):
        gauche = tk.Frame(f, bg=BG)
        gauche.pack(side='left', fill='y')
        self.liste = tk.Listbox(gauche, width=30, height=16, bg=CARTE, fg=TEXTE, selectbackground=BLEU,
                                relief='flat', font=('Segoe UI', 10), exportselection=False)
        self.liste.pack(fill='y', expand=True)
        self.liste.bind('<<ListboxSelect>>', lambda e: self.apercu())
        self.liste.bind('<Double-Button-1>', lambda e: self.choisir())
        tk.Button(gauche, text='📥  Importer… (.ecplan / .vox)', command=self.importer, relief='flat', bg='#4a5262',
                  fg=TEXTE, font=('Segoe UI', 9)).pack(fill='x', pady=(6, 0))
        droite = tk.Frame(f, bg=BG)
        droite.pack(side='left', fill='both', expand=True, padx=(10, 0))
        cadre = tk.Frame(droite, bg=CARTE, width=360, height=240)     # taille en PIXELS (un Label sans image
        cadre.pack_propagate(False)                                   # compte en caractères : menu énorme)
        cadre.pack(anchor='w')
        self.image = tk.Label(cadre, bg=CARTE)
        self.image.pack(fill='both', expand=True)
        self.info = tk.Label(droite, text='', bg=BG, fg='#9aa4b2', font=('Segoe UI', 9), justify='left')
        self.info.pack(anchor='w', pady=(4, 6))
        rot = tk.Frame(droite, bg=BG)
        rot.pack(anchor='w')
        tk.Label(rot, text='Rotation :', bg=BG, fg=TEXTE, font=('Segoe UI', 10)).pack(side='left')
        self.rot = tk.IntVar(value=self.r['rotation'])
        for a in (0, 90, 180, 270):
            tk.Radiobutton(rot, text=f'{a}°', value=a, variable=self.rot, indicatoron=False, width=5, bg=CARTE,
                           fg=TEXTE, selectcolor=BLEU, relief='flat', command=self.garder).pack(side='left', padx=2)
        anc = tk.Frame(droite, bg=BG)
        anc.pack(anchor='w', pady=(6, 0))
        tk.Label(anc, text='Bloc destination =', bg=BG, fg=TEXTE, font=('Segoe UI', 10)).pack(side='left')
        self.anc = tk.StringVar(value=self.r['ancre'] if self.r.get('ancre') in dict(ANCRES) else ANCRES[0][0])
        om = tk.OptionMenu(anc, self.anc, *[a for a, _ in ANCRES], command=lambda *_: self.garder())
        om.configure(bg=CARTE, fg=TEXTE, activebackground=BLEU, activeforeground='white', relief='flat',
                     highlightthickness=0, font=('Segoe UI', 9))
        om['menu'].configure(bg=CARTE, fg=TEXTE, font=('Segoe UI', 9))
        om.pack(side='left', padx=(6, 0))
        tk.Label(droite, text='(le point du plan qui se pose là où tu vises ; avant = façade)', bg=BG, fg='#9aa4b2',
                 font=('Segoe UI', 8)).pack(anchor='w')
        self.obj = tk.BooleanVar(value=self.r['objets'])
        tk.Checkbutton(droite, text='Poser aussi les objets (coffres vides, sans nom)', variable=self.obj,
                       bg=BG, fg=TEXTE, selectcolor=CARTE, activebackground=BG, command=self.garder,
                       font=('Segoe UI', 10)).pack(anchor='w', pady=(6, 0))
        self.fan = tk.BooleanVar(value=self.r['fantome'])
        tk.Checkbutton(droite, text='Voir le plan en jeu (fantôme qui suit la visée)', variable=self.fan,
                       bg=BG, fg=TEXTE, selectcolor=CARTE, activebackground=BG, command=self.garder,
                       font=('Segoe UI', 10)).pack(anchor='w')
        tk.Button(droite, text='✔  Choisir ce plan', command=self.choisir, relief='flat', bg=BLEU, fg='white',
                  font=('Segoe UI', 11, 'bold'), pady=6).pack(fill='x', pady=(10, 0))
        self.choisi = tk.Label(droite, text='', bg=BG, fg='#7fd08a', font=('Segoe UI', 9))
        self.choisi.pack(anchor='w', pady=(4, 0))
        self.remplir()

    def page_copie(self, f):
        tk.Label(f, text='Copier-coller EN JEU — bientôt (phase 2)\n\n'
                         'Viser un coin, touche ; viser l\'autre coin, touche ; puis Copier ou Déplacer, et coller avec '
                         f"{self.r['touche_coller']} là où on vise.\nEn attendant : l'appli Flameforger (page « Copier / "
                         'couper-coller »).', bg=BG, fg=TEXTE, font=('Segoe UI', 10), justify='left'
                 ).pack(anchor='w', pady=20)

    def remplir(self):
        self.plans = liste_plans()
        self.liste.delete(0, 'end')
        for p in self.plans:
            self.liste.insert('end', os.path.splitext(os.path.basename(p))[0])
        if self.r['plan'] in self.plans:
            i = self.plans.index(self.r['plan'])
            self.liste.selection_set(i)
            self.liste.see(i)
            self.choisi.configure(text=f"Plan choisi : {os.path.basename(self.r['plan'])[:-7]}")
        self.apercu()

    def plan_selectionne(self):
        s = self.liste.curselection()
        return self.plans[s[0]] if s else None

    def apercu(self):
        p = self.plan_selectionne()
        if not p:
            return
        m = miniature(p)
        img = None
        if m:
            try:
                img = tk.PhotoImage(file=m)
                k = max(1, img.width() // 360 + (img.width() % 360 > 0), img.height() // 240 + (img.height() % 240 > 0))
                img = img.subsample(k) if k > 1 else img
            except tk.TclError:
                img = None
        self.images['apercu'] = img
        self.image.configure(image=img or '', text='' if img else 'pas de miniature', fg='#9aa4b2')
        try:
            pl = vf.plans.load(p)
            s = pl['size']
            self.info.configure(text=f"{s[0] / 2:g} × {s[2] / 2:g} m au sol, {s[1] / 2:g} m de haut — "
                                     f"{len(pl.get('entities', []))} objet(s)")
        except Exception as e:
            self.info.configure(text=f'plan illisible : {e}')

    def garder(self):
        self.r['rotation'], self.r['objets'] = self.rot.get(), bool(self.obj.get())
        self.r['fantome'] = bool(self.fan.get())
        self.r['ancre'] = self.anc.get()
        ecrire_reglages(self.r)
        self.maj_fantome()

    def choisir(self):
        p = self.plan_selectionne()
        if not p:
            return
        self.r['plan'] = p
        self.garder()
        nom = os.path.basename(p)[:-7]
        self.choisi.configure(text=f'Plan choisi : {nom}')
        self.cacher()
        self.maj_fantome()
        self.dire(f"Plan « {nom} » choisi : marteau en main, vise et appuie sur {self.r['touche_coller']}.")

    def importer(self):
        f = filedialog.askopenfilename(parent=self.root, title='Importer un plan ou un modèle MagicaVoxel',
                                       filetypes=[('Plans et MagicaVoxel', '*.ecplan *.vox')])
        if not f:
            return
        try:
            nom = os.path.splitext(os.path.basename(f))[0]
            out = os.path.join(PLANS, nom + '.ecplan')
            if os.path.exists(out) and not messagebox.askyesno('Importer', f'Le plan « {nom} » existe déjà.\n\n'
                                                                           'Le remplacer ?', parent=self.root):
                return
            if f.lower().endswith('.vox'):
                import vox_import
                grand = messagebox.askyesno('Taille d\'un cube MagicaVoxel',
                                            'Oui = 1 m (comme les blocs du jeu)\nNon = 0,5 m (deux fois plus de '
                                            'détails)', parent=self.root)
                nom = simpledialog.askstring('MagicaVoxel', 'Nom du plan :', parent=self.root, initialvalue=nom)
                if not nom:
                    return
                out = os.path.join(PLANS, nom + '.ecplan')
                cat = vox_import.object_catalog(None, PLANS, log=lambda *a: None)
                pl = vox_import.to_plan(f, nom, 2 if grand else 1, log=lambda *a: None, catalog=cat)
                vf.plans.save(pl, out)
            else:
                vf.plans.load(f)
                shutil.copy2(f, out)
        except Exception as e:
            messagebox.showwarning('Importer', f'Fichier invalide :\n{e}', parent=self.root)
            return
        self.remplir()
        if out in self.plans:
            i = self.plans.index(out)
            self.liste.selection_clear(0, 'end')
            self.liste.selection_set(i)
            self.liste.see(i)
            self.apercu()

    def montrer(self):
        # 22/11 : le fantôme a pu changer le bloc d'accroche (Maj + flèches) : relire le choix avant d'afficher
        a = lire_reglages().get('ancre')
        if a in dict(ANCRES) and a != self.r.get('ancre'):
            self.r['ancre'] = a
            self.anc.set(a)
        h, rect = fenetre_jeu(self.pid)
        self.root.update_idletasks()
        w, ht = max(self.root.winfo_reqwidth(), 640), self.root.winfo_reqheight()
        if rect:
            x = rect[0] + (rect[2] - rect[0] - w) // 2
            y = rect[1] + max(40, (rect[3] - rect[1] - ht) // 3)
            self.root.geometry(f'{w}x{ht}+{x}+{y}')
        self.remplir()
        if not INVISIBLE:
            self.root.deiconify()
            self.root.lift()
            prendre_premier_plan(self.root)
        self.visible = True
        self.montre_a = time.time()

    def cacher(self, rendre=True):
        self.root.withdraw()
        self.visible = False
        h, _ = fenetre_jeu(self.pid)
        if h and rendre:
            u32.SetForegroundWindow(h)       # retour au jeu (souris reprise par le jeu)

    # ------------------------------------------------------------------ fantôme (aperçu du plan en jeu)
    def maj_fantome(self):
        """écrit compagnon/fantome.json pour le fantôme de l'appli (mode « suit l'aperçu de construction ») et le
        lance s'il ne tourne pas. Case décochée ou pas de plan : le fantôme n'affiche rien."""
        plan = self.r.get('plan')
        actif = bool(self.r.get('fantome') and plan and os.path.exists(plan))
        d = {'plan_file': os.path.basename(plan) if actif else None, 'rotation': self.r['rotation'] // 90,
             'etat': 'attente', 'opacite': 0.35, 'objets': bool(self.r['objets']), 'suivre_apercu': True,
             'par_menu': True, 'ancre': ancre_choisie(self.r), 'monde': 'world0'}
        f = os.path.join(RACINE, 'compagnon', 'fantome.json')
        try:
            json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'))
            os.replace(f + '.tmp', f)
        except OSError:
            pass
        import fonctions                    # 07/12 : aucune fonction qui se sert du fantôme -> jamais lancé
        if (actif and not INVISIBLE and fonctions.fantome_utile()
                and (self.fantome is None or self.fantome.poll() is not None)):
            import subprocess
            pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
            self.fantome = subprocess.Popen([pyw if os.path.exists(pyw) else sys.executable,
                                             os.path.join(RACINE, 'tools', 'fantome.py'), '--pid', str(self.pid),
                                             '--avec-jeu'], cwd=RACINE, creationflags=0x08000000)

    def arreter_fantome(self):
        """le fantôme lancé par le menu s'arrête avec lui (Steam attend la fin de tout ce que le jeu a lancé)"""
        if self.fantome is not None and self.fantome.poll() is None:
            self.fantome.terminate()      # son rendu (fantome_rendu.py --parent) s'arrête quand il disparaît

    def dest_fantome(self):
        """position montrée par le fantôme (compagnon/fantome_apercu.json, récente) ou None"""
        f = os.path.join(RACINE, 'compagnon', 'fantome_apercu.json')
        try:
            if not self.r.get('fantome') or time.time() - os.path.getmtime(f) > 600:
                return None
            d = json.load(open(f, encoding='utf-8')).get('dest')
            return tuple(int(c) for c in d) if d else None
        except (OSError, ValueError):
            return None

    # ------------------------------------------------------------------ bulle de message
    def dire(self, texte, duree=5000):
        if INVISIBLE:
            print('[bulle]', texte, flush=True)
            return
        if self.bulle is None:
            b = tk.Toplevel(self.root)
            b.overrideredirect(True)
            b.attributes('-topmost', True)
            b.attributes('-alpha', 0.92)
            b.configure(bg='#11151b')
            self.bulle_txt = tk.Label(b, bg='#11151b', fg=TEXTE, font=('Segoe UI', 11), padx=16, pady=8)
            self.bulle_txt.pack()
            self.bulle = b
        self.bulle_txt.configure(text=texte)
        self.bulle.update_idletasks()
        _, rect = fenetre_jeu(self.pid)
        w = self.bulle.winfo_reqwidth()
        x, y = ((rect[0] + rect[2] - w) // 2, rect[1] + 90) if rect else (100, 90)   # sous la ligne du fantôme
        self.bulle.geometry(f'+{x}+{y}')
        if jeu_ou_moi_devant(self.pid):
            self.bulle.deiconify()
            self.bulle.lift()
        bulle_suivre(self.root, self.bulle, self.pid, duree)       # 29/11 : cachée si une autre fenêtre est devant

    # ------------------------------------------------------------------ touches et actions
    def touche(self, nom):
        """vrai une fois par appui (front montant)"""
        vk = VK.get(str(self.r.get(nom, '')).upper())
        import bloque_touches                 # 07/12 : rien quand l'overlay Steam prend le clavier
        bas = bool(vk and bloque_touches.bas(vk))
        if bas and nom not in self.appuyees:
            self.appuyees.add(nom)
            return True
        if not bas:
            self.appuyees.discard(nom)
        return False

    def boucle(self):
        if not jeu_vivant(self.pid):
            self.arreter_fantome()
            self.root.destroy()
            return
        fg = u32.GetForegroundWindow()
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
        jeu_devant = p.value == self.pid
        moi_devant = self.visible and fg and fg == u32.GetParent(self.root.winfo_id())
        if jeu_devant or moi_devant:
            if self.touche('touche_menu'):
                self.cacher() if self.visible else self.montrer()
                self.root.after(40, self.boucle)
                return
        if self.visible and jeu_devant and time.time() - self.montre_a > 0.5 and not self.dialogue_ouvert():
            self.cacher(rendre=False)        # clic dans le jeu : le menu disparaît
        if jeu_devant:
            if self.touche('touche_coller'):
                self.coller()
            if self.touche('touche_annuler'):
                self.annuler()
        self.root.after(40, self.boucle)

    def dialogue_ouvert(self):
        return any(isinstance(w, tk.Toplevel) and w is not self.bulle and w.winfo_viewable()
                   for w in self.root.winfo_children())

    def en_fond(self, travail):
        if self.occupe:
            self.dire('Patiente : une opération est en cours.')
            return
        self.occupe = True

        def fil():
            try:
                travail()
            except SystemExit as e:
                self.root.after(0, self.dire, f'✘ {e}')
            except Exception as e:
                self.root.after(0, self.dire, f'✘ Erreur : {e}')
            finally:
                self.occupe = False
        threading.Thread(target=fil, daemon=True).start()

    def coller(self):
        plan = self.r.get('plan')
        if not plan or not os.path.exists(plan):
            self.dire(f"Choisis d'abord un plan ({self.r['touche_menu']}).")
            return
        nom = os.path.basename(plan)[:-7]
        if dict(ANCRES).get(self.r.get('ancre')) == 'vue' and not vf.plans.accroche_de(plan):
            self.dire(f"🎯 Aucun bloc choisi pour « {nom} » : choisis-le dans la vue 3D de l'appli (bouton 🎯). "
                      "Collé sur le bloc d'ancrage du plan.", 8000)

        def travail():
            # même position que le fantôme (s'il suit la visée), sinon la visée lue maintenant
            dest = self.dest_fantome() if self.r.get('fantome') else None     # déjà ancrée par le fantôme
            if not dest:
                dest = dest_ancree(plan, visee_immediate(self.pid), self.r['rotation'] // 90, ancre_choisie(self.r))
            self.root.after(0, self.dire, f'Collage de « {nom} »…', 60000)
            base = vf.convertir(plan, dest, self.r['rotation'] // 90, None, False, objets=self.r['objets'],
                                log=lambda *a: None)
            r = vf.attendre_resultat(base, delai=120, log=lambda *a: None)
            self.root.after(0, self.dire, resume(r) if r else '✘ Pas de réponse du mod (monde chargé ?)', 8000)
        self.en_fond(travail)

    def annuler(self):
        def travail():
            self.root.after(0, self.dire, 'Annulation…', 60000)
            n = vf.annuler(log=lambda *a: None)
            r = vf.attendre_resultat(n, delai=120, log=lambda *a: None)
            self.root.after(0, self.dire, ('↺ ' + resume(r)) if r else '✘ Pas de réponse du mod', 8000)
        self.en_fond(travail)

    def lancer(self):
        import atexit
        atexit.register(self.arreter_fantome)
        self.maj_fantome()
        self.dire(f"Flameforger prêt : {self.r['touche_menu']} = menu", 4000)
        self.root.mainloop()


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


def ancre_choisie(r):
    """(avant/arrière, gauche/droite) du « Bloc destination = » choisi, ou None (bloc d'ancrage du plan)"""
    a = dict(ANCRES).get(r.get('ancre'))
    if a == 'vue':
        return vf.plans.accroche_de(r.get('plan'))         # None si pas encore choisi pour ce plan
    return list(a) if a else None


def dest_ancree(chemin_plan, v, k, ancre):
    """point d'ancrage à coller (voxels) pour que le point `ancre` de la boîte tournée tombe sur le voxel visé v ;
    même calcul que fantome.dest_ancree (sans numpy). Hauteur inchangée."""
    v = [int(c) for c in v]
    if not ancre:
        return tuple(v)
    pl = vf.plans.load(chemin_plan)
    tt = vf.plans.transform_for(pl, tuple(v), k)
    if isinstance(ancre, dict):
        d = vf.plans.decal_bloc(tt, ancre['bloc'], v)
        return tuple(a + b for a, b in zip(v, d))
    fx, fz = 0, 1                                   # repères du bâtiment (fantome.reperes_batiment)
    for _ in range(k % 4):
        fx, fz = fz, -fx
    f_, r_ = (fx, fz), (-fz, fx)
    hi = [a + z - 1 for a, z in zip(tt.D, tt.size)]
    pt = []
    for q, i in ((0, 0), (2, 1)):
        c = ancre[0] * f_[i] + ancre[1] * r_[i]
        pt.append(tt.D[q] if c < 0 else hi[q] if c > 0 else (tt.D[q] + hi[q]) // 2)
    return (v[0] + v[0] - pt[0], v[1], v[2] + v[2] - pt[1])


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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pid', type=int)
    a = ap.parse_args()
    if sys.stderr is None:          # lancé sans console (pyw, par le mod) : erreurs dans compagnon/menu_jeu.log
        sys.stdout = sys.stderr = open(os.path.join(RACINE, 'compagnon', 'menu_jeu.log'), 'a', encoding='utf-8',
                                       buffering=1)
        print(time.strftime('%Y-%m-%d %H:%M:%S'), 'menu en jeu démarré', flush=True)
    import memoire_jeu as mj
    pid = a.pid or mj.trouver_pid()
    if not pid:
        raise SystemExit("Le jeu n'est pas lancé.")
    # une seule copie du menu par lancement du jeu
    verrou = ctypes.windll.kernel32.CreateMutexW(None, False, f'Local\\Flameforger.MenuJeu.{pid}')
    if ctypes.windll.kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
        return
    Menu(pid).lancer()
    del verrou


if __name__ == '__main__':
    main()
