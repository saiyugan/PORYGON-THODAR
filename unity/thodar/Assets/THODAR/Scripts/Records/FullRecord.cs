using System;
using System.Collections.Generic;
using System.Linq;
using Thodar.Core;
using Thodar.Ver;

namespace Thodar.Records
{
    /// <summary>The patient-owned wearable registration (the device belongs to the patient, not to a hospital).</summary>
    public sealed class WearableRegistration
    {
        public string DeviceId, Model, OwnerPatientId, OwnerName, RegisteredVia;
        public DateTime RegisteredUtc;
        public string[] RingChannels;
        public string LinkNote;
        public readonly List<string> HospitalsSeenWith = new List<string>();
    }

    public sealed class RecordEntry
    {
        public DateTime? TimeUtc;
        public string Title, Detail, Facility, Source, Verification;
    }

    /// <summary>
    /// The SAME synthetic patient record behind every view (hospital dashboard, patient app, QR browser page).
    /// Unity only displays it. Production storage, access rules for the QR route and audit belong to the THODAR
    /// backend; none of that is implemented here.
    /// </summary>
    public sealed class FullRecord
    {
        public PatientProfile Patient;
        public WearableRegistration Wearable;
        public readonly List<RecordEntry> Conditions = new List<RecordEntry>();
        public readonly List<RecordEntry> Allergies = new List<RecordEntry>();
        public readonly List<RecordEntry> Labs = new List<RecordEntry>();
        public readonly List<RecordEntry> Documents = new List<RecordEntry>();
        public readonly List<RecordEntry> FollowUps = new List<RecordEntry>();
        public MedJourney Medications;
        public List<VerFinding> VerFindings = new List<VerFinding>();
        public HourlyReportSimulation Reports;

        public static FullRecord Demo(PatientProfile p, MedJourney meds, HourlyReportSimulation reports)
        {
            var r = new FullRecord { Patient = p, Medications = meds, Reports = reports };
            r.Wearable = new WearableRegistration
            {
                DeviceId = p.WristUnitId, Model = "THODAR four-ring wearable (concept)", OwnerPatientId = p.PatientId, OwnerName = p.DisplayName,
                RegisteredVia = "THODAR patient app (owner registration)", RegisteredUtc = new DateTime(2026, 11, 28, 6, 0, 0, DateTimeKind.Utc),
                RingChannels = p.RingChannelIds, LinkNote = "Rings \u2192 wrist unit \u2192 THODAR platform. Shown wired in this model; wireless ring links are the stated product concept.",
            };
            r.Wearable.HospitalsSeenWith.AddRange(new[] { "Hospital A (demo)", "Hospital B (demo)" });
            foreach (var t in meds.Targets.Where(t => t.IsCondition))
                r.Conditions.Add(new RecordEntry { TimeUtc = t.TimeUtc, Title = t.Label + (t.Resolved ? " (resolved)" : " (active)"), Facility = t.Facility, Source = "clinician", Verification = t.Verification.ToString() });
            r.Conditions.Add(new RecordEntry { TimeUtc = new DateTime(2026, 6, 10, 4, 30, 0, DateTimeKind.Utc), Title = "Inpatient stay, 3 days (resolved)", Detail = "Discharge summary available", Facility = "Hospital C (demo)", Source = "clinician", Verification = "Confirmed" });
            r.Allergies.Add(new RecordEntry { TimeUtc = new DateTime(2025, 3, 4, 4, 30, 0, DateTimeKind.Utc), Title = "Penicillin: rash (non-severe)", Facility = "Hospital A (demo)", Source = "clinician", Verification = "Confirmed" });
            r.Allergies.Add(new RecordEntry { Title = "Simvastatin: muscle pain with raised CK (intolerance, Oct 2026)", Facility = "Hospital A (demo)", Source = "clinician", Verification = "Confirmed" });
            r.Labs.Add(new RecordEntry { TimeUtc = new DateTime(2026, 10, 13, 4, 30, 0, DateTimeKind.Utc), Title = "Creatine kinase: raised", Detail = "Synthetic value placeholder", Facility = "Hospital A (demo)", Source = "lab", Verification = "Confirmed" });
            r.Labs.Add(new RecordEntry { TimeUtc = new DateTime(2026, 12, 2, 4, 30, 0, DateTimeKind.Utc), Title = "Renal function panel: within reference", Facility = "Hospital A (demo)", Source = "lab", Verification = "Confirmed" });
            r.Documents.Add(new RecordEntry { TimeUtc = new DateTime(2026, 6, 13, 4, 30, 0, DateTimeKind.Utc), Title = "Discharge summary (PDF, synthetic)", Facility = "Hospital C (demo)", Source = "clinician", Verification = "Confirmed" });
            r.Documents.Add(new RecordEntry { TimeUtc = new DateTime(2026, 12, 2, 4, 30, 0, DateTimeKind.Utc), Title = "Cardiology clinic letter (synthetic)", Facility = "Hospital A (demo)", Source = "clinician", Verification = "Confirmed" });
            foreach (var f in p.OpenFollowUps) r.FollowUps.Add(new RecordEntry { Title = f, Facility = "Hospital A (demo)", Source = "clinician", Verification = "Open" });
            r.VerFindings = VerEngine.Check(meds, VerDemo.Knowledge(), VerDemo.DecisionUtc);
            return r;
        }

        /// <summary>Plain-language "why am I taking this?" lines for the patient app (current medications only).</summary>
        public List<(string drug, string why, string from)> WhyCards()
        {
            var list = new List<(string, string, string)>();
            foreach (var a in VerEngine.ActiveStarts(Medications, VerDemo.DecisionUtc))
            {
                var link = Medications.Links.FirstOrDefault(l => l.FromEventId == a.Id && l.Relation == Relation.Treats && l.Verification == Verification.Confirmed);
                var t = link != null ? Medications.Target(link.TargetId) : null;
                list.Add((a.Drug + " " + a.Dose, t != null ? "For " + t.Label.ToLowerInvariant() : "Reason not recorded: ask your doctor to add it", "Started " + VerEngine.Fmt(a.TimeUtc) + " at " + a.Facility));
            }
            return list;
        }
    }
}
