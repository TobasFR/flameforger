#include "building/building_request_state.h"
#include "engine-context/world_context_state.h"
#include "impact/submit_entity_destruction.h"
#include "building/batch_timing.h"
#include <algorithm>
#include <array>
#include <vector>

using namespace WorldRuntime::Implementation;

namespace WorldRuntime::Implementation {
bool safe_destroy(NativeDestroy function, void* context, const EngineTransform* transform,
                  const float* bounds, std::uint32_t feedback){
    __try { function(context, transform, bounds, feedback); return true; }
    __except(EXCEPTION_EXECUTE_HANDLER) { return false; }
}

void execute_pending_removal(void* execution_view, void* actor_frame){
    if (!actor_frame) return;
    const auto frame = reinterpret_cast<std::uintptr_t>(actor_frame);
    const auto& layout = KfcRuntimeCompatibility::EnshroudedClient::world_context_layout;
    std::uintptr_t service_view{}, actor_world{};
    std::uintptr_t native_address{}, root{}, remove_queue{}, publish_state{}, publish_commands{};
    std::uint32_t owner{};
    bool success = false;
    if (!read_memory(frame + layout.actor_frame_service_view, &service_view, sizeof(service_view)) || !service_view ||
        !read_memory(service_view + layout.service_view_world, &actor_world, sizeof(actor_world)) || !actor_world)
        return;
    // Match Shroudtopia's ordering: discard preview-world ticks before claiming
    // the request, so a later tick can consume it against the pinned grid world.
    const auto preferred = preferred_voxel_world.load(std::memory_order_acquire);
    if (preferred && actor_world != preferred) return;
    if (InterlockedCompareExchange(&pending_removal.phase, 2, 1) != 1) return;
    if (execution_view &&
        (native_address = frame + layout.placement_context) != 0 &&
        read_memory(native_address, &root, sizeof(root)) && root == reinterpret_cast<std::uintptr_t>(execution_view) &&
        read_memory(native_address + layout.remove_queue, &remove_queue, sizeof(remove_queue)) && remove_queue &&
        read_memory(native_address + layout.publish_state, &publish_state, sizeof(publish_state)) && publish_state &&
        read_memory(native_address + layout.publish_commands, &publish_commands, sizeof(publish_commands)) && publish_commands &&
        read_memory(native_address + layout.owner, &owner, sizeof(owner)) && owner) {
        const auto* operation = find_operation("runtime.world.entity.destroy");
        const auto* finish = find_operation("runtime.world.entity.finish_building");
        if (operation && operation->available && finish && finish->available) {
            const auto base = image_base();
            auto destroy = reinterpret_cast<NativeDestroy>(base + operation->function_rva);
            success = safe_destroy(destroy, reinterpret_cast<void*>(native_address), &pending_removal.transform,
                pending_removal.bounds.minimum, pending_removal.feedback);
            if (success) success = native_finish(reinterpret_cast<void*>(native_address), true);
        }
    }
    pending_removal.success = success;
    pending_removal.thread_id = GetCurrentThreadId();
    pending_removal.actor_world = actor_world;
    pending_removal.remove_queue = remove_queue;
    pending_removal.owner = owner;
    InterlockedExchange(&pending_removal.phase, 3);
}

bool queue_removal(const EngineTransform& transform, const float bounds[6],
                   std::uint32_t tracking, std::uint32_t feedback){
    pending_removal.transform = transform;
    std::copy_n(bounds, 3, pending_removal.bounds.minimum);
    std::copy_n(bounds + 3, 3, pending_removal.bounds.maximum);
    pending_removal.tracking = tracking;
    pending_removal.feedback = feedback;
    pending_removal.success = false;
    pending_removal.thread_id = 0;
    pending_removal.actor_world = 0;
    pending_removal.remove_queue = 0;
    pending_removal.owner = 0;
    InterlockedExchange(&pending_removal.phase, 1);
    const auto deadline = GetTickCount64() + OperationTimeoutMs;
    for (;;) {
        const auto phase = InterlockedCompareExchange(&pending_removal.phase, 0, 0);
        if (phase == 3) {
            const auto success = pending_removal.success;
            return success;
        }
        // Match Shroudtopia: only cancel a request that no native hook has
        // consumed. Once phase 2 is published, let that synchronous operation
        // finish instead of freeing/cancelling state underneath the game.
        if (GetTickCount64() >= deadline &&
            InterlockedCompareExchange(&pending_removal.phase, 0, 1) == 1) return false;
        Sleep(1);
    }
}

bool verify_destroy(const EntityRequest& request, std::size_t previous_matches){
    const auto deadline = GetTickCount64() + 2000;
    do {
        std::size_t current_matches{};
        if (count_spawn_matches(request, current_matches) && current_matches < previous_matches) return true;
        if (GetTickCount64() < deadline) Sleep(10);
    } while (GetTickCount64() < deadline);
    return false;
}

bool matching_prop_handles(const EntityRequest& request, std::vector<std::uint32_t>& handles){
    constexpr double tolerance = 0.01;
    double bounds[6]{};
    for (int axis = 0; axis < 3; ++axis) {
        bounds[axis] = request.position[axis] - tolerance;
        bounds[axis + 3] = request.position[axis] + tolerance;
    }
    const auto count = KfcRuntimeWorldEntityQueryProps(bounds, 0.0, nullptr, 0);
    if (count == SIZE_MAX || count > 1'000'000) return false;
    std::vector<KfcRuntimePropRecord> props(count);
    if (count) {
        const auto actual = KfcRuntimeWorldEntityQueryProps(bounds, 0.0, props.data(), props.size());
        if (actual == SIZE_MAX || actual > props.size()) return false;
        props.resize(actual);
    }
    handles.clear();
    for (const auto& prop : props) {
        if (prop.item_id != request.tracking) continue;
        bool matches = true;
        for (int axis = 0; axis < 3; ++axis) {
            const auto expected = std::ldexp(request.position[axis], 32);
            if (!std::isfinite(expected) || std::abs(static_cast<long double>(prop.position[axis]) - expected) > (1LL << 24)) {
                matches = false;
                break;
            }
        }
        if (matches && prop.entity_handle) handles.push_back(prop.entity_handle);
    }
    return true;
}
}

namespace WorldRuntime {
bool DestroyEntity(const double position[3], const double rotation[4], const float bounds[6],
                   std::uint32_t tracking, std::uint32_t feedback, std::uint32_t* outcome) {
    if (!position || !rotation || !bounds || !tracking || !outcome ||
        !OperationAvailable("runtime.world.entity.destroy") ||
        !OperationAvailable("runtime.world.entity.finish_building")) return false;
    for (int axis = 0; axis < 3; ++axis)
        if (!std::isfinite(bounds[axis]) || !std::isfinite(bounds[axis + 3]) || bounds[axis] > bounds[axis + 3]) return false;
    auto request = std::make_shared<EntityRequest>();
    request->kind = EntityRequest::Kind::Destroy;
    std::copy_n(position, 3, request->position);
    std::copy_n(rotation, 4, request->rotation);
    std::copy_n(bounds, 6, request->bounds);
    request->tracking = tracking;
    request->feedback = feedback;
    std::size_t previous_matches{};
    if (!count_spawn_matches(*request, previous_matches) || !previous_matches) { *outcome = 1; return false; }
    if (!invoke_entity_request(request, outcome)) return false;
    if (verify_destroy(*request, previous_matches)) return true;
    *outcome = 4;
    return false;
}

namespace {
bool destroy_entity_handle_once(std::uint64_t expected_session, std::uint32_t entity_handle, std::uint32_t* outcome) {
    if (!entity_handle || !outcome) return false;
    if (KfcRuntimeWorldSessionId() != expected_session) { *outcome = 5; return false; }
    KfcRuntimePropRecord prop{};
    if (!KfcRuntimeWorldEntityGetTransform(entity_handle, &prop)) {
        *outcome = 1;
        return false;
    }
    KfcRuntimePropRecipe recipe{};
    if (!KfcRuntimeWorldEntityGetPropRecipe(prop.item_id, &recipe)) {
        *outcome = 1;
        return false;
    }
    // 26/11 (Flameforger) : the mutex covers only the submission. Waiting for
    // the game to drain the command (~0.3 s) used to hold it, so parallel
    // removals were serialized. Submission is already gated by operation_mutex
    // and an empty command queue; the wait below reads only this entity.
    ImpactRuntime::DestructionResult submitted;
    {
        std::scoped_lock lock(removal_mutex);
        submitted = expected_session
            ? ImpactRuntime::SubmitEntityDestruction(expected_session, entity_handle)
            : ImpactRuntime::DestructionResult::Unavailable;
    }
    if (submitted == ImpactRuntime::DestructionResult::Submitted) {
        // The original engine owns the queued command. All original Scene and
        // session gates were released before waiting for its normal drain.
        try {
            const auto deadline = GetTickCount64() + 2000;
            do {
                KfcRuntimePropRecord current{};
                const auto status = KfcRuntimeWorldEntityReadTransformForSession(
                    entity_handle, expected_session, &current);
                if (status == 6) { *outcome = 0; return true; }
                if (status == 4) {
                    // Status 4 also covers temporary owner loss. Fence the
                    // published command without needing those owners again.
                    *outcome = EcsRuntime::MarkSessionWriteUncertain(expected_session,
                        "registered-destroy-completion-owner-unavailable") ? 6 : 5;
                    return false;
                }
                if (status == 7) { *outcome = 6; return false; }
                if (GetTickCount64() < deadline) Sleep(10);
            } while (GetTickCount64() < deadline);
            *outcome = EcsRuntime::MarkSessionWriteUncertain(expected_session,
                "registered-destroy-completion-not-confirmed") ? 6 : 5;
            return false;
        } catch (...) {
            EcsRuntime::MarkSessionWriteUncertain(expected_session,
                "registered-destroy-completion-exception");
            *outcome = 6;
            return false;
        }
    }
    *outcome = submitted == ImpactRuntime::DestructionResult::Rejected ||
        submitted == ImpactRuntime::DestructionResult::Unavailable ? 1 :
        submitted == ImpactRuntime::DestructionResult::StaleSession ? 5 : 6;
    return false;
}
}

bool DestroyEntityHandle(std::uint32_t entity_handle, std::uint32_t* outcome) {
    if (!entity_handle || !outcome) return false;
    *outcome = 1;
    const auto session = KfcRuntimeWorldSessionId();
    if (!session) return false;
    const auto dispatch_deadline = GetTickCount64() + 250;
    for (;;) {
        if (KfcRuntimeWorldSessionId() != session) { *outcome = 5; return false; }
        const bool result = destroy_entity_handle_once(session, entity_handle, outcome);
        if (result || *outcome != 1 || GetTickCount64() >= dispatch_deadline) return result;
        // Only a proved rejection before publication may be retried. There is
        // no hook fallback and no original Scene/session guard survives here.
        Sleep(2);
    }
}

// Flameforger 30/11 : retraits par paquets. Envoi groupé (SubmitEntityDestructionBatch), puis attente COMMUNE.
// outcomes : 0 retiré et vérifié, 1 pas envoyé (réessayer), 2 introuvable (déjà parti), 5 monde changé, 6 incertain. Renvoie le nombre envoyé.
std::uint32_t DestroyEntityHandleBatch(std::uint32_t count, const std::uint32_t* handles, std::uint32_t* outcomes) {
    using Result = ImpactRuntime::DestructionResult;
    if (!outcomes || !count || count > ImpactRuntime::maximum_destruction_batch) return 0;
    for (std::uint32_t i = 0; i < count; ++i) outcomes[i] = 1;
    if (!handles) return 0;
    const auto session = KfcRuntimeWorldSessionId();
    if (!session) return 0;
    std::array<Result, ImpactRuntime::maximum_destruction_batch> results{};
    const auto t0 = GetTickCount64();
    const auto dispatch_deadline = t0 + 250;
    BatchTiming::reset_phases();
    for (;;) {
        if (KfcRuntimeWorldSessionId() != session) {
            for (std::uint32_t i = 0; i < count; ++i) outcomes[i] = 5;
            return 0;
        }
        {
            std::scoped_lock lock(removal_mutex);
            ImpactRuntime::SubmitEntityDestructionBatch(session, count, handles, results.data());
        }
        // aucune commande envoyée et rien d'appelé (file pas libre) -> on peut réessayer, comme un retrait seul
        const bool none = std::all_of(results.begin(), results.begin() + count,
            [](Result r) { return r == Result::Unavailable || r == Result::Rejected; });
        const bool busy = results[0] == Result::Unavailable;
        if (!none || !busy || GetTickCount64() >= dispatch_deadline) break;
        Sleep(2);
    }
    const auto t_sent = GetTickCount64();
    std::array<std::uint32_t, ImpactRuntime::maximum_destruction_batch> when;
    when.fill(UINT32_MAX);
    std::uint32_t submitted{};
    std::vector<bool> open(count);
    for (std::uint32_t i = 0; i < count; ++i) {
        switch (results[i]) {
        case Result::Submitted: open[i] = true; ++submitted; break;
        case Result::StaleSession: outcomes[i] = 5; break;
        case Result::Uncertain: outcomes[i] = 6; break;
        case Result::Rejected: {
            // refusé sans rien publier : objet déjà parti (2) ou simplement pas pris (1, réessayer)
            KfcRuntimePropRecord gone{};
            outcomes[i] = KfcRuntimeWorldEntityReadTransformForSession(handles[i], session, &gone) == 6 ? 2 : 1;
            break;
        }
        default: outcomes[i] = 1; break;
        }
    }
    try {
        std::uint32_t waiting = submitted;
        const auto deadline = GetTickCount64() + 2000 + 250ull * submitted;  // 30/11 : marge comme les poses
        while (waiting) {
            for (std::uint32_t i = 0; i < count; ++i) {
                if (!open[i]) continue;
                KfcRuntimePropRecord current{};
                const auto status = KfcRuntimeWorldEntityReadTransformForSession(handles[i], session, &current);
                if (status == 6) {
                    outcomes[i] = 0; open[i] = false; --waiting;
                    when[i] = static_cast<std::uint32_t>(GetTickCount64() - t_sent);
                }
                else if (status == 4 || status == 7) {
                    outcomes[i] = status == 7 || EcsRuntime::MarkSessionWriteUncertain(session,
                        "registered-destroy-batch-owner-unavailable") ? 6 : 5;
                    open[i] = false; --waiting;
                }
            }
            if (!waiting || GetTickCount64() >= deadline) break;
            Sleep(10);
        }
        if (waiting) {
            const auto fenced = EcsRuntime::MarkSessionWriteUncertain(session, "registered-destroy-batch-not-confirmed");
            for (std::uint32_t i = 0; i < count; ++i) if (open[i]) outcomes[i] = fenced ? 6 : 5;
        }
    } catch (...) {
        EcsRuntime::MarkSessionWriteUncertain(session, "registered-destroy-batch-completion-exception");
        for (std::uint32_t i = 0; i < count; ++i) if (open[i]) outcomes[i] = 6;
    }
    {   // confirmés, dans l'ordre des objets envoyés
        std::array<std::uint32_t, ImpactRuntime::maximum_destruction_batch> sent{};
        std::size_t k{};
        for (std::uint32_t i = 0; i < count; ++i) if (results[i] == Result::Submitted) sent[k++] = when[i];
        BatchTiming::publish("retraits", count, k, t_sent - t0, sent.data());
    }
    return submitted;
}
}

extern "C" {
std::uint32_t __cdecl KfcRuntimeWorldEntityDestroyHandleBatch(std::uint32_t count, const std::uint32_t* entity_handles,
    std::uint32_t* outcomes) {
    return WorldRuntime::DestroyEntityHandleBatch(count, entity_handles, outcomes);
}

bool __cdecl KfcRuntimeWorldEntityDestroy(const double* position, const double* rotation,
    const float* bounds, std::uint32_t tracking, std::uint32_t feedback, std::uint32_t* outcome) {
    return WorldRuntime::DestroyEntity(position, rotation, bounds, tracking, feedback, outcome);
}

bool __cdecl KfcRuntimeWorldEntityDestroyHandle(std::uint32_t entity_handle, std::uint32_t* outcome) {
    return WorldRuntime::DestroyEntityHandle(entity_handle, outcome);
}
}

namespace WorldRuntime::Implementation {
bool count_spawn_matches(const EntityRequest& request, std::size_t& matches){
    std::vector<std::uint32_t> handles;
    if (!matching_prop_handles(request, handles)) return false;
    matches = handles.size();
    return true;
}
}
