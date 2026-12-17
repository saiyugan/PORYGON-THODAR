using System;
using System.Collections.Generic;
using System.Linq;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>Screen overlay (1600 x 900 logical): header, patient + devices, measurements, trends, timeline, controls.</summary>
    public sealed class OverlayUi
    {
        public readonly VisualElement Root;
        public VisualElement Stage { get; }
        private readonly ThodarApp _app;
        private readonly Label _clock, _scenario, _progressText;
        private readonly VisualElement _left, _right, _bottom, _progress, _alertBar;
        private readonly Label _alertText;
        private readonly MeasurementCard[] _cards;
        private readonly DeviceList _devices;
        private readonly TrendPanel _trend;
        private readonly EventList _events;
        private readonly Button _play, _xray;
        private readonly Dictionary<ScenarioId, Button> _scen = new Dictionary<ScenarioId, Button>();
        private readonly Dictionary<string, Button> _views = new Dictionary<string, Button>();

        private const float Header = 58, StoryH = 38, Top = Header + StoryH, Side = 12, LeftW = 350, RightW = 372, BottomH = 205, Controls = 84;

        public OverlayUi(ThodarApp app, PatientProfile p)
        {
            _app = app;
            Root = new VisualElement { name = "thodar-overlay" };
            Root.style.position = Position.Absolute; Root.style.left = Root.style.top = Root.style.right = Root.style.bottom = 0;
            Root.pickingMode = PickingMode.Ignore;

            // header
            var head = UiKit.Row(); head.AddToClassList("ui-block");
            Abs(head, 0, 0, 0, float.NaN); head.style.height = Header;
            head.style.backgroundColor = new Color(UiKit.Bg.r, UiKit.Bg.g, UiKit.Bg.b, 0.94f);
            head.style.paddingLeft = head.style.paddingRight = 16;
            UiKit.Border(head, UiKit.Line, 0); head.style.borderBottomWidth = 1;
            head.Add(UiKit.L("THODAR", 26, UiKit.Accent, true));
            head.Add(UiKit.Gap(18));
            foreach (var (m, t) in new[] { (AppMode.Monitoring, "Monitoring"), (AppMode.PatientApp, "Patient app"), (AppMode.RecordQr, "Record & QR"), (AppMode.Reports, "Hourly reports"), (AppMode.Ver, "V\u0113r") })
            { var b = UiKit.Btn(t, () => _app.SetMode(m), 13); _modes[m] = b; head.Add(b); }
            head.Add(UiKit.Grow());
            var chip = UiKit.Box(UiKit.PanelHi, 16, 8); chip.style.flexDirection = FlexDirection.Row; chip.style.alignItems = Align.Center;
            var cd = UiKit.Dot(8); cd.style.backgroundColor = UiKit.Accent; chip.Add(cd);
            var cl = UiKit.L("  " + p.DisplayName + " \u00b7 " + p.PatientId, 14, UiKit.Text, true); chip.Add(cl);
            head.Add(chip);
            head.Add(UiKit.Gap(12));
            var sim = new UiKit.Badge(12); sim.Set("SIMULATED \u00b7 SYNTHETIC", UiKit.Sim, true); head.Add(sim.Root);
            head.Add(UiKit.Gap(14));
            _clock = UiKit.L("", 16, UiKit.Text, true); head.Add(_clock);
            Root.Add(head);

            // story bar: the 5-minute demo in six steps
            var story = UiKit.Row(); story.AddToClassList("ui-block");
            Abs(story, Header, 0, 0, float.NaN); story.style.height = StoryH;
            story.style.backgroundColor = new Color(UiKit.Panel.r, UiKit.Panel.g, UiKit.Panel.b, 0.94f);
            story.style.paddingLeft = story.style.paddingRight = 16; story.style.borderBottomWidth = 1; story.style.borderBottomColor = UiKit.Line;
            story.Add(UiKit.L("DEMO STORY", 11, UiKit.Muted, true)); story.Add(UiKit.Gap(10));
            for (int i = 0; i < ThodarApp.StorySteps.Length; i++)
            { int k = i; var b = UiKit.Btn((i + 1) + " \u00b7 " + ThodarApp.StorySteps[i], () => _app.Story(k), 12); _story.Add(b); story.Add(b); }
            story.Add(UiKit.Grow());
            _storyNote = UiKit.L("", 11, UiKit.Muted); story.Add(_storyNote);
            Root.Add(story);

            // alert strip + scenario caption (top of the stage)
            var topBand = UiKit.Col(); topBand.pickingMode = PickingMode.Ignore;
            Abs(topBand, Top + 8, Side + LeftW + 12, Side + RightW + 12, float.NaN);
            _alertBar = UiKit.Row(); _alertBar.AddToClassList("ui-block"); UiKit.Radius(_alertBar, 8);
            _alertBar.style.paddingLeft = _alertBar.style.paddingRight = 12; _alertBar.style.paddingTop = _alertBar.style.paddingBottom = 7;
            _alertText = UiKit.L("", 14, UiKit.Bg, true); _alertBar.Add(_alertText);
            topBand.Add(_alertBar);
            _scenario = UiKit.L("", 13, UiKit.Text); _scenario.style.marginTop = 6;
            _scenario.style.backgroundColor = new Color(0, 0, 0, 0.45f); _scenario.style.paddingLeft = _scenario.style.paddingRight = 10;
            _scenario.style.paddingTop = _scenario.style.paddingBottom = 4; UiKit.Radius(_scenario, 6); _scenario.style.alignSelf = Align.FlexStart;
            topBand.Add(_scenario);
            Root.Add(topBand);

            // left column: patient + devices
            _left = new ScrollView(ScrollViewMode.Vertical); _left.AddToClassList("ui-block");
            Abs(_left, Top + 8, Side, float.NaN, BottomH + 18); _left.style.width = LeftW;
            _left.Add(new PatientCard(p, 0.92f).Root);
            _devices = new DeviceList(0.92f); _left.Add(_devices.Root);
            Platform = new PlatformCard(0.92f, false); Platform.Root.style.marginTop = 8; _left.Add(Platform.Root);
            Root.Add(_left);

            // right column: measurements
            _right = new ScrollView(ScrollViewMode.Vertical); _right.AddToClassList("ui-block");
            Abs(_right, Top + 8, float.NaN, Side, BottomH + 18); _right.style.width = RightW;
            var mh = UiKit.L("MEASUREMENTS \u00b7 fused estimate from the wrist unit", 10, UiKit.Accent, true); mh.style.marginBottom = 6; _right.Add(mh);
            _cards = Kinds.All.Select(k => new MeasurementCard(k, 0.9f)).ToArray();
            foreach (var c in _cards) _right.Add(c.Root);
            Root.Add(_right);

            // bottom: trends + timeline
            _bottom = UiKit.Row(); _bottom.style.alignItems = Align.Stretch; _bottom.pickingMode = PickingMode.Ignore;
            Abs(_bottom, float.NaN, Side, Side, Side); _bottom.style.height = BottomH;
            _trend = new TrendPanel(0.95f, 120); _trend.Root.style.flexGrow = 1.25f; _trend.Root.style.flexBasis = 0;
            _events = new EventList(0.95f); _events.Root.style.flexGrow = 1; _events.Root.style.flexBasis = 0; _events.Root.style.marginLeft = 10;
            _bottom.Add(_trend.Root); _bottom.Add(_events.Root);
            Root.Add(_bottom);

            // controls (bottom of the stage)
            var ctl = UiKit.Col(); ctl.AddToClassList("ui-block");
            Abs(ctl, float.NaN, Side + LeftW + 12, Side + RightW + 12, BottomH + 18);
            ctl.style.backgroundColor = new Color(UiKit.Bg.r, UiKit.Bg.g, UiKit.Bg.b, 0.88f); UiKit.Radius(ctl, 10);
            ctl.style.paddingLeft = ctl.style.paddingRight = ctl.style.paddingTop = ctl.style.paddingBottom = 7;
            var r1 = UiKit.Row(); r1.style.flexWrap = Wrap.Wrap; r1.style.justifyContent = Justify.Center;
            foreach (var (id, t) in new[] { (ScenarioId.Normal, "1 Normal"), (ScenarioId.Abnormal, "2 Abnormal"), (ScenarioId.Disconnection, "3 Disconnect"),
                                            (ScenarioId.MissingData, "4 Missing data"), (ScenarioId.Reconnection, "5 Reconnect"), (ScenarioId.Guided, "Guided 1\u21925") })
            { var b = UiKit.Btn(t, () => _app.SelectScenario(id), 12); _scen[id] = b; r1.Add(b); }
            r1.Add(UiKit.Gap(8));
            _play = UiKit.Btn("Pause", () => _app.TogglePlay(), 12); r1.Add(_play);
            r1.Add(UiKit.Btn("Restart", () => _app.Restart(), 12));
            var sp = UiKit.Btn("1\u00d7", () => _app.CycleSpeed(), 12); r1.Add(sp);
            _speedBtn = sp;
            ctl.Add(r1);
            _progress = new VisualElement(); _progress.style.height = 4; _progress.style.backgroundColor = UiKit.Line; _progress.style.marginTop = 6; _progress.style.marginBottom = 4; UiKit.Radius(_progress, 2);
            _progressFill = new VisualElement(); _progressFill.style.height = Length.Percent(100); _progressFill.style.backgroundColor = UiKit.Accent; UiKit.Radius(_progressFill, 2);
            _progress.Add(_progressFill);
            ctl.Add(_progress);
            var r2 = UiKit.Row(); r2.style.justifyContent = Justify.Center;
            _progressText = UiKit.L("", 11, UiKit.Muted); _progressText.style.marginRight = 10; r2.Add(_progressText);
            r2.Add(UiKit.L("View:", 11, UiKit.Muted));
            foreach (var v in ThodarApp.Views) { var b = UiKit.Btn(v, () => _app.SetView(v), 12); _views[v] = b; r2.Add(b); }
            _xray = UiKit.Btn("Internals", () => _app.ToggleXray(), 12); r2.Add(_xray);
            _wireless = UiKit.Btn("Wired", () => _app.ToggleWireless(), 12); r2.Add(_wireless);
            r2.Add(UiKit.Btn("Hide UI (H)", () => _app.ToggleUi(), 12));
            ctl.Add(r2);
            Root.Add(ctl);

            // stage = free area for the 3D view (camera composition)
            Stage = new VisualElement { name = "stage" }; Stage.pickingMode = PickingMode.Ignore;
            Abs(Stage, Top + 70, Side + LeftW + 12, Side + RightW + 12, BottomH + 18 + Controls);
            Root.Insert(0, Stage);

            var foot = UiKit.L("Demonstration only \u00b7 synthetic patient \u00b7 simulated readings \u00b7 threshold flags only: no diagnosis, no prediction, no treatment advice \u00b7 wearable dimensions are visual placeholders", 10, UiKit.Muted);
            Abs(foot, float.NaN, Side + 4, float.NaN, 0); foot.pickingMode = PickingMode.Ignore;
            Root.Add(foot);

            // product views (full width under the header; the 3D view stays behind, dimmed)
            ModeHost = UiKit.Col(); ModeHost.AddToClassList("ui-block");
            Abs(ModeHost, Top + 8, Side, Side, 20);
            ModeHost.style.backgroundColor = new Color(UiKit.Bg.r, UiKit.Bg.g, UiKit.Bg.b, 0.965f); UiKit.Radius(ModeHost, 12);
            ModeHost.style.paddingLeft = ModeHost.style.paddingRight = ModeHost.style.paddingTop = ModeHost.style.paddingBottom = 14;
            ModeHost.style.display = DisplayStyle.None;
            Ver = new VerPanel(app); Reports = new ReportsPanel(app); Qr = new RecordQrPanel(); PatientApp = new PatientAppPanel();
            Root.Add(ModeHost);
        }

        public readonly VisualElement ModeHost;
        public readonly VerPanel Ver;
        public readonly ReportsPanel Reports;
        public readonly RecordQrPanel Qr;
        public readonly PatientAppPanel PatientApp;
        public readonly PlatformCard Platform;
        private readonly Dictionary<AppMode, Button> _modes = new Dictionary<AppMode, Button>();
        private readonly List<Button> _story = new List<Button>();
        private readonly Label _storyNote;
        private readonly Button _wireless;
        private AppMode _shown = (AppMode)(-1);

        /// <summary>Show the panel for a product mode (Monitoring hides the host).</summary>
        public void ShowMode(AppMode m)
        {
            if (_shown == m) return;
            _shown = m;
            ModeHost.Clear();
            ModeHost.style.display = m == AppMode.Monitoring ? DisplayStyle.None : DisplayStyle.Flex;
            VisualElement v = m == AppMode.Ver ? Ver.Root : m == AppMode.Reports ? Reports.Root : m == AppMode.RecordQr ? Qr.Root : m == AppMode.PatientApp ? PatientApp.Root : null;
            if (v != null) ModeHost.Add(v);
        }

        public void TickProduct(ProductState st)
        {
            foreach (var kv in _modes) UiKit.SetActive(kv.Value, kv.Key == _app.Mode, UiKit.Accent);
            for (int i = 0; i < _story.Count; i++) UiKit.SetActive(_story[i], i == _app.StoryStep, UiKit.Hex("E0A458"));
            _storyNote.text = _app.StoryStep >= 0 ? ThodarApp.StoryNotes[_app.StoryStep] : "Click a step, or use the mode buttons above";
            _wireless.text = _app.wearable != null && _app.wearable.Wireless ? "Wireless concept" : "Wired (as modelled)";
            Platform.Bind(st);
            switch (_app.Mode)
            {
                case AppMode.Ver: Ver.Refresh(st); break;
                case AppMode.Reports: Reports.Refresh(st); break;
                case AppMode.RecordQr: Qr.Refresh(st); break;
                case AppMode.PatientApp: PatientApp.Refresh(st); break;
            }
        }

        private readonly Button _speedBtn;
        private readonly VisualElement _progressFill;

        private static void Abs(VisualElement e, float top, float left, float right, float bottom)
        {
            e.style.position = Position.Absolute;
            if (!float.IsNaN(top)) e.style.top = top;
            if (!float.IsNaN(left)) e.style.left = left;
            if (!float.IsNaN(right)) e.style.right = right;
            if (!float.IsNaN(bottom)) e.style.bottom = bottom;
        }

        public void SetCompact(bool compact)
        {
            var d = compact ? DisplayStyle.None : DisplayStyle.Flex;
            _left.style.display = d; _right.style.display = d; _bottom.style.display = d;
            foreach (var kv in _views) UiKit.SetActive(kv.Value, kv.Key == _app.ViewName, UiKit.Accent);
        }

        public void Bind(MonitorFrame f, MonitorEngine e)
        {
            for (int i = 0; i < _cards.Length; i++) _cards[i].Bind(f.Measurements[Kinds.All[i]], e.ThresholdsFor(Kinds.All[i]), f.Patient, f.TimeUtc);
            _devices.Bind(f);
            _trend.Bind(e, f.TimeUtc);
            _events.Bind(e.Events);
            _clock.text = DemoClock.Fmt(f.TimeUtc) + " \u00b7 demo clock";
            _scenario.text = "Scenario: " + f.ScenarioCaption;
            AlertBar.Apply(_alertBar, _alertText, f);
        }

        /// <summary>Per-frame: buttons and progress.</summary>
        public void Tick()
        {
            var r = _app.Runner;
            foreach (var kv in _scen) UiKit.SetActive(kv.Value, kv.Key == r.Scenario, UiKit.Accent);
            foreach (var kv in _views) UiKit.SetActive(kv.Value, kv.Key == _app.ViewName, UiKit.Accent);
            UiKit.SetActive(_xray, _app.wearable != null && _app.wearable.Xray, UiKit.Accent);
            _play.text = r.Finished ? "Replay" : _app.Playing ? "Pause" : "Play";
            _speedBtn.text = _app.Speed.ToString("0") + "\u00d7";
            double dur = r.Source.DurationSeconds;
            _progressFill.style.width = Length.Percent((float)(100 * r.Time / dur));
            _progressText.text = ScenarioCatalog.Get(r.Scenario).Title + " \u00b7 " + Math.Floor(r.Time) + " / " + dur + " s";
        }
    }
}
