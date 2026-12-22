"""Thème « façon Enshrouded » de l'appli compagnon (22/11 : « quand on ouvre le menu on ne sort pas
totalement de l'immersion »). Actif en mode en jeu (compagnon.py --en-jeu), réglable dans la roue crantée.

Principe : TOUTES les couleurs passent par tkinter.Misc._options (création des widgets, configure, dessins des
canevas) : on les traduit là, une fois pour toutes, sans toucher aux centaines de couleurs écrites dans le code.
  - gris / bleu-gris (fonds, cadres, textes) -> bruns chauds et parchemin, même clarté ;
  - bleus (boutons principaux, sélection)    -> or / bronze ;
  - verts (boutons « OK »)                   -> vert mousse sourd ;
  - rouges, oranges, jaunes, magenta         -> inchangés (alertes, marqueurs) ;
  - police « Segoe UI »                      -> Constantia (à empattements, lisible en petit).
Aucune image ni police du jeu : seulement des teintes et une police de Windows.
"""
import colorsys
import re
import tkinter as tk

POLICE = 'Constantia'
_HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
_cache = {}
_sorties = set()     # couleurs déjà traduites (relues par cget puis remises) : jamais traduites 2 fois
_actif = {'v': False}


def couleur(c):
    """'#rrggbb' -> la même couleur dans le thème (autre chose : rendu tel quel)"""
    if not isinstance(c, str) or not _HEX.match(c):
        return c
    r = _cache.get(c.lower())
    if r:
        return r
    if c.lower() in _sorties:
        return c
    rr, gg, bb = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(rr, gg, bb)
    deg = h * 360
    if s < 0.28 or l < 0.06:                     # gris, bleu-gris : bois sombre / parchemin
        if l < 0.5:
            h2, s2, l2 = 30 / 360, 0.17 + 0.1 * (l / 0.5), l * 0.9
        else:
            h2, s2, l2 = 40 / 360, 0.38, min(0.93, l * 0.98)
    elif 175 <= deg <= 265:                      # bleus : or / bronze
        h2, s2, l2 = 38 / 360, min(0.62, s * 0.95 + 0.1), l * 0.98
    elif 85 <= deg < 175:                        # verts : mousse
        h2, s2, l2 = 78 / 360, s * 0.55, l
    else:                                        # rouge, orange, jaune, magenta : gardés
        _cache[c.lower()] = c
        return c
    r2, g2, b2 = colorsys.hls_to_rgb(h2, l2, s2)
    r = '#%02x%02x%02x' % tuple(round(v * 255) for v in (r2, g2, b2))
    _cache[c.lower()] = r
    _sorties.add(r)
    return r


def _police(v):
    if isinstance(v, (tuple, list)) and v and v[0] == 'Segoe UI':
        return (POLICE,) + tuple(v[1:])
    if isinstance(v, str) and v.startswith('Segoe UI'):
        return v.replace('Segoe UI', POLICE, 1) if not v.startswith('{') else v
    return v


_ARDOISE = (58, 62, 68)          # gris ardoise des boutons du jeu
_LISERE = (206, 196, 170)        # liseré beige clair


def _rgb(c):
    try:
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, TypeError, IndexError):
        return _ARDOISE


_images = {}


def image_bouton(w, h, fond, survol=False, actif=True):
    """25/11 (le joueur, capture du bouton « Créer » du jeu) : ardoise en dégradé, coins coupés, fin liseré beige,
    reflet en haut. fond = couleur du bouton dans l'appli : gardée en légère teinte (vert OK, rouge supprimer…).
    -> données PNG (RGBA) pour tk.PhotoImage ; numpy seul (pas de PIL), gardées en cache."""
    cle = (w, h, fond, survol, actif)
    if cle in _images:
        return _images[cle]
    import numpy as np, struct, zlib
    t = _rgb(couleur(fond))
    sat = (max(t) - min(t)) / 255                            # bouton coloré (or = choisi, vert, rouge) : plus teinté
    m = 0.4 if sat < 0.2 else 0.62
    base = np.array([a * (1 - m) + b * m for a, b in zip(_ARDOISE, t)])
    if survol:
        base = base + (255 - base) * 0.14
    if not actif:
        base = base * 0.7
    haut, bas = np.minimum(255, base * 1.28 + 6), base * 0.72
    k = 3                                                    # sur-échantillonnage (bords lissés)
    ys, xs = np.mgrid[0:h * k, 0:w * k]
    X, Y = (xs + 0.5) / k, (ys + 0.5) / k                    # coordonnées en pixels
    c = 4.0                                                  # coin coupé
    dx, dy = np.minimum(X, w - X), np.minimum(Y, h - Y)      # distance aux bords
    dedans = (dx + dy >= c)
    bord_d = np.minimum(np.minimum(dx, dy), (dx + dy - c) / 1.4142)
    lis = dedans & (bord_d < (1.4 if survol else 1.0))
    cov = dedans.reshape(h, k, w, k).mean(axis=(1, 3))
    cl = lis.reshape(h, k, w, k).mean(axis=(1, 3))
    f = (np.arange(h) / max(1, h - 1))[:, None, None]
    rgb = haut + (bas - haut) * f                            # dégradé vertical
    rgb = np.broadcast_to(rgb, (h, w, 3)).copy()
    reflet = np.zeros((h, w))
    if h > 6:
        reflet[2, 6:w - 6] = 0.16
    rgb = rgb + (255 - rgb) * reflet[..., None]
    lc = np.array(_LISERE if actif else [v * 0.6 for v in _LISERE])
    al = cl * (0.92 if survol else 0.75)
    rgb = rgb * (1 - al[..., None]) + lc * al[..., None]
    rgba = np.dstack([np.clip(rgb, 0, 255), cov * 255]).astype(np.uint8)
    raw = b''.join(bytes(1) + rgba[y].tobytes() for y in range(h))
    bloc = lambda n, d: struct.pack('>I', len(d)) + n + d + struct.pack('>I', zlib.crc32(n + d) & 0xffffffff)
    png = (bytes([0x89]) + b'PNG' + bytes([13, 10, 26, 10]) + bloc(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
           + bloc(b'IDAT', zlib.compress(raw, 6)) + bloc(b'IEND', b''))
    _images[cle] = png
    return png


def _png(rgba):
    import struct, zlib
    h, w = rgba.shape[:2]
    raw = b''.join(bytes(1) + rgba[y].tobytes() for y in range(h))
    bloc = lambda n, d: struct.pack('>I', len(d)) + n + d + struct.pack('>I', zlib.crc32(n + d) & 0xffffffff)
    return (bytes([0x89]) + b'PNG' + bytes([13, 10, 26, 10]) + bloc(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + bloc(b'IDAT', zlib.compress(raw, 6)) + bloc(b'IEND', b''))


OR = (222, 180, 92)                  # or des coches


def image_case(taille=18, coche=False, radio=False, survol=False):
    """25/11 : case à cocher (carré aux coins coupés) ou bouton radio (losange) au dessin des boutons du jeu :
    ardoise sombre, liseré beige ; cochée = carré / losange d'or au centre. -> PNG"""
    cle = ('case', taille, coche, radio, survol)
    if cle in _images:
        return _images[cle]
    import numpy as np
    k, t = 4, taille
    ys, xs = np.mgrid[0:t * k, 0:t * k]
    X, Y = (xs + 0.5) / k - t / 2, (ys + 0.5) / k - t / 2      # centré
    if radio:
        d = np.abs(X) + np.abs(Y)                               # losange : distance « diamant »
        R = t / 2 - 0.5
        dedans, lis, coeur = d <= R, (d <= R) & (d > R - 1.3), d <= R * 0.45
    else:
        R, c = t / 2 - 1, 3.0
        m = np.maximum(np.abs(X), np.abs(Y))
        dedans = (m <= R) & (np.abs(X) + np.abs(Y) <= 2 * R - c)
        bord = np.minimum(R - m, (2 * R - c - np.abs(X) - np.abs(Y)) / 1.4142)
        lis = dedans & (bord < 1.2)
        coeur = (np.maximum(np.abs(X), np.abs(Y)) <= R * 0.48) & (np.abs(X) + np.abs(Y) <= R * 0.8)
    moy = lambda a: a.reshape(t, k, t, k).mean(axis=(1, 3))
    cov, cl, cc = moy(dedans), moy(lis), moy(coeur & coche)
    f = (np.arange(t) / (t - 1))[:, None, None]
    base = np.array(_ARDOISE) * (1.15 if survol else 0.85)
    rgb = np.broadcast_to(base * 1.2 + (base * 0.6 - base * 1.2) * f, (t, t, 3)).copy()
    lc = np.array(_LISERE) * (1.0 if survol or coche else 0.85)
    rgb = rgb * (1 - cl[..., None] * 0.85) + lc * cl[..., None] * 0.85
    rgb = rgb * (1 - cc[..., None]) + np.array(OR) * cc[..., None]
    rgba = np.dstack([np.clip(rgb, 0, 255), cov * 255]).astype(np.uint8)
    _images[cle] = _png(rgba)
    return _images[cle]


def image_badge(w, h):
    """pastille façon touche du jeu (« ESPACE ») : fond sombre, coins arrondis, liseré beige clair -> PNG"""
    cle = ('badge', w, h)
    if cle in _images:
        return _images[cle]
    import numpy as np
    k, r = 3, 3.0
    ys, xs = np.mgrid[0:h * k, 0:w * k]
    X, Y = (xs + 0.5) / k, (ys + 0.5) / k
    qx, qy = np.maximum(np.abs(X - w / 2) - (w / 2 - r), 0), np.maximum(np.abs(Y - h / 2) - (h / 2 - r), 0)
    d = np.hypot(qx, qy) - r + 0.5 * 0                          # < 0 dedans
    moy = lambda a: a.reshape(h, k, w, k).mean(axis=(1, 3))
    cov, cl = moy(d <= -0.5), moy((d <= -0.5) & (d > -1.6))
    rgb = np.broadcast_to(np.array([34.0, 33, 31]), (h, w, 3)).copy()
    rgb = rgb * (1 - cl[..., None]) + np.array([228.0, 220, 200]) * cl[..., None]
    rgba = np.dstack([np.clip(rgb, 0, 255), cov * 235]).astype(np.uint8)
    _images[cle] = _png(rgba)
    return _images[cle]


_photos = {}


def photo(widget, cle, donnees):
    """PhotoImage gardée (une par interpréteur Tk et par image)"""
    c = (str(widget.tk), cle)
    if c not in _photos:
        _photos[c] = tk.PhotoImage(master=widget, data=donnees, format='png')
    return _photos[c]


def case_tk(widget, coche, radio=False, survol=False, taille=18):
    return photo(widget, ('case', taille, coche, radio, survol), image_case(taille, coche, radio, survol))


def badge_tk(widget, w, h):
    return photo(widget, ('badge', w, h), image_badge(w, h))


class _CaseJeu:
    """tk.Checkbutton / tk.Radiobutton dessinés comme le jeu : l'indicateur Windows est remplacé par nos images
    (indicatoron=0 + image / selectimage) ; le fond reste celui de la case (selectcolor = bg)."""
    RADIO = False

    def _init_jeu(self, base, master, cnf, kw):
        kw = {**(cnf or {}), **kw}
        self._jeu = not kw.get('image')
        if not self._jeu:
            base.__init__(self, master, **kw)
            return
        for k_ in ('indicatoron', 'selectcolor', 'relief', 'offrelief', 'overrelief', 'bd', 'borderwidth', 'compound'):
            kw.pop(k_, None)
        bg = kw.get('bg', kw.get('background'))
        if bg is None:
            try:
                bg = master.cget('bg')
            except Exception:
                bg = '#1b1e24'
        base.__init__(self, master, **kw)
        self._base = base
        base.configure(self, indicatoron=0, compound='left', relief='flat', offrelief='flat', overrelief='flat', bd=0,
                       selectcolor=couleur(bg), image=case_tk(self, False, self.RADIO),
                       selectimage=case_tk(self, True, self.RADIO))
        try:
            if int(str(base.cget(self, 'padx'))) < 4:
                base.configure(self, padx=4)
        except (ValueError, tk.TclError):
            pass

    def configure(self, cnf=None, **kw):
        if not getattr(self, '_jeu', False):
            return self._base_cls.configure(self, cnf, **kw)
        kw = {**(cnf or {}), **kw}
        if not kw:
            return self._base_cls.configure(self)
        for k_ in ('indicatoron', 'relief', 'offrelief', 'overrelief', 'compound'):
            kw.pop(k_, None)
        bg = kw.get('bg', kw.get('background'))
        if bg is not None:
            kw['selectcolor'] = bg
        else:
            kw.pop('selectcolor', None)
        return self._base_cls.configure(self, **kw) if kw else None

    config = configure


class CaseJeu(_CaseJeu, tk.Checkbutton):
    _base_cls = tk.Checkbutton

    def __init__(self, master=None, cnf=None, **kw):
        self._init_jeu(self._base_cls, master, cnf, kw)


class RadioJeu(_CaseJeu, tk.Radiobutton):
    RADIO = True
    _base_cls = tk.Radiobutton

    def __init__(self, master=None, cnf=None, **kw):
        self._init_jeu(self._base_cls, master, cnf, kw)


class BoutonJeu(tk.Button):
    """tk.Button au dessin du jeu (image générée, texte par-dessus). Les changements de couleur faits par le code
    (bg=…, survol, états) redessinent l'image : rien à changer ailleurs."""

    def __init__(self, master=None, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        self._jeu = not kw.get('image') and not kw.get('bitmap')
        if not self._jeu:
            super().__init__(master, **kw)
            return
        self._fond = kw.pop('bg', kw.pop('background', '#3a3f45'))
        kw.pop('activebackground', None)
        self._px, self._py = int(kw.pop('padx', 12)), int(kw.pop('pady', 5))
        self._larg = kw.pop('width', None)
        self._survol = False
        try:
            pf = master.cget('bg')
        except Exception:
            pf = '#1b1e24'
        kw.setdefault('fg', '#efe8d8')
        kw.setdefault('activeforeground', kw.get('fg'))
        for k in ('bd', 'borderwidth', 'relief', 'highlightthickness', 'compound', 'overrelief'):
            kw.pop(k, None)
        super().__init__(master, **kw, compound='center', bd=0, relief='flat', highlightthickness=0,
                         padx=0, pady=0, bg=pf, activebackground=pf)
        self.bind('<Enter>', lambda e: self._etat_survol(True), add='+')
        self.bind('<Leave>', lambda e: self._etat_survol(False), add='+')
        self._dessiner()

    _icone = None

    def icone(self, img):
        """22/12 : petite image dans le bouton, à gauche du texte (le texte commence par des espaces pour sa place).
        L'option image= est prise par le dessin du bouton : l'icône est recopiée dessus."""
        self._icone = img
        self._dessiner()

    def _etat_survol(self, oui):
        if self._survol != oui:
            self._survol = oui
            self._dessiner()

    def _dessiner(self):
        import tkinter.font as tkfont
        try:
            f = tkfont.Font(root=self, font=super().cget('font'))
        except Exception:
            f = tkfont.nametofont('TkDefaultFont')
        lignes = str(super().cget('text')).split('\n')
        tw = max(f.measure(x) for x in lignes) if lignes else 0
        if self._larg:
            tw = max(tw, int(self._larg) * f.measure('0'))
        w = max(26, tw + 2 * self._px + 4)
        h = f.metrics('linespace') * len(lignes) + 2 * self._py + 2
        actif = str(super().cget('state')) != 'disabled'
        self._img = tk.PhotoImage(master=self, data=image_bouton(w, h, self._fond, self._survol and actif, actif),
                                  format='png')
        if self._icone is not None:
            self._img.tk.call(self._img.name, 'copy', self._icone.name, '-to', max(0, (w - tw) // 2),
                              max(0, (h - self._icone.height()) // 2), '-compositingrule', 'overlay')
        super().configure(image=self._img, width=w, height=h)

    def configure(self, cnf=None, **kw):
        if not getattr(self, '_jeu', False):
            return super().configure(cnf, **kw)
        kw = {**(cnf or {}), **kw}
        if not kw:
            return super().configure()
        refaire = False
        for k in ('bg', 'background'):
            if k in kw:
                self._fond, refaire = kw.pop(k), True
        kw.pop('activebackground', None)
        for k, a in (('padx', '_px'), ('pady', '_py')):
            if k in kw:
                setattr(self, a, int(kw.pop(k)))
                refaire = True
        if 'width' in kw:
            self._larg, refaire = kw.pop('width'), True
        if any(k in kw for k in ('text', 'font', 'state')):
            refaire = True
        r = super().configure(**kw) if kw else None
        if refaire:
            self._dessiner()
        return r

    config = configure

    def cget(self, key):
        if getattr(self, '_jeu', False) and key in ('bg', 'background', 'activebackground'):
            return self._fond
        return super().cget(key)

    __getitem__ = cget


def activer(root=None):
    """à appeler AVANT de créer les fenêtres (un seul thème par lancement de l'appli)"""
    if _actif['v']:
        return
    _actif['v'] = True
    tk.Button = BoutonJeu                        # 25/11 : boutons dessinés comme ceux du jeu (toutes les fenêtres)
    tk.Checkbutton, tk.Radiobutton = CaseJeu, RadioJeu      # 25/11 : cases à cocher / radios aussi
    origine = tk.Misc._options

    def _options(self, cnf, kw=None):
        if kw:
            cnf = tk._cnfmerge((cnf, kw))
        else:
            cnf = tk._cnfmerge(cnf)
        neuf = {}
        for k, v in cnf.items():
            if k == 'font':
                v = _police(v)
            elif isinstance(v, str):
                v = couleur(v)
            neuf[k] = v
        return origine(self, neuf)
    tk.Misc._options = _options
    if root is not None:
        styler_ttk(root)


def styler_ttk(root):
    """listes déroulantes (roue crantée…) : mêmes teintes"""
    try:
        from tkinter import ttk
        st = ttk.Style(root)
        fond, champ, texte, or_ = couleur('#1b1e24'), couleur('#2e3440'), couleur('#e6e3dc'), couleur('#3d6f91')
        st.configure('TCombobox', fieldbackground=champ, background=champ, foreground=texte, arrowcolor=texte)
        st.map('TCombobox', fieldbackground=[('readonly', champ)], foreground=[('readonly', texte)],
               selectbackground=[('readonly', or_)], selectforeground=[('readonly', texte)])
        root.option_add('*TCombobox*Listbox.background', champ)
        root.option_add('*TCombobox*Listbox.foreground', texte)
        root.option_add('*TCombobox*Listbox.selectBackground', or_)
        root.configure(bg=fond)
    except Exception:
        pass


def actif():
    return _actif['v']
