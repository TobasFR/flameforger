#pragma once
// Flameforger 04/12 : adresses des fonctions du jeu pour les PIÈCES DE TOIT lues dans le PROFIL (section
// « flameforgerSnappingLayout »), pour qu'une mise à jour du jeu ne demande plus qu'un nouveau profil JSON (sans
// recompiler la DLL). Les empreintes (FNV-1a 64 bits du code) restent contrôlées avant chaque appel
// (ecs/snapping_boxes.cpp). Absente ou invalide : repli sur la table VERSIONS de snapping_boxes.cpp.
#include <cstddef>
#include <cstdint>

namespace EngineContext {
struct SnappingGuard { std::uintptr_t rva{}; std::size_t size{}; std::uint64_t fnv{}; };
struct SnappingLayout { std::uint32_t build{}; SnappingGuard add, remove, note; };
// true + layout si le profil actif en fournit une valide
bool ProfileSnappingLayout(SnappingLayout& layout);
}
