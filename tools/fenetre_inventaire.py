"""Fenêtre « 🔎 Chercher dans les coffres » du compagnon (ancien « Où est mon fer ? ») : cherche un objet dans les
coffres d'une base ou de toutes les bases du monde, et montre sur une carte vue du dessus le(s) coffre(s) où il est.

Lecture SEULE de la sauvegarde du jeu (tools/inventaire.py, tools/carte_base.py) ; la liste se met à jour toute
seule à chaque nouvelle sauvegarde du jeu (toutes les 30 s environ) tant que la fenêtre est ouverte.
Noms des bases donnés par demande : compagnon/noms_bases.json ({monde: {zone: nom}}).
"""
import datetime
import json
import math
import os
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import carte_base
import inventaire
import regrouper

BG, CARD, EDGE, INK, MUTED, ACCENT, FIELD, FONT = ('#1b1e24', '#252a33', '#343b47', '#e6e3dc', '#9aa1ad',
                                                     '#3d6f91', '#2e3440', 'Segoe UI')
TITRE = 'Chercher dans les coffres'
NOMS_BASES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon',
                          'noms_bases.json')
TOUTES = 'Toutes les bases'
CARTE = 440                                            # côté de la carte (px)
ZOOM_MAX = 36                                          # px par 0,5 m au zoom maximal
VUE_MIN = 24                                           # zoom direct : au moins 12 m de côté (24 × 0,5 m)


AIDE_BG, AIDE_FG = '#2c323d', '#c4c9d2'           # panneau d'aide déplié (comme les cartes de l'appli)


def _bulle(w, texte, delai=400, largeur=520):
    """infobulle après `delai` ms immobile sur w (version locale de compagnon.add_tip)"""
    st = {'job': None, 'win': None}

    def cacher(_e=None):
        if st['job']:
            w.after_cancel(st['job'])
            st['job'] = None
        if st['win'] is not None:
            try:
                st['win'].destroy()
            except tk.TclError:
                pass
            st['win'] = None

    def montrer_():
        st['job'] = None
        if not w.winfo_exists():
            return
        tw = tk.Toplevel(w)
        tw.wm_overrideredirect(True)
        tw.attributes('-topmost', True)
        tk.Label(tw, text=texte, font=(FONT, 9), fg=INK, bg='#323844', justify='left', wraplength=largeur,
                 padx=10, pady=7, highlightthickness=1, highlightbackground=ACCENT).pack()
        tw.update_idletasks()
        x = min(w.winfo_pointerx() + 14, w.winfo_screenwidth() - tw.winfo_reqwidth() - 8)
        y = w.winfo_pointery() + 18
        if y + tw.winfo_reqheight() > w.winfo_screenheight() - 40:
            y = w.winfo_pointery() - tw.winfo_reqheight() - 10
        tw.wm_geometry(f'+{x}+{y}')
        st['win'] = tw

    def entrer(_e=None):
        cacher()
        st['job'] = w.after(delai, montrer_)
    w.bind('<Enter>', entrer, add='+')
    w.bind('<Leave>', cacher, add='+')
    w.bind('<ButtonPress>', cacher, add='+')


def pastille_aide(parent, texte, panneau_dans, bg=CARD, place=None, largeur=1100):
    """25/11 : pastille « ⓘ Aide » comme sur les cartes de l'appli (compagnon.help_icon) : survol = bulle,
    clic = aide dépliée dans `panneau_dans` (re-clic = repliée) ; thème Enshrouded = pastille façon touche du jeu.
    place = options de pack du panneau (ex. {'before': w}). Renvoie la pastille (._panneau, ._basculer : tests)."""
    w = tk.Label(parent, text='ⓘ  Aide', font=(FONT, 9), fg='#8fb8d8', bg=bg, cursor='hand2', padx=6)
    st = {'fg': '#8fb8d8', 'theme': False, 'vu': False}
    try:
        import theme_enshrouded as _th
        if _th.actif():
            st['theme'], st['fg'] = _th, '#e8dfc8'
    except Exception:                                 # thème absent : pastille simple
        pass

    def habiller(txt):
        w.config(text=txt)
        if st['theme']:
            import tkinter.font as tkf
            f_ = tkf.Font(root=w, font=w.cget('font'))
            w.config(image=st['theme'].badge_tk(w, f_.measure(txt) + 14, f_.metrics('linespace') + 6),
                     compound='center', padx=0, pady=0, fg=st['fg'])
    habiller('ⓘ  Aide')
    panneau = tk.Frame(panneau_dans, bg=AIDE_BG)
    lab = tk.Label(panneau, text=texte, font=(FONT, 9), fg=AIDE_FG, bg=AIDE_BG, justify='left', anchor='w',
                   wraplength=largeur, padx=12, pady=8)
    lab.pack(fill='x')
    panneau.bind('<Configure>', lambda e: lab.config(wraplength=max(200, e.width - 30)), add='+')

    def basculer():
        st['vu'] = not st['vu']
        if st['vu']:
            panneau.pack(fill='x', pady=(2, 6), **(place or {}))
            habiller('ⓘ  Masquer l\'aide')
        else:
            panneau.pack_forget()
            habiller('ⓘ  Aide')
    w.bind('<Enter>', lambda e: w.config(fg='white'), add='+')
    w.bind('<Leave>', lambda e: w.config(fg=st['fg']), add='+')
    w.bind('<Button-1>', lambda e: basculer(), add='+')
    _bulle(w, texte)
    w._panneau, w._basculer, w._texte = panneau, basculer, texte
    return w


AIDE_CHERCHER = ('Tape le nom d\'un objet (sans se soucier des accents) : le total, puis le détail coffre par coffre '
                 'avec sa base. Champ vide = tout l\'inventaire.\n'
                 '« Chercher dans » = une base ou toutes ; « Renommer la base » = son nom dans l\'appli.\n'
                 'Clic sur un objet ou un coffre = le(s) coffre(s) surligné(s) sur la carte de la base. '
                 'Double-clic = déplier / replier.\n'
                 'La liste se met à jour toute seule à chaque sauvegarde du jeu (toutes les 30 s environ).')
AIDE_CARTE = ('Nord en haut, vu du dessus : couleur du bloc le plus haut (plus clair = plus haut).\n'
              'Carrés = coffres ; ORANGE = celui que tu cherches. Survol d\'un coffre = son nom.\n'
              'Molette = zoom, glisser = déplacer, double-clic = vue entière.')
AIDE_REGROUPER = ('Carte : VERT = coffre où tout rassembler (conseillé : celui qui en a le plus et a la place), '
                  'ORANGE = coffres à vider. Clic sur un objet = choisir un autre coffre de destination '
                  '(le choix s\'affiche au-dessus des boutons).\n'
                  '« Regrouper en jeu » = fait EN DIRECT par le mod Flameforger (jeu lancé, près de la base). '
                  'Rien n\'est changé si un coffre a bougé ou s\'il manque quelque chose ; « Annuler » en jeu annule.')
REGROUPER_COURT = 'Carte : VERT = où tout rassembler · ORANGE = coffres à vider.'


REGLAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon',
                        'fantome_reglages.json')


def ateliers_voulus():
    """24/12 : case « Chercher aussi dans les ateliers » (page Chercher, DÉCOCHÉE par défaut)"""
    try:
        return bool(json.load(open(REGLAGES, encoding='utf-8')).get('chercher_ateliers', False))
    except (OSError, ValueError):
        return False


def garder_ateliers(oui):
    """écrit la case dans les réglages, les autres clés gardées"""
    try:
        d = json.load(open(REGLAGES, encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    d['chercher_ateliers'] = bool(oui)
    try:
        os.makedirs(os.path.dirname(REGLAGES), exist_ok=True)
        with open(REGLAGES, 'w', encoding='utf-8') as f:
            json.dump(d, f)
    except OSError:
        pass


def tri_voulu():
    """14/12 : case « Bouton Trier la banque en jeu » (Paramètres, DÉCOCHÉE par défaut)"""
    if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tri_en_jeu.py')):
        return False                                   # mod perso seulement (absent du paquet publié)
    try:
        return bool(json.load(open(REGLAGES, encoding='utf-8')).get('tri_banque', False))
    except (OSError, ValueError):
        return False


def _noms_bases():
    try:
        return json.load(open(NOMS_BASES, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


CHEMINS = {}                   # monde (« world0 ») -> chemin de sa sauvegarde (pour lire les noms donnés en jeu)


def numero_base(zone):
    """« base06 » -> « base 6 »"""
    return f'base {int(zone[4:]) if zone and zone[4:].isdigit() else zone}'


def nom_jeu(monde, zone, chemin=None):
    """nom donné EN JEU à l'autel de flamme de cette base (sauvegarde, lecture seule) ou None"""
    chemin = chemin or CHEMINS.get(monde)
    if not (zone and chemin and os.path.exists(chemin)):
        return None
    try:
        return carte_base.noms_jeu(chemin).get(zone)
    except OSError:
        return None


def nom_base(monde, zone, chemin=None):
    """25/11 (demande : vrai nom au lieu de « Base 6 ») : nom donné dans l'appli > nom donné en jeu à l'autel de
    flamme > « Base 6 ». Un nom est suivi du n° en petit : « FOB (base 6) » (deux bases du même nom restent
    distinctes dans les listes)."""
    if not zone:
        return 'Hors base'
    n = _noms_bases().get(monde, {}).get(zone) or nom_jeu(monde, zone, chemin)
    if n:
        return f'{n} ({numero_base(zone)})'
    return numero_base(zone).capitalize()


def ouvrir(root, chemin, nom_monde='', texte='', log=print, montrer=None, onglet=None):
    """ouvre (ou ramène devant) la fenêtre « 📦 Coffres » ; `texte` = recherche de départ ; montrer(coffre) =
    « 📍 Montrer en jeu » (fantôme, fourni par le compagnon) ; onglet = 'suivis' / 'chercher' (None : le dernier
    ouvert, « Objets suivis » la 1re fois) ; renvoie la fenêtre"""
    deja = getattr(root, '_fen_inventaire', None)
    if deja is not None and deja.winfo_exists():
        if onglet:
            deja._onglet(onglet)
        deja.deiconify()
        deja.lift()
        return deja
    win = tk.Toplevel(root)
    root._fen_inventaire = win
    # 25/11 : comme les autres fenêtres de l'appli (Ressources, Matériaux…) : rattachée à l'appli ; menu en jeu
    # (appli « toujours devant ») -> elle aussi toujours devant, sinon elle passait derrière le jeu
    win.transient(root)
    try:
        if int(root.attributes('-topmost')):
            win.attributes('-topmost', True)
    except (tk.TclError, ValueError):
        pass
    win.title(f'Coffres — monde « {nom_monde} »' if nom_monde else 'Coffres')
    win.configure(bg=CARD)
    win.minsize(1180, 600)
    tk.Frame(win, bg=ACCENT, height=4).pack(fill='x')
    construire(win, root, chemin, texte=texte, log=log, montrer=montrer, onglet=onglet, large=True)
    win.bind('<Escape>', lambda e: win.destroy())
    return win


def construire(win, root, chemin, texte='', log=print, montrer=None, onglet=None, large=False, molette=None,
               dossier=None, pid_jeu=None):
    """30/11 : contenu « Coffres » dans `win` (fenêtre à part, ou page « Coffres » de l'appli) : deux
    onglets « Objets suivis » (tools/fenetre_coffres.py) et « Chercher » (l'ancienne fenêtre « Chercher dans les
    coffres », tout ce qui suit). large=False (page de l'appli, ~800 px) : carte SOUS la liste.
    molette(widget) : la molette sur ce widget ne fait pas défiler l'appli (liste, carte). Renvoie `win`."""
    monde = os.path.splitext(os.path.basename(chemin))[0]
    CHEMINS[monde] = chemin                            # noms des bases donnés en jeu (nom_base)
    win._chemin = chemin
    ttk.Style(win).configure('Inv.Dark.Treeview', rowheight=26)
    barre = tk.Frame(win, bg=CARD)
    barre.pack(fill='x', padx=18, pady=(10, 0))
    tk.Frame(win, bg=EDGE, height=1).pack(fill='x', padx=18)
    p_chercher = tk.Frame(win, bg=CARD)                # créée avant : 1re zone de saisie / liste = la recherche
    p_suivis = tk.Frame(win, bg=CARD)
    pages = {'suivis': p_suivis, 'chercher': p_chercher}
    b_onglets = {}

    def montrer_onglet(nom_):
        root._coffres_onglet = nom_
        for k_, p_ in pages.items():
            if k_ == nom_:
                p_.pack(fill='both', expand=True)
            else:
                p_.pack_forget()
        for k_, b_ in b_onglets.items():
            b_.config(bg=ACCENT if k_ == nom_ else '#323946', fg=INK if k_ == nom_ else MUTED)
        if nom_ == 'chercher':
            ent.focus_set()
        elif st_suivis.get('entree') is not None:
            st_suivis['entree'].focus_set()
    for k_, t_ in (('suivis', 'Objets suivis'), ('chercher', 'Chercher')):
        b_onglets[k_] = tk.Button(barre, text=t_, font=(FONT, 10, 'bold'), relief='flat', padx=16, pady=5,
                                  activebackground='#4d86ad', activeforeground=INK, cursor='hand2', bd=0,
                                  command=lambda k_=k_: montrer_onglet(k_))
        b_onglets[k_].pack(side='left', padx=(0, 4))
    st_suivis = {}
    top = tk.Frame(p_chercher, bg=CARD)
    top.pack(fill='x', padx=18, pady=(12, 6))
    # 25/11 : le long texte d'aide est rangé dans la pastille « ⓘ Aide » (survol = bulle, clic = dépliée)
    l_tit = tk.Frame(top, bg=CARD)
    l_tit.pack(fill='x')
    tk.Label(l_tit, text=TITRE, font=(FONT, 13, 'bold'), fg=INK, bg=CARD).pack(side='left')
    tk.Label(l_tit, text='   un objet, ou vide = tout l\'inventaire', font=(FONT, 9), fg=MUTED,
             bg=CARD).pack(side='left', pady=(4, 0))
    row = tk.Frame(top, bg=CARD)
    aide_haut = pastille_aide(l_tit, AIDE_CHERCHER, top, place={'before': row})
    aide_haut.pack(side='right')
    row.pack(fill='x', pady=(8, 0))
    var = tk.StringVar(value=texte)
    ent = tk.Entry(row, textvariable=var, font=(FONT, 12), bg=FIELD, fg=INK, insertbackground=INK, relief='flat',
                   width=28)
    ent.pack(side='left', ipady=4)
    tk.Label(row, text='   Chercher dans :', font=(FONT, 10), fg=INK, bg=CARD).pack(side='left')
    base_var = tk.StringVar(value=TOUTES)
    cb = ttk.Combobox(row, textvariable=base_var, state='readonly', width=30, font=(FONT, 10))
    cb.pack(side='left', padx=(6, 4))
    at_var = tk.BooleanVar(value=ateliers_voulus())

    def ateliers_change():
        garder_ateliers(at_var.get())
        if lire(force=True):
            remplir()
    cb_at = tk.Checkbutton(top, text='Chercher aussi dans les ateliers', variable=at_var, command=ateliers_change,
                           bg=CARD, font=(FONT, 9), activebackground=CARD, fg=INK, activeforeground=INK,
                           selectcolor=FIELD, cursor='hand2', anchor='w')
    cb_at.pack(fill='x', pady=(4, 0), after=row)
    _bulle(cb_at, "Ajoute à la liste ce qu'il y a dans les ateliers, entrées et sorties : fonderie, four, métier à "
                  "tisser…")
    row_b = row
    if not large:                                      # 30/11 : page de l'appli (étroite) : boutons à la ligne
        row_b = tk.Frame(top, bg=CARD)
        row_b.pack(fill='x', pady=(6, 0), after=cb_at)
    b_ren = tk.Button(row_b, text='Renommer la base', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                      activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=8)
    b_ren.pack(side='left', padx=4)
    # 25/11 : « 🧺 Regrouper les coffres » = objets éparpillés de la base + regroupement en direct (mod)
    b_reg = tk.Button(row_b, text='Regrouper les coffres', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                      activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=8)
    b_reg.pack(side='left', padx=(12, 4))
    # 14/12 (demande : « juste une commande pour trier ») : coffres de la base vidés dans les coffres triés, EN
    # DIRECT par le mod (tri_en_jeu.py) ; bouton montré seulement si la case des Paramètres est cochée
    b_tri = tk.Button(row_b, text='Trier la banque en jeu', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                      activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=8,
                      command=lambda: trier_banque())
    _bulle(b_tri, "Vide les autres coffres de la base (butin…) dans les coffres triés « SECTION - BRUT » / "
                  "« SECTION - FABRIQUÉ », les plus proches de l'entrée d'abord. Jeu lancé, près de la base. "
                  "Objets empilables seulement ; Annuler le défait.")

    def maj_bouton_tri():
        if tri_voulu():
            if not b_tri.winfo_ismapped():
                b_tri.pack(side='left', padx=(4, 4), after=b_reg)
        else:
            b_tri.pack_forget()
    maj_bouton_tri()
    root._maj_tri_banque = maj_bouton_tri               # case des Paramètres : bouton montré / caché tout de suite

    def trier_banque():
        import tri_en_jeu
        if not tri_en_jeu.lancer(root, chemin, log=log):
            l_info.config(text='Patiente : une opération du mod est déjà en cours.')
    l_info = tk.Label(top, text='', font=(FONT, 9), fg=MUTED, bg=CARD)
    l_info.pack(anchor='w', pady=(6, 0))
    l_at = tk.Label(top, text='', font=(FONT, 9), fg=MUTED, bg=CARD)   # ateliers lus : montrée avec la case

    mid = tk.Frame(p_chercher, bg=CARD)
    mid.pack(fill='both', expand=True, padx=18, pady=(4, 14))
    # barre du mode « Regrouper » (cachée en mode recherche)
    bas = tk.Frame(p_chercher, bg=CARD)
    l_reg = tk.Label(bas, text='', font=(FONT, 9), fg=INK, bg=CARD, wraplength=1120, justify='left', anchor='w')
    l_reg.pack(side='top', fill='x', pady=(0, 6))
    # 25/11 : coffre de destination de l'objet choisi (le conseillé coché d'office), affiché au-dessus
    f_dest = tk.Frame(bas, bg=CARD)
    dest_var = tk.StringVar(value='aucun')
    b_reg_un =tk.Button(bas, text='Regrouper en jeu (cet objet)', font=(FONT, 9), bg=ACCENT, fg=INK,
                         relief='flat', activebackground='#4d86ad', activeforeground=INK, cursor='hand2', padx=10,
                         pady=3, state='disabled', command=lambda: regrouper_en_jeu(False))
    b_reg_un.pack(side='left')
    b_reg_tout = tk.Button(bas, text='Tout regrouper en jeu', font=(FONT, 9), bg='#4a5262', fg=INK,
                           relief='flat', activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=10,
                           pady=3, state='disabled', command=lambda: regrouper_en_jeu(True))
    b_reg_tout.pack(side='left', padx=(8, 0))
    aide_reg = pastille_aide(bas, AIDE_REGROUPER, bas, place={'after': l_reg})
    aide_reg.pack(side='left', padx=(12, 0))
    droite = tk.Frame(mid, bg=CARD)
    if large:
        droite.pack(side='right', fill='y', padx=(14, 0))
    else:                                              # page de l'appli (étroite) : carte sous la liste
        droite.pack(side='bottom', fill='x', pady=(12, 0))
    l_carte = tk.Label(droite, text='Carte de la base', font=(FONT, 10, 'bold'), fg=INK, bg=CARD,
                       wraplength=CARTE, justify='left')
    l_carte.pack(anchor='w')
    cv = tk.Canvas(droite, width=CARTE, height=CARTE, bg=BG, highlightthickness=1, highlightbackground=EDGE)
    cv.pack(pady=(4, 4))
    l_leg = tk.Frame(droite, bg=CARD)
    l_leg.pack(fill='x')
    tk.Label(l_leg, text='Nord en haut · carrés = coffres', font=(FONT, 8), fg=MUTED, bg=CARD).pack(side='left')
    l_survol = tk.Label(droite, text='', font=(FONT, 9), fg=INK, bg=CARD, wraplength=CARTE, justify='left')
    aide_carte = pastille_aide(l_leg, AIDE_CARTE, droite, place={'before': l_survol}, largeur=CARTE - 30)
    aide_carte.pack(side='right')
    l_survol.pack(anchor='w', pady=(4, 0))
    b_jeu = tk.Button(droite, text='Montrer ce coffre en jeu', font=(FONT, 9), bg='#4a5262', fg=INK,
                      relief='flat', activebackground='#3d6f91', activeforeground=INK, cursor='hand2', padx=10, pady=3,
                      state='disabled', command=lambda: montrer_coffre())
    if montrer is not None:
        b_jeu.pack(anchor='w', pady=(8, 0))

    tv = ttk.Treeview(mid, columns=('qte', 'base', 'ou'), style='Inv.Dark.Treeview', selectmode='browse',
                      height=12 if not large else 10)
    tv.heading('#0', text='Objet / coffre', anchor='w')
    tv.heading('qte', text='Quantité', anchor='e')
    tv.heading('base', text='Base', anchor='w')
    tv.heading('ou', text='Où', anchor='w')
    tv.column('#0', width=300, anchor='w')
    tv.column('qte', width=70, anchor='e', stretch=False)
    tv.column('base', width=110, anchor='w', stretch=False)
    tv.column('ou', width=200, anchor='w')
    tv.tag_configure('objet', font=(FONT, 10, 'bold'))
    tv.tag_configure('loin', foreground=MUTED)
    sb = ttk.Scrollbar(mid, orient='vertical', command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side='left', fill='both', expand=True)
    sb.pack(side='left', fill='y')

    st = {'cle': None, 'liste': [], 'quand': '', 'apres': None, 'zones': [], 'lignes': {}, 'images': {},
          'carte': None, 'carte_zone': None, 'marques': {}, 'vue': {}, 'zone_vue': None, 'cibles': [],
          'mode': 'chercher', 'props': [], 'faits': set(), 'cle_faits': None, 'en_cours': False, 'principal': None,
          'dest_p': None, 'dest_opts': []}
    # 25/11 : coffres de destination choisis {(zone, itemId): cle_coffre}, gardés tant que l'appli tourne
    # (fenêtre refermée puis rouverte comprise) ; « Tout regrouper » les suit aussi
    if not isinstance(getattr(root, '_regrouper_dest', None), dict):
        root._regrouper_dest = {}
    st['dest'] = root._regrouper_dest

    def icone(nom):
        if nom not in st['images']:
            im = None
            try:
                import icones_objets
                p = icones_objets.chemin_nom(nom)
                if p:
                    im = tk.PhotoImage(file=p)
                    f = max(1, round(max(im.width(), im.height()) / 22))
                    im = im.subsample(f) if f > 1 else im
            except Exception:                          # icône absente ou illisible : pas d'image
                im = None
            st['images'][nom] = im
        return st['images'][nom]

    def zones_utiles():
        """[(zone, nom affiché, nb de coffres)] des bases qui ont des coffres"""
        cpt = {}
        for c in st['liste']:
            cpt[c['zone']] = cpt.get(c['zone'], 0) + (0 if c.get('atelier') else 1)
        return [(z, nom_base(monde, z), n) for z, n in sorted(cpt.items(), key=lambda kv: str(kv[0]))]

    def maj_choix():
        zs = zones_utiles()
        st['choix'] = {TOUTES: None}
        vals = [TOUTES]
        for z, n, k in zs:
            v = f'{n} — {k} coffre(s)'
            st['choix'][v] = z
            vals.append(v)
        cb.config(values=vals)
        if base_var.get() not in st['choix']:
            ancien = st.get('zone_choisie')
            base_var.set(next((v for v, z in st['choix'].items() if z == ancien and z), TOUTES))
        b_ren.config(state='normal' if st['choix'].get(base_var.get()) else 'disabled')

    def lire(force=False):
        try:
            s_ = os.stat(chemin)
        except OSError as ex:
            l_info.config(text=f'sauvegarde introuvable ({ex.strerror})')
            return False
        cle = (s_.st_mtime_ns, s_.st_size)
        if cle == st['cle'] and not force:
            return False
        try:
            st['liste'] = inventaire.coffres(chemin)
            if at_var.get():
                st['liste'] = list(st['liste']) + list(inventaire.ateliers(chemin))
            st['zones'] = carte_base.zones(chemin)
        except Exception as ex:                       # sauvegarde en cours d'écriture : on réessaiera
            log(f'« Chercher dans les coffres » : lecture impossible ({ex!r})')
            return False
        for c in st['liste']:
            c['zone'] = carte_base.zone_de(st['zones'], c['pos'])
        st['cle'] = cle
        st['quand'] = datetime.datetime.fromtimestamp(s_.st_mtime).strftime('%H:%M:%S')
        st['carte_zone'] = None                        # carte à refaire (blocs changés)
        maj_choix()
        return True

    def ou(c):
        p = c['pos']
        v = None if c['nom'] else inventaire.voisin(c, st['liste'])
        pres = f'près de « {v["nom"]} » · ' if v else ''
        return f'{pres}x {p[0]:.0f} · z {p[2]:.0f} · h {p[1]:.0f}'

    def remplir(*_a):
        ouverts = {tv.item(i, 'text').strip() for i in tv.get_children('') if tv.item(i, 'open')}
        tv.delete(*tv.get_children(''))
        st['lignes'] = {}
        t = var.get()
        zc = st['choix'].get(base_var.get()) if st.get('choix') else None
        st['zone_choisie'] = zc
        if st['mode'] == 'regrouper':
            return remplir_regrouper(t, zc, ouverts)
        liste = [c for c in st['liste'] if zc is None or c['zone'] == zc]
        res = inventaire.chercher(liste, t)
        for nom, tot, cs in res[:400]:
            loin = inventaire.rang_mot(nom, t) == 2
            bases = sorted({nom_base(monde, c['zone']) for c, _q in cs})
            im = icone(nom)
            na = sum(1 for c, _q in cs if c.get('atelier'))
            nc = len(cs) - na
            ou_c = (f'{nc} coffre(s)' if not na else f'{na} atelier(s)' if not nc
                    else f'{nc} coffre(s), {na} atelier(s)')
            iid = tv.insert('', 'end', text=' ' + nom, values=(tot, ', '.join(bases), ou_c),
                            open=(nom in ouverts or (bool(t.strip()) and len(res) <= 6)),
                            tags=('objet',) + (('loin',) if loin else ()), **({'image': im} if im else {}))
            st['lignes'][iid] = ('objet', nom, cs)
            for c, q in cs:
                j = tv.insert(iid, 'end', text='    ' + inventaire.libelle(c),
                              values=(q, nom_base(monde, c['zone']), ou(c)), tags=('loin',) if loin else ())
                st['lignes'][j] = ('coffre', nom, [(c, q)])
        cof = [c for c in liste if not c.get('atelier')]
        n_pleins = sum(1 for c in cof if c['n'])
        ici = 'toutes les bases' if zc is None else nom_base(monde, zc)
        l_info.config(text=f'{len(cof)} coffres lus dans {ici} ({n_pleins} non vides) · sauvegarde du jeu de '
                           f'{st["quand"]}' + (f' · {len(res)} objet(s) trouvé(s)' if t.strip() else ''))
        if at_var.get():
            ats = [c for c in liste if c.get('atelier')]
            l_at.config(text=f'{len(ats)} atelier(s) lus ({sum(1 for c in ats if c["objets"])} non vides)')
            l_at.pack(anchor='w', after=l_info)
        else:
            l_at.pack_forget()
        if t.strip() and not res:
            vide = (f'Aucun « {t.strip()} » dans les coffres ni les ateliers de {ici}.' if at_var.get()
                    else f'Aucun « {t.strip()} » dans les coffres de {ici}.')
            tv.insert('', 'end', text=vide, tags=('loin',))
        if not tv.selection():
            dessiner(zc, [])

    # ---------- carte ----------
    def dessiner(zone, cibles, cadrer=False, principal=None):
        """carte de `zone` (None = base du 1er coffre ciblé), coffres `cibles` [(coffre, quantité)] en orange ;
        cadrer = zoom direct sur les coffres ciblés (clic dans la liste) ; principal (25/11, Regrouper) = coffre où
        tout rassembler, en VERT"""
        if zone is None and cibles:
            parz = {}
            for c, q in cibles:
                parz[c['zone']] = parz.get(c['zone'], 0) + q
            zone = max(parz, key=parz.get)
        if zone is None:
            zs = zones_utiles()
            zone = zs[0][0] if len(zs) == 1 else None
        cv.delete('all')
        st['marques'] = {}
        st['zone_vue'], st['cibles'], st['principal'] = zone, cibles, principal
        if zone is None:
            l_carte.config(text='Carte de la base')
            cv.create_text(CARTE / 2, CARTE / 2, text='Choisis un objet ou un coffre dans la liste\npour voir où il '
                                                      'est.', fill=MUTED, font=(FONT, 10), justify='center')
            return
        try:
            if st['carte_zone'] != zone:
                c_ = carte_base.carte(chemin, zone)
                im = tk.PhotoImage(data=c_['ppm'], format='ppm')
                st['carte'] = (c_, im, max(1, CARTE // max(c_['l'], c_['h'])))
                st['carte_zone'] = zone
        except Exception as ex:
            log(f'carte de la base {zone} impossible ({ex!r})')
            cv.create_text(CARTE / 2, CARTE / 2, text='Carte indisponible', fill=MUTED, font=(FONT, 10))
            return
        c_, src, f = st['carte']
        L, H = c_['l'], c_['h']

        def carte_xy(c):                               # position du coffre en pixels de la carte (1 px = 0,5 m)
            return c['pos'][0] * 2 - c_['mn'][0], H - (c['pos'][2] * 2 - c_['mn'][1])
        v = st['vue']
        if v.get('zone') != zone:
            v.update(zone=zone, z=1, cx=L / 2, cy=H / 2)
        zmax = max(1, int(ZOOM_MAX / f))
        ici = [carte_xy(c) for c, _q in cibles if c['zone'] == zone]
        if cadrer and ici:                             # zoom direct : coffre(s) cherché(s) bien visibles
            xs, ys = [x for x, _y in ici], [y for _x, y in ici]
            large = max(VUE_MIN, 1.6 * max(max(xs) - min(xs), max(ys) - min(ys)))
            v['z'] = max(1, min(zmax, int(CARTE / large / f)))
            v['cx'], v['cy'] = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        v['z'] = max(1, min(zmax, v['z']))
        sc = f * v['z']
        demi = CARTE / (2 * sc)
        for k_, n_ in (('cx', L), ('cy', H)):          # la vue reste sur la carte
            v[k_] = n_ / 2 if n_ <= 2 * demi else min(max(v[k_], demi), n_ - demi)
        cx, cy = v['cx'], v['cy']

        def ecran(mx, my):
            return CARTE / 2 + (mx - cx) * sc, CARTE / 2 + (my - cy) * sc
        x0, y0 = max(0, math.floor(cx - demi)), max(0, math.floor(cy - demi))
        x1, y1 = min(L, math.ceil(cx + demi)), min(H, math.ceil(cy + demi))
        if x1 > x0 and y1 > y0:
            st['image_vue'] = src.copy(from_coords=(x0, y0, x1, y1), zoom=sc) if sc > 1 else \
                src.copy(from_coords=(x0, y0, x1, y1))
            cv.create_image(*ecran(x0, y0), image=st['image_vue'], anchor='nw')

        def px(c):
            return ecran(*carte_xy(c))
        ids_cibles = {id(c) for c, _q in cibles}
        r = max(3, min(sc * 1.5, 12))
        for c in st['liste']:
            if c['zone'] != zone or id(c) in ids_cibles:
                continue
            x, y = px(c)
            k = cv.create_rectangle(x - r, y - r, x + r, y + r, fill='#d8d4c8', outline='#11141a')
            st['marques'][k] = c
        # 25/11 : le coffre où regrouper (vert) dessiné en dernier, par-dessus les coffres à vider (orange)
        for c, q in sorted(cibles, key=lambda cq: principal is not None and cq[0] is principal):
            if c['zone'] != zone:
                continue
            x, y = px(c)
            coul = '#3ddc84' if principal is not None and c is principal else '#ff9d2e'
            cv.create_oval(x - 4 * r, y - 4 * r, x + 4 * r, y + 4 * r, outline=coul, width=3)
            k = cv.create_rectangle(x - 1.6 * r, y - 1.6 * r, x + 1.6 * r, y + 1.6 * r, fill=coul,
                                    outline='#ffffff', width=2)
            st['marques'][k] = c
        hors = sorted({nom_base(monde, c['zone']) for c, _q in cibles if c['zone'] != zone})
        l_carte.config(text=f'Carte : {nom_base(monde, zone)}' + (f'  · zoom ×{v["z"]}' if v['z'] > 1 else '') +
                            (f'   (aussi dans : {", ".join(hors)})' if hors else ''))

    def redessiner():
        if st.get('zone_vue') is not None:
            dessiner(st['zone_vue'], st['cibles'], principal=st.get('principal'))

    def molette(e):                                    # zoom autour du curseur
        v = st['vue']
        if st.get('zone_vue') is None or v.get('zone') != st['zone_vue']:
            return 'break'
        f = st['carte'][2]
        sc = f * v['z']
        mx, my = v['cx'] + (e.x - CARTE / 2) / sc, v['cy'] + (e.y - CARTE / 2) / sc
        pas = max(1, v['z'] // 3)
        nz = max(1, min(max(1, int(ZOOM_MAX / f)), v['z'] + (pas if e.delta > 0 else -pas)))
        sc2 = f * nz
        v.update(z=nz, cx=mx - (e.x - CARTE / 2) / sc2, cy=my - (e.y - CARTE / 2) / sc2)
        redessiner()
        return 'break'

    def appui(e):
        st['glisse'] = (e.x, e.y, st['vue'].get('cx'), st['vue'].get('cy'))

    def glisser(e):
        g, v = st.get('glisse'), st['vue']
        if not g or g[2] is None or st.get('zone_vue') is None:
            return
        sc = st['carte'][2] * v['z']
        v['cx'], v['cy'] = g[2] - (e.x - g[0]) / sc, g[3] - (e.y - g[1]) / sc
        cv.config(cursor='fleur')
        redessiner()

    def relache(_e):
        st['glisse'] = None
        cv.config(cursor='')

    def vue_entiere(_e=None):
        st['vue']['z'] = 1
        redessiner()

    def survol(e):
        k = cv.find_overlapping(e.x - 2, e.y - 2, e.x + 2, e.y + 2)
        c = next((st['marques'][i] for i in reversed(k) if i in st['marques']), None)
        if c is None:
            l_survol.config(text='')
            return
        contenu = ', '.join(f'{n} ×{q}' for n, q in c['objets'][:6]) + (' …' if len(c['objets']) > 6 else '')
        l_survol.config(text=f'{inventaire.libelle(c)} : {contenu or "vide"}')

    def coffre_choisi():
        """coffre de la ligne choisie (pour un objet : celui qui en contient le plus)"""
        sel = tv.selection()
        ln = st['lignes'].get(sel[0]) if sel else None
        if ln and ln[0] == 'regroupe' and len(ln[2]) > 1 and ln[3]['cible'] is not None:
            return inv_de(ln[3]['cible'])               # objet à regrouper : le coffre où tout rassembler
        return max(ln[2], key=lambda cq: cq[1])[0] if ln and ln[2] else None

    def montrer_coffre():
        c = coffre_choisi()
        if c is not None and montrer is not None:
            montrer(c)
            l_survol.config(text=f'Fantôme : {inventaire.libelle(c)} (boîte orange en jeu, 10 min).')

    def choisir(_e=None):
        sel = tv.selection()
        ln = st['lignes'].get(sel[0]) if sel else None
        b_jeu.config(state='normal' if ln and ln[2] else 'disabled')
        regroupe = bool(ln and ln[0] == 'regroupe')
        b_reg_un.config(state='normal' if regroupe and ln[3]['cible'] is not None and not st['en_cours']
                        else 'disabled')
        maj_dest(ln[3] if regroupe else None)
        if ln:
            dessiner(st.get('zone_choisie'), ln[2], cadrer=True,
                     principal=inv_de(ln[3]['cible']) if regroupe and ln[3]['cible'] is not None else None)

    # ---------- 🧺 Regrouper les coffres (25/11) ----------
    def inv_de(c):
        """coffre de regrouper.coffres -> le même dans st['liste'] (carte, survol, 📍)"""
        return st.get('par_cle', {}).get(regrouper.cle_coffre(c), c)

    def libelle_reg(c):
        return inventaire.libelle(inv_de(c))

    def remplir_regrouper(t, zc, ouverts):
        if zc is None:
            st['props'] = []
            tv.insert('', 'end', text='Choisis UNE base dans « Chercher dans : » pour regrouper ses coffres.',
                      tags=('loin',))
            l_info.config(text=f'Regrouper : une base à la fois · sauvegarde du jeu de {st["quand"]}')
            maj_boutons_reg()
            dessiner(None, [])
            return
        try:
            tous = regrouper.coffres(chemin)
        except Exception as ex:                       # sauvegarde en cours d'écriture : on réessaiera
            log(f'« Regrouper les coffres » : lecture impossible ({ex!r})')
            tous = []
        st['par_cle'] = {regrouper.cle_coffre(c): c for c in st['liste']}
        ici = [c for c in tous if carte_base.zone_de(st['zones'], c['pos']) == zc]
        if st['cle_faits'] != st['cle']:               # nouvelle sauvegarde : ce qui a été fait y est déjà
            st['faits'] = set()
        choix = {i: k for (z, i), k in st['dest'].items() if z == zc}
        props = [p for p in regrouper.proposer(ici, t, choix) if p['iid'] not in st['faits']]
        st['props'] = props
        for p in props:
            im = icone(p['nom'])
            if p['cible'] is not None:
                quoi = f'tout dans « {libelle_reg(p["cible"])} »' + (' (ton choix)' if p['choisi'] else '')
            else:
                quoi = '✘ ' + p['raison']
            iid = tv.insert('', 'end', text=' ' + p['nom'], values=(p['total'], f'{len(p["detenteurs"])} coffres',
                                                                     quoi),
                            open=p['nom'] in ouverts, tags=('objet',) + (() if p['cible'] is not None else ('loin',)),
                            **({'image': im} if im else {}))
            sur_carte = [(inv_de(c), q) for c, q in p['detenteurs']]
            if p['cible'] is not None and all(c is not p['cible'] for c, _q in p['detenteurs']):
                sur_carte.append((inv_de(p['cible']), 0))      # coffre choisi qui n'en a pas encore
            st['lignes'][iid] = ('regroupe', p['nom'], sur_carte, p)
            enfants = ([(p['cible'], p['qte_cible'], '★ garder ici' if p['qte_cible'] else '★ tout mettre ici')]
                       if p['cible'] else []) \
                + [(c, q, '← à vider') for c, q in p['sources']] \
                + ([] if p['cible'] else [(c, q, '') for c, q in p['detenteurs']])
            for c, q, role in enfants:
                ci = inv_de(c)
                j = tv.insert(iid, 'end', text='    ' + libelle_reg(c), values=(q, role, ou(ci)),
                              tags=() if p['cible'] else ('loin',))
                st['lignes'][j] = ('regroupe', p['nom'], [(ci, q)], p)
        ok = [p for p in props if p['cible'] is not None]
        n_dep = sum(len(p['sources']) for p in ok)
        l_info.config(text=f'{len(ici)} coffres dans {nom_base(monde, zc)} · {len(props)} objet(s) éparpillé(s), '
                           f'{len(ok)} à regrouper ({n_dep} déplacement(s)) · sauvegarde du jeu de {st["quand"]}')
        if not props:
            tv.insert('', 'end', text='Rien à regrouper : chaque objet (en piles) est déjà dans un seul coffre.'
                      if not t.strip() else f'Aucun « {t.strip()} » éparpillé dans les coffres de cette base.',
                      tags=('loin',))
        if not st['en_cours'] and not l_reg.cget('text').startswith(('✔', '✘')):
            l_reg.config(text=REGROUPER_COURT)            # 25/11 : détail dans la pastille « ⓘ Aide »
        maj_boutons_reg()
        if not tv.selection():
            dessiner(zc, [])

    def maj_dest(p):
        """25/11 : choix du coffre de destination de l'objet `p` (None = cadre caché). Coffres qui en ont = boutons
        radio (le conseillé coché d'office, grisé si pas assez de place) ; autres coffres de la base qui ont la
        place = liste déroulante."""
        for w in f_dest.winfo_children():
            w.destroy()
        st['dest_p'], st['dest_opts'] = p, (p['options'] if p else [])
        if p is None or st['mode'] != 'regrouper':
            f_dest.pack_forget()
            return
        if not f_dest.winfo_manager():
            f_dest.pack(side='top', fill='x', pady=(0, 6), before=l_reg)
        cle_ch = st['dest'].get((st.get('zone_choisie'), p['iid']))
        vise = p['cible']
        if vise is None and cle_ch is not None:         # coffre choisi trop plein : reste coché (grisé)
            vise = next((o['coffre'] for o in p['options'] if regrouper.cle_coffre(o['coffre']) == cle_ch), None)
        k_vise = next((k for k, o in enumerate(p['options']) if vise is not None and o['coffre'] is vise), None)
        tk.Label(f_dest, text=f'Coffre où tout rassembler « {p["nom"]} » ({p["total"]}, piles de {p["pile"]}) :',
                 font=(FONT, 9, 'bold'), fg=INK, bg=CARD).pack(anchor='w')
        dest_var.set(str(k_vise) if k_vise is not None and p['options'][k_vise]['detient'] else 'aucun')
        for k, o in enumerate(p['options']):
            if not o['detient']:
                continue
            txt = f'{libelle_reg(o["coffre"])} — en a {o["qte"]} · place : {o["libres"]} case(s)'
            if o['conseille']:
                txt += '   ★ conseillé'
            if not o['ok']:
                txt += f'   ✘ pas assez de place (il en faut {o["neuves"]})'
            tk.Radiobutton(f_dest, text=txt, value=str(k), variable=dest_var, font=(FONT, 9), fg=INK, bg=CARD,
                           activebackground=CARD, activeforeground=INK, selectcolor=FIELD, disabledforeground=MUTED,
                           anchor='w', state='normal' if o['ok'] and not st['en_cours'] else 'disabled',
                           command=lambda k=k: choisir_dest(k)).pack(anchor='w', padx=(8, 0))
        autres = [(k, o) for k, o in enumerate(p['options']) if not o['detient']]
        if autres:
            ligne = tk.Frame(f_dest, bg=CARD)
            ligne.pack(anchor='w', padx=(8, 0), pady=(2, 0))
            tk.Label(ligne, text='ou un autre coffre de la base :', font=(FONT, 9), fg=MUTED, bg=CARD).pack(side='left')
            vals = ['—'] + [f'{libelle_reg(o["coffre"])} · place : {o["libres"]} case(s)'
                            + ('' if o['ok'] else f' ✘ il en faut {o["neuves"]}') for _k, o in autres]
            cb_a = ttk.Combobox(ligne, values=vals, state='disabled' if st['en_cours'] else 'readonly', width=52,
                                font=(FONT, 9))
            cb_a.pack(side='left', padx=(6, 0))
            pos = next((j + 1 for j, (k, _o) in enumerate(autres) if k == k_vise), 0)
            cb_a.current(pos)

            def pris(_e=None, cb_a=cb_a, autres=autres):
                j = cb_a.current()
                if j > 0:
                    choisir_dest(autres[j - 1][0])
            cb_a.bind('<<ComboboxSelected>>', pris)
            f_dest._autre = (cb_a, autres)                # tests
        else:
            f_dest._autre = None

    def choisir_dest(k):
        """le joueur choisit le coffre n° k des options de l'objet affiché -> plan, carte et envoi le suivent"""
        p = st['dest_p']
        if p is None or st['en_cours'] or not 0 <= k < len(p['options']):
            return
        o = p['options'][k]
        cle = (st.get('zone_choisie'), p['iid'])
        if o['conseille']:
            st['dest'].pop(cle, None)
        else:
            st['dest'][cle] = regrouper.cle_coffre(o['coffre'])
        remplir()
        for i in tv.get_children(''):                    # l'objet reste choisi (et déplié)
            ln = st['lignes'].get(i)
            if ln and ln[0] == 'regroupe' and ln[3]['iid'] == p['iid']:
                tv.item(i, open=True)
                tv.selection_set(i)
                tv.see(i)
                choisir()
                break

    def maj_boutons_reg():
        ok = any(p['cible'] is not None for p in st['props'])
        b_reg_tout.config(state='normal' if ok and not st['en_cours'] else 'disabled')
        sel = tv.selection()
        ln = st['lignes'].get(sel[0]) if sel else None
        b_reg_un.config(state='normal' if ln and ln[0] == 'regroupe' and ln[3]['cible'] is not None
                        and not st['en_cours'] else 'disabled')

    def basculer_mode():
        st['mode'] = 'chercher' if st['mode'] == 'regrouper' else 'regrouper'
        reg = st['mode'] == 'regrouper'
        b_reg.config(text='Revenir à la recherche' if reg else 'Regrouper les coffres')
        tv.heading('base', text='Coffres / rôle' if reg else 'Base')
        tv.heading('ou', text='Où regrouper / où est le coffre' if reg else 'Où')
        if reg:
            l_reg.config(text='')
            bas.pack(side='bottom', fill='x', padx=18, pady=(0, 12), before=mid)
            if st['choix'].get(base_var.get()) is None:     # une base à la fois : celle qui a le plus de coffres
                zs = zones_utiles()
                if zs:
                    z = max(zs, key=lambda x: x[2])[0]
                    base_var.set(next(v for v, z2 in st['choix'].items() if z2 == z))
                    b_ren.config(state='normal')
        else:
            bas.pack_forget()
        tv.selection_set(())
        remplir()

    def regrouper_en_jeu(tout):
        if st['en_cours']:
            return
        if tout:
            props = [p for p in st['props'] if p['cible'] is not None]
        else:
            sel = tv.selection()
            ln = st['lignes'].get(sel[0]) if sel else None
            props = [ln[3]] if ln and ln[0] == 'regroupe' and ln[3]['cible'] is not None else []
        if not props:
            return
        n_dep = sum(len(p['sources']) for p in props)
        if tout and not os.environ.get('COMPAGNON_INVISIBLE') and not messagebox.askyesno(
                'Tout regrouper en jeu',
                f'Regrouper {len(props)} objet(s) ({n_dep} déplacement(s)) dans les coffres de '
                f'{nom_base(monde, st.get("zone_choisie"))}, EN DIRECT ?\n\nIl faut le jeu lancé avec Flameforger et '
                'être près de la base. Rien n\'est changé si un coffre a bougé ou s\'il manque quelque chose ; « Annuler » en jeu '
                'annule.', parent=win):
            return
        st['en_cours'] = True
        maj_boutons_reg()
        maj_dest(st['dest_p'])                          # choix du coffre figé pendant l'envoi
        l_reg.config(text=f'Regroupement en cours ({len(props)} objet(s), {n_dep} déplacement(s))…')

        def fini(ok, texte):
            st['en_cours'] = False
            if ok:
                st['faits'] |= {p['iid'] for p in props}
                st['cle_faits'] = st['cle']
                texte += ' · La liste se met à jour à la prochaine sauvegarde du jeu.'
            if win.winfo_exists():
                l_reg.config(text=texte)
                remplir()
        if not regrouper.lancer(root, props, fini, log=log):
            st['en_cours'] = False
            maj_boutons_reg()
            l_reg.config(text='Patiente : une opération du mod est déjà en cours.')

    def basculer(_e=None):
        i = tv.focus()
        if i and tv.get_children(i):
            tv.item(i, open=not tv.item(i, 'open'))
        return 'break'

    def changer_base(_e=None):
        b_ren.config(state='normal' if st['choix'].get(base_var.get()) else 'disabled')
        remplir()

    def renommer():
        z = st['choix'].get(base_var.get())
        if not z:
            return
        jeu_ = nom_jeu(monde, z)
        n = simpledialog.askstring('Renommer la base', f'Nom de « {nom_base(monde, z)} » dans l\'appli'
                                   + (f' (nom en jeu : « {jeu_} » ; vide = le reprendre)' if jeu_ else
                                      ' (vide = « ' + numero_base(z).capitalize() + ' »)') + ' :',
                                   initialvalue=_noms_bases().get(monde, {}).get(z) or jeu_ or '', parent=win)
        if n is None:
            return
        d = _noms_bases()
        d.setdefault(monde, {})
        if n.strip():
            d[monde][z] = n.strip()
        else:
            d[monde].pop(z, None)
        os.makedirs(os.path.dirname(NOMS_BASES), exist_ok=True)
        json.dump(d, open(NOMS_BASES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        st['zone_choisie'] = z
        base_var.set('')
        maj_choix()
        remplir()

    def suivre():                                     # nouvelle sauvegarde du jeu -> liste à jour
        if not win.winfo_exists():
            return
        if lire():
            remplir()
        st['apres'] = win.after(3000, suivre)

    b_ren.config(command=renommer)
    b_reg.config(command=basculer_mode)
    var.trace_add('write', remplir)
    cb.bind('<<ComboboxSelected>>', changer_base)
    tv.bind('<<TreeviewSelect>>', choisir)
    tv.bind('<Double-1>', basculer)
    cv.bind('<Motion>', survol)
    cv.bind('<MouseWheel>', molette)
    cv.bind('<ButtonPress-1>', appui)
    cv.bind('<B1-Motion>', glisser)
    cv.bind('<ButtonRelease-1>', relache)
    cv.bind('<Double-1>', vue_entiere)
    ent.bind('<Escape>', lambda e: var.set(''))
    if molette:
        molette(tv)
        molette(cv)
    lire(force=True)
    remplir()
    st['apres'] = win.after(3000, suivre)
    try:
        import fenetre_coffres
        fenetre_coffres.page_suivis(p_suivis, root, chemin, monde, log=log, nom_base=nom_base,
                                    pastille_aide=pastille_aide, etat=st_suivis, large=large, molette=molette,
                                    dossier=dossier, pid_jeu=pid_jeu)
    except Exception as ex:                            # page des objets suivis en panne : la recherche reste
        log(f'« Objets suivis » : page impossible ({ex!r})')
        tk.Label(p_suivis, text=f'Page indisponible ({ex!r})', font=(FONT, 10), fg=MUTED, bg=CARD).pack(pady=30)
    montrer_onglet(onglet or getattr(root, '_coffres_onglet', None) or 'suivis')
    ent.icursor('end')
    win._etat = st                                     # tests invisibles
    win._arbre, win._base_var, win._remplir, win._var = tv, base_var, remplir, var
    win._molette, win._vue_entiere, win._carte = molette, vue_entiere, cv
    win._montrer_coffre, win._b_jeu = montrer_coffre, b_jeu
    win._b_reg, win._b_reg_un, win._b_reg_tout, win._l_reg = b_reg, b_reg_un, b_reg_tout, l_reg
    win._basculer_regrouper, win._regrouper_en_jeu = basculer_mode, regrouper_en_jeu
    win._f_dest, win._choisir_dest, win._dest_var = f_dest, choisir_dest, dest_var
    win._aides = (aide_haut, aide_carte, aide_reg)
    win._onglet, win._suivis, win._b_onglets = montrer_onglet, st_suivis, b_onglets
    return win
