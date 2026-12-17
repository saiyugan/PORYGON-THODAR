using System;
using System.Collections.Generic;

namespace Thodar.Core
{
    /// <summary>Fixed reference limits for the demonstration. Configurable values, NOT clinically validated.</summary>
    public sealed class ReferenceLimits
    {
        public double Low;
        public double High;
        public ReferenceLimits(double low, double high) { Low = low; High = high; }
    }

    /// <summary>Patient-specific baseline built from previous observations in the patient's record.</summary>
    public sealed class Baseline
    {
        public double Mean;
        public double Sd;
        public int Observations;
        public string Period;   // human description of the observation window
    }

    /// <summary>A previous observation in the patient's (synthetic) record, e.g. from another hospital.</summary>
    public sealed class RecordObservation
    {
        public DateTime TimeUtc;
        public string Kind;
        public double Value;
        public string Facility;
        public DataSource Source;
    }

    public sealed class Encounter
    {
        public DateTime StartUtc;
        public string Facility;
        public string Type;
        public string Status;
        public string Note;
    }

    /// <summary>
    /// SYNTHETIC demonstration patient. No real person, no real record. The same record id is what the THODAR hospital
    /// dashboard and patient app would use; Unity only displays it and never stores or edits clinical data.
    /// </summary>
    public sealed class PatientProfile
    {
        public string PatientId;
        public string DisplayName;
        public string DemoNote;
        public int AgeYears;
        public string Ward;
        public Encounter Current;
        public readonly List<Encounter> PreviousEncounters = new List<Encounter>();
        public readonly List<string> OpenFollowUps = new List<string>();
        public readonly Dictionary<string, Baseline> Baselines = new Dictionary<string, Baseline>();
        public readonly Dictionary<string, ReferenceLimits> Reference = new Dictionary<string, ReferenceLimits>();
        public readonly List<RecordObservation> History = new List<RecordObservation>();
        /// <summary>Personal band = baseline mean +- PersonalK * SD (then clamped inside the reference limits).</summary>
        public double PersonalK = 3.0;
        public string WristUnitId;
        public string[] RingChannelIds = new string[0];

        /// <summary>The deterministic synthetic patient used by every scenario.</summary>
        public static PatientProfile Demo(DateTime nowUtc)
        {
            var p = new PatientProfile
            {
                PatientId = "THD-DEMO-0001",
                DisplayName = "Meena Sundar",
                DemoNote = "Synthetic demonstration identity (not a real person)",
                AgeYears = 58,
                Ward = "Ward 4B \u00b7 Bed 12",
                WristUnitId = "TWU-DEMO-01",
                RingChannelIds = new[] { "TWU-DEMO-01/R1", "TWU-DEMO-01/R2", "TWU-DEMO-01/R3", "TWU-DEMO-01/R4" },
            };
            p.Current = new Encounter
            {
                StartUtc = nowUtc.Date.AddHours(-20), Facility = "Hospital B (demo)", Type = "Inpatient admission",
                Status = "Admitted \u00b7 monitoring active", Note = "Continuous wearable monitoring ordered (demo)",
            };
            p.PreviousEncounters.Add(new Encounter
            {
                StartUtc = nowUtc.Date.AddDays(-15), Facility = "Hospital A (demo)", Type = "Outpatient review",
                Status = "Closed", Note = "Medication change recorded \u00b7 shared to this record",
            });
            p.PreviousEncounters.Add(new Encounter
            {
                StartUtc = nowUtc.Date.AddDays(-64), Facility = "Hospital A (demo)", Type = "Inpatient stay (3 days)",
                Status = "Closed", Note = "Discharge summary available in THODAR",
            });
            p.OpenFollowUps.Add("Review of home readings requested by Hospital A (open)");

            // Previous observations (deterministic). They form the patient-specific baseline.
            var hr = new[] { 71.0, 74, 69, 73, 76, 70, 72, 75, 68, 73, 71, 74, 72, 70 };
            var sp = new[] { 97.0, 98, 97, 96, 97, 98, 97, 97, 96, 98, 97, 97, 98, 97 };
            for (int i = 0; i < hr.Length; i++)
            {
                var t = nowUtc.Date.AddDays(-15 + i).AddHours(9);
                string fac = i < 6 ? "Hospital A (demo)" : "Home readings (demo)";
                p.History.Add(new RecordObservation { TimeUtc = t, Kind = Kinds.HeartRate, Value = hr[i], Facility = fac, Source = DataSource.Simulated });
                p.History.Add(new RecordObservation { TimeUtc = t, Kind = Kinds.SpO2, Value = sp[i], Facility = fac, Source = DataSource.Simulated });
            }
            p.Baselines[Kinds.HeartRate] = BaselineOf(p.History, Kinds.HeartRate, "previous 15 days (14 observations)");
            p.Baselines[Kinds.SpO2] = BaselineOf(p.History, Kinds.SpO2, "previous 15 days (14 observations)");

            // Demonstration reference limits (configurable; not clinical advice).
            p.Reference[Kinds.HeartRate] = new ReferenceLimits(50, 120);
            p.Reference[Kinds.SpO2] = new ReferenceLimits(92, 100.5);
            p.Reference[Kinds.Temperature] = new ReferenceLimits(35.5, 38.0);
            return p;
        }

        public static Baseline BaselineOf(IEnumerable<RecordObservation> obs, string kind, string period)
        {
            double sum = 0, sum2 = 0; int n = 0;
            foreach (var o in obs) if (o.Kind == kind) { sum += o.Value; sum2 += o.Value * o.Value; n++; }
            if (n == 0) return null;
            double mean = sum / n;
            double var = n > 1 ? Math.Max(0, (sum2 - n * mean * mean) / (n - 1)) : 0;
            return new Baseline { Mean = mean, Sd = Math.Sqrt(var), Observations = n, Period = period };
        }
    }
}
