"""Vue de dessus en construction (17/12 : « voir d'une vue au-dessus, un peu comme un city builder »).

Le jeu range les réglages de ses caméras dans la ressource keen::CameraStatesManager (46 états de 1768 o, en mémoire
dans une zone privée en LECTURE SEULE). En mode construction, la touche du jeu qui éloigne la caméra (Alt) passe
d'une distance proche à une distance lointaine : on met les DEUX à la hauteur voulue (pas besoin d'Alt, qui ouvre
aussi les formes du marteau). On écrit, SEULEMENT dans la mémoire du jeu en marche (rien sur le
disque ; un redémarrage du jeu remet tout d'origine), pour 3 états de construction :
  rang 32 PlayerCameraBuildingAltar, 33 PlayerCameraBuildingAreaDepositProp, 36 PlayerCameraBuildingThirdPerson
  - +780 lerpStartDistance et +784 lerpEndDistance = hauteur choisie (crans HAUTEURS, 80 m au plus ; 0 = vue normale) ;
  - +1640 restrictPitch = 1, +1648 minPitch = -89 (presque à la verticale), +1652 maxPitch = 70 ;
  - rang 36 seulement : +804 zoomSteps = 8, +1644 defaultPitch = -15.
Les 1768 o d'origine de chaque état sont sauvés par pid (jamais remplacés par des valeurs modifiées) et remis par
desactiver() (case décochée, bouton, fermeture de l'appli). Contrôles avant toute écriture : +776 == 1
(LerpWithZoomFactor), distance de départ connue, valeurs d'origine OU déjà les nôtres ; sinon rien n'est écrit.
Table trouvée par le motif 01 00 00 00 + (12,0 ; 32,0) (distance de l'autel) suivi, 1768 o plus loin, de 9,0 et,
4 × 1768 o plus loin, de 2,0 ; zones privées en lecture seule d'abord (là où le jeu la range), puis le reste.
Essais : analyse/tmp/vue_dessus_essai.py ; NOTES « 17/12 VUE DE DESSUS »."""
import ctypes
import json
import os
import re
import struct
import threading
import time
from ctypes import wintypes

T = 1768
RANGS = (32, 33, 36)
ALTAR = 32
# distance de départ d'origine (+780) et de fin d'origine (+784) de chaque état
ORIGINE = {32: (12.0, 32.0), 33: (9.0, 14.0), 36: (2.0, 8.0)}
# 17/12 : 0 = vue normale (caméras d'origine, mode gardé actif) ; 22/12 : 80 m au plus (le jeu ne recule pas au-delà, même à 120 m écrits)
HAUTEURS = [0.0, 15.0, 30.0, 50.0, 80.0]
HAUTEUR_DEFAUT = 80.0
RECONNUE = 150.0                        # distance la plus grande qu'une version précédente a pu écrire (à restaurer)
O_COMPORT, O_DEBUT, O_FIN, O_CRANS = 776, 780, 784, 804
O_LIMITE, O_DEFAUT, O_MIN, O_MAX = 1640, 1644, 1648, 1652
MOTIF = b'\x01\x00\x00\x00' + struct.pack('<ff', 12.0, 32.0)
MORCEAU, RECOUVRE = 32 << 20, 32

MEM_COMMIT, MEM_PRIVATE = 0x1000, 0x20000
PAGE_NOACCESS, PAGE_READONLY, PAGE_READWRITE, PAGE_GUARD = 0x01, 0x02, 0x04, 0x100
PROCESS_VM_OPERATION, PROCESS_VM_READ, PROCESS_VM_WRITE, PROCESS_QUERY_LIMITED = 0x0008, 0x0010, 0x0020, 0x1000

_RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PUBLIEE = os.path.isfile(os.path.join(_RACINE, 'python', 'pythonw.exe'))
DOSSIER = (os.path.join(_RACINE, 'compagnon', 'memoire') if _PUBLIEE
           else os.path.join(_RACINE, 'analyse', 'tmp', 'memoire'))
FICHIER = os.path.join(DOSSIER, 'vue_dessus.json')


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_uint64), ('AllocationBase', ctypes.c_uint64),
                ('AllocationProtect', wintypes.DWORD), ('PartitionId', wintypes.WORD),
                ('RegionSize', ctypes.c_uint64), ('State', wintypes.DWORD), ('Protect', wintypes.DWORD),
                ('Type', wintypes.DWORD)]


_k32 = None


def _kernel32():
    """kernel32 PRIVÉ (piège du 07/12 : jamais d'argtypes sur ctypes.windll.kernel32, partagé par tout le processus)"""
    global _k32
    if _k32 is None:
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.POINTER(MBI), ctypes.c_size_t]
        k.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
                                        ctypes.POINTER(ctypes.c_size_t)]
        k.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
                                         ctypes.POINTER(ctypes.c_size_t)]
        k.VirtualProtectEx.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_size_t, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.DWORD)]
        _k32 = k
    return _k32


class ProcJeu:
    """le jeu en marche : lecture, zones, écriture (page rendue modifiable le temps d'écrire, protection remise)"""

    def __init__(self, pid):
        self.pid = pid
        self.k = _kernel32()
        self.h = self.k.OpenProcess(PROCESS_VM_OPERATION | PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_QUERY_LIMITED,
                                    False, pid)
        if not self.h:
            raise OSError(f'ouverture du jeu {pid} impossible (erreur {ctypes.get_last_error()})')

    def fermer(self):
        if self.h:
            self.k.CloseHandle(self.h)
            self.h = None

    def zones(self):
        """(base, taille, type, protection) des zones lisibles"""
        adr, m = 0, MBI()
        while self.k.VirtualQueryEx(self.h, adr, ctypes.byref(m), ctypes.sizeof(m)):
            p = m.Protect
            if m.State == MEM_COMMIT and p & 0xEE and not p & (PAGE_GUARD | PAGE_NOACCESS):
                yield m.BaseAddress, m.RegionSize, m.Type, p
            adr = m.BaseAddress + m.RegionSize
            if adr >= 0x7FFFFFFFFFFF:
                break

    def lire(self, adr, n):
        buf = ctypes.create_string_buffer(n)
        lu = ctypes.c_size_t()
        if not self.k.ReadProcessMemory(self.h, adr, buf, n, ctypes.byref(lu)):
            return None
        return buf.raw[:lu.value]

    def ecrire(self, adr, octets):
        anc = wintypes.DWORD()
        if not self.k.VirtualProtectEx(self.h, adr, len(octets), PAGE_READWRITE, ctypes.byref(anc)):
            raise OSError(f'VirtualProtectEx refusé (erreur {ctypes.get_last_error()})')
        try:
            n = ctypes.c_size_t()
            if not self.k.WriteProcessMemory(self.h, adr, octets, len(octets), ctypes.byref(n)) or n.value != len(octets):
                raise OSError(f'écriture incomplète ({n.value}/{len(octets)}, erreur {ctypes.get_last_error()})')
        finally:
            tmp = wintypes.DWORD()
            self.k.VirtualProtectEx(self.h, adr, len(octets), anc.value, ctypes.byref(tmp))


# ---------------------------------------------------------------- recherche et contrôles

def table_valide(proc, altar):
    """les 3 états sont-ils là (comportement LerpWithZoomFactor, distance de départ d'origine) ?"""
    for r in RANGS:
        e = proc.lire(altar + (r - ALTAR) * T, O_FIN + 4)
        if not e or len(e) < O_FIN + 4 or e[O_COMPORT] != 1:
            return False
        deb, fin = struct.unpack_from('<2f', e, O_DEBUT)
        if deb != ORIGINE[r][0] and not (deb == fin and 1.0 <= fin <= RECONNUE):   # d'origine ou à nous
            return False
    return True


def chercher(proc, pause=0.002, arret=None):
    """adresse de l'état « autel » (rang 32), ou None ; zones privées en lecture seule d'abord"""
    zs = list(proc.zones())
    zs.sort(key=lambda z: 0 if (z[2] == MEM_PRIVATE and z[3] & 0xFF == PAGE_READONLY) else 1)
    rx = re.compile(re.escape(MOTIF))
    for base, taille, _t, _p in zs:
        pos = 0
        while pos < taille:
            if arret and arret():
                return None
            b = proc.lire(base + pos, min(MORCEAU + RECOUVRE, taille - pos))
            if b:
                for mo in rx.finditer(b):
                    altar = base + pos + mo.start() - O_COMPORT
                    if table_valide(proc, altar):
                        return altar
            pos += MORCEAU
            if pause:
                time.sleep(pause)
    return None


def est_origine(r, e):
    deb, fin = struct.unpack_from('<2f', e, O_DEBUT)
    return (e[O_COMPORT] == 1 and (deb, fin) == ORIGINE[r] and e[O_LIMITE] == 0
            and struct.unpack_from('<2f', e, O_MIN) == (-70.0, 70.0))


def est_a_nous(r, e):
    deb, fin = struct.unpack_from('<2f', e, O_DEBUT)
    return (e[O_COMPORT] == 1 and deb in (ORIGINE[r][0], fin) and 1.0 <= fin <= RECONNUE and e[O_LIMITE] == 1
            and struct.unpack_from('<2f', e, O_MIN) == (-89.0, 70.0))


def modifie(r, e, hauteur):
    n = bytearray(e)
    # 22/12 : proche = lointain = la hauteur, la caméra y est sans la touche du jeu qui éloigne (Alt)
    struct.pack_into('<2f', n, O_DEBUT, float(hauteur), float(hauteur))
    n[O_LIMITE] = 1
    struct.pack_into('<2f', n, O_MIN, -89.0, 70.0)
    if r == 36:
        struct.pack_into('<I', n, O_CRANS, 8)
        struct.pack_into('<f', n, O_DEFAUT, -15.0)
    return bytes(n)


def cran_voisin(h, sens):
    """hauteur du cran au-dessus (sens +1) ou au-dessous (-1) de h"""
    if sens > 0:
        return next((x for x in HAUTEURS if x > h + 0.01), HAUTEURS[-1])
    return next((x for x in reversed(HAUTEURS) if x < h - 0.01), HAUTEURS[0])


# ---------------------------------------------------------------- état par partie (pid)

class VueDessus:
    """vue de dessus d'UN jeu en marche ; état partagé avec l'autre appli (menu en jeu / appli normale) par FICHIER"""

    def __init__(self, pid, fichier=FICHIER, proc=None, log=print):
        self.pid, self.fichier, self.log = pid, fichier, log
        self._proc = proc
        self.verrou = threading.Lock()

    def proc(self):
        if self._proc is None:
            self._proc = ProcJeu(self.pid)
        return self._proc

    def fermer(self):
        if self._proc is not None and hasattr(self._proc, 'fermer'):
            self._proc.fermer()
        self._proc = None

    def _etat(self):
        try:
            d = json.load(open(self.fichier, encoding='utf-8'))
        except (OSError, ValueError):
            d = {}
        return d if d.get('pid') == self.pid else {'pid': self.pid}

    def _sauver(self, d):
        os.makedirs(os.path.dirname(self.fichier), exist_ok=True)
        tmp = self.fichier + '.tmp'
        json.dump(d, open(tmp, 'w', encoding='utf-8'))
        os.replace(tmp, self.fichier)

    def actif(self):
        return bool(self._etat().get('actif'))

    def hauteur(self):
        return float(self._etat().get('hauteur', HAUTEUR_DEFAUT))

    def adresse(self, arret=None):
        """adresse de l'autel (gardée par pid, revérifiée) ou recherche"""
        d = self._etat()
        a = d.get('altar')
        p = self.proc()
        if a and table_valide(p, a):
            return a
        t0 = time.time()
        a = chercher(p, arret=arret)
        if a is None:
            self.log('vue de dessus : table des caméras introuvable')
            return None
        self.log(f'vue de dessus : table des caméras à {a:#x} ({time.time() - t0:.0f} s)')
        d = self._etat()
        d['altar'] = a
        self._sauver(d)
        return a

    def activer(self, hauteur=None, arret=None):
        """écrit nos réglages (hauteur : défaut = dernière choisie) ; True si fait"""
        with self.verrou:
            a = self.adresse(arret)
            if a is None:
                return False
            d = self._etat()
            h = float(hauteur if hauteur is not None else d.get('hauteur', HAUTEUR_DEFAUT))
            if h < 1:
                h = HAUTEUR_DEFAUT if hauteur is None else HAUTEURS[1]
            h = min(max(h, HAUTEURS[1]), HAUTEURS[-1])
            orig = d.setdefault('originaux', {})
            p = self.proc()
            lus = {}
            for r in RANGS:
                adr = a + (r - ALTAR) * T
                e = p.lire(adr, T)
                if not e or len(e) != T:
                    self.log(f'vue de dessus : état {r} illisible, rien écrit')
                    return False
                if est_origine(r, e):
                    if str(r) not in orig:
                        orig[str(r)] = e.hex()            # jamais remplacé ensuite par des valeurs modifiées
                elif not (est_a_nous(r, e) and str(r) in orig):
                    self.log(f'vue de dessus : état {r} inattendu, rien écrit')
                    return False
                lus[r] = (adr, e)
            d['altar'], d['hauteur'], d['actif'] = a, h, True
            self._sauver(d)                                # originaux sauvés AVANT toute écriture
            for r, (adr, e) in lus.items():
                p.ecrire(adr, modifie(r, e, h))
            self.log(f'vue de dessus : activée ({h:.0f} m)')
            return True

    def desactiver(self, garder_actif=False):
        """remet les octets d'origine ; True si rien à faire ou fait"""
        with self.verrou:
            d = self._etat()
            orig, a = d.get('originaux') or {}, d.get('altar')
            if not d.get('actif') and not orig:
                return True
            p = self.proc()
            if a and orig:
                if not table_valide(p, a):
                    self.log('vue de dessus : table des caméras introuvable à la restauration, rien écrit')
                    return False
                for r in RANGS:
                    o = orig.get(str(r))
                    if not o:
                        continue
                    adr = a + (r - ALTAR) * T
                    e = p.lire(adr, T)
                    if e and est_a_nous(r, e):
                        p.ecrire(adr, bytes.fromhex(o))
            d['actif'] = garder_actif
            if garder_actif:
                d['hauteur'] = 0.0
            self._sauver(d)
            self.log('vue de dessus : vue normale (caméras d\'origine)' + (' , mode gardé' if garder_actif else ''))
            return True

    def changer_hauteur(self, sens):
        """cran suivant (sens +1 plus haut, -1 plus bas), écrit tout de suite si active ; nouvelle hauteur ou None"""
        h = cran_voisin(self.hauteur(), sens)
        if self.actif():
            if h < 1:
                return h if self.desactiver(garder_actif=True) else None
            return h if self.activer(h) else None
        d = self._etat()
        d['hauteur'] = h
        self._sauver(d)
        return h


def voulue(fichier_reglages=None):
    """case « Vue de dessus » des Paramètres (DÉCOCHÉE par défaut)"""
    f = fichier_reglages or os.path.join(_RACINE, 'compagnon', 'fantome_reglages.json')
    try:
        return bool(json.load(open(f, encoding='utf-8')).get('vue_dessus', False))
    except (OSError, ValueError):
        return False


_vues = {}


def vue(pid, log=print):
    """une VueDessus par jeu"""
    v = _vues.get(pid)
    if v is None:
        v = _vues[pid] = VueDessus(pid, log=log)
    return v


def en_fond(fn, fini=None):
    """lance fn() dans un fil basse priorité ; fini(résultat) ensuite (dans ce fil : à l'appelant de passer par after)"""
    def travail():
        try:
            import ctypes as _c
            _c.WinDLL('kernel32').SetThreadPriority(_c.WinDLL('kernel32').GetCurrentThread(), -2)
        except Exception:
            pass
        try:
            r = fn()
        except Exception as e:
            r = e
        if fini:
            fini(r)
    threading.Thread(target=travail, daemon=True).start()


def restaurer_tout(log=print):
    """à la fermeture de l'appli : remet les caméras d'origine du jeu noté actif (s'il tourne encore)"""
    try:
        d = json.load(open(FICHIER, encoding='utf-8'))
    except (OSError, ValueError):
        return
    if not d.get('actif') or not d.get('pid'):
        return
    try:
        v = _vues.get(d['pid']) or VueDessus(d['pid'], log=log)
        v.desactiver()
        v.fermer()
    except OSError:
        pass                                   # jeu fermé : rien à remettre (sa mémoire est partie)
