using System;
using Thodar.Core;
using UnityEngine;
using UnityEngine.UIElements;

namespace Thodar.Unity
{
    /// <summary>Colours and small builders for the THODAR UI (one consistent style for overlay, monitor and wrist unit).</summary>
    public static class UiKit
    {
        public static readonly Color Bg = Hex("0B1220");
        public static readonly Color Panel = Hex("111B2E");
        public static readonly Color PanelHi = Hex("16233B");
        public static readonly Color Line = Hex("24324D");
        public static readonly Color Text = Hex("E6EDF7");
        public static readonly Color Muted = Hex("8A98B0");
        public static readonly Color Accent = Hex("2EC4B6");     // THODAR teal
        public static readonly Color Ok = Hex("34C77B");
        public static readonly Color Warn = Hex("F2A93B");
        public static readonly Color Limit = Hex("EF4E5A");
        public static readonly Color Stale = Hex("7C8799");
        public static readonly Color Unavail = Hex("566179");
        public static readonly Color Sim = Hex("9B7BFF");        // SIMULATED badge
        public static readonly Color Rec = Hex("4EA8F7");        // RECORDED badge
        public static readonly Color Meas = Hex("34C77B");       // MEASURED badge (never used by the synthetic source)

        public static Color Hex(string h) { ColorUtility.TryParseHtmlString("#" + h, out var c); return c; }

        public static Color Of(DataSource s) => s == DataSource.Simulated ? Sim : s == DataSource.Recorded ? Rec : s == DataSource.Measured ? Meas : Unavail;
        public static Color Of(MeasurementStatus s) => s == MeasurementStatus.Live ? Ok : s == MeasurementStatus.LowQuality ? Warn : s == MeasurementStatus.Stale ? Stale : Unavail;
        public static Color Of(LinkState s) => s == LinkState.Connected ? Ok : s == LinkState.Reconnecting ? Warn : s == LinkState.Disconnected ? Limit : Unavail;
        public static Color Of(AlertLevel a) => a == AlertLevel.Limit ? Limit : a == AlertLevel.Warning ? Warn : a == AlertLevel.Advisory ? Hex("C9B458") : Muted;

        public static VisualElement Box(Color bg, float radius = 10, float pad = 12)
        {
            var e = new VisualElement();
            e.style.backgroundColor = bg;
            Radius(e, radius);
            e.style.paddingLeft = e.style.paddingRight = pad;
            e.style.paddingTop = e.style.paddingBottom = pad * 0.8f;
            return e;
        }

        public static void Radius(VisualElement e, float r)
        {
            e.style.borderTopLeftRadius = e.style.borderTopRightRadius = e.style.borderBottomLeftRadius = e.style.borderBottomRightRadius = r;
        }

        public static void Border(VisualElement e, Color c, float w = 1)
        {
            e.style.borderLeftColor = e.style.borderRightColor = e.style.borderTopColor = e.style.borderBottomColor = c;
            e.style.borderLeftWidth = e.style.borderRightWidth = e.style.borderTopWidth = e.style.borderBottomWidth = w;
        }

        public static Label L(string text, float size, Color color, bool bold = false)
        {
            var l = new Label(text);
            l.style.fontSize = size;
            l.style.color = color;
            l.style.unityFontStyleAndWeight = bold ? FontStyle.Bold : FontStyle.Normal;
            l.style.marginLeft = l.style.marginRight = l.style.marginTop = l.style.marginBottom = 0;
            l.style.paddingLeft = l.style.paddingRight = l.style.paddingTop = l.style.paddingBottom = 0;
            l.style.whiteSpace = WhiteSpace.Normal;
            return l;
        }

        public static VisualElement Row(float gap = 8)
        {
            var r = new VisualElement();
            r.style.flexDirection = FlexDirection.Row;
            r.style.alignItems = Align.Center;
            r.userData = gap;
            return r;
        }

        public static VisualElement Col()
        {
            var c = new VisualElement();
            c.style.flexDirection = FlexDirection.Column;
            return c;
        }

        public static VisualElement Gap(float px)
        {
            var g = new VisualElement();
            g.style.width = px; g.style.height = px; g.style.flexShrink = 0;
            return g;
        }

        public static VisualElement Grow()
        {
            var g = new VisualElement();
            g.style.flexGrow = 1;
            return g;
        }

        /// <summary>Pill badge, e.g. SIMULATED / LIVE / CONNECTED.</summary>
        public sealed class Badge
        {
            public readonly VisualElement Root;
            private readonly Label _l;
            private readonly float _size;
            public Badge(float size = 11)
            {
                _size = size;
                Root = new VisualElement();
                Root.style.flexDirection = FlexDirection.Row;
                Root.style.alignItems = Align.Center;
                Root.style.paddingLeft = Root.style.paddingRight = size * 0.6f;
                Root.style.paddingTop = Root.style.paddingBottom = size * 0.15f;
                Radius(Root, size);
                _l = L("", size, Color.white, true);
                Root.Add(_l);
            }
            public void Set(string text, Color c, bool filled = false)
            {
                _l.text = text;
                _l.style.color = filled ? Bg : c;
                Root.style.backgroundColor = filled ? c : new Color(c.r, c.g, c.b, 0.14f);
                Border(Root, new Color(c.r, c.g, c.b, filled ? 1f : 0.65f), 1);
            }
        }

        /// <summary>Small round status dot.</summary>
        public static VisualElement Dot(float size = 10)
        {
            var d = new VisualElement();
            d.style.width = d.style.height = size;
            d.style.flexShrink = 0;
            Radius(d, size / 2);
            return d;
        }

        public static Button Btn(string text, Action onClick, float size = 13)
        {
            var b = new Button(onClick) { text = text };
            b.style.fontSize = size;
            b.style.color = Text;
            b.style.backgroundColor = PanelHi;
            Border(b, Line, 1);
            Radius(b, 7);
            b.style.paddingLeft = b.style.paddingRight = 10;
            b.style.paddingTop = b.style.paddingBottom = 5;
            b.style.marginLeft = b.style.marginRight = 3;
            b.style.marginTop = b.style.marginBottom = 0;
            return b;
        }

        public static void SetActive(Button b, bool on, Color accent)
        {
            b.style.backgroundColor = on ? new Color(accent.r, accent.g, accent.b, 0.28f) : PanelHi;
            Border(b, on ? accent : Line, 1);
        }

        public static string Ago(DateTime now, DateTime? t)
        {
            if (!t.HasValue) return "never";
            var s = (now - t.Value).TotalSeconds;
            return s < 1.5 ? "just now" : s < 120 ? Math.Round(s) + " s ago" : Math.Round(s / 60) + " min ago";
        }
    }
}
