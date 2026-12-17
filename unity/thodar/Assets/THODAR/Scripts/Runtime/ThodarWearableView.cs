using System.Collections.Generic;
using System.Linq;
using Thodar.Core;
using UnityEngine;

namespace Thodar.Unity
{
    /// <summary>
    /// Visual state of the four-ring wearable: one status LED per ring sensor pod, a status LED on the wrist unit, and
    /// an optional "internals" (x-ray) view of the wrist unit's placeholder electronics. Visual only.
    /// </summary>
    public sealed class ThodarWearableView : MonoBehaviour
    {
        public Renderer[] ringLeds = new Renderer[4];
        public Renderer unitLed;
        public Renderer[] enclosure = new Renderer[0];
        public Material enclosureMaterial;
        public Material enclosureXrayMaterial;
        public GameObject internals;
        public Transform[] ringCentres = new Transform[4];
        public Transform unitCentre;

        private MaterialPropertyBlock _mpb;
        private bool _xray;
        public bool Xray => _xray;

        private void Awake() { _mpb = new MaterialPropertyBlock(); SetXray(false); }

        // ---- wired (as modelled) vs wireless concept: the product brief describes wireless ring links; the model keeps
        //      the four wires by default. The concept view hides the wires and draws signal arcs. Visual only.
        private List<GameObject> _wires;
        private LineRenderer[] _arcs;
        public bool Wireless { get; private set; }

        public void SetWireless(bool on)
        {
            if (_wires == null) _wires = transform.Cast<Transform>().Where(t => t.name.StartsWith("Wire_")).Select(t => t.gameObject).ToList();
            foreach (var w in _wires) w.SetActive(!on);
            if (on && _arcs == null) BuildArcs();
            if (_arcs != null) foreach (var a in _arcs) if (a != null) a.enabled = on;
            Wireless = on;
        }

        private void BuildArcs()
        {
            if (unitCentre == null) return;
            var sh = Shader.Find("Sprites/Default");
            var mat = new Material(sh != null ? sh : Shader.Find("Universal Render Pipeline/Unlit")) { name = "THD_SignalArc" };
            _arcs = new LineRenderer[ringCentres.Length];
            for (int i = 0; i < ringCentres.Length; i++)
            {
                if (ringCentres[i] == null) continue;
                var go = new GameObject("SignalArc_" + (i + 1));
                go.transform.SetParent(transform, false);
                var lr = go.AddComponent<LineRenderer>();
                lr.useWorldSpace = true; lr.sharedMaterial = mat; lr.widthMultiplier = 0.0014f;
                lr.numCapVertices = 2; lr.positionCount = 24;
                lr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off; lr.receiveShadows = false;
                _arcs[i] = lr;
            }
            UpdateArcs();
        }

        private void LateUpdate() { if (Wireless) UpdateArcs(); }

        private void UpdateArcs()
        {
            if (_arcs == null || unitCentre == null) return;
            float t = Time.unscaledTime;
            for (int i = 0; i < _arcs.Length; i++)
            {
                var lr = _arcs[i]; if (lr == null || ringCentres[i] == null) continue;
                Vector3 a = ringCentres[i].position, b = unitCentre.position;
                Vector3 mid = (a + b) * 0.5f + Vector3.up * (0.025f + 0.004f * i);
                for (int k = 0; k < lr.positionCount; k++)
                {
                    float u = k / (lr.positionCount - 1f);
                    lr.SetPosition(k, (1 - u) * (1 - u) * a + 2 * (1 - u) * u * mid + u * u * b);
                }
                float pulse = 0.45f + 0.45f * Mathf.Sin(t * 4f - i * 0.8f);
                var c = new Color(UiKit.Accent.r, UiKit.Accent.g, UiKit.Accent.b, pulse);
                lr.startColor = c; lr.endColor = new Color(c.r, c.g, c.b, pulse * 0.6f);
            }
        }

        public void SetXray(bool on)
        {
            _xray = on;
            foreach (var r in enclosure) if (r != null) r.sharedMaterial = on && enclosureXrayMaterial != null ? enclosureXrayMaterial : enclosureMaterial;
            if (internals != null) internals.SetActive(true);   // always present; visible through the shell only in x-ray
        }

        public void Bind(MonitorFrame f)
        {
            if (_mpb == null) _mpb = new MaterialPropertyBlock();
            var rings = f.Devices.Where(d => d.Kind == DeviceKind.RingChannel).ToList();
            for (int i = 0; i < ringLeds.Length && i < rings.Count; i++)
            {
                var d = rings[i];
                Color c = d.Usable ? UiKit.Ok : d.Link == LinkState.Connected ? UiKit.Warn : new Color(0.18f, 0.19f, 0.21f);
                SetLed(ringLeds[i], c, d.Link == LinkState.Connected ? 2.2f : 0f);
            }
            var w = f.WristUnit;
            if (w != null)
            {
                bool alert = f.ActiveAlerts.Count > 0;
                Color c = w.Link == LinkState.Connected ? (alert ? UiKit.Of(f.ActiveAlerts.Max(m => m.Alert)) : UiKit.Ok) : w.Link == LinkState.Reconnecting ? UiKit.Warn : UiKit.Limit;
                float blink = w.Link == LinkState.Connected && !alert ? 1f : (Mathf.Repeat(Time.unscaledTime, 1f) < 0.5f ? 1f : 0.25f);
                SetLed(unitLed, c, 2.4f * blink);
            }
        }

        private void SetLed(Renderer r, Color c, float intensity)
        {
            if (r == null) return;
            r.GetPropertyBlock(_mpb);
            _mpb.SetColor("_BaseColor", intensity > 0 ? c : c * 0.5f);
            _mpb.SetColor("_EmissionColor", c * intensity);
            r.SetPropertyBlock(_mpb);
        }
    }
}
