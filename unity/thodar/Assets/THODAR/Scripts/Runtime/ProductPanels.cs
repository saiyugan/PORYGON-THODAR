using System;
using System.Collections.Generic;
using System.Linq;
using Thodar.Core;
using Thodar.Records;
using Thodar.Ver;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>Small builders shared by the product panels.</summary>
    internal static class P
    {
        public static readonly Color Ver = UiKit.Hex("E0A458");      // Vēr amber
        public static readonly Color Rep = UiKit.Hex("5DA9E9");      // hourly reports blue
        public static readonly Color Qr = UiKit.Hex("2EC4B6");

        public static VisualElement Card(float pad = 12, Color? border = null)
        {
            var c = UiKit.Box(UiKit.Panel, 10, pad);
            UiKit.Border(c, border ?? UiKit.Line, 1);
            c.style.marginBottom = 8;
            return c;
        }

        public static Label H(string t, Color c, float size = 11) { var l = UiKit.L(t, size, c, true); l.style.marginBottom = 6; return l; }

        public static VisualElement KV(string k, string v, float size = 12, Color? vc = null)
        {
            var r = UiKit.Row(); r.style.alignItems = Align.FlexStart; r.style.marginBottom = 3;
            var kl = UiKit.L(k, size, UiKit.Muted); kl.style.width = 150; kl.style.flexShrink = 0; r.Add(kl);
            var vl = UiKit.L(v, size, vc ?? UiKit.Text); vl.style.flexShrink = 1; vl.style.flexGrow = 1; r.Add(vl);
            return r;
        }

        public static VisualElement Pill(string t, Color c, bool filled = false, float size = 10)
        {
            var b = new UiKit.Badge(size); b.Set(t, c, filled); b.Root.style.marginRight = 5; b.Root.style.alignSelf = Align.FlexStart; return b.Root;
        }

        public static void Abs(VisualElement e, float top, float left, float right, float bottom)
        {
            e.style.position = Position.Absolute;
            if (!float.IsNaN(top)) e.style.top = top;
            if (!float.IsNaN(left)) e.style.left = left;
            if (!float.IsNaN(right)) e.style.right = right;
            if (!float.IsNaN(bottom)) e.style.bottom = bottom;
        }

        public static string Ist(DateTime utc) => DemoClock.Local(utc).ToString("d MMM yyyy, HH:mm") + " IST";
        public static string Hm(DateTime utc) => DemoClock.Local(utc).ToString("HH:mm");

        public static string Src(RecordSource s) => s switch
        {
            RecordSource.Clinician => "clinician record",
            RecordSource.Patient => "patient-reported",
            RecordSource.Pharmacy => "pharmacy record",
            _ => "AI suggestion (unconfirmed)",
        };

        /// <summary>Simple sparkline of 5-minute samples with gaps left empty.</summary>
        public static VisualElement Spark(MeasurementSummary m, DateTime start, float w, float h, Color c)
        {
            var e = new VisualElement(); e.style.width = w; e.style.height = h; e.style.flexShrink = 0;
            e.style.backgroundColor = new Color(1, 1, 1, 0.03f); UiKit.Radius(e, 4);
            var pts = m.Samples.ToList();
            if (pts.Count < 2) return e;
            double lo = pts.Min(p => p.v) - 2, hi = pts.Max(p => p.v) + 2;
            e.generateVisualContent += mgc =>
            {
                var p = mgc.painter2D; p.strokeColor = c; p.lineWidth = 1.6f;
                bool open = false; DateTime prev = DateTime.MinValue;
                foreach (var (t, v) in pts)
                {
                    float x = (float)((t - start).TotalMinutes / 60.0) * w;
                    float y = h - 3 - (float)((v - lo) / (hi - lo)) * (h - 6);
                    if (!open || (t - prev).TotalMinutes > 6) { if (open) p.Stroke(); p.BeginPath(); p.MoveTo(new Vector2(x, y)); open = true; }
                    else p.LineTo(new Vector2(x, y));
                    prev = t;
                }
                if (open) p.Stroke();
            };
            return e;
        }
    }

    // ======================================================================================== Vēr
    /// <summary>
    /// Vēr ("root"): the medication root graph for the drafted orders at Hospital B. Shows each finding with its
    /// detector, why it fired, the supporting events (time, provider, source, verification) and a review action.
    /// Deterministic rules only; Nemotron appears only as a simulated, patient-confirmed coding suggestion.
    /// </summary>
    public sealed class VerPanel
    {
        public readonly VisualElement Root;
        private readonly ThodarApp _app;
        private int _built = -1;

        public VerPanel(ThodarApp app)
        {
            _app = app;
            Root = UiKit.Row(); Root.style.alignItems = Align.Stretch; Root.style.flexGrow = 1;
        }

        public void Refresh(ProductState s)
        {
            if (_built == s.Version) return;
            _built = s.Version;
            Root.Clear();
            var j = s.VerJourney; var fs = s.VerFindings;
            if (s.SelectedFinding >= fs.Count) s.SelectedFinding = 0;

            // ---- left: patient switch + drafts under review
            var left = UiKit.Col(); left.style.width = 330; left.style.flexShrink = 0; left.style.marginRight = 12;
            var who = P.Card(12, P.Ver);
            who.Add(P.H("V\u0112R \u00b7 MEDICATION ROOTS", P.Ver, 13));
            who.Add(UiKit.L("Why is each medicine there, and is a new order treating the side effect of an old one? Rules are deterministic; only confirmed links can fire.", 12, UiKit.Muted));
            var sw = UiKit.Row(); sw.style.marginTop = 10;
            var bm = UiKit.Btn("Meena (demo)", () => { s.VerShowRavi = false; s.SelectedFinding = 0; s.Touch(); }, 12);
            var br = UiKit.Btn("Ravi (negative control)", () => { s.VerShowRavi = true; s.SelectedFinding = 0; s.Touch(); }, 12);
            UiKit.SetActive(bm, !s.VerShowRavi, P.Ver); UiKit.SetActive(br, s.VerShowRavi, P.Ver);
            sw.Add(bm); sw.Add(br); who.Add(sw);
            left.Add(who);

            var drafts = P.Card();
            drafts.Add(P.H("DRAFT ORDERS \u00b7 " + (s.VerShowRavi ? "Hospital B" : "Hospital B, ward 4B"), UiKit.Accent));
            drafts.Add(UiKit.L(j.PatientName + " \u00b7 " + j.PatientId + " \u00b7 decision time " + P.Ist(VerDemo.DecisionUtc), 11, UiKit.Muted));
            foreach (var d in j.Events.Where(e => e.Kind == MedEventKind.Draft))
            {
                int n = fs.Count(f => f.ForDraftId == d.Id);
                var r = UiKit.Row(); r.style.marginTop = 7;
                var dot = UiKit.Dot(9); dot.style.backgroundColor = n > 0 ? P.Ver : UiKit.Ok; r.Add(dot); r.Add(UiKit.Gap(7));
                var t = UiKit.L($"{d.Drug} {d.Dose}  \u00b7 {Intent(d.Intent)}", 12, UiKit.Text, true); t.style.flexGrow = 1; r.Add(t);
                r.Add(P.Pill(n > 0 ? n + " to review" : "no finding", n > 0 ? P.Ver : UiKit.Ok));
                drafts.Add(r);
            }
            left.Add(drafts);

            var src = P.Card();
            src.Add(P.H("WHAT V\u0112R USES", UiKit.Muted));
            src.Add(UiKit.L("\u2022 Prescriptions, stops and drafts from each hospital\n\u2022 Reason links (treats / triggered by / stopped because)\n\u2022 Patient-app symptom and dose reports\n\u2022 One knowledge rule: dihydropyridine CCB \u2192 ankle oedema \u2192 loop diuretic (Savage et al., JAMA Intern Med 2020)", 11, UiKit.Muted));
            src.Add(UiKit.L("It does not read vital signs, diagnose, or recommend a drug or dose.", 11, UiKit.Warn));
            left.Add(src);
            Root.Add(left);

            // ---- centre: roots chain of the selected finding
            var centre = UiKit.Col(); centre.style.flexGrow = 1; centre.style.flexBasis = 0; centre.style.marginRight = 12;
            var chain = P.Card(14, P.Ver); chain.style.flexGrow = 1;
            if (fs.Count == 0)
            {
                chain.Add(P.H("NO FINDING FOR THIS PATIENT", UiKit.Ok, 13));
                chain.Add(UiKit.L("Negative control: furosemide is linked to a confirmed heart-failure diagnosis that pre-dates amlodipine, every active medicine has a confirmed reason, and the patient reported 1 of 28 doses missed. Vēr stays silent.", 13, UiKit.Text));
                chain.Add(UiKit.Gap(10));
                foreach (var a in VerEngine.ActiveStarts(j, VerDemo.DecisionUtc))
                {
                    var l = j.Links.FirstOrDefault(x => x.FromEventId == a.Id && x.Relation == Relation.Treats);
                    var t = l != null ? j.Target(l.TargetId) : null;
                    chain.Add(P.KV(a.Drug + " " + a.Dose, t != null ? "treats " + t.Label + " \u00b7 " + l.Verification.ToString().ToLowerInvariant() : "no reason recorded", 12));
                }
            }
            else
            {
                var f = fs[s.SelectedFinding];
                var hr = UiKit.Row(); hr.Add(P.Pill(Name(f.Detector), P.Ver, true, 11)); hr.Add(P.Pill(f.State.ToString().ToUpperInvariant(), f.State == FindingState.Open ? P.Ver : UiKit.Muted)); chain.Add(hr);
                var title = UiKit.L(f.Title, 17, UiKit.Text, true); title.style.marginTop = 8; title.style.marginBottom = 10; chain.Add(title);
                chain.Add(ChainView(j, f));
                var why = UiKit.L("Why: " + f.Why, 13, UiKit.Text); why.style.marginTop = 12; chain.Add(why);
                chain.Add(UiKit.Gap(6));
                chain.Add(UiKit.L("Vēr asks a question; the treating clinician decides. Nothing is blocked or changed automatically.", 11, UiKit.Muted));
            }
            centre.Add(chain);
            Root.Add(centre);

            // ---- right: finding cards with review
            var right = new ScrollView(ScrollViewMode.Vertical); right.style.width = 420; right.style.flexShrink = 0;
            right.Add(P.H(fs.Count + " FINDING" + (fs.Count == 1 ? "" : "S") + " \u00b7 open " + fs.Count(x => x.State == FindingState.Open), P.Ver, 12));
            for (int i = 0; i < fs.Count; i++) right.Add(FindingCard(s, fs[i], i));
            Root.Add(right);
        }

        private VisualElement FindingCard(ProductState s, VerFinding f, int i)
        {
            bool sel = i == s.SelectedFinding;
            var c = P.Card(10, sel ? P.Ver : UiKit.Line);
            if (sel) c.style.backgroundColor = UiKit.PanelHi;
            var top = UiKit.Row(); top.Add(P.Pill(Name(f.Detector), P.Ver, sel)); top.Add(UiKit.Grow());
            top.Add(UiKit.L(f.State == FindingState.Open ? "open" : f.State.ToString().ToLowerInvariant(), 11, f.State == FindingState.Open ? P.Ver : UiKit.Muted, true));
            c.Add(top);
            var t = UiKit.L(f.Title, 12, UiKit.Text, true); t.style.marginTop = 5; c.Add(t);
            var ids = string.Join(" \u2192 ", Collapse(s.VerJourney, f.ChainIds).Select(n => n.Short));
            var l = UiKit.L(ids, 10, UiKit.Muted); l.style.marginTop = 3; c.Add(l);
            var row = UiKit.Row(); row.style.marginTop = 7;
            row.Add(UiKit.Btn(sel ? "Shown" : "Show roots", () => { s.SelectedFinding = i; s.Touch(); }, 11));
            if (f.State == FindingState.Open)
            {
                var reason = new TextField { value = "" };
                reason.style.flexGrow = 1; reason.style.fontSize = 11; reason.style.minWidth = 120;
                reason.textEdition.placeholder = "review reason (required)";
                var err = UiKit.L("", 10, UiKit.Limit);
                row.Add(UiKit.Btn("Acknowledge", () => Act(s, f, FindingState.Acknowledged, reason.value, err), 11));
                row.Add(UiKit.Btn("Dismiss", () => Act(s, f, FindingState.Dismissed, reason.value, err), 11));
                c.Add(row); c.Add(reason); c.Add(err);
            }
            else
            {
                c.Add(row);
                c.Add(UiKit.L($"{f.State} by {f.ReviewedBy} \u00b7 {P.Ist(f.ReviewedUtc ?? VerDemo.DecisionUtc)}\nReason: {f.ReviewReason}", 11, UiKit.Muted));
            }
            return c;
        }

        private static void Act(ProductState s, VerFinding f, FindingState st, string reason, Label err)
        {
            if (string.IsNullOrWhiteSpace(reason)) { err.text = "A review reason is required."; return; }
            s.Review(f, st, reason.Trim());
        }

        /// <summary>Applies a review from code (used by the guided story and screenshot capture).</summary>
        public static void DemoAcknowledge(ProductState s, int index, string reason)
        {
            if (index < s.VerFindings.Count && s.VerFindings[index].State == FindingState.Open) s.Review(s.VerFindings[index], FindingState.Acknowledged, reason);
        }

        private struct Node { public string Title, Sub, Meta, Short; public Color C; public bool Draft; }

        private static List<Node> Collapse(MedJourney j, List<string> ids)
        {
            var res = new List<Node>();
            var missed = ids.Select(j.Event).Where(e => e != null && e.Kind == MedEventKind.ReportedMissed).ToList();
            bool missedAdded = false;
            foreach (var id in ids)
            {
                var e = j.Event(id);
                if (e != null && e.Kind == MedEventKind.ReportedMissed)
                {
                    if (missedAdded) continue; missedAdded = true;
                    res.Add(new Node { Title = missed.Count + " missed doses reported", Sub = Hm2(missed.First().TimeUtc) + " \u2013 " + Hm2(missed.Last().TimeUtc) + " \u00b7 patient app",
                                       Meta = "patient-reported \u00b7 not verified by a clinician", Short = missed.Count + " missed", C = UiKit.Warn });
                    continue;
                }
                if (e != null)
                {
                    bool draft = e.Kind == MedEventKind.Draft;
                    res.Add(new Node
                    {
                        Title = (draft ? "DRAFT \u00b7 " : "") + e.Drug + " " + e.Dose + (draft ? "" : " \u00b7 " + e.Kind.ToString().ToLowerInvariant()),
                        Sub = VerEngine.Fmt(e.TimeUtc) + " \u00b7 " + e.Facility + (string.IsNullOrEmpty(e.Actor) ? "" : " \u00b7 " + e.Actor),
                        Meta = P.Src(e.Source) + " \u00b7 " + e.Verification.ToString().ToLowerInvariant(),
                        Short = e.Drug + (draft ? " (draft)" : ""), C = draft ? P.Ver : UiKit.Accent, Draft = draft,
                    });
                    continue;
                }
                var t = j.Target(id);
                if (t == null) continue;
                var meta = P.Src(t.Source) + " \u00b7 " + t.Verification.ToString().ToLowerInvariant();
                if (!string.IsNullOrEmpty(t.OriginalText)) meta = "Patient's words: \u201c" + t.OriginalText + "\u201d\n" + meta;
                if (!string.IsNullOrEmpty(t.SuggestedBy)) meta += "\nCoding suggested by " + t.SuggestedBy + ", confirmed by the patient";
                res.Add(new Node { Title = t.Label + (t.Resolved ? " (resolved)" : ""), Sub = VerEngine.Fmt(t.TimeUtc) + " \u00b7 " + (t.Facility ?? "patient app"), Meta = meta, Short = t.Label.Split('(')[0].Trim(), C = UiKit.Rec });
            }
            return res;
        }

        private static string Hm2(DateTime utc) => DemoClock.Local(utc).ToString("d MMM");

        private static VisualElement ChainView(MedJourney j, VerFinding f)
        {
            var nodes = Collapse(j, f.ChainIds);
            var row = UiKit.Row(); row.style.alignItems = Align.Stretch; row.style.flexWrap = Wrap.NoWrap;
            for (int i = 0; i < nodes.Count; i++)
            {
                var n = nodes[i];
                var box = UiKit.Box(new Color(n.C.r, n.C.g, n.C.b, 0.10f), 10, 10); UiKit.Border(box, n.C, n.Draft ? 2 : 1);
                box.style.flexGrow = 1; box.style.flexBasis = 0; box.style.minWidth = 120;
                box.Add(UiKit.L(n.Title, 13, UiKit.Text, true));
                var sub = UiKit.L(n.Sub, 11, n.C); sub.style.marginTop = 4; box.Add(sub);
                var meta = UiKit.L(n.Meta, 10, UiKit.Muted); meta.style.marginTop = 4; box.Add(meta);
                row.Add(box);
                if (i < nodes.Count - 1)
                {
                    var arrow = UiKit.Col(); arrow.style.justifyContent = Justify.Center; arrow.style.alignItems = Align.Center; arrow.style.width = 92; arrow.style.flexShrink = 0;
                    arrow.Add(UiKit.L(ArrowText(f.Detector, i), 10, UiKit.Muted));
                    arrow.Add(UiKit.L("\u2192", 22, P.Ver, true));
                    row.Add(arrow);
                }
            }
            return row;
        }

        private static string ArrowText(Detector d, int i) => d switch
        {
            Detector.Cascade => i == 0 ? "known possible\neffect" : "drafted to\ntreat",
            Detector.Resurrection => i == 0 ? "stopped\nbecause of" : "now drafted\nagain",
            Detector.Orphan => "linked to",
            _ => "context for",
        };

        private static string Intent(DraftIntent i) => i == DraftIntent.NewDrug ? "new medicine" : i == DraftIntent.DoseIncrease ? "dose increase" : i == DraftIntent.Restart ? "restart" : "draft";
        public static string Name(Detector d) => d switch
        {
            Detector.Cascade => "CASCADE",
            Detector.Resurrection => "RESURRECTION",
            Detector.Orphan => "ORPHAN",
            _ => "FALSE FAILURE",
        };
    }

    // ======================================================================================== Hourly reports
    /// <summary>Automatic hourly health reports on an accelerated clock (the product interval is one hour).</summary>
    public sealed class ReportsPanel
    {
        public readonly VisualElement Root;
        private readonly VisualElement _list, _detail;
        private readonly Label _clock, _saved;
        private readonly Button _play, _speed;
        private int _builtCount = -1, _builtSel = -2;

        public ReportsPanel(ThodarApp app)
        {
            Root = UiKit.Row(); Root.style.alignItems = Align.Stretch; Root.style.flexGrow = 1;
            var left = UiKit.Col(); left.style.width = 380; left.style.flexShrink = 0; left.style.marginRight = 12;
            var head = P.Card(12, P.Rep);
            head.Add(P.H("HOURLY HEALTH REPORTS", P.Rep, 13));
            head.Add(UiKit.L("Generated automatically when each hour completes, from the same wearable data the monitor uses. Gaps stay gaps; prescriptions are never counted as taken.", 12, UiKit.Muted));
            _clock = UiKit.L("", 15, UiKit.Text, true); _clock.style.marginTop = 8; head.Add(_clock);
            var r = UiKit.Row(); r.style.marginTop = 8;
            _play = UiKit.Btn("Run clock", () => { var s = app.Product; s.ReportsPlaying = !s.ReportsPlaying && !s.Reports.Finished; s.Touch(); }, 12); r.Add(_play);
            _speed = UiKit.Btn("600\u00d7", () => { var s = app.Product; s.ReportSpeed = s.ReportSpeed >= 1200 ? 150 : s.ReportSpeed * 2; s.Touch(); }, 12); r.Add(_speed);
            r.Add(UiKit.Btn("Reset", () => app.Product.ResetReports(), 12));
            head.Add(r);
            _saved = UiKit.L("", 10, UiKit.Muted); _saved.style.marginTop = 6; head.Add(_saved);
            left.Add(head);
            _list = new ScrollView(ScrollViewMode.Vertical); _list.style.flexGrow = 1; left.Add(_list);
            Root.Add(left);
            _detail = new ScrollView(ScrollViewMode.Vertical); _detail.style.flexGrow = 1; _detail.style.flexBasis = 0;
            Root.Add(_detail);
        }

        public void Refresh(ProductState s)
        {
            var sim = s.Reports;
            _clock.text = "Accelerated clock: " + P.Hm(sim.NowUtc) + " IST, 9 Jan 2027" + (sim.Finished ? " \u00b7 end of demo day" : "");
            _play.text = sim.Finished ? "Day complete" : s.ReportsPlaying ? "Pause clock" : "Run clock";
            _speed.text = s.ReportSpeed.ToString("0") + "\u00d7";
            _saved.text = string.IsNullOrEmpty(s.LastSaved) ? "Reports are saved as JSON in sim_data/hourly_reports (local simulation folder)." : "Last saved: " + s.LastSaved;
            if (_builtCount == sim.Reports.Count && _builtSel == s.SelectedReport) return;
            _builtCount = sim.Reports.Count; _builtSel = s.SelectedReport;

            _list.Clear();
            if (sim.Reports.Count == 0) _list.Add(UiKit.L("No completed hour yet. The first report appears at 11:00 IST.", 12, UiKit.Muted));
            for (int i = sim.Reports.Count - 1; i >= 0; i--)
            {
                var rep = sim.Reports[i]; int idx = i;
                var c = P.Card(10, idx == s.SelectedReport ? P.Rep : UiKit.Line);
                var t = UiKit.Row(); t.Add(UiKit.L(rep.Title, 14, UiKit.Text, true)); t.Add(UiKit.Grow());
                t.Add(P.Pill(rep.Completion == ReportCompletion.Complete ? "COMPLETE" : "INCOMPLETE DATA", rep.Completion == ReportCompletion.Complete ? UiKit.Ok : UiKit.Warn, true));
                c.Add(t);
                var hr = rep.Measurements.First(m => m.Kind == Kinds.HeartRate); var sp = rep.Measurements.First(m => m.Kind == Kinds.SpO2);
                c.Add(UiKit.L($"HR avg {Num(hr.Mean)} \u00b7 SpO\u2082 avg {Num(sp.Mean)} \u00b7 gaps {rep.Gaps.Count(g => g.Kind != Kinds.Temperature)} \u00b7 generated {P.Hm(rep.GeneratedUtc)}", 11, UiKit.Muted));
                c.RegisterCallback<ClickEvent>(_ => { s.SelectedReport = idx; s.Touch(); });
                _list.Add(c);
            }

            _detail.Clear();
            if (s.SelectedReport < 0 || s.SelectedReport >= sim.Reports.Count) { _detail.Add(UiKit.L("Select a report.", 13, UiKit.Muted)); return; }
            var r0 = sim.Reports[s.SelectedReport];
            var d = P.Card(14, P.Rep);
            var top = UiKit.Row(); top.Add(UiKit.L("Hourly report " + r0.Title + " IST", 19, UiKit.Text, true)); top.Add(UiKit.Grow());
            top.Add(P.Pill("SIMULATED", UiKit.Sim, true, 11)); top.Add(P.Pill(r0.Completion == ReportCompletion.Complete ? "COMPLETE" : "INCOMPLETE DATA", r0.Completion == ReportCompletion.Complete ? UiKit.Ok : UiKit.Warn, true, 11));
            d.Add(top);
            d.Add(P.KV("Window", P.Ist(r0.WindowStartUtc) + " \u2192 " + P.Hm(r0.WindowEndUtc)));
            d.Add(P.KV("Generated", P.Ist(r0.GeneratedUtc) + " (after the hour completed)"));
            d.Add(P.KV("Patient / device", r0.PatientId + " \u00b7 wrist unit " + r0.DeviceId + " (patient-owned)"));
            d.Add(P.KV("Completion", r0.CompletionNote, 12, r0.Completion == ReportCompletion.Complete ? UiKit.Ok : UiKit.Warn));
            _detail.Add(d);

            var mt = P.Card(12);
            mt.Add(P.H("MEASUREMENTS \u00b7 summary of recorded values only", UiKit.Accent));
            var hdr = UiKit.Row(); foreach (var (h, w) in new[] { ("", 150f), ("avg", 70f), ("min", 70f), ("max", 70f), ("coverage", 90f), ("trend", 110f), ("5-min samples", 240f) }) { var l = UiKit.L(h, 10, UiKit.Muted, true); l.style.width = w; hdr.Add(l); }
            mt.Add(hdr);
            foreach (var m in r0.Measurements)
            {
                var row = UiKit.Row(); row.style.marginTop = 6;
                void Cell(string t, float w, Color c) { var l = UiKit.L(t, 13, c); l.style.width = w; row.Add(l); }
                Cell(m.Name + (string.IsNullOrEmpty(m.Unit) ? "" : " (" + m.Unit + ")"), 150, UiKit.Text);
                Cell(Num(m.Mean), 70, UiKit.Text); Cell(Num(m.Min), 70, UiKit.Text); Cell(Num(m.Max), 70, UiKit.Text);
                Cell(m.Readings == 0 ? "none" : m.CoveragePct.ToString("0") + "%", 90, m.CoveragePct >= HourlyReportGenerator.CompleteCoveragePct ? UiKit.Ok : UiKit.Warn);
                Cell(m.Trend, 110, UiKit.Muted);
                if (m.Readings > 0) row.Add(P.Spark(m, r0.WindowStartUtc, 230, 26, m.Kind == Kinds.HeartRate ? UiKit.Limit : P.Rep));
                else row.Add(UiKit.L("UNAVAILABLE \u00b7 no value shown", 11, UiKit.Unavail));
                mt.Add(row);
            }
            _detail.Add(mt);

            var g = P.Card(12);
            g.Add(P.H("MISSING DATA", UiKit.Warn));
            if (r0.Gaps.Count == 0) g.Add(UiKit.L("None.", 12, UiKit.Muted));
            foreach (var gap in r0.Gaps) g.Add(P.KV(Kinds.Name(gap.Kind), P.Hm(gap.StartUtc) + "\u2013" + P.Hm(gap.EndUtc) + " (" + gap.Minutes.ToString("0") + " min) \u00b7 " + gap.Reason, 12));
            _detail.Add(g);

            var med = P.Card(12);
            med.Add(P.H("MEDICATION EVENTS \u00b7 patient-reported intake only", UiKit.Accent));
            if (r0.MedicationEvents.Count == 0) med.Add(UiKit.L("No intake reported in this hour. (Prescriptions are not shown as taken.)", 12, UiKit.Muted));
            foreach (var e in r0.MedicationEvents) med.Add(P.KV(P.Hm(e.TimeUtc), e.Text + " \u00b7 " + e.Source, 12, e.Kind == "medication-missed" ? UiKit.Warn : UiKit.Text));
            med.Add(UiKit.Gap(6));
            med.Add(P.H("PATIENT SYMPTOMS", UiKit.Accent));
            if (r0.Symptoms.Count == 0) med.Add(UiKit.L("None reported.", 12, UiKit.Muted));
            foreach (var e in r0.Symptoms) med.Add(P.KV(P.Hm(e.TimeUtc), e.Text + " \u00b7 " + e.Source, 12));
            med.Add(UiKit.Gap(6));
            med.Add(P.H("DEVICE AND ALERT EVENTS", UiKit.Accent));
            if (r0.DeviceAndAlertEvents.Count == 0) med.Add(UiKit.L("None.", 12, UiKit.Muted));
            foreach (var e in r0.DeviceAndAlertEvents.Take(8)) med.Add(P.KV(P.Hm(e.TimeUtc), e.Text, 12));
            _detail.Add(med);
            _detail.Add(UiKit.L("Summary of recorded data only \u00b7 no diagnosis, prediction or treatment advice \u00b7 also included in the complete record behind the QR.", 11, UiKit.Muted));
        }

        private static string Num(double? v) => v.HasValue ? v.Value.ToString("0.#") : "\u2014";
    }

    // ======================================================================================== complete record (browser page)
    /// <summary>The complete record page that the QR opens in an ordinary browser (simulated, in Unity only).</summary>
    public static class RecordPage
    {
        public static VisualElement Build(ProductState s, float scale, bool compact)
        {
            var rec = s.Record; var p = rec.Patient;
            float f = scale;
            var col = UiKit.Col();
            void Sec(string t, Color c) { var l = UiKit.L(t, 11 * f, c, true); l.style.marginTop = 12 * f; l.style.marginBottom = 4 * f; col.Add(l); }
            void Line(string t, Color? c = null) { var l = UiKit.L(t, 12 * f, c ?? UiKit.Text); l.style.marginBottom = 3 * f; col.Add(l); }

            var id = UiKit.Row(); id.Add(UiKit.L(p.DisplayName, 20 * f, UiKit.Text, true)); id.Add(UiKit.Grow()); id.Add(P.Pill("SYNTHETIC", UiKit.Sim, true, 9 * f));
            col.Add(id);
            Line(p.PatientId + " \u00b7 " + p.AgeYears + " y \u00b7 currently " + p.Current.Facility + ", " + p.Ward, UiKit.Muted);
            Sec("REGISTERED WEARABLE (PATIENT-OWNED)", UiKit.Accent);
            Line(rec.Wearable.Model + " \u00b7 " + rec.Wearable.DeviceId + " \u00b7 owner " + rec.Wearable.OwnerName);
            Line("Registered " + P.Ist(rec.Wearable.RegisteredUtc) + " via " + rec.Wearable.RegisteredVia, UiKit.Muted);
            Line("Used at: " + string.Join(", ", rec.Wearable.HospitalsSeenWith), UiKit.Muted);
            Sec("CONDITIONS", UiKit.Accent);
            foreach (var c in rec.Conditions) Line(c.Title + " \u00b7 " + c.Facility);
            Sec("ALLERGIES & INTOLERANCES", UiKit.Limit);
            foreach (var c in rec.Allergies) Line(c.Title);
            Sec("MEDICINES AND WHY", UiKit.Accent);
            foreach (var w in rec.WhyCards()) Line(w.drug + " \u2014 " + w.why + " \u00b7 " + w.from, w.why.StartsWith("Reason not") ? UiKit.Warn : (Color?)null);
            int open = rec.VerFindings.Count(x => x.State == FindingState.Open);
            Line("Vēr: " + open + " open review question" + (open == 1 ? "" : "s") + " on today's draft orders (for clinicians).", P.Ver);
            if (!compact)
            {
                Sec("LABS", UiKit.Accent);
                foreach (var c in rec.Labs) Line(VerEngine.Fmt(c.TimeUtc.Value) + " \u00b7 " + c.Title + " \u00b7 " + c.Facility);
                Sec("DOCUMENTS", UiKit.Accent);
                foreach (var c in rec.Documents) Line(VerEngine.Fmt(c.TimeUtc.Value) + " \u00b7 " + c.Title);
                Sec("OPEN FOLLOW-UPS", UiKit.Warn);
                foreach (var c in rec.FollowUps) Line(c.Title);
                Sec("PATIENT-REPORTED SYMPTOMS", UiKit.Accent);
                Line("23 Dec 2026 \u00b7 \u201cMy ankles are swollen\u201d \u2192 ankle swelling (coding suggested by Nemotron, simulated; confirmed by patient)");
            }
            Sec("WEARABLE HOURLY REPORTS", P.Rep);
            if (rec.Reports.Reports.Count == 0) Line("No completed hour yet today.", UiKit.Muted);
            foreach (var r in rec.Reports.Reports) Line(r.Title + " \u00b7 " + (r.Completion == ReportCompletion.Complete ? "complete" : "incomplete data") + " \u00b7 HR avg " + (r.Measurements[0].Mean?.ToString("0") ?? "\u2014"), r.Completion == ReportCompletion.Complete ? (Color?)null : UiKit.Warn);
            return col;
        }
    }

    // ======================================================================================== QR flow
    /// <summary>Wearable QR -> ordinary phone camera -> complete record in the browser. Simulated preview only.</summary>
    public sealed class RecordQrPanel
    {
        public readonly VisualElement Root;
        private int _built = -1;
        public RecordQrPanel() { Root = UiKit.Col(); Root.style.flexGrow = 1; }

        public void Refresh(ProductState s)
        {
            if (_built == s.Version) return;
            _built = s.Version;
            Root.Clear();
            var banner = UiKit.Row(); banner.style.marginBottom = 10;
            banner.Add(P.Pill("SIMULATED QR PREVIEW \u2014 NOT SCANNABLE \u00b7 ENCODES NO DATA", UiKit.Warn, true, 12));
            banner.Add(UiKit.Gap(8));
            banner.Add(UiKit.L("Product concept: any phone camera opens the complete record in a browser \u2014 no app, login or OTP. Access rules and audit live in the THODAR backend, not in Unity.", 12, UiKit.Muted));
            Root.Add(banner);
            var steps = UiKit.Row(); steps.style.marginBottom = 10;
            string[] names = { "1 \u00b7 QR on the wearable", "2 \u00b7 Phone camera", "3 \u00b7 Complete record in browser" };
            for (int i = 0; i < 3; i++) { int k = i; var b = UiKit.Btn(names[i], () => { s.QrStep = k; s.Touch(); }, 12); UiKit.SetActive(b, s.QrStep == i, P.Qr); steps.Add(b); }
            Root.Add(steps);

            var row = UiKit.Row(); row.style.alignItems = Align.Stretch; row.style.flexGrow = 1; row.style.justifyContent = Justify.Center;
            row.Add(Step(0, s.QrStep, WristQr()));
            row.Add(Arrow());
            row.Add(Step(1, s.QrStep, Camera()));
            row.Add(Arrow());
            row.Add(Step(2, s.QrStep, Browser(s)));
            Root.Add(row);
        }

        private static VisualElement Step(int i, int cur, VisualElement content)
        {
            content.style.opacity = i <= cur ? 1f : 0.28f;
            return content;
        }

        private static VisualElement Arrow()
        {
            var a = UiKit.Col(); a.style.justifyContent = Justify.Center; a.style.width = 46; a.Add(UiKit.L("\u2192", 30, P.Qr, true)); return a;
        }

        private static VisualElement WristQr()
        {
            var c = P.Card(16, P.Qr); c.style.width = 300; c.style.alignItems = Align.Center;
            c.Add(P.H("WRIST UNIT \u00b7 TWU-DEMO-01", P.Qr, 12));
            var screen = UiKit.Box(UiKit.Bg, 14, 14); UiKit.Border(screen, UiKit.Line, 3); screen.style.alignItems = Align.Center; screen.style.width = 230;
            screen.Add(PatientCard.QrPlaceholder(150));
            var l = UiKit.L("THODAR \u00b7 scan for my record", 12, UiKit.Text, true); l.style.marginTop = 8; screen.Add(l);
            c.Add(screen);
            var n = UiKit.L("Patient-owned wearable registered to THD-DEMO-0001. Long-press shows the QR on the wrist display.", 11, UiKit.Muted); n.style.marginTop = 10; c.Add(n);
            return c;
        }

        private static VisualElement Camera()
        {
            var phone = PhoneFrame(260, 470);
            var view = phone.Q("screen");
            view.style.backgroundColor = UiKit.Hex("1B1F27");
            view.style.alignItems = Align.Center; view.style.justifyContent = Justify.Center;
            var bar = UiKit.Box(new Color(1, 1, 1, 0.92f), 14, 8); bar.style.marginBottom = 14;
            bar.Add(UiKit.L("Open in browser: thodar.example/r/\u2026", 11, UiKit.Bg, true));
            view.Add(bar);
            var frame = new VisualElement(); frame.style.width = frame.style.height = 170; UiKit.Border(frame, Color.white, 2); UiKit.Radius(frame, 12);
            frame.style.alignItems = Align.Center; frame.style.justifyContent = Justify.Center;
            frame.Add(PatientCard.QrPlaceholder(120));
            view.Add(frame);
            var t = UiKit.L("Ordinary camera app \u00b7 no THODAR app installed", 10, UiKit.Muted); t.style.marginTop = 14; view.Add(t);
            var w = UiKit.Col(); w.style.alignItems = Align.Center; w.Add(phone);
            var c = UiKit.L("Illustrative link text; the placeholder encodes no URL.", 10, UiKit.Muted); c.style.marginTop = 6; w.Add(c);
            return w;
        }

        private static VisualElement Browser(ProductState s)
        {
            var c = P.Card(0, P.Qr); c.style.width = 560; c.style.paddingLeft = c.style.paddingRight = c.style.paddingTop = c.style.paddingBottom = 0;
            var chrome = UiKit.Row(); chrome.style.backgroundColor = UiKit.PanelHi; chrome.style.paddingLeft = chrome.style.paddingRight = 10; chrome.style.paddingTop = chrome.style.paddingBottom = 6;
            chrome.Add(UiKit.L("https://thodar.example / record (simulated page)", 11, UiKit.Muted)); chrome.Add(UiKit.Grow()); chrome.Add(P.Pill("NO LOGIN \u00b7 NO OTP", P.Qr, false, 9));
            c.Add(chrome);
            var sv = new ScrollView(ScrollViewMode.Vertical); sv.style.flexGrow = 1; sv.style.paddingLeft = sv.style.paddingRight = 14; sv.style.paddingTop = 10;
            sv.Add(RecordPage.Build(s, 1f, false));
            c.Add(sv);
            return c;
        }

        public static VisualElement PhoneFrame(float w, float h)
        {
            var phone = new VisualElement(); phone.style.width = w; phone.style.height = h; phone.style.flexShrink = 0;
            phone.style.backgroundColor = UiKit.Hex("05070C"); UiKit.Radius(phone, 34); UiKit.Border(phone, UiKit.Hex("3A4252"), 3);
            phone.style.paddingLeft = phone.style.paddingRight = 10; phone.style.paddingTop = 26; phone.style.paddingBottom = 16;
            var notch = new VisualElement(); notch.style.width = 80; notch.style.height = 6; notch.style.backgroundColor = UiKit.Hex("2A303C"); UiKit.Radius(notch, 3);
            notch.style.alignSelf = Align.Center; notch.style.marginBottom = 8; phone.Add(notch);
            var screen = new VisualElement { name = "screen" }; screen.style.flexGrow = 1; UiKit.Radius(screen, 18); screen.style.overflow = Overflow.Hidden; screen.style.backgroundColor = UiKit.Bg;
            phone.Add(screen);
            return phone;
        }
    }

    // ======================================================================================== patient app
    /// <summary>The patient's own THODAR app (phone): profile, records, wearable, QR, reports, medicines and Vēr explanations.</summary>
    public sealed class PatientAppPanel
    {
        public readonly VisualElement Root;
        private int _built = -1;
        public string Tab = "Home";
        private static readonly string[] Tabs = { "Home", "Records", "Wearable", "QR", "Reports", "Medicines" };

        public PatientAppPanel() { Root = UiKit.Row(); Root.style.flexGrow = 1; Root.style.justifyContent = Justify.Center; Root.style.alignItems = Align.Center; }

        public void Refresh(ProductState s, bool force = false)
        {
            int key = s.Version * 16 + Array.IndexOf(Tabs, Tab);
            if (_built == key && !force) return;
            _built = key;
            Root.Clear();

            var side = UiKit.Col(); side.style.width = 360; side.style.marginRight = 30;
            side.Add(P.H("PATIENT APP \u00b7 THODAR", UiKit.Accent, 14));
            side.Add(UiKit.L("The patient owns the record and the wearable. The same record feeds the hospital dashboard, the bedside monitor and the QR page.", 13, UiKit.Text));
            side.Add(UiKit.Gap(10));
            foreach (var t in Tabs) { var tt = t; var b = UiKit.Btn(t, () => { Tab = tt; Refresh(s, true); }, 13); UiKit.SetActive(b, Tab == t, UiKit.Accent); b.style.marginBottom = 5; side.Add(b); }
            side.Add(UiKit.Gap(10));
            side.Add(UiKit.L("Mock-up of the app's screens inside the Unity demo; the real app is built separately by the team.", 11, UiKit.Muted));
            Root.Add(side);

            var phone = RecordQrPanel.PhoneFrame(380, 720);
            var screen = phone.Q("screen");
            var head = UiKit.Row(); head.style.paddingLeft = head.style.paddingRight = 14; head.style.paddingTop = 12; head.style.paddingBottom = 8; head.style.backgroundColor = UiKit.Panel;
            head.Add(UiKit.L("THODAR", 16, UiKit.Accent, true)); head.Add(UiKit.Grow()); head.Add(UiKit.L(Tab, 13, UiKit.Text, true));
            screen.Add(head);
            var body = new ScrollView(ScrollViewMode.Vertical); body.style.flexGrow = 1; body.style.paddingLeft = body.style.paddingRight = 12; body.style.paddingTop = 10;
            body.Add(Content(s));
            screen.Add(body);
            var nav = UiKit.Row(); nav.style.justifyContent = Justify.SpaceAround; nav.style.paddingTop = nav.style.paddingBottom = 8; nav.style.backgroundColor = UiKit.Panel;
            foreach (var t in Tabs) { var l = UiKit.L(t, 9, t == Tab ? UiKit.Accent : UiKit.Muted, t == Tab); nav.Add(l); }
            screen.Add(nav);
            Root.Add(phone);
        }

        private VisualElement Content(ProductState s)
        {
            var c = UiKit.Col(); var rec = s.Record; var p = rec.Patient;
            void T(string t, float sz = 12, Color? col = null, bool b = false) { var l = UiKit.L(t, sz, col ?? UiKit.Text, b); l.style.marginBottom = 5; c.Add(l); }
            VisualElement Tile(string title, Color col) { var k = P.Card(10, col); k.Add(UiKit.L(title, 11, col, true)); c.Add(k); return k; }
            switch (Tab)
            {
                case "Home":
                    T("Hello, " + p.DisplayName.Split(' ')[0], 18, null, true);
                    T(p.PatientId + " \u00b7 synthetic demo patient", 11, UiKit.Muted);
                    var w = Tile("MY WEARABLE", UiKit.Accent); w.Add(UiKit.L("TWU-DEMO-01 \u00b7 connected at " + p.Current.Facility, 12, UiKit.Text));
                    var lr = s.Reports.Reports.LastOrDefault();
                    var r = Tile("LATEST HOURLY REPORT", P.Rep); r.Add(UiKit.L(lr == null ? "First report at 11:00" : lr.Title + " \u00b7 " + (lr.Completion == ReportCompletion.Complete ? "complete" : "incomplete data"), 12, UiKit.Text));
                    var m = Tile("TODAY'S MEDICINES", UiKit.Accent); m.Add(UiKit.L("Amlodipine 5 mg \u00b7 taken 10:05 (you reported)", 12, UiKit.Text));
                    var q = Tile("QUESTION FROM YOUR CARE TEAM", P.Ver); q.Add(UiKit.L("Your doctors are reviewing whether a new water tablet is needed for ankle swelling. Nothing changes until they decide.", 12, UiKit.Text));
                    break;
                case "Records":
                    c.Add(RecordPage.Build(s, 0.82f, true));
                    break;
                case "Wearable":
                    var wc = Tile("THODAR FOUR-RING WEARABLE", UiKit.Accent);
                    wc.Add(UiKit.L("Owner: " + rec.Wearable.OwnerName + "\nDevice: " + rec.Wearable.DeviceId + "\nRegistered " + P.Ist(rec.Wearable.RegisteredUtc) + "\nUsed at: " + string.Join(", ", rec.Wearable.HospitalsSeenWith), 12, UiKit.Text));
                    var ch = Tile("RING CHANNELS", UiKit.Accent);
                    ch.Add(UiKit.L("Index \u00b7 middle \u00b7 ring \u00b7 little finger. Thumb free.\nRings send to the wrist unit; the wrist unit fuses one estimate.", 12, UiKit.Text));
                    T("Concept device: dimensions and sensors are placeholders. Readings in this demo are simulated.", 11, UiKit.Muted);
                    break;
                case "QR":
                    var qc = UiKit.Col(); qc.style.alignItems = Align.Center; qc.Add(PatientCard.QrPlaceholder(210)); c.Add(qc);
                    T("Anyone who scans this sees my complete record in their browser \u2014 no login.", 12, UiKit.Text, true);
                    T("Simulated preview: this QR is not scannable and encodes no data.", 11, UiKit.Warn);
                    break;
                case "Reports":
                    if (s.Reports.Reports.Count == 0) T("No completed hour yet.", 12, UiKit.Muted);
                    foreach (var rr in s.Reports.Reports.AsEnumerable().Reverse())
                    {
                        var k = Tile(rr.Title, rr.Completion == ReportCompletion.Complete ? UiKit.Ok : UiKit.Warn);
                        k.Add(UiKit.L("Heart rate avg " + (rr.Measurements[0].Mean?.ToString("0") ?? "\u2014") + " \u00b7 SpO\u2082 avg " + (rr.Measurements[1].Mean?.ToString("0") ?? "\u2014") + "\n" + rr.CompletionNote, 11, UiKit.Text));
                    }
                    break;
                default: // Medicines + Vēr explanations
                    T("Why am I taking this?", 15, null, true);
                    foreach (var wc2 in rec.WhyCards())
                    {
                        var k = Tile(wc2.drug, wc2.why.StartsWith("Reason not") ? UiKit.Warn : UiKit.Accent);
                        k.Add(UiKit.L(wc2.why + "\n" + wc2.from, 12, UiKit.Text));
                    }
                    var ev = Tile("MY DOSE LOG (LAST 28 DAYS)", UiKit.Accent);
                    ev.Add(UiKit.L("Amlodipine: 19 taken, 9 missed (you reported).", 12, UiKit.Text));
                    var sy = Tile("SYMPTOM I REPORTED \u00b7 23 DEC", P.Ver);
                    sy.Add(UiKit.L("You wrote \u201cMy ankles are swollen\u201d. Nemotron (simulated) suggested \u201cankle swelling\u201d and you confirmed it. Your doctors can see this link.", 12, UiKit.Text));
                    break;
            }
            return c;
        }
    }
}

namespace Thodar.Unity
{
    /// <summary>Platform strip: registered patient-owned wearable, Vēr review status and the latest hourly report.
    /// Shown on the bedside monitor and in the overlay. Read-only view of ProductState.</summary>
    public sealed class PlatformCard
    {
        public readonly VisualElement Root;
        private readonly Label _wear, _ver, _rep;
        private int _built = -1;

        public PlatformCard(float s, bool row)
        {
            Root = row ? UiKit.Row() : UiKit.Col();
            Root.style.alignItems = row ? Align.Stretch : Align.Stretch;
            _wear = Cell(Root, "REGISTERED WEARABLE", UiKit.Accent, s, row);
            _ver = Cell(Root, "V\u0112R \u00b7 MEDICATION ROOTS", P.Ver, s, row);
            _rep = Cell(Root, "LATEST HOURLY REPORT", P.Rep, s, row);
        }

        private static Label Cell(VisualElement parent, string title, Color c, float s, bool row)
        {
            var b = UiKit.Box(UiKit.Panel, 8 * s, 9 * s); UiKit.Border(b, new Color(c.r, c.g, c.b, 0.7f), 1);
            if (row) { b.style.flexGrow = 1; b.style.flexBasis = 0; b.style.marginRight = 8 * s; } else b.style.marginBottom = 6 * s;
            b.Add(UiKit.L(title, 9 * s, c, true));
            var l = UiKit.L("", 11 * s, UiKit.Text); l.style.marginTop = 3 * s; b.Add(l);
            parent.Add(b);
            return l;
        }

        public void Bind(ProductState st)
        {
            if (st == null || _built == st.Version) return;
            _built = st.Version;
            var w = st.Record.Wearable;
            _wear.text = w.DeviceId + " \u00b7 patient-owned \u00b7 owner " + w.OwnerName + " \u00b7 4 ring channels";
            int open = st.MeenaFindings.Count(f => f.State == FindingState.Open);
            _ver.text = open > 0 ? open + " open review question" + (open == 1 ? "" : "s") + " on draft orders (cascade, resurrection, missed doses, unknown reason)" : "All findings reviewed";
            _ver.style.color = open > 0 ? P.Ver : UiKit.Text;
            var r = st.Reports.Reports.LastOrDefault();
            _rep.text = r == null ? "First report when the 10:00\u201311:00 hour completes" : r.Title + " IST \u00b7 " + (r.Completion == ReportCompletion.Complete ? "complete" : "incomplete data") + " \u00b7 generated " + P.Hm(r.GeneratedUtc);
            _rep.style.color = r != null && r.Completion != ReportCompletion.Complete ? UiKit.Warn : UiKit.Text;
        }
    }
}
