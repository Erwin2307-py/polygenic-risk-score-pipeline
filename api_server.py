"""
Local API server for the PRS Calculator frontend.

Supports:
- File upload via multipart form (browser upload)
- Local file path (for large pre-imputed VCFs, reads directly from disk)
- JSON with base64 (programmatic access)

Runs on port 7861.
"""

import base64
import json
import os
import time
import tempfile
from pathlib import Path

# Load .env
env_file = Path(__file__).parent / ".env"
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip())

from flask import Flask, request, jsonify
from flask_cors import CORS

from src.dna_parser import parse_raw_dna, detect_format, detect_build
from src.liftover import ensure_build
from src.pgscatalog import load_scores_for_disease, DISEASE_CATALOG, CACHE_DIR
from src.prs_calculator import calculate_prs, normalize_prs
from src.local_imputation import run_local_imputation, check_local_imputation_available
from src.imputation import (
    prepare_vcf_for_imputation, submit_imputation_job,
    wait_for_job, download_imputed_results, parse_imputed_vcf, merge_with_genotyped,
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB
CORS(app)


def compute_from_path(filepath: Path, ancestry: str, imputation_mode: str, build_override: str = "auto") -> dict:
    """Run the full PRS pipeline on a file path (no copy needed)."""
    t0 = time.time()

    if not filepath.exists():
        return {"status": "error", "message": f"File not found: {filepath}"}

    file_size_mb = filepath.stat().st_size / 1024 / 1024
    filename = filepath.name

    print(f"[API] Parsing {filename} ({file_size_mb:.1f} MB)...")
    file_format = detect_format(filepath)

    if build_override and build_override not in ("auto", ""):
        detected_build = build_override
        print(f"[API] Using user-specified build: {detected_build}")
    elif file_format in ("gtc", "idat"):
        detected_build = "GRCh37"
    else:
        detected_build = detect_build(filepath)
    genotypes_df = parse_raw_dna(filepath)

    if genotypes_df.empty:
        return {"status": "error", "message": "Could not parse any variants from file"}

    variant_count = len(genotypes_df)
    print(f"[API] Parsed {variant_count:,} variants ({file_format}, {detected_build}) in {time.time()-t0:.1f}s")

    # Imputation BEFORE liftover — must use original build's reference panels
    # so coordinates match the bref3 files.
    imputation_stats = None
    if imputation_mode == "local_imputation":
        try:
            print(f"[API] Running local imputation (build={detected_build})...")
            imp_result = run_local_imputation(
                genotypes_df, build=detected_build,
                gp_threshold=0.8, java_mem="4g",
            )
            genotypes_df = imp_result["genotypes_df"]
            imputation_stats = imp_result["stats"]
            variant_count = len(genotypes_df)
            print(f"[API] Imputation done: +{imputation_stats.get('imputed_variants', 0):,} variants "
                  f"({imputation_stats.get('chromosomes_succeeded', 0)}/{imputation_stats.get('chromosomes_attempted', 0)} chroms)")
            if imputation_stats.get("warning"):
                print(f"[API] WARNING: {imputation_stats['warning']}")
        except Exception as e:
            print(f"[API] Imputation failed: {e}")
            imputation_stats = {"error": str(e)}

    elif imputation_mode == "michigan_imputation":
        try:
            print(f"[API] Submitting to Michigan Imputation Server (build={detected_build})...")
            # Liftover to GRCh37 first — Michigan expects hg19/GRCh37
            geno_for_michigan = ensure_build(genotypes_df.copy(), target_build="GRCh37")

            import tempfile
            tmpdir = Path(tempfile.mkdtemp(prefix="michigan_"))
            vcf_files = prepare_vcf_for_imputation(geno_for_michigan, tmpdir)
            print(f"[API] Prepared {len(vcf_files)} VCFs, submitting...")

            job_id = submit_imputation_job(
                vcf_files, reference_panel="1000g-phase-3-v5",
                build="GRCh37", population=ancestry.lower(),
            )
            print(f"[API] Michigan job submitted: {job_id}")
            print(f"[API] Waiting for completion (this may take 30-120 min)...")

            result = wait_for_job(job_id, poll_interval=30, max_wait=7200)
            state = result.get("state")
            print(f"[API] Michigan job state: {state}")

            if state == 5:  # success
                output_dir = tmpdir / "imputed"
                downloaded = download_imputed_results(job_id, output_dir)
                print(f"[API] Downloaded {len(downloaded)} imputed files")

                for imp_file in downloaded:
                    imp_df = parse_imputed_vcf(imp_file)
                    if len(imp_df) > 0:
                        genotypes_df = merge_with_genotyped(imp_df, genotypes_df)

                variant_count = len(genotypes_df)
                imputation_stats = {
                    "method": "michigan",
                    "job_id": job_id,
                    "original_variants": variant_count,
                    "total_variants": len(genotypes_df),
                }
            else:
                # Extract error messages from steps
                errors = []
                for step in result.get("steps", []):
                    for msg in step.get("logMessages", []):
                        if msg.get("type") == 1:
                            errors.append(msg.get("message", ""))
                imputation_stats = {
                    "error": f"Michigan job {state}: {'; '.join(errors)}" if errors else f"Michigan job ended with state {state}",
                    "job_id": job_id,
                }
        except Exception as e:
            print(f"[API] Michigan imputation failed: {e}")
            imputation_stats = {"error": str(e)}

    # Liftover to GRCh37 (after imputation so imputed coords get converted too)
    genotypes_df = ensure_build(genotypes_df, target_build="GRCh37")
    variant_count = len(genotypes_df)

    # Compute PRS for all diseases
    prs_results = {}
    total = len(DISEASE_CATALOG)
    t1 = time.time()

    for i, (disease, info) in enumerate(DISEASE_CATALOG.items()):
        try:
            cache_file = CACHE_DIR / f"{info['pgs_id']}_GRCh37.txt"

            # For small input files (<10K variants), skip huge scoring files
            # For large imputed inputs, process everything
            if cache_file.exists() and variant_count < 10000:
                file_mb = cache_file.stat().st_size / 1024 / 1024
                if file_mb > 50:
                    continue

            print(f"  [{i+1}/{total}] {disease}...", end="", flush=True)
            scores_df = load_scores_for_disease(disease)
            if scores_df.empty:
                print(" empty")
                continue

            prs_result = calculate_prs(genotypes_df, scores_df)
            normalized = normalize_prs(
                prs_result["raw_prs"],
                population=ancestry,
                matched_variants=prs_result["matched_variants"],
                total_variants=prs_result["total_variants"],
                mean_weight=prs_result.get("mean_weight", 0.0),
                std_weight=prs_result.get("std_weight", 0.0),
            )
            prs_results[disease] = {
                "raw_prs": float(prs_result["raw_prs"]),
                "zscore": float(normalized["zscore"]),
                "percentile": float(normalized["percentile"]),
                "risk_category": normalized["risk_category"],
                "matched_variants": int(prs_result["matched_variants"]),
                "total_variants": int(prs_result["total_variants"]),
            }
            print(f" {prs_result['matched_variants']} matched -> {normalized['percentile']:.0f}% {normalized['risk_category']}")
        except Exception as e:
            print(f" error: {e}")
            continue

    elapsed = time.time() - t0
    print(f"[API] Done: {len(prs_results)} diseases in {elapsed:.1f}s")

    return {
        "status": "success",
        "prs_results": prs_results,
        "metadata": {
            "filename": filename,
            "format": file_format,
            "build": detected_build,
            "ancestry": ancestry,
            "variant_count": variant_count,
            "diseases_computed": len(prs_results),
            "imputation_mode": imputation_mode,
            "imputation_stats": imputation_stats,
            "processing_time_seconds": round(elapsed, 1),
        },
    }


@app.route("/", methods=["GET"])
def index():
    """Root page with API info and links."""
    local = check_local_imputation_available()
    cached = list(CACHE_DIR.glob("PGS*_GRCh37.txt")) if CACHE_DIR.exists() else []
    return f"""<!DOCTYPE html>
<html><head><title>PRS Calculator API</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 700px; margin: 40px auto; padding: 0 20px; color: #1e293b; background: #f8fafc; }}
  h1 {{ color: #0c4a6e; }} a {{ color: #0ea5e9; }}
  .status {{ background: white; border-radius: 12px; padding: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin: 20px 0; }}
  .ok {{ color: #16a34a; }} .warn {{ color: #d97706; }}
  code {{ background: #e2e8f0; padding: 2px 6px; border-radius: 4px; font-size: 0.9em; }}
</style></head><body>
<h1>PRS Calculator API</h1>
<p>Local API server for the Polygenic Risk Score Calculator.</p>
<div class="status">
  <h3>Status</h3>
  <p><span class="ok">&#10003;</span> <strong>{len(DISEASE_CATALOG)}</strong> diseases configured</p>
  <p><span class="ok">&#10003;</span> <strong>{len(cached)}</strong> scoring files cached</p>
  <p><span class="{'ok' if local['available'] else 'warn'}">{'&#10003;' if local['available'] else '&#9888;'}</span>
     Local imputation: <strong>{'available' if local['available'] else 'not available'}</strong>
     (GRCh37: {local['grch37_refs']} chroms, GRCh38: {local['grch38_refs']} chroms)</p>
  <p><span class="{'ok' if os.environ.get('MICHIGAN_API_TOKEN') else 'warn'}">{'&#10003;' if os.environ.get('MICHIGAN_API_TOKEN') else '&#9888;'}</span>
     Michigan token: <strong>{'set' if os.environ.get('MICHIGAN_API_TOKEN') else 'not set'}</strong></p>
</div>
<h3>Endpoints</h3>
<ul>
  <li><code>POST /compute_prs</code> &mdash; Run PRS pipeline (multipart file upload, local path, or base64 JSON)</li>
  <li><code>GET /status</code> &mdash; JSON status (<a href="/status">/status</a>)</li>
</ul>
<h3>Frontend</h3>
<p>Open <a href="http://localhost:3000">http://localhost:3000</a> for the full web interface.</p>
</body></html>"""


@app.route("/compute_prs", methods=["POST"])
def compute_prs_endpoint():
    """
    Accept:
    1. Multipart form with 'file' field (browser upload)
    2. Multipart form with 'local_path' field (read from disk)
    3. JSON with 'file_content' base64 or 'local_path'
    """
    ancestry = "EUR"
    imputation_mode = "fast"
    filepath = None
    temp_file = None

    if request.content_type and "multipart" in request.content_type:
        ancestry = request.form.get("ancestry", "EUR")
        imputation_mode = request.form.get("imputation_mode", "fast")
        build_override = request.form.get("build", "auto").strip()
        local_path = request.form.get("local_path", "").strip()

        if local_path:
            # Read directly from local filesystem - strip quotes user may have pasted
            local_path = local_path.strip().strip('"').strip("'")
            filepath = Path(local_path)
        else:
            # Browser file upload
            file = request.files.get("file")
            if not file:
                return jsonify({"status": "error", "message": "No file or local_path provided"}), 400
            suffix = Path(file.filename).suffix or ".txt"
            temp_file = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            file.save(temp_file.name)
            temp_file.close()
            filepath = Path(temp_file.name)
    else:
        data = request.get_json(force=True)
        ancestry = data.get("ancestry", "EUR")
        imputation_mode = data.get("imputation_mode", "fast")
        build_override = data.get("build", "auto").strip()
        local_path = data.get("local_path", "").strip()

        if local_path:
            local_path = local_path.strip().strip('"').strip("'")
            filepath = Path(local_path)
        elif data.get("file_content"):
            file_content = base64.b64decode(data["file_content"])
            filename = data.get("filename", "upload.txt")
            suffix = Path(filename).suffix or ".txt"
            temp_file = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            temp_file.write(file_content)
            temp_file.close()
            filepath = Path(temp_file.name)
        else:
            return jsonify({"status": "error", "message": "No file_content or local_path provided"}), 400

    try:
        result = compute_from_path(filepath, ancestry, imputation_mode, build_override)
        return jsonify(result)
    finally:
        # Only delete temp files, not local paths
        if temp_file:
            try:
                Path(temp_file.name).unlink(missing_ok=True)
            except Exception:
                pass


@app.route("/status", methods=["GET"])
def status_endpoint():
    local = check_local_imputation_available()

    # Count cached scoring files and their total size
    cached = list(CACHE_DIR.glob("PGS*_GRCh37.txt")) if CACHE_DIR.exists() else []
    total_cache_mb = sum(f.stat().st_size for f in cached) / 1024 / 1024

    return jsonify({
        "status": "ok",
        "diseases": len(DISEASE_CATALOG),
        "cached_scoring_files": len(cached),
        "cache_size_mb": round(total_cache_mb, 1),
        "michigan_token": bool(os.environ.get("MICHIGAN_API_TOKEN")),
        "local_imputation": local,
    })


if __name__ == "__main__":
    local = check_local_imputation_available()
    cached = list(CACHE_DIR.glob("PGS*_GRCh37.txt")) if CACHE_DIR.exists() else []
    print(f"PRS Calculator Local API Server")
    print(f"  Endpoint:          http://localhost:7861/compute_prs")
    print(f"  Status:            http://localhost:7861/status")
    print(f"  Diseases:          {len(DISEASE_CATALOG)}")
    print(f"  Cached scores:     {len(cached)} files")
    print(f"  Michigan token:    {'SET' if os.environ.get('MICHIGAN_API_TOKEN') else 'NOT SET'}")
    print(f"  Local imputation:  {'AVAILABLE' if local['available'] else 'NOT AVAILABLE'}")
    print(f"  Max upload:        500 MB")
    print()
    print(f"  Accepts:")
    print(f"    - POST multipart with 'file' (browser upload)")
    print(f"    - POST multipart with 'local_path' (reads from disk, no upload needed)")
    print(f"    - POST JSON with 'local_path' (same)")
    print()
    app.run(host="127.0.0.1", port=7861, debug=False, threaded=True)
