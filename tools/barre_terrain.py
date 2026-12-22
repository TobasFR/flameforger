"""17/12 (2) (demande : « qu'on puisse choisir la texture directement en bas ») : barre du mode Terrain, en bas de la
fenêtre du jeu, façon barre d'objets du jeu : outil, taille et mode en cours à gauche, matières proposées (icônes
D'ORIGINE DU JEU, icones_jeu) à droite, la matière choisie encadrée et nommée. Un clic sur une matière la choisit ;
les raccourcis du mode (matière suivante / précédente…) la font défiler. Montrée seulement quand le mode Terrain est
allumé ET que le jeu (ou l'appli) est devant ; rien n'est écrit dans le jeu.
22/12 (2) (le joueur, visée à la souris : « que les raccourcis soient visibles ; qu'on puisse cliquer sur la barre ») :
une ligne d'aide (les commandes de la souris) sous les matières, et l'outil / la taille cliquables (clic = suivant,
clic droit = précédent, molette sur la barre = taille).

contenu(etat) donne ce que la barre montre (testé sans fenêtre) ; Barre(root, …).maj() l'affiche."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pinceau_terrain as pt  # noqa: E402

N_CASES = 9                     # matières visibles à la fois
FOND, CASE, CHOIX, TEXTE, PALE = '#11151b', '#232a35', '#d9a441', '#e8e8e8', '#9aa3b2'


def contenu(e=None):
    """{'outil', 'taille', 'mode', 'cases': [(index, nom, itemId, choisie)], 'avant', 'apres', 'nom'} d'après l'état"""
    e = e or pt.etat()
    ms = pt.choix_matieres(e['mode'])
    vals = [m for m, _n, _i in ms]
    i = vals.index(e['materiau']) if e['materiau'] in vals else 0
    d = pt.fenetre(len(ms), i, N_CASES)
    tranche = ms[d:d + N_CASES]
    nom = ms[i][1] if e['materiau'] in vals else pt.toutes_matieres().get(e['materiau'], ('?', None))[0]
    return {'outil': pt.NOMS_OUTILS[e['outil']], 'taille': f"{e['rayon']} m", 'mode': pt.NOMS_MODES[e['mode']],
            'cases': [(m, n, it, m == e['materiau']) for m, n, it in tranche], 'avant': d > 0,
            'apres': d + N_CASES < len(ms), 'nom': nom}


class Barre:
    def __init__(self, root, pid, choisir, rendre_focus=None, journal=print, changer=None):
        self.root, self.pid, self.choisir, self.rendre_focus, self.journal = root, pid, choisir, rendre_focus, journal
        self.changer = changer          # changer(clé, sens) : 'outil' / 'rayon', +1 / -1
        self.win = None
        self.images = {}
        self.vu = None

    def _image(self, iid):
        import tkinter as tk
        if iid in self.images:
            return self.images[iid]
        img = None
        try:
            import icones_jeu
            p = icones_jeu.chemin(iid) if iid else None
            if p:
                img = tk.PhotoImage(file=p)
        except Exception as x:
            self.journal(f'barre terrain : icône {iid} illisible ({x!r})')
        self.images[iid] = img
        return img

    def _construire(self):
        import tkinter as tk
        w = tk.Toplevel(self.root)
        w._flottante = True
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', 0.93)
        w.configure(bg=FOND)
        self.win = w
        self.cadre = tk.Frame(w, bg=FOND, padx=10, pady=6)
        self.cadre.pack()

    def cacher(self):
        if self.win is not None:
            try:
                self.win.withdraw()
            except Exception:
                pass

    def rect(self):
        """(x0, y0, x1, y1) de la barre à l'écran, None si cachée"""
        try:
            if self.win is None or self.win.state() == 'withdrawn':
                return None
            w = self.win
            x, y = w.winfo_rootx(), w.winfo_rooty()
            return x, y, x + w.winfo_width(), y + w.winfo_height()
        except Exception:
            return None

    def maj(self, montrer=True, aide=None):
        """redessine si l'état a changé, place la barre en bas du jeu ; montrer=False -> cachée ; aide = ligne des
        commandes de la souris (ou None)"""
        if os.environ.get('COMPAGNON_INVISIBLE'):
            c = contenu()
            c['aide'] = aide
            return c
        import tkinter as tk
        import menu_jeu as mj_
        if not montrer:
            self.cacher()
            return None
        c = contenu()
        c['aide'] = aide
        if self.win is None:
            self._construire()
        cle = repr(c)
        if cle != self.vu:
            self.vu = cle
            for x in self.cadre.winfo_children():
                x.destroy()
            g = tk.Frame(self.cadre, bg=FOND)
            g.pack(side='left', padx=(0, 12))
            l_o = tk.Label(g, text=c['outil'], bg=FOND, fg=TEXTE, font=('Segoe UI', 12, 'bold'))
            l_o.pack(anchor='w')
            l_t = tk.Label(g, text=c['taille'], bg=FOND, fg=PALE, font=('Segoe UI', 9))
            l_t.pack(anchor='w')
            if self.changer:
                for z, cle in ((l_o, 'outil'), (l_t, 'rayon')):
                    z.configure(cursor='hand2')
                    z.bind('<Button-1>', lambda _e, k=cle: self._changer(k, 1))
                    z.bind('<Button-3>', lambda _e, k=cle: self._changer(k, -1))
            tk.Label(g, text=c['mode'], bg=FOND, fg=PALE, font=('Segoe UI', 9)).pack(anchor='w')
            d = tk.Frame(self.cadre, bg=FOND)
            d.pack(side='left')
            ligne = tk.Frame(d, bg=FOND)
            ligne.pack()
            tk.Label(ligne, text='‹' if c['avant'] else ' ', bg=FOND, fg=PALE,
                     font=('Segoe UI', 16)).pack(side='left', padx=2)
            for m, nom, iid, choisie in c['cases']:
                f = tk.Frame(ligne, bg=CHOIX if choisie else CASE, padx=2, pady=2, cursor='hand2')
                f.pack(side='left', padx=2)
                img = self._image(iid)
                if img is not None:
                    l_ = tk.Label(f, image=img, bg=CASE, width=56, height=56)
                else:                                    # « Matière du terrain visé » : pas d'objet du jeu
                    l_ = tk.Label(f, text='?', bg=CASE, fg=PALE, width=4, height=2, font=('Segoe UI', 16, 'bold'))
                l_.pack()
                for z in (f, l_):
                    z.bind('<Button-1>', lambda _e, m=m: self._clic(m))
            tk.Label(ligne, text='›' if c['apres'] else ' ', bg=FOND, fg=PALE,
                     font=('Segoe UI', 16)).pack(side='left', padx=2)
            tk.Label(d, text=c['nom'], bg=FOND, fg=CHOIX, font=('Segoe UI', 10, 'bold')).pack(pady=(3, 0))
            if c['aide']:
                tk.Label(self.cadre, text=c['aide'], bg=FOND, fg=PALE, font=('Segoe UI', 9), justify='left',
                         wraplength=640).pack(side='bottom', fill='x', pady=(4, 0), before=g)
            if self.changer:
                self.win.bind('<MouseWheel>', lambda e: self._changer('rayon', 1 if e.delta > 0 else -1))
        w = self.win
        w.update_idletasks()
        _h, rect = mj_.fenetre_jeu(self.pid) if self.pid else (None, None)
        if rect:
            x = rect[0] + (rect[2] - rect[0] - w.winfo_reqwidth()) // 2
            y = rect[3] - w.winfo_reqheight() - 110          # au-dessus de la barre d'objets du jeu
        else:
            x, y = 200, 700
        w.geometry(f'+{x}+{y}')
        if w.state() == 'withdrawn':
            w.deiconify()
            w.lift()
        return c

    def _changer(self, cle, sens):
        try:
            self.changer(cle, sens)
        finally:
            if self.rendre_focus:
                self.rendre_focus()

    def _clic(self, m):
        try:
            self.choisir(m)
        finally:
            if self.rendre_focus:
                self.rendre_focus()
