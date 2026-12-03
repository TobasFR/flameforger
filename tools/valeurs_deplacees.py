r"""01/12 (leçon du jeu 27054636) : VALEURS DE MÉMOIRE DÉPLACÉES par une mise à jour du jeu.

La preuve statique de maj_profil.py ne prouve pas tout : les valeurs restantes (« non prouvées ») étaient gardées
telles quelles. Le 01/12, 8 d'entre elles avaient bougé (contrôleur +1600, gestionnaire d'entités +7168, …) : mod
inactif en monde, objets refusés. Ce module les retrouve EN COMPARANT LE CODE de l'ancien et du nouvel exe (lecture
seule de fichiers) :

1. fonctions qui utilisent la valeur (« failedConsumers » du rapport) : la fonction est retrouvée dans le nouvel exe
   (fenêtres de 16 octets identiques), puis la même instruction (octets autour identiques) -> nouvelle valeur ;
2. par le code autour : chaque endroit de l'ancien code où la valeur apparaît (7 octets avant, 6 après) est cherché
   dans le nouveau ; le nombre qui s'y trouve maintenant est compté. Un nombre nettement majoritaire et différent
   = valeur déplacée ; plusieurs à égalité = DÉPLACÉE MAIS AMBIGUË (à départager jeu lancé).

Les valeurs trouvées restent À VÉRIFIER JEU LANCÉ (tools/verifier_profil_jeu.py).
"""
import re
import struct
from collections import Counter

import numpy as np

AVANT, APRES = 7, 6          # octets de code comparés autour de la valeur
PETITE = 0x100               # en dessous : trop courant dans le code, pas de recherche par le code autour


class Exe:
    """fichier exe en mémoire : code exécutable, conversions rva <-> position, comptage rapide des nombres 32 bits"""
    def __init__(self, chemin):
        self.b = open(chemin, 'rb').read()
        pe = struct.unpack_from('<I', self.b, 0x3c)[0]
        n = struct.unpack_from('<H', self.b, pe + 6)[0]
        so = struct.unpack_from('<H', self.b, pe + 20)[0]
        self.sections = []
        for i in range(n):
            s = pe + 24 + so + 40 * i
            vs, va, rs, rp = struct.unpack_from('<IIII', self.b, s + 8)
            fl = struct.unpack_from('<I', self.b, s + 36)[0]
            self.sections.append((va, max(vs, rs), rp, rs, fl))
        self.code = b''.join(self.b[rp:rp + rs] for va, t, rp, rs, fl in self.sections if fl & 0x20000000)
        self._compte = None

    def rva_pos(self, rva):
        for va, t, rp, rs, fl in self.sections:
            if va <= rva < va + t:
                return rp + rva - va
        return None

    def pos_rva(self, o):
        for va, t, rp, rs, fl in self.sections:
            if rp <= o < rp + rs:
                return va + o - rp
        return None

    def compte(self, v):
        if self._compte is None:
            a = np.frombuffer(self.code, dtype=np.uint8)
            vals = [np.frombuffer(a[k:k + (len(a) - k) // 4 * 4].tobytes(), dtype='<u4') for k in range(4)]
            self._compte = np.unique(np.concatenate(vals), return_counts=True)
        u, c = self._compte
        i = np.searchsorted(u, v)
        return int(c[i]) if i < len(u) and u[i] == v else 0


def par_code_autour(A, B, v, limite=400):
    """Counter {valeur trouvée dans le nouveau code : nombre d'endroits}, nombre d'endroits dans l'ancien"""
    cle = struct.pack('<I', v)
    c, n, i = Counter(), 0, A.code.find(cle)
    while i != -1 and n < limite:
        if i >= AVANT:
            pre, suf = A.code[i - AVANT:i], A.code[i + 4:i + 4 + APRES]
            for m in re.finditer(re.escape(pre) + b'(....)' + re.escape(suf), B.code, re.S):
                c[struct.unpack('<I', m.group(1))[0]] += 1
            n += 1
        i = A.code.find(cle, i + 1)
    return c, n


def retrouver_fonction(A, B, rva, taille=0x400):
    """rva de la même fonction dans le nouvel exe (vote de fenêtres de 16 octets identiques) ou None"""
    po = A.rva_pos(rva)
    if po is None:
        return None
    votes = Counter()
    for d in range(0, taille, 16):
        w = A.b[po + d:po + d + 16]
        if len(w) < 16 or w.count(0xcc) > 4 or w.count(0) > 8:
            continue
        trouves = [m.start() for m in re.finditer(re.escape(w), B.b)]
        if len(trouves) > 3:
            continue
        for o in trouves:
            r = B.pos_rva(o)
            if r is not None:
                votes[r - d] += 1
    if not votes:
        return None
    (r, nb), *reste = votes.most_common(2)
    return r if nb >= 4 and (not reste or nb >= 3 * reste[0][1]) else None


def par_fonctions(A, B, v, consommateurs):
    """Counter {nouvelle valeur : nombre de fonctions} d'après les instructions qui utilisaient v"""
    cle, c = struct.pack('<I', v), Counter()
    for f in consommateurs:
        ins, proc = f.get('sourceInstructionRva'), f.get('sourceProcedureRva')
        if ins is None or proc is None:
            continue
        io = A.rva_pos(ins)
        k = A.b.find(cle, io, io + 15) if io is not None else -1
        nproc = retrouver_fonction(A, B, proc) if k != -1 else None
        if nproc is None:
            continue
        pre, suf = A.b[k - 8:k], A.b[k + 4:k + 8]
        ecart = k - A.rva_pos(proc)
        no = B.rva_pos(nproc)
        vus = [(abs(m.start() + 8 - ecart), struct.unpack('<I', m.group(1))[0])
               for m in re.finditer(re.escape(pre) + b'(....)' + re.escape(suf), B.b[no:no + 0x1000], re.S)]
        if vus:
            c[min(vus)[1]] += 1                      # l'endroit le plus proche de l'ancien dans la fonction
    return c


def analyser(A, B, chemin, v, consommateurs=()):
    """-> dict(chemin, avant, apres (ou None), statut, detail). statut : 'déplacée' (nouvelle valeur sûre),
    'ambiguë' (déplacée, plusieurs candidats), 'inchangée ?' (rien vu bouger : à vérifier jeu lancé quand même)"""
    r = {'chemin': chemin, 'avant': v, 'apres': None, 'statut': 'inchangée ?', 'detail': ''}
    if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < 2 ** 32:
        return r
    f = par_fonctions(A, B, v, consommateurs) if consommateurs else Counter()
    if f:
        (val, nb), *reste = f.most_common(2)
        if not reste or nb >= 2 * reste[0][1]:
            r['detail'] = f'fonctions qui l\'utilisent : {dict(f)}'
            if val != v:
                r.update(apres=val, statut='déplacée')
            return r
    if v < PETITE:
        r['detail'] = 'petite valeur : pas de comparaison du code autour'
        return r
    c, n = par_code_autour(A, B, v)
    garde = c.get(v, 0)
    autres = [(val, nb) for val, nb in c.most_common() if val != v]
    r['detail'] = f'{n} endroit(s) dans l\'ancien code ; retrouvés : {dict(c.most_common(5))}'
    if not autres or n < 2:
        return r
    val, nb = autres[0]
    second = autres[1][1] if len(autres) > 1 else 0
    if nb >= max(3, 0.2 * n) and nb >= 3 * max(garde, 1) and nb >= 3 * max(second, 1):
        r.update(apres=val, statut='déplacée')
    elif garde <= 0.3 * n and sum(x for _, x in autres) >= 0.5 * n:
        # l'ancienne valeur a presque disparu du code autour, mais plusieurs candidats (01/12 : registre des objets
        # 15904 -> 15984 / 15760 / 16336, départagé jeu lancé)
        r.update(statut='ambiguë', detail=r['detail'] + ' -> à départager jeu lancé')
    return r
