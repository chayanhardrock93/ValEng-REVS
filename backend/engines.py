"""
ValueNexus Pro V2.0 — Deterministic Immovable Property & Engineering Math Kernel
Strictly Land & Building (IVS 400), Bihar Regional Land Units, CPWD PAR/DSR Cost Vetting,
BCC 1-3 Stage Certification, and IS-516 Structural NDT.
Zero-LLM Arithmetic Mandate: 100% of calculations execute in auditable Python functions.
"""

from typing import List, Dict, Optional

STATE_LAND_TO_SQFT: Dict[str, float] = {
    "SQFT": 1.0,
    "SQM": 10.7639,
    "DECIMAL_BIHAR": 435.60,
    "KATTHA_BIHAR_PATNA": 1361.25,     # 5.5 Hath Laggi (Patna, Gaya, Nalanda, Jehanabad, Aurangabad)
    "KATTHA_TIRHUT_MITHILA": 1742.40,  # 6.25 Hath Laggi (Muzaffarpur, Darbhanga, Samastipur, Madhubani)
    "DHUR_BIHAR_PATNA": 68.0625,       # 1/20th of Patna Kattha
    "GUNTHA_MH_KA": 1089.0,
    "CENT_SOUTH": 435.60,
    "KANAL_NORTH": 5445.0,
    "MARLA_NORTH": 272.25,
}


def normalize_land_to_sqft(
    area: float,
    unit: str,
    custom_laggi_hath: Optional[float] = None,
) -> float:
    """Convert regional Indian land units (or Custom Laggi in Hath) to standard square feet."""
    unit_key = unit.upper()
    if unit_key == "CUSTOM_LAGGI":
        if not custom_laggi_hath or custom_laggi_hath <= 0:
            raise ValueError("custom_laggi_hath must be > 0 when unit is CUSTOM_LAGGI")
        kattha_sqft = 20.0 * ((1.5 * custom_laggi_hath) ** 2)
        return round(area * kattha_sqft, 2)
    factor = STATE_LAND_TO_SQFT.get(unit_key, 1.0)
    return round(area * factor, 2)


def compute_real_estate_waterfall(
    land_area_sqft: float,
    adopted_land_rate_sqft: float,
    mvr_circle_rate_sqft: float,
    bua_sqft: float,
    replacement_rate_sqft: float,
    building_age_yrs: int,
    total_life_yrs: int = 60,
    salvage_pct: float = 10.0,
    realizable_factor: Optional[float] = 0.90,
    distress_factor: Optional[float] = 0.80,
    govt_building_value_inr: float = 0.0,
    cii_base: float = 100.0,
    cii_target: float = 363.0,
    asset_cap_inr: Optional[float] = None,
) -> Dict:
    """Compute Land & Building IVS 400 valuation waterfall, MVR Audit Defense flag, and Category Cap check."""
    land_fmv = land_area_sqft * adopted_land_rate_sqft
    mvr_value = (land_area_sqft * mvr_circle_rate_sqft) + govt_building_value_inr
    rcn = bua_sqft * replacement_rate_sqft
    depreciable_ratio = (100.0 - salvage_pct) / 100.0
    depreciation_pct = min(
        90.0, round((building_age_yrs / max(1, total_life_yrs)) * depreciable_ratio * 100.0, 2)
    )
    drc_building = rcn * (1.0 - (depreciation_pct / 100.0))

    total_fmv = round(land_fmv + drc_building, 2)
    realizable_val = round(total_fmv * realizable_factor, 2) if realizable_factor is not None else None
    distress_val = round(total_fmv * distress_factor, 2) if distress_factor is not None else None
    indexed_tax_val = round(total_fmv * (cii_target / max(1.0, cii_base)), 2)

    mvr_spread_ratio = (
        round(adopted_land_rate_sqft / mvr_circle_rate_sqft, 2)
        if mvr_circle_rate_sqft > 0
        else 0.0
    )
    mvr_audit_defense_required = mvr_circle_rate_sqft > 0 and adopted_land_rate_sqft > (1.5 * mvr_circle_rate_sqft)
    cap_exceeded = asset_cap_inr is not None and total_fmv > asset_cap_inr

    return {
        "land_fmv_inr": round(land_fmv, 2),
        "mvr_circle_value_inr": round(mvr_value, 2),
        "building_rcn_inr": round(rcn, 2),
        "depreciation_pct": depreciation_pct,
        "building_drc_inr": round(drc_building, 2),
        "total_fmv_inr": total_fmv,
        "realizable_value_inr": realizable_val,
        "distress_value_inr": distress_val,
        "insurable_value_inr": round(rcn, 2),
        "indexed_it_sec514_val_inr": indexed_tax_val,
        "mvr_spread_ratio": mvr_spread_ratio,
        "mvr_audit_defense_required": mvr_audit_defense_required,
        "asset_cap_inr": asset_cap_inr,
        "cap_exceeded_warning": cap_exceeded,
    }


def compute_cpwd_estimate(
    borrower_claimed_inr: float,
    dsr_items: List[Dict],
    cpwd_cost_index_pct: float = 8.5,
    contingencies_pct: float = 3.0,
) -> Dict:
    """Vet borrower construction estimate against CPWD DSR items, Cost Index, and contingencies."""
    base_dsr_total = sum(round(item["qty"] * item["rate"], 2) for item in dsr_items)
    index_addition = round(base_dsr_total * (cpwd_cost_index_pct / 100.0), 2)
    sub_total = base_dsr_total + index_addition
    contingencies = round(sub_total * (contingencies_pct / 100.0), 2)
    vetted_total = round(sub_total + contingencies, 2)
    variance_pct = round(
        ((borrower_claimed_inr - vetted_total) / max(1.0, vetted_total)) * 100.0, 2
    )

    return {
        "base_dsr_total_inr": round(base_dsr_total, 2),
        "cost_index_addition_inr": index_addition,
        "contingencies_inr": contingencies,
        "vetted_cpwd_cost_inr": vetted_total,
        "borrower_claimed_inr": round(borrower_claimed_inr, 2),
        "variance_pct": variance_pct,
        "vetting_status": "INFLATED CLAIM" if variance_pct > 10.0 else ("REASONABLE" if abs(variance_pct) <= 10.0 else "OVERRATED_TRIMMED"),
    }


def compute_bcc_stage(
    sanctioned_estimate_inr: float,
    substructure_pct: float,
    superstructure_pct: float,
    finishing_mep_pct: float,
) -> Dict:
    """Compute weighted physical progress (25/45/30) and eligible Banker's Completion Certificate."""
    weighted_pct = round(
        (substructure_pct * 0.25) + (superstructure_pct * 0.45) + (finishing_mep_pct * 0.30),
        2,
    )
    eligible_release_inr = round(sanctioned_estimate_inr * (weighted_pct / 100.0), 2)

    if weighted_pct < 30.0:
        cert_format = "BCC_FORMAT_1_SUBSTRUCTURE"
    elif weighted_pct < 95.0:
        cert_format = "BCC_FORMAT_2_SUPERSTRUCTURE"
    else:
        cert_format = "BCC_FORMAT_3_FINAL_AND_OCCUPANCY"

    return {
        "weighted_physical_progress_pct": weighted_pct,
        "recommended_certificate": cert_format,
        "cumulative_eligible_disbursement_inr": eligible_release_inr,
    }


def evaluate_is516_ndt(readings: List[Dict]) -> Dict:
    """Evaluate IS-516 Ultrasonic Pulse Velocity (UPV) readings for structural stability."""
    if not readings:
        return {"elements": [], "overall_structural_status": "NO_READINGS"}

    processed = []
    min_upv = 99.0
    for r in readings:
        v = float(r["upv_km_s"])
        min_upv = min(min_upv, v)
        if v > 4.5:
            grade = "EXCELLENT (IS 516)"
        elif v >= 3.5:
            grade = "GOOD (IS 516)"
        elif v >= 3.0:
            grade = "MEDIUM - MONITOR"
        else:
            grade = "DOUBTFUL - CORE TEST REQ"
        processed.append({**r, "is516_grade": grade})

    stability = (
        "SAFE_AND_FIT"
        if min_upv >= 3.5
        else ("CONDITIONALLY_FIT" if min_upv >= 3.0 else "UNSAFE_RETROFIT_REQ")
    )
    return {"elements": processed, "overall_structural_status": stability}
