# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Polygenic Risk Score (PRS) Calculator: a web application that computes genetic disease risk scores from consumer DNA testing data (23andMe, AncestryDNA, VCF). Uses validated scoring files from the PGS Catalog with ancestry-aware population normalization. Covers 50+ diseases across 10 categories.

## Commands

### Python Backend
```bash
# Setup
python -m venv venv && source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Run Gradio interface (localhost:7860)
python app.py

# Run tests
pytest tests/test_pipeline.py -v
pytest tests/test_pipeline.py -v --cov=src --cov-report=html
pytest tests/test_pipeline.py::TestComputeDosage -v   # single test class
pytest tests/test_pipeline.py::TestComputeDosage::test_dosage_heterozygous -v  # single test

# Formatting
black src/ tests/
isort src/ tests/

# Modal deployment
modal serve modal_app.py    # local with hot reload
modal deploy modal_app.py   # deploy to Modal cloud
```

### Next.js Frontend
```bash
cd frontend
npm install
npm run dev    # localhost:3000
npm run build
```

## Architecture

The system has two independent interfaces sharing the same Python backend:

### Backend Pipeline (`src/`)
The PRS computation pipeline flows: **Parse DNA -> Liftover -> Match Variants -> Calculate PRS -> Normalize -> Report**

- `dna_parser.py` - Entry point: `parse_raw_dna()` auto-detects format (23andMe/AncestryDNA/VCF), returns DataFrame with columns `[rsid, chrom, pos, allele1, allele2, genotype, build]`
- `liftover.py` - GRCh37/GRCh38 coordinate conversion via pyliftover. `ensure_build()` converts and drops unmapped variants
- `pgscatalog.py` - Downloads/caches harmonized scoring files from PGS Catalog FTP. `DISEASE_CATALOG` dict maps 50+ disease keys to PGS IDs. Cache lives in `data/cache/`
- `prs_calculator.py` - Core engine. Variant matching is chr:pos-based (not rsid) with strand flip detection. PRS = sum(dosage x effect_weight). Normalization uses scipy.stats.norm.cdf
- `populations.py` - EUR is reference (mean=0, sd=1). Provides `POPULATION_PARAMS`, `RISK_THRESHOLDS` (5 categories: Very Low/Low/Average/Elevated/High), and disease-specific ancestry adjustments
- `risk_integration.py` - Combines PRS percentile with questionnaire data (lifestyle, family history, age/sex). Applies weighted disease-specific modifiers with evidence-based citations
- `report_generator.py` - Generates HTML and PDF reports via WeasyPrint
- `imputation.py` - Michigan Imputation Server integration (requires API token via `MICHIGAN_API_TOKEN` env var)
- `illumina_converter.py` - IDAT/GTC to VCF conversion (requires bcftools, iaap-cli)

### Interfaces
- `app.py` - Gradio web UI on port 7860 (used for local development and Docker)
- `modal_app.py` - Modal serverless deployment with FastAPI endpoint `POST /compute_prs_web` (accepts base64-encoded DNA files)
- `frontend/` - Next.js 14 app (React 18) deployed to Vercel, calls Modal backend. Uses App Router. No UI framework beyond raw CSS (variables in `styles/variables.css`, globals in `app/globals.css`)

### Frontend Structure
- `lib/diseaseData.js` - Client-side disease information database (descriptions, heritability, etc.)
- `lib/riskModifiers.js` - Client-side risk calculations matching backend logic
- `components/animations/` - Manim-inspired animated visualizations (DNA helix, distribution curves, radar charts)
- `components/results/` - Result display components (DiseaseCard, DistributionCurve, CategoryChart, ExportPanel)
- `app/api/compute/route.js` - API route that proxies to Modal backend

## Key Design Decisions

- **Variant matching is position-based (chr:pos), not rsid-based** - this is intentional because harmonized PGS files may lack rsIDs. The `match_variants()` function in `prs_calculator.py` merges on a `chr_pos` key.
- **All scoring files target GRCh37** - the pipeline lifts over to GRCh37 before matching. Most consumer DNA tests use GRCh37.
- **Population normalization is generic** - `populations.py` uses a single set of mean/sd per ancestry rather than per-disease parameters. EUR is the reference distribution.
- **PGS files are cached locally** in `data/cache/` as decompressed `.txt` files. The `.gitignore` excludes these large files.
- **The frontend and backend are independently deployable** - frontend on Vercel, backend on Modal. They communicate via the `/compute_prs_web` endpoint.

## Adding a New Disease

1. Add entry to `DISEASE_CATALOG` in `src/pgscatalog.py` with `pgs_id`, `name`, `category`
2. Add disease info to `frontend/lib/diseaseData.js`
3. Optionally add disease-specific modifier weights in `src/risk_integration.py` `DISEASE_MODIFIER_WEIGHTS`
4. Add recommendations in `src/report_generator.py`

## Test Data

Sample files in `test_data/`: `sample_23andme.txt`, `sample_ancestrydna.txt`, `sample_vcf.vcf`, `eur_sample_23andme.txt`. Tests skip gracefully if test data files are missing.

## Environment Variables

- `MICHIGAN_API_TOKEN` - Required only for imputation (full processing mode)
- `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` - Required for Modal deployment
