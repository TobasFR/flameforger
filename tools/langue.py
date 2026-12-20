"""Langue de l'interface (26/11 : « commence par l'anglais »).

Principe : les textes restent écrits EN FRANÇAIS dans le code ; ils sont traduits AU MOMENT DE L'AFFICHAGE, en
passant par l'interpréteur Tcl de chaque fenêtre Tk (installer() enveloppe Tk().tk). Tout texte envoyé à Tk
(boutons, étiquettes, bulles, titres, messages, listes…) est cherché dans tools/data/langues/<langue>.json :
  1. texte exact ;
  2. modèle d'un f-string (« Coffre « {0} » pris ({1} objet(s)) ») : parties variables traduites à leur tour ;
  3. sinon découpé (lignes, « — », « ; ») et chaque morceau traduit ; ce qui reste inconnu reste en français.
Ce que le code relit (cget('text'), get…) est RETRADUIT en français : le code compare toujours au français.
Catalogue : py tools/langue.py --catalogue  (textes français du code -> analyse/tmp/langue_catalogue.json ;
--manquants en : ceux qui n'ont pas encore de traduction).
Choix : compagnon/langue.json {"langue": "fr" | "en" | "de"…} (⚙ Paramètres, 15 langues = celles du jeu) ;
absent : langue de Windows (sinon en). Texte pas encore traduit : anglais. Noms du jeu : <code>_jeu.json
(tools/noms_jeu_langues.py). Appliqué au démarrage de l'appli.
"""
import json
import os
import re
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSSIER = os.path.join(RACINE, 'tools', 'data', 'langues')
CHOIX = os.path.join(RACINE, 'compagnon', 'langue.json')
# les 15 langues du jeu (28/11) ; noms dans leur propre langue (menu ⚙ Paramètres)
LANGUES = {'fr': 'Français', 'en': 'English', 'de': 'Deutsch', 'es': 'Español', 'it': 'Italiano', 'pl': 'Polski',
           'pt_br': 'Português (Brasil)', 'ru': 'Русский', 'uk': 'Українська', 'tr': 'Türkçe', 'ja': '日本語',
           'ko': '한국어', 'zh_cn': '简体中文', 'zh_tw': '繁體中文', 'th': 'ไทย'}
# langue principale de Windows (LANGID & 0x3FF) -> code ; chinois : 0x0804 / 0x1004 simplifié, sinon traditionnel
_WINDOWS = {0x0C: 'fr', 0x09: 'en', 0x07: 'de', 0x0A: 'es', 0x10: 'it', 0x15: 'pl', 0x16: 'pt_br', 0x19: 'ru',
            0x22: 'uk', 0x1F: 'tr', 0x11: 'ja', 0x12: 'ko', 0x1E: 'th'}
# fichiers dont les textes sont montrés à l'écran (les autres : outils en ligne de commande, essais)
FICHIERS_UI = ('compagnon', 'en_jeu', 'moteur', 'fenetre_inventaire', 'fantome', 'copier', 'fenetre_ressources',
               'menu_jeu', 'menage', 'fabrication_en_jeu', 'ressources', 'regrouper', 'niveaux',
               'vers_flameforger', 'memoire_jeu', 'theme_enshrouded', 'aide_touches', 'carte_base', 'inventaire',
               'plans', 'version_jeu', 'batir', 'vue3d', 'fantome_rendu', 'vers_shroudforge', 'capture_directe', 'maj_icones', 'fenetre_coffres',
               'suivis_en_jeu', 'stock_direct', 'installation_mod', 'fonctions', 'tri_en_jeu', 'pinceau_terrain')

_langue = None
_table = {}
_inverse = {}
_modeles = []          # (regex, texte traduit avec {0} {1}…)
_cache = {}
_SEP = re.compile(r'(\n| — | ; | : |\. | {3,}|, )')     # « , » : bilans du mod (« 0 morceaux écrits, 1 / 1 … »)

_net = {}
_LETTRE = re.compile(r'[A-Za-zÀ-ÿ]{2}')


def langue_windows():
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if (lid & 0x3FF) == 0x04:
            return 'zh_cn' if lid in (0x0804, 0x1004) else 'zh_tw'
        return _WINDOWS.get(lid & 0x3FF, 'en')
    except Exception:
        return 'fr'


def langue():
    global _langue
    if _langue is None:
        try:
            _langue = json.load(open(CHOIX, encoding='utf-8')).get('langue')
        except (OSError, ValueError):
            _langue = None
        if os.environ.get('COMPAGNON_LANGUE'):
            _langue = os.environ['COMPAGNON_LANGUE']
        if _langue not in LANGUES:
            _langue = langue_windows()
        charger(_langue)
    return _langue


def choisir(code):
    """enregistre la langue (prise en compte au prochain démarrage de l'appli)"""
    os.makedirs(os.path.dirname(CHOIX), exist_ok=True)
    with open(CHOIX + '.tmp', 'w', encoding='utf-8') as f:
        json.dump({'langue': code}, f)
    os.replace(CHOIX + '.tmp', CHOIX)


def _regex(modele):
    """« Coffre « {0} » pris » -> regex ; les {0} sont des groupes (non gourmands)"""
    morceaux = re.split(r'\{\d+\}', modele)
    # une partie variable ne contient pas « , » hors parenthèses (sinon « 0 morceaux écrits, 1 / 1 objet(s)… » serait
    # pris en entier par « {0} / {1} objet(s) déplacé(s) ») : la découpe traduit alors chaque morceau
    # (entre parenthèses dans le modèle, « ({1}) », tout est permis) ; partie vide permise (« …posée(s){2} »)
    groupe = r'((?:\((?:[^()]|\([^()]*\))*\)|\[[^\]]*\]|[^(\[,]|,(?! ))*?)'
    rx = re.escape(morceaux[0])
    for i, m in enumerate(morceaux[1:]):
        libre = morceaux[i].endswith('(') and m.startswith(')')
        rx += (r'(.*?)' if libre else groupe) + re.escape(m)
    return re.compile('^' + rx + '$', re.S)


def charger(code):
    global _table, _inverse, _modeles, _net
    _table, _inverse, _modeles, _net = {}, {}, [], {}
    _cache.clear()
    if code == 'fr':
        return
    d = {}
    # ordre : anglais (repli des textes pas encore traduits), noms officiels du jeu, puis la langue (gagne toujours)
    for nom in (['en'] if code != 'en' else []) + [code + '_jeu', code]:
        try:
            d.update(json.load(open(os.path.join(DOSSIER, nom + '.json'), encoding='utf-8')))
        except (OSError, ValueError):
            pass
    for fr, tr in d.items():
        if not tr or fr.startswith('_'):
            continue
        if re.search(r'\{\d+\}', fr):
            _modeles.append((_regex(fr), tr, len(fr)))
        else:
            _table[fr] = tr
            _inverse.setdefault(tr, fr)
            if fr.strip():
                _net.setdefault(fr.strip(), tr.strip())
    _modeles.sort(key=lambda m: -m[2])          # les plus longs (plus précis) d'abord


def tr(texte):
    """texte français -> texte dans la langue choisie (inchangé si inconnu ou si français)"""
    if langue() == 'fr' or not isinstance(texte, str) or not _LETTRE.search(texte):
        return texte
    r = _cache.get(texte)
    if r is None:
        r = _traduire(texte, 0)
        if len(_cache) > 20000:
            _cache.clear()
        _cache[texte] = r
        if r != texte:
            _inverse.setdefault(r, texte)
    return r


def _traduire(t, prof):
    if t in _table:
        return _table[t]
    s = t.strip()
    if s and s in _net:                         # espaces autour gardés
        i = t.index(s)
        return t[:i] + _net[s] + t[i + len(s):]
    if prof > 5:
        return t
    k = 0                                       # « ①  Point de départ », « ▸  📐  Placement… » : symboles devant
    while k < len(s) and not (s[k].isalpha() or s[k].isdecimal() or s[k] in '«“"([{'):
        k += 1
    if 0 < k < len(s):
        r = _traduire(s[k:], prof + 1)
        if r != s[k:]:
            i = t.index(s)
            return t[:i] + s[:k] + r + t[i + len(s):]
    for rx, cible, _n in _modeles:
        m = rx.match(t)
        if m:
            vals = [_traduire(g, prof + 1) for g in m.groups()]
            try:
                return cible.format(*vals)
            except (IndexError, KeyError, ValueError):
                break
    parts = _decouper(t)
    if len(parts) > 1:
        return ''.join(p if i % 2 else _traduire(p, prof + 1) for i, p in enumerate(parts))
    return t


def _decouper(t):
    """_SEP.split, mais seulement HORS parenthèses / crochets : [morceau, séparateur, morceau…]"""
    out, debut, prof = [], 0, 0
    for m in _SEP.finditer(t):
        a = m.start()
        prof = t.count('(', 0, a) + t.count('[', 0, a) - t.count(')', 0, a) - t.count(']', 0, a)
        if prof > 0:
            continue
        out += [t[debut:a], m.group(0)]
        debut = m.end()
    out.append(t[debut:])
    return out


def fr(texte):
    """texte affiché -> texte français d'origine (ce que le code relit)"""
    if langue() == 'fr' or not isinstance(texte, str):
        return texte
    return _inverse.get(texte, texte)


_page = None


def page(html):
    """page de la vue 3D (vue3d.HTML déjà remplie) : morceaux exacts de tools/data/langues/<langue>_vue3d.json"""
    global _page
    if langue() == 'fr':
        return html
    if _page is None:
        d = {}
        for nom in (['en'] if langue() != 'en' else []) + [langue()]:      # repli : anglais
            try:
                d.update(json.load(open(os.path.join(DOSSIER, nom + '_vue3d.json'), encoding='utf-8')))
            except (OSError, ValueError):
                pass
        # 03/12 : « _ » = commentaire, mais « __TITLE__ — vue 3D</title> » est un vrai morceau (titre resté en français)
        _page = sorted(((k, v) for k, v in d.items() if v and not (k.startswith('_') and not k.startswith('__'))),
                       key=lambda kv: -len(kv[0]))
    for k, v in _page:
        html = html.replace(k, v)
    return html


def etat_vue(e):
    """état envoyé à la vue 3D reliée : textes affichés traduits À CÔTÉ des valeurs que la page renvoie (ancre,
    zone : la page compare au français) -> 'ancres_aff', 'zone_aff' ; facades, msg, accroche, off traduits"""
    if langue() == 'fr':
        return e
    e = dict(e)
    if e.get('ancres'):
        e['ancres_aff'] = [tr(a) for a in e['ancres']]
    if e.get('zone'):
        e['zone_aff'] = tr(e['zone'])
    for k in ('facades',):
        if isinstance(e.get(k), list):
            e[k] = [tr(x) for x in e[k]]
    for k in ('msg', 'accroche', 'off'):
        if isinstance(e.get(k), str):
            e[k] = tr(e[k])
    return e


# ------------------------------------------------------------------ branchement sur Tk
_OPTS_TEXTE = {'-text', '-label', '-title', '-message', '-detail', '-accelerator'}


class _Interprete:
    """enveloppe de l'interpréteur Tcl : traduit les textes envoyés, retraduit en français ce qui est relu"""

    def __init__(self, tk):
        object.__setattr__(self, '_tk', tk)

    def __getattr__(self, nom):
        return getattr(self._tk, nom)

    def __setattr__(self, nom, v):
        setattr(self._tk, nom, v)

    def call(self, *args):
        if len(args) == 1 and isinstance(args[0], tuple):
            args = args[0]
        a = list(args)
        lit = False
        for i, x in enumerate(a):
            if isinstance(x, str):
                prec = a[i - 1] if i else None
                if not isinstance(prec, str):
                    prec = None
                if prec in _OPTS_TEXTE or (i >= 2 and _texte_libre(a, i)):
                    a[i] = tr(x)
                if i == 1 and x in ('cget', 'get', 'entrycget', 'itemcget', 'heading', 'item', 'tab'):
                    lit = True             # relu par le code : rendu en français
            elif isinstance(x, tuple) and i and isinstance(a[i - 1], str) and a[i - 1] in ('-values', '-text'):
                a[i] = tuple(tr(y) if isinstance(y, str) else y for y in x)
        r = self._tk.call(*a)
        if lit:
            if isinstance(r, str):
                return fr(r)
            if isinstance(r, tuple):
                return tuple(fr(y) if isinstance(y, str) else y for y in r)
        return r


def _texte_libre(a, i):
    """argument de position qui est un texte à l'écran : « wm title . TEXTE », Listbox / Text insert"""
    o = a[1] if len(a) > 1 else None
    if a[0] == 'wm' and o in ('title', 'iconname'):
        return i == 3
    if o == 'insert' and isinstance(a[0], str) and a[0].startswith('.'):
        return i >= 3                       # textes (les noms de balises ne sont pas au catalogue)
    return False


_installe = False


def installer():
    """à appeler AVANT de créer la 1re fenêtre Tk du processus (sans effet en français)"""
    global _installe
    if _installe or langue() == 'fr':
        return
    _installe = True
    import tkinter
    init = tkinter.Tk.__init__

    def nouvel_init(self, *a, **k):
        init(self, *a, **k)
        self.tk = _Interprete(self.tk)
        # les variables créées avant (rare) et les fonctions qui lisent _default_root.tk suivent
    tkinter.Tk.__init__ = nouvel_init
    vset = tkinter.StringVar.set
    vget = tkinter.StringVar.get
    tkinter.StringVar.set = lambda self, v: vset(self, tr(v) if isinstance(v, str) else v)
    tkinter.StringVar.initialize = tkinter.StringVar.set          # StringVar(value=…) aussi
    tkinter.StringVar.get = lambda self: fr(vget(self))


# ------------------------------------------------------------------ catalogue des textes du code
def catalogue():
    """{texte ou modèle français: [fichiers]} des textes du code montrables à l'écran"""
    import ast
    out = {}
    for nom in FICHIERS_UI:
        f = os.path.join(RACINE, 'tools', nom + '.py')
        if not os.path.exists(f):
            continue
        t = ast.parse(open(f, encoding='utf-8').read())
        docs = set()
        exclus = set()
        for n in ast.walk(t):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and n.body \
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                docs.add(id(n.body[0].value))
            # textes des journaux, erreurs internes et clés : jamais affichés
            if isinstance(n, ast.Call):
                fn = n.func
                nm = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ''
                if nm in ('log', 'print', 'write', 'open', 'join', 'get', 'startswith', 'endswith', 'replace',
                          'split', 'search', 'match', 'sub', 'findall', 'compile', 'getenv', 'glob', 'encode',
                          'decode', 'strftime', 'hex', 'dumps', 'loads', 'execute'):
                    for x in ast.walk(n):
                        exclus.add(id(x))
            if isinstance(n, ast.Subscript):
                for x in ast.walk(n.slice):
                    exclus.add(id(x))
            if isinstance(n, ast.Compare):
                for x in ast.walk(n):
                    exclus.add(id(x))
        for n in ast.walk(t):
            if id(n) in docs or id(n) in exclus:
                continue
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                s = n.value
            elif isinstance(n, ast.JoinedStr):
                k, parts = 0, []
                for v in n.values:
                    if isinstance(v, ast.Constant):
                        parts.append(v.value.replace('{', '{{').replace('}', '}}'))
                    else:
                        parts.append('{%d}' % k)
                        k += 1
                for v in n.values:
                    exclus.update(id(x) for x in ast.walk(v))
                s = ''.join(parts)
            else:
                continue
            if _montrable(s):
                out.setdefault(s, [])
                if nom not in out[s]:
                    out[s].append(nom)
    return out


def _montrable(s):
    t = re.sub(r'\{\d+\}', '', s).strip()
    if len(re.findall(r'[A-Za-zÀ-ÿ]{2,}', t)) < 1 or len(t) < 2:
        return False
    if re.fullmatch(r'[\w.\-/\\:%#<>=*?$@]+', t) and not re.search(r'[À-ÿ]', t) and not t[0].isupper():
        return False                             # clé, chemin, nom de fichier, option, couleur… (minuscules)
    if re.fullmatch(r'[A-Z0-9_]+', t) or re.fullmatch(r'[\w\-]+\.(py|json|txt|log|ksd|ffp|ecplan|png|html|exe|bat)', t):
        return False
    if t.startswith(('#', '-', '<', 'http', '.', '%', 'keen::', 'tkeen')) and ' ' not in t:
        return False
    return True


if __name__ == '__main__':
    if '--catalogue' in sys.argv or '--manquants' in sys.argv:
        c = catalogue()
        if '--manquants' in sys.argv:
            code = sys.argv[sys.argv.index('--manquants') + 1]
            try:
                d = json.load(open(os.path.join(DOSSIER, code + '.json'), encoding='utf-8'))
            except (OSError, ValueError):
                d = {}
            c = {k: v for k, v in c.items() if not d.get(k)}
        f = os.path.join(RACINE, 'analyse', 'tmp', 'langue_catalogue.json')
        json.dump(c, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print(len(c), 'textes ->', f, sum(len(k) for k in c), 'caractères')
