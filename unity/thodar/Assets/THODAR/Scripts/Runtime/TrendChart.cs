using System;
using System.Collections.Generic;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>
    /// Trend of one measurement over a time window. Gaps (stale / unavailable / disconnected) are drawn as shaded bands,
    /// never bridged by a line. The patient's baseline band and the reference limits are drawn behind the line.
    /// </summary>
    public sealed class TrendChart : VisualElement
    {
        public string Kind;
        public double WindowSeconds = 120;
        public double YMin, YMax;
        public Color LineColor = UiKit.Accent;
        private IReadOnlyList<TrendPoint> _points = Array.Empty<TrendPoint>();
        private Thresholds _thr;
        private DateTime _now;
        private readonly List<Label> _axis = new List<Label>();

        public TrendChart(string kind, double yMin, double yMax)
        {
            Kind = kind; YMin = yMin; YMax = yMax;
            style.flexGrow = 1;
            style.minHeight = 60;
            generateVisualContent += Draw;
            for (int i = 0; i < 3; i++)
            {
                var l = UiKit.L("", 10, UiKit.Muted);
                l.style.position = Position.Absolute; l.style.right = 2;
                Add(l); _axis.Add(l);
            }
            RegisterCallback<GeometryChangedEvent>(_ => PlaceAxis());
        }

        public void Bind(IReadOnlyList<TrendPoint> points, Thresholds thr, DateTime nowUtc)
        {
            _points = points; _thr = thr; _now = nowUtc;
            MarkDirtyRepaint();
        }

        private void PlaceAxis()
        {
            float h = contentRect.height;
            double[] v = { YMax, (YMax + YMin) / 2, YMin };
            for (int i = 0; i < 3; i++)
            {
                _axis[i].text = ThresholdEvaluator.Fmt(Kind, v[i]);
                _axis[i].style.top = Mathf.Clamp(Y(v[i], h) - 7, 0, Mathf.Max(0, h - 14));
            }
        }

        private float X(DateTime t, float w) => (float)(w * (1.0 - (_now - t).TotalSeconds / WindowSeconds));
        private float Y(double v, float h) => (float)(h * (1.0 - (v - YMin) / (YMax - YMin)));

        private void Draw(MeshGenerationContext mgc)
        {
            var r = contentRect;
            float w = r.width - 30, h = r.height;
            if (w <= 10 || h <= 10) return;
            var p = mgc.painter2D;

            // reference limits (outside = tinted) and personal band
            if (_thr != null)
            {
                if (_thr.ReferenceHigh.HasValue && _thr.ReferenceHigh < YMax) Rect(p, 0, 0, w, Y(_thr.ReferenceHigh.Value, h), new Color(UiKit.Limit.r, UiKit.Limit.g, UiKit.Limit.b, 0.10f));
                if (_thr.ReferenceLow.HasValue && _thr.ReferenceLow > YMin) Rect(p, 0, Y(_thr.ReferenceLow.Value, h), w, h, new Color(UiKit.Limit.r, UiKit.Limit.g, UiKit.Limit.b, 0.10f));
                if (_thr.PersonalLow.HasValue && _thr.PersonalHigh.HasValue)
                    Rect(p, 0, Y(Math.Min(_thr.PersonalHigh.Value, YMax), h), w, Y(Math.Max(_thr.PersonalLow.Value, YMin), h), new Color(UiKit.Accent.r, UiKit.Accent.g, UiKit.Accent.b, 0.08f));
            }
            // grid
            p.strokeColor = UiKit.Line; p.lineWidth = 1;
            for (int i = 0; i <= 4; i++) { float y = h * i / 4f; p.BeginPath(); p.MoveTo(new Vector2(0, y)); p.LineTo(new Vector2(w, y)); p.Stroke(); }

            // gaps first, then the line in segments
            var gap = new Color(UiKit.Stale.r, UiKit.Stale.g, UiKit.Stale.b, 0.22f);
            bool inSeg = false;
            var seg = new List<Vector2>();
            for (int i = 0; i < _points.Count; i++)
            {
                var pt = _points[i];
                if ((_now - pt.TimeUtc).TotalSeconds > WindowSeconds + 1) continue;
                float x = Mathf.Clamp(X(pt.TimeUtc, w), 0, w);
                if (!pt.Value.HasValue)
                {
                    float x1 = i + 1 < _points.Count ? Mathf.Clamp(X(_points[i + 1].TimeUtc, w), 0, w) : x + 2;
                    Rect(p, x, 0, Mathf.Max(x1, x + 1), h, gap);
                    if (inSeg) { Line(p, seg); seg.Clear(); inSeg = false; }
                    continue;
                }
                double v = Math.Max(YMin, Math.Min(YMax, pt.Value.Value));
                seg.Add(new Vector2(x, Y(v, h)));
                inSeg = true;
            }
            if (inSeg) Line(p, seg);
            // last point marker
            for (int i = _points.Count - 1; i >= 0; i--)
            {
                if (!_points[i].Value.HasValue) break;
                var c = new Vector2(Mathf.Clamp(X(_points[i].TimeUtc, w), 0, w), Y(Math.Max(YMin, Math.Min(YMax, _points[i].Value.Value)), h));
                p.fillColor = LineColor; p.BeginPath(); p.Arc(c, 3.5f, 0, 360); p.Fill();
                break;
            }
            PlaceAxis();
        }

        private void Line(Painter2D p, List<Vector2> pts)
        {
            if (pts.Count == 0) return;
            p.strokeColor = LineColor; p.lineWidth = 2.2f; p.lineJoin = LineJoin.Round;
            p.BeginPath(); p.MoveTo(pts[0]);
            if (pts.Count == 1) p.LineTo(pts[0] + new Vector2(1, 0));
            for (int i = 1; i < pts.Count; i++) p.LineTo(pts[i]);
            p.Stroke();
        }

        private static void Rect(Painter2D p, float x0, float y0, float x1, float y1, Color c)
        {
            if (y1 < y0) { var t = y0; y0 = y1; y1 = t; }
            p.fillColor = c; p.BeginPath();
            p.MoveTo(new Vector2(x0, y0)); p.LineTo(new Vector2(x1, y0)); p.LineTo(new Vector2(x1, y1)); p.LineTo(new Vector2(x0, y1)); p.ClosePath();
            p.Fill();
        }
    }
}
