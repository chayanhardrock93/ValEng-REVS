import os
import tempfile
from fastapi.testclient import TestClient

# Use an isolated temporary SQLite DB for tests
_tmp_dir = tempfile.mkdtemp()
os.environ["VALUENEXUS_DB_PATH"] = os.path.join(_tmp_dir, "test_valuenexus.db")

from backend.main import app  # noqa: E402
from backend.engines import (  # noqa: E402
    normalize_land_to_sqft,
    compute_real_estate_waterfall,
    compute_cpwd_estimate,
    compute_bcc_stage,
    evaluate_is516_ndt,
    compute_sfa_dcf,
)
from backend.dsc_bridge import format_inr  # noqa: E402

client = TestClient(app)


def test_deterministic_engines():
    assert normalize_land_to_sqft(5, "KATTHA_BIHAR_PATNA") == 6806.25
    wf = compute_real_estate_waterfall(6806.25, 3200, 2400, 4500, 2100, 6)
    assert wf["total_fmv_inr"] > 0
    assert wf["realizable_value_inr"] == round(wf["total_fmv_inr"] * 0.90, 2)
    assert wf["distress_value_inr"] == round(wf["total_fmv_inr"] * 0.75, 2)

    cpwd = compute_cpwd_estimate(2500000, [{"qty": 100, "rate": 10000}])
    assert cpwd["vetting_status"] == "OVERRATED_TRIMMED"

    bcc = compute_bcc_stage(10000000, 100, 80, 35)
    assert bcc["weighted_physical_progress_pct"] == 71.5
    assert bcc["recommended_certificate"] == "BCC_FORMAT_2_SUPERSTRUCTURE"

    ndt = evaluate_is516_ndt([{"element_id": "C1", "upv_km_s": 4.1}])
    assert ndt["overall_structural_status"] == "SAFE_AND_FIT"

    dcf = compute_sfa_dcf([1000000, 1200000, 1400000], 12.0, 4.0, 2000000, 100000)
    assert dcf["enterprise_value_inr"] > dcf["equity_value_inr"]

    assert format_inr(1234567.5) == "Rs. 12,34,567.50"


def test_chinese_wall_and_loe_compliance_gate():
    # 1. Chinese Wall must block EPC conflict key
    conflict_res = client.post(
        "/api/v1/assignments",
        json={
            "borrower_name": "Conflict Corp",
            "khata_plot_key": "KHATA-104/PLOT-882",
            "loe_signed": True,
        },
    )
    assert conflict_res.status_code == 403
    assert "CHINESE WALL BLOCK" in conflict_res.json()["detail"]

    # 2. Valid assignment without LOE cannot be DSC-locked
    no_loe_res = client.post(
        "/api/v1/assignments",
        json={
            "borrower_name": "Magadh Agro",
            "khata_plot_key": "KHATA-218/PLOT-441",
            "loe_signed": False,
        },
    )
    assert no_loe_res.status_code == 200
    ref_no = no_loe_res.json()["ref_no"]

    lock_fail = client.post(f"/api/v1/assignments/{ref_no}/compliance-gate-and-lock")
    assert lock_fail.status_code == 400
    assert "IBBI Rule 8(3)" in lock_fail.json()["detail"]


def test_full_4_discipline_workflow_and_lock():
    res = client.post(
        "/api/v1/assignments",
        json={
            "borrower_name": "Patna Logistics Pvt Ltd",
            "khata_plot_key": "KHATA-99/PLOT-12",
            "loe_signed": True,
        },
    )
    assert res.status_code == 200
    ref_no = res.json()["ref_no"]

    # L&B
    r_lb = client.post(
        f"/api/v1/assignments/{ref_no}/compute-lb",
        json={
            "land_area": 5,
            "land_unit": "KATTHA_BIHAR_PATNA",
            "adopted_land_rate_sqft": 3200,
            "mvr_circle_rate_sqft": 2400,
            "bua_sqft": 4500,
            "replacement_rate_sqft": 2100,
            "building_age_yrs": 6,
        },
    )
    assert r_lb.status_code == 200
    assert "valuation_lb" in r_lb.json()["outputs"]

    # CPWD
    r_cpwd = client.post(
        f"/api/v1/assignments/{ref_no}/compute-cpwd",
        json={
            "borrower_claimed_inr": 2000000,
            "dsr_items": [{"description": "RCC", "unit": "Cu.m", "qty": 100, "rate": 8500}],
        },
    )
    assert r_cpwd.status_code == 200

    # BCC
    r_bcc = client.post(
        f"/api/v1/assignments/{ref_no}/compute-bcc",
        json={
            "sanctioned_estimate_inr": 15000000,
            "substructure_pct": 100,
            "superstructure_pct": 80,
            "finishing_mep_pct": 35,
        },
    )
    assert r_bcc.status_code == 200

    # NDT
    r_ndt = client.post(
        f"/api/v1/assignments/{ref_no}/compute-ndt",
        json={"readings": [{"element_id": "COL-1", "location": "B1", "upv_km_s": 4.2}]},
    )
    assert r_ndt.status_code == 200

    # Registry clip ingest
    r_clip = client.post(
        "/api/v1/ingest/registry-clip",
        json={
            "assignment_ref": ref_no,
            "sourceUrl": "https://enibandhan.bihar.gov.in/",
            "capturedAtUtc": "2026-11-29T15:30:00Z",
            "rawVisibleText": "MVR Rate Rs 2400/sqft",
        },
    )
    assert r_clip.status_code == 200
    assert r_clip.json()["total_clips"] == 1

    # Compliance Gate & DSC Lock
    r_lock = client.post(f"/api/v1/assignments/{ref_no}/compliance-gate-and-lock")
    assert r_lock.status_code == 200
    body = r_lock.json()
    assert body["status"] == "READY_FOR_USB_CLASS3_DSC_SIGNING"
    assert body["dsc_envelope"]["signature_standard"] == "PAdES-BES-SHA256"

    # Subsequent edit after DSC lock must be rejected (409)
    r_after = client.post(
        f"/api/v1/assignments/{ref_no}/compute-bcc",
        json={
            "sanctioned_estimate_inr": 15000000,
            "substructure_pct": 100,
            "superstructure_pct": 100,
            "finishing_mep_pct": 100,
        },
    )
    assert r_after.status_code == 409
