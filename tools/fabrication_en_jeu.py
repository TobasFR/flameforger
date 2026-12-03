"""« 📌 Afficher en jeu » (26/11) : la Liste de fabrication en PETITE FENÊTRE SUPERPOSÉE au jeu.

- sans bord, semi-transparente, toujours devant ; ne prend JAMAIS le focus clavier (WS_EX_NOACTIVATE) : le jeu garde
  la main ; seule la poignée du haut se glisse à la souris (position retenue dans <travail>/fabrication_en_jeu.json) ;
- contenu = ressources.fabrications(plan, stock de la base choisie) : chaque ligne = quantité qui reste à fabriquer ;
  une ligne complète (stock suffisant) ou cochée « fait » dans la Liste de fabrication disparaît ; liste vide ->
  « Tout est prêt ✔ » ;
- stock relu quand la SAUVEGARDE du jeu change (seule source fiable : le mod n'a pas de lecture des coffres en direct,
  FFINFO n'est qu'un relevé de diagnostic) ; base et case « Comparer » = celles retenues par la fenêtre Ressources
  (<travail>/ressources_choix.json, voir lire_choix) ;
- UNE seule fenêtre, même entre l'appli normale et le menu en jeu (n° du processus dans le fichier : l'autre se ferme).
"""
import ctypes
import json
import os
import threading
import time
import tkinter as tk
from ctypes import wintypes

import ressources

BG, EDGE, INK, MUTED, ACCENT, OK, MANQUE = '#1b1e24', '#343b47', '#e6e3dc', '#9aa1ad', '#3d6f91', '#7fc08a', '#e0a050'
FONT = 'Segoe UI'
FICHIER = 'fabrication_en_jeu.json'        # {'x', 'y', 'plan', 'pid'}
CHOIX = 'ressources_choix.json'            # {monde: {'comparer': bool, 'zone': None | '__hors__' | 'base06', 'base'}}
MAX_LIGNES = 14
MAX_TRANSFO = 10                               # vue « Objets transformés » : 2 lignes chacun
ALPHA = 0.88
ECH_MIN, ECH_MAX, ECH_PAS = 0.7, 2.2, 0.15     # 25/11 : taille de l'affichage (− / +)
ICONES_PAR_LIGNE = 6                           # mode « icônes seules »
TRANSFO_PAR_LIGNE = 2                          # icônes seules, vue « Objets transformés » (objet + ses ingrédients)
# 25/11 (demande : « afficher le récap des matières premières OU le récap des objets transformés ») : bouton ⇄
VUES = {'transformes': ('🔨', 'Objets transformés', 'quantité qui reste à fabriquer, composition dessous'),
        'premieres': ('🪵', 'Matières premières', 'à réunir, déjà déduit ce qui est en coffre')}
u32 = ctypes.windll.user32
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = -20, 0x80, 0x08000000, 0x8
_etat = {'fen': None}                      # une seule fenêtre par processus


# ------------------------------------------------------------------ fichiers retenus
def _lire(chemin):
    try:
        d = json.load(open(chemin, encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire(chemin, d):
    try:
        os.makedirs(os.path.dirname(chemin) or '.', exist_ok=True)
        json.dump(d, open(chemin + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        os.replace(chemin + '.tmp', chemin)
    except OSError:
        pass


def _dossier(dossier):
    if dossier:
        return dossier
    import menu_jeu
    return os.path.join(menu_jeu.RACINE, 'compagnon')


def lire_choix(dossier, monde):
    """base de comparaison RETENUE (26/11 : « ça doit rester sur la base sélectionnée ») : jamais remplacée
    automatiquement ; -> {'comparer': bool, 'zone': …, 'base': nom affiché}"""
    d = _lire(os.path.join(_dossier(dossier), CHOIX)).get(monde or '', {})
    return {'comparer': bool(d.get('comparer', False)), 'zone': d.get('zone'), 'base': d.get('base', '')}


def ecrire_choix(dossier, monde, **kv):
    f = os.path.join(_dossier(dossier), CHOIX)
    d = _lire(f)
    c = d.get(monde or '', {})
    c.update(kv)
    d[monde or ''] = c
    _ecrire(f, d)


def lire_reglage(dossier):
    return _lire(os.path.join(_dossier(dossier), FICHIER))


def ecrire_reglage(dossier, **kv):
    f = os.path.join(_dossier(dossier), FICHIER)
    d = _lire(f)
    d.update(kv)
    _ecrire(f, d)


def compte_de(stock, zone):
    """Counter des coffres de la base `zone` (None = toutes, '__hors__' = hors base)"""
    if zone is None:
        tot = ressources.collections.Counter()
        for c in stock.values():
            tot.update(c)
        return tot
    return stock.get(None if zone == '__hors__' else zone, ressources.collections.Counter())


def faits(chemin_plan):
    try:
        return json.load(open(os.path.splitext(chemin_plan)[0] + '_fabrication.json', encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def lignes_restantes(pl, chemin_plan, compte):
    """lignes de la Liste de fabrication encore à faire : complètes (stock) ou cochées « fait » -> retirées"""
    f = faits(chemin_plan)
    return [ln for ln in ressources.fabrications(pl, compte) if not f.get(f'{ln["nom"]}|{ln["k"]}')]


def _vivant(pid):
    try:
        import menu_jeu
        return bool(pid) and menu_jeu.jeu_vivant(int(pid))
    except Exception:
        return False


# ------------------------------------------------------------------ fenêtre superposée
class Superpose:
    def __init__(self, root, chemin_plan, chemin_monde, dossier, log=print, pid_jeu=None):
        self.root, self.dossier, self.log, self.pid_jeu = root, _dossier(dossier), log, pid_jeu
        self.chemin_monde = chemin_monde
        self.monde = os.path.splitext(os.path.basename(chemin_monde))[0] if chemin_monde else ''
        self.stock, self.sig_monde, self.sig_autres, self.lecture = None, None, None, None
        self.images, self.vu_a, self.etat, self.avant, self.souris_libre = {}, '', [], None, False
        self.plan(chemin_plan)
        w = self.win = tk.Toplevel(root)
        w._superpose = True                    # en_jeu.dialogue_ouvert : n'empêche pas le menu de se cacher
        w._flottante = True                    # aide_touches.etat_premier_plan : moi devant (souris libre) = garder
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', ALPHA)
        w.configure(bg=EDGE)
        cadre = tk.Frame(w, bg=BG)
        cadre.pack(fill='both', expand=True, padx=1, pady=1)
        tete = tk.Frame(cadre, bg=ACCENT, cursor='fleur')
        tete.pack(fill='x')
        self.titre = tk.Label(tete, text='', font=(FONT, 9, 'bold'), fg=INK, bg=ACCENT, anchor='w', cursor='fleur',
                              padx=6, pady=2)
        self.titre.pack(side='left', fill='x', expand=True)
        x_ = tk.Label(tete, text='✕', font=(FONT, 10, 'bold'), fg=INK, bg=ACCENT, cursor='hand2', padx=7)
        x_.pack(side='right')
        x_.bind('<ButtonRelease-1>', lambda e: self.fermer())
        # 25/11 (demande : « agrandir ou rétrécir l'affichage » + « afficher que les icônes, taille réduite ») :
        # ▦ = icônes seules, − / + = taille ; gardés dans fabrication_en_jeu.json
        r0 = lire_reglage(self.dossier)
        self.echelle = min(ECH_MAX, max(ECH_MIN, float(r0.get('echelle') or 1.0)))
        self.icones_seules = bool(r0.get('icones_seules', False))
        self.vue = r0.get('vue') if r0.get('vue') in VUES else 'transformes'
        self.b_tete = {}
        # 25/11 (demande : « au lieu du − et + je ne peux pas prendre le bord ? ») : − / + retirés, la taille se
        # change en tirant le coin bas-droit ◢ (poignée posée après le pied, voir plus bas)
        for cle_, txt_, cmd_ in (('ico', '▦', self.basculer_icones), ('vue', '⇄', self.basculer_vue)):
            b_ = tk.Label(tete, text=txt_, font=(FONT, 10, 'bold'), fg=INK, bg=ACCENT, cursor='hand2', padx=5)
            b_.pack(side='right')
            b_.bind('<ButtonRelease-1>', lambda e, c=cmd_: c())
            self.b_tete[cle_] = b_
        for z in (tete, self.titre):
            z.bind('<ButtonPress-1>', self._prise)
            z.bind('<B1-Motion>', self._glisse)
            z.bind('<ButtonRelease-1>', self._lache)
        # 25/11 (demande : « barre de défilement si je vois pas tout » + « largeur et hauteur pas connectées ») :
        # corps = cadre qui défile (Canvas) + barre fine dessinée à droite ; la fenêtre a sa propre taille
        # (taille_liste / taille_icones dans fabrication_en_jeu.json, None = s'ajuste au contenu)
        self.cadre_corps = tk.Frame(cadre, bg=BG)
        self.cadre_corps.pack(fill='both', expand=True, padx=(6, 4), pady=(4, 2))
        self.barre = tk.Canvas(self.cadre_corps, bg=BG, width=8, highlightthickness=0, bd=0, cursor='hand2')
        self.barre.pack(side='right', fill='y', padx=(4, 0))
        self.zone = tk.Canvas(self.cadre_corps, bg=BG, highlightthickness=0, bd=0, width=10, height=10,
                              yscrollcommand=lambda a, z: self._barre_dessiner())
        self.zone.pack(side='left', fill='both', expand=True)
        self.corps = tk.Frame(self.zone, bg=BG)
        self._id_corps = self.zone.create_window(0, 0, window=self.corps, anchor='nw')
        self.zone.bind('<Configure>', lambda e: self._apres_taille())
        self.barre.bind('<Configure>', lambda e: self._barre_dessiner())
        self.barre.bind('<ButtonPress-1>', self._barre_clic)
        self.barre.bind('<B1-Motion>', self._barre_clic)
        self.barre.bind('<ButtonRelease-1>', lambda e: self._rendre_jeu())
        w.bind('<MouseWheel>', self._molette)                   # molette = défiler ; Ctrl + molette = taille du texte
        w.bind('<Control-MouseWheel>', self._molette_zoom)
        self.pied = tk.Label(cadre, text='', font=(FONT, 7), fg=MUTED, bg=BG, anchor='w', justify='left',
                             wraplength=300, padx=6, pady=3)
        self.pied.pack(fill='x')
        self.taille = self._taille_retenue()
        self._cellules, self._enveloppes, self._t, self._t_job, self._c, self._mp_job = [], [], None, None, None, None
        self._ateliers = []
        # bords droit et bas + coin ◢ : glisser = taille de la fenêtre (largeur et hauteur séparées) ;
        # Ctrl + glisser le coin = taille du texte et des icônes ; double-clic sur le coin = taille automatique
        for mode_, curseur_, place_ in (('x', 'sb_h_double_arrow', dict(relx=1.0, y=0, anchor='ne', relheight=1.0,
                                                                         width=5)),
                                        ('y', 'sb_v_double_arrow', dict(x=0, rely=1.0, anchor='sw', relwidth=1.0,
                                                                         height=5))):
            g_ = tk.Frame(w, bg=EDGE, cursor=curseur_)
            g_.place(**place_)
            self._lier_taille(g_, mode_)
        self.coin = tk.Label(w, text='◢', font=(FONT, 9), fg=MUTED, bg=BG, cursor='size_nw_se', padx=1, pady=0)
        self.coin.place(relx=1.0, rely=1.0, anchor='se')
        self._lier_taille(self.coin, 'xy')
        self.coin.bind('<Double-Button-1>', lambda e: self.taille_auto())
        self._placer()
        ecrire_reglage(self.dossier, pid=os.getpid(), plan=chemin_plan)
        self.vivant = True
        self.actualiser(force=True)
        if os.environ.get('COMPAGNON_INVISIBLE'):
            w.withdraw()
        else:
            w.update_idletasks()
            self._sans_focus()
        # 25/11 (demande : « la liste en jeu reste quand je vais sur une autre page, ça doit disparaître quand je suis
        # pas en jeu ») : visible seulement quand le jeu (ou la liste en souris libre) est au 1er plan ; cachée ≠ fermée
        import aide_touches
        self.visibilite = aide_touches.VisibleEnJeu(w, root, self._pid_jeu, log)
        self.win.after(1000, self.surveiller)

    def _pid_jeu(self):
        ej = getattr(self.root, '_en_jeu', None)
        return getattr(ej, 'pid', None) or self.pid_jeu

    def plan(self, chemin_plan):
        import plans
        self.chemin_plan, self.pl = chemin_plan, plans.load(chemin_plan)
        self.sig_autres = None

    # -------------------------------------------------- Windows : jamais de focus, pas de barre des tâches
    def _hwnd(self):
        return u32.GetAncestor(wintypes.HWND(self.win.winfo_id()), 2) or self.win.winfo_id()   # GA_ROOT

    def _sans_focus(self):
        try:
            h = self._hwnd()
            u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_TOOLWINDOW
                               | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        except Exception as e:
            self.log(f'fabrication en jeu : style ({e!r})')

    # -------------------------------------------------- position (poignée)
    def _placer(self):
        r = lire_reglage(self.dossier)
        if isinstance(r.get('x'), int) and isinstance(r.get('y'), int):
            x, y = r['x'], r['y']
        else:                                  # 1re fois : en haut à droite de la fenêtre du jeu (ou de l'écran)
            rect = None
            try:
                import menu_jeu
                rect = menu_jeu.fenetre_jeu(self.pid_jeu)[1] if self.pid_jeu else None
            except Exception:
                rect = None
            x, y = ((rect[2] - 340, rect[1] + 120) if rect else (self.win.winfo_screenwidth() - 360, 140))
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)                 # bureau virtuel
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        if vw and vh:
            x, y = max(vx, min(x, vx + vw - 120)), max(vy, min(y, vy + vh - 40))
        self.win.geometry(f'+{x}+{y}')

    def _prise(self, e):
        self._noter_avant()
        self._d = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _glisse(self, e):
        d = getattr(self, '_d', None)
        if d:
            self.win.geometry(f'+{e.x_root - d[0]}+{e.y_root - d[1]}')

    def _lache(self, _e=None):
        if getattr(self, '_d', None):
            self._d = None
            ecrire_reglage(self.dossier, x=self.win.winfo_x(), y=self.win.winfo_y())
            self._rendre_jeu()

    def _rendre_jeu(self):
        """après un glisser : si ma fenêtre a quand même pris le 1er plan (WS_EX_NOACTIVATE l'évite normalement),
        il est rendu à la fenêtre d'avant (le jeu) ; jamais en « souris libre » (on règle peut-être encore)"""
        if self.souris_libre:
            return
        try:
            moi = self._hwnd()
            fg = u32.GetForegroundWindow()
            if fg and u32.GetAncestor(fg, 2) == moi and self.avant and u32.IsWindow(self.avant):
                u32.SetForegroundWindow(self.avant)
        except Exception:
            pass

    def _noter_avant(self):
        """fenêtre au 1er plan qui n'est pas moi (le jeu, en général) : rendue après un glisser"""
        try:
            fg = u32.GetForegroundWindow()
            if fg and u32.GetAncestor(fg, 2) != self._hwnd():
                self.avant = fg
        except Exception:
            pass

    # -------------------------------------------------- 25/11 souris libre (Maj + F2) sans ouvrir le menu F10
    def liberer_souris(self):
        """la liste prend le 1er plan : le jeu lâche la souris (comme à F10) ; liseré orangé pour le montrer"""
        self._noter_avant()
        v = getattr(self, 'visibilite', None)
        if v is not None and v.cachee:             # cachée (jeu pas devant) : remontrée d'abord
            import aide_touches
            v.cachee, v.autres = False, 0
            aide_touches.montrer_sans_focus(self.win)
        try:
            h = self._hwnd()
            u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) & ~WS_EX_NOACTIVATE)
        except Exception:
            pass
        self.souris_libre = True
        self.win.configure(bg=MANQUE)
        if not os.environ.get('COMPAGNON_INVISIBLE'):
            try:
                import menu_jeu
                menu_jeu.prendre_premier_plan(self.win)
                self.log(f'liste en jeu : souris libre, 1er plan pris = {self._au_premier_plan()}')
            except Exception as e:
                self.log(f'fabrication en jeu : souris ({e!r})')

    def fin_souris(self, rendre=True):
        """retour normal (ne prend plus jamais le focus) ; rendre : le jeu reprend le 1er plan (et la souris)"""
        self.souris_libre = False
        self.win.configure(bg=EDGE)
        self._sans_focus()
        if rendre and not os.environ.get('COMPAGNON_INVISIBLE'):
            try:
                if self.avant and u32.IsWindow(self.avant):
                    u32.SetForegroundWindow(self.avant)
            except Exception:
                pass

    def _au_premier_plan(self):
        try:
            fg = u32.GetForegroundWindow()
            return bool(fg) and u32.GetAncestor(fg, 2) == self._hwnd()
        except Exception:
            return False

    # -------------------------------------------------- contenu
    def _sig(self, p):
        try:
            s = os.stat(p)
            return (s.st_mtime_ns, s.st_size)
        except OSError:
            return None

    def surveiller(self):
        """toutes les secondes : une autre fenêtre a pris la place ? la sauvegarde, les cases « fait » ou la base
        choisie ont changé ?"""
        if not self.vivant:
            return
        try:
            if lire_reglage(self.dossier).get('pid') != os.getpid():
                self.fermer(liberer=False)
                return
            if self.souris_libre and not self._au_premier_plan() and not os.environ.get('COMPAGNON_INVISIBLE'):
                self.log('liste en jeu : souris libre finie (une autre fenêtre a pris le 1er plan)')
                self.fin_souris(rendre=False)      # clic dans le jeu : il a repris la souris
            self._noter_avant()
            self.actualiser()
        except Exception as e:
            self.log(f'fabrication en jeu : {e!r}')
        self.win.after(1000, self.surveiller)

    def _lire_stock(self, sig):
        """dans un fil (0,3 s sur une grosse sauvegarde) ; résultat repris par actualiser()"""
        def fil():
            try:
                r = ressources.stock_par_zone(self.chemin_monde)
            except Exception:                  # sauvegarde en cours d'écriture : on réessaiera
                r = None
            self.lecture = (sig, r)
        self.lecture = 'en cours'
        if os.environ.get('COMPAGNON_INVISIBLE'):  # tests : tout de suite
            fil()
        else:
            threading.Thread(target=fil, daemon=True).start()

    def actualiser(self, force=False):
        choix = lire_choix(self.dossier, self.monde)
        comparer = bool(choix['comparer'] and self.chemin_monde)
        change = force
        if comparer:
            sig = self._sig(self.chemin_monde)
            if isinstance(self.lecture, tuple):
                s_, r_ = self.lecture
                self.lecture = None
                if r_ is not None:
                    self.stock, self.sig_monde, change = r_, s_, True
                else:
                    self.sig_monde = None         # relire à la prochaine seconde
            if sig and sig != self.sig_monde and self.lecture is None:
                self.sig_monde = sig
                self._lire_stock(sig)
                if isinstance(self.lecture, tuple):  # (tests : lecture faite tout de suite)
                    return self.actualiser(force=True)
        autres = (self._sig(os.path.splitext(self.chemin_plan)[0] + '_fabrication.json'), comparer,
                  choix['zone'], self._sig(os.path.join(self.dossier, CHOIX)))
        if autres != self.sig_autres:
            self.sig_autres, change = autres, True
        if change:
            self.dessiner(choix if comparer else None)

    def zoomer(self, sens):
        """− / + : taille de tout l'affichage (texte et icônes)"""
        e = round(min(ECH_MAX, max(ECH_MIN, self.echelle + sens * ECH_PAS)), 2)
        if e != self.echelle:
            self.echelle = e
            ecrire_reglage(self.dossier, echelle=e)
            self.redessiner()
        self._rendre_jeu()

    def _coin_prise(self, e):
        self._noter_avant()
        self._c = (e.x_root, e.y_root, self.win.winfo_width(), self.win.winfo_height(), self.echelle)
        self._c_job = None

    def _coin_glisse(self, e):
        c = getattr(self, '_c', None)
        if not c:
            return
        x0, y0, w0, h0, e0 = c
        # facteur = le plus grand des agrandissements en largeur et en hauteur (le coin suit la souris)
        f = max((w0 + e.x_root - x0) / max(1, w0), (h0 + e.y_root - y0) / max(1, h0))
        self.echelle_voulue = round(min(ECH_MAX, max(ECH_MIN, e0 * f)), 2)
        if self._c_job is None:                # redessin au plus toutes les 80 ms (fluide, pas saccadé)
            self._c_job = self.win.after(80, self._coin_appliquer)

    def _coin_appliquer(self):
        self._c_job = None
        e = getattr(self, 'echelle_voulue', self.echelle)
        if e != self.echelle:
            self.echelle = e
            self.redessiner()

    def _coin_lache(self, _e=None):
        if getattr(self, '_c', None):
            self._c = None
            if self._c_job is not None:
                self.win.after_cancel(self._c_job)
            self._coin_appliquer()
            ecrire_reglage(self.dossier, echelle=self.echelle)
            self._rendre_jeu()

    # -------------------------------------------------- taille libre de la fenêtre (bords / coin)
    def _cle_taille(self):
        return 'taille_icones' if self.icones_seules else 'taille_liste'

    def _taille_retenue(self):
        t = lire_reglage(self.dossier).get(self._cle_taille())
        if isinstance(t, list) and len(t) == 2 and all(isinstance(v, int) and v > 0 for v in t):
            return tuple(t)
        return None

    def _lier_taille(self, w, mode):
        w.bind('<ButtonPress-1>', lambda e: self._taille_prise(e, mode))
        w.bind('<B1-Motion>', self._taille_glisse)
        w.bind('<ButtonRelease-1>', self._taille_lache)

    def _taille_prise(self, e, mode):
        if mode == 'xy' and e.state & 0x4:     # Ctrl + coin : taille du texte (comme avant)
            self._t = None
            return self._coin_prise(e)
        self._noter_avant()
        self._c = None
        self._t = (mode, e.x_root, e.y_root, self.win.winfo_width(), self.win.winfo_height())

    def _taille_glisse(self, e):
        if self._c:
            return self._coin_glisse(e)
        t = self._t
        if not t:
            return
        mode, x0, y0, w0, h0 = t
        lg = max(110, min(self.win.winfo_screenwidth(), w0 + (e.x_root - x0 if 'x' in mode else 0)))
        ht = max(70, min(self.win.winfo_screenheight(), h0 + (e.y_root - y0 if 'y' in mode else 0)))
        self.taille_voulue = (lg, ht)
        if self._t_job is None:                # au plus toutes les 40 ms
            self._t_job = self.win.after(40, self._taille_appliquer)

    def _taille_appliquer(self):
        self._t_job = None
        t = getattr(self, 'taille_voulue', None)
        if t and t != self.taille:
            self.taille = t
            self._mise_en_page()

    def _taille_lache(self, _e=None):
        if self._c:
            return self._coin_lache(_e)
        if self._t:
            self._t = None
            if self._t_job is not None:
                self.win.after_cancel(self._t_job)
            self._taille_appliquer()
            ecrire_reglage(self.dossier, **{self._cle_taille(): list(self.taille) if self.taille else None})
            self._rendre_jeu()

    def taille_auto(self):
        """double-clic sur ◢ : la fenêtre reprend la taille de son contenu"""
        self.taille = None
        ecrire_reglage(self.dossier, **{self._cle_taille(): None})
        self._mise_en_page()
        self._rendre_jeu()

    # -------------------------------------------------- défilement
    def _barre_dessiner(self):
        b = self.barre
        b.delete('all')
        a, z = self.zone.yview()
        h = b.winfo_height()
        if z - a < 0.999 and h > 4:
            b.create_rectangle(1, round(a * h), 7, max(round(a * h) + 12, round(z * h)), fill=MUTED, outline='')

    def _barre_clic(self, e):
        a, z = self.zone.yview()
        h = max(1, self.barre.winfo_height())
        self.zone.yview_moveto(max(0.0, e.y / h - (z - a) / 2))

    def _molette(self, e):
        a, z = self.zone.yview()
        if z - a < 0.999:
            self.zone.yview_scroll(-1 if e.delta > 0 else 1, 'units')
        return 'break'

    def _molette_zoom(self, e):
        self.zoomer(1 if e.delta > 0 else -1)
        return 'break'

    def _apres_taille(self):
        """la zone a changé de taille (fenêtre tirée) : re-placer icônes et retours à la ligne"""
        if self._mp_job is None:
            self._mp_job = self.win.after(30, self._mise_en_page_zone)

    def basculer_icones(self):
        """▦ : icônes seules (avec la quantité restante dessous) ; chaque mode a sa propre taille de fenêtre"""
        self.icones_seules = not self.icones_seules
        self.taille = self._taille_retenue()
        ecrire_reglage(self.dossier, icones_seules=self.icones_seules)
        self.redessiner()
        self._rendre_jeu()

    def basculer_vue(self, vue=None):
        """⇄ : objets transformés (planches… + composition) <-> matières premières (bois, pierre…), retenu"""
        self.vue = vue if vue in VUES else ('premieres' if self.vue == 'transformes' else 'transformes')
        ecrire_reglage(self.dossier, vue=self.vue)
        self.redessiner()
        self._rendre_jeu()

    def redessiner(self):
        choix = lire_choix(self.dossier, self.monde)
        self.dessiner(choix if (choix['comparer'] and self.chemin_monde) else None)

    def dessiner(self, choix):
        compte = compte_de(self.stock, choix['zone']) if (choix and self.stock is not None) else None
        transfo = self.vue == 'transformes'
        if transfo:
            lignes = lignes_restantes(self.pl, self.chemin_plan, compte)
        else:
            lignes = [{'iid': i, 'nom': n, 'q': q} for i, n, q in ressources.premieres_restantes(self.pl, compte)]
        # 25/11 : triées par quantité décroissante (à égalité : ordre d'origine)
        lignes = sorted(lignes, key=lambda ln: -ln['q'])
        if transfo:
            self.etat = [(ln['nom'], ln['q'], ln['k']) for ln in lignes]      # tests invisibles
            self.etat_mp = None
        else:
            self.etat_mp = [(ln['nom'], ln['q']) for ln in lignes]            # tests invisibles
        sym, titre_vue, aide_vue = VUES[self.vue]
        e = self.echelle
        t_ = lambda n: max(6, round(n * e))                                   # taille de police
        nom = self.pl.get('name', '')
        self.titre.config(text=f'⠿ 🛠 {nom if len(nom) <= 28 else nom[:27] + "…"}' if not self.icones_seules
                          else f'⠿ {sym}', font=(FONT, t_(9), 'bold'))
        for b_ in self.b_tete.values():
            b_.config(font=(FONT, t_(10), 'bold'))
        self.b_tete['ico'].config(text='☰' if self.icones_seules else '▦')
        self.cadre_corps.pack_configure(pady=(4, 12 if self.icones_seules else 2))   # place pour la poignée ◢
        self.coin.config(font=(FONT, t_(9)))
        self.coin.lift()
        for w in self.corps.winfo_children():
            w.destroy()
        self._cellules, self._enveloppes, self._ateliers = [], [], []
        f_ = lambda n: f'{n:,}'.replace(',', ' ')
        if not self.icones_seules:
            tk.Label(self.corps, text=f'{sym} {titre_vue} · {aide_vue}', font=(FONT, t_(7)), fg=MUTED, bg=BG,
                     anchor='w').pack(fill='x', pady=(0, 2))
        if not lignes:
            tk.Label(self.corps, text='✔' if self.icones_seules else
                     ('Tout est prêt ✔' if transfo else 'Toutes les matières premières sont en stock ✔'),
                     font=(FONT, t_(11), 'bold'), fg=OK, bg=BG).pack(anchor='w', pady=4)
        if self.icones_seules and transfo:     # objet (grande icône + qté) = ses ingrédients (petites icônes + qté)
            for ln in lignes:
                c_ = tk.Frame(self.corps, bg=BG)
                self._cellules.append(c_)
                im = self._icone(ln['iid'], ln['nom'], round(32 * e))
                (tk.Label(c_, image=im, text=f_(ln['q']), compound='top', font=(FONT, t_(8), 'bold'), fg=MANQUE,
                          bg=BG, padx=1, pady=1) if im else
                 tk.Label(c_, text=f"{f_(ln['q'])}\n{ln['nom'][:8]}", font=(FONT, t_(7), 'bold'), fg=MANQUE, bg=BG,
                          padx=1, pady=1)).pack(side='left')
                tk.Label(c_, text='=', font=(FONT, t_(8)), fg=MUTED, bg=BG).pack(side='left')
                for iid_, nom_, q_ in ln.get('ingr', ()):
                    im_ = self._icone(iid_, nom_, round(18 * e))
                    (tk.Label(c_, image=im_, text=f_(q_), compound='top', font=(FONT, t_(7)), fg=INK, bg=BG,
                              padx=1) if im_ else
                     tk.Label(c_, text=f'{f_(q_)}\n{nom_[:6]}', font=(FONT, t_(6)), fg=INK, bg=BG,
                              padx=1)).pack(side='left')
        elif self.icones_seules:
            for ln in lignes:
                im = self._icone(ln['iid'], ln['nom'], round(32 * e))
                self._cellules.append(
                    tk.Label(self.corps, image=im, text=f_(ln['q']), compound='top', font=(FONT, t_(8), 'bold'),
                             fg=MANQUE, bg=BG, padx=2, pady=1) if im else
                    tk.Label(self.corps, text=f"{f_(ln['q'])}\n{ln['nom'][:8]}", font=(FONT, t_(7), 'bold'),
                             fg=MANQUE, bg=BG, padx=2, pady=1))
        else:                                  # 25/11 : plus de limite de lignes, la zone défile
            for ln in lignes:
                r = tk.Frame(self.corps, bg=BG)
                r.pack(fill='x', pady=1)
                im = self._icone(ln['iid'], ln['nom'], round(20 * e))
                if im:
                    tk.Label(r, image=im, bg=BG).pack(side='left', padx=(0, 4))
                tk.Label(r, text=f_(ln['q']), font=(FONT, t_(9), 'bold'), fg=MANQUE, bg=BG, width=6,
                         anchor='e').pack(side='left')
                court = ln['nom'] if len(ln['nom']) <= 26 else ln['nom'][:25] + '…'
                nom_l = tk.Label(r, text=' ' + court, font=(FONT, t_(9)), fg=INK, bg=BG, anchor='w')
                nom_l.pack(side='left')
                if not transfo:
                    continue
                at_ = tk.Label(r, text=f'{f_(ln["k"])}× {ln["atelier"]}'[:24], font=(FONT, t_(7)), fg=MUTED, bg=BG,
                               anchor='e')
                at_.pack(side='right', padx=(6, 0))
                self._ateliers.append((r, at_, nom_l))
                ing = ' · '.join(f'{f_(q_)} × {nom_.replace(" (ou équivalent)", "")}' for _i, nom_, q_ in ln.get('ingr', ()))
                if ing:                        # composition (ex. « 2 × Bois »), sous la ligne
                    ret_ = round(30 * e)
                    l_ = tk.Label(self.corps, text='↳ ' + ing, font=(FONT, t_(7)), fg=MUTED, bg=BG, anchor='w',
                                  justify='left', wraplength=round(290 * e))
                    l_.pack(fill='x', padx=(ret_, 0))
                    self._enveloppes.append((l_, ret_))
        self.vu_a = time.strftime('%H:%M')
        if choix and self.stock is not None:
            base = choix.get('base') or 'Toutes les bases'
            pied = f'Coffres : {base} · mis à jour à chaque sauvegarde du jeu (lu à {self.vu_a})'
        elif choix:
            pied = 'Lecture des coffres… (mise à jour à chaque sauvegarde du jeu)'
        else:
            pied = ('Sans les coffres : coche « Comparer avec les coffres » dans 🪵 Ressources pour que la liste '
                    'suive ton stock (mis à jour à chaque sauvegarde du jeu).')
        self.pied.config(text=pied, font=(FONT, max(6, round(7 * self.echelle))),
                         wraplength=round(300 * self.echelle))
        if self.icones_seules:                 # 25/11 : icônes seules -> pas de pied
            self.pied.pack_forget()
        elif not self.pied.winfo_manager():
            self.pied.pack(fill='x')
        self.zone.yview_moveto(0)
        self._mise_en_page()

    # -------------------------------------------------- mise en page (taille de la fenêtre / de la zone)
    def _largeur_utile(self, larg_fen):
        """largeur du contenu pour une fenêtre de cette largeur (bord 2, marges 6 + 4, barre 8 + 4)"""
        return max(40, larg_fen - 24)

    def _placer_contenu(self, utile):
        """icônes : autant de colonnes que la largeur le permet ; textes : retour à la ligne à la largeur"""
        if self._cellules:
            for c_ in self._cellules:
                c_.grid_forget()
            self.corps.update_idletasks()
            pas = max(c_.winfo_reqwidth() for c_ in self._cellules) + (7 if self.vue == 'transformes' else 2)
            if utile is None:
                ncol = TRANSFO_PAR_LIGNE if self.vue == 'transformes' else ICONES_PAR_LIGNE
            else:
                ncol = max(1, utile // pas)
            for i, c_ in enumerate(self._cellules):
                c_.grid(row=i // ncol, column=i % ncol, padx=(1, 6) if self.vue == 'transformes' else 1, pady=1,
                        sticky='w')
        if utile is not None:
            for l_, ret_ in self._enveloppes:
                l_.config(wraplength=max(60, utile - ret_ - 6))
            # fenêtre étroite : l'atelier (« 29× Établi ») est caché plutôt que de couper le nom
            self.corps.update_idletasks()
            for r, at_, nom_l in self._ateliers:
                besoin = sum(c_.winfo_reqwidth() for c_ in r.winfo_children() if c_ is not at_) + 6
                if besoin + at_.winfo_reqwidth() > utile:
                    at_.pack_forget()
                elif not at_.winfo_manager():
                    at_.pack(side='right', padx=(6, 0))

    def _mise_en_page(self):
        """taille de la fenêtre : retenue (bords / coin tirés) ou ajustée au contenu ; barre de défilement si le
        contenu dépasse"""
        self.win.update_idletasks()
        e = self.echelle
        haut_max = round(self.win.winfo_screenheight() * 0.7)
        if self.taille:
            lg, ht = self.taille
            self._placer_contenu(self._largeur_utile(lg))
        else:
            if self.icones_seules:
                self._placer_contenu(None)
                self.corps.update_idletasks()
                lg = self.corps.winfo_reqwidth() + 24
            else:
                lg = round(330 * e)
                self._placer_contenu(self._largeur_utile(lg))
            self.corps.update_idletasks()
            self.zone.config(height=max(10, min(self.corps.winfo_reqheight(), haut_max)))
            self.win.update_idletasks()
            ht = min(self.win.winfo_reqheight(), haut_max + 120)
        self.pied.config(wraplength=max(60, lg - 14))
        self.win.geometry(f'{lg}x{ht}')
        self._mise_en_page_zone()

    def _mise_en_page_zone(self):
        self._mp_job = None
        try:
            self.win.update_idletasks()
        except tk.TclError:
            return
        utile = self.zone.winfo_width()
        if utile > 1:
            if self.taille and (self._cellules or self._enveloppes or self._ateliers):
                vu = getattr(self, '_utile_vu', None)
                if vu != utile:
                    self._utile_vu = utile
                    self._placer_contenu(utile)
                    self.corps.update_idletasks()
            self.zone.itemconfigure(self._id_corps, width=max(utile, 1 if self.icones_seules else utile))
        self.zone.configure(scrollregion=(0, 0, max(1, utile), self.corps.winfo_reqheight()))
        self._barre_dessiner()

    def _icone(self, iid, nom, taille=20):
        """icône à cette taille (un cache par taille : fenetre_ressources._icone range par (iid, nom))"""
        cache = self.images.setdefault(('taille', taille), {})
        if (iid, nom) not in cache:
            try:
                import fenetre_ressources
                fenetre_ressources._icone(cache, iid, nom, taille)
            except Exception:
                cache[(iid, nom)] = None
        return cache.get((iid, nom))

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


def ouverte():
    f = _etat['fen']
    return f if f is not None and f.vivant else None


def ouvrir(root, chemin_plan, chemin_monde, dossier=None, log=print, pid_jeu=None):
    """bouton « 📌 Afficher en jeu » : ouvre (ou garde et met à jour) LA fenêtre, plan `chemin_plan`"""
    f = ouverte()
    if f is not None:
        if os.path.normcase(f.chemin_plan) != os.path.normcase(chemin_plan):
            f.plan(chemin_plan)
            ecrire_reglage(f.dossier, plan=chemin_plan)
        f.actualiser(force=True)
        return f
    _etat['fen'] = Superpose(root, chemin_plan, chemin_monde, dossier, log, pid_jeu)   # l'autre appli se ferme
    return _etat['fen']


def basculer(root, chemin_monde, dossier=None, log=print, pid_jeu=None):
    """raccourci clavier : ferme la fenêtre (ici ou dans l'autre appli), sinon la rouvre avec le dernier plan.
    -> 'fermee' | 'ouverte' | 'sans_plan'"""
    f = ouverte()
    if f is not None:
        f.fermer()
        return 'fermee'
    r = lire_reglage(dossier)
    if r.get('pid') and r['pid'] != os.getpid() and _vivant(r['pid']):
        ecrire_reglage(dossier, pid=0)            # l'autre appli la ferme d'elle-même (relu chaque seconde)
        return 'fermee'
    p = r.get('plan')
    if not p or not os.path.exists(p):
        return 'sans_plan'
    ouvrir(root, p, chemin_monde, dossier, log, pid_jeu)
    return 'ouverte'


def afficher(root, chemin_plan, moteur, log=print):
    """bouton « 📌 Afficher en jeu » de la Liste de fabrication (appli normale ET menu en jeu F10) : ouvre la fenêtre
    superposée ; le menu en jeu se cache pour rendre la main au jeu"""
    ej = getattr(root, '_en_jeu', None)
    f = ouvrir(root, chemin_plan, getattr(moteur, 'path', None), getattr(moteur, 'work', None), log,
               getattr(ej, 'pid', None))
    if ej is not None and not getattr(ej, 'appli', True):
        ej.cacher()
        touche = ej.t.get('touche_fabrication', '')
        ej.dire('Liste de fabrication affichée par-dessus le jeu (glisse la barre du haut pour la déplacer)'
                + (f' — {touche} : la cacher / la remontrer.' if touche else '.'), 5000)
    elif ej is not None:                      # appli normale : la liste n'apparaît qu'avec le jeu devant
        ej.dire('Liste de fabrication prête : elle s\'affiche par-dessus le jeu quand le jeu est devant.', 4000)
    return f


def souris(ej):
    """touche « Souris libre sur la liste » (Maj + F2) : la liste (ouverte au besoin) prend la souris pour être
    déplacée / agrandie sans le menu F10 ; 2e appui (ou clic dans le jeu) = souris rendue au jeu.
    -> 'libre' | 'rendue' | 'sans_plan' | 'ailleurs'"""
    e = ej.engine
    f = ouverte()
    for _ in range(2):                         # 2e tour : elle était dans l'autre appli (qui vient de la lâcher)
        if f is not None:
            break
        r_ = basculer(ej.root, getattr(e, 'path', None), getattr(e, 'work', None), ej.log, ej.pid)
        ej.log(f'souris liste : liste pas dans ce processus -> {r_}')
        if r_ == 'sans_plan':
            ej.dire('Aucune liste de fabrication : ouvre 🪵 Ressources > 🛠 Liste de fabrication > '
                    '« 📌 Afficher en jeu ».', 5000)
            return 'sans_plan'
        f = ouverte()
    if f is None:
        ej.log('souris liste : liste introuvable (restée dans l\'autre appli ?)')
        return 'ailleurs'
    touche = ej.t.get('touche_souris_liste', '')
    if f.souris_libre:
        f.fin_souris()
        ej.dire('Souris rendue au jeu.', 2000)
        ej.log('souris liste : rendue au jeu')
        return 'rendue'
    # 25/11 (demande : « Maj F2 fonctionne pas ») : la bulle D'ABORD (dans le menu en jeu, son affichage rendait le
    # 1er plan au jeu : EnJeu.rendre_focus_au_jeu, corrigé aussi), la souris ENSUITE
    ej.dire('Souris libre : glisse la barre du haut, tire les bords ou le coin ◢ de la liste. '
            + (f'{touche} ou ' if touche else '') + 'clic dans le jeu pour reprendre.', 5000)
    f.liberer_souris()
    ej.log('souris liste : libre')
    return 'libre'


def raccourci(ej):
    """touche « Liste de fabrication en jeu » (en_jeu.EnJeu.boucle) : la cache / la remontre"""
    e = ej.engine
    r = basculer(ej.root, getattr(e, 'path', None), getattr(e, 'work', None), ej.log, ej.pid)
    if r == 'sans_plan':
        ej.dire('Aucune liste de fabrication : ouvre 🪵 Ressources > 🛠 Liste de fabrication > « 📌 Afficher en jeu ».',
                5000)
    return r
