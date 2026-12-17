using System;
using System.Linq;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>
    /// The THODAR bedside patient dashboard, rendered onto the bedside monitor screen (RenderTexture). It shows the same
    /// patient record id as the wearable and the wider THODAR platform. Size: 1600 x 1000 px.
    /// </summary>
    public sealed class MonitorDashboard
    {
        public readonly VisualElement Root;
        private readonly MeasurementCard[] _cards;
        private readonly DeviceList _devices;
        private readonly EventList _events;
        private readonly TrendPanel _trend;
        private readonly Label _clock, _caption;
        private readonly VisualElement _alertBar;
        private readonly Label _alertText;
        public readonly PlatformCard Platform;

        public MonitorDashboard(PatientProfile p)
        {
            Root = new VisualElement();
            Root.style.position = Position.Absolute; Root.style.left = Root.style.top = Root.style.right = Root.style.bottom = 0;
            Root.style.backgroundColor = UiKit.Bg;
            Root.style.paddingLeft = Root.style.paddingRight = 22; Root.style.paddingTop = Root.style.paddingBottom = 18;

            var head = UiKit.Row(); head.style.marginBottom = 12;
            head.Add(UiKit.L("THODAR", 34, UiKit.Accent, true));
            var sub = UiKit.L("  Bedside \u00b7 same patient record as the hospital dashboard and patient app", 16, UiKit.Muted); head.Add(sub);
            head.Add(UiKit.Grow());
            var sim = new UiKit.Badge(15); sim.Set("SIMULATED DATA", UiKit.Sim, true); head.Add(sim.Root);
            head.Add(UiKit.Gap(14));
            _clock = UiKit.L("", 20, UiKit.Text, true); head.Add(_clock);
            Root.Add(head);

            _alertBar = UiKit.Row(); _alertBar.style.marginBottom = 10; UiKit.Radius(_alertBar, 8);
            _alertBar.style.paddingLeft = _alertBar.style.paddingRight = 14; _alertBar.style.paddingTop = _alertBar.style.paddingBottom = 8;
            _alertText = UiKit.L("", 18, UiKit.Bg, true); _alertBar.Add(_alertText);
            Root.Add(_alertBar);

            var body = UiKit.Row(); body.style.flexGrow = 1; body.style.alignItems = Align.Stretch;
            var left = UiKit.Col(); left.style.width = 470; left.style.flexShrink = 0;
            left.Add(new PatientCard(p, 1.25f).Root);
            _devices = new DeviceList(1.1f); left.Add(_devices.Root);
            body.Add(left); body.Add(UiKit.Gap(16));

            var center = UiKit.Col(); center.style.flexGrow = 1;
            var cards = UiKit.Row(); cards.style.alignItems = Align.Stretch;
            _cards = Kinds.All.Select(k => new MeasurementCard(k, 1.15f)).ToArray();
            foreach (var c in _cards) { c.Root.style.flexGrow = 1; c.Root.style.flexBasis = 0; c.Root.style.marginRight = 10; cards.Add(c.Root); }
            center.Add(cards);
            _trend = new TrendPanel(1.25f, 180); _trend.Root.style.flexGrow = 1; _trend.Root.style.marginTop = 4;
            center.Add(_trend.Root);
            _events = new EventList(1.2f) { MaxItems = 9 }; _events.Root.style.height = 190; _events.Root.style.marginTop = 10;
            center.Add(_events.Root);
            body.Add(center);
            Root.Add(body);

            Platform = new PlatformCard(1.25f, true); Platform.Root.style.marginTop = 10;
            Root.Add(Platform.Root);
            _caption = UiKit.L("", 14, UiKit.Muted); _caption.style.marginTop = 8;
            Root.Add(_caption);
            Root.Add(UiKit.L("Demonstration only \u00b7 synthetic patient \u00b7 simulated readings \u00b7 threshold flags only: no diagnosis, no prediction, no treatment advice.", 13, UiKit.Muted));
        }

        public void Bind(MonitorFrame f, MonitorEngine e)
        {
            _clock.text = DemoClock.Fmt(f.TimeUtc) + " \u00b7 demo clock";
            for (int i = 0; i < _cards.Length; i++) _cards[i].Bind(f.Measurements[Kinds.All[i]], e.ThresholdsFor(Kinds.All[i]), f.Patient, f.TimeUtc);
            _devices.Bind(f);
            _trend.Bind(e, f.TimeUtc);
            _events.Bind(e.Events);
            _caption.text = "Scenario: " + f.ScenarioCaption + " \u00b7 source: " + f.SourceName;
            AlertBar.Apply(_alertBar, _alertText, f);
        }
    }

    /// <summary>Top alert strip shared by the monitor and the overlay.</summary>
    public static class AlertBar
    {
        public static void Apply(VisualElement bar, Label text, MonitorFrame f)
        {
            var top = f.ActiveAlerts.OrderByDescending(m => m.Alert).FirstOrDefault();
            var wrist = f.WristUnit;
            if (top != null)
            {
                bar.style.backgroundColor = UiKit.Of(top.Alert);
                text.text = (top.Alert == AlertLevel.Limit ? "LIMIT ALERT  " : "WARNING  ") + top.AlertText + " \u00b7 " + DemoClock.Fmt(top.TimestampUtc.Value) + " \u00b7 " + Labels.Of(top.Source);
                text.style.color = UiKit.Bg;
            }
            else if (wrist != null && wrist.Link != LinkState.Connected)
            {
                bar.style.backgroundColor = UiKit.Stale;
                text.text = "Wearable " + Labels.Of(wrist.Link) + " \u00b7 values are not live \u00b7 last transmission " + (wrist.LastTransmissionUtc.HasValue ? DemoClock.Fmt(wrist.LastTransmissionUtc.Value) : "--");
                text.style.color = UiKit.Bg;
            }
            else if (f.Measurements.Values.Any(m => m.Kind != Kinds.Temperature && m.Status == MeasurementStatus.Unavailable))
            {
                bar.style.backgroundColor = UiKit.Unavail;
                text.text = "Missing data: " + string.Join(", ", f.Measurements.Values.Where(m => m.Kind != Kinds.Temperature && m.Status == MeasurementStatus.Unavailable).Select(m => m.Name)) + " unavailable (no value substituted)";
                text.style.color = UiKit.Text;
            }
            else
            {
                bar.style.backgroundColor = new Color(UiKit.Ok.r, UiKit.Ok.g, UiKit.Ok.b, 0.18f);
                text.text = "No active alerts \u00b7 all wearable data live";
                text.style.color = UiKit.Ok;
            }
        }
    }

    /// <summary>Wrist processing unit display (RenderTexture 480 x 360): identity, link, channels, transmission, alert.</summary>
    public sealed class WristDisplay
    {
        public readonly VisualElement Root;
        private readonly Label _link, _hr, _sp, _tx, _alert, _clock;
        private readonly VisualElement _dot;
        private readonly VisualElement[] _ch = new VisualElement[4];

        public WristDisplay(PatientProfile p)
        {
            Root = new VisualElement();
            Root.style.position = Position.Absolute; Root.style.left = Root.style.top = Root.style.right = Root.style.bottom = 0;
            Root.style.backgroundColor = Color.black;
            Root.style.paddingLeft = Root.style.paddingRight = 20; Root.style.paddingTop = Root.style.paddingBottom = 14;
            var r1 = UiKit.Row();
            r1.Add(UiKit.L("THODAR", 26, UiKit.Accent, true)); r1.Add(UiKit.Grow());
            _clock = UiKit.L("", 20, UiKit.Muted); r1.Add(_clock);
            Root.Add(r1);
            Root.Add(UiKit.L(p.WristUnitId + " \u2192 " + p.PatientId, 19, UiKit.Text));
            Root.Add(UiKit.L("Patient-owned \u00b7 registered to " + p.DisplayName, 15, UiKit.Muted));
            var r2 = UiKit.Row(); r2.style.marginTop = 6;
            _dot = UiKit.Dot(18); r2.Add(_dot);
            _link = UiKit.L("", 24, UiKit.Text, true); _link.style.marginLeft = 8; r2.Add(_link);
            Root.Add(r2);
            var r3 = UiKit.Row(); r3.style.marginTop = 8;
            r3.Add(UiKit.L("RINGS", 17, UiKit.Muted, true)); r3.Add(UiKit.Gap(10));
            for (int i = 0; i < 4; i++)
            {
                var c = new VisualElement(); c.style.width = 52; c.style.height = 18; c.style.marginRight = 8; UiKit.Radius(c, 4);
                var n = UiKit.L((i + 1).ToString(), 13, UiKit.Bg, true); n.style.unityTextAlign = TextAnchor.MiddleCenter; n.style.flexGrow = 1; c.Add(n);
                _ch[i] = c; r3.Add(c);
            }
            Root.Add(r3);
            var r4 = UiKit.Row(); r4.style.marginTop = 10;
            _hr = UiKit.L("", 34, UiKit.Text, true); _sp = UiKit.L("", 34, UiKit.Text, true); _sp.style.marginLeft = 28;
            r4.Add(_hr); r4.Add(_sp);
            Root.Add(r4);
            var sim = UiKit.L("SIMULATED \u00b7 demonstration values", 15, UiKit.Sim, true); Root.Add(sim);
            _tx = UiKit.L("", 17, UiKit.Muted); _tx.style.marginTop = 6; Root.Add(_tx);
            _alert = UiKit.L("", 18, UiKit.Warn, true); Root.Add(_alert);
        }

        public void Bind(MonitorFrame f)
        {
            var w = f.WristUnit;
            _clock.text = DemoClock.Local(f.TimeUtc).ToString("HH:mm:ss");
            _dot.style.backgroundColor = UiKit.Of(w.Link);
            _link.text = Labels.Of(w.Link);
            _link.style.color = UiKit.Of(w.Link);
            var rings = f.Devices.Where(d => d.Kind == DeviceKind.RingChannel).ToList();
            for (int i = 0; i < 4 && i < rings.Count; i++)
                _ch[i].style.backgroundColor = rings[i].Usable ? UiKit.Ok : rings[i].Link == LinkState.Connected ? UiKit.Warn : UiKit.Unavail;
            var hr = f.Measurements[Kinds.HeartRate]; var sp = f.Measurements[Kinds.SpO2];
            _hr.text = "HR " + (hr.Value.HasValue ? ThresholdEvaluator.Fmt(Kinds.HeartRate, hr.Value.Value) : hr.Status == MeasurementStatus.Stale ? "STALE" : "--");
            _sp.text = "SpO\u2082 " + (sp.Value.HasValue ? ThresholdEvaluator.Fmt(Kinds.SpO2, sp.Value.Value) + "%" : sp.Status == MeasurementStatus.Stale ? "STALE" : "--");
            _hr.style.color = hr.Alert == AlertLevel.Limit ? UiKit.Limit : hr.Alert == AlertLevel.Warning ? UiKit.Warn : hr.Value.HasValue ? UiKit.Text : UiKit.Stale;
            _sp.style.color = sp.Alert == AlertLevel.Limit ? UiKit.Limit : sp.Alert == AlertLevel.Warning ? UiKit.Warn : sp.Value.HasValue ? UiKit.Text : UiKit.Stale;
            _tx.text = w.Link == LinkState.Connected ? "\u2191 Sending to THODAR record" : "\u2715 Not transmitting";
            _tx.style.color = w.Link == LinkState.Connected ? UiKit.Ok : UiKit.Warn;
            var top = f.ActiveAlerts.OrderByDescending(m => m.Alert).FirstOrDefault();
            _alert.text = top == null ? "" : (top.Alert == AlertLevel.Limit ? "\u25b2 LIMIT: " : "\u25b2 ") + top.Name;
            _alert.style.color = top == null ? UiKit.Warn : UiKit.Of(top.Alert);
        }
    }
}
