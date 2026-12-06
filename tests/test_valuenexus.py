import os
import tempfile
from fastapi.testclient import TestClient

_tmp_dir = tempfile.mkdtemp()
os.environ["VALUENEXUS_DB_PATH"] = os.path.join(_tmp_dir, "test_valuenexus_v24.db")

from backend.main import app  # noqa: E402
from backend.engines import (  # noqa: E402
    normalize_land_to_sqft,
    compute_real_estate_waterfall,
    compute_cpwd_estimate,
    compute_bcc_stage,
    evaluate_is516_ndt,
)
from backend.dsc_bridge import format_inr  # noqa: E402

client = TestClient(app)


def test_v24_bihar_jharkhand_units_and_engines():
    assert normalize_land_to_sqft(5, "KATTHA_BIHAR_PATNA") == 6806.25
    assert normalize_land_to_sqft(1, "KATTHA_TIRHUT_MITHILA") == 1742.40
    assert normalize_land_to_sqft(2, "KATTHA_CHOTANAGPUR_RANCHI") == 1440.00
    assert normalize_land_to_sqft(1, "CUSTOM_LAGGI", custom_laggi_hath=5.5) == 1361.25

    wf = compute_real_estate_waterfall(
        land_area_sqft=13068.0,
        adopted_land_rate_sqft=2066.12,
        mvr_circle_rate_sqft=229.57,
        bua_sqft=0,
        replacement_rate_sqft=2100,
        building_age_yrs=0,
        part_d_amenities_inr=250000.0,
        part_e_services_inr=150000.0,
        realizable_factor=0.90,
        distress_factor=0.80,
        asset_cap_inr=500_000_000.0,
    )
    assert wf["mvr_audit_defense_required"] is True
    assert wf["cap_exceeded_warning"] is False
    assert wf["part_d_amenities_inr"] == 250000.0
    assert wf["part_e_services_inr"] == 150000.0
    assert wf["realizable_value_inr"] == round(wf["total_fmv_inr"] * 0.90, 2)
    assert wf["distress_value_inr"] == round(wf["total_fmv_inr"] * 0.80, 2)

    cpwd = compute_cpwd_estimate(2500000, [{"qty": 100, "rate": 10000}])
    assert cpwd["vetting_status"] == "INFLATED CLAIM"

    bcc = compute_bcc_stage(10000000, 100, 80, 35)
    assert bcc["weighted_physical_progress_pct"] == 71.5
    assert bcc["recommended_certificate"] == "BCC_FORMAT_2_SUPERSTRUCTURE"

    ndt = evaluate_is516_ndt([{"element_id": "C1", "upv_km_s": 4.1}])
    assert ndt["overall_structural_status"] == "SAFE_AND_FIT"

    assert format_inr(1234567.5) == "Rs. 12,34,567.50"


def test_jharkhand_cnt_spt_title_engine():
    # 1. CNT Act Sec. 46 -> Distress = 0%
    res = client.post(
        "/api/v1/assignments",
        json={
            "bank_or_client": "HDR-CBI-CATB",
            "borrower_name": "Ranchi CNT Test",
            "khata_plot_key": "JH-KHATA-12/PLOT-9",
            "loe_signed": True,
        },
    )
    ref_cnt = res.json()["ref_no"]
    r_cnt = client.post(
        f"/api/v1/assignments/{ref_cnt}/compute-lb",
        json={
            "state": "JHARKHAND",
            "jharkhand_tenure": "CNT_ACT_SEC46",
            "land_area": 10,
            "land_unit": "KATTHA_CHOTANAGPUR_RANCHI",
            "adopted_land_rate_sqft": 1500,
            "mvr_circle_rate_sqft": 1200,
            "bua_sqft": 0,
            "replacement_rate_sqft": 2000,
            "building_age_yrs": 0,
        },
    )
    assert r_cnt.status_code == 200
    lb = r_cnt.json()["outputs"]["valuation_lb"]
    assert lb["tenure_status"] == "RESTRICTED"
    assert lb["distress_value_inr"] == 0.0

    # 2. Gairmazrua Aam / Forest -> FMV = 0 & DSC lock blocked
    res_f = client.post(
        "/api/v1/assignments",
        json={
            "bank_or_client": "HDR-CBI-CATB",
            "borrower_name": "Forest Block Test",
            "khata_plot_key": "JH-KHATA-99/PLOT-1",
            "loe_signed": True,
        },
    )
    ref_f = res_f.json()["ref_no"]
    r_f = client.post(
        f"/api/v1/assignments/{ref_f}/compute-lb",
        json={
            "state": "JHARKHAND",
            "jharkhand_tenure": "GAIRMAZRUA_AAM_FOREST",
            "land_area": 5,
            "land_unit": "DECIMAL_BIHAR",
            "adopted_land_rate_sqft": 1000,
            "mvr_circle_rate_sqft": 800,
            "bua_sqft": 0,
            "replacement_rate_sqft": 2000,
            "building_age_yrs": 0,
        },
    )
    assert r_f.json()["outputs"]["valuation_lb"]["total_fmv_inr"] == 0.0
    lock_f = client.post(f"/api/v1/assignments/{ref_f}/compliance-gate-and-lock")
    assert lock_f.status_code == 400
    assert "VALUATION GATE BLOCK" in lock_f.json()["detail"]


def test_mvr_audit_defense_dsc_gate():
    res = client.post(
        "/api/v1/assignments",
        json={
            "bank_or_client": "HDR-CBI-CATB",
            "borrower_name": "MVR Gate Test",
            "khata_plot_key": "KHATA-55/PLOT-88",
            "loe_signed": True,
        },
    )
    ref_no = res.json()["ref_no"]

    # Adopted 3000 > 1.5 * MVR 500 -> requires 3 witnesses + comps
    client.post(
        f"/api/v1/assignments/{ref_no}/compute-lb",
        json={
            "land_area": 10,
            "land_unit": "DECIMAL_BIHAR",
            "adopted_land_rate_sqft": 3000,
            "mvr_circle_rate_sqft": 500,
            "bua_sqft": 0,
            "replacement_rate_sqft": 2000,
            "building_age_yrs": 0,
            "mvr_audit_defense": {"witness_1": "Ram", "witness_2": "", "witness_3": "", "portal_comps": ""},
        },
    )
    lock_fail = client.post(f"/api/v1/assignments/{ref_no}/compliance-gate-and-lock")
    assert lock_fail.status_code == 400
    assert "MVR AUDIT DEFENSE BLOCK" in lock_fail.json()["detail"]

    # Fill all 3 witnesses + comps -> DSC lock succeeds
    client.post(
        f"/api/v1/assignments/{ref_no}/compute-lb",
        json={
            "land_area": 10,
            "land_unit": "DECIMAL_BIHAR",
            "adopted_land_rate_sqft": 3000,
            "mvr_circle_rate_sqft": 500,
            "bua_sqft": 0,
            "replacement_rate_sqft": 2000,
            "building_age_yrs": 0,
            "mvr_audit_defense": {
                "witness_1": "Ram 9835011111",
                "witness_2": "Shyam 9431222222",
                "witness_3": "Mohan 9934033333",
                "portal_comps": "99acres #123",
            },
        },
    )
    lock_ok = client.post(f"/api/v1/assignments/{ref_no}/compliance-gate-and-lock")
    assert lock_ok.status_code == 200
    assert lock_ok.json()["status"] == "READY_FOR_USB_CLASS3_DSC_SIGNING"
    assert lock_ok.json()["audit_hash_id"].startswith("VALENG-SHA256-")


def test_valeng_rev_iba_least_area_floors_and_dual_tier():
    res = client.post(
        "/api/v1/assignments",
        json={
            "bank_or_client": "HDR-CBI-CATB",
            "borrower_name": "ValEng REV Dual-Tier Test",
            "khata_plot_key": "RNC-KHATA-14/PLOT-2",
            "loe_signed": True,
        },
    )
    ref_no = res.json()["ref_no"]

    # Deed 2400 vs Actual 2350 -> Adopts 2350; Floor-wise DRC; FMV > 5 Cr Dual-Tier
    r_lb = client.post(
        f"/api/v1/assignments/{ref_no}/compute-lb",
        json={
            "land_area": 2400,
            "actual_land_area": 2350,
            "land_unit": "SQFT",
            "adopted_land_rate_sqft": 25000,
            "mvr_circle_rate_sqft": 18000,
            "bua_sqft": 0,
            "replacement_rate_sqft": 0,
            "building_age_yrs": 0,
            "floors": [
                {"name": "Ground Floor", "area_sqft": 1450, "repl_rate": 1800, "age_yrs": 6, "total_life_yrs": 60},
                {"name": "First Floor", "area_sqft": 1450, "repl_rate": 1750, "age_yrs": 6, "total_life_yrs": 60},
            ],
            "part_d_amenities_inr": 185000,
            "part_e_services_inr": 145000,
        },
    )
    assert r_lb.status_code == 200
    lb = r_lb.json()["outputs"]["valuation_lb"]
    assert lb["deed_land_sqft"] == 2400.0
    assert lb["actual_land_sqft"] == 2350.0
    assert lb["adopted_land_sqft"] == 2350.0
    assert len(lb["computed_floors"]) == 2
    assert lb["high_value_dual_tier"] is True
    assert lb["guideline_variance_20pct_required"] is True


def test_bank_profile_haircuts_and_category_cap():
    res = client.post(
        "/api/v1/assignments",
        json={
            "bank_or_client": "HDR-CNB-CATD",
            "borrower_name": "Canara Over-Cap Test",
            "khata_plot_key": "KHATA-10/PLOT-20",
            "loe_signed": True,
        },
    )
    assert res.status_code == 200
    ref_no = res.json()["ref_no"]

    r_lb = client.post(
        f"/api/v1/assignments/{ref_no}/compute-lb",
        json={
            "land_area": 30000,
            "land_unit": "SQFT",
            "adopted_land_rate_sqft": 2000,
            "mvr_circle_rate_sqft": 1800,
            "bua_sqft": 0,
            "replacement_rate_sqft": 2100,
            "building_age_yrs": 0,
        },
    )
    assert r_lb.status_code == 200
    lb = r_lb.json()["outputs"]["valuation_lb"]
    assert lb["distress_pct_used"] == 75.0
    assert lb["cap_exceeded_warning"] is True
    assert lb["mvr_audit_defense_required"] is False

    openapi_paths = client.get("/openapi.json").json()["paths"]
    assert not any("compute-sfa" in p for p in openapi_paths)


def test_chinese_wall_and_loe_compliance_gate():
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

    no_loe_res = client.post(
        "/api/v1/assignments",
        json={
            "borrower_name": "Magadh Agro",
            "khata_plot_key": "KHATA-218/PLOT-441",
            "loe_signed": False,
        },
    )
    ref_no = no_loe_res.json()["ref_no"]
    lock_fail = client.post(f"/api/v1/assignments/{ref_no}/compliance-gate-and-lock")
    assert lock_fail.status_code == 400
    assert "IBBI Rule 8(3)" in lock_fail.json()["detail"]
