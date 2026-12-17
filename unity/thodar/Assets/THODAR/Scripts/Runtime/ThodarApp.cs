using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Neram.Unity;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;
#if THODAR_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

namespace Thodar.Unity
{
    /// <summary>
    /// THODAR bedside digital twin. Drives the deterministic demo (DemoRunner), the screen overlay, the bedside monitor
    /// dashboard (RenderTexture on the monitor screen), the wrist unit display and the wearable LEDs.
    /// Unity only visualises: patient records, permissions and history belong to the THODAR backend and apps.
    /// Keys: 1-5 scenarios, G guided demo, Space pause, R restart, V next camera view, X internals, H hide UI,
    /// M next product view, W wired / wireless concept.
    /// </summary>
    public sealed class ThodarApp : MonoBehaviour
    {
        public UIDocument overlay;
        public CameraRig rig;
        public Renderer monitorScreen;
        public Renderer wristScreen;
        public ThodarWearableView wearable;
        public CameraPreset presetBedside, presetHand, presetWrist, presetMonitor;
        public ScenarioId startScenario = ScenarioId.Guided;
        public bool startPlaying = true;

        public DemoRunner Runner { get; private set; }
        public float Speed { get; private set; } = 1f;
        public bool Playing { get; private set; }
        public string ViewName { get; private set; } = "Bedside";
        public ProductState Product { get; private set; }
        public AppMode Mode { get; private set; } = AppMode.Monitoring;
        public int StoryStep { get; private set; } = -1;

        public static readonly string[] StorySteps = { "Wearable", "Monitoring", "Record & QR", "Hourly reports", "V\u0113r", "Unified" };
        public static readonly string[] StoryNotes =
        {
            "Patient-owned four-ring wearable: index, middle, ring, little finger; wrist unit fuses one estimate",
            "Guided monitoring: normal, abnormal, disconnection, missing data, reconnection (simulated)",
            "Wearable QR \u2192 phone camera \u2192 complete record in a browser (simulated, not scannable)",
            "Reports generate automatically each completed hour (accelerated clock)",
            "Draft furosemide may be treating an amlodipine side effect: a question for the clinician",
            "One record: bedside monitor shows wearable, V\u0113r review status and the latest report",
        };

        private MonitorDashboard _monitor;
        private WristDisplay _wrist;
        private RenderTexture _monitorRt, _wristRt;
        private UIDocument _monitorDoc, _wristDoc;
        private OverlayUi _ui;
        private bool _uiHidden;

        private void Start()
        {
            Runner = new DemoRunner(startScenario);
            Playing = startPlaying;
            var patient = Runner.Engine.Patient;
            Product = new ProductState(patient);
            var baseSettings = overlay != null ? overlay.panelSettings : null;
            if (monitorScreen != null) { _monitor = new MonitorDashboard(patient); _monitorDoc = MakeRtPanel("THODAR_MonitorPanel", 1600, 1000, baseSettings, monitorScreen, _monitor.Root, out _monitorRt); }
            if (wristScreen != null) { _wrist = new WristDisplay(patient); _wristDoc = MakeRtPanel("THODAR_WristPanel", 480, 360, baseSettings, wristScreen, _wrist.Root, out _wristRt); }
            if (overlay != null) { _ui = new OverlayUi(this, patient); overlay.rootVisualElement.Clear(); overlay.rootVisualElement.Add(_ui.Root); }
            SetView("Bedside", true);
            Refresh();
            var capture = CaptureRequest();
            if (capture != null) StartCoroutine(CaptureRun(capture));
        }

        private void OnDestroy()
        {
            if (_monitorRt != null) _monitorRt.Release();
            if (_wristRt != null) _wristRt.Release();
        }

        /// <summary>UI Toolkit panel rendered into a texture shown on a 3D screen.</summary>
        private UIDocument MakeRtPanel(string name, int w, int h, PanelSettings baseSettings, Renderer screen, VisualElement content, out RenderTexture rt)
        {
            rt = new RenderTexture(w, h, 24, RenderTextureFormat.ARGB32) { name = name + "_RT", antiAliasing = 1, useMipMap = true, autoGenerateMips = true };
            rt.Create();
            var ps = ScriptableObject.CreateInstance<PanelSettings>();
            ps.name = name + "_Settings";
            ps.targetTexture = rt;
            ps.scaleMode = PanelScaleMode.ConstantPixelSize;
            ps.scale = 1f;
            ps.clearColor = true;
            ps.colorClearValue = Color.black;
            if (baseSettings != null) ps.themeStyleSheet = baseSettings.themeStyleSheet;
            var go = new GameObject(name);
            go.transform.SetParent(transform, false);
            go.SetActive(false);
            var doc = go.AddComponent<UIDocument>();
            doc.panelSettings = ps;
            go.SetActive(true);
            doc.rootVisualElement.Add(content);
            var shader = Shader.Find("Universal Render Pipeline/Unlit");
            var mat = new Material(shader != null ? shader : Shader.Find("Unlit/Texture")) { name = name + "_Mat" };
            if (mat.HasProperty("_BaseMap")) mat.SetTexture("_BaseMap", rt);
            if (mat.HasProperty("_MainTex")) mat.SetTexture("_MainTex", rt);
            if (mat.HasProperty("_BaseColor")) mat.SetColor("_BaseColor", Color.white);
            screen.sharedMaterial = mat;
            return doc;
        }

        private void Update()
        {
            HandleKeys();
            if (Playing && Runner.Advance(Time.unscaledDeltaTime * Speed)) Refresh();
            if (Product.ReportsPlaying) Product.AdvanceReports(Time.unscaledDeltaTime * Product.ReportSpeed);
            _ui?.TickProduct(Product);
            _monitor?.Platform.Bind(Product);
            if (Runner.Finished && Playing) Playing = false;
            if (wearable != null && Runner.Engine.Last != null) wearable.Bind(Runner.Engine.Last);   // LED blink
            _ui?.Tick();
            UpdateStage();
        }

        public void Refresh()
        {
            var f = Runner.Engine.Last;
            if (f == null) return;
            _monitor?.Bind(f, Runner.Engine);
            _wrist?.Bind(f);
            wearable?.Bind(f);
            _ui?.Bind(f, Runner.Engine);
        }

        // ------------------------------------------------------------------ controls (UI buttons and keys)
        public void SelectScenario(ScenarioId id) { Runner.Restart(id); Playing = true; Refresh(); }
        public void Restart() { Runner.Restart(Runner.Scenario); Playing = true; Refresh(); }
        public void TogglePlay() { if (Runner.Finished) Restart(); else Playing = !Playing; }
        public void CycleSpeed() { Speed = Speed >= 4f ? 1f : Speed * 2f; }
        public void JumpTo(ScenarioId id, double t) { Runner.Restart(id); Runner.Advance(t); Refresh(); }
        public void ToggleXray() { if (wearable != null) wearable.SetXray(!wearable.Xray); }
        public void ToggleUi() { _uiHidden = !_uiHidden; if (_ui != null) _ui.Root.style.display = _uiHidden ? DisplayStyle.None : DisplayStyle.Flex; }

        public static readonly string[] Views = { "Bedside", "Hand & rings", "Wrist unit", "Monitor" };

        public void SetView(string view, bool instant = false)
        {
            ViewName = view;
            var p = view == "Hand & rings" ? presetHand : view == "Wrist unit" ? presetWrist : view == "Monitor" ? presetMonitor : presetBedside;
            if (rig != null && p != null) rig.GoTo(p, instant);
            _ui?.SetCompact(view == "Monitor");
        }

        public void SetMode(AppMode m)
        {
            Mode = m;
            _ui?.ShowMode(m);
            if (m == AppMode.Monitoring) _ui?.SetCompact(ViewName == "Monitor");
        }

        public void NextMode() => SetMode((AppMode)(((int)Mode + 1) % 5));
        public void ToggleWireless() { if (wearable != null) wearable.SetWireless(!wearable.Wireless); }

        /// <summary>The six-step demo story (about five minutes).</summary>
        public void Story(int step)
        {
            StoryStep = step;
            switch (step)
            {
                case 0: SetMode(AppMode.Monitoring); SelectScenario(ScenarioId.Normal); SetView("Hand & rings"); break;
                case 1: SetMode(AppMode.Monitoring); SelectScenario(ScenarioId.Guided); SetView("Bedside"); break;
                case 2: Product.QrStep = 0; Product.Touch(); SetMode(AppMode.RecordQr); StartCoroutine(QrWalk()); break;
                case 3: SetMode(AppMode.Reports); if (Product.Reports.Finished) Product.ResetReports(); Product.ReportsPlaying = true; Product.Touch(); break;
                case 4: Product.VerShowRavi = false; Product.SelectedFinding = 0; Product.Touch(); SetMode(AppMode.Ver); break;
                default: SetMode(AppMode.Monitoring); SetView("Monitor"); break;
            }
        }

        private IEnumerator QrWalk()
        {
            for (int k = 1; k <= 2; k++)
            {
                yield return new WaitForSecondsRealtime(4f);
                if (Mode != AppMode.RecordQr || StoryStep != 2) yield break;
                Product.QrStep = k; Product.Touch();
            }
        }

        public void NextView() => SetView(Views[(Array.IndexOf(Views, ViewName) + 1) % Views.Length]);

        private void HandleKeys()
        {
#if THODAR_INPUT_SYSTEM
            var k = Keyboard.current;
            if (k == null) return;
            if (k.digit1Key.wasPressedThisFrame) SelectScenario(ScenarioId.Normal);
            if (k.digit2Key.wasPressedThisFrame) SelectScenario(ScenarioId.Abnormal);
            if (k.digit3Key.wasPressedThisFrame) SelectScenario(ScenarioId.Disconnection);
            if (k.digit4Key.wasPressedThisFrame) SelectScenario(ScenarioId.MissingData);
            if (k.digit5Key.wasPressedThisFrame) SelectScenario(ScenarioId.Reconnection);
            if (k.gKey.wasPressedThisFrame) SelectScenario(ScenarioId.Guided);
            if (k.spaceKey.wasPressedThisFrame) TogglePlay();
            if (k.rKey.wasPressedThisFrame && (rig == null || !rig.FreeRoam)) Restart();
            if (k.vKey.wasPressedThisFrame) NextView();
            if (k.xKey.wasPressedThisFrame) ToggleXray();
            if (k.hKey.wasPressedThisFrame) ToggleUi();
            if (k.mKey.wasPressedThisFrame) NextMode();
            if (k.wKey.wasPressedThisFrame) ToggleWireless();
#endif
        }

        private void UpdateStage()
        {
            if (rig == null) return;
            if (_ui == null || _uiHidden || Mode != AppMode.Monitoring) { rig.ClearStage(); return; }
            var root = overlay.rootVisualElement;
            var st = _ui.Stage;
            if (root == null || st == null || root.layout.width <= 1) { rig.ClearStage(); return; }
            float s = Screen.width / root.layout.width;
            var b = st.worldBound;
            rig.SetStage(new Rect(b.x * s, Screen.height - (b.y + b.height) * s, b.width * s, b.height * s));
        }

        // ------------------------------------------------------------------ screenshot capture (for documentation)
        /// <summary>Capture is requested with the player argument -thodarCapture=&lt;folder&gt; or, in the Editor, by the file
        /// &lt;project&gt;/Temp/thodar_capture.txt containing the folder (written by THODAR > Capture screenshots).</summary>
        private static string CaptureRequest()
        {
            foreach (var a in Environment.GetCommandLineArgs())
                if (a.StartsWith("-thodarCapture=", StringComparison.Ordinal)) return a.Substring("-thodarCapture=".Length).Trim('"');
            var flag = Path.Combine(Path.GetDirectoryName(Application.dataPath) ?? ".", "Temp", "thodar_capture.txt");
            if (Application.isEditor && File.Exists(flag)) { var d = File.ReadAllText(flag).Trim(); File.Delete(flag); return d; }
            return null;
        }

        /// <summary>Screenshot plan: scenario/time/view for the 3D scene, plus the product view and how to prepare it.</summary>
        public static readonly (string file, ScenarioId id, double t, string view, bool xray, AppMode mode, string prep)[] Shots =
        {
            ("01_bedside_overview.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.Monitoring, ""),
            ("02_hand_four_rings_wires.png", ScenarioId.Normal, 20, "Hand & rings", false, AppMode.Monitoring, ""),
            ("03_hand_wireless_concept.png", ScenarioId.Normal, 20, "Hand & rings", false, AppMode.Monitoring, "wireless"),
            ("04_wrist_processing_unit.png", ScenarioId.Normal, 20, "Wrist unit", false, AppMode.Monitoring, ""),
            ("05_wrist_unit_internals.png", ScenarioId.Normal, 20, "Wrist unit", true, AppMode.Monitoring, ""),
            ("06_scenario2_abnormal_alert.png", ScenarioId.Abnormal, 34, "Bedside", false, AppMode.Monitoring, ""),
            ("07_scenario3_ring4_disconnected.png", ScenarioId.Disconnection, 22, "Hand & rings", false, AppMode.Monitoring, ""),
            ("08_scenario4_missing_data_monitor.png", ScenarioId.MissingData, 30, "Monitor", false, AppMode.Monitoring, ""),
            ("09_scenario5_reconnected_timeline.png", ScenarioId.Reconnection, 45, "Monitor", false, AppMode.Monitoring, ""),
            ("10_hourly_reports_list_and_detail.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.Reports, "reports:1"),
            ("11_hourly_report_spo2_gap.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.Reports, "reports:2"),
            ("12_qr_full_record_preview.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.RecordQr, "qr:2"),
            ("13_patient_app_medicines_why.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.PatientApp, "app:Medicines"),
            ("14_ver_cascade_roots.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.Ver, "ver:0"),
            ("15_ver_negative_control.png", ScenarioId.Normal, 20, "Bedside", false, AppMode.Ver, "ver:ravi"),
            ("16_unified_bedside_monitor.png", ScenarioId.Guided, 95, "Monitor", false, AppMode.Monitoring, "unified"),
        };

        private void Prep(string prep)
        {
            if (wearable != null) wearable.SetWireless(prep == "wireless");
            if (prep.StartsWith("reports:") || prep.StartsWith("qr:") || prep.StartsWith("app:") || prep == "unified")
                if (!Product.Reports.Finished) Product.AdvanceReports(4 * 3600);
            if (prep.StartsWith("reports:")) Product.SelectedReport = int.Parse(prep.Substring(8));
            if (prep.StartsWith("qr:")) Product.QrStep = int.Parse(prep.Substring(3));
            if (prep.StartsWith("app:") && _ui != null) _ui.PatientApp.Tab = prep.Substring(4);
            if (prep.StartsWith("ver:")) { Product.VerShowRavi = prep == "ver:ravi"; Product.SelectedFinding = Product.VerShowRavi ? 0 : int.Parse(prep.Substring(4)); }
            Product.ReportsPlaying = false;
            Product.Touch();
        }

        private IEnumerator CaptureRun(string dir)
        {
            Directory.CreateDirectory(dir);
            var log = new List<string> { "THODAR capture " + DateTime.Now.ToString("u") + " screen " + Screen.width + "x" + Screen.height };
            yield return new WaitForSecondsRealtime(2f);
            foreach (var s in Shots)
            {
                Playing = false;
                JumpTo(s.id, s.t);
                if (wearable != null && wearable.Xray != s.xray) wearable.SetXray(s.xray);
                Prep(s.prep);
                SetView(s.view, true);
                SetMode(s.mode);
                yield return new WaitForSecondsRealtime(1.4f);
                var path = Path.Combine(dir, s.file);
                ScreenCapture.CaptureScreenshot(path);
                yield return new WaitForSecondsRealtime(0.8f);
                log.Add(s.file + " scenario " + s.id + " t=" + s.t + " view " + s.view + " mode " + s.mode + " prep '" + s.prep + "' -> " + (File.Exists(path) ? "written" : "NOT WRITTEN"));
            }
            if (wearable != null) { wearable.SetXray(false); wearable.SetWireless(false); }
            File.WriteAllLines(Path.Combine(dir, "capture_log.txt"), log);
            yield return new WaitForSecondsRealtime(0.5f);
#if UNITY_EDITOR
            UnityEditor.EditorApplication.isPlaying = false;
#else
            Application.Quit();
#endif
        }
    }
}
