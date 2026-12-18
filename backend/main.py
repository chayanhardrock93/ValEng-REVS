"""
ValueNexus Pro V2.0 — Immovable Property & Engineering ERP API
Strictly Land & Building (IVS 400), Bihar Regional Land Units, CPWD PAR/DSR Cost Vetting,
BCC 1-3 Stage Certification, IS-516 NDT, and Profile-Driven Bank Audit Compliance.
"""

import os
import json
import uuid
import hashlib
import sqlite3
import datetime
from typing import List, Dict, Optional, Any
from contextlib import contextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engines import (
    STATE_LAND_TO_SQFT,
    JHARKHAND_TENURE_RULES,
    normalize_land_to_sqft,
    compute_real_estate_waterfall,
    compute_cpwd_estimate,
    compute_bcc_stage,
    evaluate_is516_ndt,
)
from .dsc_bridge import (
    BANK_HEADER_PROFILES,
    build_usb_dsc_signing_envelope,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.environ.get("VALUENEXUS_DB_PATH", os.path.join(DATA_DIR, "valuenexus.db"))

EPC_CONFLICT_REGISTRY = {"KHATA-104/PLOT-882", "PAN-ABCDE1234F"}


def init_db(db_path: str = DB_PATH) -> None:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS assignments (
                ref_no TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                discipline TEXT NOT NULL,
                statutory_regime TEXT NOT NULL,
                bank_or_client TEXT NOT NULL,
                borrower_name TEXT NOT NULL,
                khata_plot_key TEXT NOT NULL,
                loe_signed INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                dsc_locked INTEGER NOT NULL DEFAULT 0,
                qr_verification_hash TEXT,
                dsc_timestamp_utc TEXT,
                created_at TEXT NOT NULL,
                outputs_json TEXT NOT NULL DEFAULT '{}',
                registry_clips_json TEXT NOT NULL DEFAULT '[]'
            )
            """
        )
        conn.commit()


@contextmanager
def get_conn():
    init_db(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "ref_no": row["ref_no"],
        "tenant_id": row["tenant_id"],
        "discipline": row["discipline"],
        "statutory_regime": row["statutory_regime"],
        "bank_or_client": row["bank_or_client"],
        "borrower_name": row["borrower_name"],
        "khata_plot_key": row["khata_plot_key"],
        "loe_signed": bool(row["loe_signed"]),
        "status": row["status"],
        "dsc_locked": bool(row["dsc_locked"]),
        "qr_verification_hash": row["qr_verification_hash"],
        "dsc_timestamp_utc": row["dsc_timestamp_utc"],
        "created_at": row["created_at"],
        "outputs": json.loads(row["outputs_json"] or "{}"),
        "registry_clips": json.loads(row["registry_clips_json"] or "[]"),
    }


def _get_assignment_or_404(conn: sqlite3.Connection, ref_no: str) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM assignments WHERE ref_no = ?", (ref_no,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Assignment '{ref_no}' not found")
    return _row_to_dict(row)


def _save_outputs(conn: sqlite3.Connection, ref_no: str, outputs: Dict[str, Any]) -> Dict[str, Any]:
    conn.execute(
        "UPDATE assignments SET outputs_json = ? WHERE ref_no = ?",
        (json.dumps(outputs), ref_no),
    )
    conn.commit()
    return _get_assignment_or_404(conn, ref_no)


app = FastAPI(
    title="ValEng REVS — Immovable Property & IBA Bank Valuation ERP API",
    version="2.6.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- Pydantic Schemas ---

class AssignmentCreate(BaseModel):
    tenant_id: str = "AVC-BIHAR-01"
    discipline: str = "VALUER"
    statutory_regime: str = "IBBI_RICS_IT514"
    bank_or_client: str = "HDR-CBI-CATB"
    borrower_name: str
    khata_plot_key: str
    loe_signed: bool = False


class ValuationPayload(BaseModel):
    state: str = "BIHAR"
    jharkhand_tenure: str = "CHHAPARBANDI_FREEHOLD"
    spt_exemption_uploaded: bool = False
    land_area: float = Field(gt=0)
    actual_land_area: Optional[float] = None
    land_unit: str = "DECIMAL_BIHAR"
    custom_laggi_hath: Optional[float] = None
    adopted_land_rate_sqft: float = Field(ge=0)
    mvr_circle_rate_sqft: float = Field(ge=0)
    bua_sqft: float = Field(ge=0)
    replacement_rate_sqft: float = Field(ge=0)
    building_age_yrs: int = Field(ge=0)
    total_life_yrs: int = Field(default=60, gt=0)
    floors: Optional[List[Dict[str, Any]]] = None
    part_d_amenities_inr: float = Field(default=0.0, ge=0)
    part_e_services_inr: float = Field(default=0.0, ge=0)
    govt_building_value_inr: float = Field(default=0.0, ge=0)
    realizable_pct: Optional[float] = None
    distress_pct: Optional[float] = None
    cii_base: float = 100.0
    cii_target: float = 363.0
    gps_verified: bool = True
    sha256_photos_count: int = 4
    mvr_audit_defense: Optional[Dict[str, Any]] = None
    sarfaesi_and_dual_tier: Optional[Dict[str, Any]] = None
    property_metadata: Optional[Dict[str, Any]] = None


class DSRItem(BaseModel):
    description: str
    unit: str = "Sq.m"
    qty: float = Field(ge=0)
    rate: float = Field(ge=0)


class CPWDPayload(BaseModel):
    borrower_claimed_inr: float = Field(ge=0)
    dsr_items: List[DSRItem]
    cpwd_cost_index_pct: float = 8.5
    contingencies_pct: float = 3.0


class BCCPayload(BaseModel):
    sanctioned_estimate_inr: float = Field(gt=0)
    substructure_pct: float = Field(ge=0, le=100)
    superstructure_pct: float = Field(ge=0, le=100)
    finishing_mep_pct: float = Field(ge=0, le=100)


class NDTReading(BaseModel):
    element_id: str
    location: str = ""
    upv_km_s: float = Field(gt=0)


class NDTPayload(BaseModel):
    readings: List[NDTReading]


class RegistryClipPayload(BaseModel):
    assignment_ref: str
    sourceUrl: str
    capturedAtUtc: str
    rawVisibleText: str


# --- Routes ---

@app.get("/")
def serve_dashboard():
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path, headers={"Cache-Control": "no-store, max-age=0"})
    return {"message": "ValueNexus Pro V2.0 API is running."}


@app.get("/api/v1/health")
def health_check():
    return {
        "status": "OK",
        "service": "ValEng REVS (Immovable Property & IBA Bank Valuation ERP)",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


@app.get("/api/v1/profiles")
def get_profiles():
    return {
        "bank_header_profiles": BANK_HEADER_PROFILES,
        "land_units": STATE_LAND_TO_SQFT,
        "jharkhand_tenure_rules": JHARKHAND_TENURE_RULES,
        "epc_conflict_sample_keys": sorted(EPC_CONFLICT_REGISTRY),
    }


@app.get("/api/v1/assignments")
def list_assignments():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM assignments ORDER BY created_at DESC").fetchall()
        return [_row_to_dict(r) for r in rows]


@app.get("/api/v1/assignments/{ref_no:path}")
def get_assignment(ref_no: str):
    with get_conn() as conn:
        return _get_assignment_or_404(conn, ref_no)


@app.post("/api/v1/assignments")
def create_assignment(req: AssignmentCreate):
    if req.khata_plot_key.strip().upper() in EPC_CONFLICT_REGISTRY:
        raise HTTPException(
            status_code=403,
            detail="CHINESE WALL BLOCK: Asset linked to active EPC/PMC execution entity. Recusal mandatory under RICS PS 2 & IBBI Rules.",
        )
    ref_no = f"VNP/{datetime.date.today().strftime('%y-%m')}/{req.discipline[:3].upper()}/{str(uuid.uuid4())[:6].upper()}"
    created_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO assignments (
                ref_no, tenant_id, discipline, statutory_regime, bank_or_client,
                borrower_name, khata_plot_key, loe_signed, status, dsc_locked,
                created_at, outputs_json, registry_clips_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', 0, ?, '{}', '[]')
            """,
            (
                ref_no,
                req.tenant_id,
                req.discipline.upper(),
                req.statutory_regime,
                req.bank_or_client,
                req.borrower_name,
                req.khata_plot_key.strip().upper(),
                int(req.loe_signed),
                created_at,
            ),
        )
        conn.commit()
        return _get_assignment_or_404(conn, ref_no)


@app.post("/api/v1/assignments/{ref_no:path}/compute-lb")
def run_lb_valuation(ref_no: str, payload: ValuationPayload):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, ref_no)
        if rec["dsc_locked"]:
            raise HTTPException(status_code=409, detail="Assignment is DSC-locked and immutable.")

        profile = BANK_HEADER_PROFILES.get(rec["bank_or_client"], BANK_HEADER_PROFILES["HDR-CBI-CATB"])
        r_pct = payload.realizable_pct if payload.realizable_pct is not None else profile.get("realizable_pct")
        d_pct = payload.distress_pct if payload.distress_pct is not None else profile.get("distress_pct")

        sqft = normalize_land_to_sqft(
            payload.land_area,
            payload.land_unit,
            custom_laggi_hath=payload.custom_laggi_hath,
        )
        actual_sqft = (
            normalize_land_to_sqft(
                payload.actual_land_area,
                payload.land_unit,
                custom_laggi_hath=payload.custom_laggi_hath,
            )
            if payload.actual_land_area is not None
            else None
        )
        result = compute_real_estate_waterfall(
            land_area_sqft=sqft,
            adopted_land_rate_sqft=payload.adopted_land_rate_sqft,
            mvr_circle_rate_sqft=payload.mvr_circle_rate_sqft,
            bua_sqft=payload.bua_sqft,
            replacement_rate_sqft=payload.replacement_rate_sqft,
            building_age_yrs=payload.building_age_yrs,
            total_life_yrs=payload.total_life_yrs,
            realizable_factor=(r_pct / 100.0) if r_pct is not None else None,
            distress_factor=(d_pct / 100.0) if d_pct is not None else None,
            part_d_amenities_inr=payload.part_d_amenities_inr,
            part_e_services_inr=payload.part_e_services_inr,
            govt_building_value_inr=payload.govt_building_value_inr,
            cii_base=payload.cii_base,
            cii_target=payload.cii_target,
            asset_cap_inr=profile.get("asset_cap_inr"),
            state=payload.state,
            jharkhand_tenure=payload.jharkhand_tenure,
            actual_land_area_sqft=actual_sqft,
            floors=payload.floors,
        )
        if result.get("export_blocked") and payload.spt_exemption_uploaded:
            result["export_blocked"] = False
        outputs = rec["outputs"]
        outputs["valuation_lb"] = {
            "state": payload.state.upper(),
            "jharkhand_tenure": payload.jharkhand_tenure,
            "spt_exemption_uploaded": payload.spt_exemption_uploaded,
            "normalized_land_sqft": result["adopted_land_sqft"],
            "land_unit": payload.land_unit,
            "custom_laggi_hath": payload.custom_laggi_hath,
            "realizable_pct_used": r_pct,
            "distress_pct_used": d_pct,
            "gps_verified": payload.gps_verified,
            "sha256_photos_count": payload.sha256_photos_count,
            "mvr_audit_defense": payload.mvr_audit_defense or {},
            "sarfaesi_and_dual_tier": payload.sarfaesi_and_dual_tier or {},
            "property_metadata": payload.property_metadata or {},
            **result,
        }
        return _save_outputs(conn, ref_no, outputs)


@app.post("/api/v1/assignments/{ref_no:path}/compute-cpwd")
def run_cpwd_vetting(ref_no: str, payload: CPWDPayload):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, ref_no)
        if rec["dsc_locked"]:
            raise HTTPException(status_code=409, detail="Assignment is DSC-locked and immutable.")
        result = compute_cpwd_estimate(
            borrower_claimed_inr=payload.borrower_claimed_inr,
            dsr_items=[item.model_dump() for item in payload.dsr_items],
            cpwd_cost_index_pct=payload.cpwd_cost_index_pct,
            contingencies_pct=payload.contingencies_pct,
        )
        outputs = rec["outputs"]
        outputs["cpwd_estimate"] = result
        return _save_outputs(conn, ref_no, outputs)


@app.post("/api/v1/assignments/{ref_no:path}/compute-bcc")
def run_bcc_certificate(ref_no: str, payload: BCCPayload):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, ref_no)
        if rec["dsc_locked"]:
            raise HTTPException(status_code=409, detail="Assignment is DSC-locked and immutable.")
        result = compute_bcc_stage(
            sanctioned_estimate_inr=payload.sanctioned_estimate_inr,
            substructure_pct=payload.substructure_pct,
            superstructure_pct=payload.superstructure_pct,
            finishing_mep_pct=payload.finishing_mep_pct,
        )
        outputs = rec["outputs"]
        outputs["bcc_stage"] = result
        return _save_outputs(conn, ref_no, outputs)


@app.post("/api/v1/assignments/{ref_no:path}/compute-ndt")
def run_ndt_evaluation(ref_no: str, payload: NDTPayload):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, ref_no)
        if rec["dsc_locked"]:
            raise HTTPException(status_code=409, detail="Assignment is DSC-locked and immutable.")
        result = evaluate_is516_ndt([r.model_dump() for r in payload.readings])
        outputs = rec["outputs"]
        outputs["is516_ndt"] = result
        return _save_outputs(conn, ref_no, outputs)


@app.post("/api/v1/assignments/{ref_no:path}/compliance-gate-and-lock")
def quad_standard_gate_and_dsc_lock(ref_no: str, signer_name: str = "Anahat Vikram"):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, ref_no)
        if not rec["loe_signed"]:
            raise HTTPException(
                status_code=400,
                detail="IBBI Rule 8(3) / RICS VPS 1 Block: Signed Terms of Engagement (LOE) missing.",
            )
        lb = rec["outputs"].get("valuation_lb")
        if lb:
            if lb.get("valuation_blocked") or lb.get("total_fmv_inr", 0) <= 0:
                raise HTTPException(
                    status_code=400,
                    detail="VALUATION GATE BLOCK: FMV must be > Rs. 0 and tenure must not be PROHIBITED.",
                )
            if lb.get("export_blocked"):
                raise HTTPException(
                    status_code=400,
                    detail="SPT ACT SEC. 20 BLOCK: Standard bank mortgage export blocked without statutory exemption.",
                )
            if lb.get("mvr_audit_defense_required"):
                defense = lb.get("mvr_audit_defense") or {}
                missing = [
                    k for k in ("witness_1", "witness_2", "witness_3", "portal_comps")
                    if not str(defense.get(k, "")).strip()
                ]
                if missing:
                    raise HTTPException(
                        status_code=400,
                        detail=f"MVR AUDIT DEFENSE BLOCK: Adopted rate > 1.5x MVR requires {', '.join(missing)}.",
                    )
        qr_hash = rec["qr_verification_hash"] or uuid.uuid4().hex[:24]
        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE assignments
            SET dsc_locked = 1, status = 'DSC_LOCKED', qr_verification_hash = ?, dsc_timestamp_utc = ?
            WHERE ref_no = ?
            """,
            (qr_hash, ts, ref_no),
        )
        conn.commit()
        updated = _get_assignment_or_404(conn, ref_no)
        envelope = build_usb_dsc_signing_envelope(
            payload_bytes=json.dumps(updated, sort_keys=True).encode("utf-8"),
            signer_name=signer_name,
            reason=f"Statutory & Bank Valuation Sign-Off ({ref_no})",
        )
        audit_hash_id = "VALENG-SHA256-" + hashlib.sha256(
            json.dumps(
                {
                    "ref": ref_no,
                    "fmv": (lb or {}).get("total_fmv_inr", 0),
                    "ts": ts,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()[:20].upper()
        return {
            "status": "READY_FOR_USB_CLASS3_DSC_SIGNING",
            "ref_no": ref_no,
            "audit_hash_id": audit_hash_id,
            "qr_verify_url": f"https://verify.valuenexus.in/r/{qr_hash}",
            "dsc_envelope": envelope,
            "canonical_merge_payload": updated,
        }


@app.post("/api/v1/ingest/registry-clip")
def ingest_registry_clip(payload: RegistryClipPayload):
    with get_conn() as conn:
        rec = _get_assignment_or_404(conn, payload.assignment_ref)
        clips = rec["registry_clips"]
        clips.append(payload.model_dump())
        conn.execute(
            "UPDATE assignments SET registry_clips_json = ? WHERE ref_no = ?",
            (json.dumps(clips), payload.assignment_ref),
        )
        conn.commit()
        return {"status": "CLIP_INGESTED", "assignment_ref": payload.assignment_ref, "total_clips": len(clips)}
