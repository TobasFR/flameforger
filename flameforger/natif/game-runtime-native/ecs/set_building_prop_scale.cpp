#include "ecs/ecs_session_state.h"
#include "ecs/component_operation.h"
#include <cstring>

extern "C" bool __cdecl KfcRuntimeWorldEntitySetScale(std::uint32_t handle, const double* scale) {
    constexpr const char* component = "keen::ecs::CurrentTransform";
    struct NativeTransform {
        std::int64_t position[3]; float rotation[4]; float scale[3]; std::uint32_t padding;
    };
    static_assert(sizeof(NativeTransform) == 0x38);
    if (!handle || !scale || !KfcRuntimeEcsCanWriteComponent(component)) return false;
    std::array<float, 3> requested{};
    for (int axis = 0; axis < 3; ++axis) {
        if (!std::isfinite(scale[axis]) || std::abs(scale[axis]) > std::numeric_limits<float>::max()) return false;
        requested[axis] = static_cast<float>(scale[axis]);
    }
    std::array<std::uint8_t, sizeof(NativeTransform)> before{}, desired{}, mask{};
    if (!KfcRuntimeEcsRead(handle, component, before.data(), before.size())) return false;
    desired = before;
    constexpr auto offset = offsetof(NativeTransform, scale);
    std::memcpy(desired.data() + offset, requested.data(), sizeof(requested));
    std::fill_n(mask.begin() + offset, sizeof(requested), std::uint8_t{1});
    // Reuse the canonical ECS ownership, original scene gates, tracking policy,
    // expected-value comparison and verified rollback. Scale never owns a
    // second memory writer or bypasses tracked-component restrictions.
    return KfcRuntimeEcsCompareExchange(handle, component, before.data(), mask.data(),
        desired.data(), desired.size()) == 1;
}

// Flameforger 22/11 : DÉPLACER un objet existant (même entité : un coffre garde son contenu). Même schéma que
// SetScale (lecture, masque, écriture comparée), mais CurrentTransform est un composant SUIVI : l'écriture passe
// par compare_exchange_tracked (enregistreur d'origine du jeu). rotation nulle (nullptr) = rotation gardée.
// Renvoie 0 refusé, 1 déplacé, 2 conflit (objet bougé entre-temps : réessayer), 3 incertain.
extern "C" std::uint32_t __cdecl KfcRuntimeWorldEntitySetTransform(std::uint32_t handle, const double* position,
                                                                   const double* rotation) {
    constexpr const char* component = "keen::ecs::CurrentTransform";
    struct NativeTransform {
        std::int64_t position[3]; float rotation[4]; float scale[3]; std::uint32_t padding;
    };
    static_assert(sizeof(NativeTransform) == 0x38);
    if (!handle || !position) return 0;
    NativeTransform requested{};
    for (int axis = 0; axis < 3; ++axis) {
        if (!std::isfinite(position[axis])) return 0;
        const auto fixed = std::ldexp(position[axis], 32);
        if (!std::isfinite(fixed) || std::abs(fixed) > 9.0e18) return 0;
        requested.position[axis] = static_cast<std::int64_t>(std::llround(fixed));
    }
    if (rotation) {
        long double norm{};
        for (int index = 0; index < 4; ++index) {
            if (!std::isfinite(rotation[index])) return 0;
            norm += static_cast<long double>(rotation[index]) * rotation[index];
        }
        if (!std::isfinite(norm) || norm < 1e-12L) return 0;
        const auto inverse = 1.0L / std::sqrt(norm);
        for (int index = 0; index < 4; ++index) requested.rotation[index] = static_cast<float>(rotation[index] * inverse);
    }
    std::array<std::uint8_t, sizeof(NativeTransform)> before{}, desired{}, mask{};
    if (!KfcRuntimeEcsRead(handle, component, before.data(), before.size())) return 0;
    desired = before;
    std::memcpy(desired.data() + offsetof(NativeTransform, position), requested.position, sizeof(requested.position));
    std::fill_n(mask.begin() + offsetof(NativeTransform, position), sizeof(requested.position), std::uint8_t{1});
    if (rotation) {
        std::memcpy(desired.data() + offsetof(NativeTransform, rotation), requested.rotation, sizeof(requested.rotation));
        std::fill_n(mask.begin() + offsetof(NativeTransform, rotation), sizeof(requested.rotation), std::uint8_t{1});
    }
    return EcsImplementation::compare_exchange_tracked(handle, component, before.data(), mask.data(),
        desired.data(), desired.size());
}

// Flameforger 23/11 : faire passer le CONTENU d'un coffre dans un autre (déplacement visible en direct = coffre
// neuf posé à la nouvelle place, contenu passé, ancien retiré). Écriture comparée d'un composant SUIVI comme
// SetTransform, mais SEULEMENT pour les composants d'inventaire de cette liste (rien d'autre n'est permis).
// 0 refusé, 1 écrit, 2 conflit (changé entre-temps : relire), 3 incertain.
extern "C" std::uint32_t __cdecl KfcRuntimeEcsCompareExchangeInventory(std::uint32_t handle, const char* name,
    const void* expected, const void* mask, const void* value, std::size_t size) {
    static constexpr const char* permis[] = {
        "keen::ecs::Inventory", "keen::ecs::InventorySetup", "keen::ecs::InventoryEmptyState", "keen::ecs::InventoryLink",
        "keen::ecs::CustomPlayerString"};   // 24/11 : nom donné au coffre en jeu
    if (!handle || !name) return 0;
    bool ok = false;
    for (const auto* p : permis) ok = ok || std::strcmp(p, name) == 0;
    if (!ok) return 0;
    return EcsImplementation::compare_exchange_tracked(handle, name, expected, mask, value, size);
}
