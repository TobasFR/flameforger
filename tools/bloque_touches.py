"""24/11 (demande : « Maj ne cancel pas les raccourcis de base, il y a pas un moyen de cancel les raccourcis de base
quand on veut utiliser les touches du mod ? ») : le jeu ne reçoit plus la touche d'un raccourci Flameforger.

Crochet clavier bas niveau (WH_KEYBOARD_LL) dans un fil à part : quand le jeu est au 1er plan et qu'une touche
d'un raccourci est enfoncée AVEC ses modificateurs (Maj / Ctrl / Tab déjà tenus), l'appui et le relâchement de
cette touche sont avalés (le jeu ne les voit pas). Les modificateurs, eux, passent toujours.
Comme GetAsyncKeyState ne voit plus la touche avalée, les lecteurs passent par bas(vk).
Plusieurs processus (appli + fantôme) peuvent avoir leur crochet : chacun passe d'abord l'appui aux crochets
suivants (CallNextHookEx), donc tous le voient, puis l'avale.
Réglage : « bloquer_touches_jeu » dans compagnon/menu_jeu.json (case de la roue ⚙, DÉCOCHÉE par défaut)."""
import ctypes
import threading
import time
from ctypes import wintypes

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
WH_KEYBOARD_LL, HC_ACTION = 13, 0
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
LLKHF_INJECTED = 0x10
LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [('vkCode', wintypes.DWORD), ('scanCode', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
u32.SetWindowsHookExW.restype = wintypes.HHOOK
u32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
u32.CallNextHookEx.restype = LRESULT
u32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
u32.GetForegroundWindow.restype = wintypes.HWND
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
k32.GetModuleHandleW.restype = wintypes.HMODULE

TENUES = {}                 # vk avalé -> heure de l'appui (relâché : retiré)
_actif = None               # le Bloqueur de ce processus (un seul)


def bas(vk):
    """touche enfoncée ? (GetAsyncKeyState, ou avalée par le crochet et pas encore relâchée) ; jamais quand l'overlay
    Steam prend le clavier (07/12 : « Maj + Tab, j'écris à quelqu'un, les raccourcis s'activent dans le jeu »)"""
    if not vk or _overlay():
        return False
    if vk in TENUES:
        if time.time() - TENUES[vk] < 30:              # sécurité : relâchement jamais vu
            return True
        TENUES.pop(vk, None)
    return bool(u32.GetAsyncKeyState(vk) & 0x8000)


def _overlay():
    try:
        import overlay_steam
        return overlay_steam.ouvert()
    except Exception:
        return False


def a_bloquer(vk, raccourcis, mod_bas):
    """vrai si `vk` est la touche d'un raccourci [(vk, [modificateurs])] dont les modificateurs sont tous tenus
    (le plus de modificateurs d'abord : Ctrl+Maj+E l'emporte sur Maj+E) ; fonction pure (tests)"""
    if vk == 0x7A and mod_bas(0x11):      # 22/12 : Ctrl + F11 = menu de Craft Anywhere, jamais avalé
        return False
    for code, mods in sorted(raccourcis, key=lambda r: -len(r[1] or [])):
        if code == vk and all(mod_bas(m) for m in (mods or [])):
            return True
    return False


class Bloqueur:
    """raccourcis() -> [(vk, [mods])] à avaler maintenant ([] = rien) ; pid() -> n° du processus du jeu"""

    def __init__(self, raccourcis, pid):
        self.raccourcis, self.pid = raccourcis, pid
        self.hook, self.fil_id, self.erreur = None, None, None
        self._proc = HOOKPROC(self._crochet)                   # gardé en vie (sinon plantage)
        self._pret = threading.Event()
        threading.Thread(target=self._fil, daemon=True, name='bloque_touches').start()
        self._pret.wait(2)

    def _jeu_devant(self):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(p))
        pid = self.pid()
        return bool(pid) and p.value == pid

    def _crochet(self, code, wparam, lparam):
        suite = u32.CallNextHookEx(self.hook, code, wparam, lparam)    # les autres crochets d'abord (fantôme…)
        try:
            if code != HC_ACTION:
                return suite
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = k.vkCode
            if wparam in (WM_KEYUP, WM_SYSKEYUP):
                if TENUES.pop(vk, None) is not None:
                    return 1                                   # relâchement d'une touche avalée : avalé aussi
                return suite
            if wparam not in (WM_KEYDOWN, WM_SYSKEYDOWN) or k.flags & LLKHF_INJECTED:
                return suite
            if vk in TENUES:                                   # répétition automatique
                return 1
            if self._jeu_devant() and not _overlay() and a_bloquer(vk, self.raccourcis() or [],
                                                lambda m: bool(u32.GetAsyncKeyState(m) & 0x8000)):
                TENUES[vk] = time.time()
                return 1
        except Exception as e:                                 # jamais d'exception dans un crochet
            self.erreur = repr(e)
        return suite

    def _fil(self):
        self.fil_id = k32.GetCurrentThreadId()
        self.hook = u32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, k32.GetModuleHandleW(None), 0)
        if not self.hook:
            self.erreur = f'crochet refusé ({ctypes.GetLastError()})'
        self._pret.set()
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:     # boucle de messages exigée par le crochet
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        if self.hook:
            u32.UnhookWindowsHookEx(self.hook)
            self.hook = None

    def arreter(self):
        if self.fil_id:
            u32.PostThreadMessageW(self.fil_id, 0x12, 0, 0)    # WM_QUIT
        TENUES.clear()


def demarrer(raccourcis, pid):
    """un seul Bloqueur par processus ; renvoie celui déjà en place s'il existe"""
    global _actif
    if _actif is None:
        _actif = Bloqueur(raccourcis, pid)
    return _actif
