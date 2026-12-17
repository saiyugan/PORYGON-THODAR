using System;
using System.Linq;
using NUnit.Framework;
using Thodar.Core;

namespace Thodar.Tests
{
    /// <summary>Rules of the THODAR monitoring layer. Pure C#: runs in Unity (Test Runner, EditMode) and in dotnet.</summary>
    public class ThodarCoreTests
    {
        private static DemoRunner Run(ScenarioId id, double t)
        {
            var r = new DemoRunner(id);
            r.Advance(t);
            return r;
        }

        private static Measurement M(DemoRunner r, string kind) => r.Engine.Last.Measurements[kind];

        [Test]
        public void Scenarios_AreDeterministic()
        {
            foreach (var id in new[] { ScenarioId.Normal, ScenarioId.Abnormal, ScenarioId.Disconnection, ScenarioId.MissingData, ScenarioId.Reconnection, ScenarioId.Guided })
            {
                var a = new DemoRunner(id); a.RunToEnd();
                var b = new DemoRunner(id); b.Advance(0.37); b.Advance(13.9); b.RunToEnd();   // different step pattern
                var ta = a.Engine.Trend(Kinds.HeartRate).Select(p => p.Value).ToArray();
                var tb = b.Engine.Trend(Kinds.HeartRate).Select(p => p.Value).ToArray();
                CollectionAssert.AreEqual(ta, tb, id.ToString());
                CollectionAssert.AreEqual(a.Engine.Events.Select(e => e.Text).ToArray(), b.Engine.Events.Select(e => e.Text).ToArray(), id + " events");
            }
        }

        [Test]
        public void Synthetic_Values_AreLabelledSimulated_NeverMeasured()
        {
            var r = new DemoRunner(ScenarioId.Guided);
            for (int t = 0; t < 300; t++)
            {
                r.Advance(1);
                foreach (var m in r.Engine.Last.Measurements.Values)
                {
                    Assert.AreNotEqual(DataSource.Measured, m.Source, "t=" + t + " " + m.Kind);
                    if (m.Value.HasValue) Assert.AreEqual(DataSource.Simulated, m.Source);
                }
                foreach (var e in r.Engine.Events) Assert.AreNotEqual("MEASURED", e.Source);
            }
        }

        [Test]
        public void Normal_AllLive_NoAlerts()
        {
            var r = new DemoRunner(ScenarioId.Normal);
            for (int t = 0; t < 60; t++)
            {
                r.Advance(1);
                var f = r.Engine.Last;
                Assert.AreEqual(MeasurementStatus.Live, f.Measurements[Kinds.HeartRate].Status);
                Assert.AreEqual(MeasurementStatus.Live, f.Measurements[Kinds.SpO2].Status);
                Assert.AreEqual(4, f.UsableRingChannels);
                Assert.IsEmpty(f.ActiveAlerts, "t=" + t);
                Assert.AreEqual(LinkState.Connected, f.WristUnit.Link);
            }
        }

        [Test]
        public void Every_Measurement_Carries_Required_Fields()
        {
            var r = Run(ScenarioId.Normal, 10);
            foreach (var m in r.Engine.Last.Measurements.Values)
            {
                Assert.IsNotEmpty(m.Name); Assert.IsNotEmpty(m.Unit); Assert.IsNotEmpty(m.DeviceId);
                Assert.AreEqual("THD-DEMO-0001", m.PatientId);
                if (m.Value.HasValue) Assert.IsTrue(m.TimestampUtc.HasValue);
            }
        }

        [Test]
        public void Temperature_IsUnavailable_NoInventedValue()
        {
            var r = Run(ScenarioId.Normal, 20);
            var t = M(r, Kinds.Temperature);
            Assert.AreEqual(MeasurementStatus.Unavailable, t.Status);
            Assert.IsNull(t.Value);
            Assert.AreEqual(DataSource.Unavailable, t.Source);
            StringAssert.Contains("No temperature sensor confirmed", t.StatusNote);
        }

        [Test]
        public void Abnormal_RaisesWarningThenLimit_WithTimestampAndSource()
        {
            var r = new DemoRunner(ScenarioId.Abnormal);
            AlertLevel max = AlertLevel.None; bool warnBeforeLimit = false;
            for (int t = 0; t < 60; t++)
            {
                r.Advance(1);
                var hr = M(r, Kinds.HeartRate);
                if (hr.Alert == AlertLevel.Warning && max == AlertLevel.None) warnBeforeLimit = true;
                if (hr.Alert > max) max = hr.Alert;
                if (hr.Alert != AlertLevel.None) { Assert.IsTrue(hr.TimestampUtc.HasValue); Assert.AreEqual(DataSource.Simulated, hr.Source); }
            }
            Assert.IsTrue(warnBeforeLimit, "baseline warning should come before the limit alert");
            Assert.AreEqual(AlertLevel.Limit, max);
            Assert.IsTrue(r.Engine.Events.Any(e => e.Kind == EventKind.Alert && e.Level == AlertLevel.Limit));
            Assert.AreEqual(AlertLevel.None, M(r, Kinds.HeartRate).Alert, "settles by the end");
        }

        [Test]
        public void Disconnection_StaleValuesNeverLive()
        {
            var r = Run(ScenarioId.Disconnection, 20);
            var f = r.Engine.Last;
            Assert.AreEqual(LinkState.Disconnected, f.Devices.First(d => d.Label.StartsWith("Ring channel 4")).Link);
            Assert.AreEqual(3, f.UsableRingChannels);
            Assert.AreEqual(MeasurementStatus.Live, f.Measurements[Kinds.HeartRate].Status, "3 channels remain usable");
            r.Advance(15);   // t = 35: wrist unit disconnected at 30
            f = r.Engine.Last;
            Assert.AreEqual(LinkState.Disconnected, f.WristUnit.Link);
            var hr = f.Measurements[Kinds.HeartRate];
            Assert.AreEqual(MeasurementStatus.Stale, hr.Status);
            Assert.IsNull(hr.Value, "a stale value must not be the current value");
            Assert.IsTrue(hr.LastValue.HasValue);
            Assert.LessOrEqual(hr.TimestampUtc.Value, f.WristUnit.LastTransmissionUtc.Value);
            Assert.IsEmpty(f.ActiveAlerts, "no alert on a stale value");
            Assert.IsTrue(f.Devices.Where(d => d.Kind == DeviceKind.RingChannel).All(d => !d.Usable));
        }

        [Test]
        public void MissingData_UnavailableWithoutSubstitution()
        {
            var r = Run(ScenarioId.MissingData, 15);
            var sp = M(r, Kinds.SpO2);
            Assert.AreEqual(MeasurementStatus.Unavailable, sp.Status);
            Assert.IsNull(sp.Value);
            Assert.AreEqual(MeasurementStatus.Live, M(r, Kinds.HeartRate).Status);
            r.Advance(15);   // t = 30
            Assert.AreEqual(MeasurementStatus.Unavailable, M(r, Kinds.HeartRate).Status);
            Assert.IsNull(M(r, Kinds.HeartRate).Value);
            Assert.Less(r.Engine.Last.UsableRingChannels, 2);
            var gap = r.Engine.Trend(Kinds.SpO2).Where(p => p.TimeUtc > DemoRunner.DemoStartUtc.AddSeconds(13)).ToList();
            Assert.IsTrue(gap.All(p => p.Value == null), "the trend shows a gap, not interpolated values");
            r.Advance(20);   // t = 50
            Assert.AreEqual(MeasurementStatus.Live, M(r, Kinds.SpO2).Status);
        }

        [Test]
        public void Reconnection_NewValues_And_EventPreserved()
        {
            var r = Run(ScenarioId.Reconnection, 15);
            Assert.AreEqual(MeasurementStatus.Stale, M(r, Kinds.HeartRate).Status);
            r.Advance(12);   // t = 27 reconnecting
            Assert.AreEqual(LinkState.Reconnecting, r.Engine.Last.WristUnit.Link);
            Assert.IsNull(M(r, Kinds.HeartRate).Value);
            r.Advance(8);    // t = 35
            var hr = M(r, Kinds.HeartRate);
            Assert.AreEqual(MeasurementStatus.Live, hr.Status);
            Assert.AreEqual(DemoRunner.DemoStartUtc.AddSeconds(35), hr.TimestampUtc);
            Assert.IsTrue(r.Engine.Events.Any(e => e.Kind == EventKind.DeviceLink && e.Text.Contains("DISCONNECTED")));
            Assert.IsTrue(r.Engine.Events.Any(e => e.Kind == EventKind.DeviceLink && e.Text.Contains("data flow restored")));
            var trend = r.Engine.Trend(Kinds.HeartRate);
            Assert.IsTrue(trend.Any(p => p.Value == null) && trend.Last().Value.HasValue);
        }

        [Test]
        public void PersonalThresholds_NeverWiderThanReferenceLimits()
        {
            var p = PatientProfile.Demo(DemoRunner.DemoStartUtc);
            p.Baselines[Kinds.HeartRate] = new Baseline { Mean = 110, Sd = 10, Observations = 10 };   // would give 80..140
            var t = ThresholdEvaluator.For(p, Kinds.HeartRate);
            Assert.LessOrEqual(t.PersonalHigh.Value, t.ReferenceHigh.Value);
            Assert.AreEqual(AlertLevel.Limit, ThresholdEvaluator.Evaluate(t, Kinds.HeartRate, 125).level, "reference limit still fires");
            var demo = ThresholdEvaluator.For(PatientProfile.Demo(DemoRunner.DemoStartUtc), Kinds.HeartRate);
            Assert.Greater(demo.PersonalHigh.Value, demo.PersonalLow.Value);
            Assert.AreEqual(AlertLevel.Warning, ThresholdEvaluator.Evaluate(demo, Kinds.HeartRate, demo.PersonalHigh.Value + 1).level);
            Assert.AreEqual(AlertLevel.None, ThresholdEvaluator.Evaluate(demo, Kinds.HeartRate, 72).level);
        }

        [Test]
        public void Rings_AreChannels_NoParameterPerFinger()
        {
            var r = Run(ScenarioId.Normal, 5);
            var rings = r.Engine.Last.Devices.Where(d => d.Kind == DeviceKind.RingChannel).ToList();
            Assert.AreEqual(4, rings.Count);
            CollectionAssert.AreEquivalent(new[] { "index", "middle", "ring", "little" }, rings.Select(d => d.Label.Split('(')[1].TrimEnd(')')).ToArray());
            Assert.IsTrue(r.Engine.Last.Measurements.Values.All(m => m.DeviceId == "TWU-DEMO-01"), "readings belong to the wrist unit, not a finger");
        }

        [Test]
        public void EventLog_IsAppendOnly_AcrossGuidedDemo()
        {
            var r = new DemoRunner(ScenarioId.Guided);
            int prev = 0;
            for (int t = 0; t < 300; t += 7) { r.Advance(7); Assert.GreaterOrEqual(r.Engine.Events.Count, prev); prev = r.Engine.Events.Count; }
            Assert.IsTrue(r.Finished);
        }
    }
}
