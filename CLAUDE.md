# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Polygenic Risk Score (PRS) Calculator: a web application that computes genetic disease risk scores from consumer DNA testing data (23andMe, AncestryDNA, VCF). Uses validated scoring files from the PGS Catalog with ancestry-aware population normalization. Covers 50+ diseases across 10 categories.

## Commands

### Setup
```bash
python -m venv venv && source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
pip install flask-cors  # not in requirements.txt but needed by api_server.py
cd frontend && npm install && cd ..
```

### Local Development (requires 2 terminals)
```bash
# Terminal 1: Flask API server (required - the frontend proxies to this)
python api_server.py          # localhost:7861

# Terminal 2: Next.js frontend
cd frontend && npm run dev    # localhost:3000
```

### Alternative Interfaces
```bash
python app.py                 # Gradio standalone UI on localhost:7860 (no frontend needed)
python web_app.py             # Flask server with bundled HTML frontend
```

### Tests
```bash
pytest tests/test_pipeline.py -v
pytest tests/test_pipeline.py -v --cov=src --cov-report=html
pytest tests/test_pipeline.py::TestComputeDosage -v                       # single test class
pytest tests/test_pipeline.py::TestComputeDosage::test_dosage_heterozygous -v  # single test
```

### Formatting
```bash
black src/ tests/
isort src/ tests/
```

### Deployment
```bash
# Modal (serverless backend)
modal serve modal_app.py    # local with hot reload
modal deploy modal_app.py   # deploy to cloud

# Vercel (frontend)
cd frontend && vercel --prod

# Docker (Gradio only)
docker build -t prs-calculator . && docker run -p 7860:7860 prs-calculator
```

## Architecture

### Backend Pipeline (`src/`)
The PRS computation pipeline flows: **Parse DNA -> Liftover -> Impute (optional) -> Match Variants -> Calculate PRS -> Normalize -> Report**

- `dna_parser.py` - Entry point: `parse_raw_dna()` auto-detects format (23andMe/AncestryDNA/VCF), returns DataFrame with columns `[rsid, chrom, pos, allele1, allele2, genotype, build]`
- `liftover.py` - GRCh37/GRCh38 coordinate conversion via pyliftover. `ensure_build()` converts and drops unmapped variants
- `pgscatalog.py` - Downloads/caches harmonized scoring files from PGS Catalog FTP. `DISEASE_CATALOG` dict maps 50+ disease keys to PGS IDs. Cache in `data/cache/`
- `prs_calculator.py` - Core engine. Variant matching is chr:pos-based (not rsid) with strand flip detection. PRS = sum(dosage x effect_weight). Normalization uses scipy.stats.norm.cdf
- `populations.py` - EUR is reference (mean=0, sd=1). `POPULATION_PARAMS`, `RISK_THRESHOLDS` (5 categories: Very Low/Low/Average/Elevated/High), disease-specific ancestry adjustments
- `risk_integration.py` - Combines PRS percentile with questionnaire data (lifestyle, family history, age/sex). Applies weighted disease-specific modifiers
- `report_generator.py` - HTML and PDF reports via WeasyPrint
- `local_imputation.py` - BEAGLE 5.4 local imputation. Requires Java 17+, `tools/beagle5.jar`, and bref3 reference panels in `tools/bref3/` (GRCh37) or `tools/bref3_hg38/` (GRCh38). All gitignored.
- `imputation.py` - Michigan Imputation Server integration (remote, requires `MICHIGAN_API_TOKEN`)
- `illumina_converter.py` - IDAT/GTC to VCF conversion (requires bcftools, `tools/iaap-cli/`)

### Servers (3 different entry points, pick one)
- **`api_server.py`** - Flask API on port 7861. Primary backend for local development. Supports multipart file upload, local file path (for large files read directly from disk), and base64 JSON. Endpoint: `POST /compute_prs`. Loads `.env` for config.
- `app.py` - Gradio web UI on port 7860. Self-contained (no frontend needed). Used for Docker.
- `modal_app.py` - Modal serverless deployment. FastAPI endpoint `POST /compute_prs_web` (base64-encoded DNA files).

### Frontend (`frontend/`)
Next.js 14, React 18, App Router. No UI framework — raw CSS with variables in `styles/variables.css`.

- `app/api/compute/route.js` - API route that proxies to `localhost:7861` (configurable via `API_ENDPOINT` env var)
- `lib/diseaseData.js` - Client-side disease information database
- `lib/riskModifiers.js` - Client-side risk calculations matching backend logic
- `components/animations/` - Manim-inspired animated visualizations (DNA helix, distribution curves, radar charts)
- `components/results/` - Result display (DiseaseCard, DistributionCurve, CategoryChart, ExportPanel)
- `components/questionnaire/QuestionnaireForm.js` - Multi-step lifestyle/family history questionnaire

## Key Design Decisions

- **Variant matching is position-based (chr:pos), not rsid-based** — harmonized PGS files may lack rsIDs. `match_variants()` in `prs_calculator.py` merges on a `chr_pos` key.
- **All scoring files target GRCh37** — the pipeline lifts over to GRCh37 before matching.
- **Population normalization is generic** — `populations.py` uses a single set of mean/sd per ancestry rather than per-disease parameters.
- **PGS files are cached locally** in `data/cache/` as decompressed `.txt` files (gitignored).
- **Frontend and backend are independently deployable** — frontend on Vercel, backend on Modal. For local dev, frontend proxies to the Flask `api_server.py` on port 7861.
- **Large file support** — `api_server.py` accepts a local file path instead of upload (reads directly from disk, no 100MB+ upload needed).

## Adding a New Disease

1. Add entry to `DISEASE_CATALOG` in `src/pgscatalog.py` with `pgs_id`, `name`, `category`
2. Add disease info to `frontend/lib/diseaseData.js`
3. Optionally add disease-specific modifier weights in `src/risk_integration.py` `DISEASE_MODIFIER_WEIGHTS`
4. Add recommendations in `src/report_generator.py`

## Test Data

Sample files in `test_data/`: `sample_23andme.txt`, `sample_ancestrydna.txt`, `sample_vcf.vcf`, `eur_sample_23andme.txt`. Tests skip gracefully if test data files are missing.

## Environment Variables

- `MICHIGAN_API_TOKEN` - Required only for Michigan Imputation Server (remote imputation mode). Loaded from `.env` file.
- `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` - Required for Modal deployment
- `API_ENDPOINT` - Frontend override for backend URL (defaults to `http://127.0.0.1:7861/compute_prs`)
