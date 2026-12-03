"""Kit IA dans la langue du joueur (29/11) : noms officiels du jeu (tools/data/langues/<code>_jeu.json, nom
français -> nom traduit) dans les deux sens, pour le guide (ia_guide), l'import (ia_import) et batir.

- vers_langue(nom_fr, code) : nom affiché au joueur / à l'IA (inchangé si pas de traduction : souvent identique,
  « Forge », « Capybara »…)
- vers_fr(nom, code) : nom traduit -> nom français (insensible à la casse, aux accents, aux apostrophes) ; un nom
  français reste accepté tel quel
- doublons(code, noms_fr) : noms traduits portés par plusieurs noms français (on garde le 1er, on le signale)
"""
import json
import os
import unicodedata

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'langues')
_tables = {}


def cle(s):
    """clé de comparaison : minuscules, sans accents, apostrophes et espaces unifiés"""
    s = str(s).replace('\xa0', ' ').replace('’', "'").strip().casefold()
    s = ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))
    return ' '.join(s.split())


def code_langue(code=None):
    if code:
        return code
    try:
        import langue
        return langue.langue()
    except Exception:
        return 'fr'


def _table(code):
    """(fr -> traduit, clé(traduit) -> fr) ; vide pour le français"""
    if code not in _tables:
        d = {}
        if code != 'fr':
            try:
                d = json.load(open(os.path.join(DOSSIER, code + '_jeu.json'), encoding='utf-8'))
            except (OSError, ValueError):
                d = {}
        d = {k: v for k, v in d.items() if v and not k.startswith('_')}
        inv = {}
        for f, t in d.items():
            inv.setdefault(cle(t), f)
        _tables[code] = (d, inv)
    return _tables[code]


def vers_langue(nom_fr, code=None):
    code = code_langue(code)
    return _table(code)[0].get(nom_fr, nom_fr)


def vers_fr(nom, code=None, connus=None):
    """nom dans la langue `code` (ou français) -> nom français ; `connus` (noms français valides) : priorité
    au nom français exact s'il en fait partie"""
    code = code_langue(code)
    if code == 'fr':
        return nom
    k = cle(nom)
    if connus is not None:
        for c in connus:
            if cle(c) == k:
                return c
    return _table(code)[1].get(k, nom)


def doublons(noms_fr, code=None):
    """{nom traduit: [noms français…]} quand plusieurs noms français donnent le même nom traduit"""
    code = code_langue(code)
    vus = {}
    for n in noms_fr:
        vus.setdefault(cle(vers_langue(n, code)), []).append(n)
    return {vers_langue(v[0], code): v for v in vus.values() if len(v) > 1}
