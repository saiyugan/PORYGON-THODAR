using System.Collections.Generic;
using UnityEngine;

namespace Thodar.Rural
{
    /// <summary>
    /// Builds the lightweight low-poly rural setting at start-up from primitives:
    /// Kurinji village (Selvi's and Muthu's homes, fields, trees, well), the Kurinji
    /// Health Sub-Centre, the road, Thenmalai Primary Health Centre and, in the
    /// distance, Kodai District Hospital. All names are fictional.
    /// </summary>
    public sealed class RuralWorld
    {
        public readonly Dictionary<string, Transform> Spots = new Dictionary<string, Transform>();
        public Character Selvi, Asha, Nurse, Muthu;
        private readonly Material[] _m;
        private readonly Transform _root;
        private readonly Font _font;

        // palette indices (materials are created by the editor builder so their shaders ship in the build)
        public const int Grass = 0, Soil = 1, Road = 2, Wall = 3, Roof = 4, Wood = 5, Leaf = 6, Leaf2 = 7, Clinic = 8, ClinicTrim = 9,
            Skin = 10, Saree = 11, AshaCloth = 12, NurseCloth = 13, Hair = 14, Water = 15, Crop = 16, Dark = 17, Sign = 18, ElderCloth = 19;

        public RuralWorld(Material[] palette, Transform root)
        {
            _m = palette;
            _root = root;
            _font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        }

        private Material M(int i) => _m != null && i < _m.Length && _m[i] != null ? _m[i] : null;

        public GameObject Box(string name, Vector3 pos, Vector3 size, int mat, Transform parent = null, float rotY = 0)
        {
            var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
            g.name = name;
            g.transform.SetParent(parent ? parent : _root, false);
            g.transform.localPosition = pos;
            g.transform.localScale = size;
            g.transform.localRotation = Quaternion.Euler(0, rotY, 0);
            g.GetComponent<Renderer>().sharedMaterial = M(mat);
            Object.Destroy(g.GetComponent<Collider>());
            return g;
        }

        public GameObject Prim(PrimitiveType t, string name, Vector3 pos, Vector3 size, int mat, Transform parent = null)
        {
            var g = GameObject.CreatePrimitive(t);
            g.name = name;
            g.transform.SetParent(parent ? parent : _root, false);
            g.transform.localPosition = pos;
            g.transform.localScale = size;
            g.GetComponent<Renderer>().sharedMaterial = M(mat);
            Object.Destroy(g.GetComponent<Collider>());
            return g;
        }

        private GameObject MakeRoof(string name, Vector3 pos, float w, float d, float h, int mat, Transform parent, float rotY = 0)
        {
            var g = new GameObject(name);
            g.transform.SetParent(parent, false);
            g.transform.localPosition = pos;
            g.transform.localRotation = Quaternion.Euler(0, rotY, 0);
            var mesh = new Mesh();
            float x = w / 2, z = d / 2;
            var v = new[] {
                new Vector3(-x,0,-z), new Vector3(x,0,-z), new Vector3(0,h,-z),           // front gable
                new Vector3(-x,0,z), new Vector3(x,0,z), new Vector3(0,h,z),              // back gable
                new Vector3(-x,0,-z), new Vector3(0,h,-z), new Vector3(0,h,z), new Vector3(-x,0,z),   // left slope
                new Vector3(x,0,-z), new Vector3(x,0,z), new Vector3(0,h,z), new Vector3(0,h,-z) };   // right slope
            mesh.vertices = v;
            mesh.triangles = new[] { 0,2,1, 3,4,5, 6,7,8, 6,8,9, 10,11,12, 10,12,13 };
            mesh.RecalculateNormals();
            mesh.RecalculateBounds();
            g.AddComponent<MeshFilter>().sharedMesh = mesh;
            g.AddComponent<MeshRenderer>().sharedMaterial = M(mat);
            return g;
        }

        public TextMesh Label(string text, Vector3 pos, float size, Color c, Transform parent = null)
        {
            var g = new GameObject("Label " + text);
            g.transform.SetParent(parent ? parent : _root, false);
            g.transform.localPosition = pos;
            var t = g.AddComponent<TextMesh>();
            t.font = _font;
            t.text = text;
            t.fontSize = 64;
            t.characterSize = size * 0.05f;
            t.anchor = TextAnchor.LowerCenter;
            t.alignment = TextAlignment.Center;
            t.color = c;
            g.GetComponent<MeshRenderer>().sharedMaterial = _font.material;
            g.AddComponent<Billboard>();
            return t;
        }

        private Transform Spot(string name, Vector3 pos)
        {
            var g = new GameObject("Spot " + name).transform;
            g.SetParent(_root, false);
            g.localPosition = pos;
            Spots[name] = g;
            return g;
        }

        // ------------------------------------------------------------------ buildings
        private Transform House(string name, Vector3 pos, float rotY, int wall = Wall, int roof = Roof, float w = 6, float d = 5)
        {
            var h = new GameObject(name).transform;
            h.SetParent(_root, false);
            h.localPosition = pos;
            h.localRotation = Quaternion.Euler(0, rotY, 0);
            Box("walls", new Vector3(0, 1.4f, 0), new Vector3(w, 2.8f, d), wall, h);
            MakeRoof("roof", new Vector3(0, 2.8f, 0), w + 0.8f, d + 0.8f, 1.6f, roof, h);
            Box("door", new Vector3(0, 0.95f, -d / 2 - 0.02f), new Vector3(1.0f, 1.9f, 0.08f), Wood, h);
            Box("window L", new Vector3(-w / 3.2f, 1.6f, -d / 2 - 0.02f), new Vector3(0.9f, 0.8f, 0.06f), Dark, h);
            Box("window R", new Vector3(w / 3.2f, 1.6f, -d / 2 - 0.02f), new Vector3(0.9f, 0.8f, 0.06f), Dark, h);
            Box("step", new Vector3(0, 0.1f, -d / 2 - 0.5f), new Vector3(1.8f, 0.2f, 0.9f), Soil, h);
            return h;
        }

        private void Tree(Vector3 pos, float s, int leaf)
        {
            Prim(PrimitiveType.Cylinder, "trunk", pos + new Vector3(0, 1.2f * s, 0), new Vector3(0.35f * s, 1.2f * s, 0.35f * s), Wood);
            Prim(PrimitiveType.Sphere, "crown", pos + new Vector3(0, 3.0f * s, 0), new Vector3(2.6f * s, 2.2f * s, 2.6f * s), leaf);
            Prim(PrimitiveType.Sphere, "crown2", pos + new Vector3(0.6f * s, 3.6f * s, 0.3f * s), new Vector3(1.8f * s, 1.6f * s, 1.8f * s), leaf);
        }

        private void Palm(Vector3 pos)
        {
            Prim(PrimitiveType.Cylinder, "palm trunk", pos + new Vector3(0, 3f, 0), new Vector3(0.3f, 3f, 0.3f), Wood);
            for (int i = 0; i < 6; i++)
            {
                var f = Box("frond", pos + new Vector3(0, 6f, 0), new Vector3(0.4f, 0.08f, 3.2f), Leaf2);
                f.transform.localRotation = Quaternion.Euler(18, i * 60, 0);
                f.transform.localPosition += f.transform.forward * 1.3f;
            }
        }

        private Transform MakeClinic(string name, string sign, Vector3 pos, float rotY, float w, float d, float floors)
        {
            var c = new GameObject(name).transform;
            c.SetParent(_root, false);
            c.localPosition = pos;
            c.localRotation = Quaternion.Euler(0, rotY, 0);
            float hgt = 3.2f * floors;
            Box("block", new Vector3(0, hgt / 2, 0), new Vector3(w, hgt, d), Clinic, c);
            Box("trim", new Vector3(0, hgt + 0.15f, 0), new Vector3(w + 0.4f, 0.3f, d + 0.4f), ClinicTrim, c);
            Box("stripe", new Vector3(0, 1.0f, -d / 2 - 0.03f), new Vector3(w, 0.25f, 0.05f), ClinicTrim, c);
            Box("entrance", new Vector3(0, 1.2f, -d / 2 - 0.04f), new Vector3(2.4f, 2.4f, 0.08f), Dark, c);
            Box("canopy", new Vector3(0, 2.7f, -d / 2 - 1.0f), new Vector3(4.2f, 0.2f, 2.2f), ClinicTrim, c);
            for (int f = 0; f < floors; f++)
                for (int i = -2; i <= 2; i++)
                    if (i != 0 || f > 0)
                        Box("win", new Vector3(i * (w / 5.5f), 1.9f + f * 3.2f, -d / 2 - 0.03f), new Vector3(1.1f, 1.0f, 0.05f), Water, c);
            Box("sign board", new Vector3(0, hgt + 1.0f, -d / 2), new Vector3(Mathf.Min(w, 12), 1.3f, 0.15f), Sign, c);
            var t = Label(sign, new Vector3(0, hgt + 0.55f, -d / 2 - 0.2f), 1.15f, Color.white, c);
            Object.Destroy(t.GetComponent<Billboard>());
            t.transform.localRotation = Quaternion.identity;
            return c;
        }

        // ------------------------------------------------------------------ whole world
        public void Build()
        {
            Box("ground", new Vector3(0, -0.05f, 20), new Vector3(240, 0.1f, 200), Grass);
            // road from the village (south) to the PHC (north-east), plus a lane into the village
            Box("road main", new Vector3(10, 0.01f, 30), new Vector3(7, 0.04f, 110), Road);
            Box("road lane", new Vector3(-8, 0.012f, -12), new Vector3(36, 0.04f, 5), Road);
            Box("road to PHC", new Vector3(28, 0.013f, 78), new Vector3(42, 0.04f, 6), Road);
            // fields
            for (int i = 0; i < 4; i++)
            {
                Box("field " + i, new Vector3(-48 + i * 13, 0.02f, 8), new Vector3(11, 0.05f, 16), Soil);
                for (int r = 0; r < 6; r++) Box("crop row", new Vector3(-48 + i * 13, 0.25f, 1.5f + r * 2.4f), new Vector3(10, 0.4f, 0.5f), Crop);
            }
            // village homes
            var selviHome = House("Selvi's home", new Vector3(-14, 0, -20), 0);
            var muthuHome = House("Muthu's home", new Vector3(-30, 0, -22), 10, Wall, Roof, 5.5f, 4.5f);
            House("home", new Vector3(2, 0, -24), -8);
            House("home", new Vector3(-42, 0, -10), 70, Wall, Roof, 5, 4.5f);
            House("home", new Vector3(-24, 0, -4), 180);
            House("home", new Vector3(18, 0, -18), -90, Wall, Roof, 5, 5);
            Label("Kurinji village", new Vector3(-14, 7.5f, -14), 2.2f, new Color(0.08f, 0.2f, 0.18f));
            Label("Selvi's home", new Vector3(-14, 5.2f, -17), 1.2f, new Color(0.1f, 0.1f, 0.1f));
            Label("Muthu's home", new Vector3(-30, 5.0f, -19), 1.1f, new Color(0.1f, 0.1f, 0.1f));
            // well
            Prim(PrimitiveType.Cylinder, "well", new Vector3(-6, 0.5f, -10), new Vector3(2.2f, 0.5f, 2.2f), Wall);
            Prim(PrimitiveType.Cylinder, "well water", new Vector3(-6, 0.98f, -10), new Vector3(1.8f, 0.02f, 1.8f), Water);
            // trees and palms
            var rnd = new System.Random(7);
            for (int i = 0; i < 26; i++)
            {
                var p = new Vector3(rnd.Next(-90, 70), 0, rnd.Next(-60, 110));
                if (Mathf.Abs(p.x - 10) < 8 || (p.z > -30 && p.z < 0 && p.x > -50 && p.x < 25)) continue;
                if (i % 3 == 0) Palm(p); else Tree(p, 0.9f + (float)rnd.NextDouble() * 0.6f, i % 2 == 0 ? Leaf : Leaf2);
            }
            Tree(new Vector3(-20, 0, -12), 1.2f, Leaf);
            Palm(new Vector3(-8, 0, -26));
            // health facilities
            MakeClinic("Kurinji Health Sub-Centre", "KURINJI HEALTH SUB-CENTRE", new Vector3(20, 0, 2), -90, 10, 7, 1);
            MakeClinic("Thenmalai PHC", "THENMALAI PRIMARY HEALTH CENTRE", new Vector3(46, 0, 86), 0, 22, 12, 2);
            MakeClinic("Kodai District Hospital", "KODAI DISTRICT HOSPITAL", new Vector3(-40, 0, 150), 0, 30, 14, 4);
            Box("PHC compound", new Vector3(46, 0.02f, 74), new Vector3(28, 0.04f, 10), Road);
            Label("(fictional facilities · synthetic demonstration)", new Vector3(46, 12.5f, 80), 0.8f, new Color(0.2f, 0.2f, 0.2f));

            // spots
            Spot("overview cam", new Vector3(-55, 42, -70));
            Spot("village cam", new Vector3(-2, 7, -42));
            Spot("village look", new Vector3(-16, 2, -16));
            Spot("selvi door", new Vector3(-14, 0, -23.4f));
            Spot("asha arrive", new Vector3(-11.6f, 0, -24.5f));
            Spot("asha start", new Vector3(14, 0, -10));
            Spot("road mid", new Vector3(10, 0, 40));
            Spot("phc door", new Vector3(46, 0, 78.4f));
            Spot("phc cam", new Vector3(36, 6.5f, 62));
            Spot("phc look", new Vector3(46, 2.2f, 79));
            Spot("nurse spot", new Vector3(48.5f, 0, 77.6f));
            Spot("selvi phc", new Vector3(44.5f, 0, 77.2f));
            Spot("asha phc", new Vector3(42.8f, 0, 76.8f));
            Spot("muthu door", new Vector3(-30.4f, 0, -25.2f));
            Spot("muthu cam", new Vector3(-24, 5.5f, -36));
            Spot("muthu look", new Vector3(-30, 1.8f, -24));

            // characters
            Selvi = new Character(this, "Selvi", "Selvi · 24 weeks pregnant (fictional)", Saree, Spots["selvi door"].position, pregnant: true);
            Asha = new Character(this, "Meena", "Meena · ASHA worker", AshaCloth, Spots["asha start"].position, bag: true);
            Nurse = new Character(this, "Revathi", "Nurse Revathi · PHC", NurseCloth, Spots["nurse spot"].position, cap: true);
            Muthu = new Character(this, "Muthu", "Muthu · 74, no smartphone (fictional)", ElderCloth, Spots["muthu door"].position, stick: true);
            Nurse.Root.localRotation = Quaternion.Euler(0, 200, 0);
            _ = selviHome; _ = muthuHome;
        }
    }

    /// <summary>Simple low-poly person with a floating name tag and a walk animation.</summary>
    public sealed class Character
    {
        public readonly Transform Root;
        private readonly Transform _body;
        public readonly TextMesh Tag;

        public Character(RuralWorld w, string name, string tag, int cloth, Vector3 pos, bool pregnant = false, bool bag = false, bool cap = false, bool stick = false)
        {
            Root = new GameObject("Person " + name).transform;
            Root.localPosition = pos;
            _body = new GameObject("body").transform;
            _body.SetParent(Root, false);
            w.Prim(PrimitiveType.Capsule, "torso", new Vector3(0, 0.95f, 0), new Vector3(0.62f, 0.62f, 0.5f), cloth, _body);
            w.Prim(PrimitiveType.Cylinder, "skirt", new Vector3(0, 0.45f, 0), new Vector3(0.7f, 0.45f, 0.6f), cloth, _body);
            w.Prim(PrimitiveType.Sphere, "head", new Vector3(0, 1.78f, 0), new Vector3(0.34f, 0.38f, 0.34f), RuralWorld.Skin, _body);
            w.Prim(PrimitiveType.Sphere, "hair", new Vector3(0, 1.86f, 0.04f), new Vector3(0.36f, 0.3f, 0.36f), stick ? RuralWorld.Wall : RuralWorld.Hair, _body);
            w.Prim(PrimitiveType.Capsule, "arm L", new Vector3(-0.38f, 1.0f, 0), new Vector3(0.16f, 0.36f, 0.16f), RuralWorld.Skin, _body);
            w.Prim(PrimitiveType.Capsule, "arm R", new Vector3(0.38f, 1.0f, 0), new Vector3(0.16f, 0.36f, 0.16f), RuralWorld.Skin, _body);
            if (pregnant) w.Prim(PrimitiveType.Sphere, "bump", new Vector3(0, 0.92f, -0.22f), new Vector3(0.46f, 0.46f, 0.42f), cloth, _body);
            if (bag) w.Box("bag", new Vector3(0.42f, 0.85f, 0.05f), new Vector3(0.12f, 0.42f, 0.36f), RuralWorld.Wood, _body);
            if (cap) w.Box("cap", new Vector3(0, 2.0f, 0), new Vector3(0.34f, 0.08f, 0.3f), RuralWorld.Clinic, _body);
            if (stick) w.Prim(PrimitiveType.Cylinder, "stick", new Vector3(0.5f, 0.6f, -0.1f), new Vector3(0.05f, 0.6f, 0.05f), RuralWorld.Wood, _body);
            Tag = w.Label(tag, new Vector3(0, 2.45f, 0), 0.95f, new Color(0.06f, 0.15f, 0.14f), Root);
        }

        /// <summary>Walk to a point (coroutine body): turns, moves, bobs.</summary>
        public System.Collections.IEnumerator WalkTo(Vector3 target, float speed = 3.2f)
        {
            var start = Root.position;
            target.y = start.y;
            var dir = target - start;
            if (dir.sqrMagnitude < 0.01f) yield break;
            Root.rotation = Quaternion.LookRotation(-dir.normalized, Vector3.up);
            float dur = dir.magnitude / speed, t = 0;
            while (t < dur)
            {
                t += Time.deltaTime;
                Root.position = Vector3.Lerp(start, target, Mathf.Clamp01(t / dur));
                _body.localPosition = new Vector3(0, Mathf.Abs(Mathf.Sin(t * 9f)) * 0.06f, 0);
                yield return null;
            }
            _body.localPosition = Vector3.zero;
        }

        public void Face(Vector3 p)
        {
            var d = p - Root.position;
            d.y = 0;
            if (d.sqrMagnitude > 0.001f) Root.rotation = Quaternion.LookRotation(-d.normalized, Vector3.up);
        }
    }

    /// <summary>Keeps world labels facing the camera.</summary>
    public sealed class Billboard : MonoBehaviour
    {
        private void LateUpdate()
        {
            var c = Camera.main;
            if (c) transform.rotation = Quaternion.LookRotation(transform.position - c.transform.position, Vector3.up);
        }
    }
}
