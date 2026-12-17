using System;
using System.Linq;
using NUnit.Framework;
using Thodar.Core;
using Thodar.Records;
using Thodar.Ver;

namespace Thodar.Tests
{
    /// <summary>Vēr detectors and hourly reports (pure C#). Vēr is tested in isolation from the monitoring engine.</summary>
    public class ThodarVerAndReportTests
    {
        [Test]
        public void Ver_Meena_FindsExactlyTheFourDemoPatterns()
        {
            var f = VerEngine.Check(VerDemo.Meena(), VerDemo.Knowledge(), VerDemo.DecisionUtc);
            CollectionAssert.AreEquivalent(new[] { Detector.Cascade, Detector.Resurrection, Detector.FalseFailure, Detector.Orphan }, f.Select(x => x.Detector).ToArray());
            var c = f.First(x => x.Detector == Detector.Cascade);
            CollectionAssert.AreEqual(new[] { "E-AML-1", "O-OED", "D-FUR" }, c.ChainIds.ToArray());
            StringAssert.Contains("not a confirmed cause", c.Why);
            Assert.IsTrue(f.All(x => x.State == FindingState.Open));
        }

        [Test]
        public void Ver_NegativeControl_ProducesNoFinding()
        {
            var f = VerEngine.Check(VerDemo.Ravi(), VerDemo.Knowledge(), VerDemo.DecisionUtc);
            Assert.AreEqual(0, f.Count, string.Join("; ", f.Select(x => x.Title)));
        }

        [Test]
        public void Ver_UnconfirmedAiSuggestion_NeverFires()
        {
            var j = VerDemo.Meena();
            j.Target("O-OED").Verification = Verification.Unconfirmed;
            var f = VerEngine.Check(j, VerDemo.Knowledge(), VerDemo.DecisionUtc);
            Assert.IsFalse(f.Any(x => x.Detector == Detector.Cascade));
        }

        [Test]
        public void Ver_SymptomBeforeDrug_IsNotACascade()
        {
            var j = VerDemo.Meena();
            j.Target("O-OED").TimeUtc = j.Event("E-AML-1").TimeUtc.AddDays(-3);
            Assert.IsFalse(VerEngine.Check(j, VerDemo.Knowledge(), VerDemo.DecisionUtc).Any(x => x.Detector == Detector.Cascade));
        }

        [Test]
        public void Ver_FalseFailure_CountsOnlyPatientReports_AndUsesThreshold()
        {
            var f = VerEngine.Check(VerDemo.Meena(), VerDemo.Knowledge(), VerDemo.DecisionUtc).First(x => x.Detector == Detector.FalseFailure);
            StringAssert.Contains("9 of 28", f.Title);
            StringAssert.Contains("not a conclusion", f.Why);
        }

        [Test]
        public void Ver_Review_RequiresReason()
        {
            var f = VerEngine.Check(VerDemo.Meena(), VerDemo.Knowledge(), VerDemo.DecisionUtc)[0];
            Assert.IsTrue(Throws(() => VerEngine.Review(f, FindingState.Dismissed, "", "Dr B", VerDemo.DecisionUtc)));
            VerEngine.Review(f, FindingState.Acknowledged, "Will review amlodipine dose instead", "Dr B", VerDemo.DecisionUtc);
            Assert.AreEqual(FindingState.Acknowledged, f.State);
        }

        [Test]
        public void Ver_NoFindingRecommendsADrugOrDose()
        {
            foreach (var f in VerEngine.Check(VerDemo.Meena(), VerDemo.Knowledge(), VerDemo.DecisionUtc))
                foreach (var w in new[] { "switch to", "recommend", "substitute", "should take", "increase to" })
                    Assert.IsFalse((f.Title + " " + f.Why).ToLowerInvariant().Contains(w), f.Detector + ": " + w);
        }

        private static HourlyReportSimulation Day()
        {
            var p = PatientProfile.Demo(DemoRunner.DemoStartUtc);
            var sim = new HourlyReportSimulation(p, DemoRunner.DemoStartUtc);
            sim.Advance(4 * 3600);
            return sim;
        }

        [Test]
        public void Reports_OnePerCompletedHour_Chronological()
        {
            var sim = Day();
            Assert.AreEqual(4, sim.Reports.Count);
            for (int i = 0; i < 4; i++)
            {
                Assert.AreEqual(DemoRunner.DemoStartUtc.AddHours(i), sim.Reports[i].WindowStartUtc);
                Assert.AreEqual(sim.Reports[i].WindowStartUtc.AddHours(1), sim.Reports[i].WindowEndUtc);
                Assert.Greater(sim.Reports[i].GeneratedUtc, sim.Reports[i].WindowEndUtc);
            }
            var half = new HourlyReportSimulation(PatientProfile.Demo(DemoRunner.DemoStartUtc), DemoRunner.DemoStartUtc);
            half.Advance(3599);
            Assert.AreEqual(0, half.Reports.Count, "no report before the hour completes");
        }

        [Test]
        public void Reports_DisconnectionMakesHourIncomplete_WithGap()
        {
            var sim = Day();
            var r1 = sim.Reports[0]; var r2 = sim.Reports[1]; var r3 = sim.Reports[2];
            Assert.AreEqual(ReportCompletion.Complete, r1.Completion, r1.CompletionNote);
            Assert.AreEqual(ReportCompletion.Incomplete, r2.Completion);
            Assert.IsTrue(r2.Gaps.Any(g => g.Kind == Kinds.HeartRate && g.Minutes >= 14 && g.Reason.Contains("disconnected")));
            Assert.IsTrue(r2.DeviceAndAlertEvents.Any(e => e.Kind == EventKind.DeviceLink));
            Assert.AreEqual(ReportCompletion.Incomplete, r3.Completion);
            Assert.IsTrue(r3.Gaps.Any(g => g.Kind == Kinds.SpO2));
        }

        [Test]
        public void Reports_MissingDataIsNotAValue_AndPrescriptionsAreNotIntake()
        {
            var sim = Day();
            foreach (var r in sim.Reports)
            {
                var temp = r.Measurements.First(m => m.Kind == Kinds.Temperature);
                Assert.AreEqual(0, temp.Readings); Assert.IsNull(temp.Mean); Assert.AreEqual("UNAVAILABLE", temp.Source);
                Assert.IsTrue(r.MedicationEvents.All(e => e.Source == "patient-reported"));
            }
            Assert.AreEqual(1, sim.Reports[0].MedicationEvents.Count);
            Assert.AreEqual(1, sim.Reports[3].MedicationEvents.Count);
            Assert.AreEqual(1, sim.Reports[2].Symptoms.Count);
        }

        [Test]
        public void FullRecord_ContainsAllSections_AndWearableIsPatientOwned()
        {
            var p = PatientProfile.Demo(DemoRunner.DemoStartUtc);
            var rec = FullRecord.Demo(p, VerDemo.Meena(), Day());
            Assert.AreEqual(p.PatientId, rec.Wearable.OwnerPatientId);
            Assert.IsNotEmpty(rec.Allergies.First().Title);
            Assert.Greater(rec.Conditions.Count, 0); Assert.Greater(rec.Labs.Count, 0); Assert.Greater(rec.Documents.Count, 0);
            Assert.AreEqual(4, rec.Reports.Reports.Count);
            Assert.AreEqual(4, rec.VerFindings.Count);
            Assert.IsTrue(rec.WhyCards().Any(w => w.why.StartsWith("Reason not recorded")));
        }

        private static bool Throws(Action a) { try { a(); return false; } catch (ArgumentException) { return true; } }
    }
}
