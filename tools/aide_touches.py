"""25/11 (demande : « aide-mémoire des touches en jeu, très discret, il doit s'actualiser en fonction des raccourcis »)
+ (« la liste en jeu reste quand je vais sur une autre page, ça doit disparaître quand je suis pas en jeu »).

1) VisibleEnJeu : une fenêtre superposée (liste de fabrication, aide-mémoire) n'est visible QUE quand le jeu est au
   1er plan (ou une de nos fenêtres flottantes : la liste en « souris libre », la bulle…). Autre application, bureau,
   menu F10 ouvert : cachée (ShowWindow SW_HIDE, comme withdraw), puis remontrée telle quelle SANS prendre le focus
   (SW_SHOWNOACTIVATE) quand le jeu revient. Vérifié 4 fois par seconde (2 lectures Windows, n° de processus du jeu
   mis en cache). Cachée ≠ fermée : ✕ / raccourci ferment, ceci ne fait que cacher.
2) Aide : petite fenêtre « touche : action » (sans bord, semi-transparente, toujours devant, WS_EX_NOACTIVATE, jamais
   de focus) d'après les raccourcis ACTUELS (en_jeu.touches(), relus quand compagnon/menu_jeu.json change ou après
   « Enregistrer » : EnJeu.recharger -> actualiser_ouverte). Position retenue (<dossier>/aide_touches.json),
   déplaçable par sa barre. UNE seule fenêtre entre l'appli normale et le menu en jeu (n° du processus dans le
   fichier : l'autre ferme la sienne).
"""
import ctypes
import json
import os
import time
import tkinter as tk
from ctypes import wintypes

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
u32.GetForegroundWindow.restype = wintypes.HWND
u32.GetAncestor.restype = wintypes.HWND
u32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = -20, 0x80, 0x08000000, 0x8
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
HWND_TOPMOST = wintypes.HWND(-1)
EXE_JEU = 'enshrouded.exe'
PERIODE = 250                        # ms entre deux vérifications du 1er plan
CACHER_APRES = 2                     # vérifications « autre » d'affilée avant de cacher (pas de clignotement)

BG, EDGE, INK, TOUCHE, MUTED = '#14171c', '#2a2f38', '#c9c4ba', '#d9a85a', '#7d8590'
FONT = 'Segoe UI'
ALPHA = 0.78
FICHIER = 'aide_touches.json'        # {'x', 'y', 'pid'}
_etat = {'fen': None}
_exe = {}                            # n° de processus -> c'est le jeu ? (cache)


def invisible():
    return bool(os.environ.get('COMPAGNON_INVISIBLE'))


# ------------------------------------------------------------------ 1er plan
def est_jeu(pid):
    """vrai si le processus `pid` est enshrouded.exe (nom lu une fois par n° de processus)"""
    if not pid:
        return False
    if pid not in _exe:
        nom = ''
        h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                n = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    nom = os.path.basename(buf.value).lower()
            finally:
                k32.CloseHandle(h)
        if len(_exe) > 200:
            _exe.clear()
        _exe[pid] = nom == EXE_JEU
    return _exe[pid]


def hwnd_racine(win):
    try:
        return u32.GetAncestor(wintypes.HWND(win.winfo_id()), 2) or win.winfo_id()      # GA_ROOT
    except Exception:
        return None


def flottantes(root):
    """fenêtres racines (hwnd) de nos fenêtres flottantes (_flottante = True : bulle, liste, aide-mémoire)"""
    out = set()
    try:
        for w in root.winfo_children():
            if getattr(w, '_flottante', False):
                h = hwnd_racine(w)
                if h:
                    out.add(h)
    except Exception:
        pass
    return out


def pid_menu():
    """n° du processus du menu en jeu (en_jeu.PID_MENU), 0 si aucun"""
    try:
        f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon', 'en_jeu_pid.txt')
        return int(open(f).read().strip() or 0)
    except (OSError, ValueError):
        return 0


def etat_premier_plan(root=None, pid_jeu=None, menu=False):
    """'jeu' (le jeu est devant), 'garder' (rien de sûr : pas de fenêtre active, une de nos fenêtres flottantes)
    ou 'autre' (autre application, bureau, menu F10 / fenêtre de l'appli) ; menu=True (30/11) : 'menu' quand le
    menu en jeu (F10) est devant"""
    fg = u32.GetForegroundWindow()
    if not fg:
        return 'garder'
    p = wintypes.DWORD()
    u32.GetWindowThreadProcessId(fg, ctypes.byref(p))
    if (pid_jeu and p.value == pid_jeu) or est_jeu(p.value):
        return 'jeu'
    if p.value == os.getpid() and root is not None and u32.GetAncestor(fg, 2) in flottantes(root):
        return 'garder'
    if menu and p.value and p.value == pid_menu():
        return 'menu'
    return 'autre'


def decider(etat, cachee, autres):
    """-> (cachee, autres) ; fonction pure (tests) : 'jeu' remontre tout de suite, 'autre' cache après
    CACHER_APRES vérifications d'affilée, 'garder' ne change rien"""
    if etat == 'jeu':
        return False, 0
    if etat == 'autre':
        autres += 1
        return (True if autres >= CACHER_APRES else cachee), autres
    return cachee, 0


def montrer_sans_focus(win):
    """remontre une fenêtre cachée par cacher_fenetre, sans jamais prendre le focus, toujours devant"""
    if invisible():
        return
    h = hwnd_racine(win)
    if h:
        u32.ShowWindow(h, SW_SHOWNOACTIVATE)
        u32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def cacher_fenetre(win):
    if invisible():
        return
    h = hwnd_racine(win)
    if h:
        u32.ShowWindow(h, SW_HIDE)


class VisibleEnJeu:
    """garde `win` visible seulement quand le jeu est devant ; arrêt tout seul quand win est détruite.
    actif() faux = ne touche à rien (ex. fenêtre déjà fermée)"""

    def __init__(self, win, root, pid_jeu=lambda: None, log=print, menu=False):
        """menu=True (30/11 : liste des objets suivis) : visible AUSSI pendant le menu en jeu (F10), et
        remise au-dessus du menu"""
        self.win, self.root, self.pid_jeu, self.log, self.menu = win, root, pid_jeu, log, menu
        self.cachee, self.autres, self.arret = False, 0, False
        self.verifier()

    def verifier(self):
        if self.arret:
            return
        try:
            if not self.win.winfo_exists():
                return
            try:
                pid = self.pid_jeu()
            except Exception:
                pid = None
            etat = etat_premier_plan(self.root, pid, self.menu)
            if etat == 'menu':
                etat = 'jeu'
                if not self.cachee:
                    montrer_sans_focus(self.win)          # au-dessus du menu (lui aussi toujours devant)
            self.appliquer(etat)
        except tk.TclError:
            return
        except Exception as e:
            self.log(f'superposée : 1er plan ({e!r})')
        try:
            self.win.after(PERIODE, self.verifier)
        except tk.TclError:
            pass

    def appliquer(self, etat):
        avant = self.cachee
        self.cachee, self.autres = decider(etat, self.cachee, self.autres)
        if self.cachee and not avant:
            cacher_fenetre(self.win)
        elif avant and not self.cachee:
            montrer_sans_focus(self.win)


# ------------------------------------------------------------------ aide-mémoire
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
        json.dump(d, open(f + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False)
        os.replace(f + '.tmp', f)
    except OSError:
        pass


# 22/12 : noms enregistrés -> noms imprimés sur le clavier de chaque langue (autres langues : anglais)
_CLAVIER = ('INSER', 'ORIGINE', 'SUPPR', 'FIN')
_NOMS_CLAVIER = {'fr': ('Inser', 'Début', 'Suppr', 'Fin'), 'de': ('Einfg', 'Pos1', 'Entf', 'Ende'),
                 'es': ('Insert', 'Inicio', 'Supr', 'Fin'), 'it': ('Ins', 'Home', 'Canc', 'Fine')}


def touche_affichee(base):
    """touche enregistrée -> nom à afficher ; les autres touches sont rendues telles quelles"""
    if base not in _CLAVIER:
        return base
    import langue
    return _NOMS_CLAVIER.get(langue.langue() or 'fr', ('Insert', 'Home', 'Delete', 'End'))[_CLAVIER.index(base)]


def nom_touche(nom):
    """« CTRL+MAJ+E » -> « Ctrl + Maj + E », « F10 » -> « F10 »"""
    import en_jeu
    mod, base = en_jeu.separer(nom)
    base = touche_affichee(base)
    base = base.capitalize() if len(base) > 2 and base.isalpha() else base     # PAUSE -> Pause
    return base if mod == 'Aucun' else f'{mod} + {base}'


def lignes(t):
    """[(touche lisible, action courte)] dans l'ordre de la fenêtre des raccourcis"""
    import en_jeu
    return [(nom_touche(t[k]), lab) for k, lab in en_jeu.ROLES if t.get(k) and (k not in getattr(en_jeu, 'ROLES_OPTION', en_jeu.ROLES_VUE) or en_jeu.role_utile(k))]


def _vivant(pid):
    try:
        import menu_jeu
        return bool(pid) and menu_jeu.jeu_vivant(int(pid))
    except Exception:
        return False


class Aide:
    def __init__(self, root, dossier=None, log=print, pid_jeu=None):
        self.root, self.dossier, self.log, self.pid_jeu = root, _dossier(dossier), log, pid_jeu
        self.vu, self.sig, self.vivant, self.avant, self._d, self.n = None, None, True, None, None, 0
        w = self.win = tk.Toplevel(root)
        w._superpose = True                     # en_jeu.dialogue_ouvert : pas un dialogue
        w._flottante = True                     # etat_premier_plan : à moi, pas « une autre application »
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        w.attributes('-alpha', ALPHA)
        w.configure(bg=EDGE)
        cadre = tk.Frame(w, bg=BG)
        cadre.pack(fill='both', expand=True, padx=1, pady=1)
        tete = tk.Frame(cadre, bg=BG, cursor='fleur')
        tete.pack(fill='x')
        titre = tk.Label(tete, text='⠿ Touches', font=(FONT, 7), fg=MUTED, bg=BG, anchor='w', cursor='fleur',
                         padx=4, pady=0)
        titre.pack(side='left', fill='x', expand=True)
        x_ = tk.Label(tete, text='✕', font=(FONT, 7), fg=MUTED, bg=BG, cursor='hand2', padx=4)
        x_.pack(side='right')
        x_.bind('<ButtonRelease-1>', lambda e: self.fermer())
        for z in (tete, titre):
            z.bind('<ButtonPress-1>', self._prise)
            z.bind('<B1-Motion>', self._glisse)
            z.bind('<ButtonRelease-1>', self._lache)
        self.corps = tk.Frame(cadre, bg=BG)
        self.corps.pack(fill='both', expand=True, padx=(6, 6), pady=(0, 4))
        self.actualiser(force=True)
        self._placer()
        ecrire_reglage(self.dossier, pid=os.getpid())
        if invisible():
            w.withdraw()
        else:
            w.update_idletasks()
            self._sans_focus()
        self.visibilite = VisibleEnJeu(w, root, lambda: self.pid_jeu, log)
        w.after(PERIODE, self.surveiller)

    # -------------------------------------------------- Windows : jamais de focus
    def _sans_focus(self):
        try:
            h = hwnd_racine(self.win)
            u32.SetWindowLongW(h, GWL_EXSTYLE, u32.GetWindowLongW(h, GWL_EXSTYLE) | WS_EX_TOOLWINDOW
                               | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        except Exception as e:
            self.log(f'aide-mémoire : style ({e!r})')

    # -------------------------------------------------- position
    def _placer(self):
        r = lire_reglage(self.dossier)
        if isinstance(r.get('x'), int) and isinstance(r.get('y'), int):
            x, y = r['x'], r['y']
        else:                                   # 1re fois : à gauche, au tiers de la fenêtre du jeu (ou de l'écran)
            rect = None
            try:
                import menu_jeu
                rect = menu_jeu.fenetre_jeu(self.pid_jeu)[1] if self.pid_jeu else None
            except Exception:
                rect = None
            x, y = (rect[0] + 16, rect[1] + (rect[3] - rect[1]) // 3) if rect else (16, 300)
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        if vw and vh:
            x, y = max(vx, min(x, vx + vw - 80)), max(vy, min(y, vy + vh - 30))
        self.win.geometry(f'+{x}+{y}')

    def _prise(self, e):
        try:
            fg = u32.GetForegroundWindow()
            if fg and u32.GetAncestor(fg, 2) != hwnd_racine(self.win):
                self.avant = fg
        except Exception:
            pass
        self._d = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _glisse(self, e):
        if self._d:
            self.win.geometry(f'+{e.x_root - self._d[0]}+{e.y_root - self._d[1]}')

    def _lache(self, _e=None):
        if self._d:
            self._d = None
            ecrire_reglage(self.dossier, x=self.win.winfo_x(), y=self.win.winfo_y())
            try:                                # au cas où la fenêtre aurait pris le 1er plan : rendu au jeu
                fg = u32.GetForegroundWindow()
                if fg and u32.GetAncestor(fg, 2) == hwnd_racine(self.win) and self.avant and u32.IsWindow(self.avant):
                    u32.SetForegroundWindow(self.avant)
            except Exception:
                pass

    # -------------------------------------------------- contenu
    def _sig_reglages(self):
        try:
            import menu_jeu
            s = os.stat(menu_jeu.REGLAGES)
            return (s.st_mtime_ns, s.st_size)
        except Exception:
            return None

    def actualiser(self, force=False, t=None):
        """relit les raccourcis (fichier changé, ou force) et redessine s'ils ont changé"""
        sig = self._sig_reglages()
        if not force and t is None and sig == self.sig:
            return False
        self.sig = sig
        if t is None:
            import en_jeu
            t = en_jeu.touches()
        if t == self.vu and not force:
            return False
        self.vu = dict(t)
        self.etat = lignes(t)                   # tests invisibles
        for c in self.corps.winfo_children():
            c.destroy()
        for i, (tch, lab) in enumerate(self.etat):
            tk.Label(self.corps, text=tch, font=(FONT, 8, 'bold'), fg=TOUCHE, bg=BG, anchor='e').grid(
                row=i, column=0, sticky='e', padx=(0, 6))
            tk.Label(self.corps, text=lab, font=(FONT, 8), fg=INK, bg=BG, anchor='w').grid(row=i, column=1,
                                                                                         sticky='w')
        return True

    def surveiller(self):
        if not self.vivant:
            return
        try:
            if lire_reglage(self.dossier).get('pid') != os.getpid():      # rouverte dans l'autre appli
                self.fermer(liberer=False)
                return
            self.n += 1
            if self.n % 4 == 0:                 # raccourcis relus au plus une fois par seconde (fichier changé)
                self.actualiser()
        except Exception as e:
            self.log(f'aide-mémoire : {e!r}')
        self.win.after(PERIODE, self.surveiller)

    def fermer(self, liberer=True):
        if not self.vivant:
            return
        self.vivant = False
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


def actualiser_ouverte(t=None):
    """après « Enregistrer » dans la fenêtre des raccourcis (EnJeu.recharger)"""
    f = ouverte()
    if f is not None:
        f.actualiser(force=True, t=t)


def basculer(root, dossier=None, log=print, pid_jeu=None):
    """raccourci « Aide-mémoire des touches » : ferme (ici ou dans l'autre appli), sinon ouvre.
    -> 'fermee' | 'ouverte'"""
    f = ouverte()
    if f is not None:
        f.fermer()
        return 'fermee'
    r = lire_reglage(dossier)
    if r.get('pid') and r['pid'] != os.getpid() and _vivant(r['pid']):
        ecrire_reglage(dossier, pid=0)          # l'autre appli la ferme d'elle-même (relu 4 fois par seconde)
        return 'fermee'
    _etat['fen'] = Aide(root, dossier, log, pid_jeu)
    return 'ouverte'
