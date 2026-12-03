#pragma once
#include <cstddef>
#include <cstdint>

namespace ImpactRuntime {
enum class DestructionResult {
    Submitted,
    Rejected,
    Unavailable,
    StaleSession,
    Uncertain,
};

// A read-only capability snapshot. Submission repeats every owner, operation,
// queue and opaque-handle check under the pinned session and original Scene.
bool EntityDestructionAvailable();

// Admits only the registered original destroyEntity callback. Submitted means
// one exact original command was appended, never that deletion has completed.
// No fallback or retry is permitted after Submitted or Uncertain.
DestructionResult SubmitEntityDestruction(std::uint64_t expected_session,
    std::uint32_t entity_handle);

// Flameforger 30/11: retraits par paquets. Up to maximum_destruction_batch
// handles under ONE gate, one original destroyEntity call each, appended to the
// same queue (commands aligned on 8 bytes, as the game does for spawns); each
// command is verified at its offset. results[i] per handle: Submitted, Rejected
// (nothing published for it: handle gone / refused), or not reached (Unavailable).
// Stops at the first Uncertain (session fenced, as the single submission).
inline constexpr std::size_t maximum_destruction_batch = 32;
void SubmitEntityDestructionBatch(std::uint64_t expected_session, std::size_t count,
    const std::uint32_t* entity_handles, DestructionResult* results);
}
