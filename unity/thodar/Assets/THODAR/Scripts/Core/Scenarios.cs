using System;
using System.Collections.Generic;

namespace Thodar.Core
{
    public enum ScenarioId { Guided = 0, Normal = 1, Abnormal = 2, Disconnection = 3, MissingData = 4, Reconnection = 5 }

    public sealed class ScenarioInfo
    {
        public ScenarioId Id;
        public string Title;
        public string Summary;
        public double Duration;
        public (double t, string caption)[] Steps;
    }

    public static class ScenarioCatalog
    {
        public const double ScenarioLength = 60.0;

        public static readonly ScenarioInfo[] All =
        {
            new ScenarioInfo { Id = ScenarioId.Normal, Title = "1 \u00b7 Normal operation", Duration = ScenarioLength,
                Summary = "Patient and wrist unit associated, four ring channels usable, normal simulated readings, data transmission active.",
                Steps = new[] { (0.0, "All devices connected; readings within this patient's baseline band") } },
            new ScenarioInfo { Id = ScenarioId.Abnormal, Title = "2 \u00b7 Abnormal measurement", Duration = ScenarioLength,
                Summary = "Simulated heart rate rises past the patient's baseline band (warning) and then past the reference limit (limit alert), then settles.",
                Steps = new[] { (0.0, "Normal"), (15.0, "Simulated heart rate rising"), (32.0, "Above the reference limit"), (42.0, "Settling") } },
            new ScenarioInfo { Id = ScenarioId.Disconnection, Title = "3 \u00b7 Device disconnection", Duration = ScenarioLength,
                Summary = "Ring channel 4 drops out (3 channels remain), then the wrist unit disconnects: values become STALE, never shown as live.",
                Steps = new[] { (0.0, "Normal"), (15.0, "Ring channel 4 (little finger) disconnected"), (30.0, "Wrist unit disconnected") } },
            new ScenarioInfo { Id = ScenarioId.MissingData, Title = "4 \u00b7 Missing data", Duration = ScenarioLength,
                Summary = "Devices stay connected but the signal is insufficient: SpO\u2082, then heart rate, become UNAVAILABLE. Nothing is filled in.",
                Steps = new[] { (0.0, "Normal"), (12.0, "SpO\u2082 not computed (signal below requirement)"), (25.0, "All channels low quality: heart rate unavailable"), (45.0, "Signal recovered") } },
            new ScenarioInfo { Id = ScenarioId.Reconnection, Title = "5 \u00b7 Reconnection", Duration = ScenarioLength,
                Summary = "The wrist unit disconnects, reconnects, and new readings arrive. The disconnection stays in the timeline.",
                Steps = new[] { (0.0, "Normal"), (10.0, "Wrist unit disconnected"), (25.0, "Reconnecting"), (30.0, "Connected: new readings") } },
        };

        public static ScenarioInfo Guided => new ScenarioInfo
        {
            Id = ScenarioId.Guided, Title = "Guided demo (1 \u2192 5)", Duration = ScenarioLength * 5,
            Summary = "All five scenarios in order, with continuous history.", Steps = new (double, string)[0],
        };

        public static ScenarioInfo Get(ScenarioId id)
        {
            if (id == ScenarioId.Guided) return Guided;
            foreach (var s in All) if (s.Id == id) return s;
            throw new ArgumentException("unknown scenario " + id);
        }

        /// <summary>Caption active at time t of a scenario (Guided: of the current part).</summary>
        public static string CaptionAt(ScenarioId id, double t)
        {
            if (id == ScenarioId.Guided)
            {
                int k = Math.Min(4, Math.Max(0, (int)Math.Floor(t / ScenarioLength)));
                var part = All[k];
                return part.Title + " \u2014 " + CaptionAt(part.Id, t - k * ScenarioLength);
            }
            var s = Get(id);
            string c = s.Steps[0].caption;
            foreach (var st in s.Steps) if (t >= st.t) c = st.caption;
            return c;
        }
    }

    /// <summary>
    /// Deterministic SIMULATED data for the five demonstration scenarios. No randomness: the same t always gives the
    /// same values, so the demo is repeatable. Readings are a fused wearable estimate reported by the wrist unit; the
    /// four rings are reported as sensing channels (availability + signal quality) only. No parameter is assigned to a
    /// specific finger: that mapping is not confirmed by the hardware team.
    /// </summary>
    public sealed class SyntheticScenarioSource : IMeasurementSource
    {
        public const double RingQualityMin = 0.5;
        private readonly ScenarioId _id;
        private readonly PatientProfile _p;
        private readonly DateTime _start;

        public SyntheticScenarioSource(ScenarioId id, PatientProfile patient, DateTime startUtc)
        {
            _id = id; _p = patient; _start = startUtc;
        }

        public string Name => "Synthetic demonstration (" + ScenarioCatalog.Get(_id).Title + ")";
        public DataSource Provenance => DataSource.Simulated;
        public double DurationSeconds => ScenarioCatalog.Get(_id).Duration;

        private struct State
        {
            public LinkState wrist;
            public double wristLostAt;        // local time the wrist unit link was lost (for last transmission)
            public LinkState[] ring;
            public double[] quality;          // NaN = not reported
            public double? hr, spo2;
            public string hrNote, spo2Note;
        }

        public SourceSample Sample(double t)
        {
            var s = new SourceSample { TimeUtc = _start.AddSeconds(t), Provenance = DataSource.Simulated, ScenarioLabel = ScenarioCatalog.CaptionAt(_id, t) };
            ScenarioId part = _id; double local = t, offset = 0;
            if (_id == ScenarioId.Guided)
            {
                int k = Math.Min(4, Math.Max(0, (int)Math.Floor(t / ScenarioCatalog.ScenarioLength)));
                part = ScenarioCatalog.All[k].Id; offset = k * ScenarioCatalog.ScenarioLength; local = t - offset;
            }
            var st = StateOf(part, local, t);

            bool wristOn = st.wrist == LinkState.Connected;
            DateTime? lastTx = wristOn ? s.TimeUtc : _start.AddSeconds(offset + st.wristLostAt);
            s.Devices.Add(new DeviceReport { DeviceId = _p.WristUnitId, Kind = DeviceKind.WristUnit, Label = "Wrist processing unit", Link = st.wrist, LastTransmissionUtc = lastTx });
            string[] fingers = { "index", "middle", "ring", "little" };
            for (int i = 0; i < 4; i++)
            {
                var link = wristOn ? st.ring[i] : LinkState.NoData;   // rings report only through the wrist unit
                double? q = wristOn && link == LinkState.Connected && !double.IsNaN(st.quality[i]) ? Math.Round(st.quality[i], 2) : (double?)null;
                s.Devices.Add(new DeviceReport
                {
                    DeviceId = _p.RingChannelIds[i], Kind = DeviceKind.RingChannel, Label = "Ring channel " + (i + 1) + " (" + fingers[i] + ")",
                    Link = link, LastTransmissionUtc = wristOn && link == LinkState.Connected ? s.TimeUtc : (DateTime?)null, SignalQuality = q,
                });
            }
            if (wristOn)
            {
                s.Readings.Add(new RawReading { Kind = Kinds.HeartRate, Value = st.hr, TimestampUtc = s.TimeUtc, DeviceId = _p.WristUnitId, Note = st.hrNote });
                s.Readings.Add(new RawReading { Kind = Kinds.SpO2, Value = st.spo2, TimestampUtc = s.TimeUtc, DeviceId = _p.WristUnitId, Note = st.spo2Note });
                s.Readings.Add(new RawReading { Kind = Kinds.Temperature, Value = null, TimestampUtc = s.TimeUtc, DeviceId = _p.WristUnitId, Note = "No temperature sensor confirmed for this wearable" });
            }
            return s;
        }

        // Smooth deterministic variation (global time g keeps the Guided demo continuous).
        public static double BaseHr(double g) => 72 + 2.2 * Math.Sin(2 * Math.PI * g / 23.0) + 1.1 * Math.Sin(2 * Math.PI * g / 7.3 + 1.0);
        public static double BaseSpo2(double g) => 97.2 + 0.45 * Math.Sin(2 * Math.PI * g / 31.0);
        public static double BaseQuality(double g, int ch) => 0.86 + 0.06 * Math.Sin(2 * Math.PI * g / 17.0 + ch * 1.3);

        private static State StateOf(ScenarioId id, double t, double g)
        {
            var st = new State
            {
                wrist = LinkState.Connected, wristLostAt = 0,
                ring = new[] { LinkState.Connected, LinkState.Connected, LinkState.Connected, LinkState.Connected },
                quality = new double[4],
                hr = Math.Round(BaseHr(g)), spo2 = Math.Round(BaseSpo2(g)),
            };
            for (int i = 0; i < 4; i++) st.quality[i] = BaseQuality(g, i);

            switch (id)
            {
                case ScenarioId.Abnormal:
                {
                    double add = t < 15 ? 0 : t < 35 ? 54 * (t - 15) / 20 : t < 42 ? 54 : t < 55 ? 54 - 48 * (t - 42) / 13 : 6;
                    st.hr = Math.Round(BaseHr(g) + add);
                    break;
                }
                case ScenarioId.Disconnection:
                    if (t >= 15) { st.ring[3] = LinkState.Disconnected; st.quality[3] = double.NaN; }
                    if (t >= 30) { st.wrist = LinkState.Disconnected; st.wristLostAt = 30; }
                    break;
                case ScenarioId.MissingData:
                    if (t >= 12 && t < 45) { st.spo2 = null; st.spo2Note = "SpO\u2082 not computed: signal below requirement (simulated)"; }
                    if (t >= 25 && t < 40)
                    {
                        for (int i = 0; i < 4; i++) st.quality[i] = 0.32 + 0.04 * i;
                        st.hr = null; st.hrNote = "Heart rate not computed: fewer than 2 usable ring channels (simulated)";
                    }
                    break;
                case ScenarioId.Reconnection:
                    if (t >= 10 && t < 25) { st.wrist = LinkState.Disconnected; st.wristLostAt = 10; }
                    else if (t >= 25 && t < 30) { st.wrist = LinkState.Reconnecting; st.wristLostAt = 10; }
                    break;
            }
            return st;
        }
    }
}
