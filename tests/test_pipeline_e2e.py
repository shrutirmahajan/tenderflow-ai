"""End-to-end verification of SI normalization, multi-format ingestion, OCR repair, and audit rules."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import openpyxl
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from app import normalizer, service


class NormalizerTests(unittest.TestCase):
    def test_flow_conversions(self):
        self.assertEqual(normalizer.parse_flow("125 LPS")[0], 450.0)
        self.assertAlmostEqual(normalizer.parse_flow("12 MLD")[0], 500.0, places=2)
        self.assertAlmostEqual(normalizer.parse_flow("1000 USGPM")[0], 227.125, places=2)
        self.assertEqual(normalizer.parse_flow("250 cum/hr")[0], 250.0)
        self.assertEqual(normalizer.parse_flow("No flow here"), (None, None))

    def test_head_conversions_with_sg(self):
        self.assertAlmostEqual(normalizer.parse_head("4.2 kg/cm2", sg=1.0)[0], 42.0, places=1)
        self.assertAlmostEqual(normalizer.parse_head("100 MWC", sg=1.25)[0], 80.0, places=2)
        self.assertAlmostEqual(normalizer.parse_head("100 ft", sg=1.0)[0], 30.48, places=2)

    def test_unknown_density_preserves_pressure(self):
        self.assertEqual(normalizer.parse_head("4 bar"), (None, "4 bar"))
        self.assertEqual(normalizer.parse_head("30 mlc"), (30.0, "30 mlc"))
        self.assertEqual(normalizer.extract_rated_head("Head: 4 bar\nMotor: 30 kW"), (None, "4 bar"))

    def test_label_aware_head_avoids_levels_and_lengths(self):
        block = (
            "Sump Low Water Level: 98.5 m MSL\n"
            "Discharge Pipe Length: 120 m\n"
            "Total Dynamic Head: 38 m\n"
        )
        self.assertEqual(normalizer.extract_rated_head(block)[0], 38.0)

    def test_power_and_currency(self):
        self.assertAlmostEqual(normalizer.parse_power_kw("100 HP")[0], 74.57, places=2)
        self.assertEqual(normalizer.parse_inr("EMD: Rs. 12.5 Lakhs"), 1_250_000.0)
        self.assertEqual(normalizer.parse_inr("Estimated cost INR 4.5 Crores"), 45_000_000.0)


class PipelineE2ETests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_pdf(self, name: str, lines: list[str]) -> Path:
        p = self.tmp / name
        doc = pymupdf.open()
        page = doc.new_page()
        y = 60
        for ln in lines:
            page.insert_text((50, y), ln, fontsize=11)
            y += 18
        doc.save(p)
        doc.close()
        return p

    def test_unseen_multi_file_pack_offline(self):
        nit = self._make_pdf(
            "Tender_Main_Vol1.pdf",
            [
                "Supply and Installation of Pumping Machinery for Water Scheme",
                "Pump Type 1: Clear Water Transfer Pump, Data Sheet DS-101, Tag P-101A/B",
                "Quantity: 2W + 1S",
                "Flow: 125 LPS, Head: 4.2 kg/cm2, Motor: 55 kW, 415 V, 3 phase, Star-Delta",
                "Casing: Cast Iron, Impeller: SS316, Shaft: SS410, Standards: IS 1520, API 610",
                "Special requirement: Flameproof enclosure and witness test at works required.",
                "Pump Type 2: Chemical Dosing Pump, Tag D-201, Qty: 1W + 1S, Flow: 500 LPH, Head: 4 bar, Motor: 1.5 kW",
                "Clause 4.2: Mandatory site visit certificate signed by Engineer is required or bid will be rejected.",
                "Clause 5.1: EMD of Rs. 15 Lakhs must be paid online before due date 10 Jan 2027.",
                "Clause 9.1: Payment terms 70% on delivery, 20% on commissioning, 10% after performance test.",
            ],
        )

        corr = self._make_pdf(
            "Corrigendum_02.pdf",
            [
                "CORRIGENDUM-02 TO TENDER",
                "Instead of 10 Jan 2027, read as 28 Jan 2027 for bid due date.",
                "For P-101A/B motor rating instead of 55 kW, revised to 75 kW.",
            ],
        )

        ref_pdf = self._make_pdf(
            "Existing_Pumps.pdf",
            [
                "FOR REFERENCE ONLY - EXISTING PUMP INSTALLATION",
                "Legacy Sump Pump Tag OLD-01, 200 m3/hr, 20 m, 22 kW",
            ],
        )

        boq_path = self.tmp / "Price_Schedule_BOQ.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "BOQ_Active"
        ws.append(["Item", "Qty", "Flow", "Head", "Motor"])
        ws.append(["Clear Water Transfer Pump P-101A/B", "2W + 1S", "125 LPS", "42 m", "55 kW"])
        ws.append(["Butterfly Valve DN400", "6 Nos", "", "", ""])
        ws.append(["EOT Crane 10 Ton", "1 No", "", "", ""])
        ws_draft = wb.create_sheet("Rev0_draft")
        ws_draft.append(["SUPERSEDED DO NOT USE"])
        ws_draft.append(["Draft Pump 999 LPS"])
        wb.save(boq_path)
        wb.close()

        rwq_path = self.tmp / "Water_Quality_Report.xlsx"
        wb2 = openpyxl.Workbook()
        ws2 = wb2.active
        ws2.append(["Parameter", "Value"])
        ws2.append(["Liquid handled", "Clear river water"])
        ws2.append(["Specific Gravity", "1.02"])
        ws2.append(["pH", "7.4"])
        wb2.save(rwq_path)
        wb2.close()

        scan_path = self.tmp / "Drawing_Scan_180.png"
        im = Image.new("RGB", (900, 360), "white")
        dr = ImageDraw.Draw(im)
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 28) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf").exists() else ImageFont.load_default(size=28)
        dr.text((40, 60), "PUMP HOUSE HYDRAULIC DRAWING", fill="black", font=font)
        dr.text((40, 120), "Sump Low Level: 102.5 m MSL", fill="black", font=font)
        im.rotate(180).save(scan_path)

        paths = [nit, corr, ref_pdf, boq_path, rwq_path, scan_path]
        raw, mode = service.run_extraction(paths, {}, lambda _s, _p: None)
        self.assertEqual(mode, "offline")

        view = service.to_view(raw)
        names = [p["name"] for p in view["pumps"]]
        self.assertTrue(any("Clear Water" in n for n in names))
        self.assertTrue(any("Dosing" in n for n in names))
        self.assertFalse(any("Legacy" in p["name"] or "OLD-01" in str(p["tags"]) for p in view["pumps"]))

        p1 = next(p for p in view["pumps"] if "Clear Water" in p["name"])
        self.assertEqual(p1["flow_m3hr"], 450.0)
        self.assertEqual(p1["motor_rating_kw"], 75.0)
        self.assertIsNone(p1["seal"])
        self.assertIn("IS 1520", p1["standards"])
        self.assertTrue(any("flameproof" in s.lower() for s in p1["special_requirements"]))
        self.assertEqual(view["bid_due_date"], "28 Jan 2027")

        other_names = " ".join(o["name"] for o in view["other_equipment"]).lower()
        self.assertIn("butterfly valve", other_names)
        self.assertIn("eot crane", other_names)

        self.assertTrue(any("Rev0_draft" in q for q in view["quarantined_sheets"]))
        self.assertTrue(any("conflict" in a["title"].lower() for a in view["alerts"]))
        self.assertTrue(any(c["severity"] == "critical" for c in view["conditions"]))

        job = {"id": "test12345678", "files": [p.name for p in paths], "mode": mode, "result": raw}
        for fmt in ("xlsx", "json", "csv", "pdf"):
            body, _, fname = service.export(job, fmt)
            self.assertTrue(len(body) > 100 and fname.endswith(fmt))

    def test_unseen_header_only_boq_and_axial_slurry_pumps(self):
        nit = self.tmp / "Unseen_Scope_NIT.pdf"
        doc = pymupdf.open()
        p = doc.new_page()
        p.insert_text(
            (40, 50),
            "TENDER FOR PUMPING MACHINERY AT RIVER INTAKE\n"
            "1. Axial Flow Pump - AFP-01: Refer Pump Schedule BOQ. Fluid: As per Annexure-B.\n"
            "Standards: IS 1520, HI 9.8.\n"
            "Clause 9.1 CRITICAL: OEM Authorization Certificate mandatory or bid will be rejected.",
            fontsize=10,
        )
        doc.save(nit)
        doc.close()

        boq = self.tmp / "Pump_Schedule_BOQ.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Pump Schedule"
        ws.append(["Sr", "Description", "Tag", "Qty (W+S)", "Capacity (USGPM)", "Total Head (ft)", "Motor (HP)", "MOC Casing", "Impeller", "Liquid"])
        ws.append([1, "Axial Flow Pump - AFP-01", "AFP-01", "2W + 1S", 1980, 46, 40, "CF8M", "CF8M", "As per Annexure-B"])
        ws.append([2, "Slurry Transfer Pump", "SLP-01", "1W + 1S", 350, 30, 30, "Ni-Hard", "High Chrome", "Effluent Slurry"])
        ws.append([3, "Screw Pump", "SCP-01", "1W", 120, 18, 15, "CI FG 260", "SS316", "Sludge"])
        ws.append([4, "Butterfly Valve", "BV-01", "2 Nos", "-", "-", "-", "CI", "SS", "Water"])
        wb.save(boq)

        annex = self.tmp / "Annexure_B_Water_Quality.pdf"
        adoc = pymupdf.open()
        ap = adoc.new_page()
        ap.insert_text(
            (40, 50),
            "ANNEXURE-B RAW WATER ANALYSIS REPORT\n"
            "Fluid handled: River water with silt\n"
            "pH: 7.4 | Turbidity: 140 NTU | Total Suspended Solids: 195 ppm | Specific Gravity: 1.0",
            fontsize=10,
        )
        adoc.save(annex)
        adoc.close()

        raw, mode = service.run_extraction([nit, boq, annex], {}, lambda _s, _p: None)
        self.assertEqual(mode, "offline")
        view = service.to_view(raw)

        names = [x["name"] for x in view["pumps"]]
        axial_matches = [x for x in view["pumps"] if "axial" in x["name"].lower()]
        self.assertEqual(len(axial_matches), 1)
        self.assertTrue(any("slurry" in n.lower() for n in names))
        self.assertTrue(any("screw" in n.lower() for n in names))

        ax = axial_matches[0]
        self.assertAlmostEqual(ax["flow_m3hr"], round(1980 * 0.2271247, 3), places=2)
        self.assertAlmostEqual(ax["head_m"], round(46 * 0.3048, 3), places=2)
        self.assertAlmostEqual(ax["motor_rating_kw"], round(40 * 0.7457, 3), places=2)
        self.assertEqual(ax["qty_working"], 2)
        self.assertEqual(ax["qty_standby"], 1)
        self.assertIn("river water", ax["liquid_handled"].lower())
        slurry = next(p for p in raw["part_a"]["pumps"] if "slurry" in p["pump_name"].lower())
        self.assertIsNone(slurry["specific_gravity"])

        other_names = " ".join(o["name"] for o in view["other_equipment"]).lower()
        self.assertIn("butterfly valve", other_names)

    def test_realistic_wrapped_nit_vertical_table_and_mixed_scan(self):
        # 1. NIT mentioning "existing pump house" in narrative + wrapped clauses + multi-line spec
        nit_doc = pymupdf.open()
        p1 = nit_doc.new_page()
        p1.insert_text(
            (40, 50),
            "MUNICIPAL WATER SUPPLY PROJECT - NIT NO. 42/2026\n"
            "1. Project Background:\n"
            "The proposed works include augmentation of the existing pump house and replacement of old\n"
            "pumping machinery with new energy efficient pumping sets.\n"
            "2. Bid Schedule & Deposits:\n"
            "Last date of online bid submission: 22 Dec 2026 up to 17:00 hrs.\n"
            "Cost of Tender Document (Tender Fee): Rs. 15,000/- non-refundable.\n"
            "Earnest Money Deposit (EMD): The bidder shall furnish an EMD of\n"
            "Rs. 8,50,000/- via e-BG or NEFT failing which the bid will be rejected.\n"
            "Pre-bid meeting: 10 Dec 2026 at 11:00 AM in Chief Engineer office.\n"
            "3. Eligibility & Documents to Submit:\n"
            "Bidder must have average annual turnover of Rs. 12 Crore in last 3 financial years.\n"
            "Bidder shall submit audited balance sheets, PAN, GST registration, and OEM test certificates.\n"
            "Power of Attorney on Rs. 500 stamp paper must be uploaded in Cover-I.\n"
            "4. Commercial Terms:\n"
            "Completion period: 9 months from date of Letter of Award (LOA).\n"
            "Security Deposit / Retention: 5% of contract value deducted from running bills.\n"
            "Prices shall remain firm; no price escalation payable.\n",
        )
        p2 = nit_doc.new_page()
        p2.insert_text(
            (40, 50),
            "SECTION V - TECHNICAL DATA SHEET\n"
            "3.1 Raw Water Intake Pumps (Tag: P-101A, P-101B, P-101C)\n"
            "Type: Vertical Turbine Pump\n"
            "Qty: 2 Working and 1 Standby\n"
            "Sump Low Water Level: 98.5 m MSL\n"
            "Discharge Pipe Length: 120 m\n"
            "Rated Flow: 650 m3/hr\n"
            "Total Dynamic Head: 38 m\n"
            "NPSH Required: 4.5 m\n"
            "Speed: 1480 rpm\n"
            "Efficiency at duty point: 82%\n"
            "Liquid Temperature: 35 C\n"
            "Motor Rating: 110 kW, 415 V, 3 Phase, 50 Hz, Soft Starter\n"
            "MOC:\n"
            "Casing - Cast Iron FG260\n"
            "Impeller - Bronze LTB2\n"
            "Pump Shaft - SS 410\n"
            "Shaft Seal - Gland Packing\n"
            "Bearings - Cutless Rubber\n"
            "Applicable Standards: IS 1710, HI 2.3\n"
            "Approved Makes: Kirloskar, KSB, Flowmore, Sulzer\n",
        )
        nit_path = self.tmp / "Main_NIT_Document.pdf"
        nit_doc.save(nit_path)
        nit_doc.close()

        # 2. Vertical PDF data sheet with explicit header row & split working/standby rows
        ds_doc = pymupdf.open()
        dp = ds_doc.new_page()
        dp.insert_text((40, 40), "DATA SHEET DS-02: BACKWASH WATER PUMP")
        rows = [
            ["Parameter", "Requirement", "Unit"],
            ["Equipment Tag", "BW-201A / BW-201B", "-"],
            ["No. of Working Pumps", "1", "No"],
            ["No. of Standby Pumps", "1", "No"],
            ["Capacity", "240", "m3/hr"],
            ["Total Head", "22", "m"],
            ["Motor Power", "30", "kW"],
        ]
        y0 = 70
        for r_i, row in enumerate(rows):
            for c_i, cell in enumerate(row):
                x = 40 + c_i * 170
                dp.draw_rect(pymupdf.Rect(x, y0 + r_i * 22, x + 170, y0 + (r_i + 1) * 22))
                dp.insert_text((x + 5, y0 + r_i * 22 + 15), cell, fontsize=10)
        ds_path = self.tmp / "Annexure_DS02.pdf"
        ds_doc.save(ds_path)
        ds_doc.close()

        # 3. Mixed Excel workbook: active BOQ sheet + reference-only sheet
        boq = self.tmp / "BOQ_and_Ref.xlsx"
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "New_Pumps_BOQ"
        ws1.append(["Sl", "Equipment Description", "Qty", "Capacity", "Head", "Motor"])
        ws1.append([1, "Clear Water Booster Pump", "2W + 1S", "300 m3/hr", "50 m", "40 kW"])
        ws2 = wb.create_sheet("Existing_Pumps_Ref")
        ws2.append(["FOR REFERENCE ONLY - EXISTING PUMPS"])
        ws2.append(["Old Pump", "100 m3/hr", "20 m"])
        wb.save(boq)
        wb.close()

        # 4. Mixed PDF page (digital header >= 40 chars + embedded scanned image)
        im = Image.new("RGB", (900, 260), "white")
        dr = ImageDraw.Draw(im)
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 24) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf").exists() else ImageFont.load_default(size=24)
        dr.text((30, 30), "Sludge Recirculation Pump Tag SR-501", fill="black", font=font)
        dr.text((30, 90), "Qty: 1W + 1S, Flow: 90 m3/hr, Total Head: 15 m, Motor: 11 kW", fill="black", font=font)
        img_scan = self.tmp / "scan_embed.png"
        im.save(img_scan)

        mixed_pdf = self.tmp / "Mixed_Scanned_Annexure.pdf"
        mdoc = pymupdf.open()
        mp = mdoc.new_page()
        mp.insert_text((40, 30), "MUNICIPAL CORPORATION - ANNEXURE C PAGE 1 OF 1", fontsize=10)
        mp.insert_image(pymupdf.Rect(40, 60, 540, 220), filename=str(img_scan))
        mdoc.save(mixed_pdf)
        mdoc.close()

        raw, _ = service.run_extraction([nit_path, ds_path, boq, mixed_pdf], {}, lambda _s, _p: None)

        # NIT must NOT be wrongly marked as reference-only; only the Excel reference sheet is isolated
        self.assertEqual(raw["reference_only_files"], [])
        self.assertIn("BOQ_and_Ref.xlsx :: Existing_Pumps_Ref", raw["reference_only_sheets"])

        # Base bid date, pre-bid date, EMD, tender fee extracted accurately across wrapped lines
        self.assertEqual(raw["part_b"]["bid_due_date"], "22 Dec 2026")
        self.assertEqual(raw["part_b"]["pre_bid_date"], "10 Dec 2026")
        self.assertEqual(raw["part_b"]["emd_inr"], 850000.0)
        self.assertEqual(raw["part_b"]["tender_fee_inr"], 15000.0)

        pumps = raw["part_a"]["pumps"]
        self.assertEqual(len(pumps), 4)

        raw_intake = next(p for p in pumps if "Raw Water Intake" in p["pump_name"])
        self.assertEqual(raw_intake["pump_type"], "Vertical Turbine")
        self.assertEqual(raw_intake["tag_nos"], ["P-101A", "P-101B", "P-101C"])
        self.assertEqual((raw_intake["qty_working"], raw_intake["qty_standby"], raw_intake["qty_total"]), (2, 1, 3))
        self.assertEqual(raw_intake["flow_rate_m3hr"], 650.0)
        self.assertEqual(raw_intake["head_m"], 38.0)  # Must NOT grab 98.5 m sump level!
        self.assertEqual(raw_intake["motor_rating_kw"], 110.0)
        self.assertEqual(raw_intake["npsh_required_m"], 4.5)
        self.assertEqual(raw_intake["efficiency_pct"], 82.0)
        self.assertEqual(raw_intake["liquid_temp_c"], 35.0)
        self.assertIn("IS 1710", raw_intake["applicable_standards"])
        self.assertIn("Kirloskar", raw_intake["approved_makes"])

        bw = next(p for p in pumps if "Backwash" in p["pump_name"])
        self.assertEqual(bw["data_sheet_ref"], "DS-02")
        self.assertEqual((bw["qty_working"], bw["qty_standby"]), (1, 1))
        self.assertEqual((bw["flow_rate_m3hr"], bw["head_m"], bw["motor_rating_kw"]), (240.0, 22.0, 30.0))

        booster = next(p for p in pumps if "Booster" in p["pump_name"])
        self.assertEqual((booster["flow_rate_m3hr"], booster["head_m"], booster["motor_rating_kw"]), (300.0, 50.0, 40.0))

        # Mixed digital-header + image PDF page must have been OCR'd
        self.assertTrue(any("Sludge" in p["pump_name"] or "SR-501" in str(p["tag_nos"]) for p in pumps))

        # Undersized motor check triggered on Booster (300 m3/hr @ 50 m needs ~58 kW > 40 kW)
        self.assertTrue(any("undersized" in a["title"].lower() for a in raw["part_b"]["alerts"]))

        # Wrapped Part B conditions captured cleanly without MOC leakage
        cond_texts = " || ".join(c["text"] for c in raw["part_b"]["conditions"])
        self.assertIn("8,50,000", cond_texts)
        self.assertIn("12 Crore", cond_texts)
        self.assertIn("Power of Attorney", cond_texts)
        self.assertIn("Completion period", cond_texts)
        self.assertNotIn("Shaft Seal - Gland Packing", cond_texts)


if __name__ == "__main__":
    unittest.main()
