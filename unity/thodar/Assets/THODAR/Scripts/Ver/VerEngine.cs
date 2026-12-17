using System;
using System.Collections.Generic;
using System.Linq;

namespace Thodar.Ver
{
    /// <summary>
    /// The four deterministic Vēr detectors. Findings are prompts for clinical review, never diagnoses, causal
    /// conclusions, substitutions or dose advice. Only CONFIRMED links and items can produce a finding; an
    /// AI-suggested (unconfirmed) item is shown but never fires.
    /// </summary>
    public static class VerEngine
    {
        public const int CascadeWindowDays = 120;
        public const int AdherenceWindowDays = 28;
        public const double MissedShareThreshold = 0.20;   // demonstration setting, labelled as such in the UI

        public static List<VerFinding> Check(MedJourney j, IList<EffectRule> kb, DateTime nowUtc)
        {
            var f = new List<VerFinding>();
            foreach (var d in j.Events.Where(e => e.Kind == MedEventKind.Draft))
            {
                Cascade(j, kb, d, f);
                Resurrection(j, d, f);
                FalseFailure(j, d, nowUtc, f);
            }
            Orphans(j, f);
            for (int i = 0; i < f.Count; i++) f[i].Id = "VF-" + (i + 1).ToString("00");
            return f;
        }

        private static bool Ok(Verification v) => v == Verification.Confirmed;

        /// <summary>Active (started and not stopped) non-draft medications at a time.</summary>
        public static List<MedEvent> ActiveStarts(MedJourney j, DateTime atUtc)
        {
            var res = new List<MedEvent>();
            foreach (var g in j.Events.Where(e => e.TimeUtc <= atUtc && e.Kind != MedEventKind.Draft).GroupBy(e => e.Drug))
            {
                var last = g.Where(e => e.Kind == MedEventKind.Prescribed || e.Kind == MedEventKind.Restarted || e.Kind == MedEventKind.Stopped).OrderBy(e => e.TimeUtc).LastOrDefault();
                if (last != null && last.Kind != MedEventKind.Stopped) res.Add(g.Where(e => e.Kind == MedEventKind.Prescribed || e.Kind == MedEventKind.Restarted).OrderBy(e => e.TimeUtc).First());
            }
            return res;
        }

        // 1. Cascade: the draft is triggered by a confirmed symptom that the knowledge table lists as an effect of an
        //    active drug's class, the symptom started after that drug (within the window) and the draft's class is the
        //    class commonly used to treat that effect.
        private static void Cascade(MedJourney j, IList<EffectRule> kb, MedEvent draft, List<VerFinding> f)
        {
            foreach (var link in j.Links.Where(l => l.FromEventId == draft.Id && l.Relation == Relation.TriggeredBy))
            {
                var sym = j.Target(link.TargetId);
                if (sym == null || sym.IsCondition || !Ok(sym.Verification) || !Ok(link.Verification)) continue;
                foreach (var a in ActiveStarts(j, draft.TimeUtc))
                {
                    var rule = kb.FirstOrDefault(r => r.DrugClass == a.DrugClass && r.EffectCode == sym.Code && r.CascadeClass == draft.DrugClass);
                    if (rule == null) continue;
                    var gap = (sym.TimeUtc - a.TimeUtc).TotalDays;
                    if (gap < 0 || gap > CascadeWindowDays) continue;
                    var v = new VerFinding
                    {
                        Detector = Detector.Cascade, ForDraftId = draft.Id,
                        Title = "Possible prescribing cascade: review before starting " + draft.Drug,
                        Why = $"{sym.Label} was reported {Math.Round(gap)} days after {a.Drug} started at {a.Facility}. " +
                              $"{rule.EffectLabel} is a known effect of {rule.DrugClass} drugs ({rule.Evidence}), and {draft.Drug} ({draft.DrugClass}) is drafted to treat it at {draft.Facility}. " +
                              "This is a possible relationship, not a confirmed cause.",
                    };
                    v.ChainIds.AddRange(new[] { a.Id, sym.Id, draft.Id });
                    f.Add(v);
                }
            }
        }

        // 2. Resurrection: the draft restarts a drug that was stopped because of a confirmed reaction.
        private static void Resurrection(MedJourney j, MedEvent draft, List<VerFinding> f)
        {
            foreach (var stop in j.Events.Where(e => e.Kind == MedEventKind.Stopped && e.Drug == draft.Drug && e.TimeUtc < draft.TimeUtc))
            {
                var why = j.Links.FirstOrDefault(l => l.FromEventId == stop.Id && l.Relation == Relation.StoppedBecause && Ok(l.Verification));
                var reaction = why != null ? j.Target(why.TargetId) : null;
                if (reaction == null || !Ok(reaction.Verification)) continue;
                var v = new VerFinding
                {
                    Detector = Detector.Resurrection, ForDraftId = draft.Id,
                    Title = draft.Drug + " was previously stopped because of a reaction: review before restarting",
                    Why = $"{stop.Facility} stopped {stop.Drug} on {Fmt(stop.TimeUtc)} because of {reaction.Label}. {draft.Facility} is now drafting it again. Restarting may still be appropriate; this is a prompt, not a prohibition.",
                };
                v.ChainIds.AddRange(new[] { stop.Id, reaction.Id, draft.Id });
                f.Add(v);
            }
        }

        // 3. Orphan: an active drug with no confirmed "treats" link, or whose treated condition is resolved.
        private static void Orphans(MedJourney j, List<VerFinding> f)
        {
            var now = j.Events.Count == 0 ? DateTime.MinValue : j.Events.Max(e => e.TimeUtc);
            foreach (var a in ActiveStarts(j, now))
            {
                var treats = j.Links.Where(l => l.FromEventId == a.Id && l.Relation == Relation.Treats).ToList();
                var live = treats.Select(l => (l, t: j.Target(l.TargetId))).Where(x => x.t != null && Ok(x.l.Verification) && !x.t.Resolved).ToList();
                if (live.Count > 0) continue;
                var resolved = treats.Select(l => j.Target(l.TargetId)).FirstOrDefault(t => t != null && t.Resolved);
                var v = new VerFinding
                {
                    Detector = Detector.Orphan,
                    Title = resolved != null ? a.Drug + ": its recorded reason is marked resolved" : a.Drug + ": reason unknown",
                    Why = resolved != null
                        ? $"{a.Drug} (started {Fmt(a.TimeUtc)} at {a.Facility}) was linked to {resolved.Label}, marked resolved on {Fmt(resolved.ResolvedUtc ?? resolved.TimeUtc)}. It may still be needed; please confirm the current reason."
                        : $"{a.Drug} (started {Fmt(a.TimeUtc)} at {a.Facility}) has no recorded indication in the shared record. This does not mean it is unnecessary; please record or confirm why it is taken.",
                };
                v.ChainIds.Add(a.Id);
                if (resolved != null) v.ChainIds.Add(resolved.Id);
                f.Add(v);
            }
        }

        // 4. False failure: a dose increase drafted while the patient reported missing at least the threshold share of
        //    expected doses in the previous 28 days. Shown as context, not as the cause.
        private static void FalseFailure(MedJourney j, MedEvent draft, DateTime nowUtc, List<VerFinding> f)
        {
            if (draft.Intent != DraftIntent.DoseIncrease) return;
            var from = draft.TimeUtc.AddDays(-AdherenceWindowDays);
            var reports = j.Events.Where(e => e.Drug == draft.Drug && e.TimeUtc >= from && e.TimeUtc < draft.TimeUtc && (e.Kind == MedEventKind.ReportedTaken || e.Kind == MedEventKind.ReportedMissed)).ToList();
            int missed = reports.Count(e => e.Kind == MedEventKind.ReportedMissed), total = reports.Count;
            if (total == 0) return;
            double share = (double)missed / total;
            if (share < MissedShareThreshold) return;
            var v = new VerFinding
            {
                Detector = Detector.FalseFailure, ForDraftId = draft.Id,
                Title = $"Patient reported {missed} of {total} {draft.Drug} doses missed: context for the dose increase",
                Why = $"In the {AdherenceWindowDays} days before this draft, the patient app recorded {missed} missed and {total - missed} taken doses (patient-reported, {Math.Round(share * 100)}%). " +
                      $"The demonstration threshold is {MissedShareThreshold * 100:0}%. Missed doses may or may not explain the response; this is context, not a conclusion.",
            };
            v.ChainIds.AddRange(reports.Where(e => e.Kind == MedEventKind.ReportedMissed).Select(e => e.Id));
            v.ChainIds.Add(draft.Id);
            f.Add(v);
        }

        public static string Fmt(DateTime utc) => (utc + new TimeSpan(5, 30, 0)).ToString("d MMM yyyy");

        public static void Review(VerFinding f, FindingState state, string reason, string by, DateTime nowUtc)
        {
            if (state != FindingState.Open && string.IsNullOrWhiteSpace(reason)) throw new ArgumentException("a review reason is required");
            f.State = state; f.ReviewReason = reason; f.ReviewedBy = by; f.ReviewedUtc = nowUtc;
        }
    }
}
