using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Thodar.EditorTools
{
    /// <summary>
    /// Screenshots of the running scene (overlay UI included) for the documentation. Enters Play mode with a capture
    /// request; ThodarApp walks through its shot list and stops Play mode. With -executeMethod ... CaptureAndQuit the
    /// Editor exits afterwards. Output: &lt;workspace&gt;/screenshots/editor/.
    /// </summary>
    [InitializeOnLoad]
    public static class ThodarCapture
    {
        private const string QuitKey = "thodar.capture.quit";
        static ThodarCapture()
        {
            EditorApplication.playModeStateChanged += s =>
            {
                if (s == PlayModeStateChange.EnteredEditMode && SessionState.GetBool(QuitKey, false))
                { SessionState.SetBool(QuitKey, false); EditorApplication.Exit(0); }
            };
        }

        public static string OutDir => Path.Combine(ThodarSceneBuilder.WorkspaceDir, "screenshots", "editor");

        [MenuItem("THODAR/3. Capture screenshots (Play mode)", priority = 3)]
        public static void CaptureMenu() => Start(false);

        public static void CaptureAndQuit() => Start(true);

        private static void Start(bool quit)
        {
            EditorSceneManager.OpenScene(ThodarSceneBuilder.ScenePath);
            Directory.CreateDirectory(OutDir);
            var temp = Path.Combine(Path.GetDirectoryName(Application.dataPath) ?? ".", "Temp");
            Directory.CreateDirectory(temp);
            File.WriteAllText(Path.Combine(temp, "thodar_capture.txt"), OutDir);
            SetGameViewSize(1920, 1080);
            SessionState.SetBool(QuitKey, quit);
            EditorApplication.EnterPlaymode();
        }

        /// <summary>Best effort: fixed 1920x1080 Game view so screenshots have a known size (reflection on GameView).</summary>
        private static void SetGameViewSize(int w, int h)
        {
            try
            {
                var asm = typeof(EditorWindow).Assembly;
                var gvType = asm.GetType("UnityEditor.GameView");
                var sizesType = asm.GetType("UnityEditor.GameViewSizes");
                var single = asm.GetType("UnityEditor.ScriptableSingleton`1").MakeGenericType(sizesType);
                var inst = single.GetProperty("instance").GetValue(null);
                var group = sizesType.GetMethod("GetGroup").Invoke(inst, new object[] { (int)sizesType.GetProperty("currentGroupType").GetValue(inst) });
                var gvSizeType = asm.GetType("UnityEditor.GameViewSize");
                var sizeTypeEnum = asm.GetType("UnityEditor.GameViewSizeType");
                var ctor = gvSizeType.GetConstructor(new[] { sizeTypeEnum, typeof(int), typeof(int), typeof(string) });
                var size = ctor.Invoke(new object[] { System.Enum.Parse(sizeTypeEnum, "FixedResolution"), w, h, "THODAR 1080p" });
                group.GetType().GetMethod("AddCustomSize").Invoke(group, new[] { size });
                int idx = (int)group.GetType().GetMethod("GetTotalCount").Invoke(group, null) - 1;
                var gv = EditorWindow.GetWindow(gvType);
                gvType.GetMethod("SizeSelectionCallback", System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)
                      ?.Invoke(gv, new object[] { idx, null });
            }
            catch (System.Exception ex) { Debug.LogWarning("[THODAR] could not set the Game view size: " + ex.Message); }
        }
    }
}
