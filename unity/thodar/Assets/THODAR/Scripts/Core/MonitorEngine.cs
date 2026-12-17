using System;
using System.Collections.Generic;
using System.Linq;

namespace Thodar.Core
{
    /// <summary>Snapshot handed to the views after each engine step.</summary>
    public sealed class MonitorFrame
    {
        public DateTime TimeUtc;
        public DataSource Provenance;
        public string SourceName;
        public string ScenarioCaption;
        public PatientProfile Patient;
        public List<DeviceStatus> Devices = new List<DeviceStatus>();
        public Dictionary<string, Measurement> Measurements = new Dictionary<string, Measurement>();
        public List<Measurement> ActiveAlerts = new List<Measurement>();
        public int UsableRingChannels;
        public DeviceStatus WristUnit => Devices.FirstOrDefault(d => d.Kind == DeviceKind.WristUnit);
    }

    /// <summary>
    /// Turns source samples into display state with fixed rules (unit-tested):
    ///  1. A value is LIVE only if the wrist unit is connected and the reading is fresh (age &lt;= StaleAfterSeconds).
    ///  2. No fresh reading but an earlier value exists: STALE. The current value is null; the last value is kept only
    ///     as history (LastValue), so the views can never present it as live.
    ///  3. A reading without a value: UNAVAILABLE. Nothing is interpolated or invented.
    ///  4. Usable ring channels &lt; MinChannels: UNAVAILABLE; &lt; PreferredChannels: LOW QUALITY.
    ///  5. The source label is carried unchanged (SIMULATED stays SIMULATED).
    ///  6. Alerts come from ThresholdEvaluator (personal band never wider than the reference limits).
    ///  7. Every transition (link, availability, alert) is written to the event log; nothing is removed from it.
    /// </summary>
    public sealed class MonitorEngine
    {
        public double StaleAfterSeconds = 5;
        public int MinChannels = 2;
        public int PreferredChannels = 3;
        public double RingQualityMin = SyntheticScenarioSource.RingQualityMin;
        public int MaxTrendPoints = 1200;

        public PatientProfile Patient { get; }
        public IReadOnlyList<MonitorEvent> Events => _events;
        public MonitorFrame Last { get; private set; }

        private readonly List<MonitorEvent> _events = new List<MonitorEvent>();
        private readonly Dictionary<string, List<TrendPoint>> _trend = new Dictionary<string, List<TrendPoint>>();
        private readonly Dictionary<string, LinkState> _prevLink = new Dictionary<string, LinkState>();
        private readonly Dictionary<string, MeasurementStatus> _prevStatus = new Dictionary<string, MeasurementStatus>();
        private readonly Dictionary<string, AlertLevel> _prevAlert = new Dictionary<string, AlertLevel>();
        private readonly Dictionary<string, (double v, DateTime t, DataSource s)> _lastValue = new Dictionary<string, (double, DateTime, DataSource)>();
        private readonly Dictionary<string, Thresholds> _thr = new Dictionary<string, Thresholds>();
        private string _prevCaption;

        public MonitorEngine(PatientProfile patient)
        {
            Patient = patient;
            foreach (var k in Kinds.All) { _trend[k] = new List<TrendPoint>(); _thr[k] = ThresholdEvaluator.For(patient, k); }
        }

        public Thresholds ThresholdsFor(string kind) => _thr.TryGetValue(kind, out var t) ? t : new Thresholds();
        public IReadOnlyList<TrendPoint> Trend(string kind) => _trend.TryGetValue(kind, out var l) ? l : (IReadOnlyList<TrendPoint>)new TrendPoint[0];

        public MonitorFrame Step(SourceSample s, string sourceName)
        {
            var f = new MonitorFrame { TimeUtc = s.TimeUtc, Provenance = s.Provenance, SourceName = sourceName, ScenarioCaption = s.ScenarioLabel, Patient = Patient };
            string src = Labels.Of(s.Provenance);
            if (Last == null) Log(s.TimeUtc, EventKind.Scenario, AlertLevel.None, "Monitoring started for " + Patient.PatientId + " (" + sourceName + ")", src);
            if (s.ScenarioLabel != _prevCaption && s.ScenarioLabel != null) { Log(s.TimeUtc, EventKind.Scenario, AlertLevel.None, s.ScenarioLabel, src); _prevCaption = s.ScenarioLabel; }

            // ---- devices
            bool wristConnected = false;
            foreach (var d in s.Devices)
            {
                var ds = new DeviceStatus { DeviceId = d.DeviceId, Kind = d.Kind, Label = d.Label, Link = d.Link, LastTransmissionUtc = d.LastTransmissionUtc, SignalQuality = d.SignalQuality, PatientId = Patient.PatientId };
                if (d.Kind == DeviceKind.WristUnit) { wristConnected = d.Link == LinkState.Connected; ds.Usable = wristConnected; }
                f.Devices.Add(ds);
                if (_prevLink.TryGetValue(d.DeviceId, out var prev) && prev != d.Link)
                {
                    var lvl = d.Link == LinkState.Connected ? AlertLevel.None : d.Link == LinkState.Reconnecting ? AlertLevel.Advisory : AlertLevel.Warning;
                    string txt = d.Label + " " + Labels.Of(d.Link);
                    if (d.Link == LinkState.Connected && (prev == LinkState.Disconnected || prev == LinkState.Reconnecting || prev == LinkState.NoData)) txt += ": data flow restored";
                    // ring links follow the wrist unit: going to / coming back from NO DATA is covered by the wrist unit event
                    if (d.Kind == DeviceKind.RingChannel && (d.Link == LinkState.NoData || prev == LinkState.NoData)) { _prevLink[d.DeviceId] = d.Link; continue; }
                    Log(s.TimeUtc, EventKind.DeviceLink, lvl, txt, src);
                }
                _prevLink[d.DeviceId] = d.Link;
            }
            int usable = 0;
            foreach (var ds in f.Devices.Where(x => x.Kind == DeviceKind.RingChannel))
            {
                ds.Usable = wristConnected && ds.Link == LinkState.Connected && (ds.SignalQuality ?? 0) >= RingQualityMin;
                if (ds.Usable) usable++;
            }
            f.UsableRingChannels = usable;

            // ---- measurements
            foreach (var kind in Kinds.All)
            {
                var r = s.Readings.FirstOrDefault(x => x.Kind == kind);
                var m = new Measurement { Kind = kind, Name = Kinds.Name(kind), Unit = Kinds.Unit(kind), PatientId = Patient.PatientId, DeviceId = Patient.WristUnitId, UsableChannels = usable };
                bool fresh = r != null && (s.TimeUtc - r.TimestampUtc).TotalSeconds <= StaleAfterSeconds;
                if (wristConnected && fresh && r.Value.HasValue && usable >= MinChannels)
                {
                    m.Value = r.Value; m.TimestampUtc = r.TimestampUtc; m.Source = s.Provenance; m.DeviceId = r.DeviceId;
                    m.Status = usable >= PreferredChannels ? MeasurementStatus.Live : MeasurementStatus.LowQuality;
                    m.StatusNote = m.Status == MeasurementStatus.LowQuality ? usable + " of 4 ring channels usable" : null;
                    _lastValue[kind] = (r.Value.Value, r.TimestampUtc, s.Provenance);
                }
                else if (!wristConnected && _lastValue.TryGetValue(kind, out var lv))
                {
                    m.Status = MeasurementStatus.Stale; m.Source = lv.s; m.TimestampUtc = lv.t;
                    m.StatusNote = "No data since " + DemoClock.Fmt(lv.t) + ": wrist unit not connected";
                }
                else
                {
                    m.Status = MeasurementStatus.Unavailable; m.Source = DataSource.Unavailable;
                    m.StatusNote = r != null && !string.IsNullOrEmpty(r.Note) ? r.Note
                        : !wristConnected ? "Wrist unit not connected"
                        : r == null ? "No reading from the source"
                        : r.Value.HasValue && usable < MinChannels ? "Fewer than " + MinChannels + " usable ring channels" : "No value";
                }
                if (_lastValue.TryGetValue(kind, out var last) && m.Status != MeasurementStatus.Live && m.Status != MeasurementStatus.LowQuality)
                { m.LastValue = last.v; m.LastValueUtc = last.t; }

                // alerts: only on a current value
                if (m.Value.HasValue)
                {
                    var (lvl, txt) = ThresholdEvaluator.Evaluate(_thr[kind], kind, m.Value.Value);
                    m.Alert = lvl; m.AlertText = txt;
                }
                f.Measurements[kind] = m;
                if (m.Alert != AlertLevel.None) f.ActiveAlerts.Add(m);

                // events
                if (_prevStatus.TryGetValue(kind, out var ps) && ps != m.Status)
                {
                    string txt = m.Status == MeasurementStatus.Live ? m.Name + " data available again"
                        : m.Status == MeasurementStatus.LowQuality ? m.Name + " low quality: " + m.StatusNote
                        : m.Status == MeasurementStatus.Stale ? m.Name + " STALE: " + m.StatusNote
                        : m.Name + " UNAVAILABLE: " + m.StatusNote;
                    var lvl = m.Status == MeasurementStatus.Live ? AlertLevel.None : AlertLevel.Advisory;
                    if (kind != Kinds.Temperature) Log(s.TimeUtc, EventKind.DataAvailability, lvl, txt, src);
                }
                _prevStatus[kind] = m.Status;
                _prevAlert.TryGetValue(kind, out var pa);
                if (m.Alert > pa) Log(s.TimeUtc, EventKind.Alert, m.Alert, (m.Alert == AlertLevel.Limit ? "LIMIT ALERT: " : "WARNING: ") + m.AlertText, src);
                else if (m.Alert < pa && m.Value.HasValue) Log(s.TimeUtc, EventKind.Alert, AlertLevel.None, m.Name + " back " + (m.Alert == AlertLevel.Warning ? "inside the reference limits" : "inside the baseline band") + " (" + ThresholdEvaluator.Fmt(kind, m.Value.Value) + " " + m.Unit + ")", src);
                if (m.Value.HasValue || m.Status == MeasurementStatus.Unavailable || m.Status == MeasurementStatus.Stale) _prevAlert[kind] = m.Alert;

                var tl = _trend[kind];
                tl.Add(new TrendPoint { TimeUtc = s.TimeUtc, Value = m.Value, Status = m.Status });
                if (tl.Count > MaxTrendPoints) tl.RemoveAt(0);
            }
            Last = f;
            return f;
        }

        private void Log(DateTime t, EventKind k, AlertLevel l, string text, string src)
            => _events.Add(new MonitorEvent { TimeUtc = t, Kind = k, Level = l, Text = text, Source = src });
    }

    /// <summary>Fixed-step driver: advances a source in whole seconds so results never depend on frame rate.</summary>
    public sealed class DemoRunner
    {
        public static readonly DateTime DemoStartUtc = new DateTime(2027, 1, 9, 4, 30, 0, DateTimeKind.Utc); // 10:00 IST, Hospital B admission day (same day as the Vēr decision)
        public IMeasurementSource Source { get; private set; }
        public MonitorEngine Engine { get; private set; }
        public ScenarioId Scenario { get; private set; }
        public double Time { get; private set; }        // demo seconds elapsed (continuous)
        public int StepsDone { get; private set; }      // whole seconds already fed to the engine
        public bool Finished => StepsDone > Source.DurationSeconds;

        public DemoRunner(ScenarioId id) { Restart(id); }

        public void Restart(ScenarioId id)
        {
            Scenario = id;
            var patient = PatientProfile.Demo(DemoStartUtc);
            Source = new SyntheticScenarioSource(id, patient, DemoStartUtc);
            Engine = new MonitorEngine(patient);
            Time = 0; StepsDone = 0;
            Engine.Step(Source.Sample(0), Source.Name);
            StepsDone = 1;
        }

        /// <summary>Advance by dt demo seconds; returns true if the engine produced a new frame.</summary>
        public bool Advance(double dt)
        {
            Time = Math.Min(Time + Math.Max(0, dt), Source.DurationSeconds);
            bool any = false;
            while (StepsDone <= Math.Floor(Time + 1e-9))
            {
                Engine.Step(Source.Sample(StepsDone), Source.Name);
                StepsDone++; any = true;
            }
            return any;
        }

        public void RunToEnd() { Advance(Source.DurationSeconds + 1); }
    }
}
