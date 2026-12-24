// généré par gen.py
using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json.Nodes;
using System.Threading;
using Kiln;

namespace FlameforgerKiln;

public enum Language { French, English, German, Spanish, Italian, Polish, PortugueseBrazil, Russian, Ukrainian, Turkish, Japanese, Korean, ChineseSimplified, ChineseTraditional, Thai }

public sealed class CopyPasteSettings
{
    [ConfigKey("furnitureAndObjects"), Comment("Paste also places the plan's furniture and chests.")]
    public bool P0 { get; set; } = true;
    [ConfigKey("takeResourcesFromChests"), Comment("Pasting takes the plan's resources from the base chests; Undo gives them back.")]
    public bool P1 { get; set; } = false;
}

public sealed class GhostSettings
{
    [ConfigKey("opacity"), Comment("Ghost opacity (%)."), Range(10, 100, 5)]
    public int P0 { get; set; } = 60;
}

public sealed class TerrainSettings
{
    [ConfigKey("terrainBrush"), Comment("Adds the Terrain page and its shortcuts.")]
    public bool P0 { get; set; } = false;
}

public sealed class DisplaySettings
{
    [ConfigKey("topDownView"), Comment("Top-down view in build mode.")]
    public bool P0 { get; set; } = false;
    [ConfigKey("language"), Comment("Language of the Flameforger app. Applies the next time the app starts.")]
    public Language P1 { get; set; } = Language.English;
}

public sealed class FeaturesSettings
{
    [ConfigKey("placePlans"), Comment("Plan library and plan ghost.")]
    public bool P0 { get; set; } = true;
    [ConfigKey("copyArea"), Comment("Copy and paste an area.")]
    public bool P1 { get; set; } = true;
    [ConfigKey("moveChest"), Comment("Move a chest or workshop with its contents.")]
    public bool P2 { get; set; } = true;
    [ConfigKey("searchChests"), Comment("Find an item in every chest.")]
    public bool P3 { get; set; } = true;
    [ConfigKey("craftingList"), Comment("Ingredient list over the game.")]
    public bool P4 { get; set; } = true;
    [ConfigKey("trackedItems"), Comment("Tracked items over the game.")]
    public bool P5 { get; set; } = true;
    [ConfigKey("realisticGhost"), Comment("Textured ghost. Turn off to save about 340 MB of memory.")]
    public bool P6 { get; set; } = true;
    [ConfigKey("searchWorkshops"), Comment("Search chests: also look in workshops (inputs and outputs). Applies the next time the app starts.")]
    public bool P7 { get; set; } = false;
}

public sealed class ShortcutsSettings
{
    [ConfigKey("showHideApp"), Comment("Show or hide the app. Applies the next time the app starts.")]
    public string P0 { get; set; } = "F10";
    [ConfigKey("paste"), Comment("Paste. Applies the next time the app starts.")]
    public string P1 { get; set; } = "F8";
    [ConfigKey("undo"), Comment("Undo. Applies the next time the app starts.")]
    public string P2 { get; set; } = "F9";
    [ConfigKey("hidePlan"), Comment("Hide the plan. Applies the next time the app starts.")]
    public string P3 { get; set; } = "F4";
    [ConfigKey("rotate"), Comment("Rotate. Applies the next time the app starts.")]
    public string P4 { get; set; } = "F7";
    [ConfigKey("freeze"), Comment("Freeze the ghost. Applies the next time the app starts.")]
    public string P5 { get; set; } = "F6";
    [ConfigKey("takeChest"), Comment("Take a chest or workshop. Applies the next time the app starts.")]
    public string P6 { get; set; } = "MAJ+X";
    [ConfigKey("placeChest"), Comment("Place a chest or workshop. Applies the next time the app starts.")]
    public string P7 { get; set; } = "MAJ+V";
    [ConfigKey("searchChests"), Comment("Search the chests. Applies the next time the app starts.")]
    public string P8 { get; set; } = "CTRL+F";
    [ConfigKey("craftingList"), Comment("Crafting list. Applies the next time the app starts.")]
    public string P9 { get; set; } = "F3";
    [ConfigKey("shortcutReminder"), Comment("Shortcut reminder. Applies the next time the app starts.")]
    public string P10 { get; set; } = "F2";
}

public sealed class AdvancedOptionsSettings
{
    [ConfigKey("showCopyAsGhost"), Comment("Show the copy as a ghost as soon as the area is found.")]
    public bool P0 { get; set; } = false;
    [ConfigKey("followBuildPreview"), Comment("The plan follows the block you aim at.")]
    public bool P1 { get; set; } = false;
    [ConfigKey("furnitureInGhost"), Comment("The ghost also shows furniture, not only blocks.")]
    public bool P2 { get; set; } = true;
}

public sealed class AdvancedShortcutsSettings
{
    [ConfigKey("blockShortcutsInGame"), Comment("The game does not receive the shortcut keys. Applies the next time the app starts.")]
    public bool P0 { get; set; } = false;
    [ConfigKey("reset"), Comment("Reset the ghost. Applies the next time the app starts.")]
    public string P1 { get; set; } = "F5";
    [ConfigKey("mouseOnList"), Comment("Mouse on the list. Applies the next time the app starts.")]
    public string P2 { get; set; } = "MAJ+F2";
    [ConfigKey("trackedItems"), Comment("Tracked items. Applies the next time the app starts.")]
    public string P3 { get; set; } = "MAJ+F3";
    [ConfigKey("viewHigher"), Comment("Top-down view higher. Applies the next time the app starts.")]
    public string P4 { get; set; } = "PAGE PRÉC.";
    [ConfigKey("viewLower"), Comment("Top-down view lower. Applies the next time the app starts.")]
    public string P5 { get; set; } = "PAGE SUIV.";
}

public sealed class GhostShortcutsSettings
{
    [ConfigKey("left"), Comment("Ghost left. Applies the next time the app starts.")]
    public string P0 { get; set; } = "FLÈCHE GAUCHE";
    [ConfigKey("right"), Comment("Ghost right. Applies the next time the app starts.")]
    public string P1 { get; set; } = "FLÈCHE DROITE";
    [ConfigKey("forward"), Comment("Ghost forward. Applies the next time the app starts.")]
    public string P2 { get; set; } = "FLÈCHE HAUT";
    [ConfigKey("back"), Comment("Ghost back. Applies the next time the app starts.")]
    public string P3 { get; set; } = "FLÈCHE BAS";
    [ConfigKey("up"), Comment("Ghost up. Applies the next time the app starts.")]
    public string P4 { get; set; } = "PAGE PRÉC.";
    [ConfigKey("down"), Comment("Ghost down. Applies the next time the app starts.")]
    public string P5 { get; set; } = "PAGE SUIV.";
    [ConfigKey("changeAnchor"), Comment("Held with the move keys: changes the anchor block. Applies the next time the app starts.")]
    public string P6 { get; set; } = "MAJ";
}

public sealed class TerrainShortcutsSettings
{
    [ConfigKey("terrainMode"), Comment("Terrain mode on or off. Applies the next time the app starts.")]
    public string P0 { get; set; } = "";
    [ConfigKey("apply"), Comment("Apply the tool. Applies the next time the app starts.")]
    public string P1 { get; set; } = "F11";
    [ConfigKey("undo"), Comment("Undo the last stroke. Applies the next time the app starts.")]
    public string P2 { get; set; } = "SUPPR";
    [ConfigKey("previousMaterial"), Comment("Previous material. Applies the next time the app starts.")]
    public string P3 { get; set; } = "ORIGINE";
    [ConfigKey("nextMaterial"), Comment("Next material. Applies the next time the app starts.")]
    public string P4 { get; set; } = "FIN";
    [ConfigKey("previousTool"), Comment("Previous tool. Applies the next time the app starts.")]
    public string P5 { get; set; } = "MAJ+ORIGINE";
    [ConfigKey("nextTool"), Comment("Next tool. Applies the next time the app starts.")]
    public string P6 { get; set; } = "MAJ+FIN";
    [ConfigKey("biggerBrush"), Comment("Bigger brush. Applies the next time the app starts.")]
    public string P7 { get; set; } = "MAJ+PAGE PRÉC.";
    [ConfigKey("smallerBrush"), Comment("Smaller brush. Applies the next time the app starts.")]
    public string P8 { get; set; } = "MAJ+PAGE SUIV.";
}

public sealed class Reglages
{
    [ConfigKey("copyPaste")] public CopyPasteSettings CopyPaste { get; set; } = new();
    [ConfigKey("ghost")] public GhostSettings Ghost { get; set; } = new();
    [ConfigKey("terrain")] public TerrainSettings Terrain { get; set; } = new();
    [ConfigKey("display")] public DisplaySettings Display { get; set; } = new();
    [ConfigKey("features")] public FeaturesSettings Features { get; set; } = new();
    [ConfigKey("shortcuts")] public ShortcutsSettings Shortcuts { get; set; } = new();
    [ConfigKey("advancedOptions")] public AdvancedOptionsSettings AdvancedOptions { get; set; } = new();
    [ConfigKey("advancedShortcuts")] public AdvancedShortcutsSettings AdvancedShortcuts { get; set; } = new();
    [ConfigKey("ghostShortcuts")] public GhostShortcutsSettings GhostShortcuts { get; set; } = new();
    [ConfigKey("terrainShortcuts")] public TerrainShortcutsSettings TerrainShortcuts { get; set; } = new();
}

record Lien(string Fichier, string Cle, Func<JsonNode> Lire, Action<JsonNode> Poser);

/// <summary>Chaque seconde, sur le fil du jeu, réglage par réglage : au démarrage le fichier fait foi ; ensuite c'est le
/// dernier modifié (appli, menu en jeu ou Config de Kiln).</summary>
public sealed class FlameforgerReglages : Mod
{
    static readonly string[] Langues = { "fr", "en", "de", "es", "it", "pl", "pt_br", "ru", "uk", "tr", "ja", "ko", "zh_cn", "zh_tw", "th" };
    Timer? minuterie;
    bool enCours, signale;

    public override void OnLoad()
    {
        var cfg = Config.Register<Reglages>(ConfigKind.Client);
        var c = cfg.Value;
        var jeu = Path.GetDirectoryName(Environment.ProcessPath)!;
        Lien[] liens =
        {
        new("fantome_reglages.json", "copier_meubles", () => JsonValue.Create(c.CopyPaste.P0), v => c.CopyPaste.P0 = v.GetValue<bool>()),
        new("fantome_reglages.json", "retirer_ressources", () => JsonValue.Create(c.CopyPaste.P1), v => c.CopyPaste.P1 = v.GetValue<bool>()),
        new("fantome_reglages.json", "opacite", () => JsonValue.Create(c.Ghost.P0), v => c.Ghost.P0 = Math.Clamp((int)Math.Round(v.GetValue<double>()), 10, 100)),
        new("fantome_reglages.json", "pinceau_terrain", () => JsonValue.Create(c.Terrain.P0), v => c.Terrain.P0 = v.GetValue<bool>()),
        new("fantome_reglages.json", "vue_dessus", () => JsonValue.Create(c.Display.P0), v => c.Display.P0 = v.GetValue<bool>()),
        new("langue.json", "langue", () => JsonValue.Create(Langues[(int)c.Display.P1]), v => c.Display.P1 = (Language)Math.Max(0, Array.IndexOf(Langues, v.GetValue<string>()))),
        new("fonctions.json", "plans", () => JsonValue.Create(c.Features.P0), v => c.Features.P0 = v.GetValue<bool>()),
        new("fonctions.json", "zone", () => JsonValue.Create(c.Features.P1), v => c.Features.P1 = v.GetValue<bool>()),
        new("fonctions.json", "coffre_deplacer", () => JsonValue.Create(c.Features.P2), v => c.Features.P2 = v.GetValue<bool>()),
        new("fonctions.json", "chercher", () => JsonValue.Create(c.Features.P3), v => c.Features.P3 = v.GetValue<bool>()),
        new("fonctions.json", "fabrication", () => JsonValue.Create(c.Features.P4), v => c.Features.P4 = v.GetValue<bool>()),
        new("fonctions.json", "suivis", () => JsonValue.Create(c.Features.P5), v => c.Features.P5 = v.GetValue<bool>()),
        new("fonctions.json", "fantome_realiste", () => JsonValue.Create(c.Features.P6), v => c.Features.P6 = v.GetValue<bool>()),
        new("fantome_reglages.json", "chercher_ateliers", () => JsonValue.Create(c.Features.P7), v => c.Features.P7 = v.GetValue<bool>()),
        new("menu_jeu.json", "touche_menu_appli", () => JsonValue.Create(c.Shortcuts.P0.Trim()), v => c.Shortcuts.P0 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_coller", () => JsonValue.Create(c.Shortcuts.P1.Trim()), v => c.Shortcuts.P1 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_annuler", () => JsonValue.Create(c.Shortcuts.P2.Trim()), v => c.Shortcuts.P2 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_masquer", () => JsonValue.Create(c.Shortcuts.P3.Trim()), v => c.Shortcuts.P3 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_tourner", () => JsonValue.Create(c.Shortcuts.P4.Trim()), v => c.Shortcuts.P4 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_figer", () => JsonValue.Create(c.Shortcuts.P5.Trim()), v => c.Shortcuts.P5 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_prendre_coffre", () => JsonValue.Create(c.Shortcuts.P6.Trim()), v => c.Shortcuts.P6 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_poser_coffre", () => JsonValue.Create(c.Shortcuts.P7.Trim()), v => c.Shortcuts.P7 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_coffres", () => JsonValue.Create(c.Shortcuts.P8.Trim()), v => c.Shortcuts.P8 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_fabrication", () => JsonValue.Create(c.Shortcuts.P9.Trim()), v => c.Shortcuts.P9 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_aide", () => JsonValue.Create(c.Shortcuts.P10.Trim()), v => c.Shortcuts.P10 = v.GetValue<string>()),
        new("fantome_reglages.json", "copie_fantome", () => JsonValue.Create(c.AdvancedOptions.P0), v => c.AdvancedOptions.P0 = v.GetValue<bool>()),
        new("fantome_reglages.json", "suivre_apercu", () => JsonValue.Create(c.AdvancedOptions.P1), v => c.AdvancedOptions.P1 = v.GetValue<bool>()),
        new("fantome_reglages.json", "objets", () => JsonValue.Create(c.AdvancedOptions.P2), v => c.AdvancedOptions.P2 = v.GetValue<bool>()),
        new("menu_jeu.json", "bloquer_touches_jeu", () => JsonValue.Create(c.AdvancedShortcuts.P0), v => c.AdvancedShortcuts.P0 = v.GetValue<bool>()),
        new("menu_jeu.json", "touche_zero", () => JsonValue.Create(c.AdvancedShortcuts.P1.Trim()), v => c.AdvancedShortcuts.P1 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_souris_liste", () => JsonValue.Create(c.AdvancedShortcuts.P2.Trim()), v => c.AdvancedShortcuts.P2 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_suivis", () => JsonValue.Create(c.AdvancedShortcuts.P3.Trim()), v => c.AdvancedShortcuts.P3 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_vue_haut", () => JsonValue.Create(c.AdvancedShortcuts.P4.Trim()), v => c.AdvancedShortcuts.P4 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_vue_bas", () => JsonValue.Create(c.AdvancedShortcuts.P5.Trim()), v => c.AdvancedShortcuts.P5 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_gauche", () => JsonValue.Create(c.GhostShortcuts.P0.Trim()), v => c.GhostShortcuts.P0 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_droite", () => JsonValue.Create(c.GhostShortcuts.P1.Trim()), v => c.GhostShortcuts.P1 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_avant", () => JsonValue.Create(c.GhostShortcuts.P2.Trim()), v => c.GhostShortcuts.P2 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_arriere", () => JsonValue.Create(c.GhostShortcuts.P3.Trim()), v => c.GhostShortcuts.P3 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_monter", () => JsonValue.Create(c.GhostShortcuts.P4.Trim()), v => c.GhostShortcuts.P4 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_descendre", () => JsonValue.Create(c.GhostShortcuts.P5.Trim()), v => c.GhostShortcuts.P5 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_f_accroche", () => JsonValue.Create(c.GhostShortcuts.P6.Trim()), v => c.GhostShortcuts.P6 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_terrain", () => JsonValue.Create(c.TerrainShortcuts.P0.Trim()), v => c.TerrainShortcuts.P0 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_appliquer", () => JsonValue.Create(c.TerrainShortcuts.P1.Trim()), v => c.TerrainShortcuts.P1 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_annuler", () => JsonValue.Create(c.TerrainShortcuts.P2.Trim()), v => c.TerrainShortcuts.P2 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_mat_prec", () => JsonValue.Create(c.TerrainShortcuts.P3.Trim()), v => c.TerrainShortcuts.P3 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_mat_suiv", () => JsonValue.Create(c.TerrainShortcuts.P4.Trim()), v => c.TerrainShortcuts.P4 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_outil_prec", () => JsonValue.Create(c.TerrainShortcuts.P5.Trim()), v => c.TerrainShortcuts.P5 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_outil_suiv", () => JsonValue.Create(c.TerrainShortcuts.P6.Trim()), v => c.TerrainShortcuts.P6 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_plus", () => JsonValue.Create(c.TerrainShortcuts.P7.Trim()), v => c.TerrainShortcuts.P7 = v.GetValue<string>()),
        new("menu_jeu.json", "touche_t_moins", () => JsonValue.Create(c.TerrainShortcuts.P8.Trim()), v => c.TerrainShortcuts.P8 = v.GetValue<string>()),
        };
        var connu = new string?[liens.Length];

        // 3e ligne de menu-jeu.txt : le dossier de l'appli (écrit par l'installation de Flameforger)
        string? Dossier()
        {
            var m = Path.Combine(jeu, "flameforger", "config", "menu-jeu.txt");
            // zip des joueurs : pas de menu-jeu.txt, l'appli est dans flameforger\app
            var app = Path.Combine(jeu, "flameforger", "app", "compagnon");
            if (!File.Exists(m)) return Directory.Exists(app) ? app : null;
            var l = File.ReadAllLines(m);
            return l.Length < 3 ? null : Path.Combine(l[2].Trim(), "compagnon");
        }

        void Passe()
        {
            if (enCours) return;
            enCours = true;
            try
            {
                if (Dossier() is not { } d) return;
                var fichiers = new Dictionary<string, JsonObject>();
                var changes = new HashSet<string>();
                JsonObject Json(string n)
                {
                    if (fichiers.TryGetValue(n, out var j)) return j;
                    var f = Path.Combine(d, n);
                    return fichiers[n] = File.Exists(f) ? JsonNode.Parse(File.ReadAllText(f))!.AsObject() : new JsonObject();
                }
                var sauver = false;
                for (var i = 0; i < liens.Length; i++)
                {
                    var l = liens[i];
                    var fichier = Json(l.Fichier)[l.Cle]?.ToJsonString();
                    var ici = l.Lire().ToJsonString();
                    if (connu[i] is null || (fichier ?? "") != connu[i])
                    {
                        // absent du fichier : la valeur de la Config reste, sans rien écrire
                        if (fichier is not null && fichier != ici) { l.Poser(JsonNode.Parse(fichier)!); sauver = true; }
                        connu[i] = fichier ?? "";
                        if (fichier is null) connu[i] = "";
                        if (fichier is null) attente[i] ??= ici;
                    }
                    else if (ici != (connu[i] == "" ? attente[i] : connu[i]))
                    {
                        Json(l.Fichier)[l.Cle] = JsonNode.Parse(ici);
                        changes.Add(l.Fichier);
                        connu[i] = ici;
                    }
                }
                foreach (var n in changes)
                {
                    var f = Path.Combine(d, n);
                    File.WriteAllText(f + ".kiln", fichiers[n].ToJsonString());
                    File.Move(f + ".kiln", f, true);
                }
                if (sauver) cfg.Save();
                signale = false;
            }
            catch (Exception e) { if (!signale) Log.Info("Flameforger settings: " + e.Message); signale = true; }
            finally { enCours = false; }
        }

        attente = new string?[liens.Length];
        Log.Info($"Flameforger settings: {liens.Length} settings registered, app folder {Dossier() ?? "not found"}");
        Passe();
        var contexte = Context;
        minuterie = new Timer(_ => contexte.Scheduler.Post(Passe), null, 1000, 1000);
    }

    string?[] attente = Array.Empty<string?>();

    public override void OnUnload() => minuterie?.Dispose();
}
