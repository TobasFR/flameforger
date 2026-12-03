// Flameforger 29/11 : poses par paquets. Same contract as KfcRuntimeWorldEntitySpawn
// (spawn_building_prop.cpp) for each prop, but up to maximum_building_prop_batch props are
// submitted under one gate (SubmitBuildingPropSpawnBatch) and then confirmed together.
#include "abi/runtime_api.h"
#include "building/batch_timing.h"
#include "impact/submit_building_prop_spawn.h"
#include "ecs/entity_session.h"
#include "ecs/read_building_prop.h"
#include <windows.h>
#include <algorithm>
#include <array>
#include <vector>

namespace WorldRuntime {
namespace {
bool confirmed(const ImpactRuntime::BuildingPropSpawnReceipt& receipt, const std::uint64_t* uuid,
               std::uint32_t tracking, std::uint32_t& handle) {
    KfcRuntimePropRecord prop{};
    std::uint8_t marker{};
    if (!EcsRuntime::ResolvePropEntityId(receipt.entity_id, &prop) || prop.entity_id != receipt.entity_id ||
        !prop.entity_handle || prop.item_id != tracking || prop.template_uuid[0] != uuid[0] ||
        prop.template_uuid[1] != uuid[1] ||
        !std::equal(receipt.position.begin(), receipt.position.end(), prop.position) ||
        !std::equal(receipt.rotation.begin(), receipt.rotation.end(), prop.orientation) ||
        !std::all_of(std::begin(prop.scale), std::end(prop.scale), [](float value) { return value == 1.0f; }) ||
        !KfcRuntimeEcsRead(prop.entity_handle, "keen::ecs::DisableRandomLootOnDestroy", &marker, sizeof(marker)))
        return false;
    handle = prop.entity_handle;
    return true;
}
}

// outcomes : 0 posé et retrouvé, 1 pas posé (réessayer), 4 posé mais non retrouvé, 5 monde changé, 6 incertain.
std::uint32_t SpawnEntityBatch(std::uint32_t count, const std::uint64_t* uuids, const double* positions,
                               const double* rotations, const std::uint32_t* trackings, std::uint32_t flags,
                               std::uint32_t* handles, std::uint32_t* outcomes) {
    if (!outcomes || !handles || !count || count > ImpactRuntime::maximum_building_prop_batch) return 0;
    for (std::uint32_t i = 0; i < count; ++i) { outcomes[i] = 1; handles[i] = 0; }
    if (!uuids || !positions || !rotations || !trackings || flags) return 0;
    const auto session = KfcRuntimeWorldSessionId();
    if (!session) return 0;
    std::array<ImpactRuntime::BuildingPropSpawnReceipt, ImpactRuntime::maximum_building_prop_batch> receipts{};
    using Result = ImpactRuntime::BuildingPropSpawnResult;
    auto result = Result::Unavailable;
    std::size_t submitted{};
    const auto t0 = GetTickCount64();
    const auto dispatch_deadline = t0 + 250;
    BatchTiming::reset_phases();
    for (;;) {
        if (KfcRuntimeWorldSessionId() != session) {
            for (std::uint32_t i = 0; i < count; ++i) outcomes[i] = 5;
            return 0;
        }
        submitted = ImpactRuntime::SubmitBuildingPropSpawnBatch(session, count, uuids, positions, rotations,
            trackings, receipts.data(), result);
        // Unavailable with nothing submitted: no original call started -> may retry (as the single spawn).
        if (submitted || result != Result::Unavailable || GetTickCount64() >= dispatch_deadline) break;
        Sleep(2);
    }
    if (submitted < count) {
        const auto rest = result == Result::StaleSession ? 5u : result == Result::Uncertain ? 6u : 1u;
        // the prop where an uncertain outcome happened may or may not exist: 6 ; the following ones were never sent
        outcomes[submitted] = rest;
        for (auto i = submitted + 1; i < count; ++i) outcomes[i] = rest == 6 ? 1 : rest;
    }
    // Confirm the submitted props together (exact EntityId from the original queue, same checks as one spawn).
    // 30/11 : le jeu crée ~5-6 objets / s (16 ≈ 2,9 s) : 2 s + 50 ms / objet était trop juste -> 250 ms / objet
    const auto t_sent = GetTickCount64();
    std::array<std::uint32_t, ImpactRuntime::maximum_building_prop_batch> when;
    when.fill(UINT32_MAX);
    const auto deadline = t_sent + 2000 + 250 * submitted;
    std::size_t open = submitted;
    std::vector<bool> ok(submitted);
    while (open) {
        if (KfcRuntimeWorldSessionId() != session) {
            for (std::size_t i = 0; i < submitted; ++i) if (!ok[i]) outcomes[i] = 5;
            return static_cast<std::uint32_t>(submitted);
        }
        for (std::size_t i = 0; i < submitted; ++i) {
            if (ok[i]) continue;
            std::uint32_t handle{};
            if (confirmed(receipts[i], uuids + 2 * i, trackings[i], handle) && KfcRuntimeWorldSessionId() == session) {
                ok[i] = true; --open;
                when[i] = static_cast<std::uint32_t>(GetTickCount64() - t_sent);
                handles[i] = handle; outcomes[i] = 0;
            }
        }
        if (!open || GetTickCount64() >= deadline) break;
        Sleep(10);
    }
    if (open) {
        for (std::size_t i = 0; i < submitted; ++i) if (!ok[i]) outcomes[i] = 4;
        EcsRuntime::MarkSessionWriteUncertain(session, "native-building-spawn-batch-readback-unconfirmed");
    }
    BatchTiming::publish("poses", count, submitted, t_sent - t0, when.data());
    return static_cast<std::uint32_t>(submitted);
}
}

extern "C" {
std::size_t __cdecl KfcRuntimeBatchTimingText(char* buffer, std::size_t capacity) {
    std::scoped_lock lock(BatchTiming::mutex);
    const auto n = std::strlen(BatchTiming::text);
    if (buffer && capacity) {
        const auto k = n < capacity - 1 ? n : capacity - 1;
        std::memcpy(buffer, BatchTiming::text, k);
        buffer[k] = 0;
    }
    return n;
}
std::uint32_t __cdecl KfcRuntimeWorldEntitySpawnBatch(std::uint32_t count, const std::uint64_t* template_uuids,
    const double* positions, const double* rotations, const std::uint32_t* trackings, std::uint32_t flags,
    std::uint32_t* entity_handles, std::uint32_t* outcomes) {
    return WorldRuntime::SpawnEntityBatch(count, template_uuids, positions, rotations, trackings, flags,
                                          entity_handles, outcomes);
}
}
