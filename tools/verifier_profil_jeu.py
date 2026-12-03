r"""01/12 (leçon du jeu 27054636) : CONTRÔLE D'UN PROFIL DU MOD SUR LE JEU LANCÉ, en LECTURE SEULE de la mémoire.

Refait, sans rien écrire ni verrouiller, les chemins que suit le moteur natif (kfc-runtime) avec les valeurs du
profil, et dit à quelle étape ça casse :
  1. propriétaires (resolve_engine_owners.cpp) : racine -> client -> contrôleur -> scène -> table des entités ;
  2. verrou d'écriture (lock_scene_access.cpp, resolve_registered_scene.cpp) : fil « GameServer », scène, mode ;
  3. file de commandes des objets (resolve_entity_command_queue.cpp) ;
  4. registre des objets (resolve_loaded_resource.cpp) : contexte actif -> registre -> service des ressources ;
  5. caméra du fantôme (memoire_jeu.lire_camera) : projection plausible.
À lancer jeu ouvert, MONDE CHARGÉ (pas au menu). Usage :
  py tools/verifier_profil_jeu.py [profil.json]      (défaut : profil installé qui correspond à l'exe du jeu)
Code de sortie 0 = tout concorde.
"""
import ctypes
import ctypes.wintypes as w
import glob
import hashlib
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILS = os.path.join(os.path.dirname(HERE), 'flameforger', 'paquet', 'flameforger', 'runtime', 'profiles',
                       'enshrouded', 'client')


class Jeu:
    def __init__(self):
        out = subprocess.check_output(['tasklist', '/fi', 'imagename eq enshrouded.exe', '/fo', 'csv', '/nh'],
                                      text=True)
        if 'enshrouded' not in out.lower():
            raise SystemExit('le jeu n\'est pas lancé')
        self.pid = int(out.split(',')[1].strip('"'))
        self.k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        self.k32.OpenProcess.restype = w.HANDLE
        self.k32.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                               ctypes.POINTER(ctypes.c_size_t)]
        self.h = self.k32.OpenProcess(0x0410, False, self.pid)       # QUERY_INFORMATION | VM_READ : lecture seule
        if not self.h:
            raise SystemExit('lecture de la mémoire du jeu refusée')
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.EnumProcessModulesEx.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), w.DWORD]
        psapi.GetModuleFileNameExW.argtypes = [w.HANDLE, w.HMODULE, w.LPWSTR, w.DWORD]
        mods, n = (w.HMODULE * 1)(), w.DWORD()
        psapi.EnumProcessModulesEx(self.h, mods, ctypes.sizeof(mods), ctypes.byref(n), 3)
        self.image = mods[0]
        nom = ctypes.create_unicode_buffer(1024)
        psapi.GetModuleFileNameExW(self.h, mods[0], nom, 1024)
        self.exe = nom.value

    def lire(self, adr, n):
        if not adr or adr < 0x10000:
            return None
        buf, lu = ctypes.create_string_buffer(n), ctypes.c_size_t()
        ok = self.k32.ReadProcessMemory(self.h, ctypes.c_void_p(adr), buf, n, ctypes.byref(lu))
        return buf.raw if ok else None

    def u(self, adr, n=8):
        b = self.lire(adr, n)
        return None if b is None else int.from_bytes(b, 'little')


class Echec(Exception):
    pass


def verifier(j, profil, dire=print):
    def etape(nom, ok, detail=''):
        dire(('  OK     ' if ok else '  ÉCHEC  ') + nom + (f'  ({detail})' if detail else ''))
        if not ok:
            raise Echec(nom)
    q = j.u
    im, o, e, wl = j.image, profil['ownerLayout'], profil['ecsReadLayout'], profil['ecsWriteLayout']

    dire('1. propriétaires')
    etape('racine', q(im + o['rootObjectRva']) == im + o['rootVtableRva'])
    client = q(im + o['rootObjectRva'] + o['clientPointerOffset'])
    etape('client', client and q(client) == im + o['clientVtableRva'])
    ctrl = q(client + o['controllerPointerOffset'])
    etape('contrôleur (controllerPointerOffset)', ctrl and q(ctrl) == im + o['controllerVtableRva'])
    etape('contrôleur -> client', q(ctrl + o['controllerClientBackPointerOffset']) == client)
    main = q(ctrl + o['controllerMainOwnerOffset'])
    etape('propriétaire principal', bool(main))
    scene = q(client + e['clientSceneOwnerOffset'])
    ent, cnt = q(scene + e['sceneEntriesPointerOffset']) if scene else None, q(scene + e['sceneEntriesCountOffset']) if scene else None
    etape('liste des scènes', cnt is not None and 0 < cnt <= e['maximumSceneEntries'], f'{cnt} scène(s) : monde chargé ?')
    prets = [ent + i * e['sceneEntryStride'] for i in range(cnt)
             if j.u(ent + i * e['sceneEntryStride'] + e['sceneEntryStateOffset'], 1) == e['sceneEntryReadyState']]
    etape('une scène prête', len(prets) == 1)
    ctx = q(prets[0] + e['sceneEntryContextOffset'])
    exe = q(ctx + e['mainExecutionOwnerOffset']) if ctx else None
    etape('exécution', bool(exe))
    reg, man = exe + e['executionRegistryOwnerOffset'], exe + e['executionEntityManagerOffset']
    etape('gestionnaire d\'entités (executionEntityManagerOffset)', q(man + e['entityManagerOwnerOffset']) == reg)
    n_ent = q(man + e['entityManagerCount'])
    etape('table des entités', n_ent and n_ent <= e['maximumEntities'] and q(man + e['entityManagerTable']))

    dire('2. verrou d\'écriture')
    n = j.u(im + wl['threadRegistryCountRva'], 2) or 0
    th = None
    for i in range(min(n, wl['threadRegistryCapacity'])):
        row = im + wl['threadRegistryEntriesRva'] + i * wl['threadRegistryEntryStride']
        pn, ln = q(row + wl['registryEntryNamePointerOffset']), q(row + wl['registryEntryNameLengthOffset'])
        if ln == len(wl['threadName']) and j.lire(pn, ln) == wl['threadName'].encode():
            th, hd = pn - wl['threadInlineNameOffset'], q(row + wl['registryEntryHandleOffset'])
    etape(f'fil {wl["threadName"]}', th is not None, f'{n} fils')
    etape('fil : nom, capacité, poignée', q(th + wl['threadNamePointerOffset']) == th + wl['threadInlineNameOffset']
          and q(th + wl['threadNameCapacityOffset']) == wl['threadNameCapacity'] and q(th + wl['threadHandleOffset']) == hd)
    etape('fil : fonction', q(th + wl['threadCallbackOffset']) == im + wl['threadCallbackRva'])
    sc = th - wl['sceneThreadOffset']
    etape('fil : scène = celle des propriétaires', sc == scene and q(th + wl['threadContextOffset']) == sc + wl['sceneContextOffset'])
    etape('scène en marche', j.u(scene + wl['sceneStateOffset'], 1) == wl['sceneRunningState'])
    etape('mode d\'exécution (executionModeOffset)', j.u(exe + wl['executionModeOffset'], 1) == wl['executionAuthorityMode'])
    suivi = man + wl['changeTrackerContextOffset']
    etape('contexte de suivi', q(suivi + wl['changeTrackerManagerOffset']) == man)
    etape('octets de la fonction de suivi', (j.lire(im + wl['changeTrackerRva'], 33) or b'').hex() == wl['changeTrackerBytes'][:66])

    dire('3. file de commandes des objets')
    L = profil['entityCommandQueueLayout']
    tr, tc = q(man + L['taskRecordsOffset']), q(man + L['taskCountOffset'])
    qr, qc = q(man + L['queueRecordsOffset']), q(man + L['queueCountOffset'])
    etape('tâches / files', tc and tc == qc and tc <= 256 and tr and qr and tr % 8 == 0 and qr % 64 == 0, f'{tc} / {qc}')
    etape('aucun suivi actif', j.u(man + L['activeTrackingContextsOffset'], 4) == 0)
    compteur = man + L['entityIdCounterOffset']
    for i in range(qc):
        lien = j.lire(tr + i * L['taskRecordStride'], 24); tete = j.lire(qr + i * 64, 64)
        ok = (lien and tete and struct.unpack('<QQQ', lien) == (man, qr + i * 64, suivi)
              and struct.unpack_from('<Q', tete, 24)[0] == L['bufferCapacity'] and tete[0x2c] == 0
              and struct.unpack_from('<Q', tete, 0x38)[0] == compteur)
        if not ok:
            etape(f'file {i} (taskRecordStride / entête)', False)
    etape(f'{qc} files cohérentes', True)
    sp = profil.get('buildingPropSpawnLayout', {})
    if sp:
        dire(f"   (pose d'objets : sourceEntityIdsOffset = {sp.get('sourceEntityIdsOffset')} contrôlé par le code, "
             'voir maj_profil / valeurs_deplacees)')

    dire('4. registre des objets')
    r = profil['resourceLayout']
    actif = q(main + r['mainActiveContextOffset'])
    etape('contexte actif (mainActiveContextOffset)', bool(actif))
    registre = q(actif + r['contextItemRegistryOffset'])
    service = q(registre + r['itemRegistryServiceOffset']) if registre else None
    etape('registre -> service des ressources (contextItemRegistryOffset)', bool(service) and
          q(service + r['resourceServiceIdCallbackOffset']) == im + r['resourceServiceIdCallbackRva'] and
          q(service + r['resourceServiceHandleCallbackOffset']) == im + r['resourceServiceHandleCallbackRva'])
    etape('registre : poignée et ressource', bool(j.u(registre + r['itemRegistryHandleOffset'], 4)) and
          bool(q(registre + r['itemRegistryResourcePointerOffset'])))


def camera(j, dire=print):
    dire('5. caméra du fantôme')
    sys.path.insert(0, HERE)
    import memoire_jeu as mj
    p = mj.Processus(j.pid)
    adr = mj.camera(p, log=lambda m: None)
    c = mj.lire_camera(p, adr) if adr else None
    if not c:
        dire('  ÉCHEC  caméra introuvable (monde chargé, personnage visible ?)')
        return False
    ok = 0.2 < c['p00'] < c['p11'] < 5          # écran plus large que haut : P00 < P11
    dire(('  OK     ' if ok else '  ÉCHEC  ') + f"projection P00 {c['p00']:.3f} P11 {c['p11']:.3f} "
         f"(rapport {c['p11'] / c['p00']:.2f})" + ('' if ok else ' : fantôme déformé -> voir memoire_jeu.lire_camera'))
    return ok


def profil_installe(exe):
    h = hashlib.sha256(open(exe, 'rb').read()).hexdigest()
    for f in glob.glob(os.path.join(PROFILS, '*.json')):
        if json.load(open(f, encoding='utf-8'))['image']['sha256'] == h:
            return f
    raise SystemExit(f'aucun profil pour cet exe (sha256 {h[:16]}…) : py tools/maj_profil.py')


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    j = Jeu()
    chemin = sys.argv[1] if len(sys.argv) > 1 else profil_installe(j.exe)
    profil = json.load(open(chemin, encoding='utf-8'))
    print(f'jeu {j.pid}, profil {os.path.basename(chemin)}')
    ok = True
    try:
        verifier(j, profil)
    except Echec as x:
        ok = False
        print(f'-> CASSE à « {x} » : valeur du profil déplacée (voir a_verifier_jeu_lance.json de maj_profil)')
    except (TypeError, KeyError) as x:
        ok = False
        print(f'-> lecture impossible ({x!r}) : monde pas chargé ou valeur déplacée')
    ok = camera(j) and ok
    print('TOUT CONCORDE' if ok else 'À CORRIGER')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
