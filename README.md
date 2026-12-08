# ValEng REVS — Immovable Property & IBA Bank Valuation ERP

Runnable implementation of **ValEng REVS** — Immovable Property (IVS 400), IBA Format-A & Format-A/1 (> ₹5 Cr), Bihar/Jharkhand Regional Land Units, CPWD Quantity Vetting, BCC Stage Certification, IS-516 NDT, and Final-Submission A4 PDF Engine.

## Structure
- `backend/engines.py` — Deterministic math kernel (28-state land unit normalization, IVS 400 L&B waterfall, CPWD DSR/PAR vetting, BCC 1–3 stage certification, IS-516 NDT UPV grading, IVS 200 SFA DCF).
- `backend/dsc_bridge.py` — Bank header profiles (`CBI`, `Canara`, `Bihar Grameen`, `IT Form 170`, `RICS/IVS`), Indian Rupee formatting, QR verification badge generator, `.docx` template merger, and `PAdES-BES-SHA256` USB Class-3 DSC signing envelope builder.
- `backend/main.py` — FastAPI gateway with SQLite persistence (`data/valuenexus.db`), Chinese Wall conflict gate, Quad-Standard LOE lock, and Chrome Registry Clipper ingestion.
- `static/index.html` — Interactive 4-discipline web workbench (`VALUER`, `CPWD`, `BCC`, `NDT`).
- `chrome_extension/` — Split MV3 extension (`manifest.json` + `sidepanel.js`).
- `tests/test_valuenexus.py` — Pytest suite covering engines, Chinese Wall, LOE gate, and API endpoints.

## Run Locally
```powershell
cd c:\Users\chaya\OneDrive\Dokumente\GENAI\09_ValueNexus_Valuation_ERP
uvicorn backend.main:app --reload --port 8000
```
Then open `http://127.0.0.1:8000` in your browser.

## Cloud Deployment (Docker + Persistent SQLite)

The repository includes production configs for **Render**, **Railway**, and **Fly.io** using `Dockerfile` (dynamic `$PORT`, `/api/v1/health` check, and `/app/data/valuenexus.db` persistence):

* **Render (`render.yaml`):** Go to [Render Dashboard](https://dashboard.render.com/blueprints) → **New Blueprint Instance** → connect `chayanhardrock93/valuenexus-pro` → **Apply**.
* **Railway (`railway.toml`):** Go to [Railway](https://railway.app/new) → **Deploy from GitHub repo** → select `chayanhardrock93/valuenexus-pro`. (Optional: attach a volume at `/app/data` for SQLite persistence.)
* **Fly.io (`fly.toml`):** Run `fly launch --no-deploy` (or `fly deploy`) from this directory; configured for Mumbai (`bom`) region with a `valuenexus_data` volume at `/app/data`.

