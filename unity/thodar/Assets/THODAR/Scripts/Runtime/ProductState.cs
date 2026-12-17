using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using Thodar.Core;
using Thodar.Records;
using Thodar.Ver;
using UnityEngine;

namespace Thodar.Unity
{
    public enum AppMode { Monitoring, PatientApp, RecordQr, Reports, Ver }

    /// <summary>
    /// Shared demo state for the product views. All of it is synthetic and in memory, apart from the hourly reports,
    /// which are also written as JSON to &lt;THODAR&gt;/sim_data/hourly_reports (a local simulation folder, not a backend).
    /// The monitoring engine (DemoRunner) and Vēr are separate: Vēr never reads vital signs.
    /// </summary>
    public sealed class ProductState
    {
        public readonly FullRecord Record;
        public readonly MedJourney Meena, Ravi;
        public readonly List<VerFinding> MeenaFindings, RaviFindings;
        public HourlyReportSimulation Reports { get; private set; }
        public float ReportSpeed = 600f;          // simulated seconds per real second (product interval stays one hour)
        public bool ReportsPlaying;
        public bool VerShowRavi;
        public int SelectedFinding;
        public int SelectedReport = -1;
        public int QrStep;                        // 0 wearable QR, 1 phone camera, 2 browser record
        public string StoreDir { get; }
        public string LastSaved = "";
        public int Version;                       // bumps on every change so views can refresh cheaply

        public ProductState(PatientProfile p)
        {
            Meena = VerDemo.Meena(); Ravi = VerDemo.Ravi();
            Reports = new HourlyReportSimulation(p, DemoRunner.DemoStartUtc);
            Record = FullRecord.Demo(p, Meena, Reports);
            MeenaFindings = Record.VerFindings;
            RaviFindings = VerEngine.Check(Ravi, VerDemo.Knowledge(), VerDemo.DecisionUtc);
            var root = Path.GetDirectoryName(Path.GetDirectoryName(Application.dataPath) ?? ".") ?? ".";
            StoreDir = Path.Combine(root, "sim_data", "hourly_reports");
        }

        public MedJourney VerJourney => VerShowRavi ? Ravi : Meena;
        public List<VerFinding> VerFindings => VerShowRavi ? RaviFindings : MeenaFindings;

        public void Touch() => Version++;

        public void ResetReports()
        {
            Reports = new HourlyReportSimulation(Record.Patient, DemoRunner.DemoStartUtc);
            Record.Reports = Reports; SelectedReport = -1; ReportsPlaying = false; Touch();
        }

        /// <summary>Advance the accelerated report clock; new reports are selected and saved.</summary>
        public void AdvanceReports(double simSeconds)
        {
            var made = Reports.Advance(simSeconds);
            foreach (var r in made) Save(r);
            if (made.Count > 0) SelectedReport = Reports.Reports.Count - 1;
            if (Reports.Finished) ReportsPlaying = false;
            Touch();
        }

        public void Review(VerFinding f, FindingState s, string reason)
        {
            VerEngine.Review(f, s, reason, "Ward doctor (demo)", VerDemo.DecisionUtc.AddMinutes(12));
            Touch();
        }

        private void Save(HourlyReport r)
        {
            try
            {
                Directory.CreateDirectory(StoreDir);
                var path = Path.Combine(StoreDir, r.Id + ".json");
                File.WriteAllText(path, ToJson(r));
                LastSaved = path;
            }
            catch (Exception e) { LastSaved = "not saved: " + e.Message; }
        }

        private static string Q(string s) => s == null ? "null" : "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
        private static string N(double? v) => v.HasValue ? v.Value.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) : "null";
        private static string T(DateTime? t) => t.HasValue ? Q(t.Value.ToString("yyyy-MM-ddTHH:mm:ssZ")) : "null";

        public static string ToJson(HourlyReport r)
        {
            var b = new StringBuilder();
            b.Append("{\n  \"label\": ").Append(Q(r.DataLabel)).Append(",\n  \"id\": ").Append(Q(r.Id))
             .Append(",\n  \"patientId\": ").Append(Q(r.PatientId)).Append(",\n  \"deviceId\": ").Append(Q(r.DeviceId))
             .Append(",\n  \"windowStartUtc\": ").Append(T(r.WindowStartUtc)).Append(",\n  \"windowEndUtc\": ").Append(T(r.WindowEndUtc))
             .Append(",\n  \"generatedUtc\": ").Append(T(r.GeneratedUtc)).Append(",\n  \"completion\": ").Append(Q(r.Completion.ToString()))
             .Append(",\n  \"completionNote\": ").Append(Q(r.CompletionNote)).Append(",\n  \"measurements\": [");
            b.Append(string.Join(",", r.Measurements.Select(m => $"\n    {{\"kind\": {Q(m.Kind)}, \"unit\": {Q(m.Unit)}, \"source\": {Q(m.Source)}, \"readings\": {m.Readings}, \"expected\": {m.Expected}, \"coveragePct\": {N(m.CoveragePct)}, \"mean\": {N(m.Mean)}, \"min\": {N(m.Min)}, \"max\": {N(m.Max)}, \"trend\": {Q(m.Trend)}}}")));
            b.Append("\n  ],\n  \"gaps\": [");
            b.Append(string.Join(",", r.Gaps.Select(g => $"\n    {{\"kind\": {Q(g.Kind)}, \"startUtc\": {T(g.StartUtc)}, \"endUtc\": {T(g.EndUtc)}, \"reason\": {Q(g.Reason)}}}")));
            b.Append("\n  ],\n  \"medicationEvents\": [");
            b.Append(string.Join(",", r.MedicationEvents.Select(e => $"\n    {{\"timeUtc\": {T(e.TimeUtc)}, \"kind\": {Q(e.Kind)}, \"text\": {Q(e.Text)}, \"source\": {Q(e.Source)}}}")));
            b.Append("\n  ],\n  \"symptoms\": [");
            b.Append(string.Join(",", r.Symptoms.Select(e => $"\n    {{\"timeUtc\": {T(e.TimeUtc)}, \"text\": {Q(e.Text)}, \"source\": {Q(e.Source)}}}")));
            b.Append("\n  ],\n  \"deviceAndAlertEvents\": ").Append(r.DeviceAndAlertEvents.Count).Append("\n}\n");
            return b.ToString();
        }
    }
}
