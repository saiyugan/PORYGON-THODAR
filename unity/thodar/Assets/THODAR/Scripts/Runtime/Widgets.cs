using System;
using System.Collections.Generic;
using System.Linq;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>Measurement card: name, value, unit, timestamp, source, status, baseline/thresholds, alert.</summary>
    public sealed class MeasurementCard
    {
        public readonly VisualElement Root;
        private readonly Label _name, _value, _unit, _time, _note, _thr, _alert;
        private readonly UiKit.Badge _src, _status;
        private readonly string _kind;
        private readonly float _s;

        public MeasurementCard(string kind, float scale = 1f)
        {
            _kind = kind; _s = scale;
            Root = UiKit.Box(UiKit.Panel, 10 * scale, 12 * scale);
            Root.AddToClassList("ui-block");
            Root.style.marginBottom = 8 * scale;
            var top = UiKit.Row();
            _name = UiKit.L(Kinds.Name(kind), 14 * scale, UiKit.Muted, true);
            top.Add(_name); top.Add(UiKit.Grow());
            _src = new UiKit.Badge(10 * scale); top.Add(_src.Root); top.Add(UiKit.Gap(4 * scale));
            _status = new UiKit.Badge(10 * scale); top.Add(_status.Root);
            Root.Add(top);
            var mid = UiKit.Row(); mid.style.alignItems = Align.FlexEnd; mid.style.marginTop = 2 * scale;
            _value = UiKit.L("--", 40 * scale, UiKit.Text, true);
            _unit = UiKit.L(Kinds.Unit(kind), 15 * scale, UiKit.Muted);
            _unit.style.marginLeft = 6 * scale; _unit.style.marginBottom = 8 * scale;
            mid.Add(_value); mid.Add(_unit);
            Root.Add(mid);
            _time = UiKit.L("", 11 * scale, UiKit.Muted);
            _note = UiKit.L("", 11 * scale, UiKit.Muted);
            _thr = UiKit.L("", 10.5f * scale, UiKit.Muted);
            _alert = UiKit.L("", 12 * scale, UiKit.Warn, true);
            _alert.style.marginTop = 4 * scale;
            Root.Add(_time); Root.Add(_note); Root.Add(_thr); Root.Add(_alert);
        }

        public void Bind(Measurement m, Thresholds t, PatientProfile p, DateTime now)
        {
            if (m == null) return;
            bool has = m.Value.HasValue;
            _value.text = has ? ThresholdEvaluator.Fmt(_kind, m.Value.Value) : m.Status == MeasurementStatus.Stale ? "STALE" : "--";
            _value.style.fontSize = (has ? 40 : 26) * _s;
            _value.style.color = !has ? UiKit.Of(m.Status) : m.Alert == AlertLevel.Limit ? UiKit.Limit : m.Alert == AlertLevel.Warning ? UiKit.Warn : UiKit.Text;
            _unit.style.display = has ? DisplayStyle.Flex : DisplayStyle.None;
            _src.Set(Labels.Of(m.Source), UiKit.Of(m.Source));
            _status.Set(Labels.Of(m.Status), UiKit.Of(m.Status), m.Status != MeasurementStatus.Live);
            _time.text = has ? "Reading " + DemoClock.Fmt(m.TimestampUtc.Value) + " \u00b7 " + m.UsableChannels + "/4 ring channels \u00b7 " + m.DeviceId
                       : m.LastValue.HasValue ? "Last value " + ThresholdEvaluator.Fmt(_kind, m.LastValue.Value) + " " + m.Unit + " at " + DemoClock.Fmt(m.LastValueUtc.Value) + " (history, not live)"
                       : "No value recorded";
            _note.text = m.StatusNote ?? "";
            _note.style.display = string.IsNullOrEmpty(m.StatusNote) ? DisplayStyle.None : DisplayStyle.Flex;
            var parts = new List<string>();
            if (p.Baselines.TryGetValue(_kind, out var b) && b != null) parts.Add($"Baseline {ThresholdEvaluator.Fmt(_kind, b.Mean)} \u00b1 {b.Sd:0.0} ({b.Observations} prior obs.)");
            if (t.PersonalLow.HasValue) parts.Add($"personal band {ThresholdEvaluator.Fmt(_kind, t.PersonalLow.Value)}\u2013{ThresholdEvaluator.Fmt(_kind, t.PersonalHigh.Value)}");
            if (t.ReferenceLow.HasValue) parts.Add($"reference {ThresholdEvaluator.Fmt(_kind, t.ReferenceLow.Value)}\u2013{ThresholdEvaluator.Fmt(_kind, Math.Min(t.ReferenceHigh.Value, _kind == Kinds.SpO2 ? 100 : t.ReferenceHigh.Value))}");
            if (has && b != null) parts.Add($"deviation {(m.Value.Value - b.Mean >= 0 ? "+" : "")}{m.Value.Value - b.Mean:0.0}");
            _thr.text = string.Join(" \u00b7 ", parts);
            _alert.text = m.AlertText ?? "";
            _alert.style.color = UiKit.Of(m.Alert);
            _alert.style.display = m.Alert == AlertLevel.None ? DisplayStyle.None : DisplayStyle.Flex;
            UiKit.Border(Root, m.Alert == AlertLevel.Limit ? UiKit.Limit : m.Alert == AlertLevel.Warning ? UiKit.Warn : UiKit.Line, m.Alert == AlertLevel.None ? 1 : 2);
        }
    }

    /// <summary>Patient identity, encounter, continuity summary and a demo identifier badge.</summary>
    public sealed class PatientCard
    {
        public readonly VisualElement Root;
        public PatientCard(PatientProfile p, float s = 1f, bool compact = false)
        {
            Root = UiKit.Box(UiKit.Panel, 10 * s, 12 * s);
            Root.AddToClassList("ui-block");
            Root.style.marginBottom = 8 * s;
            var top = UiKit.Row();
            var col = UiKit.Col(); col.style.flexGrow = 1;
            col.Add(UiKit.L("PATIENT \u00b7 SHARED THODAR RECORD", 10 * s, UiKit.Accent, true));
            col.Add(UiKit.L(p.DisplayName, 21 * s, UiKit.Text, true));
            col.Add(UiKit.L(p.PatientId + " \u00b7 " + p.AgeYears + " y \u00b7 " + p.Ward, 12 * s, UiKit.Muted));
            top.Add(col);
            if (!compact) top.Add(QrPlaceholder(58 * s));
            Root.Add(top);
            var syn = new UiKit.Badge(9.5f * s); syn.Set("SYNTHETIC DEMO IDENTITY", UiKit.Sim); syn.Root.style.alignSelf = Align.FlexStart; syn.Root.style.marginTop = 6 * s;
            Root.Add(syn.Root);
            Root.Add(Section("Current encounter", s));
            Root.Add(UiKit.L(p.Current.Facility + " \u00b7 " + p.Current.Type, 12.5f * s, UiKit.Text));
            Root.Add(UiKit.L(p.Current.Status + " \u00b7 since " + DemoClock.Fmt(p.Current.StartUtc) + " " + DemoClock.FmtDate(p.Current.StartUtc), 11 * s, UiKit.Muted));
            Root.Add(UiKit.L("Device association: wrist unit " + p.WristUnitId + " \u2192 " + p.PatientId, 11 * s, UiKit.Muted));
            if (compact) return;
            Root.Add(Section("Continuity: previous care", s));
            foreach (var e in p.PreviousEncounters)
                Root.Add(UiKit.L("\u2022 " + DemoClock.FmtDate(e.StartUtc) + " \u00b7 " + e.Facility + " \u00b7 " + e.Type + ": " + e.Note, 11 * s, UiKit.Muted));
            foreach (var f in p.OpenFollowUps)
            {
                var l = UiKit.L("\u25cf Open follow-up: " + f, 11 * s, UiKit.Warn);
                Root.Add(l);
            }
        }

        private static Label Section(string t, float s)
        {
            var l = UiKit.L(t.ToUpperInvariant(), 9.5f * s, UiKit.Muted, true);
            l.style.marginTop = 9 * s; l.style.marginBottom = 2 * s;
            return l;
        }

        /// <summary>QR-style badge. It ENCODES NOTHING: a visual placeholder for THODAR's secure QR access, whose
        /// authentication and consent live in the backend. Scanning it gives access to nothing.</summary>
        public static VisualElement QrPlaceholder(float size)
        {
            var wrap = UiKit.Col(); wrap.style.alignItems = Align.Center;
            var box = new VisualElement();
            box.style.width = box.style.height = size;
            box.style.backgroundColor = Color.white;
            UiKit.Radius(box, 4);
            box.generateVisualContent += mgc =>
            {
                var p = mgc.painter2D; const int n = 21; float c = (size - 6) / n;
                p.fillColor = UiKit.Bg;
                for (int y = 0; y < n; y++)
                for (int x = 0; x < n; x++)
                {
                    bool on = false, reserved = false;
                    foreach (var (fx, fy) in new[] { (0, 0), (n - 7, 0), (0, n - 7) })
                    {
                        int d = Math.Max(Math.Abs(x - (fx + 3)), Math.Abs(y - (fy + 3)));
                        if (d <= 4) { reserved = true; on = d == 3 || d <= 1; }
                    }
                    if (!reserved) on = (x * 7 + y * 13 + x * y) % 5 == 0 || ((x + y) % 3 == 0 && x % 2 == 0);
                    if (!on) continue;
                    p.BeginPath(); p.MoveTo(new Vector2(3 + x * c, 3 + y * c)); p.LineTo(new Vector2(3 + (x + 1) * c, 3 + y * c));
                    p.LineTo(new Vector2(3 + (x + 1) * c, 3 + (y + 1) * c)); p.LineTo(new Vector2(3 + x * c, 3 + (y + 1) * c)); p.ClosePath(); p.Fill();
                }
            };
            wrap.Add(box);
            var l = UiKit.L("QR placeholder\nencodes no data", 8, UiKit.Muted); l.style.unityTextAlign = TextAnchor.MiddleCenter; l.style.marginTop = 2;
            wrap.Add(l);
            return wrap;
        }
    }

    /// <summary>Wrist unit + four ring channels: link, signal quality, last transmission.</summary>
    public sealed class DeviceList
    {
        public readonly VisualElement Root;
        private readonly List<(VisualElement dot, Label name, Label state, VisualElement bar, VisualElement fill, Label tx)> _rows = new List<(VisualElement, Label, Label, VisualElement, VisualElement, Label)>();
        private readonly Label _summary;
        private readonly float _s;

        public DeviceList(float s = 1f)
        {
            _s = s;
            Root = UiKit.Box(UiKit.Panel, 10 * s, 12 * s);
            Root.AddToClassList("ui-block");
            Root.style.marginBottom = 8 * s;
            Root.Add(UiKit.L("CONNECTED DEVICES", 10 * s, UiKit.Accent, true));
            _summary = UiKit.L("", 11 * s, UiKit.Muted); _summary.style.marginBottom = 4 * s;
            Root.Add(_summary);
            for (int i = 0; i < 5; i++)
            {
                var row = UiKit.Row(); row.style.marginTop = (i == 1 ? 8 : 4) * s;
                if (i > 0) row.style.paddingLeft = 14 * s;
                var dot = UiKit.Dot(9 * s);
                var name = UiKit.L("", (i == 0 ? 13 : 12) * s, UiKit.Text, i == 0); name.style.marginLeft = 7 * s; name.style.flexGrow = 1;
                var state = UiKit.L("", 10.5f * s, UiKit.Muted, true);
                row.Add(dot); row.Add(name); row.Add(state);
                Root.Add(row);
                var sub = UiKit.Row(); sub.style.paddingLeft = (i > 0 ? 30 : 16) * s;
                var bar = new VisualElement(); bar.style.width = 70 * s; bar.style.height = 5 * s; bar.style.backgroundColor = UiKit.Line; UiKit.Radius(bar, 3);
                var fill = new VisualElement(); fill.style.height = Length.Percent(100); UiKit.Radius(fill, 3); bar.Add(fill);
                var tx = UiKit.L("", 10 * s, UiKit.Muted); tx.style.marginLeft = 8 * s;
                sub.Add(bar); sub.Add(tx);
                Root.Add(sub);
                _rows.Add((dot, name, state, bar, fill, tx));
            }
            var note = UiKit.L("Rings are sensing channels (optical modules, simulated). Parameter-per-finger mapping is not yet confirmed by hardware.", 9.5f * s, UiKit.Muted);
            note.style.marginTop = 8 * s;
            Root.Add(note);
        }

        public void Bind(MonitorFrame f)
        {
            var list = new List<DeviceStatus>();
            if (f.WristUnit != null) list.Add(f.WristUnit);
            list.AddRange(f.Devices.Where(d => d.Kind == DeviceKind.RingChannel));
            for (int i = 0; i < _rows.Count && i < list.Count; i++)
            {
                var d = list[i]; var r = _rows[i];
                r.dot.style.backgroundColor = UiKit.Of(d.Link);
                r.name.text = i == 0 ? d.Label + " \u00b7 " + d.DeviceId : d.Label;
                bool lowQ = d.Kind == DeviceKind.RingChannel && d.Link == LinkState.Connected && !d.Usable;
                r.state.text = lowQ ? "LOW SIGNAL" : Labels.Of(d.Link);
                r.state.style.color = lowQ ? UiKit.Warn : UiKit.Of(d.Link);
                if (d.Kind == DeviceKind.WristUnit)
                {
                    r.bar.style.display = DisplayStyle.None;
                    r.tx.text = d.Link == LinkState.Connected ? "Transmitting to THODAR \u00b7 last " + (d.LastTransmissionUtc.HasValue ? DemoClock.Fmt(d.LastTransmissionUtc.Value) : "--")
                              : "Last transmission " + (d.LastTransmissionUtc.HasValue ? DemoClock.Fmt(d.LastTransmissionUtc.Value) + " (" + UiKit.Ago(f.TimeUtc, d.LastTransmissionUtc) + ")" : "none");
                    r.tx.style.color = d.Link == LinkState.Connected ? UiKit.Muted : UiKit.Warn;
                }
                else
                {
                    double q = d.SignalQuality ?? 0;
                    r.bar.style.display = DisplayStyle.Flex;
                    r.fill.style.width = Length.Percent((float)(q * 100));
                    r.fill.style.backgroundColor = d.SignalQuality.HasValue ? (d.Usable ? UiKit.Ok : UiKit.Warn) : UiKit.Unavail;
                    r.tx.text = d.SignalQuality.HasValue ? "signal quality " + Math.Round(q * 100) + "% (simulated)" : "no signal reported";
                }
            }
            _summary.text = f.UsableRingChannels + " of 4 ring channels usable \u00b7 patient " + f.Patient.PatientId;
        }
    }

    /// <summary>Alert/event timeline (newest first).</summary>
    public sealed class EventList
    {
        public readonly VisualElement Root;
        private readonly ScrollView _scroll;
        private int _shown = -1;
        private readonly float _s;
        public int MaxItems = 40;

        public EventList(float s = 1f, string title = "EVENT TIMELINE \u00b7 alerts, disconnections, missing data")
        {
            _s = s;
            Root = UiKit.Box(UiKit.Panel, 10 * s, 10 * s);
            Root.AddToClassList("ui-block");
            Root.Add(UiKit.L(title, 10 * s, UiKit.Accent, true));
            _scroll = new ScrollView(ScrollViewMode.Vertical);
            _scroll.style.flexGrow = 1; _scroll.style.marginTop = 4 * s;
            Root.Add(_scroll);
        }

        public void Bind(IReadOnlyList<MonitorEvent> events)
        {
            if (events.Count == _shown) return;
            _shown = events.Count;
            _scroll.Clear();
            int n = 0;
            for (int i = events.Count - 1; i >= 0 && n < MaxItems; i--, n++)
            {
                var e = events[i];
                var row = UiKit.Row(); row.style.alignItems = Align.FlexStart; row.style.marginBottom = 3 * _s;
                var t = UiKit.L(DemoClock.Local(e.TimeUtc).ToString("HH:mm:ss"), 11 * _s, UiKit.Muted); t.style.width = 58 * _s; t.style.flexShrink = 0;
                var bar = new VisualElement(); bar.style.width = 3 * _s; bar.style.alignSelf = Align.Stretch; bar.style.marginRight = 6 * _s; bar.style.flexShrink = 0;
                bar.style.backgroundColor = e.Kind == EventKind.Scenario ? UiKit.Accent : UiKit.Of(e.Level);
                var txt = UiKit.L(e.Text, 11.5f * _s, e.Kind == EventKind.Scenario ? UiKit.Accent : e.Level >= AlertLevel.Warning ? UiKit.Of(e.Level) : UiKit.Text, e.Level == AlertLevel.Limit);
                txt.style.flexGrow = 1; txt.style.flexShrink = 1;
                var src = UiKit.L(e.Source, 9 * _s, UiKit.Sim); src.style.marginLeft = 6 * _s; src.style.flexShrink = 0;
                row.Add(t); row.Add(bar); row.Add(txt); row.Add(src);
                _scroll.Add(row);
            }
        }
    }

    /// <summary>Two trends (heart rate, SpO2) with legend.</summary>
    public sealed class TrendPanel
    {
        public readonly VisualElement Root;
        public readonly TrendChart Hr, Sp;
        public TrendPanel(float s = 1f, double window = 120)
        {
            Root = UiKit.Box(UiKit.Panel, 10 * s, 10 * s);
            Root.AddToClassList("ui-block");
            var head = UiKit.Row();
            head.Add(UiKit.L("TRENDS \u00b7 last " + window + " s (demo clock)", 10 * s, UiKit.Accent, true));
            head.Add(UiKit.Grow());
            head.Add(UiKit.L("band = personal baseline \u00b7 red = outside reference limit \u00b7 grey = no data", 9.5f * s, UiKit.Muted));
            Root.Add(head);
            var row = UiKit.Row(); row.style.flexGrow = 1; row.style.alignItems = Align.Stretch; row.style.marginTop = 4 * s;
            Hr = new TrendChart(Kinds.HeartRate, 40, 140) { WindowSeconds = window, LineColor = UiKit.Accent };
            Sp = new TrendChart(Kinds.SpO2, 85, 100) { WindowSeconds = window, LineColor = UiKit.Rec };
            row.Add(Wrap("Heart rate (bpm)", Hr, s)); row.Add(UiKit.Gap(10 * s)); row.Add(Wrap("SpO\u2082 (%)", Sp, s));
            Root.Add(row);
        }
        private static VisualElement Wrap(string t, TrendChart c, float s)
        {
            var col = UiKit.Col(); col.style.flexGrow = 1; col.style.flexBasis = 0;
            col.Add(UiKit.L(t, 11 * s, UiKit.Muted)); col.Add(c);
            return col;
        }
        public void Bind(MonitorEngine e, DateTime now)
        {
            Hr.Bind(e.Trend(Kinds.HeartRate), e.ThresholdsFor(Kinds.HeartRate), now);
            Sp.Bind(e.Trend(Kinds.SpO2), e.ThresholdsFor(Kinds.SpO2), now);
        }
    }
}
