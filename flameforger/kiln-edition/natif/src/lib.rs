//! Kiln appelle kiln_native_init (phase early, hors du verrou du chargeur) : on charge le chargeur de Flameforger posé
//! à côté du jeu et on attend la fin de sa préparation. Compte rendu : <jeu>\flameforger-kiln.log.
use std::ffi::c_void;
use std::io::Write;
use std::os::windows::ffi::OsStrExt;

#[link(name = "kernel32")]
unsafe extern "system" {
    fn LoadLibraryW(nom: *const u16) -> *mut c_void;
    fn GetProcAddress(module: *mut c_void, nom: *const u8) -> *mut c_void;
}

/// Retour attendu par Kiln : 0 = prêt, 1 = échec.
#[unsafe(no_mangle)]
pub extern "C" fn kiln_native_init(_contexte: *const c_void) -> i32 {
    let Some(jeu) = std::env::current_exe().ok().and_then(|e| e.parent().map(|p| p.to_path_buf())) else { return 1 };
    let journal = |t: &str| {
        if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(jeu.join("flameforger-kiln.log")) {
            let _ = writeln!(f, "{t}");
        }
    };
    if jeu.join("winmm.dll").exists() && jeu.join("flameforger").is_dir() {
        journal("winmm.dll est encore à côté du jeu (édition normale) : rien n'est chargé deux fois.");
        return 1;
    }
    let chemin: Vec<u16> = jeu.join("flameforger-chargeur.dll").as_os_str().encode_wide().chain([0]).collect();
    let module = unsafe { LoadLibraryW(chemin.as_ptr()) };
    if module.is_null() {
        journal("flameforger-chargeur.dll introuvable ou illisible.");
        return 1;
    }
    let f = unsafe { GetProcAddress(module, c"FlameforgerStartKiln".as_ptr().cast()) };
    if f.is_null() {
        journal("flameforger-chargeur.dll : version sans l'entrée Kiln.");
        return 1;
    }
    let demarrer: unsafe extern "C" fn(u32) -> i32 = unsafe { std::mem::transmute(f) };
    let ok = unsafe { demarrer(120_000) } != 0;
    journal(if ok { "Flameforger démarré." } else { "Flameforger n'a pas démarré : voir flameforger\\logs." });
    if ok { 0 } else { 1 }
}
