namespace Thodar.Core
{
    /// <summary>
    /// The only way data enters the Unity digital twin. Implementations:
    ///  - SyntheticScenarioSource (this prototype): deterministic SIMULATED demo data.
    ///  - Future: a replay source (RECORDED), a backend source (whatever the THODAR backend confirms), and a hardware
    ///    source (MEASURED, only for a confirmed physical sensor). See Docs/THODAR_Unity_Integration_Contract.md.
    /// A source reports what it has; the MonitorEngine applies staleness, availability, thresholds and events, so every
    /// source is treated by the same rules.
    /// </summary>
    public interface IMeasurementSource
    {
        string Name { get; }
        DataSource Provenance { get; }
        /// <summary>Deterministic sample at <paramref name="t"/> seconds after the source's start.</summary>
        SourceSample Sample(double t);
        double DurationSeconds { get; }
    }
}
