"""Lecture SEULE de la mémoire d'Enshrouded (21/11) : retrouver la position du joueur et de la CAMÉRA, première étape
du « fantôme » (bâtiment affiché en transparence par-dessus le jeu, aligné sur la caméra).

Sûreté : le processus est ouvert avec PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION seulement (Windows refuse
toute écriture avec ces droits). Rien n'est écrit dans le jeu ni dans ses fichiers. Outil en priorité basse, lecture
par morceaux avec de courtes pauses (le jeu ne doit pas saccader).

Utilisation (racine du projet, PYTHONIOENCODING=utf-8) :
  py tools/memoire_jeu.py guide           séance GUIDÉE PAR BIPS, sans quitter le jeu (voir GUIDE plus bas)
  py tools/memoire_jeu.py infos           processus trouvé, mémoire lisible
  py tools/memoire_jeu.py cherche [X Y Z] [rayon]   triplets de float (m) proches de X Y Z (défaut : dernier bloc
                                          destination du monde, rayon 120 m) -> candidats
  py tools/memoire_jeu.py bouge [m]       garde les candidats qui ont bougé d'au moins m (défaut 2) depuis la mesure
  py tools/memoire_jeu.py fixe [m]        garde ceux qui ont bougé de moins de m (défaut 0,02)
  py tools/memoire_jeu.py montre [n]      valeurs actuelles des candidats
  py tools/memoire_jeu.py suivre [s]      affiche joueur / caméra trouvés pendant s secondes
  py tools/memoire_jeu.py camera [s]      trouve la CAMÉRA par sa forme (~1 min, sans indice) et l'affiche s secondes
Candidats et résultats : analyse/tmp/memoire/ (appli publiée : compagnon/memoire/ ; adresses valables jusqu'à la fermeture du jeu).
Option --pid N : autre processus (tests)."""
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

import numpy as np

k32 = ctypes.windll.kernel32
# 01/12 : appli PUBLIÉE (Python embarqué dans python\) : <appli>\compagnon\memoire (avec les réglages du joueur ;
# analyse\ n'existe pas chez lui) ; projet : analyse/tmp/memoire comme avant. Chemin ABSOLU (avant : relatif au
# dossier courant)
_RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPLI_PUBLIEE = os.path.isfile(os.path.join(_RACINE, 'python', 'pythonw.exe'))
DOSSIER = (os.path.join(_RACINE, 'compagnon', 'memoire') if APPLI_PUBLIEE
           else os.path.join(_RACINE, 'analyse', 'tmp', 'memoire'))
CAND = os.path.join(DOSSIER, 'candidats.npz')
RESULTAT = os.path.join(DOSSIER, 'resultat.json')
PROCESS_VM_READ, PROCESS_QUERY_LIMITED_INFORMATION = 0x0010, 0x1000
MEM_COMMIT, MEM_PRIVATE = 0x1000, 0x20000
PAGE_READWRITE, PAGE_GUARD = 0x04, 0x100
MORCEAU = 8 << 20


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_uint64), ('AllocationBase', ctypes.c_uint64),
                ('AllocationProtect', wintypes.DWORD), ('PartitionId', wintypes.WORD),
                ('RegionSize', ctypes.c_uint64), ('State', wintypes.DWORD), ('Protect', wintypes.DWORD),
                ('Type', wintypes.DWORD)]


k32.OpenProcess.restype = wintypes.HANDLE
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]


def priorite_basse():
    try:
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass


def trouver_pid(nom='enshrouded.exe'):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from vue_integree import PROCESSENTRY32W
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(wintypes.HANDLE(snap), ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == nom:
                return e.th32ProcessID
            ok = k32.Process32NextW(wintypes.HANDLE(snap), ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return None


class Processus:
    """processus ouvert en LECTURE SEULE"""

    def __init__(self, pid):
        self.pid = pid
        self.h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not self.h:
            raise OSError(f'ouverture du processus {pid} impossible (erreur {k32.GetLastError()})')

    def fermer(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def regions(self):
        """zones lisibles et modifiables par le jeu (données vivantes : tas, objets)"""
        adr, m = 0, MBI()
        while k32.VirtualQueryEx(self.h, adr, ctypes.byref(m), ctypes.sizeof(m)):
            if (m.State == MEM_COMMIT and m.Type == MEM_PRIVATE and m.Protect & 0xFF == PAGE_READWRITE
                    and not m.Protect & PAGE_GUARD):
                yield m.BaseAddress, m.RegionSize
            adr = m.BaseAddress + m.RegionSize
            if adr >= 0x7FFFFFFFFFFF:
                break

    def lire(self, adr, n):
        buf = ctypes.create_string_buffer(n)
        lu = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, adr, buf, n, ctypes.byref(lu)):
            return None
        return buf.raw[:lu.value]

    def lire_f32(self, adrs):
        """valeurs (n, 3) float32 aux adresses données (NaN si illisible) ; lectures groupées par page"""
        adrs = np.asarray(adrs, dtype=np.uint64)
        out = np.full((len(adrs), 3), np.nan, dtype=np.float32)
        if not len(adrs):
            return out
        ordre = np.argsort(adrs)
        a_tri = adrs[ordre]
        i = 0
        while i < len(a_tri):
            debut = int(a_tri[i]) & ~0xFFF
            fin = debut + 0x10000
            j = int(np.searchsorted(a_tri, np.uint64(fin - 12), side='right'))
            j = max(j, i + 1)
            fin = max(fin, int(a_tri[j - 1]) + 12)
            b = self.lire(debut, fin - debut)
            if b is not None and len(b) == fin - debut:
                arr = np.frombuffer(b, dtype=np.uint8)
                for k in range(i, j):
                    o = int(a_tri[k]) - debut
                    out[ordre[k]] = arr[o:o + 12].view(np.float32)
            else:                                   # page manquante : une par une
                for k in range(i, j):
                    bb = self.lire(int(a_tri[k]), 12)
                    if bb and len(bb) == 12:
                        out[ordre[k]] = np.frombuffer(bb, dtype=np.float32)
            i = j
        return out

    def chercher(self, centre, rayon, pause=0.002, log=print):
        """adresses de triplets float32 (x, y, z) à moins de `rayon` de `centre` (cube), alignés sur 4 octets"""
        cx, cy, cz = (np.float32(v) for v in centre)
        r = np.float32(rayon)
        ordres = [(cx, cy, cz), (cx, cz, cy)]          # le jeu range peut-être (est, nord, haut) au lieu de (est, haut, nord)
        trouves, total, t0 = [], 0, time.time()
        for base, taille in self.regions():
            for o in range(0, taille, MORCEAU):
                n = min(MORCEAU, taille - o)
                b = self.lire(base + o, n)
                if not b:
                    continue
                total += len(b)
                f = np.frombuffer(b[:len(b) // 4 * 4], dtype=np.float32)
                if len(f) < 3:
                    continue
                with np.errstate(invalid='ignore'):
                    i0 = np.flatnonzero(np.abs(f[:-2] - cx) < r)
                    for _x, y_, z_ in ordres:
                        i = i0[(np.abs(f[i0 + 1] - y_) < r) & (np.abs(f[i0 + 2] - z_) < r)] if len(i0) else i0
                        if len(i):
                            trouves.append(np.uint64(base + o) + i.astype(np.uint64) * np.uint64(4))
                if pause:
                    time.sleep(pause)
        adrs = np.unique(np.concatenate(trouves)) if trouves else np.zeros(0, dtype=np.uint64)
        log(f'  {total / 2**30:.2f} Go lus en {time.time() - t0:.1f} s -> {len(adrs)} candidat(s)')
        return adrs


# ------------------------------------------------------------------ caméra (21/11, trouvée en jeu)
# Structure caméra (tas, alignée sur 16 octets) : ligne DROITE (x, ~0, z, 0) — horizontale à 1e-10 près —, ligne HAUT,
# ligne REGARD (vecteurs unitaires orthogonaux, w = 0), POSITION (m, repère de la sauvegarde : est, haut, nord) ;
# 96 octets après le début : matrice de PROJECTION (P00 = 0,626, P11 = 1,192 chez demande : angle vertical
# 2·atan(1/P11) ≈ 80°, rapport P11/P00). Retrouvée SANS indice par sa forme : seule matrice orthonormée avec une vraie
# projection (P00 ≠ P11) ; les autres (P = 1, 1) sont des objets. Pas de pointeur statique dans enshrouded.exe
# (2 niveaux cherchés) -> recherche par la forme à chaque lancement (~1 min), adresse gardée tant que le jeu tourne.
CAMERA = os.path.join(DOSSIER, 'camera.json')


def trouver_camera(p, log=print):
    t0, res = time.time(), []
    for base, taille in p.regions():
        for o in range(0, taille, MORCEAU):
            b = p.lire(base + o, min(MORCEAU, taille - o))
            if not b or len(b) < 256:
                continue
            f = np.frombuffer(b[:len(b) // 16 * 16], dtype=np.float32).reshape(-1, 4)
            with np.errstate(invalid='ignore', over='ignore'):
                n = len(f) - 8
                if n <= 0:
                    continue
                R = f[:n]
                i = np.flatnonzero((np.abs(R[:, 1]) < 1e-5) & (R[:, 3] == 0) & (np.abs(R[:, 0] ** 2 + R[:, 2] ** 2 - 1) < 1e-4))
                if not len(i):
                    continue
                p00, p11 = f[i + 6, 0].astype(np.float64), f[i + 7, 1].astype(np.float64)
                i = i[(p00 > 0.2) & (p00 < 5) & (p11 > 0.2) & (p11 < 5) & (np.abs(p00 - p11) > 1e-3)]
                for k in i:
                    Rr, U, F = (f[k + j, :3].astype(np.float64) for j in range(3))
                    P = f[k + 3, :3].astype(np.float64)
                    if (abs(U @ U - 1) < 1e-3 and abs(F @ F - 1) < 1e-3 and abs(Rr @ U) < 1e-3 and abs(Rr @ F) < 1e-3
                            and abs(U @ F) < 1e-3 and U[1] > 0.2 and np.all(np.isfinite(P)) and 1 < np.abs(P).max() < 1e5):
                        res.append(base + o + 16 * int(k))
    log(f'  caméra : {len(res)} trouvée(s) en {time.time() - t0:.0f} s')
    return res


_camera_bonne = {}
GARDE = 1.0           # s : une lecture ratée rend la dernière bonne pendant ce temps


def lire_camera(p, adr, garde=GARDE):
    """{'pos', 'droite', 'haut', 'regard', 'p00', 'p11'} ou None si l'adresse n'est plus une caméra.
    07/12 (demande : « le carré bleu n'est pas encore totalement stable avec celui du jeu ») : caméra en mouvement,
    ~30 % des lectures trouvent à cette adresse une AUTRE structure (zone réutilisée par le jeu d'une image à
    l'autre ; relire aussitôt n'y change rien) : le fantôme perdait sa caméra et sautait. Lecture ratée -> la
    dernière bonne si elle a moins de `garde` s ; None seulement si ça dure (vraiment plus une caméra)."""
    c = _lire_camera(p, adr)
    cle = (getattr(p, 'pid', None), adr)
    t = time.time()
    if c is not None:
        _camera_bonne[cle] = (t, c)
        return c
    d = _camera_bonne.get(cle)
    return d[1] if d and t - d[0] < garde else None


def _lire_camera(p, adr):
    b = p.lire(adr, 192) or p.lire(adr, 128)
    if not b or len(b) < 128:
        return None
    f = np.frombuffer(b[:len(b) // 16 * 16], dtype=np.float32).reshape(-1, 4).astype(np.float64)
    c = {'droite': f[0, :3], 'haut': f[1, :3], 'regard': f[2, :3], 'pos': f[3, :3], 'p00': f[6, 0], 'p11': f[7, 1]}
    # 01/12 (jeu 27054636) : à 96 octets se trouve désormais l'INVERSE de la projection (1/P00, 1/P11) et la vraie
    # projection 64 octets plus loin (lignes 10 / 11) -> fantôme élargi. On prend la vraie si les deux sont inverses.
    if len(f) >= 12 and abs(f[6, 0] * f[10, 0] - 1) < 1e-3 and abs(f[7, 1] * f[11, 1] - 1) < 1e-3 \
            and f[10, 0] < f[6, 0]:
        c['p00'], c['p11'] = f[10, 0], f[11, 1]
    R, U, F = c['droite'], c['haut'], c['regard']
    if (abs(R @ R - 1) > 1e-3 or abs(U @ U - 1) > 1e-3 or abs(F @ F - 1) > 1e-3 or abs(R @ U) > 1e-3
            or abs(R @ F) > 1e-3 or not 0.2 < c['p11'] < 5 or not np.all(np.isfinite(c['pos']))):
        return None
    return c


def camera(p, log=print, complet=True):
    """adresse de la caméra : celle gardée si encore valide (même lancement du jeu), sinon recherche"""
    try:
        d = json.load(open(CAMERA, encoding='utf-8'))
        if d.get('pid') == p.pid and lire_camera(p, int(d['adr'], 16)):
            return int(d['adr'], 16)
    except (OSError, ValueError, KeyError):
        pass
    # d'abord les petites zones (< 2 Mo, ~0,2 Go : 0,2 s ; la caméra y était le 22/11), sinon tout (~60 s)
    tout = p.regions
    petites = [(b, t) for b, t in tout() if t < 2_000_000]
    p.regions = lambda: iter(petites)
    try:
        res = trouver_camera(p, log)
    finally:
        p.regions = tout
    monde = [a for a in res if (lambda c: c is not None and np.abs(c['pos']).max() > 50)(lire_camera(p, a))]
    if not monde:
        if not complet:              # recherche rapide seulement (fantôme qui réessaie toutes les 3 s)
            return None
        res = trouver_camera(p, log)
    # la caméra du MONDE (position en km) ; les autres (position < 50 m) : aperçu du personnage, menus…
    res = [a for a in res if (lambda c: c is not None and np.abs(c['pos']).max() > 50)(lire_camera(p, a))]
    if not res:
        return None
    os.makedirs(DOSSIER, exist_ok=True)
    json.dump({'pid': p.pid, 'adr': hex(res[0]), 'toutes': [hex(a) for a in res]}, open(CAMERA, 'w', encoding='utf-8'))
    return res[0]


# ------------------------------------------------------------------ candidats (fichier)
def sauver(adrs, vals, pid, note=''):
    os.makedirs(DOSSIER, exist_ok=True)
    np.savez(CAND, adrs=adrs, vals=vals, pid=pid, note=note)


def charger():
    d = np.load(CAND)
    return d['adrs'], d['vals'], int(d['pid'])


def filtrer(p, adrs, vals, mini=None, maxi=None):
    v = p.lire_f32(adrs)
    with np.errstate(invalid='ignore'):
        d = np.linalg.norm(v.astype(np.float64) - vals, axis=1)
        garde = np.isfinite(d)
        if mini is not None:
            garde &= d >= mini
        if maxi is not None:
            garde &= d <= maxi
    return adrs[garde], v[garde], d[garde]


def centre_defaut():
    """dernier « bloc destination » connu (voxels -> m : /2) du monde choisi"""
    try:
        monde = json.load(open(os.path.join('compagnon', 'monde.json'), encoding='utf-8')).get('monde', 'world0')
    except (OSError, ValueError):
        monde = 'world0'
    d = json.load(open(os.path.join('compagnon', 'derniere_destination.json'), encoding='utf-8'))
    e = d.get(monde) or next(iter(d.values()))
    b = e.get('bloc') or e.get('dest')
    return [v / 2 for v in b]


# ------------------------------------------------------------------ séance guidée par bips
GUIDE = """SÉANCE GUIDÉE (tu restes dans le jeu, une VOIX te dit quoi faire) :
  avant : être dans ton monde, PRÈS DE TA BASE (là où tu as posé le dernier bloc destination), personnage arrêté.
  « Ne touche plus à rien »  : je mesure (jusqu'à 1 minute) — ni clavier ni souris.
  « Marche »                 : marche quelques mètres (n'importe où), sans tourner la caméra.
  « Stop »                   : arrête-toi et lâche tout.
  « Tourne la caméra »       : tour complet à la souris, SANS déplacer le personnage.
  « Terminé »                : fini (résultat dans analyse/tmp/memoire/resultat.json).
  Ne clique pas dans cette fenêtre noire pendant la séance."""

# 21/11 : les bips (winsound.Beep) ne sortaient pas chez le joueur -> consignes PARLÉES (voix Windows française,
# System.Speech via un PowerShell qui reste ouvert : pas de délai de démarrage à chaque phrase)
PHRASES = {'depart': 'Retourne dans le jeu. Début dans vingt secondes.',
           'long': 'Ne touche plus à rien. Je mesure.',
           'mesure_ok': 'Mesure terminée.',
           'marche': 'Marche.',
           'stop': 'Stop. Ne bouge plus.',
           'camera': 'Tourne la caméra, sans bouger le personnage.',
           'fin': 'Terminé. Merci.',
           'rien': 'Je n\'ai rien trouvé. Terminé.'}
_VOIX = {}


def bip(sorte):
    if os.environ.get('COMPAGNON_INVISIBLE'):
        print(f'  [voix {sorte}]', flush=True)
        return
    txt = PHRASES.get(sorte, sorte)
    try:
        v = _VOIX.get('p')
        if v is None or v.poll() is not None:
            import subprocess
            script = ('Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
                      'try { $s.SelectVoiceByHints(0, 0, 0, [Globalization.CultureInfo]::GetCultureInfo("fr-FR")) } '
                      'catch {}; $s.Volume = 100; $s.Rate = 1; '
                      '[Console]::InputEncoding = [Text.Encoding]::UTF8; '
                      'while ($null -ne ($l = [Console]::In.ReadLine())) { $s.SpeakAsyncCancelAll(); $s.SpeakAsync($l) | Out-Null }; '
                      'Start-Sleep -Seconds 3')
            v = subprocess.Popen(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                                 stdin=subprocess.PIPE, creationflags=0x08000000)
            _VOIX['p'] = v
        v.stdin.write((txt + '\n').encode('utf-8'))
        v.stdin.flush()
    except Exception as ex:                       # pas de voix : au moins un bip
        print('  (voix impossible :', ex, ')', flush=True)
        try:
            import winsound
            winsound.MessageBeep(-1)
        except Exception:
            pass


def console_sans_selection():
    """un clic dans la console (« modification rapide ») FIGE le programme à son prochain affichage : désactivé"""
    try:
        h = k32.GetStdHandle(-10)
        m = wintypes.DWORD()
        if k32.GetConsoleMode(h, ctypes.byref(m)):
            k32.SetConsoleMode(h, (m.value | 0x80) & ~0x40)
    except Exception:
        pass


def journal(m):
    print(m, flush=True)
    try:
        os.makedirs(DOSSIER, exist_ok=True)
        with open(os.path.join(DOSSIER, 'journal.txt'), 'a', encoding='utf-8') as fh:
            fh.write(time.strftime('%H:%M:%S ') + m + '\n')
    except OSError:
        pass


def guide(pid, centre, rayon, attente=1.0, marche=6.0, camera=6.0, cycles=4, log=journal):
    p = Processus(pid)
    try:
        log(GUIDE)
        log(f'RETOURNE DANS LE JEU : départ dans 20 s… (centre {centre} m, rayon {rayon} m)')
        bip('depart')
        time.sleep(20 * attente)
        bip('long')
        time.sleep(2.5 * attente)                  # le temps d'entendre la consigne
        adrs = p.chercher(centre, rayon, log=log)
        vals = p.lire_f32(adrs)
        bip('mesure_ok')
        time.sleep(1.5 * attente)
        for c in range(cycles):
            bip('marche')
            time.sleep(marche * attente)
            bip('stop')
            time.sleep(1.5 * attente)
            adrs, vals, _ = filtrer(p, adrs, vals, mini=1.0)
            log(f'  cycle {c + 1} : {len(adrs)} ont bougé')
            if not len(adrs):
                log('AUCUNE position trouvée près du centre : le jeu utilise sans doute un autre repère -> à analyser')
                bip('rien')
                return None
            time.sleep(1.5 * attente)
            adrs, vals, _ = filtrer(p, adrs, vals, maxi=0.02)
            log(f'           {len(adrs)} restent fixes à l\'arrêt')
            if len(adrs) <= 6:
                break
        # caméra : ce qui bouge quand seule la caméra tourne
        avant = p.lire_f32(adrs)
        bip('camera')
        maxi = np.zeros(len(adrs))
        t_fin = time.time() + camera * attente
        while time.time() < t_fin:
            v = p.lire_f32(adrs)
            with np.errstate(invalid='ignore'):
                maxi = np.fmax(maxi, np.linalg.norm(v.astype(np.float64) - avant, axis=1))
            time.sleep(0.05)
        bip('stop')
        joueur = [int(a) for a, m in zip(adrs, maxi) if m < 0.05]
        camera_ = [int(a) for a, m in zip(adrs, maxi) if m >= 0.5]
        res = {'pid': pid, 'date': time.strftime('%Y-%m-%d %H:%M:%S'), 'centre': centre,
               'joueur': [hex(a) for a in joueur], 'camera': [hex(a) for a in camera_],
               'valeurs': {hex(int(a)): [float(x) for x in v] for a, v in zip(adrs, p.lire_f32(adrs))},
               'ecart_camera': {hex(int(a)): float(m) for a, m in zip(adrs, maxi)}}
        os.makedirs(DOSSIER, exist_ok=True)
        json.dump(res, open(RESULTAT, 'w', encoding='utf-8'), indent=1)
        sauver(adrs, p.lire_f32(adrs), pid, 'guide')
        log(f'joueur : {len(joueur)} adresse(s) ; caméra : {len(camera_)} adresse(s) -> {RESULTAT}')
        bip('fin')
        return res
    finally:
        p.fermer()


def suivre(pid, duree, log=print):
    res = json.load(open(RESULTAT, encoding='utf-8'))
    p = Processus(pid)
    try:
        j = [int(a, 16) for a in res['joueur'][:1]]
        c = [int(a, 16) for a in res['camera'][:1]]
        t_fin = time.time() + duree
        while time.time() < t_fin:
            v = p.lire_f32(j + c)
            txt = []
            if j:
                txt.append('joueur ' + ' '.join(f'{x:9.2f}' for x in v[0]))
            if c:
                cv = v[len(j)]
                txt.append('caméra ' + ' '.join(f'{x:9.2f}' for x in cv))
                if j:
                    d = v[0] - cv
                    n = float(np.linalg.norm(d)) or 1
                    txt.append(f'distance {n:5.2f} m, regard {d[0] / n:+.2f} {d[1] / n:+.2f} {d[2] / n:+.2f}')
            log(' | '.join(txt))
            time.sleep(0.25)
    finally:
        p.fermer()


def main(argv):
    priorite_basse()
    pid = None
    if '--pid' in argv:
        k = argv.index('--pid')
        pid = int(argv[k + 1])
        argv = argv[:k] + argv[k + 2:]
    cmd = argv[0] if argv else 'infos'
    if cmd == 'aide':
        print(__doc__)
        return
    pid = pid or trouver_pid()
    if not pid:
        print('Enshrouded n\'est pas lancé.')
        return
    if cmd == 'infos':
        p = Processus(pid)
        reg = list(p.regions())
        print(f'processus {pid} ouvert en lecture seule ; {len(reg)} zones, {sum(t for _, t in reg) / 2**30:.2f} Go')
        p.fermer()
    elif cmd == 'guide':
        console_sans_selection()
        nums = [float(x) for x in argv[1:]]
        centre = nums[:3] if len(nums) >= 3 else centre_defaut()
        rayon = nums[3] if len(nums) >= 4 else 120.0
        guide(pid, centre, rayon)
    elif cmd == 'cherche':
        nums = [float(x) for x in argv[1:]]
        centre = nums[:3] if len(nums) >= 3 else centre_defaut()
        rayon = nums[3] if len(nums) >= 4 else (nums[0] if len(nums) == 1 else 120.0)
        p = Processus(pid)
        print(f'recherche autour de {centre} (± {rayon} m)…')
        adrs = p.chercher(centre, rayon)
        sauver(adrs, p.lire_f32(adrs), pid)
        p.fermer()
    elif cmd in ('bouge', 'fixe', 'montre'):
        adrs, vals, pid0 = charger()
        if pid0 != pid:
            print('le jeu a été relancé : refaire « cherche »')
            return
        p = Processus(pid)
        if cmd == 'montre':
            n = int(argv[1]) if len(argv) > 1 else 20
            for a, v in zip(adrs[:n], p.lire_f32(adrs[:n])):
                print(hex(int(a)), ' '.join(f'{x:9.2f}' for x in v))
            print(len(adrs), 'candidat(s)')
        else:
            seuil = float(argv[1]) if len(argv) > 1 else (2.0 if cmd == 'bouge' else 0.02)
            a2, v2, _ = filtrer(p, adrs, vals, mini=seuil if cmd == 'bouge' else None,
                                maxi=seuil if cmd == 'fixe' else None)
            sauver(a2, v2, pid)
            print(f'{len(adrs)} -> {len(a2)} candidat(s)')
        p.fermer()
    elif cmd == 'camera':
        p = Processus(pid)
        adr = camera(p)
        if adr:
            t_fin = time.time() + (float(argv[1]) if len(argv) > 1 else 10)
            while time.time() < t_fin:
                c = lire_camera(p, adr)
                if c is None:
                    print('caméra perdue')
                    break
                print('pos', ' '.join(f'{x:8.2f}' for x in c['pos']), '| regard', ' '.join(f'{x:+.3f}' for x in c['regard']),
                      f'| angle vertical {2 * np.degrees(np.arctan(1 / c["p11"])):.1f}°', flush=True)
                time.sleep(0.5)
        p.fermer()
    elif cmd == 'suivre':
        suivre(pid, float(argv[1]) if len(argv) > 1 else 20)
    else:
        print(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
