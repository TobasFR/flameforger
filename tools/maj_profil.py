r"""01/12 (demande : « on doit être prêt dès qu'il y a une mise à jour ») : PROFIL DU MOD POUR UNE NOUVELLE VERSION DU JEU.

Le mod (kfc-runtime.dll, moteur hérité de ShroudForge) ne marche qu'avec un « profil » par version exacte de
enshrouded.exe (adresses du moteur). Après une mise à jour du jeu, ce script prépare le profil de la nouvelle
version en suivant la procédure de ShroudForge (flameforger/source/.agents/skills/runtime/create-profile-client) :
copie COMPLÈTE du dernier profil, seules changent l'identité de l'exe et les valeurs PROUVÉES une à une.

1. ancien exe = copie gardée par le mod (<jeu>\flameforger\cache\game-profile-discovery\<sha256>.exe, faite à chaque
   partie lancée avec un profil connu) ; nouvel exe = celui du jeu (LECTURE SEULE) ; base = dernier profil client ;
2. kfc-runtime-profile-rebase-report (outil de ShroudForge, compilé ici) : preuve statique (procédures identiques une
   fois les déplacements d'adresses ignorés) -> valeurs prouvées appliquées ;
3. contrats de service (ex. ecs::GameSettings) : métadonnées / case du registre par le NOM du type (réflexion du jeu),
   système qui le modifie par le NOM du système (descripteurs) ; contrôlé sur l'ancien exe d'abord ;
4. adresse de diagnostic (systemDependencyLayout/recordBuilderRva) : candidat du rapport ;
5. octets de garde (changeTrackerBytes) relus dans le nouvel exe ;
6. fonctions des PIÈCES DE TOIT retrouvées (code identique hors déplacements) -> écrites dans le profil
   (section flameforgerSnappingLayout, 04/12 : plus de recompilation de kfc-runtime) ;
7. valeurs de mémoire non prouvées statiquement (même valeur qu'avant) : listées, À VÉRIFIER JEU LANCÉ
   (dev/profiles/capture/verify_live_profile_fields.py, lecture seule).

Sortie : flameforger/profils_maj/<build>/ (<build>.json = profil candidat, BILAN.md). Rien n'est installé : copier
le profil dans flameforger/paquet/flameforger/runtime/profiles/enshrouded/client/ après vérification.
Usage : py tools/maj_profil.py            (python avec capstone : pip install capstone==5.0.7)
"""
import copy
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(HERE)
FF = os.path.join(RACINE, 'flameforger')
SOURCE = os.path.join(FF, 'source')
PROFILS = os.path.join(FF, 'paquet', 'flameforger', 'runtime', 'profiles', 'enshrouded', 'client')
SORTIES = os.path.join(FF, 'profils_maj')
INSPECTION = os.path.join(SOURCE, 'modules', 'runtime-diagnostics', 'diagnostics-jobs', 'game_inspection')
OUTIL = os.path.join(SOURCE, 'build', 'native-runtime', 'tools', 'kfc-runtime-profile-rebase-report.exe')
CMAKE = r'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
APPID = '1203620'
# fonctions du jeu appelées par snapping_boxes.cpp (adresse dans l'exe du profil de base, taille contrôlée)
SNAPPING = os.path.join(SOURCE, 'modules', 'game-runtime', 'native', 'ecs', 'snapping_boxes.cpp')


CLES_TOIT = {'AJOUT': 'add', 'RETRAIT': 'remove', 'NOTE': 'note'}


def toit_base(base=None, build_base=None):
    """04/12 : d'abord la section « flameforgerSnappingLayout » du profil de base (le toit vit maintenant dans le
    profil : une mise à jour du jeu = un nouveau JSON, sans recompiler la DLL) ; sinon (anciens profils) :
    02/12 : adresses de la DERNIÈRE ligne VERSIONS de snapping_boxes.cpp (= version de base)"""
    if base and 'flameforgerSnappingLayout' in base:
        t = base['flameforgerSnappingLayout']
        return int(t.get('build') or build_base or 0), {k: (t[c]['rva'], t[c]['size']) for k, c in CLES_TOIT.items()}
    lignes = re.findall(r'\{(\d+),\s*\{(0x[0-9a-f]+),\s*(0x[0-9a-f]+),[^}]*\},\s*\{(0x[0-9a-f]+),\s*(0x[0-9a-f]+),'
                        r'[^}]*\},\s*\{(0x[0-9a-f]+),\s*(0x[0-9a-f]+),', open(SNAPPING, encoding='utf-8').read())
    b, a, ta_, r, tr, n, tn_ = max(lignes, key=lambda l: int(l[0]))
    return int(b), {'AJOUT': (int(a, 16), int(ta_, 16)), 'RETRAIT': (int(r, 16), int(tr, 16)),
                    'NOTE': (int(n, 16), int(tn_, 16))}
# seules adresses non prouvées acceptées depuis le candidat du rapport : diagnostic, jamais appelées par le mod
DIAGNOSTIC = {'/systemDependencyLayout/recordBuilderRva'}


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def fnv64(b):
    h = 0xcbf29ce484222325
    for x in b:
        h = ((h ^ x) * 0x100000001b3) & 0xffffffffffffffff
    return h


def build_steam(jeu):
    for d in (os.path.join(jeu, '..', '..'),):
        p = os.path.join(d, f'appmanifest_{APPID}.acf')
        if os.path.isfile(p):
            m = re.search(r'"buildid"\s+"(\d+)"', open(p, encoding='utf-8', errors='replace').read())
            if m:
                return m.group(1)
    return None


def pointeur(o, chemin):
    for k in chemin.strip('/').split('/'):
        o = o[int(k)] if isinstance(o, list) else o[k]
    return o


def poser(o, chemin, v):
    ks = chemin.strip('/').split('/')
    for k in ks[:-1]:
        o = o[int(k)] if isinstance(o, list) else o[k]
    o[int(ks[-1]) if isinstance(o, list) else ks[-1]] = v


def outils_inspection():
    sys.path[:0] = [os.path.join(INSPECTION, 'inspect'), INSPECTION]
    from read_pe_image import PE
    from extract_executable_reflection import extract
    import discover_executable_functions as dfn
    import read_system_descriptors as rsd
    return PE, extract, dfn, rsd


def normaliser(pe, rva, taille):
    """octets de la procédure, déplacements RIP / sauts relatifs vers l'extérieur remplacés par None"""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    code = bytearray(pe.read(rva, taille))
    masque = [False] * taille
    for ins in md.disasm(bytes(code), rva):
        o = ins.address - rva
        for op in ins.operands:
            if op.type == capstone.x86.X86_OP_MEM and op.mem.base == capstone.x86.X86_REG_RIP:
                for i in range(ins.disp_offset, ins.disp_offset + 4):
                    masque[o + i] = True
        if ins.group(capstone.CS_GRP_CALL) or ins.group(capstone.CS_GRP_JUMP):
            if ins.operands and ins.operands[0].type == capstone.x86.X86_OP_IMM:
                cible = ins.operands[0].imm
                if not rva <= cible < rva + taille and ins.imm_size == 4:
                    for i in range(ins.imm_offset, ins.imm_offset + 4):
                        masque[o + i] = True
    return [None if m else b for b, m in zip(code, masque)]


def chercher_procedure(pe_ancien, pe_nouveau, rva, taille):
    """-> [rva] du nouvel exe dont le code = celui de l'ancien (hors déplacements)"""
    motif = normaliser(pe_ancien, rva, taille)
    rx = b''.join(b'.' if b is None else re.escape(bytes([b])) for b in motif)
    trouves = []
    for s in pe_nouveau.sections:
        if not s['flags'] & 0x20000000:
            continue
        debut = s['rva']
        zone = pe_nouveau.read(debut, min(s['size'], s['rawSize']))
        for m in re.finditer(rx, zone, re.S):
            cand = debut + m.start()
            if normaliser(pe_nouveau, cand, taille) == motif:
                trouves.append(cand)
    return trouves


def main():
    import chemins
    jeu = chemins.JEU
    nouveau = os.path.join(jeu, 'enshrouded.exe')
    sha_n = sha256(nouveau)
    bases = sorted((f for f in os.listdir(PROFILS) if re.fullmatch(r'\d+\.json', f)), key=lambda f: int(f[:-5]))
    for f in bases:
        if json.load(open(os.path.join(PROFILS, f), encoding='utf-8'))['image']['sha256'] == sha_n:
            print(f'profil déjà présent pour ce jeu : {f}')
            return 0
    base_f = os.path.join(PROFILS, bases[-1])
    base = json.load(open(base_f, encoding='utf-8'))
    sha_base_avant = sha256(base_f)
    ancien = os.path.join(jeu, 'flameforger', 'cache', 'game-profile-discovery', base['image']['sha256'] + '.exe')
    if not os.path.isfile(ancien):
        print(f'ancien exe introuvable ({ancien}) : impossible de comparer')
        return 1
    build = build_steam(jeu) or sha_n[:12]
    out = os.path.join(SORTIES, build)
    os.makedirs(out, exist_ok=True)
    bilan = [f'# Profil client {build} (préparé par tools/maj_profil.py)', '',
             f'- base : {os.path.basename(base_f)} (sha256 fichier {sha_base_avant[:16]}…)',
             f'- ancien exe : {base["image"]["sha256"][:16]}… ; nouvel exe : {sha_n[:16]}…', '']

    # 2. preuve statique
    if not os.path.isfile(OUTIL):
        subprocess.run([CMAKE, '--build', os.path.join(SOURCE, 'build', 'native-runtime'), '--config', 'Release',
                        '--target', 'kfc-runtime-profile-rebase-report'], check=True)
    rapport = os.path.join(out, 'rapport.json')
    if not os.path.isfile(rapport):
        r = subprocess.run([OUTIL, ancien, nouveau, base_f, f'enshrouded-client-{build}', rapport],
                           capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip())
    rap = json.load(open(rapport, encoding='utf-8'))
    ev, cible = rap['evidence'], rap['target']
    prof = copy.deepcopy(base)
    prof['id'] = f'enshrouded-client-{build}'
    prof['image'] = {'sha256': cible['sha256'], 'size': cible['size'], 'timestamp': cible['timestamp']}
    changes = []
    for f in ev['fields']:
        if pointeur(prof, f['path']) != f['before']:
            raise SystemExit(f"valeur de base inattendue {f['path']}")
        poser(prof, f['path'], f['after'])
        if f['before'] != f['after']:
            changes.append((f['path'], f['before'], f['after'], 'preuve statique (procédures identiques)'))
    bilan.append(f"- preuve statique : {len(ev['fields'])} valeurs prouvées, dont {len(changes)} changées")

    # 3. contrats de service (par nom) ; 4. diagnostic ; 5. octets de garde ; 6. pièces de toit
    PE, extract, dfn, rsd = outils_inspection()
    pa, pn = PE(ancien), PE(nouveau)
    ra, rn = extract(pa), extract(pn)
    ta = {t['qualifiedName']: t for t in (ra['types'] if isinstance(ra, dict) else ra)}
    tn = {t['qualifiedName']: t for t in (rn['types'] if isinstance(rn, dict) else rn)}
    sa = rsd.discover(pa, dfn.discover(pa, ra, progress=lambda *a, **k: None))
    sn = {s['name']: s for s in rsd.discover(pn, dfn.discover(pn, rn, progress=lambda *a, **k: None))}
    # ADRESSES (…Rva) sans preuve : bloquant ; décalages de mémoire : vérifiés jeu lancé (étape 7)
    non_resolus = {u['path'] for u in ev['unresolved'] if u.get('path', '').endswith('Rva')}
    # 02/12 (jeu 27063612) : l'outil peut avoir DÉJÀ prouvé ces adresses (appliquées plus haut dans prof) -> les
    # contrôles portent sur le contrat de BASE ; par nom = 2e preuve, qui doit concorder avec la 1re.
    deja = {f['path']: f['after'] for f in ev['fields']}
    for i, c in enumerate(prof.get('serviceLayout', {}).get('contracts', [])):
        c = dict(c, **base['serviceLayout']['contracts'][i])          # valeurs de base pour les contrôles
        c_prof = prof['serviceLayout']['contracts'][i]
        t_a, t_n = ta[c['qualifiedType']], tn.get(c['qualifiedType'])
        if (t_a['metadataRva'], t_a['registrySlotRva']) != (c['metadataRva'], c['registrySlotRva']):
            raise SystemExit(f"{c['key']} : la réflexion ne retrouve pas la base")
        if not t_n or (t_n['size'], t_n['qualifiedHash']) != (c['size'], c['qualifiedHash']):
            raise SystemExit(f"{c['key']} : type changé de taille / d'empreinte")
        sys_a = [s for s in sa if s['descriptorRva'] == c['mutableSystemDescriptorRva'] and s['functionRva'] == c['mutableSystemFunctionRva']]
        if len(sys_a) != 1 or sys_a[0]['name'] not in sn or sn[sys_a[0]['name']]['dependencySlots'] != sys_a[0]['dependencySlots']:
            raise SystemExit(f"{c['key']} : système modificateur pas retrouvé")
        s_n = sn[sys_a[0]['name']]
        for k, v in (('metadataRva', t_n['metadataRva']), ('registrySlotRva', t_n['registrySlotRva']),
                     ('mutableSystemDescriptorRva', s_n['descriptorRva']), ('mutableSystemFunctionRva', s_n['functionRva'])):
            p = f'/serviceLayout/contracts/{i}/{k}'
            if p in deja:
                if deja[p] != v:
                    raise SystemExit(f'{p} : preuve statique {deja[p]} et preuve par nom {v} en désaccord')
            else:
                changes.append((p, c[k], v, f"par nom : type {c['qualifiedType']} / système {sys_a[0]['name']} (dépendances identiques)"))
            c_prof[k] = v
            non_resolus.discard(p)
    for u in ev['unresolved'] + ev.get('codeRelationFailures', []):
        p = u.get('path')
        if p in DIAGNOSTIC and u.get('targetRva'):
            changes.append((p, pointeur(prof, p), u['targetRva'], 'candidat du rapport (diagnostic seulement)'))
            poser(prof, p, u['targetRva'])
            non_resolus.discard(p)
    if non_resolus:
        bilan.append(f'- ⚠ ADRESSES NON PROUVÉES : {sorted(non_resolus)}')
    ew = prof.get('ecsWriteLayout', {})
    if 'changeTrackerBytes' in ew:
        n = len(ew['changeTrackerBytes']) // 2
        ancien_o = pa.read(base['ecsWriteLayout']['changeTrackerRva'], n).hex()
        if ancien_o != base['ecsWriteLayout']['changeTrackerBytes']:
            raise SystemExit('octets de garde de base incohérents')
        ew['changeTrackerBytes'] = pn.read(ew['changeTrackerRva'], n).hex()
        changes.append(('/ecsWriteLayout/changeTrackerBytes', ancien_o[:16] + '…', ew['changeTrackerBytes'][:16] + '…',
                        'relus à la nouvelle adresse'))
    toit = {}
    build_toit, TOIT = toit_base(base, os.path.basename(base_f)[:-5])
    if str(build_toit) != os.path.basename(base_f)[:-5]:
        bilan.append(f'- ⚠ pièces de toit : dernière ligne VERSIONS = {build_toit}, profil de base = {os.path.basename(base_f)}')
    for nom, (rva, taille) in TOIT.items():
        r = chercher_procedure(pa, pn, rva, taille)
        toit[nom] = r
        bilan.append(f'- pièces de toit {nom} 0x{rva:x} -> ' + (f'0x{r[0]:x} (taille 0x{taille:x}, fnv 0x{fnv64(pn.read(r[0], taille)):016x})'
                                                             if len(r) == 1 else f'⚠ {len(r)} candidats'))
    # 04/12 : toit écrit DANS le profil (lu par la DLL, empreintes contrôlées avant chaque appel) -> plus besoin
    # d'ajouter une ligne à snapping_boxes.cpp ni de recompiler kfc-runtime
    prof.pop('flameforgerSnappingLayout', None)
    if all(len(v) == 1 for v in toit.values()):
        prof['flameforgerSnappingLayout'] = {'build': int(build) if str(build).isdigit() else 0, **{
            CLES_TOIT[nom]: {'rva': toit[nom][0], 'size': TOIT[nom][1],
                             'fnv': f'{fnv64(pn.read(toit[nom][0], TOIT[nom][1])):016x}'} for nom in TOIT}}
        bilan.append('- pièces de toit écrites dans le profil (flameforgerSnappingLayout) : pas de recompilation')
    else:
        bilan.append('- ⚠ pièces de toit NON écrites dans le profil (candidats ambigus) : toit inactif pour ce jeu')
    # 7. mémoire à vérifier jeu lancé
    # 01/12 : ces valeurs ne sont PAS forcément inchangées (8 avaient bougé avec le jeu 27054636) -> comparaison du
    # code ancien / nouveau (tools/valeurs_deplacees.py, ~4 min) ; les déplacées sûres sont appliquées.
    import valeurs_deplacees as vd
    consommateurs = {}
    for u in ev.get('layoutProof', {}).get('unresolved', []) + ev['unresolved']:
        if 'path' in u and not u['path'].endswith('Rva'):
            consommateurs.setdefault(u['path'], []).extend(u.get('failedConsumers', []))
    vivant = set(consommateurs)
    A_, B_ = vd.Exe(ancien), vd.Exe(nouveau)
    analyses = []
    for p in sorted(vivant):
        r = vd.analyser(A_, B_, p, pointeur(prof, p), consommateurs[p])
        analyses.append(r)
        if r['statut'] == 'déplacée':
            changes.append((p, r['avant'], r['apres'], f"DÉPLACÉE (code comparé : {r['detail']}) — à vérifier jeu lancé"))
            poser(prof, p, r['apres'])
    ambigues = [r for r in analyses if r['statut'] == 'ambiguë']
    bilan.append(f'- valeurs de mémoire non prouvées statiquement : {len(vivant)} ; code comparé : '
                 f"{sum(r['statut'] == 'déplacée' for r in analyses)} DÉPLACÉE(S) corrigée(s), {len(ambigues)} AMBIGUË(S)")
    for r in ambigues:
        bilan.append(f"  ⚠ AMBIGUË, à départager JEU LANCÉ : `{r['chemin']}` = {r['avant']} ({r['detail']})")
    bilan.append('- PUIS JEU LANCÉ, monde chargé : py tools/verifier_profil_jeu.py flameforger/profils_maj/'
                 f'{build}/{build}.json (lecture seule) avant tout collage')
    json.dump(analyses, open(os.path.join(out, 'a_verifier_jeu_lance.json'), 'w', encoding='utf-8'), indent=1,
              ensure_ascii=False)
    bilan += ['', '## Valeurs changées', ''] + [f'- `{p}` : {a} -> {b} ({pourquoi})' for p, a, b, pourquoi in changes]
    json.dump(prof, open(os.path.join(out, f'{build}.json'), 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
    open(os.path.join(out, 'BILAN.md'), 'w', encoding='utf-8').write('\n'.join(bilan) + '\n')
    json.dump({k: [hex(x) for x in v] for k, v in toit.items()}, open(os.path.join(out, 'toit.json'), 'w'), indent=1)
    if sha256(base_f) != sha_base_avant:
        raise SystemExit('le profil de base a changé pendant le travail !')
    print('\n'.join(bilan))
    return 0 if not non_resolus and all(len(v) == 1 for v in toit.values()) else 2


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.path.insert(0, HERE)
    sys.exit(main())
