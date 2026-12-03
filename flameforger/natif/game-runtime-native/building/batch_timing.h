#pragma once
// Flameforger 30/11 : mesure d'un paquet (poses / retraits) pour comprendre le rythme du jeu :
// nombre de files de commandes du jeu, combien sont libres, durée de l'envoi, moment où chaque objet est confirmé.
// Lu par la DLL (KfcRuntimeBatchTiming) et écrit dans son journal. Aucune influence sur les poses.
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <windows.h>

namespace BatchTiming {
inline std::mutex mutex;
inline char text[1024]{};
inline std::uint64_t queues{}, free_queues{}, busy_commands{};
// 30/11 (2e mesure) : détail de l'envoi, en ms : attente du verrou, garde-fous, file, appels au jeu, vérifications
inline double phases[5]{};
inline double now_ms() {
    LARGE_INTEGER f{}, c{};
    QueryPerformanceFrequency(&f); QueryPerformanceCounter(&c);
    return f.QuadPart ? 1000.0 * static_cast<double>(c.QuadPart) / static_cast<double>(f.QuadPart) : 0.0;
}
inline void reset_phases() { std::scoped_lock lock(mutex); for (auto& p : phases) p = 0; }
inline void add_phase(int k, double ms) { std::scoped_lock lock(mutex); if (k >= 0 && k < 5) phases[k] += ms; }

inline void note_queues(std::uint64_t count, std::uint64_t free, std::uint64_t commands) {
    std::scoped_lock lock(mutex);
    queues = count; free_queues = free; busy_commands = commands;
}

// confirmed[i] = ms après la fin de l'envoi (UINT32_MAX = jamais confirmé)
inline void publish(const char* kind, std::size_t count, std::size_t submitted, std::uint64_t submit_ms,
                    const std::uint32_t* confirmed) {
    std::scoped_lock lock(mutex);
    std::string list;
    for (std::size_t i = 0; i < submitted && list.size() < 700; ++i) {
        if (i) list += ',';
        list += confirmed[i] == UINT32_MAX ? std::string("-") : std::to_string(confirmed[i]);
    }
    std::snprintf(text, sizeof(text), "paquet %s n=%zu envoyes=%zu files=%llu libres=%llu cmd_jeu=%llu envoi=%llums [verrou=%.1f gardes=%.1f file=%.1f appels=%.1f verifs=%.1f] confirmes=[%s]",
        kind, count, submitted, static_cast<unsigned long long>(queues), static_cast<unsigned long long>(free_queues),
        static_cast<unsigned long long>(busy_commands), static_cast<unsigned long long>(submit_ms),
        phases[0], phases[1], phases[2], phases[3], phases[4], list.c_str());
}
}

