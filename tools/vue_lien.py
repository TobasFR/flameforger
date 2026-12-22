"""Vue 3D RELIÉE : petit serveur local (127.0.0.1 seulement, rien ne sort du PC) qui sert la page 3D (three.js,
carte graphique) de la copie en cours et la relie à l'appli compagnon :
  GET  /        -> page de la dernière scène prête (vue3d.write_html_scene avec extra {'lien', 'version'})
  GET  /etat    -> état du placement (JSON, préparé par le fil de l'interface : décalage, zone, lignes…)
  POST /action  -> ordre de la page ({'a': 'nudge' | 'decal' | 'rot' | 'ancre' | 'valider' | 'bloc', …}), exécuté
                   par l'appli dans son fil d'interface (file self.actions).
La page interroge /etat 4 fois par seconde : la copie bouge tout de suite (groupe three.js), et la page se recharge
quand une nouvelle scène est prête (après « Valider », une rotation…)."""
import json
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

THREE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'three')
ATTENTE = (b'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="1">'
           b'<body style="background:#1b1e24;color:#e6e3dc;font:15px Segoe UI,sans-serif;padding:30px">'
           b'Pr\xc3\xa9paration de la vue 3D\xe2\x80\xa6 (elle s\'affiche d\xc3\xa8s qu\'une copie est pr\xc3\xaate dans '
           b'l\'appli)</body>')


def attente():
    """page d'attente dans la langue de l'appli (26/11)"""
    import langue
    if langue.langue() == 'fr':
        return ATTENTE
    return (ATTENTE.decode('utf-8').replace("Préparation de la vue 3D… (elle s'affiche dès qu'une copie est prête dans "
                                            "l'appli)", 'Preparing the 3D view… (it shows as soon as a copy is ready '
                                                        'in the app)').encode('utf-8'))


class ServeurSeul(ThreadingHTTPServer):
    """21/11 : sous Windows, SO_REUSEADDR (mis par défaut) laisse DEUX processus écouter le même port -> les ordres
    du fantôme pouvaient arriver à une autre appli (test, ancienne instance). Port exclusif."""
    allow_reuse_address = False

    def server_bind(self):
        import socket
        try:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        except (AttributeError, OSError):
            pass
        super().server_bind()


class Lien:
    def __init__(self, dossier, log=print):
        self.dossier, self.log = dossier, log
        self.port = None
        self.etat = {}                       # écrit par le fil de l'interface, lu par le serveur
        self.actions = queue.Queue()
        self.page = os.path.join(dossier, 'vue3d', 'lien.html')
        self.version_prete = None            # version de la scène dont la page est prête
        self._en_cours = None                # version en préparation
        self.ecrire = None                   # 22/12 : écriture de la page dans un processus à part (compagnon)
        self._empreinte = None               # empreinte de la page prête (sans son numéro de version)
        self._identiques = set()             # versions préparées identiques à la page prête : pas de rechargement
        self._srv = None

    # ------------------------------------------------------------------ serveur
    def arreter(self):
        """ferme le serveur (fenêtre annexe refermée : son port est libéré)"""
        srv, self._srv = self._srv, None
        if srv:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()

    def demarrer(self):
        if self._srv:
            return self.port
        lien = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_a):      # pas de journal console
                pass

            def _envoyer(self, code, corps, typ, cache=False):
                self.send_response(code)
                self.send_header('Content-Type', typ)
                self.send_header('Cache-Control', 'max-age=86400' if cache else 'no-store')
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                if self.path.startswith('/etat'):
                    import langue            # 26/11 : textes affichés traduits (valeurs renvoyées en français)
                    e = langue.etat_vue(dict(lien.etat, version_prete=lien.version_prete))
                    self._envoyer(200, json.dumps(e).encode(), 'application/json')
                elif self.path.startswith('/three/'):            # three.js local (tools/web/three)
                    rel = self.path.split('?')[0][len('/three/'):]
                    chemin = os.path.normpath(os.path.join(THREE, *rel.split('/')))
                    if chemin.startswith(THREE + os.sep) and chemin.endswith('.js') and os.path.isfile(chemin):
                        with open(chemin, 'rb') as fh:
                            self._envoyer(200, fh.read(), 'text/javascript; charset=utf-8', cache=True)
                    else:
                        self._envoyer(404, b'', 'text/plain')
                elif self.path in ('/', '/index.html') or self.path.startswith('/?'):
                    try:
                        with open(lien.page, 'rb') as fh:
                            corps = fh.read() if lien.version_prete else attente()
                    except OSError:
                        corps = attente()
                    self._envoyer(200, corps, 'text/html; charset=utf-8')
                else:
                    self._envoyer(404, b'', 'text/plain')

            def do_POST(self):
                if self.path.startswith('/action'):
                    n = int(self.headers.get('Content-Length') or 0)
                    try:
                        a = json.loads(self.rfile.read(n) or b'{}')
                        if isinstance(a, dict) and a.get('a'):
                            lien.actions.put(a)
                    except ValueError:
                        pass
                    self._envoyer(204, b'', 'text/plain')
                else:
                    self._envoyer(404, b'', 'text/plain')

        for port in range(8765, 8785):
            try:
                self._srv = ServeurSeul(('127.0.0.1', port), H)
                break
            except OSError:
                continue
        if not self._srv:
            raise OSError('aucun port libre entre 8765 et 8784')
        self._srv.daemon_threads = True
        self.port = self._srv.server_address[1]
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self.port

    def url(self):
        return f'http://127.0.0.1:{self.port}/'

    # ------------------------------------------------------------------ page
    def preparer(self, version, scene, titre, noms=None):
        """page de la scène `version` (en arrière-plan) ; rien si elle est prête ou déjà en préparation"""
        if version == self.version_prete or version in self._identiques or scene is None:
            return
        if self._en_cours is not None:   # 22/12 : une page à la fois ; l'appelant redemande à chaque tour
            return
        self._en_cours = version
        os.makedirs(os.path.dirname(self.page), exist_ok=True)

        def travail():
            import vue3d
            tmp = self.page + f'.{version}.tmp'
            try:
                extra = {'lien': True, 'version': version}
                if self.ecrire:
                    self.ecrire(scene, tmp, titre, noms, extra)
                else:
                    vue3d.write_html_scene(scene, tmp, titre, names=noms, extra=extra)
                # 21/11 (demande : la vue se rechargeait à chaque sauvegarde du jeu) : une scène recalculée mais
                # identique garde la page affichée
                import hashlib
                with open(tmp, 'rb') as fh:
                    emp = hashlib.md5(fh.read().replace(f'"{version}"'.encode(), b'""')).hexdigest()
                if self._en_cours == version and emp == self._empreinte and self.version_prete:
                    os.remove(tmp)
                    self._identiques.add(version)
                elif self._en_cours == version:          # une scène plus récente a pu être demandée entre-temps
                    os.replace(tmp, self.page)
                    self.version_prete, self._empreinte = version, emp
                else:
                    os.remove(tmp)
            except Exception as ex:
                if os.path.exists(tmp):
                    os.remove(tmp)
                if type(ex).__name__ != 'Annule':
                    self.log(f'vue 3D reliée : page impossible ({ex!r})')
            finally:
                if self._en_cours == version:
                    self._en_cours = None
        threading.Thread(target=travail, daemon=True).start()
