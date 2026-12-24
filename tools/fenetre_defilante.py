"""24/12 (demande : « la page est tellement grande, j'arrive pas à descendre ») : une fenêtre ne dépasse jamais la
zone de travail de l'écran (barre des tâches comprise, affichage 125 / 150 %, 1366 x 768). Le contenu défile
(molette + barre) ; `bas` (boutons) reste visible ; la fenêtre remonte si elle sort de l'écran en grandissant."""
import tkinter as tk

ZONE_ESSAI = None        # tests : (x, y, largeur, hauteur) à la place de l'écran réel
MARGE = 8


def zone_travail(fen):
    """(x, y, largeur, hauteur) utilisables de l'écran où est la fenêtre (sans la barre des tâches)"""
    if ZONE_ESSAI:
        return ZONE_ESSAI
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('ecran', wintypes.RECT), ('travail', wintypes.RECT),
                        ('dwFlags', wintypes.DWORD)]
        u = ctypes.WinDLL('user32')                  # à part : ne change pas les types des autres appels
        u.MonitorFromWindow.restype = ctypes.c_void_p
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        ref = fen if fen.winfo_ismapped() else fen.master
        i = Info(cbSize=ctypes.sizeof(Info))
        if u.GetMonitorInfoW(u.MonitorFromWindow(ref.winfo_id(), 2), ctypes.byref(i)):
            r = i.travail
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return 0, 0, fen.winfo_screenwidth(), fen.winfo_screenheight() - 48


class Defilante:
    """fen.corps = le cadre où ranger le contenu ; `bas` = cadre de `fen` gardé visible en bas"""

    def __init__(self, fen, bg, barre=None, padx=14, pady=12, bas=None):
        self.fen, self.bas, self.vu, self.job = fen, bas, None, None
        fen.configure(padx=0, pady=0)
        if bas is not None:
            bas.pack(side='bottom', fill='x', padx=padx, pady=(0, pady))
        self.cv = tk.Canvas(fen, bg=bg, highlightthickness=0, bd=0, width=1, height=1, yscrollincrement=20)
        if barre:                                    # barre fine du thème (compagnon.barre_fine)
            self.barre = barre(fen, self.cv, fond=bg)
        else:
            self.barre = tk.Scrollbar(fen, orient='vertical', command=self.cv.yview)
            self.cv.configure(yscrollcommand=self.barre.set)
        self.cv.pack(side='left', fill='both', expand=True)
        self.corps = tk.Frame(self.cv, bg=bg, padx=padx, pady=pady)
        ident = self.cv.create_window((0, 0), window=self.corps, anchor='nw')
        self.cv.bind('<Configure>', lambda e: self.cv.itemconfigure(ident, width=e.width))
        self.corps.bind('<Configure>', self._plus_tard, add='+')
        if bas is not None:
            bas.bind('<Configure>', self._plus_tard, add='+')
        fen.bind('<Map>', self._plus_tard, add='+')
        fen.bind('<MouseWheel>', self.molette)

    def molette(self, e):
        if self.corps.winfo_reqheight() > self.cv.winfo_height():
            self.cv.yview_scroll(-3 if e.delta > 0 else 3, 'units')
        return 'break'

    def _listes(self, w):
        """la molette sur une liste déroulante fait défiler la page, sans changer la valeur"""
        for c in w.winfo_children():
            if c.winfo_class() in ('TCombobox', 'TSpinbox', 'Spinbox'):
                c.bind('<MouseWheel>', self.molette)
            self._listes(c)

    def _plus_tard(self, _e=None):
        if self.job is None:
            self.job = self.fen.after_idle(self.ajuster)

    def ajuster(self, forcer=False):
        self.job = None
        fen = self.fen
        if not fen.winfo_exists():
            return
        self._listes(self.corps)
        fen.update_idletasks()
        haut, larg = self.corps.winfo_reqheight(), self.corps.winfo_reqwidth()
        h_bas = 0
        if self.bas is not None:
            p = self.bas.pack_info().get('pady', 0)
            h_bas = self.bas.winfo_reqheight() + (sum(p) if isinstance(p, tuple) else 2 * int(p))
            larg = max(larg, self.bas.winfo_reqwidth() + 2 * int(self.corps.cget('padx')))
        zx, zy, zl, zh = zone_travail(fen)
        titre = fen.winfo_rooty() - fen.winfo_y() if fen.winfo_ismapped() else 0
        if titre <= 0:
            titre = int(30 * max(1.0, fen.winfo_fpixels('1i') / 96))
        h_max = max(200, zh - titre - MARGE)
        h = min(haut + h_bas, h_max)
        defile = haut + h_bas > h_max
        if defile and not self.barre.winfo_manager():
            self.barre.pack(side='right', fill='y', padx=(0, 3), before=self.cv)
        elif not defile and self.barre.winfo_manager():
            self.barre.pack_forget()
            self.cv.yview_moveto(0)
        larg = min(larg + (14 if defile else 0), zl - 2 * MARGE)
        self.cv.configure(scrollregion=(0, 0, larg, haut))
        taille = (larg, h, fen.winfo_ismapped())
        if taille == self.vu and not forcer:
            return
        self.vu = taille
        if fen.winfo_ismapped():
            x, y = fen.winfo_x(), fen.winfo_y()
        else:                                        # 1re ouverture : près de la fenêtre principale
            x, y = fen.master.winfo_rootx() + 40, fen.master.winfo_rooty() + 40
            if fen.master.winfo_rootx() <= 0 and fen.master.winfo_rooty() <= 0:
                x, y = zx + (zl - larg) // 2, zy + (zh - h - titre) // 2
        x = max(zx, min(x, zx + zl - larg - MARGE))
        y = max(zy, min(y, zy + zh - h - titre - MARGE))
        fen.geometry(f'{larg}x{h}+{x}+{y}')
