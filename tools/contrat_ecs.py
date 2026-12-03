r"""Fabrique le « contrat ECS » de Flameforger léger : la liste (nom, taille) des types
keen::ecs:: du jeu, lue dans kfc/bin/reflection_data.json (extrait par kfc-parser,
outil à part, jamais livré). À refaire après chaque mise à jour du jeu :
    kfc\bin\kfc-parser.exe extract-types -g "<dossier du jeu>"   (écrit kfc\bin\reflection_data.json)
    py tools/contrat_ecs.py
Sortie : flameforger/paquet/flameforger/runtime/ecs-contrat.txt (« nom<TAB>taille »)."""
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SOURCE = RACINE / "kfc" / "bin" / "reflection_data.json"
SORTIE = RACINE / "flameforger" / "paquet" / "flameforger" / "runtime" / "ecs-contrat.txt"


def main():
    d = json.loads(SOURCE.read_text(encoding="utf-8"))
    lignes = sorted({(t["qualifiedName"], t["size"]) for t in d["types"]
                     if t["size"] > 0 and t["qualifiedName"].startswith("keen::ecs::")})
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text("".join(f"{n}\t{s}\n" for n, s in lignes), encoding="utf-8", newline="\n")
    print(f"{len(lignes)} composants (jeu {d['version'].split('|')[0]}) -> {SORTIE}")


if __name__ == "__main__":
    main()
