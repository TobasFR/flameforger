"""07/12 (demande : « quand je vais sur Steam, Maj + Tab, que j'écris à quelqu'un, les raccourcis s'activent en
arrière-plan dans le jeu ») : l'overlay Steam prend-il le clavier en ce moment ?

L'overlay est dessiné DANS le jeu : la fenêtre au 1er plan reste celle du jeu, rien ne change côté Windows. On lit
donc (lecture seule) l'état de la DLL de l'overlay chargée dans le jeu, gameoverlayrenderer64.dll, par sa fonction
exportée SteamOverlayIsUsingKeyboard :
    sub rsp, 28h ; lea rcx, [rip + objet] ; call f ; movzx eax, al ; ...
et dans f :  cmp byte [rbx + A], 0 ; je … ; cmp byte [rbx + B], 0 ; jne … ; mov al, 1
-> clavier pris = objet[A] != 0 et objet[B] == 0 (vérifié en jeu : A = 0x50, B = 0x51, 3 ouvertures / fermetures).
L'objet et A / B sont relus dans le code à chaque lancement : une mise à jour de Steam qui déplace les adresses ne
casse rien. Forme du code inconnue (Steam très changé) ou jeu lancé sans Steam -> False (comme avant)."""
import ctypes
import struct
import time
from ctypes import wintypes

# 07/12 : copies PRIVÉES de kernel32 / psapi. ctypes.windll.kernel32 est partagé par tout le processus : dans le
# compagnon, vue_integree.py et memoire_jeu.py y posent d'autres argtypes (Process32FirstW, ReadProcessMemory) ->
# ArgumentError avalée -> « overlay fermé » -> raccourcis actifs pendant Maj + Tab (retour le joueur, Maj+1 au menu).
k32 = ctypes.WinDLL('kernel32')
ps = ctypes.WinDLL('psapi')
k32.OpenProcess.restype = wintypes.HANDLE
k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
ps.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                    wintypes.DWORD]
ps.GetModuleBaseNameW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]

DLL = 'gameoverlayrenderer64.dll'
EXPORT = b'SteamOverlayIsUsingKeyboard'
JEU = 'enshrouded.exe'


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]


k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def analyser(rva_export, code_export, rva_f, code_f):
    """(rva de l'objet, A, B) depuis le code de l'export et de la fonction appelée ; None si forme inconnue.
    Fonction pure (tests). rva_f : None -> calculée depuis l'appel de l'export (renvoyée dans ce cas par cible())"""
    c = code_export
    if len(c) < 16 or c[4:7] != b'\x48\x8d\x0d' or c[11] != 0xE8:
        return None
    obj = rva_export + 11 + struct.unpack_from('<i', c, 7)[0]
    f = code_f
    for i in range(len(f) - 10):
        if (f[i:i + 2] == b'\x80\x7b' and f[i + 3] == 0 and f[i + 4] == 0x74
                and f[i + 6:i + 8] == b'\x80\x7b' and f[i + 9] == 0 and f[i + 10] == 0x75):
            return obj, f[i + 2], f[i + 8]
    return None


def cible(rva_export, code_export):
    """rva de la fonction appelée par l'export (call rel32 à +11)"""
    return rva_export + 16 + struct.unpack_from('<i', code_export, 12)[0]


_e = {'pid': None, 'h': None, 'adr': None, 't_pid': 0.0, 't_dll': 0.0, 't': 0.0, 'val': False}


def _lire(h, adr, n):
    buf = ctypes.create_string_buffer(n)
    lu = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, ctypes.c_void_p(adr), buf, n, ctypes.byref(lu)) or lu.value != n:
        return None
    return buf.raw


def _pid():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == JEU:
                return e.th32ProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return None


def _trouver(h):
    """(adresse de l'objet + A, adresse + B) dans le jeu ouvert h ; None si DLL absente / forme inconnue"""
    mods = (ctypes.c_void_p * 1024)()
    n = wintypes.DWORD()
    if not ps.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(n), 3):
        return None
    for m in mods[:n.value // ctypes.sizeof(ctypes.c_void_p)]:
        nom = ctypes.create_unicode_buffer(260)
        if not m or not ps.GetModuleBaseNameW(h, m, nom, 260) or nom.value.lower() != DLL:
            continue
        hd = _lire(h, m, 4096)
        if not hd:
            return None
        pe = struct.unpack_from('<I', hd, 0x3C)[0]
        rva_exp = struct.unpack_from('<I', hd, pe + 24 + 112)[0]
        e = _lire(h, m + rva_exp, 40)
        if not e:
            return None
        nb, funcs, noms, ords = struct.unpack_from('<IIII', e, 24)
        tn, to, tf = _lire(h, m + noms, 4 * nb), _lire(h, m + ords, 2 * nb), _lire(h, m + funcs, 4 * 4096)
        if not (tn and to and tf):
            return None
        for i in range(nb):
            s = _lire(h, m + struct.unpack_from('<I', tn, 4 * i)[0], len(EXPORT) + 1)
            if s != EXPORT + b'\0':
                continue
            o = struct.unpack_from('<H', to, 2 * i)[0]
            rva = struct.unpack_from('<I', tf, 4 * o)[0]
            c = _lire(h, m + rva, 32)
            if not c or len(c) < 16 or c[11] != 0xE8:
                return None
            rf = cible(rva, c)
            r = analyser(rva, c, rf, _lire(h, m + rf, 96) or b'')
            if r is None:
                return None
            return m + r[0] + r[1], m + r[0] + r[2]
        return None
    return None


def ouvert():
    """vrai si l'overlay Steam prend le clavier (raccourcis du mod à ignorer) ; ~2 lectures mémoire, 20 / s au plus"""
    t = time.time()
    if t - _e['t'] < 0.05:
        return _e['val']
    _e['t'] = t
    if _e['pid'] is None and t - _e['t_pid'] > 5:
        _e['t_pid'] = t
        _e['pid'] = _pid()
        if _e['pid']:
            _e['h'] = k32.OpenProcess(0x0410, False, _e['pid'])          # lecture seule
            _e['adr'] = None
    if not _e['h']:
        _e['val'] = False
        return False
    if _e['adr'] is None and t - _e['t_dll'] > 5:
        _e['t_dll'] = t
        try:
            _e['adr'] = _trouver(_e['h'])
        except Exception:
            _e['adr'] = None
    if _e['adr'] is None:
        _e['val'] = False
        return False
    a, b = _lire(_e['h'], _e['adr'][0], 1), _lire(_e['h'], _e['adr'][1], 1)
    if a is None or b is None:                       # jeu fermé / relancé : tout reprendre
        k32.CloseHandle(_e['h'])
        _e.update(pid=None, h=None, adr=None)
        _e['val'] = False
        return False
    _e['val'] = a[0] != 0 and b[0] == 0
    return _e['val']


if __name__ == '__main__':
    print('overlay Steam (clavier) :', ouvert(), _e['adr'] and [hex(x) for x in _e['adr']])
