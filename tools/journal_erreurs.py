"""Journal d'erreurs du compagnon : <dossier de travail>/erreurs.log (gardé d'une session à l'autre).

Y vont : les erreurs non rattrapées (fenêtre, fils, démarrage) et les messages du journal de l'appli qui
contiennent une pile Python (« Traceback ») ou commencent par « ERREUR ». Taille limitée : au-delà de 1 Mo,
l'ancien journal devient erreurs.ancien.log.
"""
import datetime
import os
import sys
import threading
import traceback

MAX = 1_000_000
_dossier = {'d': None}
_verrou = threading.Lock()


def chemin():
    return os.path.join(_dossier['d'], 'erreurs.log') if _dossier['d'] else None


def noter(texte):
    """ajoute une entrée datée (sans jamais lever d'exception)"""
    p = chemin()
    if not p:
        return
    try:
        with _verrou:
            if os.path.exists(p) and os.path.getsize(p) > MAX:
                os.replace(p, os.path.join(_dossier['d'], 'erreurs.ancien.log'))
            with open(p, 'a', encoding='utf-8') as f:
                f.write(f'===== {datetime.datetime.now():%d/%m/%Y %H:%M:%S}\n{texte.rstrip()}\n\n')
    except OSError:
        pass


def est_erreur(message):
    return 'Traceback (most recent call last)' in message or message.lstrip().startswith('ERREUR')


def installer(dossier, root=None):
    """branche le journal : erreurs Python non rattrapées (principal + fils) et celles des clics Tk"""
    _dossier['d'] = dossier
    ancien = sys.excepthook

    def hook(t, v, tb):
        noter('erreur non rattrapée :\n' + ''.join(traceback.format_exception(t, v, tb)))
        ancien(t, v, tb)
    sys.excepthook = hook

    def hook_fil(a):
        if a.exc_type is not SystemExit:
            noter(f'erreur dans le fil {a.thread.name if a.thread else "?"} :\n'
                  + ''.join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))
    threading.excepthook = hook_fil
    if root is not None:
        def hook_tk(t, v, tb):
            noter('erreur dans la fenêtre :\n' + ''.join(traceback.format_exception(t, v, tb)))
            traceback.print_exception(t, v, tb)
        root.report_callback_exception = hook_tk
