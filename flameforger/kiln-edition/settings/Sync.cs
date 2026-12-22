using System;
using System.Threading;
using Kiln;

/// <summary>Toutes les secondes, sur le fil du jeu : le fichier du mod et la Config de Kiln restent identiques.
/// Au démarrage le fichier fait foi ; ensuite c'est le dernier modifié.</summary>
sealed class Sync<T> : IDisposable where T : class, IEquatable<T>
{
    readonly Func<T?> lire; readonly Action<T> ecrire; readonly Func<T> config; readonly Action<T> appliquer;
    readonly Action<string> journal; readonly Timer minuterie; T? connu; bool enCours, signale, ferme;

    public Sync(ModContext c, Func<T?> lire, Action<T> ecrire, Func<T> config, Action<T> appliquer, Action<string> journal)
    {
        this.lire = lire; this.ecrire = ecrire; this.config = config; this.appliquer = appliquer; this.journal = journal;
        Passe();
        minuterie = new Timer(_ => c.Scheduler.Post(Passe), null, 1000, 1000);
    }

    void Passe()
    {
        if (enCours || ferme) return;
        enCours = true;
        try
        {
            var f = lire();
            if (f is null) return;
            var k = config();
            if (connu is null || !f.Equals(connu)) { if (!f.Equals(k)) appliquer(f); connu = f; }
            else if (!k.Equals(connu)) { ecrire(k); connu = k; }
            signale = false;
        }
        catch (Exception e) { if (!signale) journal(e.Message); signale = true; }
        finally { enCours = false; }
    }

    public void Dispose() { ferme = true; minuterie?.Dispose(); }
}
