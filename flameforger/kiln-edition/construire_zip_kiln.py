"""Zips joueurs de l'édition Kiln, à partir des zips de la 1.0.9 normale (dist/github et dist/nexus,
produits par tools/construire_appli.py : ils sont seulement lus).
Usage : py flameforger/kiln-edition/construire_zip_kiln.py"""
import json, os, shutil, sys, tempfile, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(RACINE, 'tools'))
from construire_appli import VERSION, NEXUS_INTERDITS, PRENOM

KILN = os.path.join(ICI, 'paquet', 'kiln')          # native\flameforger + mods\flameforger-settings
CHARGEUR = 'flameforger-chargeur.dll'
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

LISEZ_MOI = """Flameforger - édition Kiln / Kiln edition

Il faut Kiln, déjà installé. Jeu fermé.
{fr_inst}
Tu as déjà l'édition normale : {fr_deja} Réglages et plans gardés.
Les réglages se changent aussi dans la fenêtre de Kiln (touche Inser) > Flameforger > Config. Si Kiln demande
d'autoriser le mod, accepte.
Retirer : {fr_retrait}

Requires Kiln, already installed. Game closed.
{en_inst}
You already have the normal edition: {en_deja} Settings and blueprints are kept.
Settings can also be changed in Kiln's window (Insert key) > Flameforger > Config. If Kiln asks you to allow the
mod, accept.
Uninstall: {en_retrait}
"""
TEXTES = {
    False: dict(fr_inst="Décompresse le zip où tu veux, puis double-clique sur « Installer Flameforger ».",
                fr_deja="l'installateur retire son winmm.dll (Corbeille).",
                fr_retrait="« Desinstaller Flameforger » (tes plans sont d'abord copiés dans Documents).",
                en_inst='Extract the zip anywhere, then double-click "Installer Flameforger".',
                en_deja="the installer removes its winmm.dll (Recycle Bin).",
                en_retrait='"Desinstaller Flameforger" (your blueprints are first copied to Documents).'),
    True: dict(fr_inst="Décompresse le zip DANS le dossier du jeu (celui qui contient enshrouded.exe).",
               fr_deja="supprime winmm.dll du dossier du jeu, sinon l'édition Kiln ne démarre pas.",
               fr_retrait="copie tes plans, puis supprime " + CHARGEUR + ", le dossier flameforger,\n"
                          "kiln\\native\\flameforger et kiln\\mods\\flameforger-settings.",
               en_inst="Extract the zip INTO the game folder (the one with enshrouded.exe).",
               en_deja="delete winmm.dll from the game folder, or the Kiln edition will not start.",
               en_retrait="copy your blueprints, then delete " + CHARGEUR + ", the flameforger folder,\n"
                          "kiln\\native\\flameforger and kiln\\mods\\flameforger-settings."),
}


def patch_installateur(brut):
    t = brut.decode('utf-8')
    nl = '\r\n' if '\r\n' in t else '\n'
    t = t.replace('\r\n', '\n')

    def rep(a, b):
        nonlocal t
        assert t.count(a) == 1, a
        t = t.replace(a, b)
    rep("    $mod = Join-Path $Jeu 'flameforger'\n", "    $mod = Join-Path $Jeu 'flameforger'\n"
        "    $ajouts_kiln = @('kiln\\native\\flameforger', 'kiln\\mods\\flameforger-settings')\n")
    rep("        Jeter (Join-Path $Jeu 'winmm.dll')\n",
        "        Jeter (Join-Path $Jeu '%s')\n"
        "        foreach ($k in $ajouts_kiln) { Jeter (Join-Path $Jeu $k) }\n" % CHARGEUR)
    rep("(Join-Path $SOURCE 'winmm.dll')) -and\n", "(Join-Path $SOURCE '%s')) -and\n" % CHARGEUR)
    # édition Kiln : mods\ et dinput8.dll sont ceux de Kiln, rien n'est mis de côté ; seul le winmm.dll de
    # l'édition normale de Flameforger part à la Corbeille
    debut = t.index('    # autre chargeur de mods : mis de cote')
    fin = t.index("    & robocopy (Join-Path $SOURCE 'flameforger')")
    t = t[:debut] + (
        "    if ((Test-Path -LiteralPath (Join-Path $Jeu 'winmm.dll')) -and (Test-Path -LiteralPath $mod -PathType Container)) {\n"
        "        Jeter (Join-Path $Jeu 'winmm.dll')\n    }\n"
        "    Copy-Item -LiteralPath (Join-Path $SOURCE '%s') -Destination $Jeu -Force\n"
        "    foreach ($k in $ajouts_kiln) {\n"
        "        New-Item -ItemType Directory -Force -Path (Join-Path $Jeu $k) | Out-Null\n"
        "        Copy-Item -Path (Join-Path $SOURCE \"$k\\*\") -Destination (Join-Path $Jeu $k) -Recurse -Force\n"
        "    }\n" % CHARGEUR) + t[fin:]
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
        assert 'winmm.dll' not in noms and CHARGEUR in noms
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


for nexus in (False, True):
    dos = os.path.join(RACINE, 'dist', 'nexus' if nexus else 'github')
    suffixe = '-nexus' if nexus else ''
    entrees = {}
    with zipfile.ZipFile(os.path.join(dos, f'Flameforger-{VERSION}{suffixe}.zip')) as a:
        for n in a.namelist():
            if not n.endswith('/'):
                entrees[n.replace('\\', '/')] = a.read(n)
    entrees[CHARGEUR] = entrees.pop('winmm.dll')
    for d, _, fs in os.walk(KILN):
        for f in fs:
            p = os.path.join(d, f)
            entrees['kiln/' + os.path.relpath(p, KILN).replace(os.sep, '/')] = open(p, 'rb').read()
    lisez = LISEZ_MOI.format(**TEXTES[nexus]).replace('\n', '\r\n')
    entrees['flameforger/LISEZ-MOI.txt'] = lisez.encode('utf-8-sig')
    if not nexus:
        k = 'flameforger/installation/'
        entrees[k + 'installer.ps1'] = patch_installateur(entrees[k + 'installer.ps1'])
        entrees[k + 'textes.json'] = patch_textes(entrees[k + 'textes.json'])
    nom = f'Flameforger-{VERSION}-kiln{suffixe}.zip'
    tmp = os.path.join(tempfile.gettempdir(), nom)
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as a:
        for n in sorted(entrees):
            a.writestr(n, entrees[n])
    controler(tmp, nexus)
    shutil.copyfile(tmp, os.path.join(dos, nom))
