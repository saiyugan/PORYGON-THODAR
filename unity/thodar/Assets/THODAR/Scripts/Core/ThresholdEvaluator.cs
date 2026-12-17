using System;

namespace Thodar.Core
{
    /// <summary>Effective thresholds for one measurement kind.</summary>
    public sealed class Thresholds
    {
        public double? PersonalLow, PersonalHigh;   // from the patient's baseline, clamped inside the reference limits
        public double? ReferenceLow, ReferenceHigh; // fixed demonstration reference limits
    }

    /// <summary>
    /// Deterministic threshold rules for the demonstration. Two levels:
    ///  - WARNING  : outside the patient's personal band (baseline mean +- k*SD) = deviation from baseline.
    ///  - LIMIT    : outside the configured reference limits.
    /// SAFETY RULE: a personal band may only make alerting EARLIER (tighter). It can never widen beyond the reference
    /// limits, so a personalised threshold can never suppress a reference-limit alert. This is flagging only:
    /// no diagnosis, no prediction, no treatment advice.
    /// </summary>
    public static class ThresholdEvaluator
    {
        public static Thresholds For(PatientProfile p, string kind)
        {
            var t = new Thresholds();
            p.Reference.TryGetValue(kind, out var lim);
            if (lim != null) { t.ReferenceLow = lim.Low; t.ReferenceHigh = lim.High; }
            if (p.Baselines.TryGetValue(kind, out var b) && b != null)
            {
                double sd = Math.Max(b.Sd, MinSd(kind));
                double lo = b.Mean - p.PersonalK * sd, hi = b.Mean + p.PersonalK * sd;
                if (lim != null) { lo = Math.Max(lo, lim.Low); hi = Math.Min(hi, lim.High); }
                if (lo < hi) { t.PersonalLow = lo; t.PersonalHigh = hi; }
            }
            return t;
        }

        /// <summary>Floor on the SD so a very stable history does not alert on normal variation.</summary>
        public static double MinSd(string kind) => kind == Kinds.HeartRate ? 4.0 : kind == Kinds.SpO2 ? 0.8 : 0.2;

        public static (AlertLevel level, string text) Evaluate(Thresholds t, string kind, double value)
        {
            string n = Kinds.Name(kind), u = Kinds.Unit(kind);
            if (t.ReferenceLow.HasValue && value < t.ReferenceLow.Value)
                return (AlertLevel.Limit, $"{n} {Fmt(kind, value)} {u} below the reference limit {Fmt(kind, t.ReferenceLow.Value)} {u}: review");
            if (t.ReferenceHigh.HasValue && value > t.ReferenceHigh.Value)
                return (AlertLevel.Limit, $"{n} {Fmt(kind, value)} {u} above the reference limit {Fmt(kind, t.ReferenceHigh.Value)} {u}: review");
            if (t.PersonalLow.HasValue && value < t.PersonalLow.Value)
                return (AlertLevel.Warning, $"{n} {Fmt(kind, value)} {u} below this patient's baseline band");
            if (t.PersonalHigh.HasValue && value > t.PersonalHigh.Value)
                return (AlertLevel.Warning, $"{n} {Fmt(kind, value)} {u} above this patient's baseline band");
            return (AlertLevel.None, null);
        }

        public static string Fmt(string kind, double v) => kind == Kinds.Temperature ? v.ToString("0.0") : Math.Round(v).ToString("0");
    }
}
