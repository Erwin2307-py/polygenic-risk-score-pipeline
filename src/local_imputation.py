"""
Local imputation using BEAGLE 5.4.

Runs imputation locally with BEAGLE and 1000 Genomes reference panels.
Supports both GRCh37 (bref3) and GRCh38 reference panels.

Requirements:
- Java 17+ installed
- beagle5.jar
- bref3 reference panel files (per chromosome)
- Optional: plink genetic map files
"""

import gzip
import logging
import subprocess
import shutil
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Default paths - will be overridden by config
BEAGLE_JAR = Path(__file__).parent.parent / "tools" / "beagle5.jar"
REF_DIR_B37 = Path(__file__).parent.parent / "tools" / "bref3"
REF_DIR_B38 = Path(__file__).parent.parent / "tools" / "bref3_hg38"
MAP_DIR_B38 = Path(__file__).parent.parent / "tools" / "plink.GRCh38.map"


def check_local_imputation_available() -> dict:
    """Check if local BEAGLE imputation is available."""
    java_ok = shutil.which("java") is not None
    jar_ok = BEAGLE_JAR.exists()

    b37_refs = sorted(REF_DIR_B37.glob("*.bref3")) if REF_DIR_B37.exists() else []
    b38_refs = sorted(REF_DIR_B38.glob("*.bref3")) if REF_DIR_B38.exists() else []
    b38_maps = sorted(MAP_DIR_B38.glob("*.map")) if MAP_DIR_B38.exists() else []

    b37_chroms = [_extract_chrom(f.name, "b37") for f in b37_refs]
    b38_chroms = [_extract_chrom(f.name, "b38") for f in b38_refs]

    return {
        "available": java_ok and jar_ok and (len(b37_refs) > 0 or len(b38_refs) > 0),
        "java": java_ok,
        "beagle_jar": jar_ok,
        "beagle_jar_path": str(BEAGLE_JAR),
        "grch37_refs": len(b37_refs),
        "grch37_chromosomes": b37_chroms,
        "grch38_refs": len(b38_refs),
        "grch38_chromosomes": b38_chroms,
        "grch38_maps": len(b38_maps),
    }


def _extract_chrom(filename: str, build: str) -> str:
    """Extract chromosome number from reference filename."""
    name = filename.lower()
    if build == "b37":
        # chr17.1kg.phase3.v5a.b37.bref3
        return name.split(".")[0].replace("chr", "")
    else:
        # ALL.chr1.shapeit2_integrated_v1a.GRCh38.20181129.phased.fixed.bref3
        parts = name.split(".")
        for p in parts:
            if p.startswith("chr"):
                return p.replace("chr", "")
    return ""


def _get_ref_path(chrom: str, build: str = "GRCh37") -> Optional[Path]:
    """Get reference bref3 path for a given chromosome and build."""
    if build in ("GRCh37", "hg19", "b37"):
        ref_dir = REF_DIR_B37
        pattern = f"chr{chrom}.1kg.phase3.v5a.b37.bref3"
    else:
        ref_dir = REF_DIR_B38
        # Match both chr1 and chrX patterns
        candidates = list(ref_dir.glob(f"*chr{chrom}.*bref3"))
        if candidates:
            return candidates[0]
        return None

    ref_path = ref_dir / pattern
    return ref_path if ref_path.exists() else None


def _get_map_path(chrom: str, build: str = "GRCh38") -> Optional[Path]:
    """Get plink genetic map for a chromosome."""
    if build in ("GRCh38", "hg38", "b38"):
        map_path = MAP_DIR_B38 / f"plink.chr{chrom}.GRCh38.map"
        return map_path if map_path.exists() else None
    return None


def genotypes_to_vcf(
    genotypes_df: pd.DataFrame,
    output_path: Path,
    chrom: str,
    sample_id: str = "SAMPLE",
) -> Path:
    """
    Write genotypes for a single chromosome to a VCF file.

    Args:
        genotypes_df: DataFrame with columns [rsid, chrom, pos, allele1, allele2]
        output_path: Output VCF file path
        chrom: Chromosome to filter
        sample_id: Sample ID for VCF header

    Returns:
        Path to written VCF
    """
    df = genotypes_df[genotypes_df["chrom"].astype(str) == str(chrom)].copy()
    df = df.sort_values("pos")

    # Filter to biallelic SNPs with valid bases
    valid_bases = {"A", "C", "G", "T"}
    df = df[
        (df["allele1"].str.len() == 1) &
        (df["allele2"].str.len() == 1) &
        (df["allele1"].isin(valid_bases)) &
        (df["allele2"].isin(valid_bases))
    ]

    # BEAGLE needs biallelic variants with a real ALT allele.
    # Homozygous rows (ALT=.) crash some BEAGLE versions with
    # ArrayIndexOutOfBoundsException, so keep only heterozygous sites.
    df = df[df["allele1"] != df["allele2"]].copy()

    if len(df) == 0:
        return None

    with open(output_path, "w") as f:
        f.write("##fileformat=VCFv4.2\n")
        f.write("##source=PRSCalculator_LocalImputation\n")
        f.write('##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n')
        f.write(f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{sample_id}\n")

        for _, row in df.iterrows():
            rsid = row.get("rsid", ".")
            f.write(f"{chrom}\t{int(row['pos'])}\t{rsid}\t{row['allele1']}\t{row['allele2']}\t.\tPASS\t.\tGT\t0/1\n")

    return output_path


def run_beagle_chromosome(
    vcf_path: Path,
    chrom: str,
    output_prefix: Path,
    build: str = "GRCh37",
    java_mem: str = "4g",
) -> Optional[Path]:
    """
    Run BEAGLE imputation for a single chromosome.

    Args:
        vcf_path: Input VCF file
        chrom: Chromosome
        output_prefix: Output file prefix (BEAGLE appends .vcf.gz)
        build: Genome build
        java_mem: Java heap size

    Returns:
        Path to imputed VCF.gz or None if failed
    """
    ref_path = _get_ref_path(chrom, build)
    if ref_path is None:
        logger.warning(f"No reference panel for chr{chrom} ({build}), skipping")
        return None

    cmd = [
        "java", f"-Xmx{java_mem}", "-jar", str(BEAGLE_JAR),
        f"gt={vcf_path}",
        f"ref={ref_path}",
        f"out={output_prefix}",
        f"chrom={chrom}",
        "impute=true",
        "gp=true",
        "window=80",
    ]

    # Add genetic map if available
    map_path = _get_map_path(chrom, build)
    if map_path:
        cmd.append(f"map={map_path}")

    logger.info(f"Running BEAGLE for chr{chrom}: {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=1800,  # 30 min per chromosome
        )

        output_vcf = Path(f"{output_prefix}.vcf.gz")
        if result.returncode == 0 and output_vcf.exists() and output_vcf.stat().st_size > 100:
            logger.info(f"chr{chrom} imputation complete: {output_vcf}")
            return output_vcf
        else:
            # Common BEAGLE errors:
            # - ArrayIndexOutOfBoundsException: too few overlapping variants with ref panel
            # - OutOfMemoryError: increase java_mem
            err_msg = result.stderr[-300:] if result.stderr else result.stdout[-300:]
            if "ArrayIndexOutOfBounds" in err_msg:
                logger.warning(f"chr{chrom}: too few variants overlap with reference panel, skipping")
            else:
                logger.error(f"chr{chrom} imputation failed (exit {result.returncode}): {err_msg}")
            return None

    except subprocess.TimeoutExpired:
        logger.error(f"chr{chrom} imputation timed out (30 min)")
        return None
    except Exception as e:
        logger.error(f"chr{chrom} imputation error: {e}")
        return None


def parse_beagle_output(vcf_gz_path: Path) -> pd.DataFrame:
    """
    Parse BEAGLE imputed VCF output with dosage and GP fields.

    Returns:
        DataFrame with [rsid, chrom, pos, allele1, allele2, dosage, gp, imputed]
    """
    variants = []

    with gzip.open(vcf_gz_path, "rt") as f:
        for line in f:
            if line.startswith("#"):
                continue

            fields = line.strip().split("\t")
            if len(fields) < 10:
                continue

            chrom = fields[0].replace("chr", "")
            pos = int(fields[1])
            rsid = fields[2]
            ref = fields[3]
            alt = fields[4]

            format_keys = fields[8].split(":")
            sample_values = fields[9].split(":")

            # Parse GT
            gt_idx = format_keys.index("GT") if "GT" in format_keys else -1
            gt = sample_values[gt_idx] if gt_idx >= 0 else "./."

            # Parse DS (dosage)
            dosage = None
            if "DS" in format_keys:
                ds_idx = format_keys.index("DS")
                try:
                    dosage = float(sample_values[ds_idx])
                except (ValueError, IndexError):
                    pass

            # Parse GP (genotype probability)
            gp_max = None
            if "GP" in format_keys:
                gp_idx = format_keys.index("GP")
                try:
                    gp_values = [float(x) for x in sample_values[gp_idx].split(",")]
                    gp_max = max(gp_values)
                except (ValueError, IndexError):
                    pass

            # Fallback dosage from GT
            if dosage is None and gt_idx >= 0:
                gt_clean = gt.replace("|", "/")
                alleles = gt_clean.split("/")
                try:
                    dosage = sum(int(a) for a in alleles if a != ".")
                except ValueError:
                    continue

            if dosage is not None:
                # Resolve actual alleles from GT
                allele_options = [ref] + alt.split(",")
                gt_alleles = gt.replace("|", "/").split("/")
                try:
                    a1 = allele_options[int(gt_alleles[0])]
                    a2 = allele_options[int(gt_alleles[1])] if len(gt_alleles) > 1 else a1
                except (ValueError, IndexError):
                    a1, a2 = ref, ref

                variants.append({
                    "rsid": rsid,
                    "chrom": chrom,
                    "pos": pos,
                    "allele1": a1,
                    "allele2": a2,
                    "genotype": a1 + a2,
                    "dosage": dosage,
                    "gp": gp_max,
                    "imputed": rsid.startswith(".") or ":" in rsid,
                    "build": "GRCh37",
                })

    return pd.DataFrame(variants)


def run_local_imputation(
    genotypes_df: pd.DataFrame,
    build: str = "GRCh37",
    chromosomes: Optional[list] = None,
    r2_threshold: float = 0.3,
    gp_threshold: float = 0.8,
    java_mem: str = "4g",
    progress_callback=None,
) -> dict:
    """
    Run full local imputation pipeline using BEAGLE.

    Args:
        genotypes_df: Parsed genotype DataFrame
        build: Genome build (GRCh37 or GRCh38)
        chromosomes: List of chromosomes to impute (None = all available)
        r2_threshold: Minimum R2 for imputed variants (not available in BEAGLE output, using GP instead)
        gp_threshold: Minimum genotype probability for imputed variants
        java_mem: Java heap memory
        progress_callback: Optional callable(fraction, message) for progress updates

    Returns:
        dict with:
            - genotypes_df: Merged genotyped + imputed DataFrame
            - stats: Imputation statistics
            - chromosomes_imputed: List of successfully imputed chromosomes
    """
    status = check_local_imputation_available()
    if not status["available"]:
        missing = []
        if not status["java"]:
            missing.append("Java")
        if not status["beagle_jar"]:
            missing.append(f"BEAGLE jar ({BEAGLE_JAR})")
        if status["grch37_refs"] == 0 and status["grch38_refs"] == 0:
            missing.append("bref3 reference panels")
        raise RuntimeError(
            f"Local imputation not available. Missing: {', '.join(missing)}"
        )

    work_dir = Path(tempfile.mkdtemp(prefix="beagle_imputation_"))

    # Determine which chromosomes to impute
    if build in ("GRCh37", "hg19"):
        available_chroms = status["grch37_chromosomes"]
    else:
        available_chroms = status["grch38_chromosomes"]

    geno_chroms = [str(c) for c in genotypes_df["chrom"].unique() if str(c).isdigit()]

    if chromosomes:
        target_chroms = [str(c) for c in chromosomes if str(c) in available_chroms and str(c) in geno_chroms]
    else:
        target_chroms = [c for c in geno_chroms if c in available_chroms]

    target_chroms = sorted(target_chroms, key=lambda x: int(x) if x.isdigit() else 99)

    if not target_chroms:
        return {
            "genotypes_df": genotypes_df,
            "stats": {"error": "No chromosomes with available reference panels"},
            "chromosomes_imputed": [],
        }

    logger.info(f"Imputing {len(target_chroms)} chromosomes: {target_chroms}")

    all_imputed = []
    imputed_chroms = []
    skipped_reasons = {}  # chrom -> reason
    total = len(target_chroms)

    for i, chrom in enumerate(target_chroms):
        if progress_callback:
            progress_callback(i / total, f"Imputing chromosome {chrom}...")

        # Write per-chromosome VCF
        chrom_vcf = work_dir / f"input_chr{chrom}.vcf"
        result = genotypes_to_vcf(genotypes_df, chrom_vcf, chrom)
        if result is None:
            reason = f"no heterozygous variants"
            logger.warning(f"chr{chrom}: {reason}, skipping")
            skipped_reasons[chrom] = reason
            continue

        # Count data lines — BEAGLE crashes with too few variants
        with open(chrom_vcf) as _f:
            n_variants = sum(1 for line in _f if not line.startswith("#"))
        if n_variants < 50:
            reason = f"only {n_variants} variants (need >=50 for BEAGLE)"
            logger.warning(f"chr{chrom}: {reason} — skipping")
            skipped_reasons[chrom] = reason
            continue

        # Run BEAGLE
        output_prefix = work_dir / f"imputed_chr{chrom}"
        imputed_vcf = run_beagle_chromosome(
            chrom_vcf, chrom, output_prefix,
            build=build, java_mem=java_mem,
        )

        if imputed_vcf and imputed_vcf.exists():
            imputed_df = parse_beagle_output(imputed_vcf)
            if len(imputed_df) > 0:
                all_imputed.append(imputed_df)
                imputed_chroms.append(chrom)
                logger.info(f"chr{chrom}: {len(imputed_df)} variants after imputation")

    if progress_callback:
        progress_callback(0.95, "Merging imputed variants...")

    # Merge imputed with original
    original_count = len(genotypes_df)

    if all_imputed:
        imputed_all = pd.concat(all_imputed, ignore_index=True)

        # Filter by genotype probability
        if gp_threshold > 0 and "gp" in imputed_all.columns:
            before_filter = len(imputed_all)
            imputed_all = imputed_all[
                (imputed_all["gp"].isna()) | (imputed_all["gp"] >= gp_threshold)
            ]
            filtered_out = before_filter - len(imputed_all)
            logger.info(f"GP filter ({gp_threshold}): removed {filtered_out} low-quality variants")

        # Get only truly new variants (not in original genotype set)
        original_positions = set(
            genotypes_df["chrom"].astype(str) + ":" + genotypes_df["pos"].astype(str)
        )
        imputed_all["chr_pos"] = imputed_all["chrom"].astype(str) + ":" + imputed_all["pos"].astype(str)

        new_variants = imputed_all[~imputed_all["chr_pos"].isin(original_positions)].copy()
        new_variants = new_variants.drop(columns=["chr_pos", "dosage", "gp", "imputed"], errors="ignore")

        # Merge
        merged = pd.concat([genotypes_df, new_variants], ignore_index=True)
        merged = merged.drop_duplicates(subset=["chrom", "pos"], keep="first")
        merged = merged.reset_index(drop=True)

        imputed_count = len(merged) - original_count
    else:
        merged = genotypes_df
        imputed_count = 0

    # Cleanup
    try:
        shutil.rmtree(work_dir, ignore_errors=True)
    except Exception:
        pass

    if progress_callback:
        progress_callback(1.0, f"Imputation complete: +{imputed_count:,} variants")

    stats = {
        "original_variants": original_count,
        "imputed_variants": imputed_count,
        "total_variants": len(merged),
        "chromosomes_attempted": len(target_chroms),
        "chromosomes_succeeded": len(imputed_chroms),
        "chromosomes_skipped": skipped_reasons if skipped_reasons else None,
        "build": build,
        "gp_threshold": gp_threshold,
    }

    if imputed_count == 0 and skipped_reasons:
        stats["warning"] = (
            f"Imputation skipped for all chromosomes. "
            f"Reasons: {'; '.join(f'chr{c}: {r}' for c, r in skipped_reasons.items())}. "
            f"A typical genotyping file needs >=50 heterozygous variants per chromosome."
        )

    return {
        "genotypes_df": merged,
        "stats": stats,
        "chromosomes_imputed": imputed_chroms,
    }
