import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from fastapi import HTTPException, Response

from app import auth, db, main, service


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.use_path(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        db.close()
        self.tmp.cleanup()

    def test_register_login_session(self):
        u = auth.register("Eng@Example.com", "correct horse", "Priya Sharma")
        self.assertEqual(u["email"], "eng@example.com")
        self.assertEqual(auth.login("eng@example.com", "correct horse")["id"], u["id"])
        tok = auth.create_session(u["id"])
        self.assertEqual(auth.user_for_token(tok)["name"], "Priya Sharma")
        auth.end_session(tok)
        self.assertIsNone(auth.user_for_token(tok))

    def test_rejects_bad_input(self):
        for args in [("nope", "longenough", "Al"), ("a@b.co", "short", "Al Bo"), ("a@b.co", "longenough", "")]:
            with self.assertRaises(auth.AuthError):
                auth.register(*args)

    def test_duplicate_and_wrong_password(self):
        auth.register("a@b.co", "longenough", "Al Bo")
        with self.assertRaises(auth.AuthError) as c:
            auth.register("A@B.co", "longenough", "Al Bo")
        self.assertEqual(c.exception.status, 409)
        with self.assertRaises(auth.AuthError) as c:
            auth.login("a@b.co", "wrongwrong")
        self.assertEqual(c.exception.status, 401)
        with self.assertRaises(auth.AuthError):
            auth.login("ghost@b.co", "longenough")

    def test_hash_is_salted(self):
        self.assertNotEqual(auth.hash_password("x" * 9), auth.hash_password("x" * 9))

    def test_jobs_are_private_per_user(self):
        a = auth.register("a@b.co", "longenough", "Al Bo")
        b = auth.register("c@d.co", "longenough", "Cy Di")
        db.job_create("j1", a["id"], ["x.pdf"])
        db.job_update("j1", status="done", result={"k": 1})
        self.assertEqual(db.job_get("j1", a["id"])["result"], {"k": 1})
        self.assertIsNone(db.job_get("j1", b["id"]))


class ServiceAndExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db.use_path(Path(self.tmp.name) / "web.db")

    def tearDown(self):
        db.close()
        self.tmp.cleanup()

    def test_demo_view_and_all_exports_including_pdf(self):
        raw = service.demo_result(["a.pdf"])
        v = service.to_view(raw)
        self.assertEqual(len(v["pumps"]), 2)
        job = {"id": "abcdef123456", "files": ["a.pdf"], "mode": "demo", "result": raw}
        for fmt in ("json", "csv", "xlsx", "pdf"):
            body, media, name = service.export(job, fmt)
            self.assertTrue(body and name.endswith(fmt))
        csv_text = service.export(job, "csv")[0].decode("utf-8-sig")
        self.assertIn("P-101A;P-101B", csv_text)

        pdf_bytes = service.export(job, "pdf")[0]
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf_doc:
            txt = "\n".join(p.get_text() for p in pdf_doc)
            self.assertIn("Raw Water Transfer Pump", txt)
            self.assertIn("NOT STATED IN TENDER", txt)

    def test_never_invents_values(self):
        v = service.to_view({"pumps": [{"pump_name": "X", "flow_rate_m3hr": "NOT STATED IN TENDER", "seal": "NOT STATED IN TENDER"}]})
        p = v["pumps"][0]
        self.assertIsNone(p["flow_m3hr"])
        self.assertIsNone(p["seal"])
        self.assertIsNone(p["head_m"])

    def test_json_export_preserves_database_schema(self):
        raw = {
            "schema_version": "1.1.0",
            "tender_title": "Test Water Tender",
            "part_a": {
                "pumps": [
                    {
                        "pump_name": "Clear Water Pump",
                        "flow_rate_m3hr": 300.0,
                        "head_m": 40.0,
                        "npsh_required_m": 4.2,
                        "efficiency_pct": 81.5,
                        "speed_rpm": 1480.0,
                        "liquid_temp_c": 32.0,
                        "moc": {"casing": "CI", "impeller": "SS316", "shaft": "SS410", "seal": "NOT STATED IN TENDER", "bearings": "Ball"},
                        "source_files": ["NIT.pdf"],
                    }
                ],
                "site": {},
                "other_equipment": [],
            },
            "part_b": {"conditions": [], "corrigenda": [], "alerts": []},
        }
        job = {"id": "dbtest123456", "files": ["NIT.pdf"], "mode": "offline", "result": raw}
        exported = json.loads(service.export(job, "json")[0].decode("utf-8"))
        self.assertEqual(exported["tender_id"], "dbtest123456")
        p0 = exported["part_a"]["pumps"][0]
        self.assertIsInstance(p0["moc"], dict)
        self.assertEqual(p0["moc"]["impeller"], "SS316")
        self.assertEqual(p0["moc"]["seal"], "NOT STATED IN TENDER")
        self.assertEqual(p0["npsh_required_m"], 4.2)
        self.assertEqual(p0["efficiency_pct"], 81.5)
        self.assertEqual(p0["speed_rpm"], 1480.0)
        self.assertEqual(p0["liquid_temp_c"], 32.0)

    def test_web_endpoints_auth_and_pdf_export(self):
        # 1. Landing page, signin page, and workspace exist cleanly
        home_resp = main.home()
        static_dir = Path(home_resp.path).parent
        self.assertIn("TenderFlow", Path(home_resp.path).read_text(encoding="utf-8"))
        signin_html = (static_dir / "signin.html").read_text(encoding="utf-8")
        self.assertIn("Sign in", signin_html)
        self.assertIn("return 'index.html'", signin_html)
        self.assertIn("Download PDF Report", (static_dir / "app.html").read_text(encoding="utf-8"))

        # 2. Unauthenticated requests reject with 401; register sets session cookie
        unauth_req = SimpleNamespace(cookies={}, url=SimpleNamespace(scheme="http"))
        self.assertIsNone(main.me(unauth_req)["user"])
        with self.assertRaises(HTTPException) as ctx:
            main.current_user(unauth_req)
        self.assertEqual(ctx.exception.status_code, 401)

        reg_resp = Response()
        reg_out = main.register(
            main.Creds(email="sales@pumpco.com", password="strong-password", name="Sales Eng"),
            unauth_req,
            reg_resp,
        )
        user = reg_out["user"]
        cookie_hdr = reg_resp.headers.get("set-cookie", "")
        self.assertIn(auth.COOKIE, cookie_hdr)
        token = cookie_hdr.split(f"{auth.COOKIE}=", 1)[1].split(";", 1)[0]
        auth_req = SimpleNamespace(cookies={auth.COOKIE: token}, url=SimpleNamespace(scheme="http"))
        self.assertEqual(main.current_user(auth_req)["id"], user["id"])

        # 3. Simulate worker + job read + PDF/XLSX/JSON/CSV download handlers
        pdf_path = Path(self.tmp.name) / "sample_nit.pdf"
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text(
            (40, 50),
            "MUNICIPAL PUMP SUPPLY TENDER\n"
            "Pump Type 1: Clear Water Pump, Tag: CW-101, Qty: 1W + 1S\n"
            "Rated Flow: 180 m3/hr, Total Dynamic Head: 35 m, Motor Rating: 37 kW\n"
            "Last date of submission: 20 Jan 2027\n"
            "Clause 4.1: EMD of Rs. 2,00,000/- mandatory or bid will be rejected.\n",
        )
        d.save(pdf_path)
        d.close()

        job_dir = Path(self.tmp.name) / "job_work"
        job_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pdf_path, job_dir / "sample_nit.pdf")
        job_id = "webtest12345"
        db.job_create(job_id, user["id"], ["sample_nit.pdf"])
        main._worker(job_id, job_dir, {})
        self.assertFalse(job_dir.exists())

        jr = main.job(job_id, user=user)
        self.assertEqual(jr["status"], "done")
        self.assertEqual(jr["result"]["pumps"][0]["flow_m3hr"], 180.0)

        for fmt, magic in (("pdf", b"%PDF-"), ("xlsx", b"PK"), ("json", b"{"), ("csv", b"\xef\xbb\xbf")):
            dl = main.download(job_id, fmt, user=user)
            self.assertEqual(dl.status_code, 200)
            self.assertTrue(dl.body.startswith(magic), f"Bad header for {fmt}")


if __name__ == "__main__":
    unittest.main()
