using System;
using System.IO;
using System.Text.Json.Nodes;
using Kiln;

namespace FlameforgerKiln;

public sealed class Reglages
{
    [ConfigKey("copyFurniture"), Comment("Paste also places the plan's furniture and chests.")]
    public bool CopierMeubles { get; set; } = true;
    [ConfigKey("furnitureInGhost"), Comment("The ghost shows furniture and objects, not only blocks.")]
    public bool Objets { get; set; } = true;
    [ConfigKey("takeResourcesFromChests"), Comment("Pasting takes the plan's resources from the base chests.")]
    public bool RetirerRessources { get; set; }
    [ConfigKey("topDownView"), Comment("Top-down view in build mode.")]
    public bool VueDessus { get; set; }
    [ConfigKey("terrainBrush"), Comment("Terrain brush.")]
    public bool PinceauTerrain { get; set; }
}

record Valeurs(bool Meubles, bool Objets, bool Ressources, bool Vue, bool Pinceau);

public sealed class FlameforgerReglages : Mod
{
    Sync<Valeurs>? sync;

    public override void OnLoad()
    {
        var cfg = Config.Register<Reglages>(ConfigKind.Client);
        var jeu = Path.GetDirectoryName(Environment.ProcessPath)!;
        // 3e ligne de menu-jeu.txt : le dossier de l'appli (écrit par l'installation de Flameforger)
        string? Fichier()
        {
            var m = Path.Combine(jeu, "flameforger", "config", "menu-jeu.txt");
            if (!File.Exists(m)) return null;
            var l = File.ReadAllLines(m);
            return l.Length < 3 ? null : Path.Combine(l[2].Trim(), "compagnon", "fantome_reglages.json");
        }
        JsonObject Json(string f) => File.Exists(f) ? JsonNode.Parse(File.ReadAllText(f))!.AsObject() : new JsonObject();
        sync = new Sync<Valeurs>(Context,
            () =>
            {
                if (Fichier() is not { } f) return null;
                var j = Json(f);
                bool B(string c, bool d) => j[c] is JsonNode n ? n.GetValue<bool>() : d;
                return new(B("copier_meubles", true), B("objets", true), B("retirer_ressources", false),
                           B("vue_dessus", false), B("pinceau_terrain", false));
            },
            v =>
            {
                var f = Fichier()!;
                var j = Json(f);
                j["copier_meubles"] = v.Meubles; j["objets"] = v.Objets; j["retirer_ressources"] = v.Ressources;
                j["vue_dessus"] = v.Vue; j["pinceau_terrain"] = v.Pinceau;
                File.WriteAllText(f + ".kiln", j.ToJsonString());
                File.Move(f + ".kiln", f, true);
            },
            () => { var r = cfg.Value; return new(r.CopierMeubles, r.Objets, r.RetirerRessources, r.VueDessus, r.PinceauTerrain); },
            v =>
            {
                var r = cfg.Value;
                r.CopierMeubles = v.Meubles; r.Objets = v.Objets; r.RetirerRessources = v.Ressources;
                r.VueDessus = v.Vue; r.PinceauTerrain = v.Pinceau;
                cfg.Save();
            },
            t => Log.Info("Flameforger settings: " + t));
    }

    public override void OnUnload() => sync?.Dispose();
}
