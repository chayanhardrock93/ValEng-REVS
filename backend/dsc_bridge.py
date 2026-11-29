"""
ValueNexus Pro V2.0 — Bank Profile Rules Matrix, Template Merger (.DOCX) & USB Class-3 DSC Bridge
"""

import os
import io
import hashlib
import datetime
from typing import Dict, Any, Optional

try:
    from docxtpl import DocxTemplate, InlineImage
    from docx.shared import Mm
    DOCXTPL_AVAILABLE = True
except ImportError:
    DOCXTPL_AVAILABLE = False

try:
    import qrcode
    QRCODE_AVAILABLE = True
except ImportError:
    QRCODE_AVAILABLE = False


BANK_HEADER_PROFILES: Dict[str, Dict[str, Any]] = {
    "HDR-CBI-CATB": {
        "bank_name": "CENTRAL BANK OF INDIA",
        "panel_category": "Empanelled Valuer — Category B (W.e.f. June 2026)",
        "exposure_cap": "Up to Rs. 50.00 Crore",
        "asset_cap_inr": 500_000_000.0,
        "realizable_pct": 90.0,
        "distress_pct": 80.0,
        "format_code": "CBI-VAL-2026-R1",
        "mandatory_notes": "Mandates Valuer's Integrity Letter, e-Nibandhan MVR comparison, and Cat B warning if FMV > Rs. 50 Cr.",
    },
    "HDR-CNB-CATD": {
        "bank_name": "CANARA BANK",
        "panel_category": "Empanelled Valuer — Category D (W.e.f. September 2026)",
        "exposure_cap": "Up to Rs. 5.00 Crore",
        "asset_cap_inr": 50_000_000.0,
        "realizable_pct": 90.0,
        "distress_pct": 75.0,
        "format_code": "CNB-ENG-VAL-04",
        "mandatory_notes": "Applies IBA standard format; warns if FMV exceeds Rs. 5 Crore Cat D limit.",
    },
    "HDR-BGB-CATA": {
        "bank_name": "BIHAR GRAMEEN BANK",
        "panel_category": "Empanelled Valuer — Category A (W.e.f. June 2026)",
        "exposure_cap": "No Upper Limit",
        "asset_cap_inr": None,
        "realizable_pct": 90.0,
        "distress_pct": 80.0,
        "format_code": "BGB-TECH-VAL-01",
        "mandatory_notes": "Enables rural/agricultural land notes, Khata/Khesra/Tauzi metadata, and 80% distress tier.",
    },
    "HDR-IT-FORM170": {
        "bank_name": "INCOME TAX DEPARTMENT — FORM NO. 170",
        "panel_category": "Registered Valuer u/s 514 of Income-Tax Act, 2025 (Reg: CAT-01-257/21-22)",
        "exposure_cap": "Statutory Tax Valuation (Rules 246–249)",
        "asset_cap_inr": None,
        "realizable_pct": None,
        "distress_pct": None,
        "format_code": "ITR2026-FORM-170",
        "mandatory_notes": "Outputs Fair Market Value + CII Indexed Cost (CII 363) with zero banking haircuts.",
    },
    "HDR-RICS-IVS": {
        "bank_name": "RICS RED BOOK (2025) & IVS (2025) COMPLIANT REPORT",
        "panel_category": "Chartered Engineer (IEI) | PE (ECI & IEI) | IOV/CEV | MRICS Track",
        "exposure_cap": "Global / Embassy / Institutional Standard",
        "asset_cap_inr": None,
        "realizable_pct": None,
        "distress_pct": None,
        "format_code": "RICS-VPS3-2025",
        "mandatory_notes": "Outputs IVS Market Value & RCN Insurable Value with RICS Red Book compliance checklist.",
    },
}


def format_inr(amount: float) -> str:
    """Format numbers in standard Indian Rupee comma grouping (Lakhs/Crores)."""
    neg = amount < 0
    amount = abs(amount)
    s, *d = f"{amount:.2f}".split(".")
    r = s[-3:]
    s = s[:-3]
    while s:
        r = s[-2:] + "," + r
        s = s[:-2]
    prefix = "-Rs. " if neg else "Rs. "
    return f"{prefix}{r}.{d[0]}"


def generate_qr_image_stream(verify_url: str) -> Optional[io.BytesIO]:
    """Generate a crisp PNG QR code for report tamper-verification."""
    if not QRCODE_AVAILABLE:
        return None
    qr = qrcode.QRCode(version=1, box_size=6, border=1)
    qr.add_data(verify_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F233C", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def render_bank_or_statutory_docx(
    template_path: str,
    output_docx_path: str,
    canonical_record: Dict[str, Any],
    verify_base_url: str = "https://verify.valuenexus.in/r",
) -> Dict[str, Any]:
    """Merge canonical JSON payload into a .docx template and embed a QR verification badge."""
    if not DOCXTPL_AVAILABLE:
        raise RuntimeError("docxtpl is not installed. Run: pip install docxtpl python-docx qrcode")
    if not canonical_record.get("chinese_wall_verified"):
        raise PermissionError("CHINESE WALL BLOCK: Cannot render report without COI verification.")
    if not canonical_record.get("loe_signed"):
        raise PermissionError("IBBI RULE 8(3) / RICS VPS 1 BLOCK: Signed LOE required before export.")

    doc = DocxTemplate(template_path)
    header_code = canonical_record.get("bank_header_code", "HDR-CBI-CATB")
    header_meta = BANK_HEADER_PROFILES.get(header_code, BANK_HEADER_PROFILES["HDR-CBI-CATB"])

    qr_token = canonical_record.get("qr_verification_token") or hashlib.sha256(
        canonical_record["report_ref_no"].encode("utf-8")
    ).hexdigest()[:24]
    verify_url = f"{verify_base_url}/{qr_token}"
    qr_stream = generate_qr_image_stream(verify_url)

    context = {
        **header_meta,
        **canonical_record,
        "generated_date_ist": datetime.date.today().strftime("%d-%b-%Y"),
        "final_fmv_formatted": format_inr(float(canonical_record.get("final_fmv_inr", 0))),
        "realizable_val_formatted": format_inr(float(canonical_record.get("realizable_value_inr") or 0)),
        "distress_val_formatted": format_inr(float(canonical_record.get("distress_value_inr") or 0)),
        "it_sec514_val_formatted": format_inr(float(canonical_record.get("it_sec514_indexed_fmv_inr", 0))),
        "qr_verify_url": verify_url,
        "chinese_wall_declaration": (
            "INDEPENDENCE DECLARATION: Certified that Anahat Vikram & Co. has no financial, "
            "contractual, or execution interest in the subject asset, and Valeng Engineering Services "
            "(OPC) Pvt. Ltd. has zero PMC/EPCM involvement in this property."
        ),
    }
    if qr_stream is not None:
        context["qr_badge_image"] = InlineImage(doc, qr_stream, width=Mm(22))

    doc.render(context)
    os.makedirs(os.path.dirname(output_docx_path) or ".", exist_ok=True)
    doc.save(output_docx_path)

    with open(output_docx_path, "rb") as f:
        doc_sha256 = hashlib.sha256(f.read()).hexdigest()

    return {
        "status": "MERGED_READY_FOR_PDF_AND_USB_DSC",
        "output_docx": output_docx_path,
        "document_sha256": doc_sha256,
        "qr_verification_url": verify_url,
    }


def build_usb_dsc_signing_envelope(
    payload_bytes: bytes,
    signer_name: str,
    reason: str,
    location: str = "Gaya / Patna, Bihar, India",
) -> Dict[str, Any]:
    """Prepare a PAdES / PKCS#7 digest payload for the Localhost USB Class-3 DSC Bridge."""
    digest_sha256 = hashlib.sha256(payload_bytes).hexdigest()
    return {
        "bridge_protocol": "VALUENEXUS_LOCAL_DSC_V1",
        "websocket_endpoint": "ws://127.0.0.1:18443/sign-pades",
        "signature_standard": "PAdES-BES-SHA256",
        "lock_document_after_sign": True,
        "signer_cn_filter": signer_name,
        "signing_reason": reason,
        "signing_location": location,
        "document_sha256_digest": digest_sha256,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
