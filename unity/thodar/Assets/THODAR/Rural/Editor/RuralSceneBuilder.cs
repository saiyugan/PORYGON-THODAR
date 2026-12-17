using System;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;
using UnityEngine.UIElements;

namespace Thodar.Rural.EditorTools
{
    /// <summary>
    /// Builds Assets/Scenes/THODAR_Rural.unity (the rural maternal-care demonstration) and, optionally,
    /// a Windows player in E:\THODAR\builds\THODAR_Rural. The existing THODAR_Ward / NERAM scenes and
    /// EditorBuildSettings are not changed (the player build lists its scene explicitly).
    ///
    /// Batch:
    ///   Unity.exe -batchmode -quit -projectPath E:\THODAR\unity_editor
    ///     -executeMethod Thodar.Rural.EditorTools.RuralSceneBuilder.BuildSceneAndPlayerBatch -logFile E:\THODAR\logs\rural_build.log
    /// </summary>
    public static class RuralSceneBuilder
    {
        public const string ScenePath = "Assets/Scenes/THODAR_Rural.unity";
        public const string MatDir = "Assets/THODAR/Rural/Materials";
        public const string PanelSettingsPath = "Assets/Resources/NERAM/NeramPanelSettings.asset";
        public static string Workspace => Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));
        public static string BuildDir => Path.Combine(Workspace, "builds", "THODAR_Rural");
        public static string LogsDir { get { var d = Path.Combine(Workspace, "logs"); Directory.CreateDirectory(d); return d; } }

        private static readonly (string name, string hex, float smooth)[] Palette =
        {
            ("Grass", "7FA35B", 0.05f), ("Soil", "B08A5E", 0.05f), ("Road", "C9B79A", 0.1f), ("Wall", "EADBC0", 0.1f),
            ("Roof", "B5533C", 0.2f), ("Wood", "7A5235", 0.1f), ("Leaf", "4E8A3E", 0.1f), ("Leaf2", "6BA24A", 0.1f),
            ("Clinic", "F4F6F7", 0.3f), ("ClinicTrim", "0F5F59", 0.3f), ("Skin", "8D5A3B", 0.3f), ("Saree", "C2185B", 0.25f),
            ("AshaCloth", "D4A017", 0.25f), ("NurseCloth", "E8F1F8", 0.3f), ("Hair", "1E1A18", 0.3f), ("Water", "5B9BC4", 0.7f),
            ("Crop", "9DBF4E", 0.05f), ("Dark", "2E3A40", 0.4f), ("Sign", "0F5F59", 0.2f), ("ElderCloth", "8E9AA6", 0.2f),
        };

        [MenuItem("THODAR/4. Build rural maternal-care scene", priority = 4)]
        public static void BuildSceneMenu()
        {
            if (!EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            var report = BuildScene();
            EditorUtility.DisplayDialog("THODAR", "Rural scene built:\n" + ScenePath + "\n\n" + report, "OK");
        }

        [MenuItem("THODAR/5. Build rural scene + Windows player (E:)", priority = 5)]
        public static void BuildPlayerMenu()
        {
            var r = BuildScene() + "\n" + BuildPlayer();
            EditorUtility.DisplayDialog("THODAR", r, "OK");
        }

        public static void BuildSceneAndPlayerBatch()
        {
            var sb = new StringBuilder("THODAR rural build " + DateTime.Now.ToString("u") + " · Unity " + Application.unityVersion + "\n");
            int code = 0;
            try
            {
                sb.AppendLine(BuildScene());
                var p = BuildPlayer();
                sb.AppendLine(p);
                if (!p.StartsWith("PLAYER OK")) code = 1;
            }
            catch (Exception ex) { sb.AppendLine("EXCEPTION " + ex); code = 2; }
            File.WriteAllText(Path.Combine(LogsDir, "rural_build_report.txt"), sb.ToString());
            Debug.Log(sb.ToString());
            EditorApplication.Exit(code);
        }

        public static string BuildScene()
        {
            var sb = new StringBuilder();
            Directory.CreateDirectory(Path.Combine(Workspace, "unity_editor", MatDir));
            var shader = Shader.Find("Universal Render Pipeline/Lit");
            if (shader == null) throw new Exception("URP Lit shader not found");
            var mats = new Material[Palette.Length];
            for (int i = 0; i < Palette.Length; i++)
            {
                var path = MatDir + "/RUR_" + Palette[i].name + ".mat";
                var m = AssetDatabase.LoadAssetAtPath<Material>(path);
                if (m == null) { m = new Material(shader); AssetDatabase.CreateAsset(m, path); }
                ColorUtility.TryParseHtmlString("#" + Palette[i].hex, out var c);
                m.SetColor("_BaseColor", c);
                m.SetFloat("_Smoothness", Palette[i].smooth);
                EditorUtility.SetDirty(m);
                mats[i] = m;
            }
            AssetDatabase.SaveAssets();
            sb.AppendLine("Materials: " + mats.Length + " in " + MatDir);

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var camGo = new GameObject("Main Camera") { tag = "MainCamera" };
            var cam = camGo.AddComponent<Camera>();
            cam.fieldOfView = 50;
            camGo.AddComponent<AudioListener>();
            camGo.transform.position = new Vector3(-55, 42, -70);
            var sun = new GameObject("Sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.25f;
            sun.color = new Color(1f, 0.95f, 0.86f);
            sun.shadows = LightShadows.Soft;
            sun.transform.rotation = Quaternion.Euler(48, -35, 0);
            var demoGo = new GameObject("THODAR Rural Demo");
            var doc = demoGo.AddComponent<UIDocument>();
            var ps = AssetDatabase.LoadAssetAtPath<PanelSettings>(PanelSettingsPath);
            if (ps == null) throw new Exception("PanelSettings missing: " + PanelSettingsPath);
            doc.panelSettings = ps;
            var demo = demoGo.AddComponent<RuralDemo>();
            demo.palette = mats;
            if (!EditorSceneManager.SaveScene(scene, ScenePath)) throw new Exception("Could not save " + ScenePath);
            AssetDatabase.Refresh();
            sb.AppendLine("Scene saved: " + ScenePath);
            // Live data uses http://127.0.0.1 (local THODAR backend); allow plain http (localhost only in practice).
            if (PlayerSettings.insecureHttpOption != InsecureHttpOption.AlwaysAllowed)
            {
                PlayerSettings.insecureHttpOption = InsecureHttpOption.AlwaysAllowed;
                sb.AppendLine("PlayerSettings.insecureHttpOption set to AlwaysAllowed (needed for http://127.0.0.1:8772)");
            }
            return sb.ToString();
        }

        public static string BuildPlayer()
        {
            Directory.CreateDirectory(BuildDir);
            var opts = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = Path.Combine(BuildDir, "THODAR_Rural.exe"),
                target = BuildTarget.StandaloneWindows64,
                options = BuildOptions.None,
            };
            var rep = BuildPipeline.BuildPlayer(opts);
            var s = rep.summary;
            return (s.result == BuildResult.Succeeded ? "PLAYER OK " : "PLAYER " + s.result + " ") + opts.locationPathName +
                   " · " + (s.totalSize / (1024 * 1024)) + " MB · errors " + s.totalErrors + " · " + s.totalTime;
        }
    }
}
