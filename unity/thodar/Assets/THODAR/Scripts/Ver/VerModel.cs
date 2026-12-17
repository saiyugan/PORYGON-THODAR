using System;
using System.Collections.Generic;

namespace Thodar.Ver
{
    // Vēr (வேர், "root"): medication-journey reasons across hospitals. Independent of the monitoring engine
    // (Thodar.Core): it shares no code or rules with it. All data in this prototype is SYNTHETIC.

    public enum MedEventKind { Prescribed, Dispensed, Administered, ReportedTaken, ReportedMissed, DoseChanged, Stopped, Restarted, Draft }
    public enum DraftIntent { None, NewDrug, DoseIncrease, Restart }
    public enum Relation { Treats, TriggeredBy, StoppedBecause, ChangedBecause }
    public enum Verification { Confirmed, Unconfirmed, Refuted }
    public enum RecordSource { Clinician, Patient, Pharmacy, AiSuggestion }
    public enum FindingState { Open, Acknowledged, Dismissed }
    public enum Detector { Cascade, Resurrection, Orphan, FalseFailure }

    public sealed class MedEvent
    {
        public string Id, Drug, DrugClass, Dose, Facility, Actor;
        public MedEventKind Kind;
        public DraftIntent Intent;
        public DateTime TimeUtc;
        public RecordSource Source;
        public Verification Verification = Verification.Confirmed;
    }

    /// <summary>A problem, symptom or observation that a medication event can point to.</summary>
    public sealed class ClinicalItem
    {
        public string Id, Code, Label, Facility, OriginalText, SuggestedBy;
        public bool IsCondition;          // condition (problem list) vs observation/symptom
        public bool Resolved;
        public DateTime TimeUtc;
        public DateTime? ResolvedUtc;
        public RecordSource Source;
        public Verification Verification = Verification.Confirmed;
    }

    public sealed class ReasonLink
    {
        public string FromEventId, TargetId, AssertedBy;
        public Relation Relation;
        public RecordSource Source;
        public Verification Verification = Verification.Confirmed;
    }

    /// <summary>Demonstration knowledge: a drug class with a known effect that is sometimes treated with another class.</summary>
    public sealed class EffectRule
    {
        public string DrugClass, EffectCode, EffectLabel, CascadeClass, Evidence;
    }

    public sealed class MedJourney
    {
        public string PatientId, PatientName;
        public readonly List<MedEvent> Events = new List<MedEvent>();
        public readonly List<ClinicalItem> Targets = new List<ClinicalItem>();
        public readonly List<ReasonLink> Links = new List<ReasonLink>();
        public MedEvent Event(string id) => Events.Find(e => e.Id == id);
        public ClinicalItem Target(string id) => Targets.Find(t => t.Id == id);
    }

    public sealed class VerFinding
    {
        public string Id;
        public Detector Detector;
        public string Title;          // always phrased as "possible" / "review"
        public string Why;            // which rule matched, in plain words
        public readonly List<string> ChainIds = new List<string>();   // event and target ids, in order
        public FindingState State = FindingState.Open;
        public string ReviewReason, ReviewedBy;
        public DateTime? ReviewedUtc;
        public string ForDraftId;
    }
}
