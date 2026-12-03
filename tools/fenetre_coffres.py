"""30/11 : page « Coffres » de l'appli, onglet « Objets suivis » : le joueur choisit les objets qu'il veut
suivre ; quantité en stock dans les coffres (une base ou toutes), jauge, seuil facultatif, détail par base, écart
depuis la lecture précédente (+12 / −5). Actualisée à chaque nouvelle sauvegarde du jeu (relue dès qu'elle change,
le jeu sauvegarde toutes les 30 s environ ; le mod ne lit pas les coffres en direct).
30/11 (2) : + stocks des ATELIERS ; relevé EN DIRECT par le mod (tools/stock_direct.py) quand le jeu tourne.
L'autre onglet, « Chercher », est l'ancienne fenêtre « Chercher dans les coffres »
(tools/fenetre_inventaire.py, qui crée la fenêtre et ses deux pages).

Objets suivis (communs à tous les mondes) : compagnon/coffres_suivis.json {"objets": [{"nom", "seuil"}]}.
Lecture SEULE de la sauvegarde (tools/inventaire.py, tools/carte_base.py).
"""
import json
import os
import time
import tkinter as tk
from tkinter import ttk

import carte_base
import inventaire

BG, CARD, EDGE, INK, MUTED, ACCENT, FIELD, FONT = ('#1b1e24', '#252a33', '#343b47', '#e6e3dc', '#9aa1ad',
                                                     '#3d6f91', '#2e3440', 'Segoe UI')
VERT, ORANGE, ROUGE = '#5e9e5a', '#c98a2e', '#b5483f'
FICHIER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'compagnon',
                       'coffres_suivis.json')
TOUTES = 'Toutes les bases'
JAUGE = 170                                            # largeur de la jauge (px)
ECART_DUREE = 120                                      # « +12 » affiché pendant 2 min après un changement
AIDE_SUIVIS = ("Choisis les objets à suivre (double-clic ou « Suivre cet objet ») : leur quantité dans les coffres et "
               "les ateliers (forge, four…) s'affiche dans la liste, pour une base ou toutes. Jeu lancé avec le mod "
               "Flameforger : relevé en direct toutes les quelques secondes ; sinon, à chaque sauvegarde du jeu "
               "(toutes les 30 s environ). « +12 / −5 » = changement depuis le relevé précédent.\n"
               "Seuil (facultatif, 0 = aucun) : jauge VERTE si le stock l'atteint, ORANGE en dessous, ROUGE à zéro.\n"
               "« Afficher en jeu » = petite liste des objets suivis par-dessus le jeu.\n"
               "Les objets suivis sont gardés pour tous les mondes ; ✕ = ne plus suivre.")


def charger():
    try:
        d = json.load(open(FICHIER, encoding='utf-8'))
        return [{'nom': str(o['nom']), 'seuil': max(0, int(o.get('seuil') or 0))} for o in d.get('objets', [])
                if o.get('nom')]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


def enregistrer(objets):
    os.makedirs(os.path.dirname(FICHIER), exist_ok=True)
    tmp = FICHIER + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'objets': objets}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FICHIER)


def stocks(liste):
    """{nom: {zone: quantité}} de tous les objets des coffres"""
    out = {}
    for c in liste:
        for nom, q in c['objets']:
            par = out.setdefault(nom, {})
            par[c['zone']] = par.get(c['zone'], 0) + q
    return out


def tous_les_noms():
    """noms (français) de tous les objets du jeu, pour suivre un objet absent des coffres"""
    try:
        import noms_jeu
        return sorted(set(noms_jeu.load().get('objets', {}).values()))
    except Exception:
        return []


def _affiche(nom):
    """nom dans la langue de l'appli (recherche en français OU dans la langue choisie)"""
    try:
        import langue
        return langue.tr(nom)
    except Exception:
        return nom


def page_suivis(parent, root, chemin, monde, log=print, nom_base=None, pastille_aide=None, etat=None, large=True,
                molette=None, dossier=None, pid_jeu=None):
    """construit la page dans `parent` ; renvoie le dict d'état `etat` (rempli ; tests : st['lire'],
    st['remplir'], st['ajouter']). large=False : page de l'appli (~800 px), choix de l'objet AU-DESSUS de la liste.
    molette(widget) : la molette sur ce widget ne fait pas défiler l'appli."""
    nom_base = nom_base or (lambda m, z: str(z))
    st = etat if etat is not None else {}
    st.update({'cle': None, 'liste': [], 'stocks': {}, 'avant': {}, 'ecarts': {}, 'quand': '', 'images': {},
          'suivis': charger(), 'lignes': {}, 'choix': {TOUTES: None}, 'noms': None, 'source': 'sauvegarde',
          'direct': None, 'direct_en_cours': False, 'direct_t': 0.0})

    haut = tk.Frame(parent, bg=CARD)
    haut.pack(fill='x', padx=18, pady=(12, 6))
    l_tit = tk.Frame(haut, bg=CARD)
    l_tit.pack(fill='x')
    tk.Label(l_tit, text='Objets suivis', font=(FONT, 13, 'bold'), fg=INK, bg=CARD).pack(side='left')
    tk.Label(l_tit, text='   stock des coffres et des ateliers', font=(FONT, 9),
             fg=MUTED, bg=CARD).pack(side='left', pady=(4, 0))
    row = tk.Frame(haut, bg=CARD)
    if pastille_aide:
        st['aide'] = pastille_aide(l_tit, AIDE_SUIVIS, haut, place={'before': row})
        st['aide'].pack(side='right')
    row.pack(fill='x', pady=(8, 0))
    tk.Label(row, text='Stock de :', font=(FONT, 10), fg=INK, bg=CARD).pack(side='left')
    base_var = tk.StringVar(value=TOUTES)
    cb = ttk.Combobox(row, textvariable=base_var, state='readonly', width=30, font=(FONT, 10))
    cb.pack(side='left', padx=(6, 4))
    # 30/11 : petite liste des objets suivis par-dessus le jeu (tools/suivis_en_jeu.py)
    b_jeu = tk.Button(row, text='Afficher en jeu', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat',
                      activebackground=ACCENT, activeforeground=INK, cursor='hand2', padx=10,
                      command=lambda: afficher_en_jeu())
    b_jeu.pack(side='left', padx=(12, 0))
    l_info = tk.Label(haut, text='', font=(FONT, 9), fg=MUTED, bg=CARD)
    l_info.pack(anchor='w', pady=(6, 0))

    mid = tk.Frame(parent, bg=CARD)
    mid.pack(fill='both', expand=True, padx=18, pady=(4, 14))
    # --- gauche : choisir un objet à suivre ---
    gauche = tk.Frame(mid, bg=CARD, width=360, height=250)
    if large:
        gauche.pack(side='left', fill='y')
    else:                                              # page de l'appli (étroite) : au-dessus de la liste
        gauche.pack(side='top', fill='x')
    gauche.pack_propagate(False)
    tk.Label(gauche, text='Ajouter un objet', font=(FONT, 10, 'bold'), fg=INK, bg=CARD).pack(anchor='w')
    var = tk.StringVar()
    ent = tk.Entry(gauche, textvariable=var, font=(FONT, 11), bg=FIELD, fg=INK, insertbackground=INK,
                   relief='flat')
    ent.pack(fill='x', ipady=4, pady=(4, 4))
    tk.Label(gauche, text='vide = ce qu\'il y a dans les coffres', font=(FONT, 8), fg=MUTED,
             bg=CARD).pack(anchor='w')
    f_sug = tk.Frame(gauche, bg=CARD)
    f_sug.pack(fill='both', expand=True, pady=(4, 4))
    ttk.Style(parent).configure('Suivi.Dark.Treeview', rowheight=26)
    tv = ttk.Treeview(f_sug, columns=('qte',), style='Suivi.Dark.Treeview', selectmode='browse')
    tv.heading('#0', text='Objet', anchor='w')
    tv.heading('qte', text='En stock', anchor='e')
    tv.column('#0', width=250, anchor='w')
    tv.column('qte', width=70, anchor='e', stretch=False)
    tv.tag_configure('suivi', foreground=MUTED)
    sb = ttk.Scrollbar(f_sug, orient='vertical', command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side='left', fill='both', expand=True)
    sb.pack(side='left', fill='y')
    b_add = tk.Button(gauche, text='Suivre cet objet', font=(FONT, 9), bg=ACCENT, fg=INK, relief='flat',
                      activebackground='#4d86ad', activeforeground=INK, cursor='hand2', padx=10, pady=3,
                      state='disabled')
    b_add.pack(anchor='w')

    # --- droite : objets suivis (lignes défilantes) ---
    droite = tk.Frame(mid, bg=CARD)
    if large:
        droite.pack(side='left', fill='both', expand=True, padx=(18, 0))
    else:
        droite.pack(side='top', fill='both', expand=True, pady=(12, 0))
    cv = tk.Canvas(droite, bg=CARD, highlightthickness=0, height=420)
    sb2 = ttk.Scrollbar(droite, orient='vertical', command=cv.yview)
    cv.configure(yscrollcommand=sb2.set)
    sb2.pack(side='right', fill='y')
    cv.pack(side='left', fill='both', expand=True)
    liste_f = tk.Frame(cv, bg=CARD)
    cv_win = cv.create_window(0, 0, window=liste_f, anchor='nw')
    liste_f.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
    cv.bind('<Configure>', lambda e: cv.itemconfigure(cv_win, width=e.width))

    def defiler(e):
        if liste_f.winfo_reqheight() > cv.winfo_height():
            cv.yview_scroll(-1 if e.delta > 0 else 1, 'units')
    cv.bind('<MouseWheel>', defiler)
    if molette:
        molette(tv)
        molette(cv)

    def icone(nom, taille=26):
        k = (nom, taille)
        if k not in st['images']:
            im = None
            try:
                import icones_objets
                p = icones_objets.chemin_nom(nom)
                if p:
                    im = tk.PhotoImage(file=p)
                    f = max(1, round(max(im.width(), im.height()) / taille))
                    im = im.subsample(f) if f > 1 else im
            except Exception:                          # icône absente ou illisible : pas d'image
                im = None
            st['images'][k] = im
        return st['images'][k]

    def zone_choisie():
        return st['choix'].get(base_var.get())

    def quantite(nom, zone=None):
        par = st['stocks'].get(nom, {})
        return par.get(zone, 0) if zone is not None else sum(par.values())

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
            liste = list(inventaire.coffres(chemin)) + list(inventaire.ateliers(chemin))   # 30/11 : + ateliers
            zs = carte_base.zones(chemin)
        except Exception as ex:                       # sauvegarde en cours d'écriture : on réessaiera
            log(f'« Objets suivis » : lecture impossible ({ex!r})')
            return False
        st['cle'] = cle
        if st['source'] == 'direct' and time.time() - st['direct_t'] < 20:
            return False                               # relevé en direct plus récent que la sauvegarde
        appliquer(liste, zs, time.strftime('%H:%M:%S', time.localtime(s_.st_mtime)), 'sauvegarde')
        return True

    def appliquer(liste, zs, quand, source):
        """nouvelles quantités (sauvegarde ou relevé en direct du mod) -> écarts, stocks, choix des bases"""
        for c in liste:
            c['zone'] = carte_base.zone_de(zs, c['pos'])
        premiere = not st['liste'] and not st['stocks']
        st['liste'] = liste
        nouveaux = stocks(liste)
        if not premiere:                               # écarts depuis la lecture précédente (objets suivis)
            maintenant = time.time()
            for o in st['suivis']:
                n = o['nom']
                for z in set(nouveaux.get(n, {})) | set(st['stocks'].get(n, {})) | {None}:
                    a = (sum(st['stocks'].get(n, {}).values()) if z is None else st['stocks'].get(n, {}).get(z, 0))
                    b = (sum(nouveaux.get(n, {}).values()) if z is None else nouveaux.get(n, {}).get(z, 0))
                    if a != b:
                        st['ecarts'][(n, z)] = (b - a, maintenant)
        st['stocks'] = nouveaux
        st['quand'], st['source'] = quand, source
        maj_choix()

    def direct():
        """30/11 : relevé EN DIRECT par le mod (tools/stock_direct.py), en arrière-plan ; jeu pas lancé / mod
        absent -> rien (la sauvegarde reste la source)"""
        if st['direct_en_cours'] or time.time() - st['direct_t'] < 4:
            return
        try:
            import stock_direct
            if not stock_direct.disponible():
                return
        except Exception:
            return
        st['direct_en_cours'] = True

        def fil():
            try:
                st['direct'] = stock_direct.lire(chemin, log=log)
            except Exception as ex:                    # jamais d'erreur dans l'appli pour un relevé manqué
                log(f'« Objets suivis » : relevé en direct impossible ({ex!r})')
                st['direct'] = None
            st['direct_en_cours'] = False
        import threading
        threading.Thread(target=fil, daemon=True, name='stock_direct').start()

    def direct_recu():
        r, st['direct'] = st['direct'], None
        if not r:
            return False
        try:
            zs = carte_base.zones(chemin)
        except Exception:
            return False
        st['direct_t'] = time.time()
        appliquer(r, zs, time.strftime('%H:%M:%S'), 'direct')
        return True

    def maj_choix():
        cpt = {}
        for c in st['liste']:
            cpt[c['zone']] = cpt.get(c['zone'], 0) + 1
        ancien = zone_choisie()
        st['choix'] = {TOUTES: None}
        vals = [TOUTES]
        for z, k in sorted(cpt.items(), key=lambda kv: str(kv[0])):
            v = f'{nom_base(monde, z)} — {k} coffre(s)'
            st['choix'][v] = z
            vals.append(v)
        cb.config(values=vals)
        if base_var.get() not in st['choix']:
            base_var.set(next((v for v, z in st['choix'].items() if z == ancien and z), TOUTES))

    def suggestions(*_a):
        tv.delete(*tv.get_children(''))
        t = inventaire._simple(var.get()).strip()
        zc = zone_choisie()
        suivis = {o['nom'] for o in st['suivis']}
        if not t:                                      # vide : ce qu'il y a dans les coffres, du plus abondant
            noms = sorted((n for n in st['stocks'] if quantite(n, zc)), key=lambda n: (-quantite(n, zc), n))
        else:
            if st['noms'] is None:
                st['noms'] = sorted(set(tous_les_noms()) | set(st['stocks']))
            trouves = [n for n in st['noms'] if t in inventaire._simple(n) or t in inventaire._simple(_affiche(n))]
            noms = sorted(trouves, key=lambda n: (min(inventaire.rang_mot(n, t), inventaire.rang_mot(_affiche(n), t)),
                                                  -quantite(n, zc), n.lower()))
        for n in noms[:300]:
            im = icone(n, 22)
            tv.insert('', 'end', iid=n, text=' ' + n, values=(quantite(n, zc),),
                      tags=('suivi',) if n in suivis else (), **({'image': im} if im else {}))
        ch = tv.get_children('')
        if ch and t:
            tv.selection_set(ch[0])
        maj_bouton()

    def maj_bouton(*_a):
        sel = tv.selection()
        deja = sel and sel[0] in {o['nom'] for o in st['suivis']}
        b_add.config(state='normal' if sel and not deja else 'disabled',
                     text='Déjà suivi' if deja else 'Suivre cet objet')

    def ajouter(nom=None):
        if nom is None:
            sel = tv.selection()
            if not sel:
                return
            nom = sel[0]
        if nom in {o['nom'] for o in st['suivis']}:
            return
        st['suivis'].append({'nom': nom, 'seuil': 0})
        enregistrer(st['suivis'])
        remplir()
        suggestions()

    def retirer(nom):
        st['suivis'] = [o for o in st['suivis'] if o['nom'] != nom]
        enregistrer(st['suivis'])
        remplir()
        suggestions()

    def changer_seuil(nom, v):
        try:
            s = max(0, int(str(v.get()).strip() or 0))
        except (ValueError, tk.TclError):
            return
        for o in st['suivis']:
            if o['nom'] == nom and o['seuil'] != s:
                o['seuil'] = s
                enregistrer(st['suivis'])
                maj_lignes()

    def remplir(*_a):
        """reconstruit les lignes des objets suivis (ajout / retrait) ; maj_lignes() met à jour les valeurs"""
        for w in liste_f.winfo_children():
            w.destroy()
        st['lignes'] = {}
        if not st['suivis']:
            tk.Label(liste_f, text='Aucun objet suivi pour l\'instant : choisis-en un à gauche.', font=(FONT, 10),
                     fg=MUTED, bg=CARD).pack(anchor='w', pady=20)
        for o in st['suivis']:
            nom = o['nom']
            f = tk.Frame(liste_f, bg='#2b313b', padx=10, pady=6)
            f.pack(fill='x', pady=(0, 6))
            im = icone(nom, 34)
            tk.Label(f, bg='#2b313b', **({'image': im} if im else {'text': '·', 'fg': MUTED, 'width': 3})).grid(
                row=0, column=0, rowspan=2, padx=(0, 10))
            tk.Label(f, text=nom, font=(FONT, 11, 'bold'), fg=INK, bg='#2b313b', anchor='w').grid(
                row=0, column=1, sticky='w')
            l_q = tk.Label(f, text='', font=(FONT, 16, 'bold'), fg=INK, bg='#2b313b', anchor='e', width=7)
            l_q.grid(row=0, column=2, sticky='e', padx=(10, 2))
            l_e = tk.Label(f, text='', font=(FONT, 10, 'bold'), fg=VERT, bg='#2b313b', anchor='w', width=6)
            l_e.grid(row=0, column=3, sticky='w')
            jg = tk.Canvas(f, width=JAUGE, height=12, bg=BG, highlightthickness=1, highlightbackground=EDGE)
            jg.grid(row=0, column=4, padx=(6, 12))
            fs = tk.Frame(f, bg='#2b313b')
            fs.grid(row=0, column=5)
            tk.Label(fs, text='Seuil :', font=(FONT, 9), fg=MUTED, bg='#2b313b').pack(side='left')
            sv = tk.StringVar(value=str(o['seuil']))
            sp = tk.Spinbox(fs, from_=0, to=99999, increment=10, textvariable=sv, width=6, font=(FONT, 10),
                            bg=FIELD, fg=INK, buttonbackground=EDGE, insertbackground=INK, relief='flat',
                            command=lambda n=nom, v=sv: changer_seuil(n, v))
            sp.pack(side='left', padx=(4, 0))
            sp.bind('<Return>', lambda e, n=nom, v=sv: changer_seuil(n, v))
            sp.bind('<FocusOut>', lambda e, n=nom, v=sv: changer_seuil(n, v))
            tk.Button(f, text='✕', font=(FONT, 9), bg='#4a5262', fg=INK, relief='flat', activebackground=ROUGE,
                      activeforeground=INK, cursor='hand2', padx=6,
                      command=lambda n=nom: retirer(n)).grid(row=0, column=6, padx=(10, 0))
            l_d = tk.Label(f, text='', font=(FONT, 8), fg=MUTED, bg='#2b313b', anchor='w', justify='left')
            l_d.grid(row=1, column=1, columnspan=6, sticky='w')   # détail par base : toute la largeur
            f.columnconfigure(1, weight=1)
            for w in (f, *f.winfo_children()):
                w.bind('<MouseWheel>', defiler, add='+')
                if molette:
                    molette(w)
            st['lignes'][nom] = {'q': l_q, 'e': l_e, 'jauge': jg, 'detail': l_d, 'seuil': sv}
        maj_lignes()

    def maj_lignes():
        zc = zone_choisie()
        maintenant = time.time()
        maxi = max([quantite(o['nom'], zc) for o in st['suivis']] + [1])
        for o in st['suivis']:
            nom, s = o['nom'], o['seuil']
            w = st['lignes'].get(nom)
            if not w:
                continue
            q = quantite(nom, zc)
            w['q'].config(text=str(q), fg=(ROUGE if s and q == 0 else ORANGE if s and q < s else INK))
            e = st['ecarts'].get((nom, zc))
            if e and maintenant - e[1] < ECART_DUREE:
                w['e'].config(text=f'{e[0]:+d}'.replace('-', '−'), fg=VERT if e[0] > 0 else ROUGE)
            else:
                w['e'].config(text='')
            jg = w['jauge']
            jg.delete('all')
            r = min(1.0, q / s) if s else q / maxi
            coul = (VERT if q >= s else ROUGE if q == 0 else ORANGE) if s else ACCENT
            if r > 0:
                jg.create_rectangle(0, 0, max(2, int(JAUGE * r)), 14, fill=coul, width=0)
            if s:
                jg.create_text(JAUGE - 4, 7, text=f'{min(100, round(100 * q / s))} %', anchor='e', fill=INK,
                               font=(FONT, 7))
            par = st['stocks'].get(nom, {})
            if zc is None:
                det = ', '.join(f'{nom_base(monde, z)} : {n}' for z, n in sorted(par.items(), key=lambda kv: -kv[1])
                                 if n)
                w['detail'].config(text=det or 'dans aucun coffre')
            else:
                autres = sum(n for z, n in par.items() if z != zc)
                w['detail'].config(text=f'autres bases : {autres}' if autres else '')
        n_bas = sum(1 for o in st['suivis'] if o['seuil'] and quantite(o['nom'], zc) < o['seuil'])
        ici = 'toutes les bases' if zc is None else nom_base(monde, zc)
        quand = (f'lu en direct dans le jeu à {st["quand"]}' if st['source'] == 'direct'
                 else f'sauvegarde du jeu de {st["quand"]}')
        l_info.config(text=f'{len(st["suivis"])} objet(s) suivi(s) dans {ici} · {quand}'
                           + (f' · {n_bas} sous le seuil' if n_bas else ''))

    def suivre():
        if not parent.winfo_exists():
            return
        direct()
        if direct_recu() or lire():
            maj_lignes()
            if not var.get().strip():
                suggestions()
        elif st['ecarts']:
            maj_lignes()                               # « +12 » effacé après ECART_DUREE
        maj_b_jeu()
        st['apres'] = parent.after(2000, suivre)

    def changer_base(_e=None):
        maj_lignes()
        suggestions()

    var.trace_add('write', suggestions)
    tv.bind('<<TreeviewSelect>>', maj_bouton)
    tv.bind('<Double-1>', lambda e: ajouter())
    ent.bind('<Return>', lambda e: ajouter())
    ent.bind('<Escape>', lambda e: (var.set(''), 'break')[1] if var.get() else None)   # vide : ferme la fenêtre
    b_add.config(command=ajouter)
    cb.bind('<<ComboboxSelected>>', changer_base)
    lire(force=True)
    remplir()
    suggestions()
    st['apres'] = parent.after(1000, suivre)

    def afficher_en_jeu():
        try:
            import suivis_en_jeu
            r = suivis_en_jeu.basculer(root, fournir, dossier, log, pid_jeu() if callable(pid_jeu) else pid_jeu)
            log(f'« Objets suivis » par-dessus le jeu : {r}')
        except Exception as ex:
            log(f'« Objets suivis » par-dessus le jeu : impossible ({ex!r})')
        maj_b_jeu()

    def maj_b_jeu():
        try:
            import suivis_en_jeu
            b_jeu.config(text='Cacher la liste en jeu' if suivis_en_jeu.ouverte() else 'Afficher en jeu')
        except Exception:
            pass

    def fournir():
        """liste pour la petite liste par-dessus le jeu (tools/suivis_en_jeu.py)"""
        zc, t = zone_choisie(), time.time()
        out = []
        for o in st['suivis']:
            e = st['ecarts'].get((o['nom'], zc))
            out.append({'nom': o['nom'], 'qte': quantite(o['nom'], zc), 'seuil': o['seuil'],
                        'ecart': e[0] if e and t - e[1] < ECART_DUREE else 0})
        return out
    st.update(b_jeu=b_jeu, afficher_en_jeu=afficher_en_jeu, fournir=fournir, releve_direct=direct, direct_recu=direct_recu, appliquer=appliquer, lire=lire, remplir=remplir, maj_lignes=maj_lignes, ajouter=ajouter, retirer=retirer,
              suggestions=suggestions, var=var, base_var=base_var, arbre=tv, entree=ent, b_add=b_add,
              changer_seuil=changer_seuil, l_info=l_info, changer_base=changer_base, cb=cb,
              stocks_=lambda: st['stocks'])
    return st
