"""30/11 : les « Objets suivis » (page Objets suivis de la fenêtre des coffres) en PETITE LISTE
SUPERPOSÉE AU JEU, sur le modèle de la liste de fabrication en jeu (tools/fabrication_en_jeu.py) :

- sans bord, semi-transparente, toujours devant ; ne prend JAMAIS le focus clavier (WS_EX_NOACTIVATE) : le jeu garde
  la main ; seule la barre du haut se glisse à la souris (position retenue dans <dossier>/suivis_en_jeu.json) ;
  − / + (ou Ctrl + molette) = taille de l'affichage, retenue aussi ;
- visible seulement quand le jeu est devant (aide_touches.VisibleEnJeu) ; cachée ≠ fermée ;
- UNE seule fenêtre, même entre l'appli normale et le menu en jeu (n° du processus dans le fichier : l'autre se ferme) ;
- contenu INDÉPENDANT DE LA SOURCE : fournir() -> [{'nom': nom français, 'qte': int, 'seuil': int (0 = aucun),
  'ecart': int (0 = aucun)}] dans l'ordre d'affichage ; appelé toutes les 2 s dans un fil (Tk jamais bloqué) ;
  actualiser() le rappelle tout de suite. Une ligne : icône d'origine du jeu, nom (traduit par langue.py au niveau
  de Tk), quantité (orange sous le seuil, rouge à zéro, si seuil) ; écart récent (+12 vert / −5 rouge) montré
  ECART_DUREE secondes.

API : ouvrir(root, fournir, dossier, log, pid_jeu) / fermer() / ouverte() / basculer(...) / actualiser() ;
raccourci(ej) pour la touche « Objets suivis » de en_jeu.py.
"""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from ctypes import wintypes
from fractions import Fraction

BG, EDGE, INK, MUTED, ACCENT = '#1b1e24', '#343b47', '#e6e3dc', '#9aa1ad', '#3d6f91'
VERT, ORANGE, ROUGE = '#7fc08a', '#e0a050', '#e06a5a'
FONT = 'Segoe UI'
FICHIER = 'suivis_en_jeu.json'             # {'x', 'y', 'echelle', 'pid'}
ALPHA = 0.88
ECH_MIN, ECH_MAX, ECH_PAS = 0.7, 2.2, 0.15
PERIODE = 500                              # ms : surveillance (fenêtre rouverte ailleurs, résultat du fil)
DONNEES_TOUS = 4                           # fournir() toutes les 4 périodes = 2 s
ECART_DUREE = 30                           # s : « +12 » montré un court moment après son apparition
ICONE = 20                                 # px à l'échelle 1
u32 = ctypes.windll.user32
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = -20, 0x80, 0x08000000, 0x8
_etat = {'fen': None, 'fournir': None}     # une seule fenêtre par processus ; dernier fournisseur connu


def invisible():
    return bool(os.environ.get('COMPAGNON_INVISIBLE'))


# ------------------------------------------------------------------ fichier retenu
def _dossier(dossier):
    if dossier:
        return dossier
    import menu_jeu
    return os.path.join(menu_jeu.RACINE, 'compagnon')


def lire_reglage(dossier=None):
    try:
        d = json.load(open(os.path.join(_dossier(dossier), FICHIER), encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_reglage(dossier=None, **kv):
    f = os.path.join(_dossier(dossier), FICHIER)
    d = lire_reglage(dossier)
    d.update(kv)
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(f + '.tmp', f)
    except OSError:
        pass


def _vivant(pid):
    try:
        import menu_jeu
        return bool(pid) and menu_jeu.jeu_vivant(int(pid))
    except Exception:
        return False


def normaliser(lignes):
    """lignes du fournisseur -> [(nom, qte, seuil, ecart)] (entrées invalides ignorées)"""
    out = []
    for ln in lignes or ():
        try:
            nom = str(ln['nom'])
            out.append((nom, int(ln.get('qte') or 0), max(0, int(ln.get('seuil') or 0)), int(ln.get('ecart') or 0)))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def couleur(qte, seuil):
    """seuil atteint (ou aucun seuil) : normal ; sous le seuil : orange ; zéro : rouge (seulement avec un seuil)"""
    if seuil > 0 and qte <= 0:
        return ROUGE
    if seuil > 0 and qte < seuil:
        return ORANGE
    return INK


def _nombre(n):
    return f'{n:,}'.replace(',', ' ')


# ------------------------------------------------------------------ fenêtre superposée
class Superpose:
    def __init__(self, root, fournir, dossier=None, log=print, pid_jeu=None):
        self.root, self.fournir, self.dossier, self.log = root, fournir, _dossier(dossier), log
        self.pid_jeu = pid_jeu
        self.vivant, self.avant, self._d, self.n = True, None, None, 0
        self.lignes, self.vu, self.etat, self.images = [], None, [], {}
        self.ecarts = {}                       # nom -> (écart, apparu à)
        self._resultat, self._en_cours = None, False
        r0 = lire_reglage(self.dossier)
        try:
            self.echelle = min(ECH_MAX, max(ECH_MIN, float(r0.get('echelle') or 1.0)))
        except (TypeError, ValueError):
            self.echelle = 1.0
        w = self.win = tk.Toplevel(root)
        w._superpose = True                    # en_jeu.dialogue_ouvert : n'empêche pas le menu de se cacher
        w._flottante = True                    # aide_touches.etat_premier_plan : à moi, pas « une autre application »
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', ALPHA)
        w.configure(bg=EDGE)
        cadre = tk.Frame(w, bg=BG)
        cadre.pack(fill='both', expand=True, padx=1, pady=1)
        tete = self.tete = tk.Frame(cadre, bg=ACCENT, cursor='fleur')
        tete.pack(fill='x')
        self.titre = tk.Label(tete, text='Objets suivis', font=(FONT, 9, 'bold'), fg=INK, bg=ACCENT, anchor='w',
                              cursor='fleur', padx=6, pady=2)
        self.titre.pack(side='left', fill='x', expand=True)
        self.b_tete = {}
        for cle_, txt_, cmd_ in (('fermer', '✕', self.fermer), ('plus', '+', lambda: self.zoomer(1)),
                                 ('moins', '−', lambda: self.zoomer(-1))):
            b_ = tk.Label(tete, text=txt_, font=(FONT, 10, 'bold'), fg=INK, bg=ACCENT, cursor='hand2', padx=5)
            b_.pack(side='right')
            b_.bind('<ButtonRelease-1>', lambda e, c=cmd_: c())
            self.b_tete[cle_] = b_
        for z in (tete, self.titre):
            z.bind('<ButtonPress-1>', self._prise)
            z.bind('<B1-Motion>', self._glisse)
            z.bind('<ButtonRelease-1>', self._lache)
        self.corps = tk.Frame(cadre, bg=BG)
        self.corps.pack(fill='both', expand=True, padx=(6, 6), pady=(4, 4))
        w.bind('<Control-MouseWheel>', lambda e: (self.zoomer(1 if e.delta > 0 else -1), 'break')[1])
        self._placer()
        ecrire_reglage(self.dossier, pid=os.getpid())
        self.actualiser()
        if invisible():
            w.withdraw()
        else:
            w.update_idletasks()
            self._sans_focus()
        import aide_touches
        self.visibilite = aide_touches.VisibleEnJeu(w, root, self._pid_jeu, log, menu=True)   # aussi pendant F10
        w.after(PERIODE, self.surveiller)

    def _pid_jeu(self):
        ej = getattr(self.root, '_en_jeu', None)
        return getattr(ej, 'pid', None) or self.pid_jeu

    # -------------------------------------------------- Windows : jamais de focus, pas de barre des tâches
    def _hwnd(self):
        return u32.GetAncestor(wintypes.HWND(self.win.winfo_id()), 2) or self.win.winfo_id()   # GA_ROOT

    def _sans_focus(self):
        try:
            h = self._hwnd()
            u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_TOOLWINDOW
                               | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        except Exception as e:
            self.log(f'objets suivis en jeu : style ({e!r})')

    # -------------------------------------------------- position (barre du haut)
    def _placer(self):
        r = lire_reglage(self.dossier)
        if isinstance(r.get('x'), int) and isinstance(r.get('y'), int):
            x, y = r['x'], r['y']
        else:                                  # 1re fois : à droite de la fenêtre du jeu (ou de l'écran), plus bas
            rect = None                        # que la liste de fabrication (pas l'une sur l'autre)
            try:
                import menu_jeu
                rect = menu_jeu.fenetre_jeu(self.pid_jeu)[1] if self.pid_jeu else None
            except Exception:
                rect = None
            x, y = ((rect[2] - 300, rect[1] + 460) if rect else (self.win.winfo_screenwidth() - 320, 480))
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)                 # bureau virtuel
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        if vw and vh:
            x, y = max(vx, min(x, vx + vw - 120)), max(vy, min(y, vy + vh - 40))
        self.win.geometry(f'+{x}+{y}')

    def _noter_avant(self):
        """fenêtre au 1er plan qui n'est pas moi (le jeu, en général) : rendue après un glisser"""
        try:
            fg = u32.GetForegroundWindow()
            if fg and u32.GetAncestor(fg, 2) != self._hwnd():
                self.avant = fg
        except Exception:
            pass

    def _rendre_jeu(self):
        try:
            moi = self._hwnd()
            fg = u32.GetForegroundWindow()
            if fg and u32.GetAncestor(fg, 2) == moi and self.avant and u32.IsWindow(self.avant):
                u32.SetForegroundWindow(self.avant)
        except Exception:
            pass

    def _prise(self, e):
        self._noter_avant()
        self._d = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _glisse(self, e):
        if self._d:
            self.win.geometry(f'+{e.x_root - self._d[0]}+{e.y_root - self._d[1]}')

    def _lache(self, _e=None):
        if self._d:
            self._d = None
            ecrire_reglage(self.dossier, x=self.win.winfo_x(), y=self.win.winfo_y())
            self._rendre_jeu()

    def zoomer(self, sens):
        """− / + : taille de tout l'affichage (texte et icônes), retenue"""
        e = round(min(ECH_MAX, max(ECH_MIN, self.echelle + sens * ECH_PAS)), 2)
        if e != self.echelle:
            self.echelle = e
            ecrire_reglage(self.dossier, echelle=e)
            self.dessiner()
        self._rendre_jeu()

    # -------------------------------------------------- données
    def _fil(self):
        """fournir() hors du fil de Tk ; le résultat est repris par surveiller()"""
        def tache():
            try:
                r = ('ok', self.fournir())
            except Exception as e:             # source indisponible un moment : on garde l'affichage
                r = ('erreur', e)
            self._resultat, self._en_cours = r, False
        self._en_cours = True
        threading.Thread(target=tache, daemon=True).start()

    def _prendre(self, r):
        sorte, v = r
        if sorte == 'erreur':
            self.log(f'objets suivis en jeu : fournisseur ({v!r})')
            return False
        self.lignes = normaliser(v)
        return self._redessiner_si_change()

    def actualiser(self):
        """rappelle fournir() tout de suite (dans le fil de Tk) et redessine si quelque chose a changé"""
        if not self.vivant:
            return False
        try:
            r = ('ok', self.fournir())
        except Exception as e:
            r = ('erreur', e)
        return self._prendre(r)

    def _ecarts_visibles(self, maintenant=None):
        """{nom: écart} à montrer : un écart reste ECART_DUREE s après son apparition (nouvel écart = nouveau
        délai) ; écart 0 = oublié"""
        t = time.time() if maintenant is None else maintenant
        out = {}
        for nom, _q, _s, ec in self.lignes:
            if not ec:
                self.ecarts.pop(nom, None)
                continue
            v = self.ecarts.get(nom)
            if v is None or v[0] != ec:
                v = self.ecarts[nom] = (ec, t)
            if t - v[1] < ECART_DUREE:
                out[nom] = ec
        return out

    def _redessiner_si_change(self):
        vu = (tuple((n, q, s) for n, q, s, _e in self.lignes), tuple(sorted(self._ecarts_visibles().items())),
              self.echelle)
        if vu == self.vu:
            return False
        self.dessiner()
        return True

    def surveiller(self):
        if not self.vivant:
            return
        try:
            if lire_reglage(self.dossier).get('pid') != os.getpid():      # rouverte dans l'autre appli
                self.fermer(liberer=False)
                return
            self._noter_avant()
            if self._resultat is not None:
                r, self._resultat = self._resultat, None
                self._prendre(r)
            self.n += 1
            if self.n % DONNEES_TOUS == 0 and not self._en_cours:
                if invisible():                # tests : tout de suite, sans fil
                    self.actualiser()
                else:
                    self._fil()
            elif self.n % DONNEES_TOUS != 0:
                self._redessiner_si_change()   # un écart qui expire
        except Exception as e:
            self.log(f'objets suivis en jeu : {e!r}')
        try:
            self.win.after(PERIODE, self.surveiller)
        except tk.TclError:
            pass

    # -------------------------------------------------- dessin
    def _icone(self, nom, taille):
        cache = self.images.setdefault(taille, {})
        if nom not in cache:
            im = None
            try:
                import icones_objets
                p = icones_objets.chemin_nom(nom)
                if p:
                    im = tk.PhotoImage(file=p)
                    f = Fraction(taille, max(1, im.width(), im.height())).limit_denominator(8)
                    if f.numerator > 1:
                        im = im.zoom(f.numerator)
                    if f.denominator > 1:
                        im = im.subsample(f.denominator)
            except Exception:                  # icône absente ou illisible : pas d'image
                im = None
            cache[nom] = im
        return cache[nom]

    def dessiner(self):
        e = self.echelle
        t_ = lambda n: max(6, round(n * e))
        ecarts = self._ecarts_visibles()
        self.vu = (tuple((n, q, s) for n, q, s, _e in self.lignes), tuple(sorted(ecarts.items())), e)
        self.titre.config(font=(FONT, t_(9), 'bold'))
        for b_ in self.b_tete.values():
            b_.config(font=(FONT, t_(10), 'bold'))
        for c in self.corps.winfo_children():
            c.destroy()
        self.etat = []                         # tests invisibles : (nom, quantité, couleur, écart montré)
        if not self.lignes:
            tk.Label(self.corps, text='Aucun objet suivi', font=(FONT, t_(9)), fg=MUTED, bg=BG,
                     anchor='w').grid(row=0, column=0, sticky='w', pady=2)
        self.corps.grid_columnconfigure(1, weight=1)
        taille = max(10, round(ICONE * e))
        for i, (nom, q, s, _ec) in enumerate(self.lignes):
            im = self._icone(nom, taille)
            if im:
                tk.Label(self.corps, image=im, bg=BG).grid(row=i, column=0, sticky='w', padx=(0, 4), pady=1)
            tk.Label(self.corps, text=nom, font=(FONT, t_(9)), fg=INK, bg=BG, anchor='w').grid(
                row=i, column=1, sticky='w', padx=(0, 8))
            coul = couleur(q, s)
            tk.Label(self.corps, text=_nombre(q), font=(FONT, t_(9), 'bold'), fg=coul, bg=BG, anchor='e').grid(
                row=i, column=2, sticky='e')
            if s:
                tk.Label(self.corps, text=f'/ {_nombre(s)}', font=(FONT, t_(7)), fg=MUTED, bg=BG, anchor='w').grid(
                    row=i, column=3, sticky='w', padx=(3, 0))
            ec = ecarts.get(nom, 0)
            if ec:
                tk.Label(self.corps, text=(f'+{_nombre(ec)}' if ec > 0 else f'−{_nombre(-ec)}'),
                         font=(FONT, t_(8), 'bold'), fg=VERT if ec > 0 else ROUGE, bg=BG, anchor='w').grid(
                    row=i, column=4, sticky='w', padx=(6, 0))
            self.etat.append((nom, q, coul, ec))

    def fermer(self, liberer=True):
        if not self.vivant:
            return
        self.vivant = False
        if getattr(self, 'visibilite', None) is not None:
            self.visibilite.arret = True
        if liberer and lire_reglage(self.dossier).get('pid') == os.getpid():
            ecrire_reglage(self.dossier, pid=0)
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if _etat['fen'] is self:
            _etat['fen'] = None


# ------------------------------------------------------------------ API
def ouverte():
    """la fenêtre de ce processus si elle est ouverte, sinon None"""
    f = _etat['fen']
    return f if f is not None and f.vivant else None


def ouvrir(root, fournir, dossier=None, log=print, pid_jeu=None):
    """ouvre LA fenêtre (ou garde l'ouverte en changeant de fournisseur) ; l'autre appli ferme la sienne"""
    _etat['fournir'] = fournir
    f = ouverte()
    if f is not None:
        f.fournir = fournir
        f.actualiser()
        return f
    _etat['fen'] = Superpose(root, fournir, dossier, log, pid_jeu)
    return _etat['fen']


def fermer():
    f = ouverte()
    if f is not None:
        f.fermer()
        return True
    return False


def actualiser():
    """à appeler quand la source sait que les données ont changé (sinon : relu toutes les 2 s)"""
    f = ouverte()
    return f.actualiser() if f is not None else False


def basculer(root, fournir=None, dossier=None, log=print, pid_jeu=None):
    """ferme la fenêtre (ici ou dans l'autre appli), sinon l'ouvre avec `fournir` (ou le dernier fournisseur donné
    à ouvrir() dans ce processus). -> 'fermee' | 'ouverte' | 'sans_source'"""
    f = ouverte()
    if f is not None:
        f.fermer()
        return 'fermee'
    r = lire_reglage(dossier)
    if r.get('pid') and r['pid'] != os.getpid() and _vivant(r['pid']):
        ecrire_reglage(dossier, pid=0)            # l'autre appli la ferme d'elle-même (relu 2 fois par seconde)
        return 'fermee'
    fournir = fournir or _etat['fournir']
    if fournir is None:
        return 'sans_source'
    ouvrir(root, fournir, dossier, log, pid_jeu)
    return 'ouverte'


def raccourci(ej):
    """touche « Objets suivis » (en_jeu.EnJeu.boucle) : cache / remontre la liste"""
    r = basculer(ej.root, None, getattr(ej.engine, 'work', None), ej.log, ej.pid)
    if r == 'sans_source':
        ej.dire('Aucune liste d\'objets suivis à montrer : ouvre la page « Objets suivis » puis « Afficher en jeu ».',
                5000)
    return r
