"""
Flask web server serving the PRS Calculator frontend and API.
Replaces the Gradio app with a custom HTML frontend.
"""

import tempfile
import json
import os
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, send_file

from src.dna_parser import parse_raw_dna, detect_format, detect_build
from src.liftover import ensure_build
from src.pgscatalog import load_scores_for_disease, DISEASE_CATALOG
from src.prs_calculator import calculate_prs, normalize_prs
from src.report_generator import (
    generate_html_report,
    generate_pdf_report,
    generate_summary_text,
    DISEASE_DISPLAY_NAMES,
)
from src.illumina_converter import (
    detect_illumina_format,
    convert_to_vcf,
    check_dependencies,
)

app = Flask(__name__, static_folder="static", static_url_path="/static")

ANCESTRY_OPTIONS = {
    "EUR": "European",
    "AFR": "African",
    "EAS": "East Asian",
    "AMR": "Latino/Admixed American",
    "SAS": "South Asian",
}


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/compute", methods=["POST"])
def compute_prs():
    """API endpoint for computing PRS from uploaded file."""
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["file"]
    ancestry = request.form.get("ancestry", "EUR")

    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    try:
        # Save uploaded file
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as tmp:
            file.save(tmp.name)
            filepath = Path(tmp.name)

        # Check if Illumina format (IDAT/GTC) and convert to VCF first
        illumina_fmt = detect_illumina_format(filepath)
        converted_from = None
        if illumina_fmt in ("idat", "gtc"):
            try:
                vcf_path = convert_to_vcf(filepath)
                os.unlink(filepath)
                filepath = vcf_path
                converted_from = illumina_fmt.upper()
            except (FileNotFoundError, RuntimeError) as conv_err:
                os.unlink(filepath)
                return jsonify({
                    "error": f"{illumina_fmt.upper()} conversion failed: {str(conv_err)}"
                }), 400

        # Parse
        file_format = detect_format(filepath)
        detected_build = detect_build(filepath)
        genotypes_df = parse_raw_dna(filepath)

        if genotypes_df.empty:
            return jsonify({"error": "Could not parse any variants from the file."}), 400

        variant_count = len(genotypes_df)

        # Liftover
        genotypes_df = ensure_build(genotypes_df, target_build="GRCh37")

        # Compute PRS for each disease
        diseases = list(DISEASE_CATALOG.keys())
        prs_results = {}

        for disease in diseases:
            try:
                scores_df = load_scores_for_disease(disease)
                if scores_df.empty:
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
                    "display_name": DISEASE_DISPLAY_NAMES.get(disease, disease.replace("_", " ").title()),
                    "raw_prs": round(prs_result["raw_prs"], 6),
                    "zscore": round(normalized["zscore"], 4),
                    "percentile": round(normalized["percentile"] * 100, 1),
                    "risk_category": normalized["risk_category"],
                    "matched_variants": prs_result["matched_variants"],
                    "total_variants": prs_result["total_variants"],
                }
            except Exception as e:
                prs_results[disease] = {
                    "display_name": DISEASE_DISPLAY_NAMES.get(disease, disease.replace("_", " ").title()),
                    "raw_prs": 0.0,
                    "zscore": 0.0,
                    "percentile": 50.0,
                    "risk_category": "Unknown",
                    "matched_variants": 0,
                    "total_variants": 0,
                    "error": str(e),
                }

        # Cleanup
        os.unlink(filepath)

        file_info = {
            "filename": file.filename,
            "format": file_format,
            "build": detected_build,
            "variant_count": variant_count,
        }
        if converted_from:
            file_info["converted_from"] = converted_from

        return jsonify({
            "success": True,
            "file_info": file_info,
            "results": prs_results,
            "ancestry": ancestry,
            "ancestry_name": ANCESTRY_OPTIONS.get(ancestry, ancestry),
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/tools", methods=["GET"])
def tools_status():
    """Check which conversion tools are available."""
    deps = check_dependencies()
    return jsonify({
        "bcftools": deps["bcftools"],
        "iaap_cli": deps["iaap-cli"],
        "gtc2vcf_plugin": deps["bcftools_gtc2vcf"],
        "supported_formats": {
            "vcf": True,
            "23andme": True,
            "ancestrydna": True,
            "gtc": deps["bcftools"] and deps["bcftools_gtc2vcf"],
            "idat": deps["iaap-cli"] and deps["bcftools"],
        },
    })


if __name__ == "__main__":
    os.makedirs("static", exist_ok=True)
    app.run(host="0.0.0.0", port=7860, debug=False)
