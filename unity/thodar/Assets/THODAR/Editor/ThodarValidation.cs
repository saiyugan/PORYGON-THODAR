using System;
using System.IO;
using System.Linq;
using System.Text;
using Neram.Unity;
using Thodar.Core;
using Thodar.Unity;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Thodar.EditorTools
{
    /// <summary>Checks the THODAR scene against the brief. PASS lines only for things actually checked here.</summary>
    public static class ThodarValidation
    {
        [MenuItem("THODAR/2. Validate THODAR scene", priority = 2)]
        public static void Menu()
        {
            var sb = new StringBuilder();
            bool ok = Run(sb);
            Debug.Log(sb.ToString());
            EditorUtility.DisplayDialog("THODAR validation", ok ? "PASSED" : "FAILED (see Console)", "OK");
        }

        public static bool Run(StringBuilder sb)
        {
            int pass = 0, fail = 0, warn = 0;
            void Check(bool c, string what) { if (c) { pass++; sb.AppendLine("PASS " + what); } else { fail++; sb.AppendLine("FAIL " + what); } }
            void Warn(bool c, string what) { if (!c) { warn++; sb.AppendLine("WARN " + what); } }
            sb.AppendLine("\n== Validation");
            var scene = EditorSceneManager.GetActiveScene();
            if (scene.path != ThodarSceneBuilder.ScenePath)
            {
                if (!File.Exists(Path.Combine(ThodarSceneBuilder.WorkspaceDir, "unity_editor", ThodarSceneBuilder.ScenePath))) { Check(false, "THODAR scene exists"); return false; }
                scene = EditorSceneManager.OpenScene(ThodarSceneBuilder.ScenePath);
            }
            Check(EditorBuildSettings.scenes.Length > 0 && EditorBuildSettings.scenes[0].path == ThodarSceneBuilder.ScenePath && EditorBuildSettings.scenes[0].enabled, "THODAR_Ward is the first enabled scene in Build Settings");
            Check(!EditorBuildSettings.scenes.Any(s => s.enabled && s.path.Contains("NERAM")), "NERAM scene not included in builds");

            // thermal / surgical content must be inactive
            var active = UnityEngine.Object.FindObjectsByType<Transform>(FindObjectsInactive.Exclude, FindObjectsSortMode.None);
            var bad = active.Where(t => ThodarSceneBuilder.DisableExact.Contains(t.name) || ThodarSceneBuilder.DisablePrefix.Any(p => t.name.StartsWith(p, StringComparison.Ordinal))
                                        || t.name.Contains("Heater") || t.name.StartsWith("CH1_") || t.name.StartsWith("CH2_") || t.name.StartsWith("CH3_") || t.name.StartsWith("CH4_") || t.name.StartsWith("BC_")).Select(t => t.name).Distinct().ToList();
            Check(bad.Count == 0, "no active NERAM thermal/surgical object" + (bad.Count > 0 ? ": " + string.Join(", ", bad.Take(12)) : ""));
            var mbs = UnityEngine.Object.FindObjectsByType<MonoBehaviour>(FindObjectsInactive.Exclude, FindObjectsSortMode.None);
            var badc = mbs.Where(m => m.enabled && ThodarSceneBuilder.ThermalTypes.Contains(m.GetType().Name)).Select(m => m.GetType().Name).Distinct().ToList();
            Check(badc.Count == 0, "no enabled NERAM thermal/replay component" + (badc.Count > 0 ? ": " + string.Join(", ", badc) : ""));
            var heatLights = UnityEngine.Object.FindObjectsByType<Light>(FindObjectsInactive.Exclude, FindObjectsSortMode.None).Where(l => l.name.StartsWith("__")).ToList();
            Check(heatLights.Count == 0, "no heater glow lights active");

            // patient + bed
            Check(active.Any(t => t.name.StartsWith("Skin_hand_right")), "patient right hand skin present and active");
            Check(active.Any(t => t.name.StartsWith("Table_Pad")), "table pad (mattress top) present");
            Check(GameObject.Find("THODAR_Bed") != null && GameObject.Find("Headboard") != null && GameObject.Find("Mattress") != null, "ward bed built (mattress, headboard, frame)");

            // wearable
            var view = UnityEngine.Object.FindAnyObjectByType<ThodarWearableView>();
            Check(view != null, "four-ring wearable present");
            if (view != null)
            {
                var rings = view.transform.Find("Rings");
                var names = rings != null ? rings.Cast<Transform>().Select(t => t.name).ToList() : new System.Collections.Generic.List<string>();
                Check(names.Count == 4, "exactly four rings (" + string.Join(", ", names) + ")");
                Check(new[] { "index", "middle", "ring", "little" }.All(f => names.Any(n => n.EndsWith("_" + f, System.StringComparison.OrdinalIgnoreCase))), "rings on index, middle, ring and little fingers");
                Check(!names.Any(n => n.Contains("thumb")), "no ring on the thumb");
                Check(view.ringLeds.Length == 4 && view.ringLeds.All(r => r != null), "each ring has a sensor pod with a status LED");
                Check(Enumerable.Range(1, 4).All(i => view.transform.Cast<Transform>().Any(t => t.name.StartsWith("Wire_" + i + "_"))), "four wires, one per ring");
                var unit = view.transform.Find("Wrist_Processing_Unit");
                Check(unit != null && Enumerable.Range(1, 4).All(i => unit.Find("Port_" + i) != null), "wrist processing unit with four wire ports");
                Check(unit != null && unit.Find("Display") != null, "wrist unit has a display");
                Check(view.internals != null && view.internals.transform.childCount >= 4, "wrist unit internals placeholder (processor, wireless, front end, battery)");
                Check(view.transform.Find("Wrist_Strap") != null, "wrist strap present");
                // wire end points meet ring pods and unit ports
                bool ends = true;
                for (int i = 1; i <= 4; i++)
                {
                    var wire = view.transform.Cast<Transform>().FirstOrDefault(t => t.name.StartsWith("Wire_" + i + "_"));
                    var port = unit != null ? unit.Find("Port_" + i) : null;
                    if (wire == null || port == null) { ends = false; continue; }
                    var b = wire.GetComponent<MeshFilter>().sharedMesh.bounds;
                    var pw = wire.InverseTransformPoint(port.position);
                    if (!b.Contains(pw) && b.SqrDistance(pw) > 0.004f * 0.004f) ends = false;
                }
                Check(ends, "every wire reaches its wrist-unit port (within 4 mm)");
            }

            // app + data
            var app = UnityEngine.Object.FindAnyObjectByType<ThodarApp>();
            Check(app != null, "THODAR_App present");
            if (app != null)
            {
                Check(app.overlay != null && app.overlay.panelSettings != null, "overlay UIDocument with PanelSettings");
                Check(app.rig != null, "camera rig assigned");
                Check(app.monitorScreen != null, "bedside monitor screen assigned (THODAR dashboard target)");
                Check(app.wristScreen != null, "wrist unit display assigned");
                Check(app.presetBedside != null && app.presetHand != null && app.presetWrist != null && app.presetMonitor != null, "camera views: bedside, hand & rings, wrist unit, monitor");
            }
            Check(!UnityEngine.Object.FindObjectsByType<NeramApp>(FindObjectsInactive.Exclude, FindObjectsSortMode.None).Any(a => a.enabled), "NERAM thermal app not running");

            // data rules (same assertions as the EditMode tests, run here as a smoke check)
            var r = new DemoRunner(ScenarioId.Guided); r.RunToEnd();
            Check(r.Engine.Events.Count > 10, "guided demo produces an event timeline (" + r.Engine.Events.Count + " events)");
            Check(r.Engine.Events.All(e => e.Source != "MEASURED"), "no simulated event labelled MEASURED");
            var d3 = new DemoRunner(ScenarioId.Disconnection); d3.Advance(40);
            Check(d3.Engine.Last.Measurements[Kinds.HeartRate].Value == null && d3.Engine.Last.Measurements[Kinds.HeartRate].Status == MeasurementStatus.Stale, "disconnected wrist unit: heart rate STALE, no live value");

            sb.AppendLine($"\n{pass} PASS, {warn} WARN, {fail} FAIL");
            return fail == 0;
        }
    }
}
