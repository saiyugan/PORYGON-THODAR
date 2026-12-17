"""Wearable registration, ingestion and automatic hourly reports.
The report job is driven with an explicit `now`, so hours pass instantly."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from thodar import reports
from thodar.models import Device, HourlyReport, Observation

from .helpers import ApiTestCase

T0 = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)   # a whole hour


def iso(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


class WearableBase(ApiTestCase):
    def register(self, login="pat.1", patient=None, serial="THD-001", kind="simulator", at=T0, **extra):
        patient = patient or self.p1
        r = self.post(f"/patients/{patient.id}/devices", login, {"serial": serial, "kind": kind, **extra})
        self.assertEqual(r.status_code, 201, r.text)
        dev = self.db.get(Device, r.json()["id"])
        dev.registered_at = at  # pretend it was registered at T0 so the tests can use fixed hours
        self.db.commit()
        return r.json()

    def ingest(self, dev, measurements=(), status_events=(), serial=None):
        return self.client.post("/ingest", headers={"X-Thodar-Device-Key": dev["device_key"]}, json={
            "serial": serial or dev["serial"], "measurements": list(measurements), "status_events": list(status_events)})

    def hr(self, t, v=72.0, kind="heart_rate", unit="bpm"):
        return {"type": kind, "value": v, "unit": unit, "observed_at": iso(t), "quality": "valid"}

    def every(self, start, minutes, step=1, **kw):
        return [self.hr(start + timedelta(minutes=m), **kw) for m in range(0, minutes, step)]

    def run_reports(self, now):
        with self.app.state.sessionmaker() as db:
            return reports.run(db, now=now)

    def report(self, patient, start):
        self.db.expire_all()
        return self.db.scalar(select(HourlyReport).where(HourlyReport.patient_id == patient.id,
                                                         HourlyReport.window_start == start))


class DeviceTests(WearableBase):
    def test_patient_registers_device_and_key_is_hashed(self):
        d = self.register()
        self.assertGreater(len(d["device_key"]), 30)
        row = self.db.get(Device, d["id"])
        self.assertNotEqual(row.key_hash, d["device_key"])
        listed = self.get(f"/patients/{self.p1.id}/devices", "clin.a").json()["items"][0]
        self.assertNotIn("device_key", listed)
        self.assertNotIn("key_hash", listed)

    def test_only_owner_registers_and_serials_are_unique(self):
        r = self.post(f"/patients/{self.p1.id}/devices", "clin.a", {"serial": "THD-9"})
        self.assertEqual(r.status_code, 403)
        self.register(serial="THD-5")
        r = self.post(f"/patients/{self.p2.id}/devices", "pat.2", {"serial": "THD-5"})
        self.assertEqual(r.status_code, 409)

    def test_replacement_deregisters_old_device_and_old_key_stops_working(self):
        old = self.register(serial="THD-OLD")
        new = self.register(serial="THD-NEW", replaces_device_id=old["id"])
        self.assertEqual(self.db.get(Device, old["id"]).status, "deregistered")
        self.assertEqual(self.db.get(Device, old["id"]).replaced_by_device_id, new["id"])
        now = datetime.now(timezone.utc)
        self.assertEqual(self.ingest(old, [self.hr(now)]).status_code, 401)
        self.assertEqual(self.ingest(new, [self.hr(now)]).json()["accepted"], 1)


class IngestTests(WearableBase):
    def test_readings_go_to_the_registered_patient_with_device_provenance(self):
        sim = self.register(kind="simulator")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        r = self.ingest(sim, [self.hr(now)])
        self.assertEqual(r.json()["accepted"], 1)
        o = self.db.scalar(select(Observation).where(Observation.device_id == sim["id"]))
        self.assertEqual((o.patient_id, o.source, o.verification), (self.p1.id, "simulated", "unverified"))
        self.assertEqual(o.observed_at, now)  # original timestamp kept
        real = self.register(serial="THD-REAL", kind="wearable", login="pat.2", patient=self.p2)
        self.ingest(real, [self.hr(now)])
        o2 = self.db.scalar(select(Observation).where(Observation.device_id == real["id"]))
        self.assertEqual((o2.patient_id, o2.source), (self.p2.id, "device_measured"))

    def test_duplicates_are_stored_once(self):
        d = self.register()
        now = datetime.now(timezone.utc)
        batch = [self.hr(now), self.hr(now)]
        r1, r2 = self.ingest(d, batch).json(), self.ingest(d, batch).json()
        self.assertEqual((r1["accepted"], r1["duplicates"]), (1, 1))
        self.assertEqual((r2["accepted"], r2["duplicates"]), (0, 2))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Observation).where(Observation.device_id == d["id"])), 1)

    def test_invalid_readings_rejected_with_reasons_and_never_stored(self):
        d = self.register()
        now = datetime.now(timezone.utc)
        bad = [{"type": "heart_rate", "value": None, "unit": "bpm", "observed_at": iso(now)},
               {"type": "heart_rate", "value": 70, "unit": "mmHg", "observed_at": iso(now)},
               {"type": "laser_power", "value": 1, "unit": "W", "observed_at": iso(now)},
               self.hr(now + timedelta(hours=1)),
               self.hr(T0 - timedelta(days=1))]
        r = self.ingest(d, bad).json()
        self.assertEqual(r["accepted"], 0)
        self.assertEqual(len(r["rejected"]), 5)
        self.assertIn("missing data stays missing", r["rejected"][0]["reason"])

    def test_wrong_key_or_serial_is_refused(self):
        d = self.register()
        now = datetime.now(timezone.utc)
        self.assertEqual(self.client.post("/ingest", headers={"X-Thodar-Device-Key": "nope"},
                                          json={"serial": d["serial"], "measurements": [self.hr(now)]}).status_code, 401)
        self.assertEqual(self.ingest(d, [self.hr(now)], serial="OTHER-1").status_code, 401)
        self.assertEqual(self.client.post("/ingest", json={"serial": d["serial"]}).status_code, 401)


class HourlyReportTests(WearableBase):
    def test_one_report_per_completed_hour_with_correct_boundaries(self):
        d = self.register(at=T0 + timedelta(minutes=20))
        # readings written directly at fixed past times (the API refuses readings older than 7 days)
        self.db.add_all([Observation(patient_id=self.p1.id, code="heart_rate", value_number=60 + m, unit="bpm",
                                     observed_at=T0 + timedelta(minutes=30 + m), source="simulated",
                                     recorded_by_user_id=self.pat1.id, device_id=d["id"]) for m in range(30)])
        self.db.add(Observation(patient_id=self.p1.id, code="heart_rate", value_number=99, unit="bpm",
                                observed_at=T0 + timedelta(hours=1), source="simulated",  # exactly on the boundary
                                recorded_by_user_id=self.pat1.id, device_id=d["id"]))
        self.db.commit()
        self.assertEqual(self.run_reports(T0 + timedelta(minutes=59))["created"], 0)          # hour not over
        self.assertEqual(self.run_reports(T0 + timedelta(hours=1, minutes=1))["created"], 0)   # within grace
        self.assertEqual(self.run_reports(T0 + timedelta(hours=1, minutes=3))["created"], 1)
        rep = self.report(self.p1, T0)
        self.assertEqual((rep.window_start, rep.window_end), (T0, T0 + timedelta(hours=1)))
        s = json.loads(rep.summary_json)
        hr = s["measurements"]["heart_rate"]
        self.assertEqual(hr["readings"], 30)  # 10:30-10:59 only; 11:00 belongs to the next hour
        self.assertEqual((hr["summary"]["min"], hr["summary"]["max"], hr["summary"]["first"], hr["summary"]["last"]), (60, 89, 60, 89))
        self.assertEqual(hr["summary"]["trend"], "rose")
        self.assertEqual(rep.status, "partial")  # nothing 10:00-10:30
        self.assertEqual(s["data_quality"]["gaps_without_any_reading"][0]["minutes"], 30.0)

    def test_no_data_hour_says_so_and_invents_nothing(self):
        self.register()
        self.run_reports(T0 + timedelta(hours=2, minutes=5))
        rep = self.report(self.p1, T0)
        s = json.loads(rep.summary_json)
        self.assertEqual((rep.status, rep.measurement_count, s["measurements"]), ("no_data", 0, {}))
        self.assertIn("No wearable readings", s["data_quality"]["note"])

    def test_complete_hour_and_individual_readings_preserved(self):
        d = self.register()
        self.db.add_all([Observation(patient_id=self.p1.id, code="spo2", value_number=97, unit="%",
                                     observed_at=T0 + timedelta(minutes=m), source="simulated",
                                     recorded_by_user_id=self.pat1.id, device_id=d["id"]) for m in range(0, 60, 2)])
        self.db.commit()
        self.run_reports(T0 + timedelta(hours=1, minutes=5))
        rep = self.report(self.p1, T0)
        self.assertEqual(rep.status, "complete")
        detail = self.get(f"/patients/{self.p1.id}/hourly-reports/{rep.id}", "pat.1").json()
        self.assertEqual(len(detail["readings"]), 30)
        self.assertEqual(detail["summary"]["measurements"]["spo2"]["summary"]["trend"], "unchanged")

    def test_idempotent_and_restart_catch_up_without_duplicates(self):
        self.register()
        later = T0 + timedelta(hours=5, minutes=10)
        self.assertEqual(self.run_reports(later)["created"], 5)   # backend was "down": catches up on all 5 hours
        self.assertEqual(self.run_reports(later)["created"], 0)   # retry: nothing new
        self.assertEqual(self.db.scalar(select(func.count()).select_from(HourlyReport)), 5)

    def test_catch_up_is_bounded_per_run(self):
        self.register()
        far = T0 + timedelta(days=10)
        first = self.run_reports(far)["created"]
        self.assertEqual(first, reports.MAX_CATCH_UP)
        self.assertGreater(self.run_reports(far)["created"], 0)  # the rest on the next run

    def test_multiple_patients_are_reported_separately(self):
        d1 = self.register(serial="A-1")
        d2 = self.register(serial="B-1", login="pat.2", patient=self.p2)
        for d, pid, user, v in ((d1, self.p1.id, self.pat1.id, 70), (d2, self.p2.id, self.pat2.id, 110)):
            self.db.add(Observation(patient_id=pid, code="heart_rate", value_number=v, unit="bpm",
                                    observed_at=T0 + timedelta(minutes=10), source="simulated",
                                    recorded_by_user_id=user, device_id=d["id"]))
        self.db.commit()
        self.run_reports(T0 + timedelta(hours=1, minutes=5))
        s1 = json.loads(self.report(self.p1, T0).summary_json)
        s2 = json.loads(self.report(self.p2, T0).summary_json)
        self.assertEqual(s1["measurements"]["heart_rate"]["summary"]["max"], 70)
        self.assertEqual(s2["measurements"]["heart_rate"]["summary"]["max"], 110)

    def test_late_data_refreshes_the_right_report(self):
        d = self.register()
        self.run_reports(T0 + timedelta(hours=1, minutes=5))
        rep = self.report(self.p1, T0)
        self.assertEqual((rep.status, rep.revision), ("no_data", 1))
        self.db.add(Observation(patient_id=self.p1.id, code="heart_rate", value_number=80, unit="bpm",
                                observed_at=T0 + timedelta(minutes=15), recorded_at=T0 + timedelta(hours=1, minutes=30),
                                source="simulated", recorded_by_user_id=self.pat1.id, device_id=d["id"]))
        self.db.commit()
        stats = self.run_reports(T0 + timedelta(hours=2, minutes=5))
        self.assertEqual(stats["refreshed"], 1)
        rep = self.report(self.p1, T0)
        self.assertEqual((rep.status, rep.revision, rep.measurement_count), ("partial", 2, 1))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(HourlyReport).where(HourlyReport.window_start == T0)), 1)

    def test_medication_symptoms_and_device_events_included(self):
        d = self.register()
        m = self.post(f"/patients/{self.p1.id}/medications", "clin.a", {"name": "Testamine", "dose": "5 mg"}).json()
        self.post(f"/patients/{self.p1.id}/medications/{m['id']}/events", "pat.1",
                  {"event_type": "patient_reported_missed", "occurred_at": iso(T0 + timedelta(minutes=5))})
        self.post(f"/patients/{self.p1.id}/observations", "pat.1",
                  {"code": "symptom", "value_text": "Dizzy", "observed_at": iso(T0 + timedelta(minutes=7))})
        self.db.add(Observation(patient_id=self.p1.id, code="heart_rate", value_number=80, unit="bpm",
                                observed_at=T0 + timedelta(minutes=1), source="simulated",
                                recorded_by_user_id=self.pat1.id, device_id=d["id"]))
        self.db.commit()
        from thodar.models import DeviceEvent
        self.db.add(DeviceEvent(device_id=d["id"], patient_id=self.p1.id, event_type="disconnected",
                                occurred_at=T0 + timedelta(minutes=20)))
        self.db.commit()
        self.run_reports(T0 + timedelta(hours=1, minutes=5))
        s = json.loads(self.report(self.p1, T0).summary_json)
        self.assertEqual(s["medication_events"][0]["event_type"], "patient_reported_missed")
        self.assertEqual(s["medication_events"][0]["verification"], "unverified")
        self.assertEqual(s["patient_reported"][0]["value_text"], "Dizzy")
        self.assertEqual(s["data_quality"]["disconnection_count"], 1)

    def test_no_reports_before_registration_or_after_deregistration(self):
        d = self.register(at=T0 + timedelta(hours=2))
        dev = self.db.get(Device, d["id"])
        dev.status, dev.deregistered_at = "deregistered", T0 + timedelta(hours=4)
        self.db.commit()
        self.run_reports(T0 + timedelta(hours=8))
        starts = sorted(r.window_start for r in self.db.scalars(select(HourlyReport)))
        self.assertEqual(starts, [T0 + timedelta(hours=2), T0 + timedelta(hours=3)])

    def test_report_api_permissions(self):
        self.register()
        self.run_reports(T0 + timedelta(hours=1, minutes=5))
        self.assertEqual(self.get(f"/patients/{self.p1.id}/hourly-reports", "pat.1").json()["count"], 1)
        self.assertEqual(self.get(f"/patients/{self.p1.id}/hourly-reports", "clin.a").json()["count"], 1)
        self.assertEqual(self.get(f"/patients/{self.p1.id}/hourly-reports", "pat.2").status_code, 404)
        self.assertEqual(self.get(f"/patients/{self.p1.id}/hourly-reports", "clin.b").status_code, 404)
