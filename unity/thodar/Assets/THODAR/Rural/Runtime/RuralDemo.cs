using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.UIElements;
#if THODAR_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

namespace Thodar.Rural
{
    /// <summary>
    /// THODAR rural maternal-care demonstration.
    /// A presenter steps through Selvi's journey: ASHA home visit -> referral -> nurse at the PHC ->
    /// outcome back to the ASHA worker. When the THODAR demo backend is running, every step is a real,
    /// permission-checked API call on the SAME record the THODAR Field app shows (live panel on the right).
    /// Without the backend the scene still runs and says that it is narration only.
    /// </summary>
    [RequireComponent(typeof(UIDocument))]
    public sealed class RuralDemo : MonoBehaviour
    {
        public Material[] palette;
        public string backendUrl = "http://127.0.0.1:8772";
        public string demoDir = @"E:\THODAR_demo";
        public string launcherName = "Start_THODAR_Demo.cmd";

        private RuralWorld _world;
        private Camera _cam;
        private Vector3 _camPos, _camLook;
        private readonly ThodarLiveClient _api = new ThodarLiveClient();
        private int _step = -1;
        private bool _busy, _autorun;
        private string _selviId, _muthuId, _referralId, _phcId, _visitId;

        // UI
        private VisualElement _stepsBox, _logBox, _refTrack;
        private Label _title, _text, _live, _patientLbl, _refStatus;
        private Button _primary, _appBtn, _elderBtn, _restartBtn;
        private readonly List<Label> _stepLabels = new List<Label>();

        private static readonly Color Teal = Hex("0F5F59"), Ink = Hex("14202B"), Muted = Hex("5D6B77"), Card = new Color(1, 1, 1, 0.96f),
            Ok = Hex("157A52"), Warn = Hex("8A5A00"), Err = Hex("B42318"), Sim = Hex("6B3FC2"), Line = Hex("D9E0E6");

        private struct Step { public string Label, Title, Text, Button; public Func<IEnumerator> Run; }
        private Step[] _steps;

        private static Color Hex(string h) { ColorUtility.TryParseHtmlString("#" + h, out var c); return c; }

        // ------------------------------------------------------------------ life cycle
        private void Awake()
        {
            _autorun = Environment.GetCommandLineArgs().Length > 0 && Array.IndexOf(Environment.GetCommandLineArgs(), "-thodar-autorun") >= 0;
            var args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == "-thodar-url") backendUrl = args[i + 1];
                if (args[i] == "-thodar-demo-dir") demoDir = args[i + 1];
            }
            _api.BaseUrl = backendUrl;
            _api.DemoDir = demoDir;
            _cam = Camera.main;
            RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = Hex("BFD9EA");
            RenderSettings.ambientEquatorColor = Hex("C9C2A6");
            RenderSettings.ambientGroundColor = Hex("6E6650");
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.Linear;
            RenderSettings.fogColor = Hex("CFE3EE");
            RenderSettings.fogStartDistance = 80;
            RenderSettings.fogEndDistance = 260;
            if (_cam) { _cam.clearFlags = CameraClearFlags.SolidColor; _cam.backgroundColor = Hex("CFE3EE"); _cam.farClipPlane = 400; }
            _world = new RuralWorld(palette, new GameObject("THODAR rural world").transform);
            _world.Build();
            DefineSteps();
            BuildUi();
            MoveCam("overview cam", new Vector3(-10, 0, 30), instant: true);
        }

        private IEnumerator Start()
        {
            _api.LoadCredentials();
            yield return _api.Health(ok => UpdateLive());
            ShowStep(-1);
            if (_autorun) StartCoroutine(AutoRun());
        }

        private void Update()
        {
            if (_cam)
            {
                _cam.transform.position = Vector3.Lerp(_cam.transform.position, _camPos, Time.deltaTime * 1.6f);
                var want = Quaternion.LookRotation(_camLook - _cam.transform.position, Vector3.up);
                _cam.transform.rotation = Quaternion.Slerp(_cam.transform.rotation, want, Time.deltaTime * 2.2f);
            }
#if THODAR_INPUT_SYSTEM
            var k = Keyboard.current;
            if (k != null && !_busy && (k.spaceKey.wasPressedThisFrame || k.rightArrowKey.wasPressedThisFrame)) Next();
#endif
        }

        private void MoveCam(string spot, Vector3 look, bool instant = false)
        {
            _camPos = _world.Spots[spot].position;
            _camLook = look;
            if (instant && _cam) { _cam.transform.position = _camPos; _cam.transform.LookAt(_camLook); }
        }
        private Vector3 P(string s) => _world.Spots[s].position;

        // ------------------------------------------------------------------ the story
        private void DefineSteps()
        {
            _steps = new[]
            {
                new Step { Label = "Start", Title = "Kurinji village", Button = "Begin community visit",
                    Text = "Selvi is 24 weeks pregnant and lives far from the health centre. She has no smartphone. Her ASHA worker, Meena, carries THODAR on her own device.",
                    Run = StepStart },
                new Step { Label = "Community visit", Title = "Meena visits Selvi at home", Button = "Open THODAR",
                    Text = "Meena walks to Selvi's home for the routine 24-week visit that THODAR listed on her 'Today' screen.",
                    Run = StepVisit },
                new Step { Label = "Open THODAR", Title = "Selvi's record, on Meena's device", Button = "Record visit",
                    Text = "Meena opens Selvi's record: the allergy and the care plan recorded at the PHC are right there, so she does not depend on memory or paper.",
                    Run = StepOpen },
                new Step { Label = "Record visit", Title = "Recording what Selvi reports", Button = "Create referral",
                    Text = "Selvi says she has had a headache since yesterday and her feet are swollen. Meena records exactly that, as an ASHA entry marked 'not verified'.",
                    Run = StepRecord },
                new Step { Label = "Create referral", Title = "Referral to Thenmalai PHC", Button = "Travel to the health centre",
                    Text = "The plan recorded by the PHC nurse says: refer if headache or swelling is reported. Meena (not THODAR) makes the decision and sends a referral. It stays on her list until it is closed.",
                    Run = StepRefer },
                new Step { Label = "Health centre", Title = "Arriving at Thenmalai PHC", Button = "Switch to nurse",
                    Text = "Selvi travels to the Primary Health Centre with Meena. Her record does not have to travel on paper: the PHC sees the same THODAR record.",
                    Run = StepTravel },
                new Step { Label = "Nurse", Title = "Nurse Revathi receives the referral", Button = "Review patient history",
                    Text = "Nurse Revathi signs in. The incoming referral is on her 'Today' screen with Meena's recorded reason.",
                    Run = StepNurse },
                new Step { Label = "Review history", Title = "Reviewing the continuous record", Button = "Record outcome",
                    Text = "Registration, earlier home visits, today's ASHA visit and the referral are in one timeline, with who recorded each entry and where.",
                    Run = StepReview },
                new Step { Label = "Record outcome", Title = "Assessment and outcome recorded", Button = "Return to ASHA worker",
                    Text = "The nurse records her assessment (synthetic entry) and the outcome for Meena. THODAR stores it; it does not interpret it or suggest treatment.",
                    Run = StepOutcome },
                new Step { Label = "Back to ASHA", Title = "Meena sees what happened at the PHC", Button = "Complete demonstration",
                    Text = "Back in the village, Meena's referral shows 'Seen — outcome recorded' with the nurse's note and the next follow-up. She notes it and closes the referral.",
                    Run = StepBack },
                new Step { Label = "Complete", Title = "One continuous journey", Button = "Restart",
                    Text = "Selvi's care moved from the village to the PHC and back without losing anything in between. That is THODAR's purpose.",
                    Run = StepDone },
            };
        }

        private void Next()
        {
            if (_busy) return;
            if (_step >= _steps.Length - 1) { Restart(); return; }
            StartCoroutine(RunStep(_step + 1));
        }

        private IEnumerator RunStep(int i)
        {
            _busy = true;
            _primary.SetEnabled(false);
            ShowStep(i);
            yield return _steps[i].Run();
            _busy = false;
            _primary.SetEnabled(true);
            ShowStep(i);
        }

        private void Restart()
        {
            StopAllCoroutines();
            _busy = false;
            _primary.SetEnabled(true);
            _world.Asha.Root.position = P("asha start");
            _world.Selvi.Root.position = P("selvi door");
            _referralId = _visitId = null;
            _step = -1;
            MoveCam("overview cam", new Vector3(-10, 0, 30));
            ShowStep(-1);
            Log("Restarted. (Data already recorded stays in THODAR; run Reset_THODAR_Demo.cmd for a clean database.)", Muted);
            if (_autorun) StartCoroutine(AutoRun());
        }

        private IEnumerator StepStart() { MoveCam("village cam", P("village look")); yield return new WaitForSeconds(1.2f); }

        private IEnumerator StepVisit()
        {
            MoveCam("village cam", P("village look"));
            yield return _world.Asha.WalkTo(new Vector3(-2, 0, -14));
            yield return _world.Asha.WalkTo(P("asha arrive"));
            _world.Asha.Face(_world.Selvi.Root.position);
            _world.Selvi.Face(_world.Asha.Root.position);
        }

        private IEnumerator StepOpen()
        {
            MoveCam("village cam", _world.Asha.Root.position + Vector3.up * 1.2f);
            if (!_api.Connected) { Log("Live record not connected: start Start_THODAR_Demo.cmd to use the real backend.", Warn); yield break; }
            bool ok = false;
            yield return _api.Login("asha.meena", o => ok = o);
            if (!ok) { Log("Sign-in failed: " + _api.LastError, Err); yield break; }
            Log("Signed in to THODAR as Meena (ASHA worker).", Ok);
            ThodarLiveClient.PatientItem p = null;
            yield return _api.FindPatient("Selvi", x => p = x);
            if (p == null) { Log("Selvi's record is not shared with this ASHA's facility.", Err); yield break; }
            _selviId = p.id;
            _patientLbl.text = "Patient: " + p.given_name + " " + p.family_name + " (synthetic)";
            ThodarLiveClient.AllergyItem[] al = null;
            yield return _api.Allergies(_selviId, x => al = x);
            if (al != null && al.Length > 0) Log("Allergy on record: " + al[0].substance + (string.IsNullOrEmpty(al[0].reaction) ? "" : " (" + al[0].reaction + ")"), Err);
            ThodarLiveClient.EncounterItem[] enc = null;
            yield return _api.Encounters(_selviId, x => enc = x);
            if (enc != null)
                foreach (var e in enc) if (e.reason != null && e.reason.Contains("Plan recorded")) { Log("Care plan from " + e.hospital_name + ": refer if headache, blurred vision or swelling is reported.", Teal); break; }
            ThodarLiveClient.ReportItem[] reps = null;
            yield return _api.Reports(_selviId, x => reps = x);
            if (reps != null) Log(reps.Length + " stored hourly reports from her wearable (SIMULATED data).", Sim);
        }

        private IEnumerator StepRecord()
        {
            if (!_api.Connected || _selviId == null) { Log("Narration only: the visit would be saved as an ASHA entry.", Warn); yield break; }
            ThodarLiveClient.Created c = null;
            var now = ThodarLiveClient.Now();
            yield return _api.Post("/patients/" + _selviId + "/encounters", ThodarLiveClient.Json("encounter_type", "community_visit", "status", "finished", "started_at", now,
                "reason", "Routine home visit (Unity demonstration). Reports: Headache, Swelling of feet or face"), x => c = x);
            if (c == null) { Log("Visit not saved: " + _api.LastError, Err); yield break; }
            _visitId = c.id;
            foreach (var s in new[] { "Headache", "Swelling of feet or face" })
                yield return _api.Post("/patients/" + _selviId + "/observations", ThodarLiveClient.Json("code", "symptom", "value_text", s, "observed_at", now, "encounter_id", _visitId), _ => { });
            Log("Visit saved to THODAR: headache, swelling of feet (ASHA recorded · not verified).", Ok);
        }

        private IEnumerator StepRefer()
        {
            if (!_api.Connected || _selviId == null) { Log("Narration only: a referral to the PHC would be created.", Warn); yield break; }
            ThodarLiveClient.Facility[] fs = null;
            yield return _api.Facilities(x => fs = x);
            if (fs != null) foreach (var f in fs) if (f.name.Contains("Primary Health Centre")) _phcId = f.id;
            ThodarLiveClient.Created c = null;
            yield return _api.Post("/patients/" + _selviId + "/referrals", ThodarLiveClient.Json("to_hospital_id", _phcId,
                "reason", "Reported at home visit: headache, swelling of feet. Referred as per the plan recorded at Thenmalai PHC.", "encounter_id", _visitId), x => c = x);
            if (c == null) { Log("Referral not created: " + _api.LastError, Err); yield break; }
            _referralId = c.id;
            Log("Referral sent to " + c.to_hospital + " · status: Sent.", Ok);
            SetTrack("sent");
        }

        private IEnumerator StepTravel()
        {
            MoveCam("phc cam", P("phc look"));
            StartCoroutine(_world.Asha.WalkTo(P("asha phc"), 22f));
            yield return _world.Selvi.WalkTo(P("selvi phc"), 22f);
            _world.Selvi.Face(_world.Nurse.Root.position);
            _world.Nurse.Face(_world.Selvi.Root.position);
        }

        private IEnumerator StepNurse()
        {
            MoveCam("phc cam", _world.Nurse.Root.position + Vector3.up * 1.3f);
            if (!_api.Connected) { Log("Narration only (backend not running).", Warn); yield break; }
            bool ok = false;
            yield return _api.Login("nurse.revathi", o => ok = o);
            if (!ok) { Log("Nurse sign-in failed: " + _api.LastError, Err); yield break; }
            Log("Signed in as Nurse Revathi (Thenmalai PHC).", Ok);
            if (_referralId != null)
            {
                ThodarLiveClient.Created c = null;
                yield return _api.Patch("/patients/" + _selviId + "/referrals/" + _referralId, "{\"status\":\"received\"}", x => c = x);
                Log(c != null ? "Incoming referral from Kurinji Sub-Centre marked as received." : "Referral update failed: " + _api.LastError, c != null ? Ok : Err);
                if (c != null) SetTrack("received");
            }
        }

        private IEnumerator StepReview()
        {
            if (!_api.Connected || _selviId == null) { Log("Narration only (backend not running).", Warn); yield break; }
            ThodarLiveClient.EncounterItem[] enc = null;
            yield return _api.Encounters(_selviId, x => enc = x);
            if (enc == null) { Log("History not available: " + _api.LastError, Err); yield break; }
            Log("History: " + enc.Length + " visits on record, across " + CountFacilities(enc) + " facilities.", Teal);
            foreach (var e in enc) { Log("· " + Short(e.started_at) + " " + (e.encounter_type == "community_visit" ? "Home visit" : "Health centre") + " — " + e.hospital_name, Ink); }
        }

        private IEnumerator StepOutcome()
        {
            if (!_api.Connected || _selviId == null) { Log("Narration only (backend not running).", Warn); yield break; }
            ThodarLiveClient.Created e = null;
            yield return _api.Post("/patients/" + _selviId + "/encounters", ThodarLiveClient.Json("encounter_type", "outpatient", "status", "finished",
                "started_at", ThodarLiveClient.Now(), "reason", "Seen at PHC after ASHA referral (synthetic Unity demonstration entry)."), x => e = x);
            if (e == null) { Log("Assessment not saved: " + _api.LastError, Err); yield break; }
            yield return _api.Post("/patients/" + _selviId + "/follow-ups", ThodarLiveClient.Json("description", "ASHA home check 3 days after PHC visit", "encounter_id", e.id), _ => { });
            if (_referralId != null)
            {
                ThodarLiveClient.Created c = null;
                yield return _api.Patch("/patients/" + _selviId + "/referrals/" + _referralId, ThodarLiveClient.Json("status", "seen",
                    "outcome_note", "Seen at PHC; review at PHC in one week; ASHA to check on her in 3 days (synthetic).", "outcome_encounter_id", e.id), x => c = x);
                Log(c != null ? "Outcome recorded and sent back to Kurinji Sub-Centre." : "Outcome not saved: " + _api.LastError, c != null ? Ok : Err);
                if (c != null) SetTrack("seen");
            }
        }

        private IEnumerator StepBack()
        {
            MoveCam("village cam", P("village look"));
            StartCoroutine(_world.Asha.WalkTo(P("asha arrive"), 22f));
            StartCoroutine(_world.Selvi.WalkTo(P("selvi door"), 22f));
            if (!_api.Connected || _selviId == null) { Log("Narration only (backend not running).", Warn); yield break; }
            bool ok = false;
            yield return _api.Login("asha.meena", o => ok = o);
            ThodarLiveClient.ReferralItem[] refs = null;
            yield return _api.Referrals(_selviId, x => refs = x);
            var r = refs != null ? Array.Find(refs, x => x.id == _referralId) : null;
            if (r == null) { Log("Referral not found: " + _api.LastError, Err); yield break; }
            Log("Meena's view: referral " + r.status.ToUpper() + " · outcome: " + r.outcome_note, Ok);
            ThodarLiveClient.Created c = null;
            yield return _api.Patch("/patients/" + _selviId + "/referrals/" + _referralId, "{\"status\":\"closed\"}", x => c = x);
            if (c != null) { Log("Meena noted the outcome and closed the referral. History kept.", Ok); SetTrack("closed"); }
        }

        private IEnumerator StepDone()
        {
            MoveCam("overview cam", new Vector3(10, 0, 40));
            Log("Same journey is visible in the THODAR Field app (Selvi → Visits & history).", Teal);
            yield return new WaitForSeconds(0.5f);
        }

        // ------------------------------------------------------------------ older adult (secondary)
        private IEnumerator OlderAdult()
        {
            _busy = true;
            _title.text = "Older adult: Muthu, 74";
            _text.text = "Muthu has no smartphone and visits three facilities. Meena recorded his swollen ankles at home; the PHC later added a water tablet. Vēr shows this possible prescribing cascade for a clinician to review. It is not a diagnosis.";
            MoveCam("muthu cam", P("muthu look"));
            if (_api.Connected)
            {
                bool ok = false;
                yield return _api.Login("nurse.revathi", o => ok = o);
                ThodarLiveClient.PatientItem p = null;
                if (ok) yield return _api.FindPatient("Muthu", x => p = x);
                if (p != null)
                {
                    _muthuId = p.id;
                    ThodarLiveClient.FindingItem[] fs = null;
                    yield return _api.Ver(_muthuId, x => fs = x);
                    if (fs != null) foreach (var f in fs) Log("Vēr (automated, for clinician review): " + f.title + " [" + f.status + "]", Sim);
                }
            }
            else Log("Narration only (backend not running).", Warn);
            yield return new WaitForSeconds(0.5f);
            _busy = false;
        }

        // ------------------------------------------------------------------ autorun (build verification)
        private IEnumerator AutoRun()
        {
            var dir = Path.Combine(@"E:\THODAR\screenshots", "rural");
            Directory.CreateDirectory(dir);
            yield return new WaitForSeconds(2.5f);
            ScreenCapture.CaptureScreenshot(Path.Combine(dir, "00_start.png"));
            for (int i = 0; i < _steps.Length; i++)
            {
                yield return RunStep(i);
                yield return new WaitForSeconds(2.2f);
                ScreenCapture.CaptureScreenshot(Path.Combine(dir, $"{i + 1:00}_{_steps[i].Label.Replace(' ', '_')}.png"));
                yield return new WaitForSeconds(0.4f);
            }
            yield return OlderAdult();
            yield return new WaitForSeconds(2.5f);
            ScreenCapture.CaptureScreenshot(Path.Combine(dir, "12_older_adult.png"));
            yield return new WaitForSeconds(0.6f);
            File.WriteAllText(Path.Combine(dir, "autorun_log.txt"), string.Join("\n", _logLines));
            Application.Quit(0);
        }

        // ------------------------------------------------------------------ UI
        private readonly List<string> _logLines = new List<string>();

        private void Log(string text, Color c)
        {
            _logLines.Add(DateTime.Now.ToString("HH:mm:ss") + " " + text);
            Debug.Log("[THODAR demo] " + text);
            var l = L(text, 13, c);
            l.style.marginBottom = 4;
            _logBox.Add(l);
            while (_logBox.childCount > 8) _logBox.RemoveAt(0);
            UpdateLive();
        }

        private static string Short(string iso) => DateTime.TryParse(iso, out var d) ? d.ToLocalTime().ToString("dd MMM") : "";
        private static int CountFacilities(ThodarLiveClient.EncounterItem[] e) { var s = new HashSet<string>(); foreach (var x in e) s.Add(x.hospital_name); return s.Count; }

        private void UpdateLive()
        {
            if (_live == null) return;
            _live.text = _api.Connected ? "● LIVE — connected to THODAR at " + backendUrl : "○ NOT CONNECTED — narration only (start Start_THODAR_Demo.cmd)";
            _live.style.color = _api.Connected ? Ok : Warn;
        }

        private void SetTrack(string status)
        {
            string[] order = { "sent", "received", "seen", "closed" };
            int idx = Array.IndexOf(order, status);
            for (int i = 0; i < _refTrack.childCount; i++)
            {
                var e = _refTrack[i];
                e.style.backgroundColor = i < idx || (i == idx && status == "closed") ? Ok : i == idx ? Warn : Hex("EEF1F4");
                ((Label)e[0]).style.color = i <= idx ? Color.white : Muted;
            }
            _refStatus.text = "Referral status: " + status.ToUpper();
        }

        private void ShowStep(int i)
        {
            _step = i;
            for (int k = 0; k < _stepLabels.Count; k++)
            {
                var l = _stepLabels[k];
                l.text = (k < i || (k == i && !_busy) ? "✓  " : k == i ? "▶  " : "    ") + (k + 1) + ". " + _steps[k].Label;
                l.style.color = k == i ? Teal : k < i ? Ok : Muted;
                l.style.unityFontStyleAndWeight = k == i ? FontStyle.Bold : FontStyle.Normal;
            }
            if (i < 0)
            {
                _title.text = "THODAR: care that follows the mother";
                _text.text = "A rural maternal-care journey across a village, a sub-centre and a primary health centre. Press the button (or Space) to start.";
                _primary.text = "Start demonstration";
                return;
            }
            _title.text = _steps[i].Title;
            _text.text = _steps[i].Text;
            _primary.text = _busy ? "Working…" : _steps[i].Button + "  →";
        }

        private static Label L(string t, int size, Color c, bool bold = false)
        {
            var l = new Label(t);
            l.style.fontSize = size;
            l.style.color = c;
            l.style.whiteSpace = WhiteSpace.Normal;
            l.style.unityFontStyleAndWeight = bold ? FontStyle.Bold : FontStyle.Normal;
            l.style.marginLeft = l.style.marginRight = l.style.marginTop = l.style.marginBottom = 0;
            return l;
        }

        private static VisualElement Panel(float pad = 14)
        {
            var v = new VisualElement();
            v.style.backgroundColor = Card;
            v.style.borderTopLeftRadius = v.style.borderTopRightRadius = v.style.borderBottomLeftRadius = v.style.borderBottomRightRadius = 14;
            v.style.paddingLeft = v.style.paddingRight = pad;
            v.style.paddingTop = v.style.paddingBottom = pad * 0.85f;
            v.style.borderLeftWidth = v.style.borderRightWidth = v.style.borderTopWidth = v.style.borderBottomWidth = 1;
            v.style.borderLeftColor = v.style.borderRightColor = v.style.borderTopColor = v.style.borderBottomColor = Line;
            return v;
        }

        private static Button Btn(string text, Action a, bool primary)
        {
            var b = new Button(a) { text = text };
            b.style.fontSize = primary ? 18 : 14;
            b.style.unityFontStyleAndWeight = FontStyle.Bold;
            b.style.minHeight = primary ? 52 : 38;
            b.style.paddingLeft = b.style.paddingRight = 18;
            b.style.backgroundColor = primary ? Teal : Color.white;
            b.style.color = primary ? Color.white : Teal;
            b.style.borderTopLeftRadius = b.style.borderTopRightRadius = b.style.borderBottomLeftRadius = b.style.borderBottomRightRadius = 12;
            b.style.borderLeftWidth = b.style.borderRightWidth = b.style.borderTopWidth = b.style.borderBottomWidth = 2;
            b.style.borderLeftColor = b.style.borderRightColor = b.style.borderTopColor = b.style.borderBottomColor = Teal;
            b.style.marginTop = 8;
            return b;
        }

        private void BuildUi()
        {
            var root = GetComponent<UIDocument>().rootVisualElement;
            root.style.flexGrow = 1;
            root.pickingMode = PickingMode.Ignore;

            var top = new VisualElement();
            top.style.flexDirection = FlexDirection.Row;
            top.style.justifyContent = Justify.SpaceBetween;
            top.style.alignItems = Align.Center;
            top.style.backgroundColor = Teal;
            top.style.paddingLeft = top.style.paddingRight = 20;
            top.style.paddingTop = top.style.paddingBottom = 10;
            var brand = L("THODAR  ·  Rural maternal care journey", 20, Color.white, true);
            var syn = L("SYNTHETIC DATA — NOT CLINICALLY VALIDATED · fictional people and facilities", 12, Hex("FFE7B3"), true);
            top.Add(brand);
            top.Add(syn);
            root.Add(top);

            var body = new VisualElement();
            body.style.flexGrow = 1;
            body.style.flexDirection = FlexDirection.Row;
            body.style.justifyContent = Justify.SpaceBetween;
            body.style.paddingLeft = body.style.paddingRight = 16;
            body.style.paddingTop = 14;
            body.pickingMode = PickingMode.Ignore;
            root.Add(body);

            var left = Panel();
            left.style.width = 250;
            left.style.alignSelf = Align.FlexStart;
            left.Add(L("THE JOURNEY", 12, Muted, true));
            _stepsBox = new VisualElement();
            _stepsBox.style.marginTop = 8;
            for (int i = 0; i < _steps.Length; i++)
            {
                var l = L("", 14, Muted);
                l.style.marginBottom = 6;
                _stepLabels.Add(l);
                _stepsBox.Add(l);
            }
            left.Add(_stepsBox);
            _restartBtn = Btn("Restart", Restart, false);
            left.Add(_restartBtn);
            body.Add(left);

            var right = Panel();
            right.style.width = 380;
            right.style.alignSelf = Align.FlexStart;
            right.Add(L("LIVE THODAR RECORD", 12, Muted, true));
            _live = L("", 13, Warn, true);
            _live.style.marginTop = 6;
            right.Add(_live);
            _patientLbl = L("Patient: (not opened yet)", 15, Ink, true);
            _patientLbl.style.marginTop = 10;
            right.Add(_patientLbl);
            _refStatus = L("Referral status: —", 13, Ink);
            _refStatus.style.marginTop = 8;
            right.Add(_refStatus);
            _refTrack = new VisualElement();
            _refTrack.style.flexDirection = FlexDirection.Row;
            _refTrack.style.marginTop = 6;
            foreach (var s in new[] { "Sent", "Received", "Seen", "Closed" })
            {
                var cell = new VisualElement();
                cell.style.flexGrow = 1;
                cell.style.marginRight = 4;
                cell.style.paddingTop = cell.style.paddingBottom = 5;
                cell.style.backgroundColor = Hex("EEF1F4");
                cell.style.borderTopLeftRadius = cell.style.borderTopRightRadius = cell.style.borderBottomLeftRadius = cell.style.borderBottomRightRadius = 8;
                var t = L(s, 12, Muted, true);
                t.style.unityTextAlign = TextAnchor.MiddleCenter;
                cell.Add(t);
                _refTrack.Add(cell);
            }
            right.Add(_refTrack);
            var logTitle = L("What THODAR recorded", 12, Muted, true);
            logTitle.style.marginTop = 12;
            right.Add(logTitle);
            _logBox = new VisualElement();
            _logBox.style.marginTop = 6;
            _logBox.style.minHeight = 120;
            right.Add(_logBox);
            _appBtn = Btn("Open the THODAR Field app", OpenApp, false);
            right.Add(_appBtn);
            _elderBtn = Btn("Older adult example (Muthu)", () => { if (!_busy) StartCoroutine(OlderAdult()); }, false);
            right.Add(_elderBtn);
            body.Add(right);

            var bottom = Panel(18);
            bottom.style.position = Position.Absolute;
            bottom.style.left = new Length(22, LengthUnit.Percent);
            bottom.style.right = new Length(22, LengthUnit.Percent);
            bottom.style.bottom = 18;
            _title = L("", 22, Ink, true);
            _text = L("", 15, Hex("3D4B57"));
            _text.style.marginTop = 6;
            _primary = Btn("", Next, true);
            _primary.style.marginTop = 12;
            bottom.Add(_title);
            bottom.Add(_text);
            bottom.Add(_primary);
            root.Add(bottom);
            UpdateLive();
        }

        private void OpenApp()
        {
            var path = Path.Combine(demoDir, launcherName);
            if (_autorun) { Log("Autorun: app launch skipped (would start " + path + ").", Muted); return; }
            if (!File.Exists(path)) { Log("Launcher not found: " + path, Err); return; }
            try
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(path) { UseShellExecute = true, WorkingDirectory = demoDir });
                Log("Opening the real THODAR Field app (same backend, same record).", Ok);
            }
            catch (Exception e) { Log("Could not start the app: " + e.Message, Err); }
        }
    }
}
