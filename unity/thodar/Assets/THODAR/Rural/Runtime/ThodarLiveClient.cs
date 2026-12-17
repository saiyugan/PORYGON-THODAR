using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

namespace Thodar.Rural
{
    /// <summary>
    /// Talks to the REAL THODAR backend (the same one the THODAR Field app uses) on this computer.
    /// Uses the local demo accounts in E:\THODAR_demo\demo_credentials.txt; every action is a
    /// normal, authenticated API call that the backend permission-checks and audits.
    /// If the backend is not running, Connected stays false and the simulation runs as narration only.
    /// </summary>
    public sealed class ThodarLiveClient
    {
        public string BaseUrl = "http://127.0.0.1:8772";
        public string DemoDir = @"E:\THODAR_demo";
        public bool Connected { get; private set; }
        public string LastError { get; private set; }
        public string Role { get; private set; }

        private readonly Dictionary<string, string> _passwords = new Dictionary<string, string>();
        private string _token;

        [Serializable] private class LoginReply { public string access_token; public string role; }
        [Serializable] public class PatientItem { public string id; public string given_name; public string family_name; public string date_of_birth; }
        [Serializable] private class PatientList { public PatientItem[] items; }
        [Serializable] public class Facility { public string id; public string name; }
        [Serializable] private class FacilityList { public Facility[] items; }
        [Serializable] public class Created { public string id; public string status; public string to_hospital; public string from_hospital; }
        [Serializable] public class ReferralItem { public string id; public string status; public string reason; public string from_hospital; public string to_hospital; public string outcome_note; public string created_by; public string updated_by; public string direction; }
        [Serializable] private class ReferralList { public ReferralItem[] items; }
        [Serializable] public class EncounterItem { public string encounter_type; public string hospital_name; public string reason; public string started_at; public string responsible_user_name; }
        [Serializable] private class EncounterList { public EncounterItem[] items; }
        [Serializable] public class AllergyItem { public string substance; public string reaction; }
        [Serializable] private class AllergyList { public AllergyItem[] items; }
        [Serializable] public class FindingItem { public string title; public string detector; public string status; }
        [Serializable] private class VerReply { public FindingItem[] findings; }
        [Serializable] public class ReportItem { public string status; public int measurement_count; }
        [Serializable] private class ReportList { public ReportItem[] items; }

        public bool LoadCredentials()
        {
            var file = Path.Combine(DemoDir, "demo_credentials.txt");
            if (!File.Exists(file)) { LastError = "Demo accounts file not found: " + file; return false; }
            foreach (var line in File.ReadAllLines(file))
            {
                if (line.Length == 0 || line[0] == '#') continue;
                var p = line.Split(new[] { ", " }, StringSplitOptions.None);
                if (p.Length >= 2) _passwords[p[0]] = p[1];
            }
            return _passwords.Count > 0;
        }

        private UnityWebRequest Req(string method, string path, string json)
        {
            var r = new UnityWebRequest(BaseUrl + path, method) { downloadHandler = new DownloadHandlerBuffer(), timeout = 8 };
            if (json != null) { r.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json)); r.SetRequestHeader("Content-Type", "application/json"); }
            if (_token != null) r.SetRequestHeader("Authorization", "Bearer " + _token);
            return r;
        }

        /// <summary>Run one request; onDone(ok, body).</summary>
        public IEnumerator Send(string method, string path, string json, Action<bool, string> onDone)
        {
            using (var r = Req(method, path, json))
            {
                yield return r.SendWebRequest();
                bool ok = r.result == UnityWebRequest.Result.Success;
                if (!ok)
                {
                    LastError = r.responseCode == 0 ? "THODAR server not reachable" : "HTTP " + r.responseCode + " " + Trim(r.downloadHandler.text);
                    if (r.responseCode == 0) Connected = false;
                }
                onDone(ok, r.downloadHandler != null ? r.downloadHandler.text : "");
            }
        }

        private static string Trim(string s) => string.IsNullOrEmpty(s) ? "" : (s.Length > 160 ? s.Substring(0, 160) : s);
        private static string Esc(string s) => s.Replace("\\", "\\\\").Replace("\"", "\\\"");
        public static string Now() => DateTime.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'");

        public IEnumerator Health(Action<bool> done)
        {
            bool ok = false;
            yield return Send("GET", "/health", null, (o, _) => ok = o);
            Connected = ok;
            done(ok);
        }

        public IEnumerator Login(string login, Action<bool> done)
        {
            if (!_passwords.TryGetValue(login, out var pw)) { LastError = "No demo password for " + login; done(false); yield break; }
            _token = null;
            bool ok = false;
            yield return Send("POST", "/auth/login", "{\"login\":\"" + Esc(login) + "\",\"password\":\"" + Esc(pw) + "\"}", (o, body) =>
            {
                if (!o) return;
                var rep = JsonUtility.FromJson<LoginReply>(body);
                _token = rep.access_token;
                Role = rep.role;
                ok = true;
            });
            Connected = ok || Connected;
            done(ok);
        }

        public IEnumerator FindPatient(string given, Action<PatientItem> done)
        {
            PatientItem found = null;
            yield return Send("GET", "/patients", null, (o, body) =>
            {
                if (!o) return;
                foreach (var p in JsonUtility.FromJson<PatientList>(body).items) if (p.given_name == given) found = p;
            });
            done(found);
        }

        public IEnumerator Facilities(Action<Facility[]> done)
        {
            Facility[] f = null;
            yield return Send("GET", "/facilities", null, (o, body) => { if (o) f = JsonUtility.FromJson<FacilityList>(body).items; });
            done(f);
        }

        public IEnumerator Post(string path, string json, Action<Created> done)
        {
            Created c = null;
            yield return Send("POST", path, json, (o, body) => { if (o) c = JsonUtility.FromJson<Created>(body); });
            done(c);
        }

        public IEnumerator Patch(string path, string json, Action<Created> done)
        {
            Created c = null;
            yield return Send("PATCH", path, json, (o, body) => { if (o) c = JsonUtility.FromJson<Created>(body); });
            done(c);
        }

        public IEnumerator Referrals(string pid, Action<ReferralItem[]> done)
        {
            ReferralItem[] items = null;
            yield return Send("GET", "/patients/" + pid + "/referrals", null, (o, body) => { if (o) items = JsonUtility.FromJson<ReferralList>(body).items; });
            done(items);
        }

        public IEnumerator Encounters(string pid, Action<EncounterItem[]> done)
        {
            EncounterItem[] items = null;
            yield return Send("GET", "/patients/" + pid + "/encounters", null, (o, body) => { if (o) items = JsonUtility.FromJson<EncounterList>(body).items; });
            done(items);
        }

        public IEnumerator Allergies(string pid, Action<AllergyItem[]> done)
        {
            AllergyItem[] items = null;
            yield return Send("GET", "/patients/" + pid + "/allergies", null, (o, body) => { if (o) items = JsonUtility.FromJson<AllergyList>(body).items; });
            done(items);
        }

        public IEnumerator Reports(string pid, Action<ReportItem[]> done)
        {
            ReportItem[] items = null;
            yield return Send("GET", "/patients/" + pid + "/hourly-reports?limit=48", null, (o, body) => { if (o) items = JsonUtility.FromJson<ReportList>(body).items; });
            done(items);
        }

        public IEnumerator Ver(string pid, Action<FindingItem[]> done)
        {
            FindingItem[] items = null;
            yield return Send("GET", "/patients/" + pid + "/ver", null, (o, body) => { if (o) items = JsonUtility.FromJson<VerReply>(body).findings; });
            done(items);
        }

        public static string Json(params string[] kv)
        {
            var sb = new StringBuilder("{");
            for (int i = 0; i + 1 < kv.Length; i += 2)
            {
                if (kv[i + 1] == null) continue;
                if (sb.Length > 1) sb.Append(',');
                sb.Append('"').Append(kv[i]).Append("\":\"").Append(Esc(kv[i + 1])).Append('"');
            }
            return sb.Append('}').ToString();
        }
    }
}
