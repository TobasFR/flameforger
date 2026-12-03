"""Vue 3D INTÉGRÉE (21/11) : la page three.js de la vue reliée (tools/vue_lien.py, carte graphique) affichée
DANS la fenêtre du compagnon. Edge (installé avec Windows) est lancé en mode application (sans barre d'adresse),
avec son propre profil (compagnon/vue3d/edge_profil) pour être un processus à part, puis sa fenêtre est accrochée
dans un cadre Tk (SetParent, fonctions Windows via ctypes, rien à installer). Priorité basse héritée (l'appli
est BELOW_NORMAL). Fermeture : tout l'arbre de processus Edge lancé est arrêté."""
import ctypes
import os
import subprocess
from ctypes import wintypes

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32

GWL_STYLE = -16
WS_CHILD, WS_POPUP, WS_CAPTION, WS_THICKFRAME = 0x40000000, 0x80000000, 0x00C00000, 0x00040000
WS_SYSMENU, WS_MINMAXBOX, WS_VISIBLE, WS_CLIPSIBLINGS = 0x00080000, 0x00030000, 0x10000000, 0x04000000
GWL_EXSTYLE = -20
WS_EX_APPWINDOW = 0x00040000
SWP_FRAMECHANGED, SWP_NOZORDER, SWP_SHOWWINDOW = 0x0020, 0x0004, 0x0040
BELOW_NORMAL, NO_WINDOW = 0x4000, 0x08000000

u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
u32.SetParent.restype = wintypes.HWND
u32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
u32.GetParent.restype = wintypes.HWND
u32.GetParent.argtypes = [wintypes.HWND]
u32.IsWindow.argtypes = [wintypes.HWND]
u32.IsWindowVisible.argtypes = [wintypes.HWND]
u32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL]
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_uint]
u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u32.EnumWindows.argtypes = [ENUMPROC, wintypes.LPARAM]
u32.EnumChildWindows.argtypes = [wintypes.HWND, ENUMPROC, wintypes.LPARAM]
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
u32.SetFocus.argtypes = [wintypes.HWND]
u32.SetFocus.restype = wintypes.HWND
u32.GetFocus.restype = wintypes.HWND
u32.WindowFromPoint.argtypes = [wintypes.POINT]
u32.WindowFromPoint.restype = wintypes.HWND
u32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
u32.GetAncestor.restype = wintypes.HWND
GA_ROOT = 2


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]


k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]


def trouver_edge():
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        if base:
            p = os.path.join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe')
            if os.path.isfile(p):
                return p
    return None


def descendants(pid):
    """pid et tous ses processus descendants"""
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    enfants = {}
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            enfants.setdefault(e.th32ParentProcessID, []).append(e.th32ProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    vus, pile = set(), [pid]
    while pile:
        p = pile.pop()
        if p not in vus:
            vus.add(p)
            pile += [c for c in enfants.get(p, []) if c != p]
    return vus


def fenetres_de(pids):
    """fenêtres principales (Chrome_WidgetWin_1, visibles, sans parent) appartenant à ces processus"""
    trouvees = []

    def cb(h, _l):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u32.IsWindowVisible(h) and not u32.GetParent(h):
            nom = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(h, nom, 64)
            if nom.value == 'Chrome_WidgetWin_1':
                trouvees.append(h)
        return True
    u32.EnumWindows(ENUMPROC(cb), 0)
    return trouvees


class VueIntegree:
    """cadre Tk `cadre` (vide) qui reçoit la fenêtre Edge de la page `url`"""

    def __init__(self, cadre, dossier, log=print):
        self.cadre, self.log = cadre, log
        self.profil = os.path.abspath(os.path.join(dossier, 'vue3d', 'edge_profil'))
        self.proc = None
        self.hwnd = None
        self._essais = 0
        cadre.bind('<Configure>', lambda _e: self.ajuster(), add='+')

    def active(self):
        return bool(self.hwnd and u32.IsWindow(self.hwnd))

    def demarrer(self, url, fini=None):
        """lance Edge (une seule fois) et accroche sa fenêtre ; fini(ok, message) quand c'est fait ou raté"""
        if self.active() or (self.proc and self.proc.poll() is None):
            if fini:
                fini(self.active(), '')
            return
        exe = trouver_edge()
        if not exe:
            if fini:
                fini(False, 'Microsoft Edge introuvable')
            return
        os.makedirs(self.profil, exist_ok=True)
        self._arreter_ancien()
        self.proc = subprocess.Popen(
            [exe, f'--app={url}', f'--user-data-dir={self.profil}', '--no-first-run', '--no-default-browser-check',
            # 03/12 : plus de bulle « Traduire la page » d'Edge (page déjà traduite par l'appli)
             '--no-error-dialogs', '--disable-sync', '--disable-extensions', '--disable-background-networking',
             '--disable-features=msEdgeSidebarV2,msHubApps,EdgeCollections,msImplicitSignin,msUndersideButton,Translate,TranslateUI',
             '--window-position=-32000,-32000', '--window-size=800,500'],
            creationflags=BELOW_NORMAL | NO_WINDOW, close_fds=True)
        try:
            with open(self._fichier_pid(), 'w') as fh:
                fh.write(str(self.proc.pid))
        except OSError:
            pass
        self._essais = 0
        self._chercher(fini)

    def _chercher(self, fini):
        if self.proc.poll() is not None:
            if fini:
                fini(False, 'Edge s\'est fermé au démarrage')
            return
        h = fenetres_de(descendants(self.proc.pid))
        if h:
            self._accrocher(h[0])
            if fini:
                fini(True, '')
            return
        self._essais += 1
        if self._essais > 100:                       # 15 s
            if fini:
                fini(False, 'fenêtre Edge introuvable')
            return
        self.cadre.after(150, lambda: self._chercher(fini))

    def _accrocher(self, h):
        self.hwnd = h
        st = u32.GetWindowLongPtrW(h, GWL_STYLE)
        st = (st & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINMAXBOX)) | WS_CHILD | WS_VISIBLE \
            | WS_CLIPSIBLINGS
        u32.SetWindowLongPtrW(h, GWL_STYLE, st)
        ex = u32.GetWindowLongPtrW(h, GWL_EXSTYLE)
        u32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex & ~WS_EX_APPWINDOW)
        u32.SetParent(h, self.cadre.winfo_id())
        self.ajuster()

    def ajuster(self):
        if self.active():
            w, hh = max(self.cadre.winfo_width(), 50), max(self.cadre.winfo_height(), 50)
            u32.SetWindowPos(self.hwnd, None, 0, 0, w, hh, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)

    def surveiller_clic(self):
        """à appeler souvent (fil Tk) : un clic dans la vue lui donne le clavier (ZQSD), même si Windows le garde à
        l'appli Tk (fenêtre d'un autre processus accrochée)"""
        if not self.active() or not u32.IsWindowVisible(self.hwnd):
            return
        clic = any(u32.GetAsyncKeyState(vk) & 0x8001 for vk in (1, 2, 4))   # gauche, droit, milieu
        pt, r = wintypes.POINT(), wintypes.RECT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.GetWindowRect(self.hwnd, ctypes.byref(r))
        dedans = r.left <= pt.x < r.right and r.top <= pt.y < r.bottom
        # 25/11 (demande : « quand je clique dans Matériaux, ça fait bugger la page ») : la fenêtre Matériaux est
        # posée PAR-DESSUS la fenêtre principale, qui a aussi sa vue 3D -> un clic dans Matériaux était pris par
        # les DEUX vues (rectangles qui se chevauchent) : clavier volé, liste déroulante refermée, fenêtre
        # principale remise devant… Désormais seul le clic qui tombe VRAIMENT sur la fenêtre de cette vue compte
        # (fenêtre sous la souris = la nôtre ; pas une autre fenêtre de l'appli, pas le jeu, pas une liste ouverte).
        ht = u32.GetAncestor(self.cadre.winfo_id(), GA_ROOT) or self.cadre.winfo_id()
        sous = u32.WindowFromPoint(pt)
        a_nous = bool(sous) and u32.GetAncestor(sous, GA_ROOT) == ht
        if not clic:
            # 21/11 (demande : « quand je scrolle ça zoome ») : la souris sort de la vue -> clavier et molette
            # rendus à l'appli (la fenêtre défile) ; un nouveau clic dans la vue lui redonne ZQSD
            if not dedans and getattr(self, '_a_clavier', False):
                if a_nous or u32.GetForegroundWindow() == ht:
                    self._a_clavier = False
                    self.rendre_clavier()
            return
        if not a_nous:
            return
        if dedans:
            self.donner_clavier()
            self._a_clavier = True
        elif getattr(self, '_a_clavier', False):
            # 21/11 : clic AILLEURS dans l'appli -> clavier et molette rendus à Tk (la fenêtre défile)
            self._a_clavier = False
            self.rendre_clavier()

    def rendre_clavier(self):
        """le clavier (et donc la molette) revient à la fenêtre Tk"""
        cible = self._rendu() or self.hwnd
        tid_e = u32.GetWindowThreadProcessId(cible, None)
        tid_m = k32.GetCurrentThreadId()
        attache = u32.AttachThreadInput(tid_m, tid_e, True)
        try:
            u32.SetFocus(self.cadre.winfo_toplevel().winfo_id())
        finally:
            if attache:
                u32.AttachThreadInput(tid_m, tid_e, False)
        try:
            self.cadre.winfo_toplevel().focus_force()
        except Exception:
            pass

    def donner_clavier(self):
        cible = self._rendu() or self.hwnd
        if u32.GetFocus() == cible:
            return
        tid_e = u32.GetWindowThreadProcessId(cible, None)
        tid_m = k32.GetCurrentThreadId()
        if u32.AttachThreadInput(tid_m, tid_e, True):
            try:
                u32.SetFocus(cible)
            finally:
                u32.AttachThreadInput(tid_m, tid_e, False)

    def _rendu(self):
        """fenêtre de rendu de la page (Chrome_RenderWidgetHostHWND), celle qui reçoit les touches"""
        trouvee = []

        def cb(h, _l):
            nom = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(h, nom, 64)
            if nom.value == 'Chrome_RenderWidgetHostHWND' and u32.IsWindowVisible(h):
                trouvee.append(h)
                return False
            return True
        u32.EnumChildWindows(self.hwnd, ENUMPROC(cb), 0)
        return trouvee[0] if trouvee else None

    def _fichier_pid(self):
        return os.path.join(self.profil, 'compagnon_pid.txt')

    def _arreter_ancien(self):
        """Edge resté ouvert après un arrêt brutal de l'appli (même profil) : sinon le nouveau lancement
        rejoindrait l'ancien processus et sa fenêtre serait introuvable"""
        try:
            pid = int(open(self._fichier_pid()).read().strip())
        except (OSError, ValueError):
            return
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        exe = ''
        try:
            e = PROCESSENTRY32W()
            e.dwSize = ctypes.sizeof(e)
            ok = k32.Process32FirstW(snap, ctypes.byref(e))
            while ok:
                if e.th32ProcessID == pid:
                    exe = e.szExeFile.lower()
                ok = k32.Process32NextW(snap, ctypes.byref(e))
        finally:
            k32.CloseHandle(snap)
        if exe == 'msedge.exe':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(pid)], capture_output=True, creationflags=NO_WINDOW,
                           timeout=5)

    def arreter(self):
        """ferme Edge et tous ses processus"""
        p, self.proc, self.hwnd = self.proc, None, None
        if p and p.poll() is None:
            try:
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True,
                               creationflags=NO_WINDOW, timeout=5)
            except Exception:
                p.kill()
