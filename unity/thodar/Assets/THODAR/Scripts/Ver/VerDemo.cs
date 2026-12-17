using System;
using System.Collections.Generic;

namespace Thodar.Ver
{
    /// <summary>SYNTHETIC demonstration journeys (no real patients, hospitals or clinicians).</summary>
    public static class VerDemo
    {
        public static readonly TimeSpan Ist = new TimeSpan(5, 30, 0);
        private static DateTime T(int y, int m, int d, int h = 10, int min = 0) => new DateTime(y, m, d, h, min, 0, DateTimeKind.Utc) - Ist;

        /// <summary>The decision moment of the demo: Hospital B, 9 Jan 2027, 10:30 IST.</summary>
        public static readonly DateTime DecisionUtc = T(2027, 1, 9, 10, 30);

        /// <summary>Demonstration knowledge table. One documented pair; a real deployment needs a curated, larger table.</summary>
        public static List<EffectRule> Knowledge() => new List<EffectRule>
        {
            new EffectRule { DrugClass = "Dihydropyridine CCB", EffectCode = "peripheral-oedema", EffectLabel = "Peripheral oedema", CascadeClass = "Loop diuretic",
                             Evidence = "Savage et al., JAMA Intern Med 2020" },
        };

        public static MedJourney Meena()
        {
            var j = new MedJourney { PatientId = "THD-DEMO-0001", PatientName = "Meena Sundar" };
            // problems
            j.Targets.Add(new ClinicalItem { Id = "C-HTN", Code = "hypertension", Label = "Hypertension", IsCondition = true, Facility = "Hospital A", TimeUtc = T(2026, 12, 2), Source = RecordSource.Clinician });
            j.Targets.Add(new ClinicalItem { Id = "C-LIP", Code = "hyperlipidaemia", Label = "Hyperlipidaemia", IsCondition = true, Facility = "Hospital A", TimeUtc = T(2026, 9, 20), Source = RecordSource.Clinician });
            // simvastatin: started, then stopped for a confirmed reaction
            j.Events.Add(new MedEvent { Id = "E-SIM-1", Drug = "Simvastatin", DrugClass = "Statin", Dose = "20 mg nightly", Kind = MedEventKind.Prescribed, Facility = "Hospital A", Actor = "Cardiologist", TimeUtc = T(2026, 9, 20), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "E-SIM-1", Relation = Relation.Treats, TargetId = "C-LIP", AssertedBy = "Hospital A cardiologist", Source = RecordSource.Clinician });
            j.Targets.Add(new ClinicalItem { Id = "O-MYAL", Code = "myalgia-ck", Label = "muscle pain with raised CK", Facility = "Hospital A", TimeUtc = T(2026, 10, 13), Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "E-SIM-2", Drug = "Simvastatin", DrugClass = "Statin", Kind = MedEventKind.Stopped, Facility = "Hospital A", Actor = "Cardiologist", TimeUtc = T(2026, 10, 14), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "E-SIM-2", Relation = Relation.StoppedBecause, TargetId = "O-MYAL", AssertedBy = "Hospital A cardiologist", Source = RecordSource.Clinician });
            // pantoprazole: started during an earlier admission, no indication recorded
            j.Events.Add(new MedEvent { Id = "E-PAN-1", Drug = "Pantoprazole", DrugClass = "Proton pump inhibitor", Dose = "40 mg daily", Kind = MedEventKind.Prescribed, Facility = "Hospital C", Actor = "Ward doctor", TimeUtc = T(2026, 6, 11), Source = RecordSource.Clinician });
            // amlodipine for hypertension
            j.Events.Add(new MedEvent { Id = "E-AML-1", Drug = "Amlodipine", DrugClass = "Dihydropyridine CCB", Dose = "5 mg daily", Kind = MedEventKind.Prescribed, Facility = "Hospital A", Actor = "Cardiologist", TimeUtc = T(2026, 12, 2), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "E-AML-1", Relation = Relation.Treats, TargetId = "C-HTN", AssertedBy = "Hospital A cardiologist", Source = RecordSource.Clinician });
            // patient-reported intake, 28 days before the decision: 9 missed (deterministic pattern)
            var missedDays = new HashSet<int> { 2, 5, 8, 11, 14, 17, 20, 23, 26 };
            for (int k = 1; k <= 28; k++)
            {
                var day = DecisionUtc.AddDays(-k).AddHours(1);   // daily at 11:30 IST, inside the 28-day window of the 10:38 draft
                bool miss = missedDays.Contains(k);
                j.Events.Add(new MedEvent { Id = "E-AML-R" + k.ToString("00"), Drug = "Amlodipine", DrugClass = "Dihydropyridine CCB", Kind = miss ? MedEventKind.ReportedMissed : MedEventKind.ReportedTaken, Facility = "Patient app", Actor = "Patient", TimeUtc = day, Source = RecordSource.Patient });
            }
            // 23 Dec: patient report, AI suggestion confirmed by the patient
            j.Targets.Add(new ClinicalItem { Id = "O-OED", Code = "peripheral-oedema", Label = "Ankle swelling (peripheral oedema)", Facility = "Patient app", TimeUtc = T(2026, 12, 23, 19, 10),
                                             OriginalText = "My ankles are swollen", SuggestedBy = "Nemotron (simulated suggestion)", Source = RecordSource.Patient, Verification = Verification.Confirmed });
            // 9 Jan, Hospital B: three drafts
            j.Events.Add(new MedEvent { Id = "D-FUR", Drug = "Furosemide", DrugClass = "Loop diuretic", Dose = "40 mg daily", Kind = MedEventKind.Draft, Intent = DraftIntent.NewDrug, Facility = "Hospital B", Actor = "General physician", TimeUtc = DecisionUtc, Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "D-FUR", Relation = Relation.TriggeredBy, TargetId = "O-OED", AssertedBy = "Hospital B physician", Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "D-SIM", Drug = "Simvastatin", DrugClass = "Statin", Dose = "20 mg nightly", Kind = MedEventKind.Draft, Intent = DraftIntent.Restart, Facility = "Hospital B", Actor = "General physician", TimeUtc = DecisionUtc.AddMinutes(4), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "D-SIM", Relation = Relation.Treats, TargetId = "C-LIP", AssertedBy = "Hospital B physician", Source = RecordSource.Clinician });
            j.Targets.Add(new ClinicalItem { Id = "O-BP", Code = "bp-above-target", Label = "Clinic BP above target", Facility = "Hospital B", TimeUtc = DecisionUtc.AddMinutes(-20), Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "D-AML", Drug = "Amlodipine", DrugClass = "Dihydropyridine CCB", Dose = "5 mg \u2192 10 mg daily", Kind = MedEventKind.Draft, Intent = DraftIntent.DoseIncrease, Facility = "Hospital B", Actor = "General physician", TimeUtc = DecisionUtc.AddMinutes(8), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "D-AML", Relation = Relation.ChangedBecause, TargetId = "O-BP", AssertedBy = "Hospital B physician", Source = RecordSource.Clinician });
            return j;
        }

        /// <summary>Negative control: furosemide drafted for documented heart failure while on amlodipine. Nothing should fire.</summary>
        public static MedJourney Ravi()
        {
            var j = new MedJourney { PatientId = "THD-DEMO-0002", PatientName = "Ravi Kumar" };
            j.Targets.Add(new ClinicalItem { Id = "C-HF", Code = "heart-failure", Label = "Heart failure", IsCondition = true, Facility = "Hospital A", TimeUtc = T(2026, 5, 4), Source = RecordSource.Clinician });
            j.Targets.Add(new ClinicalItem { Id = "C-HTN2", Code = "hypertension", Label = "Hypertension", IsCondition = true, Facility = "Hospital A", TimeUtc = T(2026, 5, 4), Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "E-FUR-1", Drug = "Furosemide", DrugClass = "Loop diuretic", Dose = "20 mg daily", Kind = MedEventKind.Prescribed, Facility = "Hospital A", Actor = "Cardiologist", TimeUtc = T(2026, 5, 10), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "E-FUR-1", Relation = Relation.Treats, TargetId = "C-HF", AssertedBy = "Hospital A cardiologist", Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "E-AML-9", Drug = "Amlodipine", DrugClass = "Dihydropyridine CCB", Dose = "5 mg daily", Kind = MedEventKind.Prescribed, Facility = "Hospital A", Actor = "Cardiologist", TimeUtc = T(2026, 11, 1), Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "E-AML-9", Relation = Relation.Treats, TargetId = "C-HTN2", AssertedBy = "Hospital A cardiologist", Source = RecordSource.Clinician });
            j.Events.Add(new MedEvent { Id = "D-FUR-2", Drug = "Furosemide", DrugClass = "Loop diuretic", Dose = "20 mg \u2192 40 mg daily", Kind = MedEventKind.Draft, Intent = DraftIntent.DoseIncrease, Facility = "Hospital B", Actor = "General physician", TimeUtc = DecisionUtc, Source = RecordSource.Clinician });
            j.Links.Add(new ReasonLink { FromEventId = "D-FUR-2", Relation = Relation.ChangedBecause, TargetId = "C-HF", AssertedBy = "Hospital B physician", Source = RecordSource.Clinician });
            for (int k = 1; k <= 28; k++)
                j.Events.Add(new MedEvent { Id = "E-FUR-R" + k.ToString("00"), Drug = "Furosemide", DrugClass = "Loop diuretic", Kind = k == 10 ? MedEventKind.ReportedMissed : MedEventKind.ReportedTaken, Facility = "Patient app", Actor = "Patient", TimeUtc = DecisionUtc.AddDays(-k), Source = RecordSource.Patient });
            return j;
        }
    }
}
