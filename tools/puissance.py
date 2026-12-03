"""01/12 (demande : « on peut accélérer mais si la personne n'a pas un bon PC ça pourra pas s'accélérer, ça pourrait
se faire en fonction du PC de la personne sans faire beuguer le PC ? ») : la préparation des données du jeu
s'adapte à la PUISSANCE DU PC, sans gêner le jeu.

- nombre de travailleurs = cœurs du PC moins une RÉSERVE laissée au jeu et à Windows (la moitié des cœurs, au
  moins 2), limité par la MÉMOIRE LIBRE (~300 Mo par travailleur, 1,5 Go toujours laissés libres) ; 1 au minimum :
  un petit PC fait comme avant (un seul cœur), un gros PC va plusieurs fois plus vite ;
- tout tourne en PRIORITÉ BASSE (processus « inférieure à la normale ») : Windows sert d'abord le jeu, la
  préparation prend seulement ce qui reste ;
- fichiers tout juste extraits lus d'abord en parallèle (maj_icones.prechauffer, fils) : au 1er lancement,
  l'antivirus vérifie chaque fichier tout juste extrait, c'est surtout de l'attente (mesuré 01/12 : 12 269 gabarits lus un par un 51 s, en parallèle < 2 s).
"""
import ctypes
import os

MO_PAR_TRAVAILLEUR = 300
MO_RESERVE = 1500
# Windows : priorité des processus lancés (kfc-parser, dessin des icônes)
BASSE = getattr(__import__('subprocess'), 'BELOW_NORMAL_PRIORITY_CLASS', 0x4000)
SANS_FENETRE = getattr(__import__('subprocess'), 'CREATE_NO_WINDOW', 0x08000000)


def coeurs():
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def memoire_libre_mo():
    """Mo de mémoire physique libre (None si inconnu)"""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    try:
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullAvailPhys // (1024 * 1024)
    except Exception:
        pass
    return None


def travailleurs(n_coeurs=None, libre_mo=None, maxi=8):
    """nombre de travailleurs EN CALCUL (processus) adapté au PC : 1 sur un petit PC, jusqu'à `maxi`"""
    n = n_coeurs or coeurs()
    reserve = max(2, n // 2)                    # le jeu et Windows gardent au moins la moitié des cœurs
    t = n - reserve
    libre = memoire_libre_mo() if libre_mo is None else libre_mo
    if libre is not None:
        t = min(t, (libre - MO_RESERVE) // MO_PAR_TRAVAILLEUR)
    return int(max(1, min(maxi, t)))


def fils_lecture(n_coeurs=None):
    """nombre de fils pour LIRE des fichiers (surtout de l'attente disque / antivirus : peu de calcul)"""
    return max(2, min(8, (n_coeurs or coeurs())))


def priorite_basse():
    """met le FIL appelant en priorité basse (la préparation tourne dans un fil du compagnon)"""
    try:
        k = ctypes.windll.kernel32
        k.SetThreadPriority(k.GetCurrentThread(), -1)        # THREAD_PRIORITY_BELOW_NORMAL
    except Exception:
        pass


if __name__ == '__main__':
    print(f'{coeurs()} cœurs, {memoire_libre_mo()} Mo libres -> {travailleurs()} travailleur(s), '
          f'{fils_lecture()} fils de lecture')
