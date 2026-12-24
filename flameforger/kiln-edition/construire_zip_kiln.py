"""Zips joueurs de l'édition Kiln (une seule ligne dans Kiln = winmm.dll normal + mod de réglages), pour les DEUX
mods (Flameforger et Chest Finder), à partir des zips normaux de dist/essai-coffres (tools/construire_appli.py
--edition ... --zip : ils sont seulement lus). Sortie au même endroit (essais, rien dans dist/github ni dist/nexus).
Usage : py flameforger/kiln-edition/construire_zip_kiln.py"""
import json, os, shutil, sys, tempfile, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(RACINE, 'tools'))
from construire_appli import VERSION, NEXUS_INTERDITS, PRENOM
from editions import EDITIONS, NOMS_MODS

KILN = os.path.join(ICI, 'paquet', 'kiln')
# un mod de réglages par paquet (seul ajout ; native n'est plus livré)
REGLAGES = {'construction': 'flameforger-settings', 'coffres': 'chest-finder-settings'}
ENTREE = os.path.join(RACINE, 'dist', 'essai-coffres')
ANCIENS = ('flameforger-chargeur.dll', 'kiln\\native\\flameforger')   # édition Kiln 1.0.9, à retirer
PERSO = ('tri_en_jeu.py', 'trier_coffres.py', 'tri_banque.json', 'menu-jeu.txt', 'fonctions.json',
         'fantome_reglages.json', 'menu_jeu.json', 'langue.json')

KILN_ABSENT = {
    'fr': "Kiln n'est pas installé dans :\n{0}\n\nInstalle d'abord Kiln, ou prends l'édition normale de Flameforger.",
    'en': "Kiln is not installed in:\n{0}\n\nInstall Kiln first, or use the normal edition of Flameforger.",
    'de': "Kiln ist nicht installiert in:\n{0}\n\nInstalliere zuerst Kiln oder nimm die normale Ausgabe von Flameforger.",
    'es': "Kiln no está instalado en:\n{0}\n\nInstala primero Kiln o usa la edición normal de Flameforger.",
    'it': "Kiln non è installato in:\n{0}\n\nInstalla prima Kiln, oppure usa l'edizione normale di Flameforger.",
    'pl': "Kiln nie jest zainstalowany w:\n{0}\n\nNajpierw zainstaluj Kiln albo użyj zwykłej wersji Flameforger.",
    'pt_br': "O Kiln não está instalado em:\n{0}\n\nInstale o Kiln primeiro ou use a edição normal do Flameforger.",
    'ru': "Kiln не установлен в папке:\n{0}\n\nСначала установите Kiln или возьмите обычную версию Flameforger.",
    'uk': "Kiln не встановлено в теці:\n{0}\n\nСпочатку встановіть Kiln або візьміть звичайну версію Flameforger.",
    'tr': "Kiln şu klasörde kurulu değil:\n{0}\n\nÖnce Kiln'i kurun ya da Flameforger'ın normal sürümünü kullanın.",
    'ja': "Kiln がインストールされていません：\n{0}\n\n先に Kiln を入れるか、通常版の Flameforger を使ってください。",
    'ko': "Kiln이 설치되어 있지 않습니다:\n{0}\n\n먼저 Kiln을 설치하거나 Flameforger 일반판을 사용하세요.",
    'zh_cn': "此处未安装 Kiln：\n{0}\n\n请先安装 Kiln，或使用 Flameforger 普通版。",
    'zh_tw': "此處未安裝 Kiln：\n{0}\n\n請先安裝 Kiln，或使用 Flameforger 一般版。",
    'th': "ยังไม่ได้ติดตั้ง Kiln ใน:\n{0}\n\nติดตั้ง Kiln ก่อน หรือใช้ Flameforger รุ่นปกติ",
}

LISEZ_MOI = """{nom} - édition Kiln / Kiln edition

Il faut Kiln, déjà installé. Jeu fermé.
{fr_inst}
Réglages et plans gardés. Les réglages se changent aussi dans la fenêtre de Kiln (touche Inser) > {nom} >
Config. Si Kiln demande d'autoriser le mod, accepte.
Retirer : {fr_retrait}

Requires Kiln, already installed. Game closed.
{en_inst}
Settings and blueprints are kept. Settings can also be changed in Kiln's window (Insert key) > {nom} >
Config. If Kiln asks you to allow the mod, accept.
Uninstall: {en_retrait}
{autre}"""
TEXTES = {
    False: dict(fr_inst="Décompresse le zip où tu veux, puis double-clique sur « Installer {nom} ».",
                fr_retrait="« Desinstaller {nom} » (tes plans sont d'abord copiés dans Documents).",
                en_inst='Extract the zip anywhere, then double-click "Installer {nom}".',
                en_retrait='"Desinstaller {nom}" (your blueprints are first copied to Documents).'),
    True: dict(fr_inst="Décompresse le zip DANS le dossier du jeu (celui qui contient enshrouded.exe).\n"
                       "Tu avais l'édition Kiln 1.0.9 : supprime d'abord flameforger-chargeur.dll et le dossier\n"
                       "kiln\\native\\flameforger.",
               fr_retrait="copie tes plans, puis supprime winmm.dll, le dossier flameforger et\n"
                          "kiln\\mods\\{reglages}.",
               en_inst="Extract the zip INTO the game folder (the one with enshrouded.exe).\n"
                       "Coming from the 1.0.9 Kiln edition: first delete flameforger-chargeur.dll and the folder\n"
                       "kiln\\native\\flameforger.",
               en_retrait="copy your blueprints, then delete winmm.dll, the flameforger folder and\n"
                          "kiln\\mods\\{reglages}."),
}


def patch_installateur(brut, edition):
    t = brut.decode('utf-8')
    nl = '\r\n' if '\r\n' in t else '\n'
    t = t.replace('\r\n', '\n')

    def rep(a, b):
        nonlocal t
        assert t.count(a) == 1, a
        t = t.replace(a, b)
    rep("    $mod = Join-Path $Jeu 'flameforger'\n", "    $mod = Join-Path $Jeu 'flameforger'\n"
        "    $reglages_kiln = 'kiln\\mods\\%s'\n" % REGLAGES[edition] +
        "    $tous_reglages = @(%s)\n" % ', '.join("'kiln\\mods\\%s'" % x for x in REGLAGES.values()) +
        
        "    $anciens_kiln = @(%s)\n" % ', '.join("'%s'" % x for x in ANCIENS))
    rep("        Jeter (Join-Path $Jeu 'winmm.dll')\n",
        "        Jeter (Join-Path $Jeu 'winmm.dll')\n"
        "        foreach ($k in $tous_reglages + $anciens_kiln) { Jeter (Join-Path $Jeu $k) }\n")
    rep("    Copy-Item -LiteralPath (Join-Path $SOURCE 'winmm.dll') -Destination $Jeu -Force\n",
        "    foreach ($k in $anciens_kiln) { Jeter (Join-Path $Jeu $k) }\n"
        "    Copy-Item -LiteralPath (Join-Path $SOURCE 'winmm.dll') -Destination $Jeu -Force\n"
        "    New-Item -ItemType Directory -Force -Path (Join-Path $Jeu $reglages_kiln) | Out-Null\n"
        "    Copy-Item -Path (Join-Path $SOURCE \"$reglages_kiln\\*\") -Destination (Join-Path $Jeu $reglages_kiln) -Recurse -Force\n")
    # retrait d'un seul des deux mods : ses réglages Kiln partent, ceux de l'autre restent
    rep('                Jeter (Join-Path $mod "app\\editions\\$Edition")\n',
        '                Jeter (Join-Path $mod "app\\editions\\$Edition")\n'
        "                Jeter (Join-Path $Jeu $reglages_kiln)\n")
    rep("    # 07/12 : fonctions choisies AVANT",
        "    if (-not (Test-Path -LiteralPath (Join-Path $Jeu 'kiln\\kiln.json'))) { Dire 'kiln_absent' @($Jeu) 'Warning' | Out-Null; exit 7 }\n"
        "    # 07/12 : fonctions choisies AVANT")
    return t.replace('\n', nl).encode('utf-8')


def patch_textes(brut):
    d = json.loads(brut.decode('utf-8-sig'))
    manque = set(d) - set(KILN_ABSENT)
    assert not manque, manque
    for k in d:
        d[k]['kiln_absent'] = KILN_ABSENT[k]
    return json.dumps(d, ensure_ascii=False, indent=1).encode('utf-8')


def controler(z, nexus):
    motifs = [m for e in ('utf-8', 'utf-16-le') for m in (PRENOM.encode(e), PRENOM.lower().encode(e))]
    with zipfile.ZipFile(z) as a:
        noms = a.namelist()
        assert 'winmm.dll' in noms and not any('kiln/native' in n or 'chargeur' in n for n in noms)
        for n in noms:
            base = os.path.basename(n).lower()
            assert base not in PERSO, n
            assert not (nexus and n.lower().endswith(NEXUS_INTERDITS)), n
            # Python embarqué et outils tiers : non compilés ici
            if '/app/python/' in n or '/outils/' in n:
                continue
            b = a.read(n)
            assert not any(m in b for m in motifs), 'prénom dans ' + n
    print('contrôle OK :', z, len(noms), 'fichiers,', os.path.getsize(z), 'octets')


AUTRE = """
AVEC L'AUTRE MOD ({noms}) : mêmes fichiers, installe la même version des deux.
Retirer seulement {nom} à la main : supprime flameforger\\app\\editions\\{edition} et kiln\\mods\\{reglages}.
WITH THE OTHER MOD: both share the same files, install the same version of both.
Remove only {nom} by hand: delete flameforger\\app\\editions\\{edition} and kiln\\mods\\{reglages}.
"""


def construire(edition, nexus):
    nom, reglages = NOMS_MODS[edition], REGLAGES[edition]
    fichier = nom.replace(' ', '')
    dos = os.path.join(ENTREE, 'nexus' if nexus else 'github')
    suffixe = '-nexus' if nexus else ''
    entrees = {}
    with zipfile.ZipFile(os.path.join(dos, f'{fichier}-{VERSION}{suffixe}.zip')) as a:
        for n in a.namelist():
            if not n.endswith('/'):
                entrees[n.replace('\\', '/')] = a.read(n)
    for d, _, fs in os.walk(os.path.join(KILN, 'mods', reglages)):
        for f in fs:
            p = os.path.join(d, f)
            b = open(p, 'rb').read()
            if f == 'kiln.mod.json':
                m = json.loads(b.decode('utf-8-sig'))
                m['version'] = VERSION
                b = json.dumps(m, indent=2).encode('utf-8')
            entrees['kiln/' + os.path.relpath(p, KILN).replace(os.sep, '/')] = b
    valeurs = {k: v.format(nom=nom, reglages=reglages) for k, v in TEXTES[nexus].items()}
    autre = AUTRE.format(noms=' / '.join(NOMS_MODS.values()), nom=nom, edition=edition, reglages=reglages)
    lisez = LISEZ_MOI.format(nom=nom, autre=autre, **valeurs).replace('\n', '\r\n')
    entrees['flameforger/LISEZ-MOI.txt'] = lisez.encode('utf-8-sig')
    if not nexus:
        k = 'flameforger/installation/'
        entrees[k + 'installer.ps1'] = patch_installateur(entrees[k + 'installer.ps1'], edition)
        entrees[k + 'textes.json'] = patch_textes(entrees[k + 'textes.json'])
    sortie = f'{fichier}-{VERSION}-kiln{suffixe}.zip'
    tmp = os.path.join(tempfile.gettempdir(), sortie)
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as a:
        for n in sorted(entrees):
            a.writestr(n, entrees[n])
    controler(tmp, nexus)
    shutil.copyfile(tmp, os.path.join(dos, sortie))


for edition in EDITIONS:
    for nexus in (False, True):
        construire(edition, nexus)
