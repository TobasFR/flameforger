"""Fenêtre « 🪵 Ressources » du compagnon : ce qu'il faut réunir pour construire un plan, présenté en TUILES avec
l'icône de chaque ressource (tools/icones_objets.py), puis le détail texte (copie / .txt) sur demande.
Calculs : tools/ressources.py (vraies recettes du jeu).
"""
import os
import tkinter as tk
from tkinter import ttk

import langue
import ressources

BG, CARD, EDGE, INK, MUTED, ACCENT, FIELD, FONT = ('#1b1e24', '#252a33', '#343b47', '#e6e3dc', '#9aa1ad',
                                                     '#3d6f91', '#2e3440', 'Segoe UI')
TUILE = '#2b313b'
OK, MANQUE = '#7fc08a', '#e0a050'
TOUTES = 'Toutes les bases'
COLS = 4


def _icone(images, iid, nom, taille=36):
    cle = (iid, nom)
    if cle not in images:
        im = None
        try:
            import icones_objets
            iid_ = ressources.sans_choix(iid) if iid else None
            p = (icones_objets.chemin(iid_) if iid_ else None) or icones_objets.chemin_nom(nom)
            if p:
                im = tk.PhotoImage(file=p)
                f = max(1, round(max(im.width(), im.height()) / taille))
                im = im.subsample(f) if f > 1 else im
        except Exception:                               # pas d'icône : case vide
            im = None
        images[cle] = im
    return images[cle]


def palier(iid):
    """30/11 : palier du jeu d'une ressource -> (T, niveau mini, niveau maxi, statut) ou None.
    Catégorie « au choix » : le plus bas palier parmi ses objets (tools/data/niveaux.json)"""
    try:
        import niveaux
        if not iid:
            return None
        if iid.startswith('cat:'):
            ps = [niveaux.palier_item(i) for i in ressources.donnees()['categories'].get(iid[4:], [])]
            ps = [x for x in ps if x is not None]
            p = min(ps) if ps else None
        else:
            p = niveaux.palier_item(iid)
        if p is None or p not in niveaux.PALIERS:
            return None
        _b, a, z = niveaux.PALIERS[p]
        return p, a, z, niveaux.statut(p)
    except Exception:                                  # données des niveaux illisibles : pas de palier
        return None


TOUS_PALIERS = 'Tous les paliers'
# 30/11 (demande : « ça veut dire quoi ? ») : libellés avec leur couleur (vert / orange / rouge des tuiles)
FILTRES_STATUT = {'Accessibles à mon niveau (vert)': ('ok',),
                  'Accessibles + biome de mon niveau (vert et orange)': ('ok', 'limite'),
                  'Trop haut pour mon niveau (rouge)': ('trop haut',)}


def filtres_palier():
    """30/11 (demande : « trier ou filtrer par tranches et par biomes ») : choix de la liste déroulante"""
    out = [TOUS_PALIERS] + list(FILTRES_STATUT)
    try:
        import niveaux
        out += [f'T{p} · {b} (niveaux {a}–{z})' for p, (b, a, z) in sorted(niveaux.PALIERS.items()) if p]
    except Exception:
        pass
    return out


def garder(filtre, pa):
    """la ressource de palier `pa` (palier() ou None) passe-t-elle le filtre ?"""
    if not filtre or filtre == TOUS_PALIERS:
        return True
    if filtre in FILTRES_STATUT:
        return bool(pa) and pa[3] in FILTRES_STATUT[filtre]
    if filtre.startswith('T') and '·' in filtre:
        try:
            return bool(pa) and pa[0] == int(filtre[1:filtre.index(' ')])
        except ValueError:
            return True
    return True


COUL_PALIER = {'ok': OK, 'limite': MANQUE, 'trop haut': '#e06060'}


def _bouton(parent, txt, cmd):
    return tk.Button(parent, text=txt, command=cmd, font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                     activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=10, pady=3)



def ouvrir_fabrication(parent, pl, chemin_plan, compte=None, base='', log=print, afficher=None):
    """« 🛠 Liste de fabrication » : quoi fabriquer à quel atelier, dans l'ordre, avec une case à cocher par ligne
    (gardée dans <plan>_fabrication.json) ; compte = stock des coffres (déjà fabriqué -> pas listé)"""
    import json
    lignes = ressources.fabrications(pl, compte)
    fich = os.path.splitext(chemin_plan)[0] + '_fabrication.json'
    try:
        faits = json.load(open(fich, encoding='utf-8'))
    except (OSError, ValueError):
        faits = {}
    win = tk.Toplevel(parent)
    win.title(f'Liste de fabrication « {pl["name"]} »')
    win.configure(bg=CARD)
    win.transient(parent)
    _devant(win, parent)
    win.geometry('760x720')
    win._images = {}
    tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
    top = tk.Frame(win, bg=CARD)
    top.pack(fill='x', padx=16, pady=(12, 6))
    tk.Label(top, text=f'🛠  À fabriquer pour « {pl["name"]} »', font=(FONT, 12, 'bold'), fg=INK,
             bg=CARD).pack(anchor='w')
    tk.Label(top, text=('Dans l’ordre : les ingrédients d’abord, les blocs et objets du plan à la fin. ' +
                        (f'Ce qui est déjà dans les coffres ({base}) est retiré de la liste. ' if compte is not None
                         else 'Sans les coffres (coche « Comparer » dans Ressources pour en tenir compte). ') +
                        'Coche une ligne quand c’est fait.'), font=(FONT, 9), fg=MUTED, bg=CARD,
             wraplength=720, justify='left').pack(anchor='w', pady=(2, 0))
    l_prog = tk.Label(top, text='', font=(FONT, 9, 'bold'), fg=OK, bg=CARD)
    l_prog.pack(anchor='w', pady=(4, 0))
    bot = tk.Frame(win, bg=CARD)
    bot.pack(side='bottom', fill='x', padx=16, pady=10)
    zone = tk.Frame(win, bg=CARD)
    zone.pack(fill='both', expand=True, padx=16)
    cv = tk.Canvas(zone, bg=CARD, highlightthickness=0)
    sb = tk.Scrollbar(zone, command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    sb.pack(side='right', fill='y')
    cv.pack(side='left', fill='both', expand=True)
    inner = tk.Frame(cv, bg=CARD)
    cv.create_window(0, 0, window=inner, anchor='nw')
    inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
    win.bind('<MouseWheel>', lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, 'units'))
    ordre = []
    for ln in lignes:
        if ln['atelier'] not in ordre:
            ordre.append(ln['atelier'])
    vars_ = {}

    def maj(*_a):
        n = sum(1 for v in vars_.values() if v.get())
        l_prog.config(text=f'{n} / {len(vars_)} fabrication(s) faite(s)' if vars_ else
                      'Rien à fabriquer : tout est déjà dans les coffres.')
        json.dump({k: True for k, v in vars_.items() if v.get()}, open(fich, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=0)
    for at in ordre:
        tk.Label(inner, text=at[:1].upper() + at[1:], font=(FONT, 11, 'bold'), fg=INK, bg=CARD).pack(anchor='w',
                                                                                                   pady=(12, 4))
        for ln in [x for x in lignes if x['atelier'] == at]:
            cle = f'{ln["nom"]}|{ln["k"]}'
            v = tk.BooleanVar(value=bool(faits.get(cle)))
            vars_[cle] = v
            row = tk.Frame(inner, bg=TUILE, highlightthickness=1, highlightbackground=EDGE)
            row.pack(fill='x', pady=(0, 4))
            tk.Checkbutton(row, variable=v, command=maj, bg=TUILE, activebackground=TUILE, selectcolor=FIELD,
                           fg=INK).pack(side='left', padx=(4, 0))
            im = _icone(win._images, ln['iid'], ln['nom'], 28)
            if im:
                tk.Label(row, image=im, bg=TUILE).pack(side='left', padx=(2, 6))
            col = tk.Frame(row, bg=TUILE)
            col.pack(side='left', fill='x', expand=True, pady=3)
            f_ = lambda n: f'{n:,}'.replace(',', ' ')
            tk.Label(col, text=f'{f_(ln["k"])} fabrication(s) de {ln["nom"]}  (→ {f_(ln["k"] * ln["sortie"])})',
                     font=(FONT, 9, 'bold'), fg=INK, bg=TUILE, anchor='w').pack(fill='x')
            tk.Label(col, text='avec ' + ', '.join(f'{f_(q)} {n}' for n, q in ln['ing']), font=(FONT, 8),
                     fg=MUTED, bg=TUILE, anchor='w', wraplength=600, justify='left').pack(fill='x')

    def tout_decocher():
        for v in vars_.values():
            v.set(False)
        maj()
    _bouton(bot, 'Tout décocher', tout_decocher).pack(side='left')
    if afficher is not None:                           # 26/11 : liste superposée au jeu (fabrication_en_jeu.py)
        win._afficher = lambda: afficher(chemin_plan)
        _bouton(bot, '📌  Afficher en jeu', win._afficher).pack(side='left', padx=(6, 0))
    _bouton(bot, 'Fermer', win.destroy).pack(side='right')
    l_prog.config(text='')
    n = sum(1 for v in vars_.values() if v.get())
    l_prog.config(text=f'{n} / {len(vars_)} fabrication(s) faite(s)' if vars_ else
                  'Rien à fabriquer : tout est déjà dans les coffres.')
    win._lignes, win._vars, win._maj = lignes, vars_, maj    # tests invisibles
    if os.environ.get('COMPAGNON_INVISIBLE'):
        win.withdraw()
    return win


def _devant(win, parent):
    """menu en jeu (F10) : la fenêtre principale est « topmost » -> celle-ci aussi, sinon elle passe sous le jeu"""
    try:
        if int(parent.winfo_toplevel().attributes('-topmost')):
            win.attributes('-topmost', True)
    except tk.TclError:
        pass


def ouvrir(root, pl, chemin_plan, log=print, chemin_monde=None, moteur=None, en_jeu=False, parametres=None):
    """`chemin_monde` = sauvegarde du monde (lecture seule) pour « Comparer avec les coffres » ;
    `moteur` (moteur.Engine) : bouton « Retirer des coffres à l'application » (moteur.retrait) ;
    `en_jeu` (menu F10 du mod) : pas d'« Appliquer » possible -> seulement la case du retrait EN DIRECT au F8 ;
    `parametres` : ouvre la fenêtre ⚙ Paramètres (bouton ⚙ à côté du rappel du retrait F8)"""
    import fabrication_en_jeu as fej
    dossier_c = getattr(moteur, 'work', None)          # 26/11 : base choisie RETENUE (ressources_choix.json)
    monde_c = os.path.splitext(os.path.basename(chemin_monde))[0] if chemin_monde else ''
    secs = ressources.sections(pl)
    txt = ressources.texte(pl)
    win = tk.Toplevel(root)
    win.title(f'Ressources du plan « {pl["name"]} »')
    win.configure(bg=CARD)
    win.transient(root)
    _devant(win, root)
    win.geometry('1040x760')
    win._images = {}
    tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
    top = tk.Frame(win, bg=CARD)
    top.pack(fill='x', padx=16, pady=(12, 6))
    tk.Label(top, text=f'🪵  Ressources pour construire « {pl["name"]} »', font=(FONT, 12, 'bold'), fg=INK,
             bg=CARD).pack(anchor='w')
    tk.Label(top, text='D\'après les recettes du jeu. En haut : ce qu\'il faut récolter ; puis ce qu\'il faut '
                       'fabriquer, les blocs et les objets avec leur atelier.', font=(FONT, 9), fg=MUTED, bg=CARD,
             wraplength=980, justify='left').pack(anchor='w', pady=(2, 0))

    bot = tk.Frame(win, bg=CARD)
    bot.pack(side='bottom', fill='x', padx=16, pady=10)
    zone = tk.Frame(win, bg=CARD)
    zone.pack(fill='both', expand=True, padx=16)
    cv = tk.Canvas(zone, bg=CARD, highlightthickness=0)
    sb = tk.Scrollbar(zone, command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    sb.pack(side='right', fill='y')
    cv.pack(side='left', fill='both', expand=True)
    inner = tk.Frame(cv, bg=CARD)
    cv.create_window(0, 0, window=inner, anchor='nw')
    inner.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
    win.bind('<MouseWheel>', lambda e: cv.yview_scroll(-1 if e.delta > 0 else 1, 'units'))

    cmp_var = tk.BooleanVar(value=False)              # nouveauté : décochée par défaut
    # 30/11 : voir le palier (niveaux 1-10, 10-18…) de chaque ressource ; décochée par défaut, retenue
    try:
        reg_p = fej.lire_reglage(dossier_c)
    except Exception:
        reg_p = {}
    pal_var = tk.BooleanVar(value=bool(reg_p.get('voir_palier', False)))
    tri_var = tk.BooleanVar(value=bool(reg_p.get('tri_palier', False)))      # décochée par défaut
    choix_f = filtres_palier()
    filtre_var = tk.StringVar(value=reg_p.get('filtre_palier') if reg_p.get('filtre_palier') in choix_f
                              else TOUS_PALIERS)

    def basculer_palier():
        try:
            fej.ecrire_reglage(dossier_c, voir_palier=bool(pal_var.get()), tri_palier=bool(tri_var.get()),
                               filtre_palier=filtre_var.get())
        except Exception as ex:
            log(f'Ressources : réglage du palier non enregistré ({ex!r})')
        dessiner()
    rp = tk.Frame(top, bg=CARD)
    rp.pack(anchor='w', pady=(8, 0))
    tk.Checkbutton(rp, text='Afficher le palier de chaque ressource (niveaux du biome où on la trouve)',
                   variable=pal_var, font=(FONT, 9), fg=INK, bg=CARD, selectcolor=FIELD, activebackground=CARD,
                   activeforeground=INK, command=basculer_palier).pack(side='left')
    rp2 = tk.Frame(top, bg=CARD)
    rp2.pack(anchor='w', pady=(4, 0))
    tk.Label(rp2, text='Montrer :', font=(FONT, 9), fg=INK, bg=CARD).pack(side='left')
    cb_f = ttk.Combobox(rp2, textvariable=filtre_var, values=choix_f, state='readonly', width=42, font=(FONT, 9))
    cb_f.pack(side='left', padx=(6, 0))
    cb_f.bind('<<ComboboxSelected>>', lambda e: basculer_palier())
    tk.Checkbutton(rp2, text='Trier par palier (du plus bas au plus haut)', variable=tri_var, font=(FONT, 9),
                   fg=INK, bg=CARD, selectcolor=FIELD, activebackground=CARD, activeforeground=INK,
                   command=basculer_palier).pack(side='left', padx=(12, 0))
    l_filtre = tk.Label(rp2, text='', font=(FONT, 9), fg=MUTED, bg=CARD)
    l_filtre.pack(side='left', padx=(10, 0))
    base_var = tk.StringVar(value=TOUTES)
    st = {'stock': None, 'choix': {TOUTES: None}, 'grilles': []}
    if chemin_monde:
        rc = tk.Frame(top, bg=CARD)
        rc.pack(anchor='w', pady=(8, 0))
        tk.Checkbutton(rc, text='Comparer avec ce qu\'il y a dans les coffres', variable=cmp_var, font=(FONT, 9),
                       fg=INK, bg=CARD, selectcolor=FIELD, activebackground=CARD, activeforeground=INK,
                       command=lambda: (activer(), retenir(), dessiner())).pack(side='left')
        cb = ttk.Combobox(rc, textvariable=base_var, state='disabled', width=32, font=(FONT, 9))
        cb.pack(side='left', padx=(10, 0))
        cb.bind('<<ComboboxSelected>>', lambda e: (retenir(), dessiner()))
        l_bilan = tk.Label(rc, text='', font=(FONT, 9), fg=MUTED, bg=CARD)
        l_bilan.pack(side='left', padx=(10, 0))
        rr = tk.Frame(top, bg=CARD)
        rr.pack(anchor='w', pady=(6, 0))
        b_retrait = _bouton(rr, '', lambda: basculer_retrait())
        l_retrait = tk.Label(rr, text='', font=(FONT, 9), fg=MUTED, bg=CARD, wraplength=760, justify='left')
        # 25/11 : retrait EN DIRECT au collage F8 (mod) = la case de la roue ⚙ « Paramètres généraux » (même
        # fichier) : seule possibilité dans le menu en jeu (pas d'« Appliquer » en partie), proposée aussi dans l'appli
        dossier_r = getattr(moteur, 'work', None)
        try:
            import en_jeu as _ej
            f8_var = tk.BooleanVar(value=_ej.reglage_general('retirer_ressources', dossier_r))
        except Exception:                              # en_jeu illisible : pas de case
            _ej, f8_var = None, None
        if f8_var is not None:
            # 25/11 (demande : réglages SEULEMENT dans ⚙ Paramètres) : plus de case ici, un rappel de l'état
            st['f8'] = f8_var                          # tests invisibles
            rf8 = tk.Frame(top, bg=CARD)
            rf8.pack(anchor='w', pady=(6, 0))
            st['l_f8'] = tk.Label(rf8, text=('📦 Prendre les ressources dans les coffres au collage en jeu : '
                                             + ('ACTIVÉ' if f8_var.get() else 'désactivé')
                                             + ' (réglage : ⚙ Paramètres > Copier-coller)'),
                                  font=(FONT, 9), fg=MUTED, bg=CARD, wraplength=760, justify='left')
            st['l_f8'].pack(side='left')
            if parametres is not None:                 # 26/11 : ⚙ ici aussi -> fenêtre ⚙ Paramètres
                st['b_param'] = _bouton(rf8, '⚙', parametres)
                st['b_param'].pack(side='left', padx=(8, 0))

            def suivre_f8():                           # rappel à jour quand le réglage change (relu chaque seconde)
                try:
                    if not win.winfo_exists():
                        return
                    v = _ej.reglage_general('retirer_ressources', dossier_r)
                    if v != f8_var.get():
                        f8_var.set(v)
                        st['l_f8'].config(text=('📦 Prendre les ressources dans les coffres au collage en jeu : '
                                                + ('ACTIVÉ' if v else 'désactivé')
                                                + ' (réglage : ⚙ Paramètres > Copier-coller)'))
                    win.after(1000, suivre_f8)
                except tk.TclError:
                    pass
            st['suivre_f8'] = suivre_f8
            win.after(1000, suivre_f8)

    def activer():
        if not cmp_var.get():
            cb.config(state='disabled')
            l_bilan.config(text='')
            return
        if st['stock'] is None:
            try:
                st['stock'] = ressources.stock_par_zone(chemin_monde)
            except Exception as ex:                    # sauvegarde illisible (en cours d'écriture ?)
                log(f'Ressources : lecture des coffres impossible ({ex!r})')
                cmp_var.set(False)
                l_bilan.config(text='lecture des coffres impossible, réessaie')
                return
            import fenetre_inventaire
            monde = os.path.splitext(os.path.basename(chemin_monde))[0]
            for z in sorted(st['stock'], key=str):
                if z is not None:
                    st['choix'][fenetre_inventaire.nom_base(monde, z, chemin_monde)] = z
            if None in st['stock']:
                st['choix']['Hors base'] = '__hors__'
            cb.config(values=list(st['choix']))
        cb.config(state='readonly')

    def retenir():
        """26/11 (demande : « ça doit rester sur la base sélectionnée ») : case Comparer + base retenues"""
        z = st['choix'].get(base_var.get())
        fej.ecrire_choix(dossier_c, monde_c, comparer=bool(cmp_var.get()), zone=z, base=base_var.get())

    def compte():
        """Counter nom: quantité des coffres choisis, ou None si on ne compare pas"""
        if not cmp_var.get() or st['stock'] is None:
            return None
        z = st['choix'].get(base_var.get())
        if z is None:
            tot = ressources.collections.Counter()
            for c in st['stock'].values():
                tot.update(c)
            return tot
        return st['stock'].get(None if z == '__hors__' else z, ressources.collections.Counter())

    def retrait_arme():
        r_ = getattr(moteur, 'retrait', None)
        return r_ if r_ and os.path.normcase(r_['plan_file']) == os.path.normcase(chemin_plan) else None

    def maj_retrait(possible):
        """bouton visible seulement si tout est en stock (ou si le retrait est déjà demandé) ; jamais en jeu"""
        if moteur is None or en_jeu:
            return
        arme = retrait_arme()
        if arme:
            b_retrait.config(text='✖  Ne plus retirer des coffres')
            l_retrait.config(fg=OK, text=f'Au prochain « Appliquer » de ce plan, ces ressources seront retirées des '
                                         f'coffres ({arme["base"]}) : blocs et ingrédients déjà fabriqués d’abord, '
                                         'puis matières premières. « Annuler » remet aussi les coffres.')
        elif possible:
            b_retrait.config(text='📦  Retirer ces ressources des coffres à l’application')
            l_retrait.config(fg=MUTED, text='Tout est en stock. Les coffres ne sont modifiés qu’au moment où tu '
                                            'appliques la construction (le jeu doit être fermé ou au menu).')
        if arme or possible:
            b_retrait.pack(side='left')
            l_retrait.pack(side='left', padx=(10, 0))
        else:
            b_retrait.pack_forget()
            l_retrait.pack_forget()

    def basculer_retrait():
        if retrait_arme():
            moteur.retrait = None
            log('Ressources : retrait des coffres annulé')
        else:
            cpt = compte()
            if cpt is None:
                return
            pris, manque = ressources.a_retirer(pl, cpt)
            if manque:
                l_retrait.config(fg=MANQUE, text='Il manque : ' + ', '.join(f'{q} {n}' for n, q in manque.items()))
                return
            z = st['choix'].get(base_var.get())
            moteur.retrait = {'plan_file': chemin_plan, 'retrait': pris, 'base': base_var.get(),
                              'zone': None if z is None else (None if z == '__hors__' else z)}
            if z == '__hors__':                        # hors base : pas de filtre de zone possible, refusé
                moteur.retrait = None
                l_retrait.config(fg=MANQUE, text='Choisis « Toutes les bases » ou une base pour retirer des coffres.')
                return
            log(f'Ressources : à retirer des coffres au prochain collage de « {pl["name"]} » : ' +
                ', '.join(f'{q} {n}' for n, q in pris.most_common()))
        maj_retrait(True)

    def dessiner():
        for w in st['grilles']:
            w.destroy()
        st['grilles'] = []
        cpt = compte()
        voir_p = bool(pal_var.get())
        h_t = (70 if cpt is not None else 54) + (16 if voir_p else 0)
        st['paliers'] = []                             # (nom, palier) — tests invisibles
        filtre, trier = filtre_var.get(), bool(tri_var.get())
        caches = 0
        manque_tot = 0
        st['etat'] = []                                # (nom, besoin, en stock) — tests invisibles
        secs_, reste = ressources.bilan(pl, cpt) if cpt is not None else (secs, None)
        for i_s, (titre, aide, lignes) in enumerate(secs_):
            # matières premières : stock encore libre après déduction ; 25/11 : par le TITRE (la section disparaît quand
            # tout est couvert, les Blocs passaient alors en 1er et étaient comparés au reste : « manque » à tort)
            ref = reste if titre.startswith('Matières') else cpt
            # 30/11 : filtre / tri par palier ; le bilan « à compléter » compte aussi les ressources cachées
            pal = {k: palier(ln[0]) for k, ln in enumerate(lignes)}
            if cpt is not None and titre.startswith('Matières'):
                manque_tot += sum(1 for k, (iid, nom, q, _d) in enumerate(lignes)
                                  if not garder(filtre, pal[k]) and ressources.en_stock(iid, nom, ref) < q)
            gardees = [k for k in range(len(lignes)) if garder(filtre, pal[k])]
            caches += len(lignes) - len(gardees)
            if trier:
                gardees.sort(key=lambda k: (pal[k][0] if pal[k] else 99))
            if not gardees:
                continue
            lignes = [lignes[k] for k in gardees]
            pal = {i: pal[k] for i, k in enumerate(gardees)}
            h = tk.Frame(inner, bg=CARD)
            h.pack(fill='x', pady=(14, 4))
            tk.Label(h, text=titre, font=(FONT, 11, 'bold'), fg=INK, bg=CARD).pack(side='left')
            # 03/12 : aide traduite seule (ses « , » empêchaient la traduction du tout)
            tk.Label(h, text=f'  ({len(lignes)}) · ' + langue.tr(aide), font=(FONT, 9), fg=MUTED,
                     bg=CARD).pack(side='left')
            g = tk.Frame(inner, bg=CARD)
            g.pack(fill='x')
            st['grilles'] += [h, g]
            for k, (iid, nom, q, det) in enumerate(lignes):
                a = ressources.en_stock(iid, nom, ref) if cpt is not None else None
                bord = EDGE if a is None else (OK if a >= q else MANQUE)
                t = tk.Frame(g, bg=TUILE, highlightthickness=1, highlightbackground=bord, width=240, height=h_t)
                t.grid(row=k // COLS, column=k % COLS, padx=(0, 8), pady=(0, 8), sticky='w')
                t.grid_propagate(False)
                t.pack_propagate(False)
                im = _icone(win._images, iid, nom)
                tk.Label(t, image=im, bg=TUILE, width=40, height=40).pack(side='left', padx=(6, 6)) if im else \
                    tk.Label(t, text='•', fg=MUTED, bg=TUILE, width=4, font=(FONT, 14)).pack(side='left', padx=(2, 4))
                col = tk.Frame(t, bg=TUILE)
                col.pack(side='left', fill='both', expand=True)
                nom_aff = langue.tr(nom)        # 03/12 : nom traduit ici (« 695 × Terre… » restait en français)
                court = nom_aff if len(nom_aff) <= 30 else nom_aff[:28] + '…'
                tk.Label(col, text=f'{q:,}'.replace(',', ' ') + ' × ' + court, font=(FONT, 9, 'bold'), fg=INK,
                         bg=TUILE, anchor='w').pack(fill='x', pady=(6, 0))
                if det:
                    tk.Label(col, text=det if len(det) <= 40 else det[:38] + '…', font=(FONT, 8), fg=MUTED,
                             bg=TUILE, anchor='w').pack(fill='x')
                if voir_p:
                    pa = pal[k]
                    st['paliers'].append((nom, pa))
                    tk.Label(col, text=(f'T{pa[0]} · niveaux {pa[1]}–{pa[2]}' if pa else 'palier inconnu'),
                             font=(FONT, 8), fg=COUL_PALIER.get(pa[3], MUTED) if pa else MUTED, bg=TUILE,
                             anchor='w').pack(fill='x')
                if a is not None:
                    st['etat'].append((nom, q, a))
                    f = lambda n: f'{n:,}'.replace(',', ' ')
                    if a >= q:
                        txt_ = f'✔ en stock : {f(a)}'
                    else:
                        txt_ = f'✘ manque {f(q - a)}' + (f' (en stock : {f(a)})' if a else '')
                        if titre.startswith('Matières'):
                            manque_tot += 1
                    tk.Label(col, text=txt_, font=(FONT, 8, 'bold'), fg=OK if a >= q else MANQUE, bg=TUILE,
                             anchor='w').pack(fill='x')
        l_filtre.config(text=f'{caches} ressource(s) cachée(s) par le filtre' if caches else '')
        if chemin_monde:
            possible = cpt is not None and not ressources.a_retirer(pl, cpt)[1]
            st['retrait_possible'] = possible
            maj_retrait(possible)
            l_bilan.config(text='' if cpt is None else
                           ('toutes les matières premières sont en stock' if not manque_tot else
                            f'{manque_tot} matière(s) première(s) à compléter'))
        if detail.get('t') is not None:                # garder le détail texte en bas
            detail['t'].pack_forget()
            detail['t'].pack(fill='x', pady=(14, 0))

    detail = {'t': None}
    if chemin_monde:                                   # 26/11 : reprise de la case Comparer et de la base retenues
        ch = fej.lire_choix(dossier_c, monde_c)
        if ch['comparer']:
            cmp_var.set(True)
            activer()
            if cmp_var.get():
                nom_z = next((n for n, z in st['choix'].items() if z == ch['zone']), None)
                if nom_z is None and ch['base'] in st['choix']:
                    nom_z = ch['base']
                if nom_z is not None:
                    base_var.set(nom_z)
                elif ch['base']:                       # base disparue : affichée telle quelle, jamais remplacée
                    base_var.set(ch['base'])
                    st['choix'].setdefault(ch['base'], ch['zone'])
    dessiner()

    def montrer_texte():
        if detail['t'] is not None:
            detail['t'].destroy()
            detail['t'] = None
            b_det.config(text='📄  Détail texte')
            return
        t = tk.Text(inner, width=130, height=30, font=('Consolas', 9), bg='#1f232a', fg='#e6e9ee', wrap='none',
                    relief='flat', padx=8, pady=6)
        t.insert('1.0', txt)
        t.config(state='disabled')
        t.pack(fill='x', pady=(14, 0))
        detail['t'] = t
        b_det.config(text='📄  Masquer le détail')
        win.after(50, lambda: cv.yview_moveto(1.0))

    def copier_txt():
        win.clipboard_clear()
        win.clipboard_append(txt)
        log('ressources copiées dans le presse-papiers')

    def enregistrer_txt():
        p = os.path.splitext(chemin_plan)[0] + '_ressources.txt'
        open(p, 'w', encoding='utf-8').write(txt)
        log(f'ressources enregistrées : {os.path.basename(p)}')
        os.startfile(p)

    def fabrication():
        cpt = compte()
        win._fab = ouvrir_fabrication(win, pl, chemin_plan, cpt, base_var.get(), log,
                                      afficher=lambda p: fej.afficher(root, p, moteur, log))

    _bouton(bot, '🛠  Liste de fabrication', fabrication).pack(side='left', padx=(0, 6))
    win._fabrication = fabrication
    b_det = _bouton(bot, '📄  Détail texte', montrer_texte)
    b_det.pack(side='left', padx=(0, 6))
    _bouton(bot, '📋  Copier', copier_txt).pack(side='left', padx=(0, 6))
    _bouton(bot, '💾  Enregistrer en .txt', enregistrer_txt).pack(side='left', padx=(0, 6))
    _bouton(bot, 'Fermer', win.destroy).pack(side='right')
    win._sections = secs                               # tests invisibles
    win._st, win._cmp, win._base, win._dessiner, win._activer = st, cmp_var, base_var, dessiner, activer
    win._basculer_retrait = basculer_retrait
    win._palier, win._basculer_palier = pal_var, basculer_palier
    win._filtre_palier, win._tri_palier, win._cb_filtre = filtre_var, tri_var, cb_f
    win._retenir = retenir
    return win
