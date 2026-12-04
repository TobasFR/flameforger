// Flameforger 25/11 : PIÈCES « snapping » (pans de toit, murs-pièces…) lues, posées et retirées EN DIRECT.
//
// Une pièce = voxels (écrits à part) + une BOÎTE gardée par le jeu dans le service « ecs::ServerSnappingSystem »
// (pas une entité ECS). Les boîtes sont rangées par couche (0x148 o ; couche 1 = celle de la sauvegarde), par base
// de 128 × 128 voxels (table de hachage), en blocs de 64 entrées de 24 o : {u32 id, 20 o = entrée de la section
// « snapping » de la sauvegarde}. Fonctions ORIGINALES du jeu appelées (adresses par version : VERSIONS ci-dessous, contrôlées octet
// pour octet avant chaque appel ; exemple 26430625) :
//   0x9629b0 ajout (nouvel id, puis 0x95e730 = changement noté pour l'envoi aux joueurs) ;
//   0x9eb380 retrait par identifiants (même notification).
// Appel sous le verrou de scène de l'autorité locale (comme l'écriture de voxels). Détail : docs/NOTES.md
// « PIÈCES DE TOIT EN DIRECT » (projet enshrouded-ksd).
#include "named-services/named_service_contract.h"
#include "ecs/entity_session.h"
#include "engine-context/lock_scene_access.h"
#include "engine-context/snapping_layout.h"
#include <windows.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <vector>

extern "C" {
struct KfcRuntimeSnappingBox {
    std::uint64_t id;          // (oz << 48) | (ox << 32) | numéro
    std::int32_t position[3];  // coin minimum, voxels absolus
    std::uint8_t raw[20];      // entrée de la sauvegarde (forme, matériau, y, x, z relatifs, taille, orientation, marges)
};
}
static_assert(sizeof(KfcRuntimeSnappingBox) == 40);

namespace {
using NamedServiceImplementation::field;
constexpr const char* Service = "ecs::ServerSnappingSystem";
constexpr std::uint8_t Couche = 1;
struct Garde { std::uintptr_t rva; std::size_t taille; std::uint64_t fnv; };
// 01/12 : une ligne par version du jeu (tools/maj_profil.py retrouve les fonctions après une mise à jour : même code
// hors déplacements d'adresses). La version utilisée = celle dont les 3 empreintes correspondent à l'exe chargé.
struct Version { std::uint32_t build; Garde ajout, retrait, note; };
constexpr Version VERSIONS[] = {
    {26430625, {0x9629b0, 0x517, 0x024fc45f5ecaf697ull}, {0x9eb380, 0x2c8, 0x24476eb1a731c180ull},
     {0x95e730, 0x137, 0x6db241b0cd1b954aull}},
    {27054636, {0x9691c0, 0x517, 0x676e042d9b2f1706ull}, {0x9f1e80, 0x2c8, 0xe03014980ad5a6c8ull},
     {0x964e70, 0x137, 0x53411d0d65ee0093ull}},
    {27063612, {0x969130, 0x517, 0xc14fc31cb5b6d897ull}, {0x9f1df0, 0x2c8, 0x1ebfa6f2a7fd11f8ull},
     {0x964de0, 0x137, 0xd910b4453450ad98ull}},
};

std::mutex verrou;
std::string derniere_raison = "rien";
void raison(const char* texte) { derniere_raison = texte; }

std::uintptr_t image() { return reinterpret_cast<std::uintptr_t>(GetModuleHandleW(nullptr)); }

bool garde_ok(const Garde& g) {
    std::uint64_t h = 0xcbf29ce484222325ull;
    __try {
        const auto* p = reinterpret_cast<const std::uint8_t*>(image() + g.rva);
        for (std::size_t i = 0; i < g.taille; ++i) { h ^= p[i]; h *= 0x100000001b3ull; }
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
    return h == g.fnv;
}
// 04/12 : d'abord la section « flameforgerSnappingLayout » du PROFIL actif (une mise à jour du jeu = un nouveau
// profil JSON, sans recompiler), puis la table VERSIONS (anciens profils sans cette section). Les 3 empreintes sont
// contrôlées dans les deux cas. Seul un résultat trouvé est gardé (le profil peut arriver après un 1er appel).
const Version* version() {
    static std::mutex m;
    static Version depuis_profil{};
    static const Version* trouvee = nullptr;
    std::scoped_lock lock(m);
    if (trouvee) return trouvee;
    EngineContext::SnappingLayout p;
    if (EngineContext::ProfileSnappingLayout(p)) {
        const Version v{p.build, {p.add.rva, p.add.size, p.add.fnv}, {p.remove.rva, p.remove.size, p.remove.fnv},
                        {p.note.rva, p.note.size, p.note.fnv}};
        if (garde_ok(v.ajout) && garde_ok(v.retrait) && garde_ok(v.note)) {
            depuis_profil = v;
            return trouvee = &depuis_profil;
        }
    }
    for (const auto& v : VERSIONS)
        if (garde_ok(v.ajout) && garde_ok(v.retrait) && garde_ok(v.note)) return trouvee = &v;
    return nullptr;
}
bool code_ok() { return version() != nullptr; }

template<class T> bool lire(std::uintptr_t base, std::size_t off, T& v) { return field(base, off, v); }

// Parcourt toutes les boîtes de la couche. f(id, pos, raw) ; false si la structure est incohérente.
template<class F> bool parcourir(std::uintptr_t couche, F&& f) {
    std::uintptr_t bits{}, cles{}, valeurs{}, bases{}, blocs{};
    std::uint64_t cap{};
    std::uint32_t nb_bases{}, pas_base{}, nb_blocs{}, pas_bloc{};
    if (!lire(couche, 0x68, bits) || !lire(couche, 0x70, cap) || !lire(couche, 0x88, cles) ||
        !lire(couche, 0xa0, valeurs) || !lire(couche, 0x8, bases) || !lire(couche, 0x30, nb_bases) ||
        !lire(couche, 0x34, pas_base) || !lire(couche, 0xb8, blocs) || !lire(couche, 0xe0, nb_blocs) ||
        !lire(couche, 0xe4, pas_bloc)) return false;
    if (!cap) return true;  // aucune base
    if (cap > (1u << 16) || (cap & (cap - 1)) || !bits || !cles || !valeurs || pas_base < 0x20 ||
        pas_base > 0x400 || pas_bloc < 0x605 || pas_bloc > 0x800 || nb_bases > (1u << 20) ||
        nb_blocs > (1u << 22)) return false;
    for (std::uint64_t slot = 0; slot < cap; ++slot) {
        std::uint64_t mot{};
        if (!lire(bits, (slot / 64) * 8, mot)) return false;
        if (!(mot >> (slot % 64) & 1)) continue;
        std::uint32_t cle{}; std::uint16_t index{};
        if (!lire(cles, slot * 4, cle) || !lire(valeurs, slot * 2, index)) return false;
        if (!index || index - 1u >= nb_bases) continue;
        const auto base = bases + (index - 1u) * std::uintptr_t{pas_base};
        const std::int32_t ox = cle & 0xffff, oz = cle >> 16;
        std::uint16_t bi{};
        if (!lire(base, 0x1c, bi)) return false;
        for (unsigned tours = 0; bi && tours < 100000; ++tours) {
            if (bi - 1u >= nb_blocs) return false;
            const auto bloc = blocs + (bi - 1u) * std::uintptr_t{pas_bloc};
            std::uint8_t n{};
            if (!lire(bloc, 0x604, n) || n > 0x40) return false;
            for (unsigned i = 0; i < n; ++i) {
                std::uint32_t numero{};
                std::uint8_t raw[20]{};
                if (!lire(bloc, 4 + 24 * i, numero) || !NamedServiceImplementation::copy(raw,
                        reinterpret_cast<const void*>(bloc + 8 + 24 * i), 20)) return false;
                std::uint16_t y{}; std::memcpy(&y, raw + 8, 2);
                const std::int32_t pos[3]{ox * 128 + raw[10], y, oz * 128 + raw[11]};
                const std::uint64_t id = (std::uint64_t(std::uint32_t(oz) & 0xffff) << 48) |
                    (std::uint64_t(std::uint32_t(ox) & 0xffff) << 32) | numero;
                f(id, pos, raw);
            }
            if (!lire(bloc, 0, bi)) return false;
        }
    }
    return true;
}

// Résultats : 1 fait, 2 occupé (réessayer), 3 refusé (arguments), 4 session périmée, 5 indisponible, 6 faute.
struct Acces {
    EcsRuntime::SessionGuard session;
    EngineContext::EcsWriteGuard scene;
    std::uintptr_t systeme{};
};
std::uint32_t ouvrir(Acces& a, std::uint64_t session_attendue, bool ecriture) {
    if (!code_ok()) { raison("code du jeu different (version ?)"); return 5; }
    NamedServiceImplementation::BindingContract contrat;
    try { contrat = NamedServiceImplementation::binding_contract(Service); }
    catch (...) { raison("profil sans services nommes"); return 5; }
    if (!a.session.TryAcquire(session_attendue)) { raison("session perimee ou monde pas pret"); return 4; }
    if (a.session.View().role != EngineContext::EcsRole::LocalAuthority) { raison("pas l'autorite (client d'un serveur ?)"); return 5; }
    if (ecriture && !a.session.WritesAllowed()) { raison("ecritures fermees pour cette session"); return 5; }
    if (!a.scene.TryAcquire(a.session.View()) || !a.scene.Validate()) { raison("scene occupee"); return 2; }
    if (!NamedServiceImplementation::resolve_binding(contrat, a.session.View(), a.systeme) || !a.systeme) {
        raison("service ecs::ServerSnappingSystem introuvable"); return 5;
    }
    std::uint8_t charge{};
    if (!lire(a.systeme, 0x138, charge) || charge != 1) { raison("pieces pas encore chargees"); return 2; }
    return 1;
}

bool chercher(std::uintptr_t couche, std::uint64_t id, bool& trouve) {
    trouve = false;
    return parcourir(couche, [&](std::uint64_t i, const std::int32_t*, const std::uint8_t*) { if (i == id) trouve = true; });
}

using Ajout = std::uint64_t(__fastcall*)(void*, std::uint8_t, const std::int32_t*, const std::uint32_t*,
    const std::int32_t*, const std::int32_t*, std::uint8_t, std::uint32_t, std::uint32_t, std::uint8_t,
    std::uint8_t, const std::uint64_t*);
struct Liste { const std::uint64_t* ids; std::uint64_t nombre; };
using Retrait = bool(__fastcall*)(void*, std::uint8_t, const Liste*);

bool appeler_ajout(std::uintptr_t sys, const std::int32_t pos[3], const std::uint32_t taille[3],
    const std::int32_t interieur[3], const std::int32_t taille_int[3], const std::uint8_t* raw, std::uint64_t& id) {
    std::uint32_t forme{}, materiau{};
    std::memcpy(&forme, raw, 4); std::memcpy(&materiau, raw + 4, 4);
    __try {
        id = reinterpret_cast<Ajout>(image() + version()->ajout.rva)(reinterpret_cast<void*>(sys), Couche, pos, taille,
            interieur, taille_int, raw[15], forme, materiau, raw[19], 0, nullptr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
bool appeler_retrait(std::uintptr_t sys, std::uint64_t id, bool& ok) {
    const Liste liste{&id, 1};
    __try { ok = reinterpret_cast<Retrait>(image() + version()->retrait.rva)(reinterpret_cast<void*>(sys), Couche, &liste); return true; }
    __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
}

extern "C" {
// Boîtes qui touchent [lo, hi[ (voxels). count = nombre total trouvé (les cap premières sont copiées).
__declspec(dllexport) std::uint32_t __cdecl KfcRuntimeSnappingQuery(std::uint64_t session, const std::int32_t* lo,
    const std::int32_t* hi, KfcRuntimeSnappingBox* out, std::size_t cap, std::size_t* count) {
    if (!lo || !hi || !count || (cap && !out)) return 3;
    std::scoped_lock l(verrou);
    try {
        std::scoped_lock op(NamedServiceImplementation::operation_mutex);
        Acces a;
        if (const auto r = ouvrir(a, session, false); r != 1) return r;
        std::size_t n = 0;
        const bool ok = parcourir(a.systeme, [&](std::uint64_t id, const std::int32_t* p, const std::uint8_t* raw) {
            const std::int32_t t[3]{raw[12], raw[13], raw[14]};
            for (int k = 0; k < 3; ++k) if (p[k] + t[k] <= lo[k] || p[k] >= hi[k]) return;
            if (n < cap) { out[n].id = id; std::memcpy(out[n].position, p, 12); std::memcpy(out[n].raw, raw, 20); }
            ++n;
        });
        if (!ok || !a.scene.Validate()) { raison("lecture des pieces incoherente"); return 6; }
        *count = n;
        return 1;
    } catch (...) { raison("exception"); return 6; }
}

// Pose une pièce : position = coin minimum (voxels absolus), raw = entrée de 20 o (sa position est ignorée).
// 1 posée (id), 7 déjà là (même place, forme, taille : id de l'existante), autres codes comme Query, 8 refusée
// par le jeu, 9 incertain (appel interrompu : ne pas réessayer sans relire).
__declspec(dllexport) std::uint32_t __cdecl KfcRuntimeSnappingAdd(std::uint64_t session, const std::int32_t* position,
    const std::uint8_t* raw, std::uint64_t* id) {
    if (!position || !raw || !id) return 3;
    const std::uint32_t taille[3]{raw[12], raw[13], raw[14]};
    const std::int32_t bas[3]{raw[16] & 7, (raw[16] >> 3) & 7, raw[17] & 7};
    const std::int32_t haut[3]{(raw[17] >> 3) & 7, raw[18] & 7, (raw[18] >> 3) & 7};
    if (raw[15] > 3) return 3;
    std::int32_t interieur[3]{}, taille_int[3]{};
    for (int k = 0; k < 3; ++k) {
        if (!taille[k] || position[k] < 0 || position[k] > 0xfffff || (k == 1 && position[k] > 0xffff)) return 3;
        interieur[k] = position[k] + bas[k];
        taille_int[k] = std::int32_t(taille[k]) - bas[k] - haut[k];
        if (taille_int[k] < 0) return 3;
    }
    std::scoped_lock l(verrou);
    try {
        std::scoped_lock op(NamedServiceImplementation::operation_mutex);
        Acces a;
        if (const auto r = ouvrir(a, session, true); r != 1) return r;
        std::uint64_t existante{};
        if (!parcourir(a.systeme, [&](std::uint64_t i, const std::int32_t* p, const std::uint8_t* r) {
                if (p[0] == position[0] && p[1] == position[1] && p[2] == position[2] && !std::memcmp(r, raw, 8) &&
                    !std::memcmp(r + 12, raw + 12, 4)) existante = i; })) { raison("lecture des pieces incoherente"); return 6; }
        if (existante) { *id = existante; return 7; }
        if (!a.scene.Validate()) return 2;
        std::uint64_t nouveau{};
        if (!appeler_ajout(a.systeme, position, taille, interieur, taille_int, raw, nouveau)) {
            a.scene.Release();
            a.session.MarkWriteUncertain("snapping-add-fault");
            raison("faute pendant l'ajout"); return 9;
        }
        if (!nouveau) { raison("ajout refuse par le jeu"); return 8; }
        bool trouve{};
        if (!chercher(a.systeme, nouveau, trouve) || !trouve) { raison("piece introuvable apres ajout"); *id = nouveau; return 9; }
        *id = nouveau;
        return 1;
    } catch (...) { raison("exception"); return 9; }
}

// Retire une pièce par son id : 1 retirée, 7 déjà absente, autres codes comme Add.
__declspec(dllexport) std::uint32_t __cdecl KfcRuntimeSnappingRemove(std::uint64_t session, std::uint64_t id) {
    if (!id) return 3;
    std::scoped_lock l(verrou);
    try {
        std::scoped_lock op(NamedServiceImplementation::operation_mutex);
        Acces a;
        if (const auto r = ouvrir(a, session, true); r != 1) return r;
        bool trouve{};
        if (!chercher(a.systeme, id, trouve)) { raison("lecture des pieces incoherente"); return 6; }
        if (!trouve) return 7;
        if (!a.scene.Validate()) return 2;
        bool ok{};
        if (!appeler_retrait(a.systeme, id, ok)) {
            a.scene.Release();
            a.session.MarkWriteUncertain("snapping-remove-fault");
            raison("faute pendant le retrait"); return 9;
        }
        if (!chercher(a.systeme, id, trouve)) return 9;
        if (trouve) { raison("retrait refuse par le jeu"); return 8; }
        return 1;
    } catch (...) { raison("exception"); return 9; }
}

// Diagnostic : raison du dernier refus + état des 4 premières couches.
__declspec(dllexport) std::size_t __cdecl KfcRuntimeSnappingDescribe(std::uint64_t session, char* buffer, std::size_t capacity) {
    std::string texte;
    {
        std::scoped_lock l(verrou);
        texte = "code=" + std::string(code_ok() ? "ok build " + std::to_string(version()->build) : "DIFFERENT") + " derniere_raison=" + derniere_raison;
        try {
            std::scoped_lock op(NamedServiceImplementation::operation_mutex);
            Acces a;
            const auto r = ouvrir(a, session, false);
            texte += " acces=" + std::to_string(r);
            if (r == 1) for (unsigned c = 0; c < 4; ++c) {
                std::size_t n = 0;
                const bool ok = parcourir(a.systeme + c * 0x148, [&](std::uint64_t, const std::int32_t*, const std::uint8_t*) { ++n; });
                std::uint32_t compte{};
                lire(a.systeme + c * 0x148, 0x13c, compte);
                texte += " couche" + std::to_string(c + 1) + "=" + (ok ? std::to_string(n) : std::string("?")) +
                    "/" + std::to_string(compte);
            }
        } catch (...) { texte += " exception"; }
    }
    if (buffer && capacity) {
        const auto n = std::min(capacity - 1, texte.size());
        std::memcpy(buffer, texte.data(), n); buffer[n] = 0;
    }
    return texte.size();
}
}
