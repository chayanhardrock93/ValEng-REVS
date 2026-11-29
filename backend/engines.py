"""
ValueNexus Pro — Deterministic Multi-Discipline Math Kernel
Zero-LLM Arithmetic Mandate: 100% of valuation, CPWD, BCC, NDT, and DCF
calculations execute in auditable, deterministic Python functions.
"""

from typing import List, Dict

STATE_LAND_TO_SQFT: Dict[str, float] = {
    "SQFT": 1.0,
    "SQM": 10.7639,
    "DECIMAL_BIHAR": 435.6,
    "KATTHA_BIHAR_PATNA": 1361.25,
    "DHUR_BIHAR_PATNA": 68.0625,
    "GUNTHA_MH_KA": 1089.0,
    "CENT_SOUTH": 435.6,
    "KANAL_NORTH": 5445.0,
    "MARLA_NORTH": 272.25,
}


def normalize_land_to_sqft(area: float, unit: str) -> float:
    """Convert regional Indian land units to standard square feet."""
    factor = STATE_LAND_TO_SQFT.get(unit.upper(), 1.0)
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
    realizable_factor: float = 0.90,
    distress_factor: float = 0.75,
    cii_base: float = 100.0,
    cii_target: float = 363.0,
) -> Dict[str, float]:
    """Compute Land & Building IVS 400 valuation waterfall & IT Act 2025 Sec. 514 indexed value."""
    land_fmv = land_area_sqft * adopted_land_rate_sqft
    mvr_value = land_area_sqft * mvr_circle_rate_sqft
    rcn = bua_sqft * replacement_rate_sqft
    depreciable_ratio = (100.0 - salvage_pct) / 100.0
    depreciation_pct = min(
        90.0, round((building_age_yrs / max(1, total_life_yrs)) * depreciable_ratio * 100.0, 2)
    )
    drc_building = rcn * (1.0 - (depreciation_pct / 100.0))

    total_fmv = round(land_fmv + drc_building, 2)
    realizable_val = round(total_fmv * realizable_factor, 2)
    distress_val = round(total_fmv * distress_factor, 2)
    indexed_tax_val = round(total_fmv * (cii_target / max(1.0, cii_base)), 2)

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
        "vetting_status": "REASONABLE" if abs(variance_pct) <= 10.0 else "OVERRATED_TRIMMED",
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


def compute_sfa_dcf(
    projected_fcff: List[float],
    wacc_pct: float,
    terminal_growth_pct: float,
    net_debt_inr: float,
    total_shares: int,
) -> Dict[str, float]:
    """Compute Securities & Financial Assets (IVS 200) Enterprise & Equity DCF Valuation."""
    if not projected_fcff:
        raise ValueError("projected_fcff must contain at least one cash flow period")
    wacc = wacc_pct / 100.0
    g = terminal_growth_pct / 100.0
    pv_explicit = sum(cf / ((1 + wacc) ** (idx + 1)) for idx, cf in enumerate(projected_fcff))
    terminal_cf = projected_fcff[-1] * (1 + g)
    terminal_val = terminal_cf / max(0.005, (wacc - g))
    pv_terminal = terminal_val / ((1 + wacc) ** len(projected_fcff))
    enterprise_val = round(pv_explicit + pv_terminal, 2)
    equity_val = round(enterprise_val - net_debt_inr, 2)
    per_share = round(equity_val / max(1, total_shares), 2)

    return {
        "pv_explicit_fcff_inr": round(pv_explicit, 2),
        "pv_terminal_value_inr": round(pv_terminal, 2),
        "enterprise_value_inr": enterprise_val,
        "equity_value_inr": equity_val,
        "fair_value_per_share_inr": per_share,
    }
