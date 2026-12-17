using System;
using System.Collections.Generic;
using System.Linq;
using Thodar.Core;

namespace Thodar.Records
{
    public enum ReportCompletion { Complete, Incomplete }

    public sealed class MeasurementSummary
    {
        public string Kind, Name, Unit;
        public int Readings, Expected;
        public double CoveragePct;
        public double? Min, Max, Mean, First, Last;
        public DateTime? FirstUtc, LastUtc, MinUtc, MaxUtc;
        public string Trend;                      // "rising", "falling", "stable" or "not enough data"
        public string Source;                     // SIMULATED etc.
        public readonly List<(DateTime t, double v)> Samples = new List<(DateTime, double)>();   // every 5 min, for the detail view
    }

    public sealed class Gap { public DateTime StartUtc, EndUtc; public string Kind, Reason; public double Minutes => (EndUtc - StartUtc).TotalMinutes; }

    public sealed class PatientEvent
    {
        public DateTime TimeUtc;
        public string Kind;          // "medication-taken", "medication-missed", "symptom"
        public string Text, Source;  // Source: "patient-reported" etc.
    }

    /// <summary>One completed hour, generated after the window closes. Built only from what was recorded.</summary>
    public sealed class HourlyReport
    {
        public string Id, PatientId, DeviceId;
        public DateTime WindowStartUtc, WindowEndUtc, GeneratedUtc;
        public ReportCompletion Completion;
        public string CompletionNote;
        public readonly List<MeasurementSummary> Measurements = new List<MeasurementSummary>();
        public readonly List<Gap> Gaps = new List<Gap>();
        public readonly List<MonitorEvent> DeviceAndAlertEvents = new List<MonitorEvent>();
        public readonly List<PatientEvent> MedicationEvents = new List<PatientEvent>();
        public readonly List<PatientEvent> Symptoms = new List<PatientEvent>();
        public double MeanUsableChannels;
        public string DataLabel = "SYNTHETIC DEMONSTRATION DATA";
        public string Title => DemoClock.Local(WindowStartUtc).ToString("h:mm tt") + " \u2013 " + DemoClock.Local(WindowEndUtc).ToString("h:mm tt");
    }

    /// <summary>
    /// Builds an hourly report from the SAME monitoring engine output the dashboard uses (trend points with status,
    /// engine events) plus patient-reported events. Rules: a gap stays a gap; prescriptions are never counted as
    /// taken; a window with less than 95% coverage of any measured kind is marked Incomplete.
    /// </summary>
    public static class HourlyReportGenerator
    {
        public const double CompleteCoveragePct = 95;

        public static HourlyReport Generate(MonitorEngine engine, IEnumerable<PatientEvent> patientEvents, DateTime startUtc, TimeSpan sampleEvery, DateTime generatedUtc, int index)
        {
            var end = startUtc.AddHours(1);
            var r = new HourlyReport { Id = "HR-" + DemoClock.Local(startUtc).ToString("yyyyMMdd-HH"), PatientId = engine.Patient.PatientId, DeviceId = engine.Patient.WristUnitId,
                                       WindowStartUtc = startUtc, WindowEndUtc = end, GeneratedUtc = generatedUtc };
            int expected = (int)Math.Round(TimeSpan.FromHours(1).TotalSeconds / sampleEvery.TotalSeconds);
            foreach (var kind in Kinds.All)
            {
                var pts = engine.Trend(kind).Where(p => p.TimeUtc >= startUtc && p.TimeUtc < end).ToList();
                var s = new MeasurementSummary { Kind = kind, Name = Kinds.Name(kind), Unit = Kinds.Unit(kind), Expected = expected };
                var vals = pts.Where(p => p.Value.HasValue).ToList();
                s.Readings = vals.Count;
                s.CoveragePct = expected == 0 ? 0 : 100.0 * vals.Count / expected;
                s.Source = vals.Count > 0 ? "SIMULATED" : "UNAVAILABLE";
                if (vals.Count > 0)
                {
                    var mn = vals.OrderBy(p => p.Value).First(); var mx = vals.OrderBy(p => p.Value).Last();
                    s.Min = mn.Value; s.MinUtc = mn.TimeUtc; s.Max = mx.Value; s.MaxUtc = mx.TimeUtc;
                    s.Mean = Math.Round(vals.Average(p => p.Value.Value), 1);
                    s.First = vals[0].Value; s.FirstUtc = vals[0].TimeUtc; s.Last = vals[vals.Count - 1].Value; s.LastUtc = vals[vals.Count - 1].TimeUtc;
                    s.Trend = TrendOf(vals);
                    foreach (var p in vals.Where(p => DemoClock.Local(p.TimeUtc).Minute % 5 == 0)) s.Samples.Add((p.TimeUtc, p.Value.Value));
                }
                else s.Trend = "not enough data";
                r.Measurements.Add(s);
                // gaps: consecutive points without a value
                if (kind == Kinds.Temperature) { if (vals.Count == 0) r.Gaps.Add(new Gap { StartUtc = startUtc, EndUtc = end, Kind = kind, Reason = "No temperature sensor confirmed for this wearable" }); continue; }
                DateTime? gs = null; MeasurementStatus gst = MeasurementStatus.Unavailable;
                foreach (var p in pts)
                {
                    if (!p.Value.HasValue && gs == null) { gs = p.TimeUtc; gst = p.Status; }
                    else if (p.Value.HasValue && gs != null) { r.Gaps.Add(new Gap { StartUtc = gs.Value, EndUtc = p.TimeUtc, Kind = kind, Reason = Reason(gst) }); gs = null; }
                }
                if (gs != null) r.Gaps.Add(new Gap { StartUtc = gs.Value, EndUtc = end, Kind = kind, Reason = Reason(gst) });
            }
            r.DeviceAndAlertEvents.AddRange(engine.Events.Where(e => e.TimeUtc >= startUtc && e.TimeUtc < end && (e.Kind == EventKind.DeviceLink || e.Kind == EventKind.Alert || e.Kind == EventKind.DataAvailability)));
            foreach (var e in patientEvents.Where(e => e.TimeUtc >= startUtc && e.TimeUtc < end).OrderBy(e => e.TimeUtc))
                (e.Kind == "symptom" ? r.Symptoms : r.MedicationEvents).Add(e);
            var measured = r.Measurements.Where(m => m.Kind != Kinds.Temperature).ToList();
            double minCov = measured.Count == 0 ? 0 : measured.Min(m => m.CoveragePct);
            r.Completion = minCov >= CompleteCoveragePct ? ReportCompletion.Complete : ReportCompletion.Incomplete;
            r.CompletionNote = r.Completion == ReportCompletion.Complete
                ? $"All measured kinds \u2265 {CompleteCoveragePct:0}% coverage"
                : "Incomplete data: " + string.Join(", ", measured.Where(m => m.CoveragePct < CompleteCoveragePct).Select(m => $"{m.Name} {m.CoveragePct:0}% coverage"));
            return r;
        }

        private static string Reason(MeasurementStatus s) => s == MeasurementStatus.Stale ? "Wearable disconnected (no live data)" : "Value not available (signal or source)";

        private static string TrendOf(List<TrendPoint> vals)
        {
            if (vals.Count < 20) return "not enough data";
            double a = vals.Take(10).Average(p => p.Value.Value), b = vals.Skip(vals.Count - 10).Average(p => p.Value.Value);
            double d = b - a;
            return Math.Abs(d) < 2 ? "stable" : d > 0 ? "rising" : "falling";
        }
    }

    /// <summary>
    /// A deterministic synthetic day (Hospital B ward, 9 Jan 2027, 10:00\u201314:00 IST) sampled every minute, used only
    /// for the hourly-report demonstration. Its events: wrist unit offline 11:20\u201311:35, SpO\u2082 not computed
    /// 12:10\u201312:25, a short heart-rate rise 13:30\u201313:42. The five monitoring scenarios are not changed.
    /// </summary>
    public sealed class SyntheticDaySource : IMeasurementSource
    {
        private readonly PatientProfile _p;
        private readonly DateTime _start;
        public SyntheticDaySource(PatientProfile p, DateTime startUtc) { _p = p; _start = startUtc; }
        public string Name => "Synthetic ward day (hourly-report demo)";
        public DataSource Provenance => DataSource.Simulated;
        public double DurationSeconds => 4 * 3600;

        public SourceSample Sample(double t)
        {
            double min = t / 60.0;
            var now = _start.AddSeconds(t);
            var s = new SourceSample { TimeUtc = now, Provenance = DataSource.Simulated, ScenarioLabel = "Synthetic ward day" };
            bool off = min >= 80 && min < 95;
            s.Devices.Add(new DeviceReport { DeviceId = _p.WristUnitId, Kind = DeviceKind.WristUnit, Label = "Wrist processing unit", Link = off ? LinkState.Disconnected : LinkState.Connected, LastTransmissionUtc = off ? _start.AddMinutes(80) : now });
            string[] fingers = { "index", "middle", "ring", "little" };
            for (int i = 0; i < 4; i++)
                s.Devices.Add(new DeviceReport { DeviceId = _p.RingChannelIds[i], Kind = DeviceKind.RingChannel, Label = "Ring channel " + (i + 1) + " (" + fingers[i] + ")", Link = off ? LinkState.NoData : LinkState.Connected,
                                                 SignalQuality = off ? (double?)null : Math.Round(SyntheticScenarioSource.BaseQuality(min, i), 2), LastTransmissionUtc = off ? (DateTime?)null : now });
            if (off) return s;
            double hr = SyntheticScenarioSource.BaseHr(min * 2.3);
            if (min >= 210 && min < 222) hr += 16 * Math.Sin(Math.PI * (min - 210) / 12.0);
            bool noSp = min >= 130 && min < 145;
            s.Readings.Add(new RawReading { Kind = Kinds.HeartRate, Value = Math.Round(hr), TimestampUtc = now, DeviceId = _p.WristUnitId });
            s.Readings.Add(new RawReading { Kind = Kinds.SpO2, Value = noSp ? (double?)null : Math.Round(SyntheticScenarioSource.BaseSpo2(min)), TimestampUtc = now, DeviceId = _p.WristUnitId, Note = noSp ? "SpO\u2082 not computed: signal below requirement (simulated)" : null });
            s.Readings.Add(new RawReading { Kind = Kinds.Temperature, Value = null, TimestampUtc = now, DeviceId = _p.WristUnitId, Note = "No temperature sensor confirmed for this wearable" });
            return s;
        }
    }

    /// <summary>Accelerated clock over the synthetic day: steps the monitoring engine every simulated minute and
    /// generates a report each time an hour completes. The product interval stays one hour.</summary>
    public sealed class HourlyReportSimulation
    {
        public static readonly TimeSpan Step = TimeSpan.FromMinutes(1);
        public MonitorEngine Engine { get; }
        public SyntheticDaySource Source { get; }
        public DateTime StartUtc { get; }
        public double SimSeconds { get; private set; }
        public readonly List<HourlyReport> Reports = new List<HourlyReport>();
        public readonly List<PatientEvent> PatientEvents = new List<PatientEvent>();
        private int _steps;

        public HourlyReportSimulation(PatientProfile p, DateTime startUtc)
        {
            StartUtc = startUtc;
            Engine = new MonitorEngine(p);
            Source = new SyntheticDaySource(p, startUtc);
            PatientEvents.Add(new PatientEvent { TimeUtc = startUtc.AddMinutes(5), Kind = "medication-taken", Text = "Amlodipine 5 mg: reported taken", Source = "patient-reported" });
            PatientEvents.Add(new PatientEvent { TimeUtc = startUtc.AddMinutes(160), Kind = "symptom", Text = "\"Ankles still swollen\" (confirmed: ankle swelling)", Source = "patient-reported" });
            PatientEvents.Add(new PatientEvent { TimeUtc = startUtc.AddMinutes(195), Kind = "medication-missed", Text = "Pantoprazole 40 mg: reported missed", Source = "patient-reported" });
            Engine.Step(Source.Sample(0), Source.Name);
            _steps = 1;
        }

        public DateTime NowUtc => StartUtc.AddSeconds(SimSeconds);
        public bool Finished => SimSeconds >= Source.DurationSeconds;

        /// <summary>Advance simulated time; returns the reports generated by this call.</summary>
        public List<HourlyReport> Advance(double simSeconds)
        {
            var made = new List<HourlyReport>();
            SimSeconds = Math.Min(Source.DurationSeconds, SimSeconds + Math.Max(0, simSeconds));
            while (_steps * Step.TotalSeconds <= SimSeconds + 1e-6)
            {
                double t = _steps * Step.TotalSeconds;
                if (t < Source.DurationSeconds) Engine.Step(Source.Sample(t), Source.Name);
                _steps++;
                if (t > 0 && Math.Abs(t % 3600) < 1e-6)
                {
                    var start = StartUtc.AddSeconds(t - 3600);
                    var rep = HourlyReportGenerator.Generate(Engine, PatientEvents, start, Step, StartUtc.AddSeconds(t + 60), Reports.Count);
                    Reports.Add(rep); made.Add(rep);
                }
            }
            return made;
        }
    }
}
