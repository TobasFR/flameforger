//! 16/12 ÉDITION NEXUS SANS EXÉCUTABLE : le zip Nexus ne contient plus Python ni kfc-parser (le scan de Nexus
//! signalait le zip, alors que Craft Anywhere, une seule DLL, passe). Au 1er lancement du jeu, le mod télécharge
//! les fichiers OFFICIELS listés dans flameforger\app\telechargements.txt (python.org, PyPI, GitHub de l'auteur de
//! kfc-parser), vérifie leur SHA-256 AVANT tout usage, puis les décompresse avec tar.exe de Windows.
//! Ligne de telechargements.txt : sha256|url https|destination (relative à app\)|zip ou fichier|exclusions (espaces)
//! Sans telechargements.txt (édition GitHub, mod de développement) : rien n'est fait.

use std::ffi::c_void;
use std::fs;
use std::io::{Read, Write};
use std::path::Path;

pub struct Ligne {
    pub sha256: String,
    pub url: String,
    pub destination: String,
    pub zip: bool,
    pub exclusions: Vec<String>,
}

pub fn lire_liste(texte: &str) -> Result<Vec<Ligne>, String> {
    let mut v = Vec::new();
    for l in texte.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let c: Vec<&str> = l.split('|').map(str::trim).collect();
        if c.len() < 4 || c[0].len() != 64 || !c[0].bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(format!("ligne illisible : {l}"));
        }
        if !c[1].starts_with("https://") {
            return Err(format!("adresse refusée (https seulement) : {}", c[1]));
        }
        if c[2].contains("..") || c[2].contains(':') || c[2].starts_with(['/', '\\']) {
            return Err(format!("destination refusée : {}", c[2]));
        }
        let zip = match c[3] {
            "zip" => true,
            "fichier" => false,
            g => return Err(format!("genre inconnu : {g}")),
        };
        let exclusions = c.get(4).map(|e| e.split_whitespace().map(String::from).collect()).unwrap_or_default();
        v.push(Ligne { sha256: c[0].to_ascii_lowercase(), url: c[1].into(), destination: c[2].into(), zip, exclusions });
    }
    Ok(v)
}

/// Ok(None) : rien à faire ; Ok(Some(texte)) : fichiers installés
pub fn preparer_appli(dossier: &Path) -> Result<Option<String>, String> {
    let app = dossier.join("app");
    let liste = match fs::read_to_string(app.join("telechargements.txt")) {
        Ok(t) => lire_liste(&t)?,
        Err(_) => return Ok(None),
    };
    let tel = app.join("telechargements");
    let mut faits = Vec::new();
    for l in &liste {
        let marque = tel.join(format!("{}.ok", &l.sha256[..16]));
        if marque.is_file() {
            continue;
        }
        fs::create_dir_all(&tel).map_err(|e| format!("{}: {e}", tel.display()))?;
        let part = tel.join(format!("{}.part", &l.sha256[..16]));
        let n = telecharger(&l.url, &part)?;
        let h = sha256_fichier(&part)?;
        if h != l.sha256 {
            let _ = fs::remove_file(&part);
            return Err(format!("{} : empreinte SHA-256 différente ({h}), fichier supprimé", l.url));
        }
        let dest = app.join(&l.destination);
        if l.zip {
            fs::create_dir_all(&dest).map_err(|e| format!("{}: {e}", dest.display()))?;
            decompresser(&part, &dest, &l.exclusions)?;
            let _ = fs::remove_file(&part);
        } else {
            if let Some(p) = dest.parent() {
                fs::create_dir_all(p).map_err(|e| format!("{}: {e}", p.display()))?;
            }
            let _ = fs::remove_file(&dest);
            fs::rename(&part, &dest).map_err(|e| format!("{}: {e}", dest.display()))?;
        }
        fs::write(&marque, &l.url).map_err(|e| format!("{}: {e}", marque.display()))?;
        faits.push(format!("{} ({} Mo)", l.url, n / 1_000_000));
    }
    Ok(if faits.is_empty() { None } else { Some(format!("téléchargé et vérifié (SHA-256) : {}", faits.join(", "))) })
}

// ---------- tar.exe de Windows (Windows 10 1803 et plus) ----------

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

unsafe extern "system" {
    fn CreateProcessW(app: *const u16, cmd: *mut u16, pa: *const c_void, ta: *const c_void, inherit: i32,
        flags: u32, env: *const c_void, dir: *const u16, si: *const StartupInfo, pi: *mut ProcessInfo) -> i32;
    fn WaitForSingleObject(h: *mut c_void, ms: u32) -> u32;
    fn GetExitCodeProcess(h: *mut c_void, code: *mut u32) -> i32;
    fn CloseHandle(h: *mut c_void) -> i32;
}

fn w(t: &str) -> Vec<u16> {
    t.encode_utf16().chain(Some(0)).collect()
}

fn decompresser(archive: &Path, dest: &Path, exclusions: &[String]) -> Result<(), String> {
    let racine = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
    let tar = Path::new(&racine).join("System32").join("tar.exe");
    if !tar.is_file() {
        return Err(format!("{} absent (Windows 10 1803 ou plus requis)", tar.display()));
    }
    let mut cmd = format!("\"{}\" -xf \"{}\" -C \"{}\"", tar.display(), archive.display(), dest.display());
    for e in exclusions {
        cmd.push_str(&format!(" --exclude \"{e}\""));
    }
    let (app, mut cmd) = (w(&tar.display().to_string()), w(&cmd));
    let si = StartupInfo { cb: std::mem::size_of::<StartupInfo>() as u32, reserved: [0; 2], title: 0, x: [0; 8],
        flags: 0, show: 0, reserved2: 0, reserved3: 0, handles: [0; 3] };
    let mut pi = ProcessInfo::default();
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let ok = unsafe {
        CreateProcessW(app.as_ptr(), cmd.as_mut_ptr(), std::ptr::null(), std::ptr::null(), 0, CREATE_NO_WINDOW,
            std::ptr::null(), std::ptr::null(), &si, &mut pi)
    };
    if ok == 0 {
        return Err("tar.exe non lancé".into());
    }
    let mut code = 1u32;
    unsafe {
        WaitForSingleObject(pi.process as *mut c_void, 0xFFFF_FFFF);
        GetExitCodeProcess(pi.process as *mut c_void, &mut code);
        CloseHandle(pi.thread as *mut c_void);
        CloseHandle(pi.process as *mut c_void);
    }
    if code != 0 {
        return Err(format!("tar.exe a échoué (code {code}) sur {}", archive.display()));
    }
    Ok(())
}

// ---------- téléchargement HTTPS (WinHTTP de Windows, redirections suivies) ----------

#[link(name = "winhttp")]
unsafe extern "system" {
    fn WinHttpOpen(agent: *const u16, acces: u32, proxy: *const u16, bypass: *const u16, flags: u32) -> *mut c_void;
    fn WinHttpConnect(s: *mut c_void, hote: *const u16, port: u16, r: u32) -> *mut c_void;
    fn WinHttpOpenRequest(c: *mut c_void, verbe: *const u16, objet: *const u16, version: *const u16,
        referent: *const u16, types: *const *const u16, flags: u32) -> *mut c_void;
    fn WinHttpSendRequest(r: *mut c_void, entetes: *const u16, n: u32, opt: *const c_void, no: u32, total: u32,
        ctx: usize) -> i32;
    fn WinHttpReceiveResponse(r: *mut c_void, res: *mut c_void) -> i32;
    fn WinHttpQueryHeaders(r: *mut c_void, niveau: u32, nom: *const u16, tampon: *mut c_void, n: *mut u32,
        index: *mut u32) -> i32;
    fn WinHttpReadData(r: *mut c_void, tampon: *mut c_void, n: u32, lus: *mut u32) -> i32;
    fn WinHttpCloseHandle(h: *mut c_void) -> i32;
}

struct Poignee(*mut c_void);
impl Drop for Poignee {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe { WinHttpCloseHandle(self.0) };
        }
    }
}

pub fn decouper_url(url: &str) -> Result<(String, String), String> {
    let reste = url.strip_prefix("https://").ok_or("https seulement")?;
    let (hote, chemin) = match reste.find('/') {
        Some(i) => (&reste[..i], &reste[i..]),
        None => (reste, "/"),
    };
    if hote.is_empty() || hote.contains([':', '@']) {
        return Err(format!("hôte refusé : {hote}"));
    }
    Ok((hote.into(), chemin.into()))
}

fn telecharger(url: &str, sortie: &Path) -> Result<u64, String> {
    let (hote, chemin) = decouper_url(url)?;
    let err = |etape: &str| format!("{url} : échec ({etape})");
    unsafe {
        // 4 = WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY (Windows 8.1+), sinon 0 = proxy par défaut
        let mut s = Poignee(WinHttpOpen(w("Flameforger").as_ptr(), 4, std::ptr::null(), std::ptr::null(), 0));
        if s.0.is_null() {
            s = Poignee(WinHttpOpen(w("Flameforger").as_ptr(), 0, std::ptr::null(), std::ptr::null(), 0));
        }
        if s.0.is_null() {
            return Err(err("ouverture"));
        }
        let c = Poignee(WinHttpConnect(s.0, w(&hote).as_ptr(), 443, 0));
        if c.0.is_null() {
            return Err(err("connexion"));
        }
        const SECURE: u32 = 0x0080_0000;
        let r = Poignee(WinHttpOpenRequest(c.0, w("GET").as_ptr(), w(&chemin).as_ptr(), std::ptr::null(),
            std::ptr::null(), std::ptr::null(), SECURE));
        if r.0.is_null() {
            return Err(err("requête"));
        }
        if WinHttpSendRequest(r.0, std::ptr::null(), 0, std::ptr::null(), 0, 0, 0) == 0
            || WinHttpReceiveResponse(r.0, std::ptr::null_mut()) == 0
        {
            return Err(err("pas de réponse, connexion Internet ?"));
        }
        let (mut statut, mut n) = (0u32, 4u32);
        const STATUS: u32 = 19 | 0x2000_0000; // WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER
        WinHttpQueryHeaders(r.0, STATUS, std::ptr::null(), &mut statut as *mut u32 as *mut c_void, &mut n,
            std::ptr::null_mut());
        if statut != 200 {
            return Err(format!("{url} : réponse HTTP {statut}"));
        }
        let mut f = fs::File::create(sortie).map_err(|e| format!("{}: {e}", sortie.display()))?;
        let mut tampon = vec![0u8; 1 << 16];
        let mut total = 0u64;
        loop {
            let mut lus = 0u32;
            if WinHttpReadData(r.0, tampon.as_mut_ptr() as *mut c_void, tampon.len() as u32, &mut lus) == 0 {
                return Err(err("lecture"));
            }
            if lus == 0 {
                break;
            }
            f.write_all(&tampon[..lus as usize]).map_err(|e| format!("{}: {e}", sortie.display()))?;
            total += lus as u64;
        }
        Ok(total)
    }
}

// ---------- SHA-256 (FIPS 180-4), écrit ici : aucune dépendance ----------

const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

pub struct Sha256 {
    h: [u32; 8],
    bloc: [u8; 64],
    n: usize,
    longueur: u64,
}

impl Sha256 {
    pub fn new() -> Self {
        Sha256 {
            h: [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19],
            bloc: [0; 64],
            n: 0,
            longueur: 0,
        }
    }

    fn compresser(&mut self) {
        let mut m = [0u32; 64];
        for i in 0..16 {
            m[i] = u32::from_be_bytes([self.bloc[4 * i], self.bloc[4 * i + 1], self.bloc[4 * i + 2], self.bloc[4 * i + 3]]);
        }
        for i in 16..64 {
            let s0 = m[i - 15].rotate_right(7) ^ m[i - 15].rotate_right(18) ^ (m[i - 15] >> 3);
            let s1 = m[i - 2].rotate_right(17) ^ m[i - 2].rotate_right(19) ^ (m[i - 2] >> 10);
            m[i] = m[i - 16].wrapping_add(s0).wrapping_add(m[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = h.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(m[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            h = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (x, y) in self.h.iter_mut().zip([a, b, c, d, e, f, g, h]) {
            *x = x.wrapping_add(y);
        }
    }

    pub fn ajouter(&mut self, mut donnees: &[u8]) {
        self.longueur += donnees.len() as u64;
        while !donnees.is_empty() {
            let k = (64 - self.n).min(donnees.len());
            self.bloc[self.n..self.n + k].copy_from_slice(&donnees[..k]);
            self.n += k;
            donnees = &donnees[k..];
            if self.n == 64 {
                self.compresser();
                self.n = 0;
            }
        }
    }

    pub fn hex(mut self) -> String {
        let bits = self.longueur.wrapping_mul(8);
        self.bloc[self.n] = 0x80;
        self.n += 1;
        if self.n > 56 {
            self.bloc[self.n..].fill(0);
            self.compresser();
            self.n = 0;
        }
        self.bloc[self.n..56].fill(0);
        self.bloc[56..].copy_from_slice(&bits.to_be_bytes());
        self.compresser();
        self.h.iter().map(|x| format!("{x:08x}")).collect()
    }
}

fn sha256_fichier(p: &Path) -> Result<String, String> {
    let mut f = fs::File::open(p).map_err(|e| format!("{}: {e}", p.display()))?;
    let mut s = Sha256::new();
    let mut t = vec![0u8; 1 << 16];
    loop {
        let n = f.read(&mut t).map_err(|e| format!("{}: {e}", p.display()))?;
        if n == 0 {
            break;
        }
        s.ajouter(&t[..n]);
    }
    Ok(s.hex())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn h(d: &[u8]) -> String {
        let mut s = Sha256::new();
        s.ajouter(d);
        s.hex()
    }

    #[test]
    fn sha256_vecteurs_officiels() {
        assert_eq!(h(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(h(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert_eq!(h(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
            "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
        let mut s = Sha256::new();
        for _ in 0..1000 {
            s.ajouter(&[b'a'; 1000]); // un million de « a », par morceaux
        }
        assert_eq!(s.hex(), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    }

    #[test]
    fn liste_et_url() {
        let l = lire_liste("# commentaire\n\
            ec781bb03f9638d136b24da7c83b4db1652ce767848aa856a30bb87cfdb1abe4|https://www.python.org/ftp/python/3.14.3/python-3.14.3-amd64.zip|python|zip|Doc include\n")
            .unwrap();
        assert_eq!(l.len(), 1);
        assert!(l[0].zip);
        assert_eq!(l[0].exclusions, vec!["Doc", "include"]);
        assert!(lire_liste("00|https://x/y|a|zip").is_err());
        let hx = "0".repeat(64);
        assert!(lire_liste(&format!("{hx}|http://x/y|a|zip")).is_err());
        assert!(lire_liste(&format!("{hx}|https://x/y|..\\a|zip")).is_err());
        assert!(lire_liste(&format!("{hx}|https://x/y|C:\\a|fichier")).is_err());
        assert_eq!(decouper_url("https://files.pythonhosted.org/packages/a.whl").unwrap(),
            ("files.pythonhosted.org".to_string(), "/packages/a.whl".to_string()));
        assert!(decouper_url("https://u@h/x").is_err());
    }

    /// vrai téléchargement (Internet) : FF_LISTE=<...\\app\\telechargements.txt> cargo test -- --ignored
    #[test]
    #[ignore]
    fn telechargement_reel() {
        let liste = std::env::var("FF_LISTE").expect("FF_LISTE = chemin de telechargements.txt");
        let d = std::env::temp_dir().join("ff_test_telechargement");
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(d.join("app")).unwrap();
        fs::copy(&liste, d.join("app").join("telechargements.txt")).unwrap();
        let t = preparer_appli(&d).unwrap().expect("rien téléchargé");
        println!("{t}");
        assert!(d.join("app/python/pythonw.exe").is_file());
        assert!(d.join("app/python/DLLs/_tkinter.pyd").is_file());
        assert!(!d.join("app/python/Doc").exists());
        assert!(d.join("app/python/Lib/site-packages/numpy").is_dir());
        assert!(d.join("app/outils/kfc-parser/kfc-parser.exe").is_file());
        assert!(preparer_appli(&d).unwrap().is_none(), "2e lancement : rien à refaire");
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn sans_liste_rien_a_faire() {
        let d = std::env::temp_dir().join("ff_test_sans_liste");
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(d.join("app")).unwrap();
        assert!(preparer_appli(&d).unwrap().is_none());
        let _ = fs::remove_dir_all(&d);
    }
}
