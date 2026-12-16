//! Flameforger léger : remplace le gros moteur (Lua, menus, kfc-parser) par un
//! simple pilote de collage. Le chargeur (winmm.dll) appelle nos 4 fonctions ;
//! le moteur natif (kfc-runtime.dll) écrit les voxels sur le fil du jeu.
//!
//! Protocole (dossier <jeu>\flameforger\) :
//!   commandes\*.ffp   plans à coller (traités un par un, ordre alphabétique)
//!   faits\            commandes traitées
//!   annulation\       état d'avant chaque collage (.ffp à remettre dans commandes\ pour annuler)
//!   resultats\        <nom>.txt = OK ou ERREUR …
//!   logs\flameforger-leger.log
//!
//! Format .ffp : "FFPLAN1\0", i32 ox oy oz, u32 dx dy dz, puis dx*dy*dz u16
//! (petit-boutiste), ordre x puis y puis z ; valeur = (densité << 8) | matériau ;
//! 0xFFFF = garder ce qu'il y a dans le monde.
//! Sections facultatives ensuite (dans cet ordre) :
//!   "FFOBJ1\0\0", u32 n, n × {u64 modèle[2], f64 position[3] (m), f64 quaternion[4] (x y z w), u32 itemId}
//!     objets à poser après les voxels ;
//!   "FFDEL1\0\0", u64 session, u32 n, n × u32 poignée : objets à retirer (annulation d'un collage, même
//!     partie seulement : une poignée ne vaut que pour la session du monde où l'objet a été posé).
//!   "FFDEL2\0\0", u64 session, u32 n, n × {u32 poignée, u32 itemId, f64 position[3] (m)} (22/11) : objets à
//!     retirer, RETROUVÉS PAR LEUR POSITION (type + position) : marche aussi après un redémarrage du jeu.
//!   "FFMOV1\0\0", u32 n, n × {u32 itemId, f64 de[3] (m), f64 vers[3] (m), f64 quaternion[4] (x y z w)} (22/11) :
//!     objets EXISTANTS déplacés (retrouvés par type + position, puis keen::ecs::CurrentTransform réécrit comme
//!     KfcRuntimeWorldEntitySetScale) : un coffre garde son contenu. Quaternion nul = rotation gardée.
//!     Annulation : le mouvement inverse.
//!   "FFINFO1\0", u32 n, n × {u32 itemId, f64 position[3] (m)} (23/11, DIAGNOSTIC) : relève tous les composants ECS
//!     lisibles de ces objets (liste runtime\ecs-contrat.txt) dans resultats\<nom>-composants.txt (nom, taille, hex).
//!   23/11 : FFMOV1 sur un COFFRE (objet avec keen::ecs::Inventory) = REMPLACEMENT, visible en direct : coffre neuf
//!     posé à la nouvelle place, contenu des 8 cases du coffre passé dedans (KfcRuntimeEcsCompareExchangeInventory),
//!     ancien coffre (vide) retiré. 24/11 : rangée par rangée (InventorySetup.linksEntities). Refusé sans rien
//!     changer si un objet unique (arme, armure…) est dedans.
//!   25/11 COMMANDE À PART (fichier commençant par « FFCAP1\0\0 ») : i32 o[3], u32 d[3], u32 drapeaux (1 = objets) :
//!     CAPTURE EN DIRECT de la zone (voxels lus dans le monde chargé + objets qui y sont posés), rien n'est changé.
//!     Résultat : resultats\<nom>.ffc = "FFCAPR1\0", i32 o[3], u32 d[3], d0·d1·d2 u16 (même ordre que .ffp), u32 n,
//!     n × {u64 modèle[2], f64 position[3] (m), f64 quaternion[4] (x y z w), u32 itemId, u32 drapeaux
//!     (1 = inventaire : coffre…, 2 = taille changée)}, puis resultats\<nom>.txt (OK capture …).
//!     Drapeau 2 (25/11) : pièces de toit ENTIÈREMENT dans la zone ajoutées à la fin : "FFPIE1\0\0", u32 n, n × 32 o.
//!   25/11 PIÈCES DE TOIT (boîtes « snapping » du jeu, moteur modifié : KfcRuntimeSnapping*) :
//!   "FFPIE1\0\0", u32 n, n × {i32 coin minimum[3] (voxels), u8 entrée[20] de la section snapping de la sauvegarde}
//!     pièces à POSER après les objets (déjà là, même place / forme / taille : ignorée) ;
//!   "FFPDE1\0\0", même contenu : pièces à RETIRER (retrouvées par place + forme + taille : marche après redémarrage).
//!   Annulation : pièces posées -> FFPDE1, pièces retirées -> FFPIE1.
//!   25/11 « REGROUPER LES COFFRES » : "FFTRA1\0\0", u32 n, n × {u32 itemId, u32 pile max, u32 type du coffre source,
//!     f64 position source[3] (m), u32 type du coffre cible, f64 position cible[3] (m), u32 quantité} (68 o) : piles
//!     passées EN DIRECT d'un coffre à l'autre, tout ou rien (coffre bougé / objet manquant / plus de place / jeu
//!     occupé -> rien changé). Annulation : les mouvements inverses.
//!   30/11 RELEVÉ DES STOCKS EN DIRECT (COMMANDE À PART, LECTURE SEULE) : fichier commandes\<nom>.stk (extension à
//!     part : jamais pris pour un collage, traité à CHAQUE passage, même pendant un collage en cours, entre deux lots)
//!     = "FFSTK1\0\0", u32 nb, nb × f64 boîte[6] (x0 y0 z0 x1 y1 z1, m, mêmes boîtes que FFRES1 : zones des bases),
//!     u32 nt, nt × u32 types acceptés (itemId ; 0 type = tout objet posé qui a un inventaire : coffres ET ateliers
//!     à stock). Pour chaque objet posé dans une boîte dont l'inventaire est lisible (InventorySetup + rangées liées,
//!     sinon Inventory seul) : resultats\<nom>.ffs = "FFSTKR1\0", u32 n, n × {u32 itemId, u64 modèle[2] (0 si
//!     inconnu), f64 position[3] (m, même repère que la sauvegarde), u32 nc, nc × {u32 itemId, u32 quantité}} (cases
//!     vides ignorées, rangées dans l'ordre), puis resultats\<nom>.txt (« OK relevé … » / « ERREUR … ») et la commande
//!     est EFFACÉE (pas rangée dans faits\ : l'appli en envoie une toutes les quelques secondes). Rien n'est écrit dans
//!     le jeu. Jeu occupé (recherche refusée ~0,1 s) / plus de BUDGET_STOCK -> ERREUR courte, sans attendre.

mod telechargement;

use std::ffi::{c_char, c_void};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const MAGIC: &[u8; 8] = b"FFPLAN1\0";
const GARDER: u16 = 0xFFFF;
const BLOC: i64 = 32; // blocs alignés de 32 (le moteur accepte 65 536 cases au plus)
const MAX_CASES: u64 = 64 * 1024 * 1024;
const ATTENTE: &str = "ATTENTE:";
const ESSAIS_MAX: u32 = 60; // 60 × 0,5 s = 30 s d'attente du terrain
const EN_PARALLELE: usize = 4; // objets retirés / posés / coffres remplacés en même temps (un fil chacun)
// 26/11 : poses aussi en parallèle (le « 1 sur 4 » du 22/11 venait du pré-contrôle dispo, retiré) ; retraits
// vraiment parallèles avec kfc-runtime 26/11 (verrou natif seulement pendant l'envoi de l'ordre).
// « jeu occupé » -> nouvel essai 100 ms plus tard, au plus ESSAIS_OBJET fois de suite (10 s).
const ESSAIS_OBJET: u32 = 100;
/// 29/11 : poses par paquets : objets posés par lot (une commande groupée) ; le moteur en accepte 32 au plus
/// 30/11 : 16 -> 32 : la lenteur (« ~5-6 objets / s ») venait de NOS vérifications (VirtualQuery), corrigées ;
/// chaque paquet coûte ~125 ms fixes (recherche de la file) -> paquets pleins
const PAQUET: usize = 32;
/// 30/11 : mesures des paquets (moteur) en attente d'être écrites au journal
static MESURES: std::sync::Mutex<Vec<String>> = std::sync::Mutex::new(Vec::new());
/// 30/11 : paquets envoyés EN MÊME TEMPS par lot (un fil chacun, chacun dans sa file de commandes du jeu)
// 30/11 ESSAI EN JEU : 2 paquets ensemble = AUCUN gain (le jeu crée ~5-6 objets / s au total, toutes files
// confondues) et le 2e paquet dépassait l'attente -> « posé mais non retrouvé », session bloquée. Remis à 1.
const PAQUETS_EN_PARALLELE: usize = 1;
const PAQUET_MAX: usize = 32;
const MAGIC_OBJ: &[u8; 8] = b"FFOBJ1\0\0";
const MAGIC_DEL: &[u8; 8] = b"FFDEL1\0\0";
const MAGIC_DEL2: &[u8; 8] = b"FFDEL2\0\0";
const MAGIC_MOV: &[u8; 8] = b"FFMOV1\0\0";
const MAGIC_INFO: &[u8; 8] = b"FFINFO1\0";
/// 25/11 : capture EN DIRECT d'une zone (commande) et son résultat (resultats\<nom>.ffc)
const MAGIC_CAP: &[u8; 8] = b"FFCAP1\0\0";
const MAGIC_CAPR: &[u8; 8] = b"FFCAPR1\0";
/// 30/11 : relevé des stocks en direct (commande à part commandes\<nom>.stk) et sa réponse (resultats\<nom>.ffs)
const MAGIC_STK: &[u8; 8] = b"FFSTK1\0\0";
const MAGIC_STKR: &[u8; 8] = b"FFSTKR1\0";
/// durée maximale d'un relevé des stocks (au-delà : erreur, l'appli garde la sauvegarde)
const BUDGET_STOCK: Duration = Duration::from_millis(1500);
const TAILLE_MOV: usize = 4 + 24 + 24 + 32;
/// 25/11 : pièces de toit à poser / à retirer
const MAGIC_PIE: &[u8; 8] = b"FFPIE1\0\0";
const MAGIC_PDE: &[u8; 8] = b"FFPDE1\0\0";
const TAILLE_PIE: usize = 12 + 20;
const MAGIC_RES: &[u8; 8] = b"FFRES1\0\0"; // 26/11 : ressources à retirer des coffres (collage)
const MAGIC_REN: &[u8; 8] = b"FFREN1\0\0"; // 26/11 : ressources à rendre aux coffres (annulation)
const TAILLE_REN: usize = 4 + 24 + 4 * 4;
const MAGIC_TRA: &[u8; 8] = b"FFTRA1\0\0"; // 25/11 : regrouper les coffres (objets passés d'un coffre à un autre)
const TAILLE_TRA: usize = 4 * 3 + 24 + 4 + 24 + 4;
const ABSENT: &str = "ABSENT:";
const TRANSFORM: &std::ffi::CStr = c"keen::ecs::CurrentTransform";
/// objet à retirer : poignée + (itemId, position) quand on les connaît (FFDEL2)
type Info = Option<(u32, [f64; 3])>;
const TAILLE_OBJ: usize = 16 + 24 + 32 + 4;

unsafe extern "system" {
    fn GetModuleHandleW(name: *const u16) -> *mut c_void;
    fn GetProcAddress(module: *mut c_void, name: *const c_char) -> *const c_void;
    fn GetCurrentProcessId() -> u32;
    fn CreateProcessW(app: *const u16, cmd: *mut u16, pa: *const c_void, ta: *const c_void, inherit: i32,
        flags: u32, env: *const c_void, dir: *const u16, si: *const StartupInfo, pi: *mut ProcessInfo) -> i32;
    fn CloseHandle(h: *mut c_void) -> i32;
}

#[repr(C)]
struct StartupInfo {
    cb: u32,
    reserved: [usize; 2],
    title: usize,
    x: [u32; 8],
    flags: u16,
    show: u16,
    reserved2: u16,
    reserved3: usize,
    handles: [usize; 3],
}

#[repr(C)]
#[derive(Default)]
struct ProcessInfo {
    process: usize,
    thread: usize,
    pid: u32,
    tid: u32,
}

/// Lance le menu en jeu (config/menu-jeu.txt : 1re ligne = programme, 2e = arguments où {pid} est
/// remplacé par le n° du jeu, 3e = dossier de travail). Absent = pas de menu.
/// 01/12 (mod classique : zip décompressé dans le dossier du jeu) : sans menu-jeu.txt, l'appli livrée avec le mod
/// dans flameforger\app\ (Python embarqué) est lancée si elle est là.
fn texte_menu_classique(dossier: &Path) -> Option<String> {
    let app = dossier.join("app");
    let programme = app.join("python").join("pythonw.exe");
    let script = app.join("tools").join("compagnon.py");
    if !programme.is_file() || !script.is_file() {
        return None;
    }
    Some(format!("{}\n\"{}\" --en-jeu {{pid}}\n{}", programme.display(), script.display(), app.display()))
}

fn lancer_menu(dossier: &Path) -> Result<String, String> {
    let chemin = dossier.join("config").join("menu-jeu.txt");
    let texte = match fs::read_to_string(&chemin) {
        Ok(t) => t,
        Err(_) => texte_menu_classique(dossier)
            .ok_or_else(|| "pas de config/menu-jeu.txt ni d'appli dans app\\ : menu en jeu désactivé".to_string())?,
    };
    let l: Vec<&str> = texte.lines().map(str::trim).collect();
    if l.len() < 3 || l[0].is_empty() {
        return Err("config/menu-jeu.txt incomplet (programme, arguments, dossier)".into());
    }
    let w = |t: &str| t.encode_utf16().chain(Some(0)).collect::<Vec<u16>>();
    let args = l[1].replace("{pid}", &unsafe { GetCurrentProcessId() }.to_string());
    let mut cmd = w(&format!("\"{}\" {}", l[0], args));
    let (app, dir) = (w(l[0]), w(l[2]));
    let si = StartupInfo { cb: std::mem::size_of::<StartupInfo>() as u32, reserved: [0; 2], title: 0, x: [0; 8],
        flags: 0, show: 0, reserved2: 0, reserved3: 0, handles: [0; 3] };
    let mut pi = ProcessInfo::default();
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    const CREATE_UNICODE_ENVIRONMENT: u32 = 0x0000_0400;
    let ok = unsafe {
        CreateProcessW(app.as_ptr(), cmd.as_mut_ptr(), std::ptr::null(), std::ptr::null(), 0,
            CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT, std::ptr::null(), dir.as_ptr(), &si, &mut pi)
    };
    if ok == 0 {
        return Err(format!("menu en jeu non lancé ({})", l[0]));
    }
    unsafe {
        CloseHandle(pi.thread as *mut c_void);
        CloseHandle(pi.process as *mut c_void);
    }
    Ok(format!("menu en jeu lancé (processus {})", pi.pid))
}

type FnSession = unsafe extern "C" fn() -> u64;
/// 01/12 : KfcRuntimeWorldContextKind : 0 inconnu, 1 monde modifiable (solo / hôte), 2 copie du monde d'un autre
/// (invité, serveur dédié) : lecture seule
type FnGenre = unsafe extern "C" fn() -> u32;
type FnDispo = unsafe extern "C" fn(*const c_char) -> bool;
type FnLire = unsafe extern "C" fn(u64, *const i32, *const u32, *mut u16, usize, *mut usize) -> u32;
type FnEcrire = unsafe extern "C" fn(*const i32, *const u32, *const u16, usize, *mut u32) -> bool;
type FnContrat = unsafe extern "C" fn(*const *const c_char, *const u32, usize) -> bool;
type FnPoser = unsafe extern "C" fn(*const u64, *const f64, *const f64, u32, u32, *mut u32, *mut u32) -> bool;
type FnRetirer = unsafe extern "C" fn(u32, *mut u32) -> bool;
/// 29/11 KfcRuntimeWorldEntitySpawnBatch : (n, modèles, positions, rotations, items, drapeaux, poignées, issues) -> envoyés
type FnPoserLot =
    unsafe extern "C" fn(u32, *const u64, *const f64, *const f64, *const u32, u32, *mut u32, *mut u32) -> u32;
/// 30/11 KfcRuntimeWorldEntityDestroyHandleBatch : (n, poignées, issues) -> envoyés
type FnRetirerLot = unsafe extern "C" fn(u32, *const u32, *mut u32) -> u32;
type FnRecettes = unsafe extern "C" fn(*const Recette, usize) -> bool;
type FnChercher = unsafe extern "C" fn(*const f64, f64, *mut Fiche, usize) -> usize;
type FnEcsLire = unsafe extern "C" fn(u32, *const c_char, *mut c_void, usize) -> bool;
type FnPlacerObjet = unsafe extern "C" fn(u32, *const f64, *const f64) -> u32;
type FnRaison = unsafe extern "C" fn(*mut c_char, usize) -> usize;
type FnEcsCas = unsafe extern "C" fn(u32, *const c_char, *const c_void, *const c_void, *const c_void, usize) -> u32;
type FnResoudre = unsafe extern "C" fn(u32) -> u32;
type FnModele = unsafe extern "C" fn(u32, *mut u8) -> bool;
// 25/11 pièces de toit (moteur modifié, ecs/snapping_boxes.cpp)
type FnPieceAjout = unsafe extern "C" fn(u64, *const i32, *const u8, *mut u64) -> u32;
type FnPieceRetrait = unsafe extern "C" fn(u64, u64) -> u32;
type FnPieceLire = unsafe extern "C" fn(u64, *const i32, *const i32, *mut BoitePiece, usize, *mut usize) -> u32;
type FnPieceDire = unsafe extern "C" fn(u64, *mut c_char, usize) -> usize;
type FnDiag = unsafe extern "C" fn(*mut c_char, usize);

/// 25/11 (demande : « je bouge mais je reviens à ma position » pendant les poses) : RYTHME DE LA SIMULATION du jeu,
/// relevé par le nombre de passages du répartiteur du moteur natif (KfcRuntimeDiagnostics, dispatcher.drainCount :
/// une fois par image du fil ECS du jeu). Au repos vs pendant une commande : une forte baisse = la simulation (hôte)
/// prend du retard -> le personnage est ramené en arrière. Relevé seulement, rien n'est changé dans le jeu.
fn images_du_jeu() -> Option<u64> {
    use std::sync::atomic::{AtomicUsize, Ordering};
    static DIAG: AtomicUsize = AtomicUsize::new(0);
    let mut f = DIAG.load(Ordering::Relaxed);
    if f == 0 {
        let nom: Vec<u16> = "kfc-runtime.dll\0".encode_utf16().collect();
        unsafe {
            let module = GetModuleHandleW(nom.as_ptr());
            if module.is_null() {
                return None;
            }
            f = GetProcAddress(module, c"KfcRuntimeDiagnostics".as_ptr()) as usize;
        }
        if f == 0 {
            return None;
        }
        DIAG.store(f, Ordering::Relaxed);
    }
    let diag = unsafe { std::mem::transmute::<usize, FnDiag>(f) };
    let mut taille = 1 << 16;
    for _ in 0..2 {
        let mut b = vec![0u8; taille];
        unsafe { diag(b.as_mut_ptr().cast(), b.len()) };
        let fin = b.iter().position(|&c| c == 0).unwrap_or(b.len());
        let texte = String::from_utf8_lossy(&b[..fin]);
        if let Some(n) = nombre_apres(&texte, "\"drainCount\":") {
            return Some(n);
        }
        match nombre_apres(&texte, "\"requiredBytes\":") {
            Some(n) if n < (1 << 24) => taille = n as usize + 1024,
            _ => return None,
        }
    }
    None
}

fn nombre_apres(texte: &str, cle: &str) -> Option<u64> {
    let reste = &texte[texte.find(cle)? + cle.len()..];
    let chiffres: String = reste.trim_start().chars().take_while(|c| c.is_ascii_digit()).collect();
    chiffres.parse().ok()
}

/// relevés du rythme : (heure, images) au repos ; pendant la commande en cours (début, dernier, pire lot)
#[derive(Default)]
struct Rythme {
    repos: Option<(Instant, u64)>,
    repos_ips: Option<f64>,
    actif: bool,
    debut: Option<(Instant, u64)>,
    dernier: Option<(Instant, u64)>,
    pire: Option<(f64, u128)>,
}

static RYTHME: std::sync::Mutex<Option<Rythme>> = std::sync::Mutex::new(None);

fn rythme<R>(f: impl FnOnce(&mut Rythme) -> R) -> R {
    let mut g = RYTHME.lock().unwrap_or_else(|e| e.into_inner());
    f(g.get_or_insert_with(Rythme::default))
}

/// au repos (aucune commande) : un relevé toutes les 2 s ; images / s calculées seulement si rien n'a tourné entre-temps
fn rythme_repos() {
    let maintenant = Instant::now();
    if rythme(|r| r.repos.is_some_and(|(t, _)| maintenant.duration_since(t) < Duration::from_secs(2))) {
        return;
    }
    let Some(n) = images_du_jeu() else { return };
    rythme(|r| {
        if let Some((t, n0)) = r.repos
            && !r.actif
            && n >= n0
        {
            r.repos_ips = Some((n - n0) as f64 / maintenant.duration_since(t).as_secs_f64());
        }
        r.repos = Some((maintenant, n));
        r.actif = false;
    });
}

/// une commande commence (1er passage) : relevé de départ
fn rythme_debut() {
    let n = images_du_jeu();
    rythme(|r| {
        r.actif = true;
        if r.debut.is_none()
            && let Some(n) = n
        {
            r.debut = Some((Instant::now(), n));
            r.dernier = r.debut;
            r.pire = None;
        }
    });
}

/// fin d'un lot d'objets : images / s de ce lot (lots de plus de 0,3 s seulement : les autres sont trop courts)
fn rythme_lot() {
    let Some(n) = images_du_jeu() else { return };
    let maintenant = Instant::now();
    rythme(|r| {
        if let Some((t, n0)) = r.dernier {
            let ms = maintenant.duration_since(t).as_millis();
            if ms >= 300 && n >= n0 {
                let ips = (n - n0) as f64 * 1000.0 / ms as f64;
                if r.pire.is_none_or(|(p, _)| ips < p) {
                    r.pire = Some((ips, ms));
                }
            }
        }
        r.dernier = Some((maintenant, n));
    });
}

/// commande finie : texte « rythme du jeu : … » pour le journal (None si le moteur ne donne pas le relevé)
fn rythme_fin() -> Option<String> {
    let n = images_du_jeu();
    let maintenant = Instant::now();
    rythme(|r| {
        let debut = r.debut.take();
        r.dernier = None;
        let pire = r.pire.take();
        r.actif = true;
        let ((t, n0), n) = (debut?, n?);
        let s = maintenant.duration_since(t).as_secs_f64();
        if s < 0.05 || n < n0 {
            return None;
        }
        let pendant = (n - n0) as f64 / s;
        let repos = r.repos_ips.map(|x| format!("{x:.0} images/s au repos, ")).unwrap_or_default();
        let pire = pire.map(|(p, ms)| format!(" (pire lot : {p:.0} images/s sur {ms} ms)")).unwrap_or_default();
        Some(format!("rythme du jeu : {repos}{pendant:.0} pendant la commande ({s:.1} s){pire}"))
    })
}

/// KfcRuntimeSnappingBox (40 o)
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct BoitePiece {
    id: u64,
    pos: [i32; 3],
    raw: [u8; 20],
}

/// pièce de toit : coin minimum (voxels absolus) + entrée de 20 o de la sauvegarde
#[derive(Clone, Copy, Debug, PartialEq)]
struct Piece {
    pos: [i32; 3],
    raw: [u8; 20],
}
impl Piece {
    fn taille(&self) -> [i32; 3] {
        [self.raw[12] as i32, self.raw[13] as i32, self.raw[14] as i32]
    }
    fn forme(&self) -> u32 {
        u32::from_le_bytes(self.raw[..4].try_into().unwrap())
    }
    /// même pièce : place, forme, taille (le matériau peut avoir été changé en jeu)
    fn meme(&self, b: &BoitePiece) -> bool {
        b.pos == self.pos && b.raw[..4] == self.raw[..4] && b.raw[12..15] == self.raw[12..15]
    }
}
const INVENTAIRE: &std::ffi::CStr = c"keen::ecs::Inventory";
const INV_SETUP: &std::ffi::CStr = c"keen::ecs::InventorySetup";
const INV_VIDE: &std::ffi::CStr = c"keen::ecs::InventoryEmptyState";
const NOM_JOUEUR: &std::ffi::CStr = c"keen::ecs::CustomPlayerString";   // 24/11 : nom donné en jeu
/// attente maximale de l'inventaire du coffre neuf avant d'abandonner (le coffre neuf est alors retiré)
const ATTENTE_COFFRE: Duration = Duration::from_secs(8);

/// 26/11 : poignées en cours de retrait (retraits en parallèle : un seul fil par objet).
static EN_RETRAIT: std::sync::Mutex<Vec<u32>> = std::sync::Mutex::new(Vec::new());

/// Réservation d'une poignée pour un retrait, rendue à la fin (Drop).
struct Prise(u32);

impl Prise {
    /// Some = réservée ; None = un autre fil la retirait (on a attendu qu'il finisse, ≤ 3 s).
    fn prendre(poignee: u32) -> Option<Prise> {
        let fin = Instant::now() + Duration::from_secs(3);
        let mut attendu = false;
        loop {
            {
                let mut g = EN_RETRAIT.lock().unwrap_or_else(|e| e.into_inner());
                if !g.contains(&poignee) {
                    if attendu {
                        return None; // l'autre fil a fini : l'objet est sans doute parti
                    }
                    g.push(poignee);
                    return Some(Prise(poignee));
                }
            }
            attendu = true;
            if Instant::now() >= fin {
                return None;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    }
}

impl Drop for Prise {
    fn drop(&mut self) {
        EN_RETRAIT.lock().unwrap_or_else(|e| e.into_inner()).retain(|&h| h != self.0);
    }
}

/// remplacement d'un coffre en cours (23/11) : se fait en plusieurs passages (le jeu doit préparer le coffre neuf)
#[derive(Clone, Copy, Debug)]
struct Remplacement {
    ancien: u32,
    neuf: u32,
    rotation_ancienne: [f64; 4],
    contenu_passe: bool,
    depuis: Instant,
}

/// Inventory (96 o) = 8 × ItemStack {u32 itemId, u32 nombre, u32 pide (objet unique)}
fn inventaire_vide(inv: &[u8; 96]) -> bool {
    (0..8).all(|i| inv[12 * i..12 * i + 12].iter().all(|&b| b == 0))
}
fn objet_unique(inv: &[u8; 96]) -> bool {
    (0..8).any(|i| inv[12 * i + 8..12 * i + 12].iter().any(|&b| b != 0))
}
/// InventorySetup (84 o) : linksEntities = 16 × u32 (réserves liées), …, isInitialized à l'octet 83
/// piles d'un inventaire, lisibles : « case:itemId x nombre » (* = objet unique) (diagnostic des refus, 24/11)
fn piles(inv: &[u8; 96]) -> String {
    let u = |k: usize| u32::from_le_bytes(inv[k..k + 4].try_into().unwrap());
    let v: Vec<String> = (0..8)
        .filter(|&i| u(12 * i) != 0 || u(12 * i + 4) != 0)
        .map(|i| format!("{i}:{}x{}{}", u(12 * i), u(12 * i + 4), if u(12 * i + 8) != 0 { "*" } else { "" }))
        .collect();
    format!("[{}]", v.join(" "))
}
fn liens_reserves(setup: &[u8; 84]) -> Vec<u32> {
    (0..16).map(|i| u32::from_le_bytes(setup[4 * i..4 * i + 4].try_into().unwrap())).filter(|&x| x != 0).collect()
}

/// KfcRuntimePropRecord (objet trouvé dans une zone ; position en m × 2^32)
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Fiche {
    poignee: u32,
    item: u32,
    position: [i64; 3],
    orientation: [f32; 4],
    echelle: [f32; 3],
    modele: [u64; 2],
    entite: u32,
}

#[repr(C)]
struct Recette {
    item: u32,
    boite: [f32; 6],
    retour: u32,
}

/// Donne au moteur le catalogue des objets posables (runtime\recettes-objets.txt, fait par
/// tools/recettes_objets.py) : sans lui, il refuse de retirer un objet (annulation, code 1).
fn donner_recettes(dossier: &Path) -> Result<usize, String> {
    let chemin = dossier.join("runtime").join("recettes-objets.txt");
    let texte = fs::read_to_string(&chemin).map_err(|e| format!("{} : {e}", chemin.display()))?;
    let mut liste = Vec::new();
    for ligne in texte.lines().filter(|l| !l.trim().is_empty()) {
        let c: Vec<&str> = ligne.split('\t').collect();
        let err = || format!("ligne invalide : {ligne}");
        if c.len() != 8 {
            return Err(err());
        }
        let mut boite = [0f32; 6];
        for (i, b) in boite.iter_mut().enumerate() {
            *b = c[i + 1].trim().parse().map_err(|_| err())?;
        }
        liste.push(Recette { item: c[0].parse().map_err(|_| err())?, boite, retour: c[7].trim().parse().map_err(|_| err())? });
    }
    let nom: Vec<u16> = "kfc-runtime.dll\0".encode_utf16().collect();
    let f = unsafe {
        let module = GetModuleHandleW(nom.as_ptr());
        if module.is_null() {
            return Err("kfc-runtime.dll pas encore chargé".into());
        }
        GetProcAddress(module, c"KfcRuntimeWorldEntityRegisterPropRecipes".as_ptr())
    };
    if f.is_null() {
        return Err("KfcRuntimeWorldEntityRegisterPropRecipes introuvable".into());
    }
    let f = unsafe { std::mem::transmute::<*const c_void, FnRecettes>(f) };
    if unsafe { f(liste.as_ptr(), liste.len()) } { Ok(liste.len()) } else { Err("catalogue refusé par le moteur".into()) }
}

/// Donne au moteur natif la liste des composants ECS du jeu (nom, taille),
/// lue dans runtime\ecs-contrat.txt (« nom<TAB>taille » par ligne, extrait une
/// fois par version du jeu avec tools/contrat_ecs.py). Sans elle, la lecture
/// des voxels répond « session périmée » (code 4).
fn donner_contrat(dossier: &Path) -> Result<usize, String> {
    let chemin = dossier.join("runtime").join("ecs-contrat.txt");
    let texte = fs::read_to_string(&chemin).map_err(|e| format!("{} : {e}", chemin.display()))?;
    let mut noms = Vec::new();
    let mut tailles = Vec::new();
    for ligne in texte.lines().filter(|l| !l.trim().is_empty()) {
        let (nom, taille) = ligne.split_once('\t').ok_or("ligne sans tabulation")?;
        let taille: u32 = taille.trim().parse().map_err(|_| format!("taille invalide : {ligne}"))?;
        noms.push(std::ffi::CString::new(nom.trim()).map_err(|_| "nom invalide")?);
        tailles.push(taille);
    }
    let nom: Vec<u16> = "kfc-runtime.dll\0".encode_utf16().collect();
    let f = unsafe {
        let module = GetModuleHandleW(nom.as_ptr());
        if module.is_null() {
            return Err("kfc-runtime.dll pas encore chargé".into());
        }
        GetProcAddress(module, c"KfcRuntimeEcsConfigure".as_ptr())
    };
    if f.is_null() {
        return Err("KfcRuntimeEcsConfigure introuvable".into());
    }
    let f = unsafe { std::mem::transmute::<*const c_void, FnContrat>(f) };
    let pointeurs: Vec<*const c_char> = noms.iter().map(|n| n.as_ptr()).collect();
    if unsafe { f(pointeurs.as_ptr(), tailles.as_ptr(), pointeurs.len()) } {
        Ok(pointeurs.len())
    } else {
        Err("contrat refusé par le moteur".into())
    }
}

#[derive(Clone, Copy)]
struct Natif {
    session: FnSession,
    dispo: FnDispo,
    lire: FnLire,
    ecrire: FnEcrire,
    poser: Option<FnPoser>,
    retirer: Option<FnRetirer>,
    chercher: Option<FnChercher>,
    ecs_lire: Option<FnEcsLire>,
    ecs_cas: Option<FnEcsCas>,
    /// KfcRuntimeWorldEntitySetTransform (moteur modifié 22/11 : composant suivi autorisé, enregistreur du jeu)
    placer_objet: Option<FnPlacerObjet>,
    raison: Option<FnRaison>,
    /// 23/11 : KfcRuntimeEcsCompareExchangeInventory (moteur modifié : composants d'inventaire seulement)
    ecs_inv: Option<FnEcsCas>,
    /// KfcRuntimeEcsResolve (n° d'entité -> poignée)
    resoudre: Option<FnResoudre>,
    /// KfcRuntimeEcsTemplateUuid (modèle d'un objet par sa poignée : la recherche ne le donne pas toujours)
    modele: Option<FnModele>,
    /// 25/11 : KfcRuntimeSnappingAdd / Remove / Query / Describe (pièces de toit)
    piece_ajout: Option<FnPieceAjout>,
    piece_retrait: Option<FnPieceRetrait>,
    piece_lire: Option<FnPieceLire>,
    piece_dire: Option<FnPieceDire>,
    /// 29/11 : poses par paquets (moteur modifié) ; absent -> une pose par fil comme avant
    poser_lot: Option<FnPoserLot>,
    /// 30/11 : retraits par paquets (moteur modifié) ; absent -> un retrait par fil comme avant
    retirer_lot: Option<FnRetirerLot>,
    /// 30/11 : KfcRuntimeBatchTimingText (mesure du dernier paquet : files du jeu, confirmations) -> journal
    mesure_lot: Option<FnRaison>,
    /// 01/12 : rôle du monde (hôte ou invité), écrit dans etat-monde.txt pour l'appli
    genre: Option<FnGenre>,
}

impl Natif {
    fn charger() -> Option<Natif> {
        let nom: Vec<u16> = "kfc-runtime.dll\0".encode_utf16().collect();
        unsafe {
            let module = GetModuleHandleW(nom.as_ptr());
            if module.is_null() {
                return None;
            }
            let f = |n: &[u8]| GetProcAddress(module, n.as_ptr().cast());
            let (s, d, l, e) = (
                f(b"KfcRuntimeWorldSessionId\0"),
                f(b"KfcRuntimeWorldOperationAvailable\0"),
                f(b"KfcRuntimeWorldVoxelReadForSession\0"),
                f(b"KfcRuntimeWorldVoxelWrite\0"),
            );
            if s.is_null() || d.is_null() || l.is_null() || e.is_null() {
                return None;
            }
            let (po, re) = (f(b"KfcRuntimeWorldEntitySpawn\0"), f(b"KfcRuntimeWorldEntityDestroyHandle\0"));
            let ch = f(b"KfcRuntimeWorldEntityQueryProps\0");
            let (el, ec) = (f(b"KfcRuntimeEcsRead\0"), f(b"KfcRuntimeEcsCompareExchange\0"));
            let (pt, ra) = (f(b"KfcRuntimeWorldEntitySetTransform\0"), f(b"KfcRuntimeEcsLastWriteReason\0"));
            let (ei, rs) = (f(b"KfcRuntimeEcsCompareExchangeInventory\0"), f(b"KfcRuntimeEcsResolve\0"));
            let tu = f(b"KfcRuntimeEcsTemplateUuid\0");
            let (pa, pr) = (f(b"KfcRuntimeSnappingAdd\0"), f(b"KfcRuntimeSnappingRemove\0"));
            let (pl, pd) = (f(b"KfcRuntimeSnappingQuery\0"), f(b"KfcRuntimeSnappingDescribe\0"));
            let lo = f(b"KfcRuntimeWorldEntitySpawnBatch\0");
            let rl = f(b"KfcRuntimeWorldEntityDestroyHandleBatch\0");
            let ml = f(b"KfcRuntimeBatchTimingText\0");
            let ge = f(b"KfcRuntimeWorldContextKind\0");
            Some(Natif {
                session: std::mem::transmute::<*const c_void, FnSession>(s),
                dispo: std::mem::transmute::<*const c_void, FnDispo>(d),
                lire: std::mem::transmute::<*const c_void, FnLire>(l),
                ecrire: std::mem::transmute::<*const c_void, FnEcrire>(e),
                poser: (!po.is_null()).then(|| std::mem::transmute::<*const c_void, FnPoser>(po)),
                retirer: (!re.is_null()).then(|| std::mem::transmute::<*const c_void, FnRetirer>(re)),
                chercher: (!ch.is_null()).then(|| std::mem::transmute::<*const c_void, FnChercher>(ch)),
                ecs_lire: (!el.is_null()).then(|| std::mem::transmute::<*const c_void, FnEcsLire>(el)),
                ecs_cas: (!ec.is_null()).then(|| std::mem::transmute::<*const c_void, FnEcsCas>(ec)),
                placer_objet: (!pt.is_null()).then(|| std::mem::transmute::<*const c_void, FnPlacerObjet>(pt)),
                raison: (!ra.is_null()).then(|| std::mem::transmute::<*const c_void, FnRaison>(ra)),
                ecs_inv: (!ei.is_null()).then(|| std::mem::transmute::<*const c_void, FnEcsCas>(ei)),
                resoudre: (!rs.is_null()).then(|| std::mem::transmute::<*const c_void, FnResoudre>(rs)),
                modele: (!tu.is_null()).then(|| std::mem::transmute::<*const c_void, FnModele>(tu)),
                piece_ajout: (!pa.is_null()).then(|| std::mem::transmute::<*const c_void, FnPieceAjout>(pa)),
                piece_retrait: (!pr.is_null()).then(|| std::mem::transmute::<*const c_void, FnPieceRetrait>(pr)),
                piece_lire: (!pl.is_null()).then(|| std::mem::transmute::<*const c_void, FnPieceLire>(pl)),
                piece_dire: (!pd.is_null()).then(|| std::mem::transmute::<*const c_void, FnPieceDire>(pd)),
                poser_lot: (!lo.is_null()).then(|| std::mem::transmute::<*const c_void, FnPoserLot>(lo)),
                retirer_lot: (!rl.is_null()).then(|| std::mem::transmute::<*const c_void, FnRetirerLot>(rl)),
                mesure_lot: (!ml.is_null()).then(|| std::mem::transmute::<*const c_void, FnRaison>(ml)),
                genre: (!ge.is_null()).then(|| std::mem::transmute::<*const c_void, FnGenre>(ge)),
            })
        }
    }
    fn pret(&self) -> bool {
        unsafe { (self.session)() != 0 && (self.dispo)(c"runtime.world.voxel.write".as_ptr()) }
    }
    fn lire(&self, o: [i32; 3], d: [u32; 3]) -> Result<Vec<u16>, String> {
        let n = (d[0] * d[1] * d[2]) as usize;
        let mut v = vec![0u16; n];
        let mut lu = 0usize;
        // Lecture liée à la session du monde (n'a pas besoin du fil du jeu).
        // 1 = réussi, 2 = terrain pas encore prêt, 3 refusé, 4 monde changé, 5 indisponible, 6 défaut.
        let session = unsafe { (self.session)() };
        let code = unsafe { (self.lire)(session, o.as_ptr(), d.as_ptr(), v.as_mut_ptr(), n, &mut lu) };
        match code {
            1 if lu == n => Ok(v),
            2 | 4 | 5 => Err(format!("{ATTENTE}terrain pas encore prêt en {o:?} (code {code})")),
            _ => Err(format!("lecture refusée en {o:?} taille {d:?} (code {code})")),
        }
    }
    fn ecrire(&self, o: [i32; 3], d: [u32; 3], v: &[u16]) -> Result<(), String> {
        let mut issue = 1u32;
        let ok = unsafe { (self.ecrire)(o.as_ptr(), d.as_ptr(), v.as_ptr(), v.len(), &mut issue) };
        if ok {
            return Ok(());
        }
        Err(match issue {
            1 => format!("écriture refusée en {o:?} (rien changé)"),
            2 => format!("écriture échouée en {o:?} (zone remise comme avant)"),
            _ => format!("écriture incertaine en {o:?} (retour arrière non vérifié)"),
        })
    }
    fn session(&self) -> u64 {
        unsafe { (self.session)() }
    }
    /// 0 inconnu, 1 monde modifiable (solo / hôte), 2 monde d'un autre (invité, serveur dédié)
    fn genre(&self) -> u32 {
        self.genre.map_or(0, |g| unsafe { g() })
    }
    /// Pose un objet ; renvoie sa poignée (valable pour cette session du monde).
    fn poser(&self, ob: &Objet) -> Result<u32, String> {
        let f = self.poser.ok_or("pose d'objets absente du moteur natif")?;
        // 26/11 : plus de pré-contrôle « dispo » ici : il échouait dès qu'un AUTRE de nos fils posait (verrou pris
        // un instant) -> poses forcées une à la fois (~0,5 s chacune). Le natif attend lui-même le verrou (250 ms)
        // et prend une file de commandes VIDE ; « indisponible » = code 1 -> réessai plus tard (ATTENTE).
        let (mut poignee, mut issue) = (0u32, 1u32);
        let ok = unsafe {
            f(ob.modele.as_ptr(), ob.position.as_ptr(), ob.rotation.as_ptr(), ob.item, 0, &mut poignee, &mut issue)
        };
        if ok && poignee != 0 {
            return Ok(poignee);
        }
        Err(match issue {
            1 => format!("{ATTENTE}objet {} refusé (rien posé)", ob.item),
            4 => format!("objet {} posé mais non retrouvé (vérifier en jeu)", ob.item),
            5 => "monde changé pendant la pose".to_string(),
            _ => format!("pose de l'objet {} incertaine (code {issue})", ob.item),
        })
    }
    /// 29/11 : plusieurs objets en UNE commande groupée (moteur : KfcRuntimeWorldEntitySpawnBatch, même
    /// vérification que pour un objet, puis attente commune). Sans ce moteur : un par un. Mêmes messages que poser.
    fn poser_paquet(&self, obs: &[&Objet]) -> Vec<Result<u32, String>> {
        let Some(f) = self.poser_lot else { return obs.iter().map(|ob| self.poser(ob)).collect() };
        let mut out = Vec::with_capacity(obs.len());
        for part in obs.chunks(PAQUET_MAX) {
            let n = part.len();
            let modeles: Vec<u64> = part.iter().flat_map(|o| o.modele).collect();
            let positions: Vec<f64> = part.iter().flat_map(|o| o.position).collect();
            let rotations: Vec<f64> = part.iter().flat_map(|o| o.rotation).collect();
            let items: Vec<u32> = part.iter().map(|o| o.item).collect();
            let (mut poignees, mut issues) = (vec![0u32; n], vec![1u32; n]);
            unsafe {
                f(n as u32, modeles.as_ptr(), positions.as_ptr(), rotations.as_ptr(), items.as_ptr(), 0,
                  poignees.as_mut_ptr(), issues.as_mut_ptr());
            }
            self.garder_mesure();
            for (k, ob) in part.iter().enumerate() {
                out.push(match (issues[k], poignees[k]) {
                    (0, h) if h != 0 => Ok(h),
                    (1, _) => Err(format!("{ATTENTE}objet {} refusé (rien posé)", ob.item)),
                    (4, _) => Err(format!("objet {} posé mais non retrouvé (vérifier en jeu) [{}]", ob.item,
                                          self.raison_ecriture())),
                    (5, _) => Err("monde changé pendant la pose".to_string()),
                    // 29/11 diagnostic : la raison détaillée du moteur (« batch-diag … ») va dans le journal
                    (c, _) => Err(format!("pose de l'objet {} incertaine (code {c}, paquet de {n}, n° {k}) [{}]", ob.item,
                                          self.raison_ecriture())),
                });
            }
        }
        out
    }
    fn retirer(&self, poignee: u32) -> Result<(), String> {
        let f = self.retirer.ok_or("retrait d'objets absent du moteur natif")?;
        // 26/11 : retraits en parallèle -> jamais deux fils sur le même objet (2 ordres de destruction du même id) :
        // le 2e attend que le 1er ait fini, puis échoue (l'appelant cherche à nouveau).
        let _prise = match Prise::prendre(poignee) {
            Some(p) => p,
            None => return Err(format!("objet {poignee} déjà en cours de retrait par un autre fil")),
        };
        let mut issue = 1u32;
        if unsafe { f(poignee, &mut issue) } {
            Ok(())
        } else {
            // 29/11 : code 1 = jeu occupé (aucune file libre) -> réessai plus tard, comme une pose
            let attente = if issue == 1 { ATTENTE } else { "" };
            Err(format!("{attente}objet {poignee} non retiré (code {issue})"))
        }
    }
    /// 30/11 : plusieurs retraits en UNE commande groupée (moteur : KfcRuntimeWorldEntityDestroyHandleBatch).
    /// Cible = poignée, ou (type, position) cherché d'abord. Sans ce moteur : un par un. Mêmes messages que retirer /
    /// retirer_a : ABSENT = introuvable, ATTENTE = à réessayer au lot suivant.
    fn retirer_paquet(&self, cibles: &[(u32, Option<(u32, [f64; 3])>)]) -> Vec<Result<(), String>> {
        let Some(f) = self.retirer_lot else {
            return cibles
                .iter()
                .map(|&(h, info)| match info {
                    Some((item, pos)) => self.retirer_a(item, pos),
                    None => self.retirer(h),
                })
                .collect();
        };
        // poignées : recherches par position en parallèle (une requête au moteur chacune)
        let poignees: Vec<Result<u32, String>> = std::thread::scope(|s| {
            let fils: Vec<_> = cibles
                .iter()
                .map(|&(h, info)| {
                    s.spawn(move || match info {
                        Some((item, pos)) => self.trouver(item, pos),
                        None => Ok(h),
                    })
                })
                .collect();
            fils.into_iter().map(|t| t.join().unwrap_or_else(|_| Err("erreur interne".into()))).collect()
        });
        let mut out: Vec<Result<(), String>> = Vec::with_capacity(cibles.len());
        let mut envoi: Vec<(usize, u32)> = Vec::new(); // (rang, poignée)
        let mut prises: Vec<Prise> = Vec::new();
        for (k, p) in poignees.into_iter().enumerate() {
            out.push(Ok(()));
            match p {
                Err(e) => out[k] = Err(e),
                // le même objet visé deux fois (deux objets identiques au même endroit) : le 2e au lot suivant
                Ok(h) if envoi.iter().any(|x| x.1 == h) => out[k] = Err(format!("{ATTENTE}objet {h} déjà dans ce paquet")),
                Ok(h) => match Prise::prendre(h) {
                    Some(pr) => {
                        prises.push(pr);
                        envoi.push((k, h));
                    }
                    None => out[k] = Err(format!("{ATTENTE}objet {h} déjà en cours de retrait par un autre fil")),
                },
            }
        }
        for part in envoi.chunks(PAQUET_MAX) {
            let hs: Vec<u32> = part.iter().map(|x| x.1).collect();
            let mut issues = vec![1u32; hs.len()];
            unsafe { f(hs.len() as u32, hs.as_ptr(), issues.as_mut_ptr()) };
            self.garder_mesure();
            for (&(k, h), &c) in part.iter().zip(&issues) {
                let par_position = cibles[k].1.is_some();
                out[k] = match c {
                    0 => Ok(()),
                    1 => Err(format!("{ATTENTE}objet {h} non retiré (code 1)")),
                    // déjà parti : retrouvé par position -> on cherchera à nouveau ; par poignée -> absent
                    2 if par_position => Err(format!("{ATTENTE}objet {h} parti entre-temps")),
                    2 => Err(format!("{ABSENT}objet {h} déjà retiré")),
                    5 => Err("monde changé pendant le retrait".to_string()),
                    c => Err(format!("retrait de l'objet {h} incertain (code {c}, paquet de {}) [{}]", hs.len(),
                                     self.raison_ecriture())),
                };
            }
        }
        drop(prises);
        out
    }
    /// Retire l'objet de ce type posé à cette position (22/11) : cherché dans une petite boîte autour, le plus
    /// proche à 10 cm près. Les poignées changent quand le jeu redémarre ; type + position, non.
    /// Introuvable -> Err("ABSENT:…") (déjà retiré à la main, ou jamais posé).
    /// Poignée de l'objet de ce type à cette position (à 10 cm près), sinon Err(« ABSENT:… »).
    fn trouver(&self, item: u32, pos: [f64; 3]) -> Result<u32, String> {
        self.trouver_fiche(item, pos).map(|fi| fi.poignee)
    }
    /// fiche complète (modèle, rotation) de l'objet de ce type à cette position (à 10 cm près)
    fn trouver_fiche(&self, item: u32, pos: [f64; 3]) -> Result<Fiche, String> {
        let f = self.chercher.ok_or("recherche d'objets absente du moteur natif")?;
        let b = [pos[0] - 0.25, pos[1] - 0.25, pos[2] - 0.25, pos[0] + 0.25, pos[1] + 0.25, pos[2] + 0.25];
        let mut fiches = vec![Fiche::default(); 64];
        let mut n = usize::MAX;
        for _ in 0..20 {
            n = unsafe { f(b.as_ptr(), 0.0, fiches.as_mut_ptr(), fiches.len()) };
            if n < usize::MAX - 1 {
                break;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        if n >= usize::MAX - 1 {
            return Err(format!("recherche de l'objet {item} refusée par le jeu"));
        }
        let ecart = |fi: &Fiche| {
            (0..3).map(|a| (fi.position[a] as f64 / 4294967296.0 - pos[a]).powi(2)).sum::<f64>().sqrt()
        };
        fiches[..n.min(fiches.len())]
            .iter()
            .filter(|fi| fi.item == item && fi.poignee != 0)
            .map(|fi| (ecart(fi), *fi))
            .filter(|(e, _)| *e <= 0.1)
            .min_by(|a, b| a.0.total_cmp(&b.0))
            .map(|x| x.1)
            .ok_or_else(|| format!("{ABSENT}objet {item} introuvable à {pos:?}"))
    }
    /// 25/11 : objets posés dans la boîte [lo, hi] (m) : (objet, drapeaux 1 = inventaire, 2 = taille changée)
    fn objets_dans(&self, lo: [f64; 3], hi: [f64; 3]) -> Result<Vec<(Objet, u32)>, String> {
        let f = self.chercher.ok_or("recherche d'objets absente du moteur natif")?;
        let b = [lo[0], lo[1], lo[2], hi[0], hi[1], hi[2]];
        let mut fiches = vec![Fiche::default(); 1024];
        let mut n;
        loop {
            n = unsafe { f(b.as_ptr(), 0.0, fiches.as_mut_ptr(), fiches.len()) };
            if n >= usize::MAX - 1 {
                return Err(format!("{ATTENTE}recherche d'objets refusée par le jeu (occupé)"));
            }
            if n <= fiches.len() {
                break;
            }
            if n > 200_000 {
                return Err(format!("trop d'objets dans la zone ({n})"));
            }
            fiches = vec![Fiche::default(); n + 64];
        }
        let mut out = Vec::new();
        for fi in &fiches[..n] {
            if fi.poignee == 0 || fi.item == 0 {
                continue;
            }
            let pos = fi.position.map(|c| c as f64 / 4294967296.0);
            if (0..3).any(|a| pos[a] < lo[a] - 1e-6 || pos[a] > hi[a] + 1e-6) {
                continue;
            }
            let mut modele = fi.modele;
            if modele == [0, 0] {
                let mut g = [0u8; 16];
                if let Some(f) = self.modele
                    && unsafe { f(fi.poignee, g.as_mut_ptr()) }
                {
                    modele = [u64::from_le_bytes(g[..8].try_into().unwrap()), u64::from_le_bytes(g[8..].try_into().unwrap())];
                }
            }
            if modele == [0, 0] {
                continue; // modèle illisible : ni affichable ni recollable
            }
            let rotation = if fi.orientation == [0.0; 4] { [0.0, 0.0, 0.0, 1.0] } else { fi.orientation.map(f64::from) };
            let mut drap = 0;
            if self.lire_comp::<96>(fi.poignee, INVENTAIRE).is_some() {
                drap |= 1;
            }
            if fi.echelle != [0.0; 3] && fi.echelle.iter().any(|e| (e - 1.0).abs() > 0.01) {
                drap |= 2;
            }
            out.push((Objet { modele, position: pos, rotation, item: fi.item }, drap));
        }
        Ok(out)
    }
    fn lire_comp<const N: usize>(&self, h: u32, nom: &std::ffi::CStr) -> Option<[u8; N]> {
        let f = self.ecs_lire?;
        let mut b = [0u8; N];
        unsafe { f(h, nom.as_ptr(), b.as_mut_ptr().cast(), N) }.then_some(b)
    }
    /// écriture comparée d'un composant d'inventaire (tout le composant) : 0 refusé, 1 écrit, 2 changé, 3 incertain
    fn cas_inv(&self, h: u32, nom: &std::ffi::CStr, avant: &[u8], apres: &[u8]) -> u32 {
        let Some(f) = self.ecs_inv else { return 0 };
        let masque = vec![1u8; avant.len()];
        unsafe { f(h, nom.as_ptr(), avant.as_ptr().cast(), masque.as_ptr().cast(), apres.as_ptr().cast(), avant.len()) }
    }
    /// 26/11 : coffres EN DIRECT dans les boîtes (types acceptés seulement) -> [(poignée, type, position m)], triés
    fn coffres_dans(&self, res: &Ressources) -> Result<Vec<(u32, u32, [f64; 3])>, String> {
        let f = self.chercher.ok_or("recherche d'objets absente du moteur natif")?;
        let mut out: Vec<(u32, u32, [f64; 3])> = Vec::new();
        for b in &res.boites {
            let mut n = usize::MAX;
            for _ in 0..20 {
                n = unsafe { f(b.as_ptr(), 0.0, std::ptr::null_mut(), 0) };
                if n < usize::MAX - 1 {
                    break;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
            if n >= usize::MAX - 1 || n > 1_000_000 {
                return Err(format!("{ATTENTE}recherche des coffres refusée par le jeu"));
            }
            let mut fiches = vec![Fiche::default(); n + 64];
            let m = unsafe { f(b.as_ptr(), 0.0, fiches.as_mut_ptr(), fiches.len()) };
            if m >= usize::MAX - 1 {
                return Err(format!("{ATTENTE}recherche des coffres refusée par le jeu"));
            }
            for fi in &fiches[..m.min(fiches.len())] {
                if fi.poignee != 0
                    && (res.coffres.is_empty() || res.coffres.contains(&fi.item))
                    && !out.iter().any(|x| x.0 == fi.poignee)
                {
                    out.push((fi.poignee, fi.item, fi.position.map(|c| c as f64 / 4294967296.0)));
                }
            }
        }
        out.sort_by(|a, b| a.2.partial_cmp(&b.2).unwrap_or(std::cmp::Ordering::Equal));
        Ok(out)
    }
    /// 30/11 RELEVÉ DES STOCKS (FFSTK1, lecture seule) : objets posés dans les boîtes (m) qui ont un inventaire
    /// lisible -> ([(itemId, modèle, position m, cases non vides (itemId, quantité))], nombre d'illisibles).
    /// Jeu occupé (recherche refusée 5 fois de suite, ~0,1 s) ou `limite` dépassée -> Err courte, sans attendre.
    fn stocks_dans(&self, boites: &[[f64; 6]], types: &[u32], limite: Instant) -> Result<(Vec<Stock>, usize), String> {
        let f = self.chercher.ok_or("recherche d'objets absente du moteur natif")?;
        let mut vus: Vec<u32> = Vec::new();
        let mut out = Vec::new();
        let mut illisibles = 0;
        for b in boites {
            let mut fiches = vec![Fiche::default(); 1024];
            let mut n = usize::MAX;
            for _ in 0..5 {
                n = unsafe { f(b.as_ptr(), 0.0, fiches.as_mut_ptr(), fiches.len()) };
                if n >= usize::MAX - 1 {
                    if Instant::now() >= limite {
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(20));
                    continue;
                }
                if n <= fiches.len() {
                    break;
                }
                if n > 1_000_000 {
                    return Err(format!("trop d'objets dans la zone ({n})"));
                }
                fiches = vec![Fiche::default(); n + 64]; // plus d'objets que prévu : on relit avec la bonne place
            }
            if n >= usize::MAX - 1 {
                return Err("jeu occupé (recherche des objets refusée)".into());
            }
            if n > fiches.len() {
                return Err("objets de la zone en train de changer".into());
            }
            for fi in &fiches[..n] {
                if fi.poignee == 0 || fi.item == 0 || vus.contains(&fi.poignee) || (!types.is_empty() && !types.contains(&fi.item)) {
                    continue;
                }
                let pos = fi.position.map(|c| c as f64 / 4294967296.0);
                if (0..3).any(|a| pos[a] < b[a] - 1e-6 || pos[a] > b[a + 3] + 1e-6) {
                    continue;
                }
                vus.push(fi.poignee);
                if Instant::now() >= limite {
                    return Err(format!("relevé trop long (plus de {} ms)", BUDGET_STOCK.as_millis()));
                }
                // objet sans inventaire (mur, meuble…) : ni réglage ni cases -> pas un stock
                let rangees = if self.lire_comp::<84>(fi.poignee, INV_SETUP).is_some() {
                    match self.rangees(fi.poignee) {
                        Ok(r) => r,
                        Err(_) => {
                            illisibles += 1; // coffre tout neuf pas encore prêt, rangée illisible…
                            continue;
                        }
                    }
                } else if let Some(inv) = self.lire_comp::<96>(fi.poignee, INVENTAIRE) {
                    vec![(fi.poignee, inv)]
                } else {
                    continue;
                };
                let mut cases = Vec::new();
                for (_, inv) in &rangees {
                    for c in 0..8 {
                        let id = u32_de(inv, 12 * c);
                        if id != 0 {
                            cases.push((id, u32_de(inv, 12 * c + 4)));
                        }
                    }
                }
                let mut modele = fi.modele;
                if modele == [0, 0] {
                    let mut g = [0u8; 16];
                    if let Some(fm) = self.modele
                        && unsafe { fm(fi.poignee, g.as_mut_ptr()) }
                    {
                        modele = [u64::from_le_bytes(g[..8].try_into().unwrap()), u64::from_le_bytes(g[8..].try_into().unwrap())];
                    }
                }
                out.push(Stock { item: fi.item, modele, position: pos, cases });
            }
        }
        out.sort_by(|a, b| a.position.partial_cmp(&b.position).unwrap_or(std::cmp::Ordering::Equal));
        Ok((out, illisibles))
    }
    /// 26/11 : écritures comparées d'inventaires (rangée, avant, après) : tout ou rien. Jeu occupé / contenu changé
    /// entre-temps -> Err(ATTENTE…) après avoir tout défait (on recommencera la commande).
    fn appliquer_inv(&self, modifs: &[(u32, [u8; 96], [u8; 96])], quoi: &str) -> Result<(), String> {
        if self.ecs_inv.is_none() {
            return Err("écriture d'inventaire absente du moteur natif (mettre à jour Flameforger)".into());
        }
        for (i, (h, avant, apres)) in modifs.iter().enumerate() {
            let c = self.cas_inv(*h, INVENTAIRE, avant, apres);
            if c == 1 {
                continue;
            }
            let raison = self.raison_ecriture();
            let defait = modifs[..i].iter().rev().all(|(h, avant, apres)| self.cas_inv(*h, INVENTAIRE, apres, avant) == 1);
            if !defait {
                return Err(format!("{quoi} INTERROMPU et non défait : vérifier les coffres en jeu"));
            }
            if c == 2 || raison.contains("busy") {
                return Err(format!("{ATTENTE}{quoi} : jeu occupé ou coffre changé pendant l'écriture ({raison})"));
            }
            return Err(format!("{quoi} refusé par le jeu (code {c}, {raison}) ; rien changé"));
        }
        Ok(())
    }
    /// 26/11 : prend les ressources du plan dans les coffres (en direct). Il en manque -> Err sans rien toucher.
    /// Renvoie ce qui a été pris, case par case (pour F9).
    fn retirer_ressources(&self, res: &Ressources) -> Result<Vec<Rendu>, String> {
        let coffres = self.coffres_dans(res)?;
        let mut reste: Vec<u32> = res.besoins.iter().map(|b| b.qte).collect();
        let mut modifs: Vec<(u32, [u8; 96], [u8; 96])> = Vec::new();
        let mut rendus = Vec::new();
        for &(h, item, pos) in &coffres {
            if reste.iter().all(|&r| r == 0) {
                break;
            }
            let Ok(rangees) = self.rangees(h) else { continue }; // inventaire pas lisible : coffre ignoré
            for (ri, (hr, inv)) in rangees.iter().enumerate() {
                let mut neuf = *inv;
                for c in 0..8 {
                    let (id, pide) = (u32_de(&neuf, 12 * c), u32_de(&neuf, 12 * c + 8));
                    if id == 0 || pide != 0 {
                        continue; // case vide, ou objet unique (arme, armure…) : jamais touché
                    }
                    for (bi, be) in res.besoins.iter().enumerate() {
                        let n = u32_de(&neuf, 12 * c + 4);
                        if n == 0 || reste[bi] == 0 || !be.ids.contains(&id) {
                            continue;
                        }
                        let k = n.min(reste[bi]);
                        reste[bi] -= k;
                        if k == n {
                            neuf[12 * c..12 * c + 12].fill(0);
                        } else {
                            neuf[12 * c + 4..12 * c + 8].copy_from_slice(&(n - k).to_le_bytes());
                        }
                        rendus.push(Rendu { coffre: item, pos, rangee: ri as u32, case: c as u32, item: id, qte: k });
                    }
                }
                if neuf != *inv {
                    modifs.push((*hr, *inv, neuf));
                }
            }
        }
        let manque: Vec<String> = res.besoins.iter().zip(&reste).filter(|(_, r)| **r > 0)
            .map(|(b, r)| format!("{r} {}", b.nom)).collect();
        if !manque.is_empty() {
            return Err(format!("ressources manquantes dans les coffres ({} coffre(s) vus) : {} ; rien collé, rien \
                retiré", coffres.len(), manque.join(", ")));
        }
        self.appliquer_inv(&modifs, "retrait des ressources")?;
        Ok(rendus)
    }
    /// 26/11 : remet dans les coffres ce qui avait été pris (F9). Coffre retrouvé par type + position ; même case si
    /// possible (même objet ou vide), sinon une case vide du coffre. -> (quantité rendue, quantité totale, erreurs).
    /// Err(ATTENTE) = rien changé, à recommencer.
    fn rendre_ressources(&self, rendus: &[Rendu]) -> Result<(u32, u32, Vec<String>), String> {
        let total: u32 = rendus.iter().map(|r| r.qte).sum();
        let mut erreurs = Vec::new();
        let mut rendu = 0;
        // (poignée de la rangée, avant, après) de tous les coffres, écrits ensemble à la fin
        let mut lignes: Vec<(u32, [u8; 96], [u8; 96])> = Vec::new();
        let mut faits = vec![false; rendus.len()];
        for i in 0..rendus.len() {
            if faits[i] {
                continue;
            }
            let r0 = rendus[i];
            let groupe: Vec<usize> = (i..rendus.len()).filter(|&j| rendus[j].coffre == r0.coffre && rendus[j].pos == r0.pos).collect();
            groupe.iter().for_each(|&j| faits[j] = true);
            let perdu = |erreurs: &mut Vec<String>, e: String| erreurs.push(e);
            let fi = match self.trouver_fiche(r0.coffre, r0.pos) {
                Ok(fi) => fi,
                Err(e) => {
                    perdu(&mut erreurs, format!("coffre introuvable : {}", e.trim_start_matches(ABSENT)));
                    continue;
                }
            };
            let rangees = match self.rangees(fi.poignee) {
                Ok(r) => r,
                Err(e) => {
                    perdu(&mut erreurs, format!("coffre {} illisible ({e})", r0.coffre));
                    continue;
                }
            };
            let mut neuves: Vec<[u8; 96]> = rangees.iter().map(|x| x.1).collect();
            for &j in &groupe {
                let r = rendus[j];
                let ri = r.rangee as usize;
                let c = r.case as usize;
                let place = |inv: &[u8; 96], c: usize| u32_de(inv, 12 * c) == r.item && u32_de(inv, 12 * c + 8) == 0
                    || inv[12 * c..12 * c + 12].iter().all(|&b| b == 0);
                let cible = if ri < neuves.len() && c < 8 && place(&neuves[ri], c) {
                    Some((ri, c))
                } else {
                    (0..neuves.len()).flat_map(|a| (0..8).map(move |b| (a, b)))
                        .find(|&(a, b)| neuves[a][12 * b..12 * b + 12].iter().all(|&x| x == 0))
                };
                let Some((a, b)) = cible else {
                    perdu(&mut erreurs, format!("plus de place dans le coffre {} pour {} objet(s) {}", r.coffre, r.qte, r.item));
                    continue;
                };
                let n = if u32_de(&neuves[a], 12 * b) == r.item { u32_de(&neuves[a], 12 * b + 4) } else { 0 };
                neuves[a][12 * b..12 * b + 4].copy_from_slice(&r.item.to_le_bytes());
                neuves[a][12 * b + 4..12 * b + 8].copy_from_slice(&(n + r.qte).to_le_bytes());
                neuves[a][12 * b + 8..12 * b + 12].fill(0);
                rendu += r.qte;
            }
            for ((h, avant), apres) in rangees.iter().zip(neuves) {
                if apres != *avant {
                    lignes.push((*h, *avant, apres));
                }
            }
        }
        self.appliquer_inv(&lignes, "remise des ressources")?;
        Ok((rendu, total, erreurs))
    }
    /// 25/11 « Regrouper les coffres » : passe des piles d'un coffre à un autre, EN DIRECT, TOUT OU RIEN.
    /// Tous les coffres sont retrouvés (type + position) et lus AVANT toute écriture ; tout est calculé en mémoire
    /// (on prend dans les piles du coffre source, jamais un objet unique ; on complète d'abord les piles du même
    /// objet du coffre cible jusqu'à `pile`, puis ses cases vides) ; il manque un objet ou la place -> Err, rien
    /// changé ; écritures comparées (appliquer_inv : contenu changé / jeu occupé -> tout défait, ATTENTE).
    /// -> (nombre d'objets passés, nombre de coffres touchés)
    fn transferer(&self, ts: &[Transfert]) -> Result<(u32, usize), String> {
        type Cle = (u32, [u64; 3]);
        let cle = |t: u32, p: [f64; 3]| -> Cle { (t, p.map(f64::to_bits)) };
        let mut coffres: Vec<(Cle, Vec<(u32, [u8; 96])>)> = Vec::new();
        for t in ts {
            if t.qte == 0 || t.pile == 0 || t.item == 0 || cle(t.de, t.pos_de) == cle(t.vers, t.pos_vers) {
                return Err(format!("regroupement incohérent (objet {}) ; rien changé", t.item));
            }
            for (ty, pos) in [(t.de, t.pos_de), (t.vers, t.pos_vers)] {
                if coffres.iter().any(|c| c.0 == cle(ty, pos)) {
                    continue;
                }
                let fi = self.trouver_fiche(ty, pos).map_err(|e| {
                    if e.starts_with(ABSENT) {
                        format!("coffre introuvable à {:.1} {:.1} {:.1} (déplacé, retiré, ou trop loin de toi) ; \
                                 rien changé", pos[0], pos[1], pos[2])
                    } else {
                        format!("{ATTENTE}{e}")
                    }
                })?;
                let rangees = self.rangees(fi.poignee).map_err(|e| format!("{ATTENTE}coffre {ty} illisible ({e})"))?;
                coffres.push((cle(ty, pos), rangees));
            }
        }
        let mut neuves: Vec<Vec<[u8; 96]>> = coffres.iter().map(|c| c.1.iter().map(|x| x.1).collect()).collect();
        let mut total = 0u32;
        for t in ts {
            let s = coffres.iter().position(|c| c.0 == cle(t.de, t.pos_de)).unwrap();
            let c = coffres.iter().position(|c| c.0 == cle(t.vers, t.pos_vers)).unwrap();
            // 1) prendre dans le coffre source (piles seulement)
            let mut reste = t.qte;
            for row in neuves[s].iter_mut() {
                for k in 0..8 {
                    if reste == 0 {
                        break;
                    }
                    let (id, n, pide) = (u32_de(row, 12 * k), u32_de(row, 12 * k + 4), u32_de(row, 12 * k + 8));
                    if id != t.item || pide != 0 || n == 0 {
                        continue;
                    }
                    let pris = n.min(reste);
                    reste -= pris;
                    if pris == n {
                        row[12 * k..12 * k + 12].fill(0);
                    } else {
                        row[12 * k + 4..12 * k + 8].copy_from_slice(&(n - pris).to_le_bytes());
                    }
                }
            }
            if reste > 0 {
                return Err(format!("le coffre d'où prendre n'a plus que {} objet(s) {} sur {} (sauvegarde en retard ou \
                    coffre vidé entre-temps) ; rien changé", t.qte - reste, t.item, t.qte));
            }
            // 2) déposer dans le coffre cible : piles du même objet complétées, puis cases vides
            let mut reste = t.qte;
            for row in neuves[c].iter_mut() {
                for k in 0..8 {
                    let (id, n, pide) = (u32_de(row, 12 * k), u32_de(row, 12 * k + 4), u32_de(row, 12 * k + 8));
                    if reste > 0 && id == t.item && pide == 0 && n < t.pile {
                        let mis = (t.pile - n).min(reste);
                        reste -= mis;
                        row[12 * k + 4..12 * k + 8].copy_from_slice(&(n + mis).to_le_bytes());
                    }
                }
            }
            for row in neuves[c].iter_mut() {
                for k in 0..8 {
                    if reste > 0 && row[12 * k..12 * k + 12].iter().all(|&x| x == 0) {
                        let mis = t.pile.min(reste);
                        reste -= mis;
                        row[12 * k..12 * k + 4].copy_from_slice(&t.item.to_le_bytes());
                        row[12 * k + 4..12 * k + 8].copy_from_slice(&mis.to_le_bytes());
                    }
                }
            }
            if reste > 0 {
                return Err(format!("plus assez de place dans le coffre où regrouper pour {reste} objet(s) {} ; rien \
                    changé", t.item));
            }
            total += t.qte;
        }
        let mut lignes: Vec<(u32, [u8; 96], [u8; 96])> = Vec::new();
        let mut touches = 0;
        for ((_, rangees), apres) in coffres.iter().zip(&neuves) {
            let avant_n = lignes.len();
            for ((h, avant), ap) in rangees.iter().zip(apres) {
                if ap != avant {
                    lignes.push((*h, *avant, *ap));
                }
            }
            touches += usize::from(lignes.len() > avant_n);
        }
        self.appliquer_inv(&lignes, "regroupement des coffres")?;
        Ok((total, touches))
    }
    /// 23/11 : déplacement VISIBLE EN DIRECT d'un coffre = remplacement (coffre neuf + contenu passé + ancien retiré).
    /// Un objet sans inventaire (ou un moteur sans l'écriture d'inventaire) : déplacement des données (deplacer).
    /// Plusieurs passages : Err(« ATTENTE:… ») = rappeler avec le même `etat`. Ok(ancienne rotation) = fini.
    /// 24/11 (relevés en jeu) : les cases sont en RANGÉES de 8 = entités listées dans InventorySetup.linksEntities
    /// (coffre chargé de la sauvegarde : la 1re rangée est le coffre lui-même ; coffre neuf : 3 entités à part).
    /// Le contenu passe rangée par rangée (Inventory de la rangée i de l'ancien <-> rangée i du neuf).
    fn deplacer_ou_remplacer(&self, dp: &Deplacement, etat: &mut Option<Remplacement>) -> Result<[f64; 4], String> {
        let Some(mut r) = *etat else {
            let fi = self.trouver_fiche(dp.item, dp.de)?;
            let coffre = self.ecs_inv.is_some() && self.resoudre.is_some()
                && (self.lire_comp::<84>(fi.poignee, INV_SETUP).is_some() || self.lire_comp::<96>(fi.poignee, INVENTAIRE).is_some());
            if !coffre {
                return self.deplacer(dp);
            }
            let rangees = self.rangees(fi.poignee).map_err(|e| format!("{ATTENTE}coffre {} : {e}", dp.item))?;
            if rangees.iter().any(|(_, inv)| objet_unique(inv)) {
                return Err(format!("coffre {} : objet unique (arme, armure…) dedans, pas encore géré (rien changé)", dp.item));
            }
            let ancienne = if fi.orientation == [0.0; 4] { [0.0, 0.0, 0.0, 1.0] } else { fi.orientation.map(f64::from) };
            let rotation = if dp.rotation == [0.0; 4] { ancienne } else { dp.rotation };
            // 24/11 : la recherche laisse le modèle à zéro (lu seulement avec le catalogue exact) -> lu sur l'objet
            let mut modele = fi.modele;
            if modele == [0, 0] {
                let mut g = [0u8; 16];
                if let Some(f) = self.modele
                    && unsafe { f(fi.poignee, g.as_mut_ptr()) }
                {
                    modele = [u64::from_le_bytes(g[..8].try_into().unwrap()), u64::from_le_bytes(g[8..].try_into().unwrap())];
                }
            }
            if modele == [0, 0] {
                return Err(format!("{ATTENTE}coffre {} : modèle illisible", dp.item));
            }
            let neuf = self.poser(&Objet { modele, position: dp.vers, rotation, item: dp.item })
                .map_err(|e| format!("{e} [modèle {:016x}{:016x}]", modele[0], modele[1]))?;
            *etat = Some(Remplacement { ancien: fi.poignee, neuf, rotation_ancienne: ancienne, contenu_passe: false,
                                        depuis: Instant::now() });
            return Err(format!("{ATTENTE}coffre neuf posé (poignée {neuf}), attente de son inventaire"));
        };
        if !r.contenu_passe {
            // la poignée rendue par la pose ne lit peut-être pas l'objet : on le retrouve par sa position
            if self.lire_comp::<84>(r.neuf, INV_SETUP).is_none()
                && let Ok(fi) = self.trouver_fiche(dp.item, dp.vers)
                && fi.poignee != r.ancien
            {
                r.neuf = fi.poignee;
                *etat = Some(r);
            }
            let abandon = |etat: &mut Option<Remplacement>, msg: String| -> Result<[f64; 4], String> {
                let retrait = match self.retirer(r.neuf) { Ok(()) => "coffre neuf retiré".to_string(), Err(e) => e };
                *etat = None;
                Err(format!("coffre {} : {msg} ; rien passé, {retrait}", dp.item))
            };
            let (neuves, anciennes) = match (self.rangees(r.neuf), self.rangees(r.ancien)) {
                (Ok(n), Ok(a)) => (n, a),
                (n, a) => {
                    if r.depuis.elapsed() < ATTENTE_COFFRE {
                        return Err(format!("{ATTENTE}coffre {} : inventaire du coffre neuf pas encore prêt", dp.item));
                    }
                    let e = n.err().or(a.err()).unwrap_or_default();
                    return abandon(etat, format!("inventaire jamais prêt (RELEVÉ {e})"));
                }
            };
            if neuves.len() != anciennes.len() {
                return abandon(etat, format!("{} rangée(s) dans le neuf, {} dans l'ancien", neuves.len(), anciennes.len()));
            }
            if neuves.iter().any(|(h, inv)| !inventaire_vide(inv) || anciennes.iter().any(|a| a.0 == *h)) {
                let vu: Vec<String> = neuves.iter().map(|(h, inv)| format!("{h} {}", piles(inv))).collect();
                return abandon(etat, format!("coffre neuf pas vide (ou rangée partagée) (RELEVÉ {})", vu.join(" ; ")));
            }
            if anciennes.iter().any(|(_, inv)| objet_unique(inv)) {
                return abandon(etat, "objet unique ajouté entre-temps".into());
            }
            // écritures comparées, rangée par rangée ; au moindre échec, tout ce qui est fait est défait
            let mut faites: Vec<(u32, [u8; 96], [u8; 96])> = Vec::new();
            let mut echec: Option<(u32, String)> = None;
            for ((hn, i_n), (ha, i_o)) in neuves.iter().zip(&anciennes) {
                if inventaire_vide(i_o) {
                    continue;
                }
                for (h, avant, apres) in [(*hn, *i_n, *i_o), (*ha, *i_o, *i_n)] {
                    let c = self.cas_inv(h, INVENTAIRE, &avant, &apres);
                    if c != 1 {
                        echec = Some((c, self.raison_ecriture()));
                        break;
                    }
                    faites.push((h, avant, apres));
                }
                if echec.is_some() {
                    break;
                }
            }
            if let Some((c, raison)) = echec {
                let defait = faites.iter().rev().all(|(h, avant, apres)| self.cas_inv(*h, INVENTAIRE, apres, avant) == 1);
                if !defait {
                    *etat = None;
                    return Err(format!("coffre {} : passage du contenu INTERROMPU et non défait : vérifier les deux \
                        coffres en jeu (ne pas les casser)", dp.item));
                }
                // 24/11 (F9 de demande : « ecs-scene-frame-busy ») : jeu momentanément occupé -> on réessaie
                let passager = c == 2 || raison.contains("busy");
                if passager && r.depuis.elapsed() < ATTENTE_COFFRE {
                    return Err(format!("{ATTENTE}coffre {} : jeu occupé pendant l'écriture ({raison})", dp.item));
                }
                return abandon(etat, format!("écriture refusée par le jeu (code {c}, {raison})"));
            }
            // marqueur « vide / plein » (indicatif) : échangé aussi
            if let (Some(e_o), Some(e_n)) = (self.lire_comp::<2>(r.ancien, INV_VIDE), self.lire_comp::<2>(r.neuf, INV_VIDE))
                && e_o != e_n
            {
                let _ = self.cas_inv(r.neuf, INV_VIDE, &e_n, &e_o);
                let _ = self.cas_inv(r.ancien, INV_VIDE, &e_o, &e_n);
            }
            // 24/11 : nom donné en jeu (CustomPlayerString = n° du texte, comme dans la sauvegarde) recopié
            // 27/11 (demande : « le nom du coffre n'est pas bougé avec ») : un coffre neuf n'a PAS ce composant (le jeu
            // ne l'ajoute qu'au 1er nom donné ; gabarits des coffres sans CustomPlayerString, relevé FFINFO1) et le
            // moteur natif ne sait pas ajouter un composant -> lire_comp(neuf) = None, rien n'est écrit (l'appli dit à
            // le joueur quel nom redonner). Gardé pour le jour où le neuf aurait le composant.
            if let (Some(n_o), Some(n_n)) = (self.lire_comp::<8>(r.ancien, NOM_JOUEUR), self.lire_comp::<8>(r.neuf, NOM_JOUEUR))
                && n_o != [0u8; 8]
                && n_o != n_n
            {
                let _ = self.cas_inv(r.neuf, NOM_JOUEUR, &n_n, &n_o);
            }
            r.contenu_passe = true;
            *etat = Some(r);
        }
        match self.retirer(r.ancien) {
            Ok(()) => {
                *etat = None;
                Ok(r.rotation_ancienne)
            }
            Err(e) => Err(format!("{ATTENTE}coffre {} : contenu passé dans le coffre neuf, ancien coffre (vide) \
                pas encore retiré ({e})", dp.item)),
        }
    }
    /// 24/11 : rangées d'un coffre (poignée, Inventory) dans l'ordre de InventorySetup.linksEntities ; sans lien :
    /// le coffre lui-même. Err = pas encore lisible (texte = relevé de ce qui manque).
    fn rangees(&self, coffre: u32) -> Result<Vec<(u32, [u8; 96])>, String> {
        let setup = self.lire_comp::<84>(coffre, INV_SETUP).ok_or(format!("poignée {coffre} : réglage illisible"))?;
        let reglage: String = setup.iter().map(|b| format!("{b:02x}")).collect();
        if setup[83] == 0 {
            return Err(format!("poignée {coffre} : réglage pas initialisé {reglage}"));
        }
        let liens = liens_reserves(&setup);
        if liens.is_empty() {
            let inv = self.lire_comp::<96>(coffre, INVENTAIRE).ok_or(format!("poignée {coffre} : sans rangée"))?;
            return Ok(vec![(coffre, inv)]);
        }
        let resoudre = self.resoudre.ok_or("résolution absente du moteur")?;
        let mut out = Vec::new();
        for id in liens {
            let h = unsafe { resoudre(id) };
            let inv = if h != 0 { self.lire_comp::<96>(h, INVENTAIRE) } else { None };
            out.push((h, inv.ok_or(format!("poignée {coffre} : rangée {id} (poignée {h}) illisible ; réglage {reglage}"))?));
        }
        Ok(out)
    }
    /// 22/11 : déplace un objet EXISTANT (même entité : un coffre garde son contenu) : CurrentTransform relu,
    /// position + rotation remplacées, écriture vérifiée du moteur (comme KfcRuntimeWorldEntitySetScale).
    /// Renvoie l'ancienne rotation (pour l'annulation).
    fn deplacer(&self, dp: &Deplacement) -> Result<[f64; 4], String> {
        let lire = self.ecs_lire.ok_or("lecture ECS absente du moteur natif")?;
        if self.placer_objet.is_none() && self.ecs_cas.is_none() {
            return Err("écriture ECS absente du moteur natif".into());
        }
        let h = self.trouver(dp.item, dp.de)?;
        let mut avant = [0u8; 0x38];
        if !unsafe { lire(h, TRANSFORM.as_ptr(), avant.as_mut_ptr().cast(), avant.len()) } {
            return Err(format!("{ATTENTE}objet {} : position illisible", dp.item));
        }
        let f32a = |k: usize| f32::from_le_bytes(avant[k..k + 4].try_into().unwrap()) as f64;
        let ancienne = [f32a(24), f32a(28), f32a(32), f32a(36)];
        let mut neuf = avant;
        for a in 0..3 {
            let v = (dp.vers[a] * 4294967296.0).round();
            if !v.is_finite() || v.abs() > 9.0e18 {
                return Err(format!("position invalide {:?}", dp.vers));
            }
            neuf[8 * a..8 * a + 8].copy_from_slice(&(v as i64).to_le_bytes());
        }
        let garder_rotation = dp.rotation == [0.0; 4];      // quaternion nul : rotation actuelle gardée
        if !garder_rotation {
            for a in 0..4 {
                neuf[24 + 4 * a..28 + 4 * a].copy_from_slice(&(dp.rotation[a] as f32).to_le_bytes());
            }
        }
        if let Some(placer) = self.placer_objet {
            // moteur modifié : écriture gardée d'un composant SUIVI (le jeu enregistre le changement)
            let rot = if garder_rotation { std::ptr::null() } else { dp.rotation.as_ptr() };
            return match unsafe { placer(h, dp.vers.as_ptr(), rot) } {
                1 => Ok(ancienne),
                2 => Err(format!("{ATTENTE}objet {} : bougé pendant l'écriture", dp.item)),
                3 => Err(format!("objet {} : déplacement incertain (vérifier en jeu)", dp.item)),
                _ => Err(format!("{ATTENTE}objet {} : déplacement refusé par le jeu ({})", dp.item, self.raison_ecriture())),
            };
        }
        let mut masque = [0u8; 0x38];
        masque[..if garder_rotation { 24 } else { 40 }].fill(1);
        let cas = self.ecs_cas.ok_or("écriture ECS absente du moteur natif")?;
        match unsafe { cas(h, TRANSFORM.as_ptr(), avant.as_ptr().cast(), masque.as_ptr().cast(), neuf.as_ptr().cast(),
                           neuf.len()) } {
            1 => Ok(ancienne),
            2 => Err(format!("{ATTENTE}objet {} : bougé pendant l'écriture", dp.item)),
            3 => Err(format!("objet {} : déplacement incertain (vérifier en jeu)", dp.item)),
            _ => Err(format!("{ATTENTE}objet {} : déplacement refusé par le jeu ({})", dp.item, self.raison_ecriture())),
        }
    }
    /// 30/11 : mesure du paquet qui vient de finir (gardée pour le journal du lot)
    fn garder_mesure(&self) {
        let Some(f) = self.mesure_lot else { return };
        let mut b = vec![0u8; 1024];
        unsafe { f(b.as_mut_ptr().cast(), b.len()) };
        let n = b.iter().position(|&c| c == 0).unwrap_or(0);
        if n > 0 {
            MESURES.lock().unwrap_or_else(|e| e.into_inner()).push(String::from_utf8_lossy(&b[..n]).into_owned());
        }
    }
    /// dernière raison donnée par le moteur pour une écriture ECS (moteur modifié 22/11)
    fn raison_ecriture(&self) -> String {
        let Some(f) = self.raison else { return "moteur sans diagnostic".into() };
        let mut b = vec![0u8; 1024];
        unsafe { f(b.as_mut_ptr().cast(), b.len()) };
        let n = b.iter().position(|&c| c == 0).unwrap_or(0);
        String::from_utf8_lossy(&b[..n]).into_owned()
    }
    /// 25/11 : texte d'état du moteur pour les pièces (journal)
    fn dire_pieces(&self) -> String {
        let Some(f) = self.piece_dire else { return "moteur sans pièces de toit".into() };
        let mut b = vec![0u8; 512];
        unsafe { f(self.session(), b.as_mut_ptr().cast(), b.len()) };
        let n = b.iter().position(|&c| c == 0).unwrap_or(0);
        String::from_utf8_lossy(&b[..n]).into_owned()
    }
    fn code_piece(&self, code: u32, quoi: &str) -> String {
        match code {
            2 => format!("{ATTENTE}{quoi} : jeu occupé"),
            4 => format!("{ATTENTE}{quoi} : monde pas prêt"),
            3 => format!("{quoi} : pièce invalide"),
            5 => format!("{quoi} : indisponible ({})", self.dire_pieces()),
            8 => format!("{quoi} : refusé par le jeu"),
            9 => format!("{quoi} : INCERTAIN (vérifier en jeu)"),
            _ => format!("{quoi} : erreur {code}"),
        }
    }
    /// Pièces qui touchent [lo, hi[ (voxels).
    fn pieces_dans(&self, lo: [i32; 3], hi: [i32; 3]) -> Result<Vec<BoitePiece>, String> {
        let f = self.piece_lire.ok_or("moteur sans pièces de toit (mettre à jour Flameforger)")?;
        let mut cap = 256usize;
        loop {
            let mut v = vec![BoitePiece::default(); cap];
            let mut n = 0usize;
            let code = unsafe { f(self.session(), lo.as_ptr(), hi.as_ptr(), v.as_mut_ptr(), cap, &mut n) };
            if code != 1 {
                return Err(self.code_piece(code, "lecture des pièces"));
            }
            if n <= cap {
                v.truncate(n);
                return Ok(v);
            }
            cap = n;
        }
    }
    /// Pose une pièce ; Ok(true) = posée, Ok(false) = déjà là (rien à annuler).
    fn poser_piece(&self, p: &Piece) -> Result<bool, String> {
        let f = self.piece_ajout.ok_or("moteur sans pièces de toit (mettre à jour Flameforger)")?;
        let mut id = 0u64;
        match unsafe { f(self.session(), p.pos.as_ptr(), p.raw.as_ptr(), &mut id) } {
            1 => Ok(true),
            7 => Ok(false),
            c => Err(self.code_piece(c, &format!("pièce {:08x} en {:?}", p.forme(), p.pos))),
        }
    }
    /// Retire la pièce de cette place / forme / taille ; Err(« ABSENT:… ») si elle n'y est plus.
    fn retirer_piece(&self, p: &Piece) -> Result<(), String> {
        let f = self.piece_retrait.ok_or("moteur sans pièces de toit (mettre à jour Flameforger)")?;
        let t = p.taille();
        let hi = [p.pos[0] + t[0], p.pos[1] + t[1], p.pos[2] + t[2]];
        let Some(b) = self.pieces_dans(p.pos, hi)?.into_iter().find(|b| p.meme(b)) else {
            return Err(format!("{ABSENT}pièce {:08x} introuvable en {:?}", p.forme(), p.pos));
        };
        match unsafe { f(self.session(), b.id) } {
            1 => Ok(()),
            7 => Err(format!("{ABSENT}pièce {:08x} déjà retirée", p.forme())),
            c => Err(self.code_piece(c, &format!("retrait de la pièce {:08x} en {:?}", p.forme(), p.pos))),
        }
    }
    fn retirer_a(&self, item: u32, pos: [f64; 3]) -> Result<(), String> {
        let f = self.chercher.ok_or("recherche d'objets absente du moteur natif")?;
        let mut derniere = String::new();
        for _essai in 0..3 {
            let b = [pos[0] - 0.25, pos[1] - 0.25, pos[2] - 0.25, pos[0] + 0.25, pos[1] + 0.25, pos[2] + 0.25];
            let mut fiches = vec![Fiche::default(); 64];
            let mut n = usize::MAX;
            for _ in 0..20 {
                n = unsafe { f(b.as_ptr(), 0.0, fiches.as_mut_ptr(), fiches.len()) };
                if n < usize::MAX - 1 {
                    break;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
            if n >= usize::MAX - 1 {
                return Err(format!("recherche de l'objet {item} refusée par le jeu"));
            }
            let ecart = |fi: &Fiche| {
                (0..3).map(|a| (fi.position[a] as f64 / 4294967296.0 - pos[a]).powi(2)).sum::<f64>().sqrt()
            };
            let mut trouves: Vec<(f64, u32)> = fiches[..n.min(fiches.len())]
                .iter()
                .filter(|fi| fi.item == item && fi.poignee != 0)
                .map(|fi| (ecart(fi), fi.poignee))
                .filter(|(e, _)| *e <= 0.1)
                .collect();
            if trouves.is_empty() {
                return Err(format!("{ABSENT}objet {item} introuvable à {pos:?}"));
            }
            trouves.sort_by(|a, b| a.0.total_cmp(&b.0));
            match self.retirer(trouves[0].1) {
                Ok(()) => return Ok(()),
                Err(e) if e.starts_with(ATTENTE) => return Err(e), // jeu occupé : le lot réessaiera
                Err(e) => derniere = e, // retiré entre-temps par un autre fil : on cherche à nouveau
            }
        }
        Err(derniere)
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Objet {
    modele: [u64; 2],
    position: [f64; 3],
    rotation: [f64; 4],
    item: u32,
}

/// objet existant à déplacer (FFMOV1)
#[derive(Clone, Copy, Debug, PartialEq)]
struct Deplacement {
    item: u32,
    de: [f64; 3],
    vers: [f64; 3],
    rotation: [f64; 4],
}

/// 26/11 : une ressource à prendre dans les coffres (plusieurs itemId acceptés : « au choix »)
#[derive(Clone, Debug, PartialEq)]
struct Besoin {
    qte: u32,
    nom: String,
    ids: Vec<u32>,
}

/// 26/11 : FFRES1 = où chercher (boîtes en m, types de coffres acceptés ; vide = tous) et quoi prendre
#[derive(Clone, Debug, PartialEq, Default)]
struct Ressources {
    boites: Vec<[f64; 6]>,
    coffres: Vec<u32>,
    besoins: Vec<Besoin>,
}

/// 26/11 : FFREN1 = ce qui a été pris dans UNE case (coffre retrouvé par type + position : marche après redémarrage)
#[derive(Clone, Copy, Debug, PartialEq)]
struct Rendu {
    coffre: u32,
    pos: [f64; 3],
    rangee: u32,
    case: u32,
    item: u32,
    qte: u32,
}

/// 25/11 « Regrouper les coffres » (FFTRA1) : `qte` objets `item` (piles seulement, jamais d'objet unique) passés du
/// coffre (type `de`, position `pos_de`) au coffre (type `vers`, position `pos_vers`), piles de `pile` au plus.
/// Coffres retrouvés par type + position (à 10 cm près) : un coffre bougé -> rien changé.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Transfert {
    item: u32,
    pile: u32,
    de: u32,
    pos_de: [f64; 3],
    vers: u32,
    pos_vers: [f64; 3],
    qte: u32,
}

impl Transfert {
    /// le mouvement inverse (annulation F9)
    fn inverse(&self) -> Transfert {
        Transfert { de: self.vers, pos_de: self.pos_vers, vers: self.de, pos_vers: self.pos_de, ..*self }
    }
}

fn u32_de(inv: &[u8; 96], k: usize) -> u32 {
    u32::from_le_bytes(inv[k..k + 4].try_into().unwrap())
}

/// 30/11 : un objet à inventaire relevé en direct (FFSTK1) : type, modèle, position (m), cases non vides
struct Stock {
    item: u32,
    modele: [u64; 2],
    position: [f64; 3],
    cases: Vec<(u32, u32)>,
}

/// 30/11 : commande FFSTK1 -> (boîtes en m, types acceptés)
fn lire_commande_stock(o: &[u8]) -> Result<(Vec<[f64; 6]>, Vec<u32>), String> {
    if !o.starts_with(MAGIC_STK) {
        return Err("commande de relevé illisible (en-tête)".into());
    }
    let u = |k: usize| o.get(k..k + 4).map(|x| u32::from_le_bytes(x.try_into().unwrap()));
    let mut k = 8;
    let nb = u(k).ok_or("commande de relevé tronquée")? as usize;
    k += 4;
    if nb == 0 || nb > 1024 || o.len() < k + nb * 48 + 4 {
        return Err(format!("commande de relevé : {nb} boîte(s) ou fichier tronqué"));
    }
    let mut boites = Vec::with_capacity(nb);
    for _ in 0..nb {
        let mut b = [0f64; 6];
        for (a, x) in b.iter_mut().enumerate() {
            *x = f64::from_le_bytes(o[k + 8 * a..k + 8 * a + 8].try_into().unwrap());
        }
        if b.iter().any(|x| !x.is_finite()) || (0..3).any(|a| b[a] > b[a + 3]) {
            return Err(format!("commande de relevé : boîte incohérente {b:?}"));
        }
        boites.push(b);
        k += 48;
    }
    let nt = u(k).ok_or("commande de relevé tronquée")? as usize;
    k += 4;
    if o.len() != k + 4 * nt {
        return Err("commande de relevé : liste des types tronquée".into());
    }
    Ok((boites, (0..nt).map(|i| u(k + 4 * i).unwrap()).collect()))
}

/// 30/11 : réponse FFSTKR1 (resultats\<nom>.ffs)
fn octets_stocks(liste: &[Stock]) -> Vec<u8> {
    let mut b = Vec::with_capacity(12 + liste.iter().map(|s| 48 + 8 * s.cases.len()).sum::<usize>());
    b.extend_from_slice(MAGIC_STKR);
    b.extend_from_slice(&(liste.len() as u32).to_le_bytes());
    for s in liste {
        b.extend_from_slice(&s.item.to_le_bytes());
        s.modele.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        s.position.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        b.extend_from_slice(&(s.cases.len() as u32).to_le_bytes());
        for (id, q) in &s.cases {
            b.extend_from_slice(&id.to_le_bytes());
            b.extend_from_slice(&q.to_le_bytes());
        }
    }
    b
}

struct Plan {
    o: [i32; 3],
    d: [u32; 3],
    v: Vec<u16>,
    objets: Vec<Objet>,
    deplacer: Vec<Deplacement>,
    infos: Vec<(u32, [f64; 3])>,
    retirer: Option<(u64, Vec<(u32, Info)>)>,
    /// 25/11 : pièces de toit à poser (FFPIE1) / à retirer (FFPDE1)
    pieces: Vec<Piece>,
    pieces_retirer: Vec<Piece>,
    /// 26/11 : ressources à retirer des coffres au collage (FFRES1) / à leur rendre (FFREN1, annulation)
    ressources: Option<Ressources>,
    rendre: Vec<Rendu>,
    /// 25/11 : objets passés d'un coffre à un autre (FFTRA1, « Regrouper les coffres ») ; annulation = l'inverse
    transferts: Vec<Transfert>,
}

fn lire_pieces(octets: &[u8], k: &mut usize) -> Result<Vec<Piece>, String> {
    let n = octets.get(*k + 8..*k + 12).map(|b| u32::from_le_bytes(b.try_into().unwrap())).ok_or("section tronquée")? as usize;
    *k += 12;
    if octets.len() < *k + n * TAILLE_PIE {
        return Err("section pièces de toit tronquée".into());
    }
    let mut v = Vec::with_capacity(n);
    for _ in 0..n {
        let i = |j: usize| i32::from_le_bytes(octets[*k + j..*k + j + 4].try_into().unwrap());
        v.push(Piece { pos: [i(0), i(4), i(8)], raw: octets[*k + 12..*k + 32].try_into().unwrap() });
        *k += TAILLE_PIE;
    }
    Ok(v)
}

fn ecrire_pieces(b: &mut Vec<u8>, magic: &[u8; 8], v: &[Piece]) {
    if v.is_empty() {
        return;
    }
    b.extend_from_slice(magic);
    b.extend_from_slice(&(v.len() as u32).to_le_bytes());
    for p in v {
        p.pos.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        b.extend_from_slice(&p.raw);
    }
}

fn lire_plan(octets: &[u8]) -> Result<Plan, String> {
    if octets.len() < 32 || &octets[..8] != MAGIC {
        return Err("fichier .ffp invalide (en-tête)".into());
    }
    let i = |k: usize| i32::from_le_bytes(octets[k..k + 4].try_into().unwrap());
    let u = |k: usize| u32::from_le_bytes(octets[k..k + 4].try_into().unwrap());
    let o = [i(8), i(12), i(16)];
    let d = [u(20), u(24), u(28)];
    let n = d[0] as u64 * d[1] as u64 * d[2] as u64;
    if n == 0 || n > MAX_CASES || (octets.len() as u64) < 32 + 2 * n {
        return Err(format!("taille incohérente {d:?}"));
    }
    let fin = 32 + 2 * n as usize;
    let v = octets[32..fin].chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]])).collect();
    let mut p = Plan { o, d, v, objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
    let mut k = fin;
    let lu32 = |k: usize| -> Result<u32, String> {
        octets.get(k..k + 4).map(|b| u32::from_le_bytes(b.try_into().unwrap())).ok_or("section tronquée".into())
    };
    let f64a = |k: usize| f64::from_le_bytes(octets[k..k + 8].try_into().unwrap());
    let u64a = |k: usize| u64::from_le_bytes(octets[k..k + 8].try_into().unwrap());
    while k < octets.len() {
        let tete = octets.get(k..k + 8).ok_or("section tronquée")?;
        if tete == MAGIC_OBJ {
            let n = lu32(k + 8)? as usize;
            k += 12;
            if octets.len() < k + n * TAILLE_OBJ {
                return Err("section objets tronquée".into());
            }
            for _ in 0..n {
                p.objets.push(Objet {
                    modele: [u64a(k), u64a(k + 8)],
                    position: [f64a(k + 16), f64a(k + 24), f64a(k + 32)],
                    rotation: [f64a(k + 40), f64a(k + 48), f64a(k + 56), f64a(k + 64)],
                    item: lu32(k + 72)?,
                });
                k += TAILLE_OBJ;
            }
        } else if tete == MAGIC_INFO {
            let n = lu32(k + 8)? as usize;
            k += 12;
            if octets.len() < k + n * 28 {
                return Err("section relevé tronquée".into());
            }
            for _ in 0..n {
                p.infos.push((lu32(k)?, [f64a(k + 4), f64a(k + 12), f64a(k + 20)]));
                k += 28;
            }
        } else if tete == MAGIC_MOV {
            let n = lu32(k + 8)? as usize;
            k += 12;
            if octets.len() < k + n * TAILLE_MOV {
                return Err("section objets à déplacer tronquée".into());
            }
            for _ in 0..n {
                p.deplacer.push(Deplacement {
                    item: lu32(k)?,
                    de: [f64a(k + 4), f64a(k + 12), f64a(k + 20)],
                    vers: [f64a(k + 28), f64a(k + 36), f64a(k + 44)],
                    rotation: [f64a(k + 52), f64a(k + 60), f64a(k + 68), f64a(k + 76)],
                });
                k += TAILLE_MOV;
            }
        } else if tete == MAGIC_DEL {
            let session = octets.get(k + 8..k + 16).map(|_| u64a(k + 8)).ok_or("section tronquée")?;
            let n = lu32(k + 16)? as usize;
            k += 20;
            let mut h = Vec::with_capacity(n);
            for _ in 0..n {
                h.push(lu32(k)?);
                k += 4;
            }
            p.retirer = Some((session, h.into_iter().map(|x| (x, None)).collect()));
        } else if tete == MAGIC_DEL2 {
            let session = octets.get(k + 8..k + 16).map(|_| u64a(k + 8)).ok_or("section tronquée")?;
            let n = lu32(k + 16)? as usize;
            k += 20;
            if octets.len() < k + n * 32 {
                return Err("section objets à retirer tronquée".into());
            }
            let mut h = Vec::with_capacity(n);
            for _ in 0..n {
                h.push((lu32(k)?, Some((lu32(k + 4)?, [f64a(k + 8), f64a(k + 16), f64a(k + 24)]))));
                k += 32;
            }
            p.retirer = Some((session, h));
        } else if tete == MAGIC_PIE {
            p.pieces = lire_pieces(octets, &mut k)?;
        } else if tete == MAGIC_PDE {
            p.pieces_retirer = lire_pieces(octets, &mut k)?;
        } else if tete == MAGIC_RES {
            let mut res = Ressources::default();
            k += 8;
            let nb = lu32(k)? as usize;
            k += 4;
            if octets.len() < k + nb * 48 {
                return Err("section ressources tronquée".into());
            }
            for _ in 0..nb {
                res.boites.push(std::array::from_fn(|a| f64a(k + 8 * a)));
                k += 48;
            }
            let nc = lu32(k)? as usize;
            k += 4;
            for _ in 0..nc {
                res.coffres.push(lu32(k)?);
                k += 4;
            }
            let nbes = lu32(k)? as usize;
            k += 4;
            for _ in 0..nbes {
                let qte = lu32(k)?;
                let ln = lu32(k + 4)? as usize;
                k += 8;
                let nom = String::from_utf8_lossy(octets.get(k..k + ln).ok_or("section ressources tronquée")?).to_string();
                k += ln;
                let ni = lu32(k)? as usize;
                k += 4;
                let mut ids = Vec::with_capacity(ni.min(64));
                for _ in 0..ni {
                    ids.push(lu32(k)?);
                    k += 4;
                }
                res.besoins.push(Besoin { qte, nom, ids });
            }
            p.ressources = Some(res);
        } else if tete == MAGIC_REN {
            let n = lu32(k + 8)? as usize;
            k += 12;
            if octets.len() < k + n * TAILLE_REN {
                return Err("section ressources à rendre tronquée".into());
            }
            for _ in 0..n {
                p.rendre.push(Rendu {
                    coffre: lu32(k)?,
                    pos: [f64a(k + 4), f64a(k + 12), f64a(k + 20)],
                    rangee: lu32(k + 28)?,
                    case: lu32(k + 32)?,
                    item: lu32(k + 36)?,
                    qte: lu32(k + 40)?,
                });
                k += TAILLE_REN;
            }
        } else if tete == MAGIC_TRA {
            let n = lu32(k + 8)? as usize;
            k += 12;
            if octets.len() < k + n * TAILLE_TRA {
                return Err("section regroupement tronquée".into());
            }
            for _ in 0..n {
                p.transferts.push(Transfert {
                    item: lu32(k)?,
                    pile: lu32(k + 4)?,
                    de: lu32(k + 8)?,
                    pos_de: [f64a(k + 12), f64a(k + 20), f64a(k + 28)],
                    vers: lu32(k + 36)?,
                    pos_vers: [f64a(k + 40), f64a(k + 48), f64a(k + 56)],
                    qte: lu32(k + 64)?,
                });
                k += TAILLE_TRA;
            }
        } else {
            return Err("section inconnue après les voxels".into());
        }
    }
    Ok(p)
}

#[cfg(test)]
impl Plan {
    fn clone_sans_infos(&self) -> Plan {
        Plan { o: self.o, d: self.d, v: self.v.clone(), objets: self.objets.clone(),
               retirer: self.retirer.as_ref().map(|(s, h)| (*s, h.iter().map(|x| (x.0, None)).collect())),
               deplacer: self.deplacer.clone(), infos: self.infos.clone(), pieces: self.pieces.clone(),
               pieces_retirer: self.pieces_retirer.clone(), ressources: self.ressources.clone(),
               rendre: self.rendre.clone(), transferts: self.transferts.clone() }
    }
}

fn ecrire_plan(chemin: &Path, p: &Plan) -> std::io::Result<()> {
    let mut b = Vec::with_capacity(32 + 2 * p.v.len());
    b.extend_from_slice(MAGIC);
    for x in p.o {
        b.extend_from_slice(&x.to_le_bytes());
    }
    for x in p.d {
        b.extend_from_slice(&x.to_le_bytes());
    }
    for x in &p.v {
        b.extend_from_slice(&x.to_le_bytes());
    }
    if !p.objets.is_empty() {
        b.extend_from_slice(MAGIC_OBJ);
        b.extend_from_slice(&(p.objets.len() as u32).to_le_bytes());
        for ob in &p.objets {
            ob.modele.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            ob.position.iter().chain(ob.rotation.iter()).for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            b.extend_from_slice(&ob.item.to_le_bytes());
        }
    }
    if !p.deplacer.is_empty() {
        b.extend_from_slice(MAGIC_MOV);
        b.extend_from_slice(&(p.deplacer.len() as u32).to_le_bytes());
        for dp in &p.deplacer {
            b.extend_from_slice(&dp.item.to_le_bytes());
            dp.de.iter().chain(dp.vers.iter()).chain(dp.rotation.iter()).for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        }
    }
    if let Some((session, h)) = &p.retirer {
        let complet = h.iter().all(|x| x.1.is_some());
        b.extend_from_slice(if complet { MAGIC_DEL2 } else { MAGIC_DEL });
        b.extend_from_slice(&session.to_le_bytes());
        b.extend_from_slice(&(h.len() as u32).to_le_bytes());
        for (x, info) in h {
            b.extend_from_slice(&x.to_le_bytes());
            if let (true, Some((item, pos))) = (complet, info) {
                b.extend_from_slice(&item.to_le_bytes());
                pos.iter().for_each(|v| b.extend_from_slice(&v.to_le_bytes()));
            }
        }
    }
    ecrire_pieces(&mut b, MAGIC_PIE, &p.pieces);
    ecrire_pieces(&mut b, MAGIC_PDE, &p.pieces_retirer);
    if let Some(res) = &p.ressources {
        b.extend_from_slice(MAGIC_RES);
        b.extend_from_slice(&(res.boites.len() as u32).to_le_bytes());
        res.boites.iter().flatten().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        b.extend_from_slice(&(res.coffres.len() as u32).to_le_bytes());
        res.coffres.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        b.extend_from_slice(&(res.besoins.len() as u32).to_le_bytes());
        for be in &res.besoins {
            b.extend_from_slice(&be.qte.to_le_bytes());
            b.extend_from_slice(&(be.nom.len() as u32).to_le_bytes());
            b.extend_from_slice(be.nom.as_bytes());
            b.extend_from_slice(&(be.ids.len() as u32).to_le_bytes());
            be.ids.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        }
    }
    if !p.rendre.is_empty() {
        b.extend_from_slice(MAGIC_REN);
        b.extend_from_slice(&(p.rendre.len() as u32).to_le_bytes());
        for r in &p.rendre {
            b.extend_from_slice(&r.coffre.to_le_bytes());
            r.pos.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            for x in [r.rangee, r.case, r.item, r.qte] {
                b.extend_from_slice(&x.to_le_bytes());
            }
        }
    }
    if !p.transferts.is_empty() {
        b.extend_from_slice(MAGIC_TRA);
        b.extend_from_slice(&(p.transferts.len() as u32).to_le_bytes());
        for t in &p.transferts {
            for x in [t.item, t.pile, t.de] {
                b.extend_from_slice(&x.to_le_bytes());
            }
            t.pos_de.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            b.extend_from_slice(&t.vers.to_le_bytes());
            t.pos_vers.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            b.extend_from_slice(&t.qte.to_le_bytes());
        }
    }
    fs::write(chemin, b)
}

/// Découpe la zone en morceaux contenus dans des blocs alignés de 32.
fn morceaux(p: &Plan) -> Vec<([i32; 3], [u32; 3])> {
    let bornes = |a: usize| {
        let (bas, haut) = (p.o[a] as i64, p.o[a] as i64 + p.d[a] as i64);
        let mut r = Vec::new();
        let mut debut = bas.div_euclid(BLOC) * BLOC;
        while debut < haut {
            let (l, h) = (bas.max(debut), haut.min(debut + BLOC));
            r.push((l as i32, (h - l) as u32));
            debut += BLOC;
        }
        r
    };
    let (bx, by, bz) = (bornes(0), bornes(1), bornes(2));
    let mut r = Vec::new();
    for &(z, dz) in &bz {
        for &(y, dy) in &by {
            for &(x, dx) in &bx {
                r.push(([x, y, z], [dx, dy, dz]));
            }
        }
    }
    r
}

/// Copie entre la zone entière (p) et un morceau.
fn index(p: &Plan, o: [i32; 3], x: u32, y: u32, z: u32) -> usize {
    let (gx, gy, gz) = (
        (o[0] - p.o[0]) as usize + x as usize,
        (o[1] - p.o[1]) as usize + y as usize,
        (o[2] - p.o[2]) as usize + z as usize,
    );
    (gz * p.d[1] as usize + gy) * p.d[0] as usize + gx
}

/// Objets d'un collage, traités UN par passage (chaque pose ou retrait attend le jeu jusqu'à ~2 s).
enum Action {
    Retirer(u32, Info),
    Deplacer(Deplacement),
    Poser(Objet),
    /// 25/11 pièces de toit (une à la fois, sans fil : verrou de scène du moteur)
    RetirerPiece(Piece),
    PoserPiece(Piece),
}

/// 26/11 : étape d'une action ; un lot n'en mélange pas deux.
fn etape(a: &Action) -> u8 {
    match a {
        Action::Retirer(..) => 0,
        Action::RetirerPiece(_) => 1,
        Action::Deplacer(_) | Action::Poser(_) => 2,
        Action::PoserPiece(_) => 3,
    }
}

/// 26/11 : deux coffres du même type dont l'un arrive (à 0,5 m près) là où l'autre part : pas dans le même lot
/// (la recherche de l'ancien coffre « type + position » pourrait prendre le coffre neuf de l'autre).
fn coffres_croises(a: &Action, b: &Action) -> bool {
    let (Action::Deplacer(x), Action::Deplacer(y)) = (a, b) else { return false };
    let pres = |p: [f64; 3], q: [f64; 3]| (0..3).map(|i| (p[i] - q[i]).powi(2)).sum::<f64>() < 0.25;
    x.item == y.item && (pres(x.vers, y.de) || pres(y.vers, x.de))
}

/// ce qu'une action a donné
enum Retour {
    Rien,
    Pose(u32),
    Deplace([f64; 4]),
    /// pièce posée (true) ou déjà là (false)
    PiecePosee(bool),
}

struct Pose {
    commande: PathBuf,
    nom: String,
    actions: Vec<Action>,
    i: usize,
    session: u64,
    #[allow(dead_code)]
    session_retrait: u64,
    poses: Vec<(u32, Info)>,
    deplaces: Vec<Deplacement>,
    erreurs_deplacement: Vec<String>,
    /// 23/11 : remplacements de coffres en cours (n° d'action -> étape)
    rempl: std::collections::HashMap<usize, Remplacement>,
    retires: usize,
    absents: usize,
    reessais: u32,
    a_refaire: Vec<usize>,
    a_poser: usize,
    erreurs_retrait: Vec<String>,
    non_retrouvables: usize,
    /// 25/11 pièces de toit : posées (annulation = retirer), retirées (annulation = reposer), déjà là, absentes
    pieces_posees: Vec<Piece>,
    pieces_retirees: Vec<Piece>,
    pieces_deja: usize,
    pieces_absentes: usize,
    erreurs_pieces: Vec<String>,
    arret: Option<String>,
    ancien: Plan,
    annul: PathBuf,
    bilan: Vec<String>,
    depart: Instant,
}

impl Pose {
    fn fini(&self) -> bool {
        (self.i >= self.actions.len() && self.a_refaire.is_empty()) || self.arret.is_some()
    }
    /// Une action à la fois (tests).
    #[cfg(test)]
    fn suivante(&mut self, natif: &Natif) -> bool {
        self.lot(natif, 1)
    }
    /// Jusqu'à n actions EN MÊME TEMPS (un fil chacune : les attentes du jeu se chevauchent).
    /// Une pose ratée arrête la suite (un retrait raté non). Renvoie true si certaines sont à
    /// réessayer plus tard (jeu momentanément occupé, au plus ESSAIS_MAX fois de suite).
    fn lot(&mut self, natif: &Natif, n: usize) -> bool {
        if self.actions[self.i.min(self.actions.len().saturating_sub(1))..].iter().any(|a| matches!(a, Action::Poser(_)))
            && natif.session() != self.session
        {
            self.arret = Some("monde changé pendant la pose".into());
            return false;
        }
        let mut lot: Vec<usize> = self.a_refaire.drain(..).collect();
        // 26/11 : un lot ne mélange pas les étapes (retraits, puis pièces retirées, puis coffres + poses, puis
        // pièces posées) : une pose ne part jamais avant la fin des retraits (sinon un retrait « type + position »
        // pourrait prendre l'objet qu'on vient de poser au même endroit).
        // 29/11 : avec les poses par paquets, les poses comptent à part (PAQUET par paquet, un fil par paquet)
        // 30/11 : les retraits aussi ; PAQUETS_EN_PARALLELE paquets par lot
        let (paquet_p, paquet_r) = (natif.poser_lot.is_some(), natif.retirer_lot.is_some());
        let est_pose = |a: &Action| {
            (paquet_p && matches!(a, Action::Poser(_))) || (paquet_r && matches!(a, Action::Retirer(..)))
        };
        while self.i < self.actions.len() {
            let a = &self.actions[self.i];
            let poses = lot.iter().filter(|&&k| est_pose(&self.actions[k])).count();
            if (est_pose(a) && poses >= PAQUET * PAQUETS_EN_PARALLELE) || (!est_pose(a) && lot.len() - poses >= n.max(1)) {
                break;
            }
            if let Some(&k0) = lot.first()
                && (etape(&self.actions[k0]) != etape(a) || lot.iter().any(|&k| coffres_croises(&self.actions[k], a)))
            {
                break;
            }
            lot.push(self.i);
            self.i += 1;
        }
        // pièces de toit : sur ce fil, une à la fois (verrou de scène du moteur)
        let mut faits_dep: Vec<(usize, Result<Retour, String>)> = Vec::new();
        lot.retain(|&k| match &self.actions[k] {
            Action::PoserPiece(pc) => {
                faits_dep.push((k, natif.poser_piece(pc).map(Retour::PiecePosee)));
                false
            }
            Action::RetirerPiece(pc) => {
                faits_dep.push((k, natif.retirer_piece(pc).map(|()| Retour::Rien)));
                false
            }
            _ => true,
        });
        // coffres (remplacement en plusieurs passages, état dans rempl) : 26/11 EN PARALLÈLE avec les poses
        let etats: Vec<Option<Remplacement>> = lot.iter().map(|k| self.rempl.remove(k)).collect();
        let actions = &self.actions;
        let natif = *natif;
        let k_poses: Vec<usize> = lot.iter().copied().filter(|&k| est_pose(&actions[k])).collect();
        let resultats: Vec<(Result<Retour, String>, Option<Remplacement>)> = std::thread::scope(|s| {
            // 29/11 : les poses du lot partent ensemble (commandes groupées), 30/11 : retraits aussi, un fil par paquet
            let fils_paquets: Vec<_> = k_poses
                .chunks(PAQUET)
                .map(|part| {
                    s.spawn(move || -> Vec<Result<Retour, String>> {
                        if part.iter().all(|&k| matches!(actions[k], Action::Poser(_))) {
                            let obs: Vec<&Objet> = part
                                .iter()
                                .filter_map(|&k| if let Action::Poser(ob) = &actions[k] { Some(ob) } else { None })
                                .collect();
                            natif.poser_paquet(&obs).into_iter().map(|r| r.map(Retour::Pose)).collect()
                        } else {
                            let cibles: Vec<(u32, Option<(u32, [f64; 3])>)> = part
                                .iter()
                                .map(|&k| match &actions[k] {
                                    Action::Retirer(h, info) => (*h, *info),
                                    _ => (0, None),
                                })
                                .collect();
                            natif.retirer_paquet(&cibles).into_iter().map(|r| r.map(|()| Retour::Rien)).collect()
                        }
                    })
                })
                .collect();
            let fils: Vec<_> = lot
                .iter()
                .zip(etats)
                .filter(|(k, _)| !k_poses.contains(k))
                .map(|(&k, mut etat)| {
                    s.spawn(move || {
                        let r = match &actions[k] {
                            Action::Retirer(_, Some((item, pos))) => natif.retirer_a(*item, *pos).map(|()| Retour::Rien),
                            Action::Retirer(h, None) => natif.retirer(*h).map(|()| Retour::Rien),
                            Action::Deplacer(dp) => natif.deplacer_ou_remplacer(dp, &mut etat).map(Retour::Deplace),
                            Action::Poser(ob) => natif.poser(ob).map(Retour::Pose),
                            Action::PoserPiece(_) | Action::RetirerPiece(_) => Ok(Retour::Rien), // déjà faites
                        };
                        (r, etat)
                    })
                })
                .collect();
            let mut autres =
                fils.into_iter().map(|f| f.join().unwrap_or_else(|_| (Err("erreur interne".into()), None)));
            let mut poses = fils_paquets
                .into_iter()
                .zip(k_poses.chunks(PAQUET))
                .flat_map(|(f, part)| f.join().unwrap_or_else(|_| part.iter().map(|_| Err("erreur interne".into())).collect()))
                .collect::<Vec<_>>()
                .into_iter();
            lot.iter()
                .map(|k| {
                    if k_poses.contains(k) {
                        (poses.next().unwrap_or_else(|| Err("erreur interne".into())), None)
                    } else {
                        autres.next().unwrap_or_else(|| (Err("erreur interne".into()), None))
                    }
                })
                .collect()
        });
        let resultats: Vec<Result<Retour, String>> = lot
            .iter()
            .zip(resultats)
            .map(|(&k, (r, etat))| {
                if let Some(e) = etat {
                    self.rempl.insert(k, e);
                }
                r
            })
            .collect();
        let mut reessayer = false;
        // 29/11 : le compteur de réessais ne compte que les lots SANS AUCUN progrès (avant : tout lot avec un « jeu
        // occupé », même si les autres objets passaient -> marché arrêté à 176 / 186 après 100 lots, « objet refusé »)
        let progres = resultats.iter().chain(faits_dep.iter().map(|(_, r)| r)).any(|r| r.is_ok());
        for (k, r) in lot.iter().copied().zip(resultats).chain(faits_dep) {
            match (&self.actions[k], r) {
                (Action::Retirer(..), Ok(_)) => self.retires += 1,
                (Action::Retirer(..), Err(e)) if e.starts_with(ABSENT) => self.absents += 1,
                (Action::Retirer(..), Err(e)) if e.starts_with(ATTENTE) && self.reessais + 1 < ESSAIS_OBJET => {
                    self.a_refaire.push(k);
                    reessayer = true;
                }
                (Action::Retirer(..), Err(e)) => self.erreurs_retrait.push(e.trim_start_matches(ATTENTE).to_string()),
                (Action::Poser(ob), Ok(r)) => {
                    let h = if let Retour::Pose(h) = r { h } else { 0 };
                    self.poses.push((h, Some((ob.item, ob.position))))
                }
                (Action::Deplacer(dp), Ok(r)) => {
                    // l'annulation fera le mouvement inverse, avec l'ancienne rotation
                    let ancienne = if let Retour::Deplace(q) = r { q } else { dp.rotation };
                    self.deplaces.push(Deplacement { item: dp.item, de: dp.vers, vers: dp.de, rotation: ancienne });
                }
                (Action::Deplacer(_), Err(e)) if e.starts_with(ATTENTE) && self.reessais + 1 < ESSAIS_OBJET => {
                    self.a_refaire.push(k);
                    reessayer = true;
                }
                (Action::Deplacer(_), Err(e)) => self.erreurs_deplacement.push(e.trim_start_matches(ATTENTE).to_string()),
                (Action::Poser(_), Err(e)) if e.starts_with(ATTENTE) && self.reessais + 1 < ESSAIS_OBJET => {
                    self.a_refaire.push(k);
                    reessayer = true;
                }
                (Action::Poser(ob), Err(e)) => {
                    // 30/11 : posé mais pas confirmé (ou incertain) : peut-être en jeu -> gardé dans l'annulation,
                    // retrouvé par type + position (absent = rien à faire)
                    if e.contains("non retrouvé") || e.contains("incertaine") {
                        self.poses.push((0, Some((ob.item, ob.position))));
                    }
                    self.arret.get_or_insert(e.trim_start_matches(ATTENTE).to_string());
                }
                (Action::PoserPiece(pc), Ok(Retour::PiecePosee(true))) => self.pieces_posees.push(*pc),
                (Action::PoserPiece(_), Ok(_)) => self.pieces_deja += 1,
                (Action::RetirerPiece(pc), Ok(_)) => self.pieces_retirees.push(*pc),
                (Action::RetirerPiece(_), Err(e)) if e.starts_with(ABSENT) => self.pieces_absentes += 1,
                (Action::PoserPiece(_) | Action::RetirerPiece(_), Err(e))
                    if e.starts_with(ATTENTE) && self.reessais + 1 < ESSAIS_OBJET =>
                {
                    self.a_refaire.push(k);
                    reessayer = true;
                }
                // une pièce ratée n'arrête pas le reste (voxels et objets sont déjà là)
                (Action::PoserPiece(_) | Action::RetirerPiece(_), Err(e)) => {
                    self.erreurs_pieces.push(e.trim_start_matches(ATTENTE).to_string())
                }
            }
        }
        if reessayer && !progres {
            self.reessais += 1;
        } else {
            self.reessais = 0;
        }
        reessayer
    }
    /// Bilan final ; réécrit le fichier d'annulation avec les objets posés.
    fn terminer(&mut self) -> Result<String, String> {
        let mut bilan = std::mem::take(&mut self.bilan);
        let n_retirer = self.actions.iter().filter(|a| matches!(a, Action::Retirer(..))).count();
        if self.non_retrouvables > 0 {
            bilan.push(format!("{} objet(s) NON retiré(s) : le monde a été rechargé depuis le collage (ancien \
                fichier d'annulation sans les positions)", self.non_retrouvables));
        }
        if n_retirer > 0 {
            {
                bilan.push(format!("{} objet(s) retiré(s)", self.retires));
                if self.absents > 0 {
                    bilan.push(format!("{} déjà absent(s)", self.absents));
                }
                if let Some(e) = self.erreurs_retrait.first() {
                    bilan.push(format!("{} non retiré(s) ({e})", self.erreurs_retrait.len()));
                }
            }
        }
        let n_deplacer = self.actions.iter().filter(|a| matches!(a, Action::Deplacer(_))).count();
        if n_deplacer > 0 {
            bilan.push(format!("{} / {n_deplacer} objet(s) déplacé(s)", self.deplaces.len()));
            if let Some(e) = self.erreurs_deplacement.first() {
                bilan.push(format!("{} non déplacé(s) ({e})", self.erreurs_deplacement.len()));
            }
        }
        let n_pp = self.actions.iter().filter(|a| matches!(a, Action::PoserPiece(_))).count();
        if n_pp > 0 {
            let deja = if self.pieces_deja > 0 { format!(" ({} déjà là)", self.pieces_deja) } else { String::new() };
            bilan.push(format!("{} / {n_pp} pièce(s) de toit posée(s){deja}", self.pieces_posees.len() + self.pieces_deja));
        }
        let n_rp = self.actions.iter().filter(|a| matches!(a, Action::RetirerPiece(_))).count();
        if n_rp > 0 {
            let abs = if self.pieces_absentes > 0 { format!(" ({} déjà absente(s))", self.pieces_absentes) } else { String::new() };
            bilan.push(format!("{} / {n_rp} pièce(s) de toit retirée(s){abs}", self.pieces_retirees.len()));
        }
        if let Some(e) = self.erreurs_pieces.first() {
            bilan.push(format!("{} pièce(s) en échec ({e})", self.erreurs_pieces.len()));
        }
        if !self.poses.is_empty() || !self.deplaces.is_empty() || !self.pieces_posees.is_empty()
            || !self.pieces_retirees.is_empty()
        {
            if !self.poses.is_empty() {
                self.ancien.retirer = Some((self.session, self.poses.clone()));
            }
            self.ancien.pieces_retirer = self.pieces_posees.clone();
            self.ancien.pieces = self.pieces_retirees.clone();
            self.ancien.deplacer = self.deplaces.iter().rev().copied().collect();
            ecrire_plan(&self.annul, &self.ancien).map_err(|e| format!("sauvegarde annulation : {e}"))?;
        }
        if self.a_poser > 0 {
            bilan.push(format!("{} / {} objet(s) posé(s)", self.poses.len(), self.a_poser));
        }
        if let Some(e) = &self.arret {
            bilan.push(format!("ARRÊT : {e}"));
        }
        Ok(bilan.join(", "))
    }
}

pub struct RuntimeHandle {
    dossier: PathBuf,
    pose: Option<Pose>,
    natif: Option<Natif>,
    prochain: Instant,
    attente: Option<String>,
    essais: (PathBuf, u32),
    /// dernière session du monde écrite dans etat-monde.txt (0 = pas dans un monde) : l'appli en jeu oublie
    /// le plan choisi à la déconnexion.
    session_ecrite: Option<(u64, u32)>,
    /// morceaux de terrain déjà lus pour la commande en cours (le jeu répond souvent « pas prêt » au 1er
    /// passage pour CHAQUE morceau : sans ce cache, un grand plan recommençait sans fin).
    lus: std::cell::RefCell<std::collections::HashMap<[i32; 3], Vec<u16>>>,
    contrat: bool,
}

impl RuntimeHandle {
    fn journal(&self, niveau: char, texte: &str) {
        journal(&self.dossier, niveau, texte);
    }

    fn update(&mut self) {
        let maintenant = Instant::now();
        if maintenant < self.prochain {
            return;
        }
        // 25/11 (accélérer) : dossier des commandes regardé toutes les 50 ms (avant 500 ms : 0,25 s perdue en moyenne
        // à CHAQUE commande, coffre et Regrouper compris)
        self.prochain = maintenant + Duration::from_millis(50);
        if !self.contrat {
            self.contrat = true; // un seul essai par partie
            match donner_contrat(&self.dossier) {
                Ok(n) => self.journal('I', &format!("contrat ECS donné au moteur ({n} composants)")),
                Err(e) => self.journal('E', &format!("contrat ECS : {e}")),
            }
            match donner_recettes(&self.dossier) {
                Ok(n) => self.journal('I', &format!("catalogue d'objets donné au moteur ({n} objets)")),
                Err(e) => self.journal('E', &format!("catalogue d'objets : {e}")),
            }
            // 16/12 édition Nexus sans exécutable : Python et kfc-parser téléchargés (SHA-256 vérifié) au
            // 1er lancement, À CÔTÉ du jeu (fil séparé : le jeu n'attend pas), puis l'appli est lancée
            let dossier = self.dossier.clone();
            std::thread::spawn(move || {
                match telechargement::preparer_appli(&dossier) {
                    Ok(Some(t)) => journal(&dossier, 'I', &t),
                    Ok(None) => {}
                    Err(e) => {
                        journal(&dossier, 'E', &format!("téléchargement de l'appli (relancer le jeu pour réessayer) : {e}"));
                        return;
                    }
                }
                match lancer_menu(&dossier) {
                    Ok(t) => journal(&dossier, 'I', &t),
                    Err(e) => journal(&dossier, 'W', &e),
                }
            });
        }
        if self.natif.is_none() {
            self.natif = Natif::charger();
        }
        if let Some(n) = self.natif {
            // 01/12 : + rôle du monde (2e nombre) : l'appli prévient un invité que le mod est inactif chez lui
            let (s, g) = (n.session(), n.genre());
            if self.session_ecrite != Some((s, g)) {
                self.session_ecrite = Some((s, g));
                let _ = fs::write(self.dossier.join("etat-monde.txt"), format!("{s} {g}
"));
                self.journal('I', &format!("monde : session {s}, rôle {g}"));
            }
        }
        // 30/11 : relevés des stocks (FFSTK1, lecture seule) AVANT tout le reste : jamais bloqués par un collage
        self.releves();
        // Objets d'un collage en cours : EN_PARALLELE actions par passage, sans attendre 0,5 s.
        if let (Some(mut pose), Some(natif)) = (self.pose.take(), self.natif) {
            let t = Instant::now();
            // 26/11 : poses et coffres aussi EN_PARALLELE (avant : un à la fois, ~0,5 s chacun)
            let reessayer = pose.lot(&natif, EN_PARALLELE);
            let ms = t.elapsed().as_millis();
            rythme_lot();
            // durée de chaque lot (pour régler la cadence après les premiers essais)
            let attente = if reessayer { format!(", {} à refaire (jeu occupé)", pose.a_refaire.len()) } else { String::new() };
            self.journal(if ms > 3000 { 'W' } else { 'D' }, &format!("{} : {} / {} en {ms} ms{attente}", pose.nom, pose.i, pose.actions.len()));
            for m in std::mem::take(&mut *MESURES.lock().unwrap_or_else(|e| e.into_inner())) {
                self.journal('D', &format!("{} : mesure {m}", pose.nom));
            }
            // 25/11 (accélérer) : pièces de toit seules à refaire (instantanées) -> 50 ms au lieu de 100
            let pieces_seules = pose.a_refaire.iter()
                .all(|&k| matches!(pose.actions[k], Action::PoserPiece(_) | Action::RetirerPiece(_)));
            let pause = if pieces_seules { 50 } else { 100 };
            if pose.fini() {
                let r = pose.terminer();
                self.finir(&pose.commande, &pose.nom, pose.depart, r);
            } else {
                self.pose = Some(pose);
            }
            self.prochain = if reessayer { Instant::now() + Duration::from_millis(pause) } else { Instant::now() };
            return;
        }
        let Some(commande) = premiere_commande(&self.dossier.join("commandes")) else {
            rythme_repos();
            return;
        };
        if self.natif.is_none() {
            self.natif = Natif::charger();
        }
        let Some(natif) = self.natif else {
            return self.attendre("moteur natif kfc-runtime.dll introuvable");
        };
        if !natif.pret() {
            // 25/11 (accélérer) : passager en plein jeu (vu à chaque collage) -> réessai à 100 ms (avant : 500 ms)
            self.prochain = Instant::now() + Duration::from_millis(100);
            return self.attendre("en attente d'un monde chargé (écriture de voxels pas encore disponible)");
        }
        rythme_debut();
        self.attente = None;
        let nom = commande.file_stem().unwrap_or_default().to_string_lossy().to_string();
        self.journal('I', &format!("Collage de {nom}"));
        let depart = Instant::now();
        if self.essais.0 != commande {
            self.lus.borrow_mut().clear();
        }
        let lus_avant = self.lus.borrow().len();
        // 25/11 : capture en direct (rien n'est écrit dans le monde)
        if let Ok(o) = fs::read(&commande)
            && o.starts_with(MAGIC_CAP)
        {
            let r = self.capturer(&natif, &nom, &o);
            if let Err(e) = &r
                && e.starts_with(ATTENTE)
            {
                if self.essais.0 != commande {
                    self.essais = (commande.clone(), 0);
                }
                self.essais.1 += 1;
                if self.lus.borrow().len() > lus_avant {
                    self.essais.1 = 0;
                }
                if self.essais.1 < ESSAIS_MAX {
                    self.prochain = Instant::now() + Duration::from_millis(150);
                    let raison = e[ATTENTE.len()..].to_string();
                    return self.attendre(&raison);
                }
            }
            self.essais = (PathBuf::new(), 0);
            self.lus.borrow_mut().clear();
            return self.finir(&commande, &nom, depart, r.map_err(|e| e.trim_start_matches(ATTENTE).to_string()));
        }
        let resultat = fs::read(&commande)
            .map_err(|e| format!("lecture du fichier : {e}"))
            .and_then(|o| lire_plan(&o))
            .and_then(|p| self.coller_voxels(&natif, &nom, &p).map(|pose| (p, pose)));
        if let Err(e) = &resultat
            && e.starts_with(ATTENTE)
        {
            if self.essais.0 != commande {
                self.essais = (commande.clone(), 0);
            }
            self.essais.1 += 1;
            if self.lus.borrow().len() > lus_avant {
                self.essais.1 = 0; // on avance : pas d'abandon
            }
            if self.essais.1 < ESSAIS_MAX {
                self.prochain = Instant::now() + Duration::from_millis(150);
                let raison = e[ATTENTE.len()..].to_string();
                return self.attendre(&raison); // la commande reste : on réessaie
            }
        }
        self.essais = (PathBuf::new(), 0);
        self.lus.borrow_mut().clear();
        match resultat {
            Ok((_, mut pose)) => {
                pose.commande = commande;
                pose.depart = depart;
                if pose.fini() {
                    let r = pose.terminer();
                    self.finir(&pose.commande, &pose.nom, depart, r);
                } else {
                    self.journal('I', &format!("{nom} : {} objet(s) à traiter, {EN_PARALLELE} à la fois", pose.actions.len()));
                    self.pose = Some(pose);
                    self.prochain = Instant::now();
                }
            }
            Err(e) => self.finir(&commande, &nom, depart, Err(e.trim_start_matches(ATTENTE).to_string())),
        }
    }

    fn finir(&self, commande: &Path, nom: &str, depart: Instant, resultat: Result<String, String>) {
        let texte = match &resultat {
            Ok(n) => format!("OK {n} en {} ms", depart.elapsed().as_millis()),
            Err(e) => format!("ERREUR {e}"),
        };
        self.journal(if resultat.is_ok() { 'I' } else { 'E' }, &format!("{nom} : {texte}"));
        if let Some(r) = rythme_fin() {
            self.journal('I', &format!("{nom} : {r}"));
        }
        let _ = fs::create_dir_all(self.dossier.join("resultats"));
        let _ = fs::write(self.dossier.join("resultats").join(format!("{nom}.txt")), &texte);
        let faits = self.dossier.join("faits");
        let _ = fs::create_dir_all(&faits);
        let cible = faits.join(format!("{nom}-{}.ffp", horodatage()));
        if fs::rename(commande, &cible).is_err() {
            let _ = fs::remove_file(commande);
        }
    }

    /// 30/11 : traite les relevés des stocks en attente (commandes\*.stk) : réponse resultats\<nom>.ffs + .txt,
    /// commande effacée ; seules les erreurs vont au journal (l'appli en envoie une toutes les quelques secondes).
    fn releves(&self) {
        let Ok(rd) = fs::read_dir(self.dossier.join("commandes")) else { return };
        let mut liste: Vec<PathBuf> = rd
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("stk")))
            .collect();
        liste.sort();
        for commande in liste {
            let nom = commande.file_stem().unwrap_or_default().to_string_lossy().to_string();
            let depart = Instant::now();
            let r = match (fs::read(&commande), self.natif) {
                (Err(e), _) => Err(format!("lecture de la commande : {e}")),
                (Ok(_), None) => Err("moteur natif kfc-runtime.dll introuvable".to_string()),
                (Ok(o), Some(n)) => self.releve_stock(&n, &nom, &o),
            };
            let texte = match &r {
                Ok(t) => format!("OK {t} en {} ms", depart.elapsed().as_millis()),
                Err(e) => format!("ERREUR {e}"),
            };
            if r.is_err() {
                self.journal('W', &format!("{nom} : {texte}"));
            }
            let res = self.dossier.join("resultats");
            let _ = fs::create_dir_all(&res);
            let _ = fs::write(res.join(format!("{nom}.txt")), &texte);
            let _ = fs::remove_file(&commande);
        }
    }

    /// 30/11 RELEVÉ DES STOCKS (FFSTK1) -> resultats\<nom>.ffs ; rien n'est changé dans le jeu.
    fn releve_stock(&self, natif: &Natif, nom: &str, octets: &[u8]) -> Result<String, String> {
        let (boites, types) = lire_commande_stock(octets)?;
        if unsafe { (natif.session)() } == 0 {
            return Err("pas de monde chargé".into());
        }
        let (liste, illisibles) = natif.stocks_dans(&boites, &types, Instant::now() + BUDGET_STOCK)?;
        let dossier = self.dossier.join("resultats");
        fs::create_dir_all(&dossier).map_err(|e| format!("dossier resultats : {e}"))?;
        let tmp = dossier.join(format!("{nom}.ffs.tmp"));
        fs::write(&tmp, octets_stocks(&liste)).map_err(|e| format!("écriture du relevé : {e}"))?;
        fs::rename(&tmp, dossier.join(format!("{nom}.ffs"))).map_err(|e| format!("écriture du relevé : {e}"))?;
        let cases: usize = liste.iter().map(|s| s.cases.len()).sum();
        let ill = if illisibles > 0 { format!(", {illisibles} illisible(s) (pas encore prêts)") } else { String::new() };
        Ok(format!("relevé : {} objet(s) à inventaire, {cases} case(s) pleine(s){ill}", liste.len()))
    }

    fn attendre(&mut self, raison: &str) {
        if self.attente.as_deref() != Some(raison) {
            self.journal('W', raison);
            self.attente = Some(raison.to_string());
        }
    }

    /// 25/11 CAPTURE EN DIRECT (FFCAP1) : voxels + objets de la zone -> resultats\<nom>.ffc ; rien n'est changé.
    /// Err(« ATTENTE:… ») = terrain pas prêt / jeu occupé (morceaux déjà lus gardés pour le prochain passage).
    fn capturer(&self, natif: &Natif, nom: &str, octets: &[u8]) -> Result<String, String> {
        if octets.len() < 36 {
            return Err("commande de capture tronquée".into());
        }
        let i = |k: usize| i32::from_le_bytes(octets[k..k + 4].try_into().unwrap());
        let u = |k: usize| u32::from_le_bytes(octets[k..k + 4].try_into().unwrap());
        let (o, d, drap) = ([i(8), i(12), i(16)], [u(20), u(24), u(28)], u(32));
        let n = d[0] as u64 * d[1] as u64 * d[2] as u64;
        if n == 0 || n > MAX_CASES {
            return Err(format!("zone de capture incohérente {d:?}"));
        }
        let p = Plan { o, d, v: Vec::new(), objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut tout = vec![0u16; n as usize];
        for &(mo, md) in &morceaux(&p) {
            let deja = self.lus.borrow().get(&mo).cloned();
            let v = match deja {
                Some(v) => v,
                None => {
                    let v = natif.lire(mo, md)?;
                    self.lus.borrow_mut().insert(mo, v.clone());
                    v
                }
            };
            let mut k = 0;
            for z in 0..md[2] {
                for y in 0..md[1] {
                    for x in 0..md[0] {
                        tout[index(&p, mo, x, y, z)] = v[k];
                        k += 1;
                    }
                }
            }
        }
        let objets = if drap & 1 != 0 {
            let lo = o.map(|c| c as f64 / 2.0);
            let hi = [0, 1, 2].map(|a| (o[a] as i64 + d[a] as i64) as f64 / 2.0);
            natif.objets_dans(lo, hi)?
        } else {
            Vec::new()
        };
        // 25/11 drapeau 2 : pièces de toit ENTIÈREMENT dans la zone (comme la copie de la sauvegarde)
        let pieces: Vec<Piece> = if drap & 2 != 0 && natif.piece_lire.is_some() {
            let hi = [0, 1, 2].map(|a| o[a] + d[a] as i32);
            natif
                .pieces_dans(o, hi)?
                .into_iter()
                .map(|b| Piece { pos: b.pos, raw: b.raw })
                .filter(|p| {
                    let t = p.taille();
                    (0..3).all(|a| p.pos[a] >= o[a] && p.pos[a] + t[a] <= hi[a])
                })
                .collect()
        } else {
            Vec::new()
        };
        let mut b = Vec::with_capacity(40 + 2 * tout.len() + objets.len() * 84);
        b.extend_from_slice(MAGIC_CAPR);
        o.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        d.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        tout.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        b.extend_from_slice(&(objets.len() as u32).to_le_bytes());
        for (ob, f) in &objets {
            ob.modele.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            ob.position.iter().chain(ob.rotation.iter()).for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
            b.extend_from_slice(&ob.item.to_le_bytes());
            b.extend_from_slice(&f.to_le_bytes());
        }
        if drap & 2 != 0 {
            // toujours la section (même vide) : l'appli sait que les pièces ont été lues
            b.extend_from_slice(MAGIC_PIE);
            b.extend_from_slice(&(pieces.len() as u32).to_le_bytes());
            for p in &pieces {
                p.pos.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
                b.extend_from_slice(&p.raw);
            }
        }
        let dossier = self.dossier.join("resultats");
        fs::create_dir_all(&dossier).map_err(|e| format!("dossier resultats : {e}"))?;
        let fin = dossier.join(format!("{nom}.ffc"));
        let tmp = dossier.join(format!("{nom}.ffc.tmp"));
        fs::write(&tmp, &b).map_err(|e| format!("écriture de la capture : {e}"))?;
        fs::rename(&tmp, &fin).map_err(|e| format!("écriture de la capture : {e}"))?;
        let pleins = tout.iter().filter(|&&x| x & 0xFF != 0).count();
        let txt_pieces = if drap & 2 != 0 { format!(", {} pièce(s) de toit", pieces.len()) } else { String::new() };
        Ok(format!("capture {}×{}×{} : {pleins} voxel(s) pleins, {} objet(s){txt_pieces}", d[0], d[1], d[2], objets.len()))
    }

    /// Collage complet d'un coup (tests) : voxels puis toutes les actions sur les objets.
    #[cfg(test)]
    fn coller(&self, natif: &Natif, nom: &str, p: &Plan) -> Result<String, String> {
        let mut pose = self.coller_voxels(natif, nom, p)?;
        while !pose.fini() {
            pose.suivante(natif);
        }
        pose.terminer()
    }

    /// Voxels tout de suite ; renvoie la liste des actions sur les objets à faire ensuite.
    /// 23/11 DIAGNOSTIC (FFINFO1) : tous les composants lisibles de chaque objet -> resultats\<nom>-composants.txt
    fn releve(&self, natif: &Natif, nom: &str, infos: &[(u32, [f64; 3])]) {
        let Some(lire) = natif.ecs_lire else { return };
        let contrat = fs::read_to_string(self.dossier.join("runtime").join("ecs-contrat.txt")).unwrap_or_default();
        let mut out = String::new();
        for &(item, pos) in infos {
            let h = match natif.trouver(item, pos) {
                Ok(h) => h,
                Err(e) => {
                    out.push_str(&format!("# objet {item} à {pos:?} : {e}\n"));
                    continue;
                }
            };
            out.push_str(&format!("# objet {item} à {pos:?} : poignée {h}\n"));
            for ligne in contrat.lines() {
                let Some((cnom, taille)) = ligne.split_once('\t') else { continue };
                let Ok(taille) = taille.trim().parse::<usize>() else { continue };
                if taille == 0 || taille > 65536 {
                    continue;
                }
                let Ok(c) = std::ffi::CString::new(cnom.trim()) else { continue };
                let mut b = vec![0u8; taille];
                if unsafe { lire(h, c.as_ptr(), b.as_mut_ptr().cast(), taille) } {
                    let hex: String = b.iter().map(|x| format!("{x:02x}")).collect();
                    out.push_str(&format!("{}\t{taille}\t{hex}\n", cnom.trim()));
                }
            }
        }
        let _ = fs::create_dir_all(self.dossier.join("resultats"));
        let _ = fs::write(self.dossier.join("resultats").join(format!("{nom}-composants.txt")), out);
    }

    fn coller_voxels(&self, natif: &Natif, nom: &str, p: &Plan) -> Result<Pose, String> {
        if !p.infos.is_empty() {
            self.releve(natif, nom, &p.infos);
        }
        let liste = morceaux(p);
        // 1) Lire tout l'existant (rien n'est écrit si une lecture échoue).
        let mut ancien = Plan { o: p.o, d: p.d, v: vec![0; p.v.len()], objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        // 25/11 (accélérer) : commande SANS bloc à écrire (coffre / atelier déplacé, Regrouper, ressources…) -> rien à
        // lire (l'annulation garde tout, cf. plus bas) : avant, 0 à 2 reprises « terrain pas prêt » à 150 ms chacune.
        let sans_bloc = p.v.iter().all(|&x| x == GARDER);
        // 25/11 (accélérer) : TOUS les morceaux demandés au même passage (avant : arrêt au 1er « pas prêt » -> une
        // reprise de 150 ms par morceau, ~4 s pour 10 morceaux) ; un « pas prêt » est rendu après les autres lectures.
        let mut pas_pret: Option<String> = None;
        for &(o, d) in liste.iter().filter(|_| !sans_bloc) {
            let deja = self.lus.borrow().get(&o).cloned();
            let v = match deja {
                Some(v) => v,
                None => match natif.lire(o, d) {
                    Ok(v) => {
                        self.lus.borrow_mut().insert(o, v.clone());
                        v
                    }
                    Err(e) if e.starts_with(ATTENTE) => {
                        pas_pret.get_or_insert(e);
                        continue;
                    }
                    Err(e) => return Err(e),
                },
            };
            let mut k = 0;
            for z in 0..d[2] {
                for y in 0..d[1] {
                    for x in 0..d[0] {
                        ancien.v[index(p, o, x, y, z)] = v[k];
                        k += 1;
                    }
                }
            }
        }
        if let Some(e) = pas_pret {
            return Err(e);
        }
        // 1 bis) 26/11 : ressources rendues (F9) puis prises dans les coffres (collage) AVANT d'écrire quoi que ce
        // soit : il en manque -> erreur, rien collé ; jeu occupé -> ATTENTE, rien changé, la commande sera reprise
        // (les morceaux déjà lus restent en cache).
        let mut bilan_res = Vec::new();
        if !p.rendre.is_empty() {
            let (n, total, erreurs) = natif.rendre_ressources(&p.rendre)?;
            bilan_res.push(format!("{n} / {total} ressource(s) rendue(s) aux coffres"));
            if let Some(e) = erreurs.first() {
                bilan_res.push(format!("{} non rendue(s) ({e})", erreurs.len()));
            }
        }
        if let Some(res) = &p.ressources {
            ancien.rendre = natif.retirer_ressources(res)?;
            let n: u32 = ancien.rendre.iter().map(|r| r.qte).sum();
            let mut vus: Vec<(u32, [u64; 3])> = ancien.rendre.iter().map(|r| (r.coffre, r.pos.map(f64::to_bits))).collect();
            vus.sort();
            vus.dedup();
            bilan_res.push(format!("{n} ressource(s) retirée(s) de {} coffre(s)", vus.len()));
        }
        // 1 ter) 25/11 « Regrouper les coffres » : objets passés d'un coffre à l'autre, tout ou rien ; l'annulation
        // (F9) fait le mouvement inverse
        if !p.transferts.is_empty() {
            match natif.transferer(&p.transferts) {
                Ok((n, k)) => {
                    ancien.transferts = p.transferts.iter().rev().map(Transfert::inverse).collect();
                    bilan_res.push(format!("{n} objet(s) passé(s) d'un coffre à l'autre ({k} coffre(s))"));
                }
                Err(e) if ancien.rendre.is_empty() => return Err(e),
                Err(e) => {
                    let e = e.trim_start_matches(ATTENTE);
                    return Err(match natif.rendre_ressources(&ancien.rendre) {
                        Ok(_) => format!("{e} ; ressources rendues aux coffres"),
                        Err(e2) => format!("{e} ; ressources NON rendues ({}) : vérifier les coffres",
                                           e2.trim_start_matches(ATTENTE)),
                    });
                }
            }
        }
        // 25/11 : plan sans aucun voxel à écrire (commande de coffres : 1 case « garder ») -> l'annulation garde
        // aussi tout (avant : elle réécrivait la case lue, même si le joueur avait construit là entre-temps)
        if p.v.iter().all(|&x| x == GARDER) {
            ancien.v.iter_mut().for_each(|x| *x = GARDER);
        }
        // en cas d'échec plus loin : rendre ce qui vient d'être pris
        let rendre_si_echec = |e: String| -> String {
            let e = if ancien.transferts.is_empty() {
                e
            } else {
                match natif.transferer(&ancien.transferts) {
                    Ok(_) => format!("{e} ; objets remis dans leurs coffres"),
                    Err(e2) => format!("{e} ; objets NON remis dans leurs coffres ({}) : vérifier les coffres",
                                       e2.trim_start_matches(ATTENTE)),
                }
            };
            if ancien.rendre.is_empty() {
                return e;
            }
            match natif.rendre_ressources(&ancien.rendre) {
                Ok((n, t, _)) if n == t => format!("{e} ; ressources rendues aux coffres"),
                Ok((n, t, _)) => format!("{e} ; {n} / {t} ressource(s) rendue(s) aux coffres"),
                Err(e2) => format!("{e} ; ressources NON rendues ({}) : F9 impossible, vérifier les coffres",
                                   e2.trim_start_matches(ATTENTE)),
            }
        };
        self.lus.borrow_mut().clear(); // tout est lu : le cache ne sert plus
        // 2) Sauver l'état d'avant (fichier d'annulation).
        let dossier = self.dossier.join("annulation");
        fs::create_dir_all(&dossier).map_err(|e| rendre_si_echec(format!("dossier annulation : {e}")))?;
        let annul = dossier.join(format!("annuler-{nom}-{}.ffp", horodatage()));
        ecrire_plan(&annul, &ancien).map_err(|e| rendre_si_echec(format!("sauvegarde annulation : {e}")))?;
        // 3) Écrire les morceaux qui changent ; en cas d'échec, remettre les précédents.
        let mut ecrits: Vec<([i32; 3], [u32; 3], Vec<u16>)> = Vec::new();
        for &(o, d) in &liste {
            let mut neuf = Vec::with_capacity((d[0] * d[1] * d[2]) as usize);
            let mut avant = Vec::with_capacity(neuf.capacity());
            for z in 0..d[2] {
                for y in 0..d[1] {
                    for x in 0..d[0] {
                        let i = index(p, o, x, y, z);
                        avant.push(ancien.v[i]);
                        neuf.push(if p.v[i] == GARDER { ancien.v[i] } else { p.v[i] });
                    }
                }
            }
            if neuf == avant {
                continue;
            }
            if let Err(e) = natif.ecrire(o, d, &neuf) {
                for (o2, d2, v2) in ecrits.iter().rev() {
                    let _ = natif.ecrire(*o2, *d2, v2);
                }
                if !ancien.rendre.is_empty() || !ancien.transferts.is_empty() {
                    let _ = fs::remove_file(&annul); // sinon F9 rendrait les ressources une 2e fois
                }
                return Err(rendre_si_echec(format!("{e} ; {} morceau(x) précédent(s) remis", ecrits.len())));
            }
            ecrits.push((o, d, avant));
        }
        self.journal('I', &format!("Annulation possible : {}", annul.display()));
        let mut actions = Vec::new();
        let mut session_retrait = natif.session();
        let mut non_retrouvables = 0;
        if let Some((session, h)) = &p.retirer {
            session_retrait = *session;
            for &(x, info) in h {
                // avec type + position : toujours (retrouvé par sa position) ; poignée seule : même partie seulement
                if info.is_some() || *session == natif.session() {
                    actions.push(Action::Retirer(x, info));
                } else {
                    non_retrouvables += 1;
                }
            }
        }
        // pièces de toit : retraits d'abord (annulation, original d'un déplacement), poses à la fin
        actions.extend(p.pieces_retirer.iter().map(|&pc| Action::RetirerPiece(pc)));
        actions.extend(p.deplacer.iter().map(|&dp| Action::Deplacer(dp)));
        actions.extend(p.objets.iter().map(|&o| Action::Poser(o)));
        actions.extend(p.pieces.iter().map(|&pc| Action::PoserPiece(pc)));
        if !p.pieces.is_empty() || !p.pieces_retirer.is_empty() {
            self.journal('I', &format!("pièces de toit : {}", natif.dire_pieces()));
        }
        let pose = Pose {
            commande: PathBuf::new(),
            nom: nom.to_string(),
            actions,
            i: 0,
            session: natif.session(),
            session_retrait,
            poses: Vec::new(),
            deplaces: Vec::new(),
            erreurs_deplacement: Vec::new(),
            rempl: Default::default(),
            retires: 0,
            absents: 0,
            reessais: 0,
            a_refaire: Vec::new(),
            a_poser: p.objets.len(),
            erreurs_retrait: Vec::new(),
            non_retrouvables,
            pieces_posees: Vec::new(),
            pieces_retirees: Vec::new(),
            pieces_deja: 0,
            pieces_absentes: 0,
            erreurs_pieces: Vec::new(),
            arret: None,
            ancien,
            annul,
            bilan: std::iter::once(format!("{} morceaux écrits", ecrits.len())).chain(bilan_res).collect(),
            depart: Instant::now(),
        };
        Ok(pose)
    }
}

fn premiere_commande(dossier: &Path) -> Option<PathBuf> {
    let mut liste: Vec<PathBuf> = fs::read_dir(dossier)
        .ok()?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("ffp")))
        .collect();
    liste.sort();
    liste.into_iter().next()
}

fn horodatage() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

fn journal(dossier: &Path, niveau: char, texte: &str) {
    let logs = dossier.join("logs");
    let _ = fs::create_dir_all(&logs);
    if let Ok(mut f) = fs::OpenOptions::new().create(true).append(true).open(logs.join("flameforger-leger.log")) {
        let _ = writeln!(f, "{} [{niveau}] {texte}", horodatage());
    }
}

unsafe fn chemin(valeur: *const u16) -> Option<PathBuf> {
    if valeur.is_null() {
        return None;
    }
    let mut n = 0;
    unsafe {
        while *valeur.add(n) != 0 {
            n += 1;
        }
        Some(PathBuf::from(String::from_utf16_lossy(std::slice::from_raw_parts(valeur, n))))
    }
}

/// Avant l'entrée du jeu : rien à préparer (pas de mods de données).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn flameforger_prepare_startup(game: *const u16) -> bool {
    if let Some(jeu) = unsafe { chemin(game) } {
        journal(&jeu.join("flameforger"), 'I', "Flameforger léger : démarrage");
    }
    true
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn flameforger_create(game: *const u16) -> *mut RuntimeHandle {
    let Some(jeu) = (unsafe { chemin(game) }) else {
        return std::ptr::null_mut();
    };
    let dossier = jeu.join("flameforger");
    let _ = fs::create_dir_all(dossier.join("commandes"));
    journal(&dossier, 'I', "Pilote de collage prêt (dossier commandes)");
    Box::into_raw(Box::new(RuntimeHandle { dossier, pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: false }))
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn flameforger_update(handle: *mut RuntimeHandle, _delta: f64) -> bool {
    if handle.is_null() {
        return false;
    }
    // Une erreur ne doit jamais arrêter le jeu : on la note et on continue.
    if std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| unsafe { (*handle).update() })).is_err() {
        unsafe { (*handle).journal('E', "erreur interne pendant un collage") };
    }
    true
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn flameforger_destroy(handle: *mut RuntimeHandle) {
    if !handle.is_null() {
        drop(unsafe { Box::from_raw(handle) });
    }
}

/// Journal du moteur natif (choix du profil de la version du jeu).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn flameforger_game_profile_discovery_log(level: u8, game: *const u16, message: *const c_char) {
    let (Some(jeu), false) = (unsafe { chemin(game) }, message.is_null()) else {
        return;
    };
    let texte = unsafe { std::ffi::CStr::from_ptr(message) }.to_string_lossy();
    journal(&jeu.join("flameforger"), level as char, &format!("[profil] {texte}"));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;
    use std::sync::Mutex;

    // Faux monde : 0x0105 partout sauf ce qui a été écrit.
    static MONDE: Mutex<Option<HashMap<[i32; 3], u16>>> = Mutex::new(None);
    static ECRITURES: Mutex<usize> = Mutex::new(0);

    fn case(p: [i32; 3]) -> u16 {
        MONDE.lock().unwrap().as_ref().unwrap().get(&p).copied().unwrap_or(0x0105)
    }
    unsafe extern "C" fn f_session() -> u64 { 7 }
    unsafe extern "C" fn f_dispo(_: *const c_char) -> bool { true }
    unsafe extern "C" fn f_lire(_s: u64, o: *const i32, d: *const u32, v: *mut u16, cap: usize, lu: *mut usize) -> u32 {
        let (o, d) = unsafe { (std::slice::from_raw_parts(o, 3), std::slice::from_raw_parts(d, 3)) };
        let n = (d[0] * d[1] * d[2]) as usize;
        assert!(n <= cap && n <= 65536);
        let mut k = 0;
        for z in 0..d[2] as i32 { for y in 0..d[1] as i32 { for x in 0..d[0] as i32 {
            unsafe { *v.add(k) = case([o[0] + x, o[1] + y, o[2] + z]) };
            k += 1;
        }}}
        unsafe { *lu = n };
        1
    }
    unsafe extern "C" fn f_ecrire(o: *const i32, d: *const u32, v: *const u16, n: usize, issue: *mut u32) -> bool {
        let (o, d) = unsafe { (std::slice::from_raw_parts(o, 3), std::slice::from_raw_parts(d, 3)) };
        // le moteur étend la zone aux multiples de 8 : doit rester <= 65 536 cases
        let mut etendu = 1i64;
        for a in 0..3 {
            let (b, h) = (o[a] as i64, o[a] as i64 + d[a] as i64);
            etendu *= (h + 7).div_euclid(8) * 8 - b.div_euclid(8) * 8;
        }
        assert!(etendu <= 65536, "zone étendue trop grande");
        assert_eq!(n, (d[0] * d[1] * d[2]) as usize);
        let mut g = MONDE.lock().unwrap();
        let m = g.as_mut().unwrap();
        let mut k = 0;
        for z in 0..d[2] as i32 { for y in 0..d[1] as i32 { for x in 0..d[0] as i32 {
            m.insert([o[0] + x, o[1] + y, o[2] + z], unsafe { *v.add(k) });
            k += 1;
        }}}
        *ECRITURES.lock().unwrap() += 1;
        unsafe { *issue = 0 };
        true
    }

    #[test]
    fn collage_garder_et_annulation() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None, chercher: None, ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        // zone 70 × 3 × 41 à cheval sur des blocs, origine négative et non alignée
        let (o, d) = ([-37, 1530, 5541], [70u32, 3, 41]);
        let n = (d[0] * d[1] * d[2]) as usize;
        let mut v = vec![GARDER; n];
        for (i, x) in v.iter_mut().enumerate() { if i % 3 == 0 { *x = 0xFF00 | (i % 200) as u16; } }
        let p = Plan { o, d, v: v.clone(), objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        h.coller(&natif, "essai", &p).unwrap();
        for i in 0..n {
            let (x, y, z) = (i % 70, (i / 70) % 3, i / 210);
            let pos = [o[0] + x as i32, o[1] + y as i32, o[2] + z as i32];
            assert_eq!(case(pos), if v[i] == GARDER { 0x0105 } else { v[i] });
        }
        // annulation : le fichier remet tout comme avant
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert!(a.v.iter().all(|&x| x == 0x0105));
        h.coller(&natif, "annuler", &a).unwrap();
        for i in 0..n {
            let (x, y, z) = (i % 70, (i / 70) % 3, i / 210);
            assert_eq!(case([o[0] + x as i32, o[1] + y as i32, o[2] + z as i32]), 0x0105);
        }
        let _ = fs::remove_dir_all(&dossier);
    }

    /// recherche simulée pour la capture : un objet dans la boîte, un dehors, un sans itemId
    unsafe extern "C" fn f_chercher_cap(_b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let m = |x: f64| (x * 4294967296.0) as i64;
        let l = [
            Fiche { poignee: 3, item: 42, position: [m(-18.0), m(766.0), m(2771.25)], orientation: [0.0, 0.7071, 0.0, 0.7071], modele: [0xAA, 0xBB], ..Default::default() },
            Fiche { poignee: 4, item: 43, position: [m(500.0), m(766.0), m(2771.25)], modele: [0xAA, 0xBB], ..Default::default() },
            Fiche { poignee: 5, item: 0, position: [m(-18.0), m(766.0), m(2771.25)], modele: [0xAA, 0xBB], ..Default::default() },
        ];
        for (k, x) in l.iter().enumerate().take(cap) {
            unsafe { *fi.add(k) = *x };
        }
        l.len()
    }

    #[test]
    fn capture_en_direct() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        MONDE.lock().unwrap().as_mut().unwrap().insert([-36, 1531, 5542], 0xFF07);
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None, chercher: Some(f_chercher_cap), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-cap-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let (o, d) = ([-37i32, 1530, 5541], [40u32, 3, 35]);
        let mut c = MAGIC_CAP.to_vec();
        o.iter().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        d.iter().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        c.extend_from_slice(&1u32.to_le_bytes());
        let r = h.capturer(&natif, "cap", &c).unwrap();
        assert!(r.contains("1 objet(s)"), "{r}");
        let b = fs::read(dossier.join("resultats").join("cap.ffc")).unwrap();
        assert_eq!(&b[..8], MAGIC_CAPR);
        let n = 40 * 3 * 35;
        let val = |i: usize| u16::from_le_bytes([b[32 + 2 * i], b[33 + 2 * i]]);
        assert_eq!(val(1 + 40 + 40 * 3), 0xFF07); // case (-36, 1531, 5542)
        assert_eq!(val(0), 0x0105);
        let k = 32 + 2 * n;
        assert_eq!(u32::from_le_bytes(b[k..k + 4].try_into().unwrap()), 1);
        assert_eq!(u64::from_le_bytes(b[k + 4..k + 12].try_into().unwrap()), 0xAA);
        assert_eq!(f64::from_le_bytes(b[k + 20..k + 28].try_into().unwrap()), -18.0);
        assert_eq!(u32::from_le_bytes(b[k + 76..k + 80].try_into().unwrap()), 42);
        assert_eq!(b.len(), k + 4 + 80);
        // le monde n'a pas changé
        assert_eq!(MONDE.lock().unwrap().as_ref().unwrap().len(), 1);
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn morceaux_couvrent_tout_une_fois() {
        let p = Plan { o: [-5, 0, 31], d: [100, 1, 2], v: vec![0; 200], objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut vu = vec![0u8; 200];
        for (o, d) in morceaux(&p) {
            for z in 0..d[2] { for y in 0..d[1] { for x in 0..d[0] { vu[index(&p, o, x, y, z)] += 1; }}}
        }
        assert!(vu.iter().all(|&c| c == 1));
    }

    static POSES: Mutex<Vec<(u32, u32)>> = Mutex::new(Vec::new()); // (poignée, itemId) présents
    unsafe extern "C" fn f_poser(m: *const u64, _p: *const f64, _r: *const f64, item: u32, flags: u32, h: *mut u32, issue: *mut u32) -> bool {
        assert_eq!(flags, 0);
        let m = unsafe { std::slice::from_raw_parts(m, 2) };
        assert_eq!(m, [0x1122, 0x3344]);
        // 26/11 : « jeu occupé » rendu par la pose elle-même (code 1, rien posé), comme le vrai natif
        {
            let mut o = OCCUPE.lock().unwrap();
            if *o > 0 {
                *o -= 1;
                unsafe { *h = 0; *issue = 1 };
                return false;
            }
        }
        std::thread::sleep(Duration::from_millis(20)); // la pose attend le jeu : les fils se chevauchent
        let mut g = POSES.lock().unwrap();
        let poignee = 100 + g.len() as u32;
        g.push((poignee, item));
        unsafe { *h = poignee; *issue = 0 };
        true
    }
    static OCCUPE: Mutex<u32> = Mutex::new(0); // nombre de réponses « indisponible » à donner
    unsafe extern "C" fn f_dispo_occupe(_: *const c_char) -> bool {
        let mut g = OCCUPE.lock().unwrap();
        if *g > 0 { *g -= 1; false } else { true }
    }
    unsafe extern "C" fn f_retirer(h: u32, issue: *mut u32) -> bool {
        let mut g = POSES.lock().unwrap();
        let avant = g.len();
        g.retain(|x| x.0 != h);
        unsafe { *issue = if g.len() < avant { 0 } else { 1 } };
        g.len() < avant
    }

    /// recherche simulée : tous les objets posés, placés au centre de la boîte demandée
    unsafe extern "C" fn f_chercher(b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let b = unsafe { std::slice::from_raw_parts(b, 6) };
        let g = POSES.lock().unwrap();
        for (k, &(h, item)) in g.iter().enumerate().take(cap) {
            let c = |a: usize| (((b[a] + b[a + 3]) / 2.0) * 4294967296.0) as i64;
            unsafe { *fi.add(k) = Fiche { poignee: h, item, position: [c(0), c(1), c(2)], ..Default::default() } };
        }
        g.len()
    }

    #[test]
    fn objets_poses_puis_retires() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(f_poser), retirer: Some(f_retirer), chercher: Some(f_chercher), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-obj-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        *OCCUPE.lock().unwrap() = 0;
        let ob = |i| Objet { modele: [0x1122, 0x3344], position: [4142.5, 767.0, 2768.25], rotation: [0.0, 0.7071, 0.0, 0.7071], item: i };
        let p = Plan { o: [8, 8, 8], d: [2, 1, 1], v: vec![0xFF07, GARDER], objets: vec![ob(5), ob(6), ob(7)], retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        // aller-retour du format
        let chemin = dossier.join("t.ffp");
        fs::create_dir_all(&dossier).unwrap();
        ecrire_plan(&chemin, &p).unwrap();
        let relu = lire_plan(&fs::read(&chemin).unwrap()).unwrap();
        assert_eq!(relu.objets, p.objets);
        let r = h.coller(&natif, "obj", &relu).unwrap();
        assert!(r.contains("3 / 3 objet(s)"), "{r}");
        assert_eq!(POSES.lock().unwrap().len(), 3);
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let mut a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(a.retirer.as_ref().unwrap().1.len(), 3);
        assert!(fs::read(&annul).unwrap().windows(8).any(|w| w == MAGIC_DEL2), "nouveau format");
        a.retirer.as_mut().unwrap().0 = 999; // jeu redémarré depuis : autre session, poignées périmées
        let r = h.coller(&natif, "annuler", &a).unwrap();
        assert!(r.contains("3 objet(s) retiré(s)"), "{r}");
        assert!(POSES.lock().unwrap().is_empty());
        let r = h.coller(&natif, "annuler2", &a).unwrap();     // 2e fois : plus rien à retirer
        assert!(r.contains("3 déjà absent(s)"), "{r}");
        // ancien format (poignées seules) d'une autre partie : signalé, rien tenté
        let mut vieux = a.clone_sans_infos();
        vieux.retirer.as_mut().unwrap().0 = 999;
        let r = h.coller(&natif, "annuler3", &vieux).unwrap();
        assert!(r.contains("3 objet(s) NON retiré(s)"), "{r}");
        assert_eq!(case([8, 8, 8]), 0x0105);
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn objets_en_parallele() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        POSES.lock().unwrap().clear();
        *OCCUPE.lock().unwrap() = 0;
        let natif = Natif { session: f_session, dispo: f_dispo_occupe, lire: f_lire, ecrire: f_ecrire, poser: Some(f_poser), retirer: Some(f_retirer), chercher: Some(f_chercher), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-par-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let ob = Objet { modele: [0x1122, 0x3344], position: [1.0, 2.0, 3.0], rotation: [0.0, 0.0, 0.0, 1.0], item: 9 };
        let p = Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![0xFF07], objets: vec![ob; 10], retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut pose = h.coller_voxels(&natif, "par", &p).unwrap();
        *OCCUPE.lock().unwrap() = 2;
        let mut passages = 0;
        while !pose.fini() {
            pose.lot(&natif, EN_PARALLELE);
            passages += 1;
        }
        let r = pose.terminer().unwrap();
        assert!(r.contains("10 / 10 objet(s)"), "{r}");
        assert!(passages <= 5, "{passages} passages");
        let mut hs: Vec<u32> = pose.poses.iter().map(|x| x.0).collect();
        hs.sort();
        hs.dedup();
        assert_eq!(hs.len(), 10);
        // annulation en parallèle aussi
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        let mut pose = h.coller_voxels(&natif, "annuler", &a).unwrap();
        while !pose.fini() {
            pose.lot(&natif, EN_PARALLELE);
        }
        assert!(pose.terminer().unwrap().contains("10 objet(s) retiré(s)"));
        assert!(POSES.lock().unwrap().is_empty());
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 26/11 : déplacement rapide = retraits puis poses AU MÊME ENDROIT, 4 à la fois : un lot ne mélange jamais
    /// retraits et poses (sinon un retrait « type + position » pourrait prendre un objet qu'on vient de poser).
    #[test]
    fn retraits_puis_poses_en_parallele_sans_melange() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        *OCCUPE.lock().unwrap() = 0;
        *POSES.lock().unwrap() = (1..=6).map(|h| (h, 5)).collect(); // 6 anciens objets (type 5)
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(f_poser), retirer: Some(f_retirer), chercher: Some(f_chercher), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-mel-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let pos = [1.0, 2.0, 3.0];
        let ob = Objet { modele: [0x1122, 0x3344], position: pos, rotation: [0.0, 0.0, 0.0, 1.0], item: 5 };
        let p = Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![0xFF07], objets: vec![ob; 6], retirer: Some((0, vec![(0, Some((5, pos))); 6])),
                       deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut pose = h.coller_voxels(&natif, "mel", &p).unwrap();
        *OCCUPE.lock().unwrap() = 1; // une pose « jeu occupé » au passage
        let mut lots = 0;
        while !pose.fini() {
            let i0 = pose.i;
            pose.lot(&natif, EN_PARALLELE);
            lots += 1;
            let faits: Vec<u8> = (i0..pose.i).map(|k| etape(&pose.actions[k])).collect();
            assert!(faits.windows(2).all(|w| w[0] == w[1]), "lot mélangé : {faits:?}");
        }
        let r = pose.terminer().unwrap();
        assert!(r.contains("6 objet(s) retiré(s)") && r.contains("6 / 6 objet(s)"), "{r}");
        assert!(lots <= 5, "{lots} lots");
        let mut restants: Vec<u32> = POSES.lock().unwrap().iter().map(|x| x.0).collect();
        let mut neufs: Vec<u32> = pose.poses.iter().map(|x| x.0).collect();
        restants.sort();
        neufs.sort();
        assert_eq!(restants, neufs, "seuls les objets neufs restent");
        POSES.lock().unwrap().clear();
        let _ = fs::remove_dir_all(&dossier);
    }

    static PAQUETS: Mutex<Vec<usize>> = Mutex::new(Vec::new()); // taille de chaque commande groupée reçue
    static PAQUET_PARTIEL: Mutex<u32> = Mutex::new(0); // nombre de paquets dont seule la 1re moitié passe
    unsafe extern "C" fn f_poser_lot(n: u32, m: *const u64, _p: *const f64, _r: *const f64, items: *const u32,
                                     flags: u32, h: *mut u32, issue: *mut u32) -> u32 {
        assert_eq!(flags, 0);
        let n = n as usize;
        assert!((1..=PAQUET_MAX).contains(&n), "paquet de {n}");
        let (m, items) = unsafe { (std::slice::from_raw_parts(m, 2 * n), std::slice::from_raw_parts(items, n)) };
        let (h, issue) = unsafe { (std::slice::from_raw_parts_mut(h, n), std::slice::from_raw_parts_mut(issue, n)) };
        assert!(m.chunks(2).all(|c| c == [0x1122, 0x3344]));
        PAQUETS.lock().unwrap().push(n);
        let passe = {
            let mut g = PAQUET_PARTIEL.lock().unwrap();
            if *g > 0 { *g -= 1; n / 2 } else { n }
        };
        std::thread::sleep(Duration::from_millis(20));
        let mut g = POSES_LOT.lock().unwrap();
        for k in 0..n {
            if k < passe {
                let poignee = 5000 + g.len() as u32;
                g.push((poignee, items[k]));
                h[k] = poignee;
                issue[k] = 0;
            } else {
                h[k] = 0;
                issue[k] = 1; // pas envoyé : à réessayer
            }
        }
        passe as u32
    }
    static POSES_LOT: Mutex<Vec<(u32, u32)>> = Mutex::new(Vec::new());

    // 30/11 retraits par paquets : objets (poignée, type, position) du faux monde, tailles des paquets reçus
    static RET_MONDE: Mutex<Vec<(u32, u32, [f64; 3])>> = Mutex::new(Vec::new());
    static RET_PAQUETS: Mutex<Vec<usize>> = Mutex::new(Vec::new());
    static RET_OCCUPE: Mutex<u32> = Mutex::new(0); // paquets dont seule la 1re moitié passe
    unsafe extern "C" fn f_chercher_ret(b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let b = unsafe { std::slice::from_raw_parts(b, 6) };
        let g = RET_MONDE.lock().unwrap();
        let dans: Vec<_> = g.iter().filter(|o| (0..3).all(|a| b[a] <= o.2[a] && o.2[a] <= b[a + 3])).collect();
        for (k, o) in dans.iter().enumerate().take(cap) {
            let c = |a: usize| (o.2[a] * 4294967296.0) as i64;
            unsafe { *fi.add(k) = Fiche { poignee: o.0, item: o.1, position: [c(0), c(1), c(2)], ..Default::default() } };
        }
        dans.len()
    }
    unsafe extern "C" fn f_retirer_lot(n: u32, hs: *const u32, issues: *mut u32) -> u32 {
        let n = n as usize;
        assert!((1..=PAQUET_MAX).contains(&n), "paquet de {n}");
        let (hs, issues) = unsafe { (std::slice::from_raw_parts(hs, n), std::slice::from_raw_parts_mut(issues, n)) };
        let mut vus = hs.to_vec();
        vus.sort();
        vus.dedup();
        assert_eq!(vus.len(), n, "jamais deux fois le même objet dans un paquet");
        RET_PAQUETS.lock().unwrap().push(n);
        let passe = {
            let mut o = RET_OCCUPE.lock().unwrap();
            if *o > 0 { *o -= 1; n / 2 } else { n }
        };
        std::thread::sleep(Duration::from_millis(20));
        let mut g = RET_MONDE.lock().unwrap();
        let mut envoyes = 0;
        for k in 0..n {
            issues[k] = if k >= passe {
                1
            } else if let Some(i) = g.iter().position(|o| o.0 == hs[k]) {
                g.remove(i);
                envoyes += 1;
                0
            } else {
                2
            };
        }
        envoyes
    }

    /// 30/11 : annulation par paquets : 41 objets (dont 2 identiques au même endroit) + 1 déjà parti, paquets de
    /// PAQUET au plus, deux paquets à moitié refusés (jeu occupé) -> tout est retiré, l'absent compté à part.
    #[test]
    fn retraits_par_paquets() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        RET_PAQUETS.lock().unwrap().clear();
        let mut monde: Vec<(u32, u32, [f64; 3])> = (0..40).map(|i| (100 + i, 7, [i as f64, 2.0, 3.0])).collect();
        monde.push((500, 7, [5.0, 2.0, 3.0])); // jumeau de l'objet 105
        *RET_MONDE.lock().unwrap() = monde.clone();
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None, chercher: Some(f_chercher_ret), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: Some(f_retirer_lot), mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-retpaq-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let mut cibles: Vec<(u32, Info)> = monde.iter().map(|o| (o.0, Some((o.1, o.2)))).collect();
        cibles.push((900, Some((7, [99.0, 2.0, 3.0])))); // déjà retiré à la main
        let p = Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: Some((7, cibles)), deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        *RET_OCCUPE.lock().unwrap() = 2;
        let r = h.coller(&natif, "annuler", &p).unwrap();
        assert!(r.contains("41 objet(s) retiré(s)"), "{r}");
        assert!(r.contains("1 déjà absent(s)"), "{r}");
        assert!(RET_MONDE.lock().unwrap().is_empty());
        let tailles = RET_PAQUETS.lock().unwrap().clone();
        assert!(tailles.iter().all(|&n| n <= PAQUET), "{tailles:?}");
        assert!(tailles.len() <= 8, "{tailles:?}");
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 29/11 : poses par paquets : 40 objets en commandes groupées de 16 au plus (pas un fil par objet), un paquet
    /// à moitié refusé -> le reste repart au lot suivant ; tout est posé, une poignée chacun, peu de lots.
    #[test]
    fn poses_par_paquets() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        PAQUETS.lock().unwrap().clear();
        POSES_LOT.lock().unwrap().clear();
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: Some(f_retirer), chercher: Some(f_chercher), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: Some(f_poser_lot), retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-paq-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let objets: Vec<Objet> = (0..40)
            .map(|i| Objet { modele: [0x1122, 0x3344], position: [i as f64, 2.0, 3.0], rotation: [0.0, 0.0, 0.0, 1.0], item: 7 })
            .collect();
        let p = Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![0xFF07], objets, retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut pose = h.coller_voxels(&natif, "paq", &p).unwrap();
        *PAQUET_PARTIEL.lock().unwrap() = 1;
        let mut lots = 0;
        while !pose.fini() {
            pose.lot(&natif, EN_PARALLELE);
            lots += 1;
            assert!(lots < 20, "trop de lots");
        }
        let r = pose.terminer().unwrap();
        assert!(r.contains("40 / 40 objet(s)"), "{r}");
        let tailles = PAQUETS.lock().unwrap().clone();
        assert!(tailles.iter().all(|&n| n <= PAQUET), "{tailles:?}");
        assert!(lots <= 4, "{lots} lots ({tailles:?})");
        let mut hs: Vec<u32> = pose.poses.iter().map(|x| x.0).collect();
        hs.sort();
        hs.dedup();
        assert_eq!(hs.len(), 40, "une poignée par objet");
        assert_eq!(POSES_LOT.lock().unwrap().len(), 40, "rien posé deux fois");
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 26/11 : réservation d'une poignée : un 2e fil attend la fin du 1er puis renonce (objet déjà parti)
    #[test]
    fn un_seul_fil_par_objet_retire() {
        let p = Prise::prendre(4242).unwrap();
        let t = std::thread::spawn(|| Prise::prendre(4242).is_none());
        std::thread::sleep(Duration::from_millis(50));
        drop(p);
        assert!(t.join().unwrap(), "le 2e fil renonce");
        assert!(Prise::prendre(4242).is_some(), "rendue après usage");
    }

    #[test]
    fn jeu_occupe_on_reessaie() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        POSES.lock().unwrap().clear();
        *OCCUPE.lock().unwrap() = 3;
        let natif = Natif { session: f_session, dispo: f_dispo_occupe, lire: f_lire, ecrire: f_ecrire, poser: Some(f_poser), retirer: Some(f_retirer), chercher: Some(f_chercher), ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-occ-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let ob = Objet { modele: [0x1122, 0x3344], position: [1.0, 2.0, 3.0], rotation: [0.0, 0.0, 0.0, 1.0], item: 9 };
        let p = Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![0xFF07], objets: vec![ob, ob], retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        *OCCUPE.lock().unwrap() = 0;
        let mut pose = h.coller_voxels(&natif, "occ", &p).unwrap();
        *OCCUPE.lock().unwrap() = 3; // le jeu est occupé 3 fois de suite pendant les objets
        let mut reessais = 0;
        while !pose.fini() {
            if pose.suivante(&natif) { reessais += 1; }
        }
        let r = pose.terminer().unwrap();
        assert_eq!(reessais, 3);
        assert!(r.contains("2 / 2 objet(s)"), "{r}");
        POSES.lock().unwrap().clear();
        let _ = fs::remove_dir_all(&dossier);
    }

    static DEMANDES: Mutex<Option<std::collections::HashSet<[i32; 3]>>> = Mutex::new(None);
    // comme le jeu : 1re demande d'un morceau -> « pas prêt » (code 2), la suivante réussit
    unsafe extern "C" fn f_lire_lent(s: u64, o: *const i32, d: *const u32, v: *mut u16, cap: usize, lu: *mut usize) -> u32 {
        let cle = unsafe { [*o, *o.add(1), *o.add(2)] };
        if DEMANDES.lock().unwrap().get_or_insert_with(Default::default).insert(cle) {
            return 2;
        }
        unsafe { f_lire(s, o, d, v, cap, lu) }
    }

    #[test]
    fn grand_plan_terrain_pas_pret() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        *DEMANDES.lock().unwrap() = None;
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire_lent, ecrire: f_ecrire, poser: None, retirer: None, chercher: None, ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-lent-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let (o, d) = ([8307, 1531, 5431], [30u32, 19, 35]); // maison_depart tournée : 8 morceaux
        let p = Plan { o, d, v: vec![0xFF07; 30 * 19 * 35], objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let n = morceaux(&p).len();
        assert!(n > 1);
        let mut passages = 0;
        loop {
            passages += 1;
            match h.coller_voxels(&natif, "lent", &p) {
                Ok(_) => break,
                Err(e) => assert!(e.starts_with(ATTENTE), "{e}"),
            }
            // 25/11 (accélérer) : dès le 1er passage, TOUS les morceaux ont été demandés au jeu
            assert_eq!(DEMANDES.lock().unwrap().as_ref().unwrap().len(), n);
            assert!(passages <= n + 1, "tourne en rond");
        }
        assert_eq!(passages, 2, "avant le 25/11 : {} passages", n + 1);
        let _ = fs::remove_dir_all(&dossier);
    }

    static LECTURES: Mutex<usize> = Mutex::new(0);
    unsafe extern "C" fn f_lire_compte(s: u64, o: *const i32, d: *const u32, v: *mut u16, cap: usize, lu: *mut usize) -> u32 {
        *LECTURES.lock().unwrap() += 1;
        unsafe { f_lire(s, o, d, v, cap, lu) }
    }

    #[test]
    fn rythme_lu_dans_le_diagnostic() {
        let t = r#"{"dispatcher":{"completed":12,"drainCount": 4567,"timeouts":0},"x":1}"#;
        assert_eq!(nombre_apres(t, "\"drainCount\":"), Some(4567));
        assert_eq!(nombre_apres(r#"{"error":"report-too-large","requiredBytes":70000}"#, "\"requiredBytes\":"), Some(70000));
        assert_eq!(nombre_apres(t, "\"absent\":"), None);
    }

    /// 25/11 (accélérer) : commande sans bloc (coffre déplacé, Regrouper…) : le terrain n'est ni lu ni écrit
    #[test]
    fn commande_sans_bloc_ne_lit_pas_le_terrain() {
        *LECTURES.lock().unwrap() = 0;
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire_compte, ecrire: f_ecrire, poser: None, retirer: None, chercher: None, ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-sansbloc-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let p = Plan { o: [8319, 1535, 5533], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None, deplacer: Vec::new(), infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let pose = h.coller_voxels(&natif, "sans-bloc", &p).unwrap();
        assert_eq!(*LECTURES.lock().unwrap(), 0);
        assert!(pose.ancien.v.iter().all(|&x| x == GARDER), "l'annulation garde tout");
        let _ = fs::remove_dir_all(&dossier);
    }

    // ---- 22/11 : déplacement d'un objet existant (FFMOV1), faux CurrentTransform d'une seule entité (poignée 42)
    static TRANSFO: Mutex<[u8; 0x38]> = Mutex::new([0u8; 0x38]);
    static SERIE: Mutex<()> = Mutex::new(());
    fn pos_transfo() -> [f64; 3] {
        let t = TRANSFO.lock().unwrap();
        [0, 1, 2].map(|a| i64::from_le_bytes(t[8 * a..8 * a + 8].try_into().unwrap()) as f64 / 4294967296.0)
    }
    unsafe extern "C" fn f_chercher_mov(b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let b = unsafe { std::slice::from_raw_parts(b, 6) };
        let p = pos_transfo();
        if cap == 0 || !(0..3).all(|a| b[a] <= p[a] && p[a] <= b[a + 3]) {
            return 0;
        }
        let c = |a: usize| (p[a] * 4294967296.0) as i64;
        unsafe { *fi = Fiche { poignee: 42, item: 9, position: [c(0), c(1), c(2)], ..Default::default() } };
        1
    }
    unsafe extern "C" fn f_ecs_lire(h: u32, nom: *const c_char, v: *mut c_void, n: usize) -> bool {
        let nom = unsafe { std::ffi::CStr::from_ptr(nom) };
        assert_eq!(nom, TRANSFORM);
        assert_eq!(n, 0x38);
        if h != 42 {
            return false;
        }
        unsafe { std::ptr::copy_nonoverlapping(TRANSFO.lock().unwrap().as_ptr(), v.cast::<u8>(), n) };
        true
    }
    unsafe extern "C" fn f_ecs_cas(h: u32, _nom: *const c_char, att: *const c_void, m: *const c_void, v: *const c_void, n: usize) -> u32 {
        let (att, m, v) = unsafe { (std::slice::from_raw_parts(att.cast::<u8>(), n), std::slice::from_raw_parts(m.cast::<u8>(), n),
                                    std::slice::from_raw_parts(v.cast::<u8>(), n)) };
        let mut t = TRANSFO.lock().unwrap();
        if h != 42 || t[..] != att[..] {
            return 2;
        }
        for k in 0..n {
            if m[k] != 0 {
                t[k] = v[k];
            }
        }
        1
    }

    #[test]
    fn objet_existant_deplace_puis_remis() {
        let _g = SERIE.lock().unwrap_or_else(|e| e.into_inner());
        *MONDE.lock().unwrap() = Some(HashMap::new());
        {
            let mut t = TRANSFO.lock().unwrap();
            for (a, x) in [4100.5f64, 767.0, 2700.25].iter().enumerate() {
                t[8 * a..8 * a + 8].copy_from_slice(&((x * 4294967296.0) as i64).to_le_bytes());
            }
            for (a, q) in [0.0f32, 0.0, 0.0, 1.0].iter().enumerate() {
                t[24 + 4 * a..28 + 4 * a].copy_from_slice(&q.to_le_bytes());
            }
            t[40..52].copy_from_slice(&[1.0f32.to_le_bytes(), 1.0f32.to_le_bytes(), 1.0f32.to_le_bytes()].concat());
        }
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None,
                            chercher: Some(f_chercher_mov), ecs_lire: Some(f_ecs_lire), ecs_cas: Some(f_ecs_cas), placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-mov-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let dp = Deplacement { item: 9, de: [4100.5, 767.0, 2700.25], vers: [4110.0, 768.5, 2690.0], rotation: [0.0, 0.7071, 0.0, 0.7071] };
        let mut p = Plan { o: [8, 8, 8], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None, deplacer: vec![dp], infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        fs::create_dir_all(&dossier).unwrap();
        let chemin = dossier.join("m.ffp");
        ecrire_plan(&chemin, &p).unwrap();
        p = lire_plan(&fs::read(&chemin).unwrap()).unwrap();
        assert_eq!(p.deplacer, vec![dp], "aller-retour du format");
        let r = h.coller(&natif, "mov", &p).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(pos_transfo(), [4110.0, 768.5, 2690.0]);
        {
            let t = TRANSFO.lock().unwrap();
            let q = f32::from_le_bytes(t[28..32].try_into().unwrap());
            assert!((q - 0.7071).abs() < 1e-6);
            assert_eq!(f32::from_le_bytes(t[40..44].try_into().unwrap()), 1.0, "échelle intacte");
        }
        // annulation : mouvement inverse avec l'ancienne rotation
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(a.deplacer, vec![Deplacement { item: 9, de: dp.vers, vers: dp.de, rotation: [0.0, 0.0, 0.0, 1.0] }]);
        let r = h.coller(&natif, "annuler", &a).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(pos_transfo(), [4100.5, 767.0, 2700.25]);
        // objet introuvable (déjà déplacé à la main) : signalé, pas d'arrêt
        let r = h.coller(&natif, "encore", &a).unwrap();
        assert!(r.contains("0 / 1 objet(s) déplacé(s)") && r.contains("introuvable"), "{r}");
        let _ = fs::remove_dir_all(&dossier);
    }

    unsafe extern "C" fn f_placer_objet(h: u32, p: *const f64, r: *const f64) -> u32 {
        if h != 42 { return 0; }
        let p = unsafe { std::slice::from_raw_parts(p, 3) };
        let mut t = TRANSFO.lock().unwrap();
        for a in 0..3 { t[8 * a..8 * a + 8].copy_from_slice(&((p[a] * 4294967296.0).round() as i64).to_le_bytes()); }
        if !r.is_null() {
            let r = unsafe { std::slice::from_raw_parts(r, 4) };
            for a in 0..4 { t[24 + 4 * a..28 + 4 * a].copy_from_slice(&(r[a] as f32).to_le_bytes()); }
        }
        1
    }
    unsafe extern "C" fn f_raison(b: *mut c_char, n: usize) -> usize {
        let m = b"compare-conflict\0";
        unsafe { std::ptr::copy_nonoverlapping(m.as_ptr(), b.cast::<u8>(), m.len().min(n)) };
        m.len()
    }

    #[test]
    fn objet_deplace_par_settransform() {
        let _g = SERIE.lock().unwrap_or_else(|e| e.into_inner());
        *MONDE.lock().unwrap() = Some(HashMap::new());
        {
            let mut t = TRANSFO.lock().unwrap();
            for (a, x) in [10.0f64, 20.0, 30.0].iter().enumerate() {
                t[8 * a..8 * a + 8].copy_from_slice(&((x * 4294967296.0) as i64).to_le_bytes());
            }
            t[36..40].copy_from_slice(&1.0f32.to_le_bytes());
        }
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None,
                            chercher: Some(f_chercher_mov), ecs_lire: Some(f_ecs_lire), ecs_cas: None,
                            placer_objet: Some(f_placer_objet), raison: Some(f_raison), ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        assert_eq!(natif.raison_ecriture(), "compare-conflict");
        let dossier = std::env::temp_dir().join(format!("ff-test-st-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let dp = Deplacement { item: 9, de: [10.0, 20.0, 30.0], vers: [11.0, 20.0, 30.0], rotation: [0.0; 4] };
        let p = Plan { o: [20, 40, 60], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None, deplacer: vec![dp], infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let r = h.coller(&natif, "st", &p).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(pos_transfo(), [11.0, 20.0, 30.0]);
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(a.deplacer[0].vers, [10.0, 20.0, 30.0]);
        assert_eq!(a.deplacer[0].rotation, [0.0, 0.0, 0.0, 1.0], "annulation : rotation d'origine");
        h.coller(&natif, "annuler", &a).unwrap();
        assert_eq!(pos_transfo(), [10.0, 20.0, 30.0]);
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn releve_des_composants() {
        let _g = SERIE.lock().unwrap_or_else(|e| e.into_inner());
        *MONDE.lock().unwrap() = Some(HashMap::new());
        {
            let mut t = TRANSFO.lock().unwrap();
            *t = [0u8; 0x38];
            t[..8].copy_from_slice(&((5.0f64 * 4294967296.0) as i64).to_le_bytes());
        }
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None,
                            chercher: Some(f_chercher_mov), ecs_lire: Some(f_ecs_lire_tout), ecs_cas: None,
                            placer_objet: None, raison: None, ecs_inv: None, resoudre: None, modele: None, piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-info-{}", std::process::id()));
        fs::create_dir_all(dossier.join("runtime")).unwrap();
        fs::write(dossier.join("runtime").join("ecs-contrat.txt"), "keen::ecs::Absent\t4\nkeen::ecs::CurrentTransform\t56\n").unwrap();
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let mut b = Vec::new();
        b.extend_from_slice(MAGIC);
        for x in [10i32, 0, 0] { b.extend_from_slice(&x.to_le_bytes()); }
        for x in [1u32, 1, 1] { b.extend_from_slice(&x.to_le_bytes()); }
        b.extend_from_slice(&GARDER.to_le_bytes());
        b.extend_from_slice(MAGIC_INFO);
        b.extend_from_slice(&2u32.to_le_bytes());
        for (item, p) in [(9u32, [5.0f64, 0.0, 0.0]), (9, [99.0, 0.0, 0.0])] {
            b.extend_from_slice(&item.to_le_bytes());
            p.iter().for_each(|x| b.extend_from_slice(&x.to_le_bytes()));
        }
        let p = lire_plan(&b).unwrap();
        assert_eq!(p.infos.len(), 2);
        h.coller(&natif, "info", &p).unwrap();
        let t = fs::read_to_string(dossier.join("resultats").join("info-composants.txt")).unwrap();
        assert!(t.contains("poignée 42") && t.contains("keen::ecs::CurrentTransform\t56\t0000000005000000"), "{t}");
        assert!(!t.contains("Absent") && t.contains("introuvable"), "{t}");
        let _ = fs::remove_dir_all(&dossier);
    }
    unsafe extern "C" fn f_ecs_lire_tout(h: u32, nom: *const c_char, v: *mut c_void, n: usize) -> bool {
        let nom = unsafe { std::ffi::CStr::from_ptr(nom) };
        if nom != TRANSFORM || n != 0x38 || h != 42 { return false; }
        unsafe { std::ptr::copy_nonoverlapping(TRANSFO.lock().unwrap().as_ptr(), v.cast::<u8>(), n) };
        true
    }

    // ---- 23/11 : remplacement d'un coffre (faux monde : entités avec Inventory / InventorySetup, réserves 900+)
    #[derive(Clone)]
    struct FauxCoffre { item: u32, pos: [f64; 3], inv: [u8; 96], setup: [u8; 84], lectures_avant_pret: u32, propre: bool }
    static COFFRES: Mutex<Vec<(u32, FauxCoffre)>> = Mutex::new(Vec::new());
    static RESERVES: Mutex<Vec<(u32, [u8; 96])>> = Mutex::new(Vec::new());
    fn stack(item: u32, n: u32) -> [u8; 12] {
        let mut b = [0u8; 12];
        b[..4].copy_from_slice(&item.to_le_bytes());
        b[4..8].copy_from_slice(&n.to_le_bytes());
        b
    }
    unsafe extern "C" fn c_chercher(b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let b = unsafe { std::slice::from_raw_parts(b, 6) };
        let g = COFFRES.lock().unwrap();
        let mut n = 0; // comme le natif : renvoie le NOMBRE trouvé, n'écrit que les `cap` premiers
        for (h, c) in g.iter() {
            if (0..3).all(|a| b[a] <= c.pos[a] && c.pos[a] <= b[a + 3]) {
                if n < cap {
                    let q = |a: usize| (c.pos[a] * 4294967296.0) as i64;
                    unsafe { *fi.add(n) = Fiche { poignee: *h, item: c.item, position: [q(0), q(1), q(2)], modele: [0, 0],
                                                   orientation: [0.0, 0.0, 0.0, 1.0], ..Default::default() } };
                }
                n += 1;
            }
        }
        n
    }
    unsafe extern "C" fn c_poser(m: *const u64, p: *const f64, _r: *const f64, item: u32, _f: u32, h: *mut u32, issue: *mut u32) -> bool {
        let (m, p) = unsafe { (std::slice::from_raw_parts(m, 2), std::slice::from_raw_parts(p, 3)) };
        assert_eq!(m, [7, 8], "même modèle que l'ancien coffre");
        let mut g = COFFRES.lock().unwrap();
        let poignee = 500 + g.len() as u32 + g.iter().map(|x| x.0).max().unwrap_or(0);
        let mut setup = [0u8; 84];
        // coffre NEUF (relevé en jeu du 24/11) : pas de cases à lui, 2 rangées = entités à part
        setup[..4].copy_from_slice(&(poignee + 1000).to_le_bytes());
        setup[4..8].copy_from_slice(&(poignee + 2000).to_le_bytes());
        setup[83] = 1;
        RESERVES.lock().unwrap().extend([(poignee + 1000, [0u8; 96]), (poignee + 2000, [0u8; 96])]);
        g.push((poignee, FauxCoffre { item, pos: [p[0], p[1], p[2]], inv: [0u8; 96], setup, lectures_avant_pret: 2, propre: false }));
        unsafe { *h = poignee; *issue = 0 };
        true
    }
    unsafe extern "C" fn c_retirer(h: u32, issue: *mut u32) -> bool {
        let mut g = COFFRES.lock().unwrap();
        let avant = g.len();
        g.retain(|x| x.0 != h);
        unsafe { *issue = if g.len() < avant { 0 } else { 1 } };
        g.len() < avant
    }
    unsafe extern "C" fn c_resoudre(id: u32) -> u32 { id }
    unsafe extern "C" fn c_modele(_h: u32, g: *mut u8) -> bool {
        let mut b = [0u8; 16];
        b[..8].copy_from_slice(&7u64.to_le_bytes());
        b[8..].copy_from_slice(&8u64.to_le_bytes());
        unsafe { std::ptr::copy_nonoverlapping(b.as_ptr(), g, 16) };
        true
    }
    unsafe extern "C" fn c_lire(h: u32, nom: *const c_char, v: *mut c_void, n: usize) -> bool {
        let nom = unsafe { std::ffi::CStr::from_ptr(nom) };
        let mut octets: Option<Vec<u8>> = None;
        if let Some(r) = RESERVES.lock().unwrap().iter().find(|r| r.0 == h) {
            octets = (nom == INVENTAIRE).then(|| r.1.to_vec());
        }
        let mut g = COFFRES.lock().unwrap();
        if nom == NOM_JOUEUR && g.iter().any(|x| x.0 == h) {
            octets = Some(NOMS.lock().unwrap().iter().find(|x| x.0 == h).map_or([0u8; 8], |x| x.1).to_vec());
        }
        if let Some((_, c)) = g.iter_mut().find(|x| x.0 == h) {
            if nom == INV_SETUP {
                let mut s = c.setup;
                if c.lectures_avant_pret > 0 { c.lectures_avant_pret -= 1; s[83] = 0; } // le jeu prépare le coffre neuf
                octets = Some(s.to_vec());
            } else if nom == INVENTAIRE && c.propre {
                octets = Some(c.inv.to_vec());
            }
        }
        match octets {
            Some(o) if o.len() == n => { unsafe { std::ptr::copy_nonoverlapping(o.as_ptr(), v.cast::<u8>(), n) }; true }
            _ => false,
        }
    }
    unsafe extern "C" fn c_cas(h: u32, nom: *const c_char, att: *const c_void, _m: *const c_void, v: *const c_void, n: usize) -> u32 {
        let nom = unsafe { std::ffi::CStr::from_ptr(nom) };
        if nom == NOM_JOUEUR {                              // nom donné en jeu (8 octets)
            let (att, v) = unsafe { (std::slice::from_raw_parts(att.cast::<u8>(), 8), std::slice::from_raw_parts(v.cast::<u8>(), 8)) };
            let mut g = NOMS.lock().unwrap();
            let actuel = g.iter().find(|x| x.0 == h).map_or([0u8; 8], |x| x.1);
            if actuel[..] != att[..] { return 2; }
            g.retain(|x| x.0 != h);
            g.push((h, v.try_into().unwrap()));
            return 1;
        }
        assert_eq!(nom, INVENTAIRE, "seul l'inventaire est écrit");
        {
            let mut o = CAS_OCCUPE.lock().unwrap();
            if *o > 0 { *o -= 1; return 0; }            // jeu occupé (ecs-scene-frame-busy)
        }
        let (att, v) = unsafe { (std::slice::from_raw_parts(att.cast::<u8>(), n), std::slice::from_raw_parts(v.cast::<u8>(), n)) };
        let mut g = COFFRES.lock().unwrap();
        let mut res = RESERVES.lock().unwrap();
        let cible = if let Some((_, c)) = g.iter_mut().find(|x| x.0 == h && x.1.propre) { &mut c.inv }
            else if let Some(r) = res.iter_mut().find(|r| r.0 == h) { &mut r.1 } else { return 0 };
        if cible[..] != att[..] { return 2; }
        cible.copy_from_slice(v);
        1
    }
    static CAS_OCCUPE: Mutex<u32> = Mutex::new(0);
    static NOMS: Mutex<Vec<(u32, [u8; 8])>> = Mutex::new(Vec::new());
    unsafe extern "C" fn c_raison(b: *mut c_char, n: usize) -> usize {
        let m = b"ecs-scene-frame-busy\0";
        unsafe { std::ptr::copy_nonoverlapping(m.as_ptr(), b.cast::<u8>(), m.len().min(n)) };
        m.len()
    }
    /// contenu d'un faux coffre, rangée par rangée (liens de son réglage)
    fn contenu(i: usize) -> ([f64; 3], Vec<[u8; 96]>) {
        let g = COFFRES.lock().unwrap();
        let res = RESERVES.lock().unwrap();
        let (h, c) = &g[i];
        let rangees = liens_reserves(&c.setup).iter()
            .map(|&id| if id == *h { c.inv } else { res.iter().find(|r| r.0 == id).unwrap().1 }).collect();
        (c.pos, rangees)
    }

    #[test]
    fn coffre_remplace_avec_son_contenu() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        let mut inv = [0u8; 96];
        inv[..12].copy_from_slice(&stack(3047029804, 7));
        inv[24..36].copy_from_slice(&stack(786589544, 10));
        let mut setup = [0u8; 84];
        setup[..4].copy_from_slice(&1u32.to_le_bytes()); // lui-même (poignée 1) : relevé en jeu du 24/11
        setup[4..8].copy_from_slice(&901u32.to_le_bytes());
        setup[83] = 1;
        *RESERVES.lock().unwrap() = vec![(901, [0u8; 96])];
        *COFFRES.lock().unwrap() = vec![(1, FauxCoffre { item: 9, pos: [10.0, 20.0, 30.0], inv, setup, lectures_avant_pret: 0, propre: true })];
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(c_poser),
                            retirer: Some(c_retirer), chercher: Some(c_chercher), ecs_lire: Some(c_lire), ecs_cas: None,
                            placer_objet: None, raison: Some(c_raison), ecs_inv: Some(c_cas), resoudre: Some(c_resoudre), modele: Some(c_modele), piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        *CAS_OCCUPE.lock().unwrap() = 3;
        *NOMS.lock().unwrap() = vec![(1, [5, 0, 0, 0, 0, 0, 0, 1])];    // F9 du 24/11 : le jeu répond « occupé » aux premières écritures
        let dossier = std::env::temp_dir().join(format!("ff-test-coffre-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let dp = Deplacement { item: 9, de: [10.0, 20.0, 30.0], vers: [13.0, 20.0, 30.0], rotation: [0.0; 4] };
        let p = Plan { o: [20, 40, 60], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None, deplacer: vec![dp], infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let r = h.coller(&natif, "coffre", &p).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(COFFRES.lock().unwrap().len(), 1, "ancien coffre retiré");
        let neuf = COFFRES.lock().unwrap()[0].0;
        assert_eq!(NOMS.lock().unwrap().iter().find(|x| x.0 == neuf).map(|x| x.1), Some([5, 0, 0, 0, 0, 0, 0, 1]),
                   "nom donné en jeu recopié");
        assert_eq!(contenu(0), ([13.0, 20.0, 30.0], vec![inv, [0u8; 96]]), "contenu passé dans la 1re rangée du neuf");
        // annulation : même chose dans l'autre sens (d'un coffre neuf vers un autre coffre neuf)
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(a.deplacer[0].vers, [10.0, 20.0, 30.0]);
        let _ = fs::remove_dir_all(&dossier);
        let r = h.coller(&natif, "annuler", &a).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(COFFRES.lock().unwrap().len(), 1);
        assert_eq!(contenu(0), ([10.0, 20.0, 30.0], vec![inv, [0u8; 96]]));
        // objets aussi dans la 2e rangée : passent aussi
        let mut r2 = [0u8; 96];
        r2[..12].copy_from_slice(&stack(5, 1));
        let id2 = liens_reserves(&COFFRES.lock().unwrap()[0].1.setup)[1];
        RESERVES.lock().unwrap().iter_mut().find(|r| r.0 == id2).unwrap().1 = r2;
        let _ = fs::remove_dir_all(&dossier);
        let r = h.coller(&natif, "plein", &p).unwrap();
        assert!(r.contains("1 / 1 objet(s) déplacé(s)"), "{r}");
        assert_eq!(contenu(0), ([13.0, 20.0, 30.0], vec![inv, r2]));
        // objet unique : refusé, rien changé, aucun coffre neuf
        let id1 = liens_reserves(&COFFRES.lock().unwrap()[0].1.setup)[0];
        RESERVES.lock().unwrap().iter_mut().find(|r| r.0 == id1).unwrap().1[8] = 1;
        let mut unique = inv;
        unique[8] = 1;
        let _ = fs::remove_dir_all(&dossier);
        let dp2 = Deplacement { de: [13.0, 20.0, 30.0], vers: [16.0, 20.0, 30.0], ..dp };
        let p2 = Plan { deplacer: vec![dp2], ..p };
        let r = h.coller(&natif, "unique", &p2).unwrap();
        assert!(r.contains("0 / 1 objet(s) déplacé(s)") && r.contains("objet unique"), "{r}");
        assert_eq!(COFFRES.lock().unwrap().len(), 1);
        assert_eq!(contenu(0), ([13.0, 20.0, 30.0], vec![unique, r2]));
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 26/11 : plusieurs coffres remplacés EN MÊME TEMPS (un fil chacun), contenu gardé, annulation aussi
    #[test]
    fn coffres_remplaces_en_parallele() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        *CAS_OCCUPE.lock().unwrap() = 2;
        NOMS.lock().unwrap().clear();
        let coffre = |h: u32, x: f64, n: u32| {
            let mut inv = [0u8; 96];
            inv[..12].copy_from_slice(&stack(3047029804, n));
            let mut setup = [0u8; 84];
            setup[..4].copy_from_slice(&h.to_le_bytes());
            setup[4..8].copy_from_slice(&(h + 900).to_le_bytes());
            setup[83] = 1;
            (inv, (h, FauxCoffre { item: 9, pos: [x, 20.0, 30.0], inv, setup, lectures_avant_pret: 0, propre: true }))
        };
        let (inv_a, a) = coffre(1, 10.0, 7);
        let (inv_b, b) = coffre(2, 50.0, 11);
        let (inv_c, c) = coffre(3, 90.0, 3);
        *RESERVES.lock().unwrap() = vec![(901, [0u8; 96]), (902, [0u8; 96]), (903, [0u8; 96])];
        *COFFRES.lock().unwrap() = vec![a, b, c];
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(c_poser),
                            retirer: Some(c_retirer), chercher: Some(c_chercher), ecs_lire: Some(c_lire), ecs_cas: None,
                            placer_objet: None, raison: Some(c_raison), ecs_inv: Some(c_cas), resoudre: Some(c_resoudre), modele: Some(c_modele), piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-coffres-par-{}", std::process::id()));
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let dp = |x: f64| Deplacement { item: 9, de: [x, 20.0, 30.0], vers: [x + 3.0, 20.0, 30.0], rotation: [0.0; 4] };
        let p = Plan { o: [20, 40, 60], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None,
                       deplacer: vec![dp(10.0), dp(50.0), dp(90.0)], infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        let mut pose = h.coller_voxels(&natif, "coffres", &p).unwrap();
        pose.lot(&natif, EN_PARALLELE);
        assert_eq!(pose.i, 3, "les 3 coffres partent dans le même lot");
        while !pose.fini() {
            pose.lot(&natif, EN_PARALLELE);
        }
        let r = pose.terminer().unwrap();
        assert!(r.contains("3 / 3 objet(s) déplacé(s)"), "{r}");
        assert_eq!(COFFRES.lock().unwrap().len(), 3, "anciens retirés");
        let par_x = |x: f64| (0..3).map(contenu).find(|c| c.0[0] == x).unwrap().1[0];
        assert_eq!((par_x(13.0), par_x(53.0), par_x(93.0)), (inv_a, inv_b, inv_c), "chacun son contenu");
        // F9 : les 3 reviennent, en parallèle aussi
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let an = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        let _ = fs::remove_dir_all(&dossier);
        let mut pose = h.coller_voxels(&natif, "annuler", &an).unwrap();
        while !pose.fini() {
            pose.lot(&natif, EN_PARALLELE);
        }
        assert!(pose.terminer().unwrap().contains("3 / 3 objet(s) déplacé(s)"));
        assert_eq!((par_x(10.0), par_x(50.0), par_x(90.0)), (inv_a, inv_b, inv_c));
        // deux coffres du même type qui se croisent (l'un arrive où l'autre part) : jamais dans le même lot
        assert!(coffres_croises(&Action::Deplacer(dp(10.0)), &Action::Deplacer(dp(13.0))));
        assert!(!coffres_croises(&Action::Deplacer(dp(10.0)), &Action::Deplacer(dp(50.0))));
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 26/11 : ressources du plan prises EN DIRECT dans les coffres de la base au collage, rendues par F9 ;
    /// il en manque -> rien collé, rien retiré ; jeu occupé -> rien changé, la commande est reprise.
    #[test]
    fn ressources_retirees_des_coffres_puis_rendues() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        *CAS_OCCUPE.lock().unwrap() = 0;
        NOMS.lock().unwrap().clear();
        let faux = |h: u32, item: u32, x: f64, inv: [u8; 96], lien: u32| {
            let mut setup = [0u8; 84];
            setup[..4].copy_from_slice(&h.to_le_bytes());
            setup[4..8].copy_from_slice(&lien.to_le_bytes());
            setup[83] = 1;
            (h, FauxCoffre { item, pos: [x, 20.0, 30.0], inv, setup, lectures_avant_pret: 0, propre: true })
        };
        let mut inv_a = [0u8; 96];
        inv_a[..12].copy_from_slice(&stack(100, 3));
        let mut unique = stack(100, 9);
        unique[8] = 1; // objet unique : jamais pris
        inv_a[12..24].copy_from_slice(&unique);
        let mut res_a = [0u8; 96];
        res_a[24..36].copy_from_slice(&stack(100, 5));
        let mut inv_b = [0u8; 96];
        inv_b[..12].copy_from_slice(&stack(301, 4)); // « au choix » : 300 ou 301
        let mut inv_c = [0u8; 96];
        inv_c[..12].copy_from_slice(&stack(100, 50)); // mannequin / autre type : pas un coffre accepté
        *RESERVES.lock().unwrap() = vec![(901, res_a), (902, [0u8; 96]), (903, [0u8; 96]), (904, [0u8; 96])];
        *COFFRES.lock().unwrap() = vec![faux(1, 9, 10.0, inv_a, 901), faux(2, 9, 12.0, inv_b, 902),
                                        faux(3, 77, 11.0, inv_c, 903), faux(4, 9, 500.0, inv_c, 904)];
        let depart = (0..4).map(contenu).collect::<Vec<_>>();
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(c_poser),
                            retirer: Some(c_retirer), chercher: Some(c_chercher), ecs_lire: Some(c_lire), ecs_cas: None,
                            placer_objet: None, raison: Some(c_raison), ecs_inv: Some(c_cas), resoudre: Some(c_resoudre), modele: Some(c_modele), piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-res-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dossier);
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let besoin = |qte: u32, nom: &str, ids: Vec<u32>| Besoin { qte, nom: nom.into(), ids };
        let res = |q100: u32| Ressources { boites: vec![[0.0, 0.0, 0.0, 100.0, 100.0, 100.0]], coffres: vec![9],
                                         besoins: vec![besoin(q100, "Bloc de bois brut", vec![100]), besoin(3, "Pierre", vec![300, 301])] };
        let p = |q100: u32| Plan { o: [0, 0, 0], d: [1, 1, 1], v: vec![0xFF07], objets: Vec::new(), retirer: None, deplacer: Vec::new(),
                                   infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: Some(res(q100)), rendre: Vec::new(), transferts: Vec::new() };
        // format : aller-retour
        let f = dossier.join("t.ffp");
        fs::create_dir_all(&dossier).unwrap();
        ecrire_plan(&f, &p(6)).unwrap();
        assert_eq!(lire_plan(&fs::read(&f).unwrap()).unwrap().ressources, Some(res(6)));
        fs::remove_file(&f).unwrap();
        // il en manque (20 bois, 8 en coffres acceptés) : erreur claire, RIEN collé, RIEN retiré
        let e = h.coller(&natif, "manque", &p(20)).unwrap_err();
        assert!(e.contains("ressources manquantes") && e.contains("12 Bloc de bois brut") && !e.contains("Pierre"), "{e}");
        assert_eq!(case([0, 0, 0]), 0x0105, "rien collé");
        assert_eq!((0..4).map(contenu).collect::<Vec<_>>(), depart, "rien retiré");
        assert!(!dossier.join("annulation").exists(), "pas d'annulation");
        // jeu occupé à la 1re écriture : ATTENTE, rien changé
        *CAS_OCCUPE.lock().unwrap() = 1;
        let e = h.coller_voxels(&natif, "occ", &p(6)).err().unwrap();
        assert!(e.starts_with(ATTENTE), "{e}");
        assert_eq!((0..4).map(contenu).collect::<Vec<_>>(), depart);
        // collage : 6 bois (3 du coffre + 3 de sa 2e rangée) + 3 pierres (301)
        let r = h.coller(&natif, "res", &p(6)).unwrap();
        assert!(r.contains("9 ressource(s) retirée(s) de 2 coffre(s)"), "{r}");
        assert_eq!(case([0, 0, 0]), 0xFF07);
        let (_, a) = contenu(0);
        assert_eq!(a[0][..12], [0u8; 12], "case vidée");
        assert_eq!(a[0][12..24], unique, "objet unique gardé");
        assert_eq!(a[1][24..36], stack(100, 2));
        assert_eq!(contenu(1).1[0][..12], stack(301, 1));
        assert_eq!((contenu(2), contenu(3)), (depart[2].clone(), depart[3].clone()), "autres coffres intacts");
        // F9 : tout revient
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let an = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(an.rendre.len(), 3);
        let r = h.coller(&natif, "annuler", &an).unwrap();
        assert!(r.contains("9 / 9 ressource(s) rendue(s)"), "{r}");
        assert_eq!((0..4).map(contenu).collect::<Vec<_>>(), depart, "contenu d'origine");
        assert_eq!(case([0, 0, 0]), 0x0105);
        // case reprise entre-temps par autre chose : rendu dans une case vide du coffre
        let _ = fs::remove_dir_all(&dossier);
        h.coller(&natif, "res2", &p(6)).unwrap();
        COFFRES.lock().unwrap()[0].1.inv[..12].copy_from_slice(&stack(555, 1));
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let r = h.coller(&natif, "annuler2", &lire_plan(&fs::read(&annul).unwrap()).unwrap()).unwrap();
        assert!(r.contains("9 / 9 ressource(s) rendue(s)"), "{r}");
        let (_, a) = contenu(0);
        assert!(a.iter().any(|row| (0..8).any(|c| row[12 * c..12 * c + 12] == stack(100, 3))), "3 bois rendus ailleurs");
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 25/11 « Regrouper les coffres » (FFTRA1) : piles passées d'un coffre à l'autre en direct, tout ou rien,
    /// JAMAIS d'objet perdu (totaux comparés avant / après), F9 = mouvement inverse.
    #[test]
    fn coffres_regroupes_puis_annules() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        *CAS_OCCUPE.lock().unwrap() = 0;
        NOMS.lock().unwrap().clear();
        let faux = |h: u32, x: f64, inv: [u8; 96], lien: u32| {
            let mut setup = [0u8; 84];
            setup[..4].copy_from_slice(&h.to_le_bytes());
            setup[4..8].copy_from_slice(&lien.to_le_bytes());
            setup[83] = 1;
            (h, FauxCoffre { item: 9, pos: [x, 20.0, 30.0], inv, setup, lectures_avant_pret: 0, propre: true })
        };
        let mut unique = stack(100, 1);
        unique[8] = 7; // objet unique (arme…) : jamais déplacé
        let mut inv_a = [0u8; 96];
        inv_a[..12].copy_from_slice(&stack(100, 30));
        inv_a[12..24].copy_from_slice(&unique);
        inv_a[24..36].copy_from_slice(&stack(200, 5));
        let mut res_a = [0u8; 96];
        res_a[..12].copy_from_slice(&stack(100, 6)); // 2e rangée du coffre A
        let mut inv_b = [0u8; 96]; // coffre où regrouper : 2 piles pas pleines (pile max 100) + 1 autre objet
        inv_b[..12].copy_from_slice(&stack(100, 80));
        inv_b[12..24].copy_from_slice(&stack(300, 3));
        inv_b[36..48].copy_from_slice(&stack(100, 95));
        let mut inv_c = [0u8; 96];
        inv_c[84..96].copy_from_slice(&stack(100, 4));
        *RESERVES.lock().unwrap() = vec![(901, res_a), (902, [0u8; 96]), (903, [0u8; 96])];
        *COFFRES.lock().unwrap() = vec![faux(1, 10.0, inv_a, 901), faux(2, 12.0, inv_b, 902), faux(3, 14.0, inv_c, 903)];
        let depart = (0..3).map(contenu).collect::<Vec<_>>();
        // totaux par (objet, unique) : coffre par coffre et pour tout le monde
        let totaux = |i: Option<usize>| {
            let mut t = std::collections::BTreeMap::new();
            for j in 0..3 {
                if i.is_some_and(|i| i != j) {
                    continue;
                }
                for row in contenu(j).1 {
                    for k in 0..8 {
                        let (id, n, pide) = (u32_de(&row, 12 * k), u32_de(&row, 12 * k + 4), u32_de(&row, 12 * k + 8));
                        if id != 0 {
                            *t.entry((id, pide != 0)).or_insert(0u32) += n;
                        }
                    }
                }
            }
            t
        };
        let tout_avant = totaux(None);
        let par_coffre_avant: Vec<_> = (0..3).map(|i| totaux(Some(i))).collect();
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: Some(c_poser),
                            retirer: Some(c_retirer), chercher: Some(c_chercher), ecs_lire: Some(c_lire), ecs_cas: None,
                            placer_objet: None, raison: Some(c_raison), ecs_inv: Some(c_cas), resoudre: Some(c_resoudre), modele: Some(c_modele), piece_ajout: None, piece_retrait: None, piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-tra-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dossier);
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let pos = |x: f64| [x, 20.0, 30.0];
        let tr = |item: u32, de: f64, vers: f64, qte: u32| Transfert { item, pile: 100, de: 9, pos_de: pos(de), vers: 9, pos_vers: pos(vers), qte };
        let p = |ts: Vec<Transfert>| Plan { o: [24, 40, 60], d: [1, 1, 1], v: vec![GARDER], objets: Vec::new(), retirer: None, deplacer: Vec::new(),
                                            infos: Vec::new(), pieces: Vec::new(), pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: ts };
        let regroupe = vec![tr(100, 10.0, 12.0, 36), tr(100, 14.0, 12.0, 4)];
        // format : aller-retour
        fs::create_dir_all(&dossier).unwrap();
        let f = dossier.join("t.ffp");
        ecrire_plan(&f, &p(regroupe.clone())).unwrap();
        assert_eq!(lire_plan(&fs::read(&f).unwrap()).unwrap().transferts, regroupe);
        fs::remove_file(&f).unwrap();
        let inchange = |quoi: &str| {
            assert_eq!((0..3).map(contenu).collect::<Vec<_>>(), depart, "{quoi} : rien changé");
            assert!(!dossier.join("annulation").exists(), "{quoi} : pas d'annulation");
        };
        // refus sans rien changer : source qui n'en a plus assez, plus de place, coffre bougé, objet unique seul
        let e = h.coller(&natif, "manque", &p(vec![tr(100, 10.0, 12.0, 37)])).unwrap_err();
        assert!(e.contains("n'a plus que 36") && e.contains("rien changé"), "{e}");
        inchange("source insuffisante");
        let e = h.coller(&natif, "plein", &p(vec![tr(200, 10.0, 14.0, 5), tr(100, 12.0, 14.0, 1000)])).unwrap_err();
        assert!(e.contains("rien changé"), "{e}"); // 175 dans B seulement
        // C : 2 rangées = 16 cases dont 15 vides ; piles de 1 -> 36 cases demandées après un 1er mouvement réussi
        let e = h.coller(&natif, "place", &p(vec![tr(200, 10.0, 14.0, 5),
                                                Transfert { pile: 1, ..tr(100, 10.0, 14.0, 36) }])).unwrap_err();
        assert!(e.contains("plus assez de place") && e.contains("rien changé"), "{e}");
        inchange("plus de place");
        let e = h.coller(&natif, "bouge", &p(vec![tr(100, 10.5, 12.0, 10)])).unwrap_err();
        assert!(e.contains("coffre introuvable") && e.contains("rien changé"), "{e}");
        inchange("coffre bougé");
        // jeu occupé à la 1re écriture : ATTENTE, rien changé (la commande sera reprise)
        *CAS_OCCUPE.lock().unwrap() = 1;
        let e = h.coller_voxels(&natif, "occ", &p(regroupe.clone())).err().unwrap();
        assert!(e.starts_with(ATTENTE), "{e}");
        inchange("jeu occupé");
        // regroupement : 36 de A (2 rangées) + 4 de C dans B : piles 80 et 95 complétées à 100, puis 1 case de 15
        let n_ecritures = *ECRITURES.lock().unwrap();
        let r = h.coller(&natif, "regrouper", &p(regroupe.clone())).unwrap();
        assert!(r.contains("40 objet(s) passé(s) d'un coffre à l'autre (3 coffre(s))"), "{r}");
        assert_eq!(*ECRITURES.lock().unwrap(), n_ecritures, "aucun voxel écrit");
        assert_eq!(totaux(None), tout_avant, "AUCUN objet perdu ni créé");
        let (_, a) = contenu(0);
        assert_eq!(a[0][..12], [0u8; 12]);
        assert_eq!(a[0][12..24], unique, "objet unique resté");
        assert_eq!(a[0][24..36], stack(200, 5), "autre objet resté");
        assert_eq!(a[1][..12], [0u8; 12], "2e rangée vidée");
        let (_, b) = contenu(1);
        assert_eq!([&b[0][..12], &b[0][12..24], &b[0][24..36], &b[0][36..48]],
                   [&stack(100, 100)[..], &stack(300, 3)[..], &stack(100, 15)[..], &stack(100, 100)[..]]);
        assert_eq!(contenu(2).1[0], [0u8; 96]);
        assert_eq!(totaux(Some(1)).get(&(100, false)), Some(&215));
        // F9 : mouvement inverse, chaque coffre retrouve SES quantités, toujours rien de perdu
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let an = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(an.transferts, vec![tr(100, 12.0, 14.0, 4), tr(100, 12.0, 10.0, 36)]);
        assert!(an.v.iter().all(|&x| x == GARDER), "l'annulation n'écrit aucun voxel");
        let r = h.coller(&natif, "annuler", &an).unwrap();
        assert!(r.contains("40 objet(s) passé(s)"), "{r}");
        assert_eq!(totaux(None), tout_avant);
        assert_eq!((0..3).map(|i| totaux(Some(i))).collect::<Vec<_>>(), par_coffre_avant, "chaque coffre comme avant");
        let _ = fs::remove_dir_all(&dossier);
    }

    // ---- 25/11 : pièces de toit (faux magasin du jeu : KfcRuntimeSnapping*)
    static BOITES: Mutex<Vec<BoitePiece>> = Mutex::new(Vec::new());
    static NUMERO: Mutex<u64> = Mutex::new(0);
    unsafe extern "C" fn p_ajout(_s: u64, pos: *const i32, raw: *const u8, id: *mut u64) -> u32 {
        let (pos, raw) = unsafe { (std::slice::from_raw_parts(pos, 3), std::slice::from_raw_parts(raw, 20)) };
        let mut v = BOITES.lock().unwrap();
        if let Some(b) = v.iter().find(|b| b.pos == pos && b.raw[..8] == raw[..8] && b.raw[12..16] == raw[12..16]) {
            unsafe { *id = b.id };
            return 7;
        }
        let mut n = NUMERO.lock().unwrap();
        *n += 1;
        v.push(BoitePiece { id: *n, pos: pos.try_into().unwrap(), raw: raw.try_into().unwrap() });
        unsafe { *id = *n };
        1
    }
    unsafe extern "C" fn p_retrait(_s: u64, id: u64) -> u32 {
        let mut v = BOITES.lock().unwrap();
        let avant = v.len();
        v.retain(|b| b.id != id);
        if v.len() < avant { 1 } else { 7 }
    }
    unsafe extern "C" fn p_lire(_s: u64, lo: *const i32, hi: *const i32, out: *mut BoitePiece, cap: usize, n: *mut usize) -> u32 {
        let (lo, hi) = unsafe { (std::slice::from_raw_parts(lo, 3), std::slice::from_raw_parts(hi, 3)) };
        let v: Vec<BoitePiece> = BOITES.lock().unwrap().iter().copied().filter(|b| {
            (0..3).all(|a| b.pos[a] < hi[a] && b.pos[a] + b.raw[12 + a] as i32 > lo[a])
        }).collect();
        for (i, b) in v.iter().enumerate().take(cap) {
            unsafe { *out.add(i) = *b };
        }
        unsafe { *n = v.len() };
        1
    }
    unsafe extern "C" fn p_dire(_s: u64, b: *mut c_char, n: usize) -> usize {
        let t = b"faux magasin\0";
        unsafe { std::ptr::copy_nonoverlapping(t.as_ptr().cast(), b, t.len().min(n)) };
        t.len() - 1
    }
    fn pan(x: i32, orient: u8) -> Piece {
        let mut raw = [0u8; 20];
        raw[..4].copy_from_slice(&0x6a7a8d40u32.to_le_bytes());
        raw[4..8].copy_from_slice(&0xfa9a4a65u32.to_le_bytes());
        raw[12..16].copy_from_slice(&[9, 9, 8, orient]);
        raw[16] = 9;
        Piece { pos: [x, 1700, 2900], raw }
    }

    #[test]
    fn pieces_de_toit_posees_puis_retirees() {
        *MONDE.lock().unwrap() = Some(HashMap::new());
        BOITES.lock().unwrap().clear();
        let natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None,
                            chercher: None, ecs_lire: None, ecs_cas: None, placer_objet: None, raison: None, ecs_inv: None,
                            resoudre: None, modele: None, piece_ajout: Some(p_ajout), piece_retrait: Some(p_retrait),
                            piece_lire: Some(p_lire), piece_dire: Some(p_dire), poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-pie-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dossier);
        let h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: None, prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        let p = Plan { o: [7400, 1700, 2900], d: [1, 1, 1], v: vec![0x0085], objets: Vec::new(), retirer: None, deplacer: Vec::new(),
                       infos: Vec::new(), pieces: vec![pan(7400, 2), pan(7409, 0)], pieces_retirer: Vec::new(), ressources: None, rendre: Vec::new(), transferts: Vec::new() };
        fs::create_dir_all(&dossier).unwrap();
        let chemin = dossier.join("t.ffp");
        ecrire_plan(&chemin, &p).unwrap();
        let relu = lire_plan(&fs::read(&chemin).unwrap()).unwrap();
        assert_eq!(relu.pieces, p.pieces);
        let r = h.coller(&natif, "toit", &relu).unwrap();
        assert!(r.contains("2 / 2 pièce(s) de toit posée(s)"), "{r}");
        assert_eq!(BOITES.lock().unwrap().len(), 2);
        let annul = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let a = lire_plan(&fs::read(&annul).unwrap()).unwrap();
        assert_eq!(a.pieces_retirer, p.pieces);
        assert!(a.pieces.is_empty());
        fs::remove_file(&annul).unwrap();
        // recoller : déjà là, rien à annuler en plus
        let r = h.coller(&natif, "toit2", &relu).unwrap();
        assert!(r.contains("(2 déjà là)"), "{r}");
        assert_eq!(BOITES.lock().unwrap().len(), 2);
        let annul2 = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        assert!(lire_plan(&fs::read(&annul2).unwrap()).unwrap().pieces_retirer.is_empty());
        fs::remove_file(&annul2).unwrap();
        // F9 : le matériau a été changé en jeu, la pièce est quand même retrouvée
        BOITES.lock().unwrap()[0].raw[4] ^= 0xFF;
        let r = h.coller(&natif, "annuler", &a).unwrap();
        assert!(r.contains("2 / 2 pièce(s) de toit retirée(s)"), "{r}");
        assert!(BOITES.lock().unwrap().is_empty());
        assert_eq!(case([7400, 1700, 2900]), 0x0105, "voxels remis");
        // l'annulation de l'annulation repose les pièces
        let refaire = fs::read_dir(dossier.join("annulation")).unwrap().next().unwrap().unwrap().path();
        let b = lire_plan(&fs::read(&refaire).unwrap()).unwrap();
        assert_eq!(b.pieces.len(), 2);
        let r = h.coller(&natif, "annuler2", &a).unwrap();
        assert!(r.contains("(2 déjà absente(s))"), "{r}");
        let r = h.coller(&natif, "refaire", &b).unwrap();
        assert!(r.contains("2 / 2 pièce(s) de toit posée(s)"), "{r}");
        // capture en direct (drapeau 2) : seules les pièces ENTIÈREMENT dans la zone
        let (o, d) = ([7400i32, 1700, 2900], [12u32, 10, 8]);
        let mut c = MAGIC_CAP.to_vec();
        o.iter().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        d.iter().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        c.extend_from_slice(&2u32.to_le_bytes());
        let r = h.capturer(&natif, "cap", &c).unwrap();
        assert!(r.contains("1 pièce(s) de toit"), "{r}");
        let f = fs::read(dossier.join("resultats").join("cap.ffc")).unwrap();
        let k = 32 + 2 * 12 * 10 * 8 + 4;
        assert_eq!(&f[k..k + 8], MAGIC_PIE);
        let mut kk = k;
        let lues = lire_pieces(&f, &mut kk).unwrap();
        assert_eq!(lues, vec![pan(7400, 2)]);
        assert_eq!(kk, f.len());
        let _ = fs::remove_dir_all(&dossier);
    }

    /// 30/11 RELEVÉ DES STOCKS : faux monde = coffre simple, atelier à 2 rangées liées, mur, coffre hors boîte,
    /// coffre neuf pas prêt (illisible)
    unsafe extern "C" fn s_chercher(_b: *const f64, _pad: f64, fi: *mut Fiche, cap: usize) -> usize {
        let m = |x: f64| (x * 4294967296.0) as i64;
        let l = [
            Fiche { poignee: 10, item: 100, position: [m(10.5), m(50.0), m(20.25)], modele: [0x11, 0x22], ..Default::default() },
            Fiche { poignee: 11, item: 200, position: [m(12.0), m(50.0), m(21.0)], ..Default::default() },
            Fiche { poignee: 12, item: 300, position: [m(11.0), m(50.0), m(21.0)], modele: [1, 2], ..Default::default() },
            Fiche { poignee: 13, item: 100, position: [m(90.0), m(50.0), m(21.0)], modele: [0x11, 0x22], ..Default::default() },
            Fiche { poignee: 14, item: 100, position: [m(13.0), m(50.0), m(21.0)], modele: [0x11, 0x22], ..Default::default() },
        ];
        for (k, x) in l.iter().enumerate().take(cap) {
            unsafe { *fi.add(k) = *x };
        }
        l.len()
    }
    unsafe extern "C" fn s_occupe(_b: *const f64, _pad: f64, _fi: *mut Fiche, _cap: usize) -> usize { usize::MAX }
    fn s_inv(cases: &[(usize, u32, u32)]) -> [u8; 96] {
        let mut inv = [0u8; 96];
        for &(c, id, q) in cases {
            inv[12 * c..12 * c + 4].copy_from_slice(&id.to_le_bytes());
            inv[12 * c + 4..12 * c + 8].copy_from_slice(&q.to_le_bytes());
        }
        inv
    }
    unsafe extern "C" fn s_lire(h: u32, nom: *const c_char, v: *mut c_void, n: usize) -> bool {
        let nom = unsafe { std::ffi::CStr::from_ptr(nom) };
        let mut setup = [0u8; 84];
        setup[83] = 1;
        let o: Vec<u8> = match (h, nom == INV_SETUP, nom == INVENTAIRE) {
            (10, true, _) => setup.to_vec(),
            (10, _, true) => s_inv(&[(0, 7, 25), (3, 8, 1)]).to_vec(),
            (11, true, _) => {
                setup[..4].copy_from_slice(&1011u32.to_le_bytes());
                setup[4..8].copy_from_slice(&1012u32.to_le_bytes());
                setup.to_vec()
            }
            (1011, _, true) => s_inv(&[(1, 7, 5)]).to_vec(),
            (1012, _, true) => s_inv(&[(0, 9, 40), (7, 10, 2)]).to_vec(),
            (14, true, _) => { setup[83] = 0; setup.to_vec() }
            _ => return false,
        };
        assert_eq!(o.len(), n);
        unsafe { std::ptr::copy_nonoverlapping(o.as_ptr(), v.cast::<u8>(), n) };
        true
    }
    unsafe extern "C" fn s_resoudre(id: u32) -> u32 { id }
    unsafe extern "C" fn s_modele(h: u32, g: *mut u8) -> bool {
        let mut b = [0u8; 16];
        b[..8].copy_from_slice(&(h as u64 + 0x500).to_le_bytes());
        unsafe { std::ptr::copy_nonoverlapping(b.as_ptr(), g, 16) };
        true
    }
    fn commande_stock(boites: &[[f64; 6]], types: &[u32]) -> Vec<u8> {
        let mut c = MAGIC_STK.to_vec();
        c.extend_from_slice(&(boites.len() as u32).to_le_bytes());
        boites.iter().flatten().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        c.extend_from_slice(&(types.len() as u32).to_le_bytes());
        types.iter().for_each(|x| c.extend_from_slice(&x.to_le_bytes()));
        c
    }

    #[test]
    fn releve_des_stocks_en_direct() {
        let mut natif = Natif { session: f_session, dispo: f_dispo, lire: f_lire, ecrire: f_ecrire, poser: None, retirer: None,
                                chercher: Some(s_chercher), ecs_lire: Some(s_lire), ecs_cas: None, placer_objet: None, raison: None,
                                ecs_inv: None, resoudre: Some(s_resoudre), modele: Some(s_modele), piece_ajout: None, piece_retrait: None,
                                piece_lire: None, piece_dire: None, poser_lot: None, retirer_lot: None, mesure_lot: None, genre: None };
        let dossier = std::env::temp_dir().join(format!("ff-test-stk-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dossier);
        fs::create_dir_all(dossier.join("commandes")).unwrap();
        let mut h = RuntimeHandle { dossier: dossier.clone(), pose: None, natif: Some(natif), prochain: Instant::now(), attente: None, essais: (PathBuf::new(), 0), session_ecrite: None, lus: Default::default(), contrat: true };
        // deux boîtes qui se recouvrent : chaque objet une seule fois
        let boites = [[0.0, -1000.0, 0.0, 50.0, 5000.0, 50.0], [10.0, 0.0, 20.0, 12.5, 100.0, 22.0]];
        fs::write(dossier.join("commandes").join("stock-1.stk"), commande_stock(&boites, &[])).unwrap();
        // une vraie commande de collage en attente n'est PAS touchée par le relevé
        fs::write(dossier.join("commandes").join("plan.ffp"), b"FFPLAN1\0").unwrap();
        h.releves();
        assert!(!dossier.join("commandes").join("stock-1.stk").exists(), "commande de relevé effacée");
        assert!(dossier.join("commandes").join("plan.ffp").exists());
        assert!(!dossier.join("faits").exists(), "rien rangé dans faits");
        let txt = fs::read_to_string(dossier.join("resultats").join("stock-1.txt")).unwrap();
        assert!(txt.starts_with("OK relevé : 2 objet(s) à inventaire, 5 case(s) pleine(s), 1 illisible(s)"), "{txt}");
        let b = fs::read(dossier.join("resultats").join("stock-1.ffs")).unwrap();
        assert_eq!(&b[..8], MAGIC_STKR);
        let u = |k: usize| u32::from_le_bytes(b[k..k + 4].try_into().unwrap());
        let d = |k: usize| f64::from_le_bytes(b[k..k + 8].try_into().unwrap());
        let q = |k: usize| u64::from_le_bytes(b[k..k + 8].try_into().unwrap());
        assert_eq!(u(8), 2);
        // 1er : le coffre (x 10,5), cases 0 et 3
        let mut k = 12;
        assert_eq!((u(k), q(k + 4), q(k + 12)), (100, 0x11, 0x22));
        assert_eq!([d(k + 20), d(k + 28), d(k + 36)], [10.5, 50.0, 20.25]);
        assert_eq!(u(k + 44), 2);
        assert_eq!([u(k + 48), u(k + 52), u(k + 56), u(k + 60)], [7, 25, 8, 1]);
        k += 48 + 16;
        // 2e : l'atelier (modèle demandé au moteur), ses 2 rangées dans l'ordre
        assert_eq!((u(k), q(k + 4), q(k + 12)), (200, 0x50B, 0));
        assert_eq!(d(k + 20), 12.0);
        assert_eq!(u(k + 44), 3);
        assert_eq!((k + 48..k + 72).step_by(4).map(u).collect::<Vec<_>>(), vec![7, 5, 9, 40, 10, 2]);
        assert_eq!(b.len(), k + 72);
        // types acceptés : seulement les ateliers
        fs::write(dossier.join("commandes").join("stock-2.stk"), commande_stock(&boites[..1], &[200])).unwrap();
        h.releves();
        let txt = fs::read_to_string(dossier.join("resultats").join("stock-2.txt")).unwrap();
        assert!(txt.starts_with("OK relevé : 1 objet(s)"), "{txt}");
        // jeu occupé : erreur courte, sans attendre ; commande effacée quand même, pas de .ffs
        natif.chercher = Some(s_occupe);
        h.natif = Some(natif);
        fs::write(dossier.join("commandes").join("stock-3.stk"), commande_stock(&boites, &[])).unwrap();
        let t = Instant::now();
        h.releves();
        assert!(t.elapsed() < Duration::from_millis(500), "{:?}", t.elapsed());
        let txt = fs::read_to_string(dossier.join("resultats").join("stock-3.txt")).unwrap();
        assert!(txt.starts_with("ERREUR jeu occupé"), "{txt}");
        assert!(!dossier.join("resultats").join("stock-3.ffs").exists());
        assert!(!dossier.join("commandes").join("stock-3.stk").exists());
        // commande abîmée : erreur, rien d'autre
        fs::write(dossier.join("commandes").join("stock-4.stk"), &commande_stock(&boites, &[])[..20]).unwrap();
        h.releves();
        assert!(fs::read_to_string(dossier.join("resultats").join("stock-4.txt")).unwrap().starts_with("ERREUR commande de relevé"));
        // relecture de la commande
        assert_eq!(lire_commande_stock(&commande_stock(&boites, &[1, 2])).unwrap(), (boites.to_vec(), vec![1, 2]));
        let _ = fs::remove_dir_all(&dossier);
    }
}

#[cfg(test)]
mod tests_menu_classique {
    use super::*;

    /// 01/12 mod classique : sans menu-jeu.txt, l'appli de flameforger\app\ est lancée ; absente -> rien
    #[test]
    fn menu_trouve_dans_app() {
        let d = std::env::temp_dir().join(format!("ff_menu_classique_{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(d.join("app").join("python")).unwrap();
        assert!(texte_menu_classique(&d).is_none(), "pas de compagnon.py : pas de menu");
        fs::create_dir_all(d.join("app").join("tools")).unwrap();
        fs::write(d.join("app").join("python").join("pythonw.exe"), b"").unwrap();
        fs::write(d.join("app").join("tools").join("compagnon.py"), b"").unwrap();
        let t = texte_menu_classique(&d).expect("appli trouvée");
        let l: Vec<&str> = t.lines().collect();
        assert_eq!(l.len(), 3);
        assert!(l[0].ends_with("pythonw.exe"));
        assert!(l[1].contains("compagnon.py\" --en-jeu {pid}"));
        assert!(l[2].ends_with("app"));
        let _ = fs::remove_dir_all(&d);
    }
}
