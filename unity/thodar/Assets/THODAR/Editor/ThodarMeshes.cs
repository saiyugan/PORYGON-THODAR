using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace Thodar.EditorTools
{
    /// <summary>Procedural meshes for the THODAR placeholders (rings, wires, strap, enclosure, bed parts). Metres.</summary>
    public static class ThodarMeshes
    {
        /// <summary>Point on a superellipse |x/a|^n + |y/b|^n = 1 at parameter angle t.</summary>
        public static Vector2 Super(float a, float b, float n, float t)
        {
            float c = Mathf.Cos(t), s = Mathf.Sin(t);
            return new Vector2(a * Mathf.Sign(c) * Mathf.Pow(Mathf.Abs(c), 2f / n), b * Mathf.Sign(s) * Mathf.Pow(Mathf.Abs(s), 2f / n));
        }

        /// <summary>Rounded-rectangle profile (radial r in [0,thick], axial z in [-w/2,w/2]), counter-clockwise.</summary>
        private static List<Vector2> Profile(float thick, float width, float corner, int seg = 3)
        {
            var p = new List<Vector2>();
            corner = Mathf.Min(corner, thick * 0.49f, width * 0.49f);
            var cs = new[] { new Vector2(thick - corner, width / 2 - corner), new Vector2(corner, width / 2 - corner), new Vector2(corner, -width / 2 + corner), new Vector2(thick - corner, -width / 2 + corner) };
            float[] a0 = { 0f, 90f, 180f, 270f };
            for (int k = 0; k < 4; k++)
                for (int i = 0; i <= seg; i++)
                {
                    float a = (a0[k] + 90f * i / seg) * Mathf.Deg2Rad;
                    p.Add(cs[k] + new Vector2(Mathf.Cos(a), Mathf.Sin(a)) * corner);
                }
            return p;
        }

        /// <summary>
        /// Band swept along a superellipse (the inner surface follows the curve; the band grows outward).
        /// Local frame: x/y = cross-section, z = band axis. With clipBelowY set, only the arc above that y is built (open band).
        /// </summary>
        public static Mesh Band(string name, float a, float b, float n, float thick, float width, int pathSeg = 96, float? clipBelowY = null)
        {
            var prof = Profile(thick, width, Mathf.Min(thick, width) * 0.45f);
            var path = new List<Vector2>(); var nrm = new List<Vector2>();
            for (int i = 0; i < pathSeg; i++)
            {
                float t = 2 * Mathf.PI * i / pathSeg;
                var p = Super(a, b, n, t);
                if (clipBelowY.HasValue && p.y < clipBelowY.Value) continue;
                var d = Super(a, b, n, t + 0.001f) - Super(a, b, n, t - 0.001f);
                path.Add(p); nrm.Add(new Vector2(d.y, -d.x).normalized);  // outward for a counter-clockwise curve
            }
            bool closed = !clipBelowY.HasValue || path.Count == pathSeg;
            if (!closed)
            {
                // reorder so the open arc is contiguous (start after the gap)
                int start = 0; float best = float.MaxValue;
                for (int i = 0; i < path.Count; i++) { int j = (i + path.Count - 1) % path.Count; float gap = (path[i] - path[j]).sqrMagnitude; if (gap > 0 && -gap < best) { best = -gap; start = i; } }
                path = Rotate(path, start); nrm = Rotate(nrm, start);
            }
            var v = new List<Vector3>(); var tri = new List<int>();
            int np = prof.Count;
            foreach (var (p, q) in Zip(path, nrm))
                foreach (var pr in prof) v.Add(new Vector3(p.x + q.x * pr.x, p.y + q.y * pr.x, pr.y));
            int rings = path.Count, segs = closed ? rings : rings - 1;
            for (int i = 0; i < segs; i++)
            {
                int i1 = (i + 1) % rings;
                for (int j = 0; j < np; j++)
                {
                    int j1 = (j + 1) % np;
                    int A = i * np + j, B = i * np + j1, C = i1 * np + j, D = i1 * np + j1;
                    tri.AddRange(new[] { A, C, B, B, C, D });
                }
            }
            if (!closed) { Cap(v, tri, 0, np, true); Cap(v, tri, (rings - 1) * np, np, false); }  // start cap faces back along the path
            return Make(name, v, tri);
        }

        private static void Cap(List<Vector3> v, List<int> tri, int start, int np, bool flip)
        {
            var c = Vector3.zero; for (int j = 0; j < np; j++) c += v[start + j]; c /= np;
            int ci = v.Count; v.Add(c);
            for (int j = 0; j < np; j++) { int a = start + j, b = start + (j + 1) % np; if (flip) tri.AddRange(new[] { ci, a, b }); else tri.AddRange(new[] { ci, b, a }); }
        }

        /// <summary>Round tube along a Catmull-Rom curve through the points (parallel-transport frames).</summary>
        public static Mesh Tube(string name, IList<Vector3> pts, float radius, int sides = 10, int samplesPerSeg = 6, bool caps = true)
        {
            var c = new List<Vector3>();
            for (int i = 0; i < pts.Count - 1; i++)
            {
                Vector3 p0 = pts[Mathf.Max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Mathf.Min(i + 2, pts.Count - 1)];
                for (int s = 0; s < samplesPerSeg; s++)
                {
                    float t = s / (float)samplesPerSeg, t2 = t * t, t3 = t2 * t;
                    c.Add(0.5f * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3));
                }
            }
            c.Add(pts[pts.Count - 1]);
            var v = new List<Vector3>(); var tri = new List<int>();
            Vector3 tPrev = (c[1] - c[0]).normalized;
            Vector3 nV = Vector3.Cross(tPrev, Mathf.Abs(tPrev.y) < 0.9f ? Vector3.up : Vector3.right).normalized;
            for (int i = 0; i < c.Count; i++)
            {
                Vector3 tg = (c[Mathf.Min(i + 1, c.Count - 1)] - c[Mathf.Max(i - 1, 0)]).normalized;
                var rot = Quaternion.FromToRotation(tPrev, tg); nV = (rot * nV).normalized; tPrev = tg;
                var bV = Vector3.Cross(tg, nV);
                for (int s = 0; s < sides; s++)
                {
                    float a = 2 * Mathf.PI * s / sides;
                    v.Add(c[i] + (nV * Mathf.Cos(a) + bV * Mathf.Sin(a)) * radius);
                }
            }
            for (int i = 0; i < c.Count - 1; i++)
                for (int s = 0; s < sides; s++)
                {
                    int s1 = (s + 1) % sides;
                    int A = i * sides + s, B = i * sides + s1, C = (i + 1) * sides + s, D = (i + 1) * sides + s1;
                    tri.AddRange(new[] { A, B, C, B, D, C });
                }
            if (caps) { Cap(v, tri, 0, sides, false); Cap(v, tri, (c.Count - 1) * sides, sides, true); }
            return Make(name, v, tri);
        }

        /// <summary>Box with rounded edges (subdivided cube pushed out to the rounded shape). Centred at the origin.</summary>
        public static Mesh RoundedBox(string name, Vector3 size, float radius, int seg = 6)
        {
            radius = Mathf.Min(radius, size.x / 2 * 0.99f, size.y / 2 * 0.99f, size.z / 2 * 0.99f);
            var inner = size / 2 - Vector3.one * radius;
            var v = new List<Vector3>(); var nrm = new List<Vector3>(); var tri = new List<int>();
            int res = seg * 2 + 2;
            Vector3[] dirs = { Vector3.right, Vector3.left, Vector3.up, Vector3.down, Vector3.forward, Vector3.back };
            foreach (var d in dirs)
            {
                Vector3 u = Mathf.Abs(d.y) > 0.5f ? Vector3.right : Vector3.up;
                Vector3 w = Vector3.Cross(d, u);
                int baseI = v.Count;
                for (int i = 0; i <= res; i++)
                    for (int j = 0; j <= res; j++)
                    {
                        var p = d * 0.5f + u * (i / (float)res - 0.5f) + w * (j / (float)res - 0.5f);  // on the unit cube
                        var q = Vector3.Scale(p, size);
                        var clamped = new Vector3(Mathf.Clamp(q.x, -inner.x, inner.x), Mathf.Clamp(q.y, -inner.y, inner.y), Mathf.Clamp(q.z, -inner.z, inner.z));
                        var dir = (q - clamped); var nn = dir.sqrMagnitude > 1e-12f ? dir.normalized : d;
                        v.Add(clamped + nn * radius); nrm.Add(nn);
                    }
                for (int i = 0; i < res; i++)
                    for (int j = 0; j < res; j++)
                    {
                        int A = baseI + i * (res + 1) + j, B = A + 1, C = A + res + 1, D = C + 1;
                        tri.AddRange(new[] { A, B, C, B, D, C });
                    }
            }
            var m = new Mesh { name = name };
            m.SetVertices(v); m.SetNormals(nrm); m.SetTriangles(tri, 0); m.RecalculateBounds();
            FixWinding(m);
            return m;
        }

        public static Mesh Cylinder(string name, float radius, float length, int sides = 20)
        {
            var v = new List<Vector3>(); var tri = new List<int>();
            for (int k = 0; k < 2; k++)
                for (int s = 0; s < sides; s++)
                {
                    float a = 2 * Mathf.PI * s / sides;
                    v.Add(new Vector3(Mathf.Cos(a) * radius, Mathf.Sin(a) * radius, (k - 0.5f) * length));
                }
            for (int s = 0; s < sides; s++) { int s1 = (s + 1) % sides; tri.AddRange(new[] { s, s1, sides + s, s1, sides + s1, sides + s }); }
            Cap(v, tri, 0, sides, false); Cap(v, tri, sides, sides, true);
            return Make(name, v, tri);
        }

        /// <summary>Quad in the local XZ plane facing +Y, UV (0,0) at (-w/2,-h/2).</summary>
        public static Mesh Quad(string name, float w, float h)
        {
            var m = new Mesh { name = name };
            m.vertices = new[] { new Vector3(-w / 2, 0, -h / 2), new Vector3(w / 2, 0, -h / 2), new Vector3(-w / 2, 0, h / 2), new Vector3(w / 2, 0, h / 2) };
            m.uv = new[] { new Vector2(0, 0), new Vector2(1, 0), new Vector2(0, 1), new Vector2(1, 1) };
            m.triangles = new[] { 0, 2, 1, 1, 2, 3 };
            m.normals = new[] { Vector3.up, Vector3.up, Vector3.up, Vector3.up };
            m.RecalculateBounds();
            return m;
        }

        private static Mesh Make(string name, List<Vector3> v, List<int> tri)
        {
            var m = new Mesh { name = name };
            if (v.Count > 65000) m.indexFormat = IndexFormat.UInt32;
            m.SetVertices(v); m.SetTriangles(tri, 0);
            m.RecalculateNormals(); m.RecalculateBounds();
            return m;   // generators wind outward by construction (checked: band, tube, cylinder, caps)
        }

        /// <summary>Make sure triangles face away from the mesh centre (robust against winding mistakes in the generators).</summary>
        private static void FixWinding(Mesh m)
        {
            var v = m.vertices; var t = m.triangles; var c = m.bounds.center;
            double score = 0;
            for (int i = 0; i < t.Length; i += 3)
            {
                var a = v[t[i]]; var n = Vector3.Cross(v[t[i + 1]] - a, v[t[i + 2]] - a);
                score += Vector3.Dot(n, (a + v[t[i + 1]] + v[t[i + 2]]) / 3f - c);
            }
            if (score >= 0) return;
            for (int i = 0; i < t.Length; i += 3) { var x = t[i + 1]; t[i + 1] = t[i + 2]; t[i + 2] = x; }
            m.triangles = t;
            m.RecalculateNormals();
        }

        private static List<T> Rotate<T>(List<T> l, int k) { var r = new List<T>(); for (int i = 0; i < l.Count; i++) r.Add(l[(i + k) % l.Count]); return r; }
        private static IEnumerable<(A, B)> Zip<A, B>(List<A> a, List<B> b) { for (int i = 0; i < a.Count; i++) yield return (a[i], b[i]); }
    }
}
