"""
Illumina IDAT/GTC to VCF converter.

Supports three conversion paths:
1. GTC -> VCF via bcftools +gtc2vcf
2. IDAT -> GTC -> VCF via iaap-cli + bcftools
3. GenomeStudio-style export (tab-delimited text -> VCF)
"""

import subprocess
import tempfile
import shutil
import os
import gzip
from pathlib import Path
from typing import Optional


# Default paths for Illumina support files
BPM_MANIFEST_DIR = Path("/app/data/illumina_manifests")
EGT_CLUSTER_DIR = Path("/app/data/illumina_clusters")


def find_tool(name: str) -> Optional[str]:
    """Find a tool in PATH."""
    return shutil.which(name)


def check_dependencies() -> dict:
    """Check which conversion tools are available."""
    return {
        "bcftools": find_tool("bcftools") is not None,
        "iaap-cli": find_tool("iaap-cli") is not None,
        "bcftools_gtc2vcf": _check_bcftools_plugin("gtc2vcf"),
    }


def _check_bcftools_plugin(plugin: str) -> bool:
    """Check if a bcftools plugin is available."""
    try:
        result = subprocess.run(
            ["bcftools", "plugin", "-l"],
            capture_output=True, text=True, timeout=10
        )
        return plugin in result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def detect_illumina_format(filepath: Path) -> str:
    """
    Detect if a file is IDAT or GTC format.

    Args:
        filepath: Path to the file

    Returns:
        One of: "idat", "gtc", "unknown"
    """
    filepath = Path(filepath)
    suffix = filepath.suffix.lower()

    if suffix == ".gtc":
        return "gtc"
    if suffix == ".idat":
        return "idat"

    # Check magic bytes
    try:
        with open(filepath, "rb") as f:
            magic = f.read(4)
            if magic[:3] == b"GTC":
                return "gtc"
            if magic == b"IDAT":
                return "idat"
    except (IOError, OSError):
        pass

    return "unknown"


def convert_gtc_to_vcf(
    gtc_path: Path,
    output_vcf: Path,
    bpm_manifest: Optional[Path] = None,
    genome_fasta: Optional[Path] = None,
) -> Path:
    """
    Convert a GTC file to VCF using bcftools +gtc2vcf.

    Args:
        gtc_path: Path to the GTC file
        output_vcf: Path for the output VCF
        bpm_manifest: Path to BPM manifest file (auto-detected if None)
        genome_fasta: Path to reference genome FASTA (optional)

    Returns:
        Path to the generated VCF file

    Raises:
        RuntimeError: If conversion fails
        FileNotFoundError: If required tools are missing
    """
    if not find_tool("bcftools"):
        raise FileNotFoundError(
            "bcftools is not installed. Install with: apt-get install bcftools"
        )

    cmd = ["bcftools", "+gtc2vcf", "--no-version"]

    if bpm_manifest:
        cmd.extend(["--bpm", str(bpm_manifest)])
    elif BPM_MANIFEST_DIR.exists():
        # Try to auto-detect manifest
        manifests = list(BPM_MANIFEST_DIR.glob("*.bpm"))
        if manifests:
            cmd.extend(["--bpm", str(manifests[0])])

    if genome_fasta:
        cmd.extend(["--fasta-ref", str(genome_fasta)])

    cmd.extend(["--gtcs", str(gtc_path)])
    cmd.extend(["-o", str(output_vcf)])
    cmd.extend(["-O", "v"])  # Output as uncompressed VCF

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"bcftools +gtc2vcf failed: {result.stderr}"
            )
    except subprocess.TimeoutExpired:
        raise RuntimeError("GTC to VCF conversion timed out (>5 minutes)")

    if not output_vcf.exists() or output_vcf.stat().st_size == 0:
        raise RuntimeError("GTC to VCF conversion produced empty output")

    return output_vcf


def convert_idat_to_gtc(
    idat_path: Path,
    output_dir: Path,
    bpm_manifest: Optional[Path] = None,
    egt_cluster: Optional[Path] = None,
) -> Path:
    """
    Convert IDAT file(s) to GTC using iaap-cli.

    Expects paired IDAT files (*_Grn.idat and *_Red.idat).

    Args:
        idat_path: Path to one of the IDAT files (Grn or Red)
        output_dir: Directory for output GTC files
        bpm_manifest: Path to BPM manifest
        egt_cluster: Path to EGT cluster file

    Returns:
        Path to the generated GTC file

    Raises:
        RuntimeError: If conversion fails
        FileNotFoundError: If required tools/files are missing
    """
    if not find_tool("iaap-cli"):
        raise FileNotFoundError(
            "iaap-cli is not installed. Download from Illumina support."
        )

    idat_path = Path(idat_path)
    idat_dir = idat_path.parent

    # Auto-detect manifest and cluster files
    if not bpm_manifest and BPM_MANIFEST_DIR.exists():
        manifests = list(BPM_MANIFEST_DIR.glob("*.bpm"))
        if manifests:
            bpm_manifest = manifests[0]

    if not egt_cluster and EGT_CLUSTER_DIR.exists():
        clusters = list(EGT_CLUSTER_DIR.glob("*.egt"))
        if clusters:
            egt_cluster = clusters[0]

    if not bpm_manifest:
        raise FileNotFoundError(
            "BPM manifest file required for IDAT conversion. "
            "Place .bpm files in /app/data/illumina_manifests/"
        )
    if not egt_cluster:
        raise FileNotFoundError(
            "EGT cluster file required for IDAT conversion. "
            "Place .egt files in /app/data/illumina_clusters/"
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        "iaap-cli", "gencall",
        str(bpm_manifest),
        str(egt_cluster),
        str(output_dir),
        "--idat-folder", str(idat_dir),
        "--output-gtc",
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode != 0:
            raise RuntimeError(f"iaap-cli gencall failed: {result.stderr}")
    except subprocess.TimeoutExpired:
        raise RuntimeError("IDAT to GTC conversion timed out (>10 minutes)")

    # Find generated GTC file
    gtc_files = list(output_dir.glob("*.gtc"))
    if not gtc_files:
        raise RuntimeError("IDAT to GTC conversion produced no output files")

    return gtc_files[0]


def convert_idat_to_vcf(
    idat_path: Path,
    output_vcf: Path,
    bpm_manifest: Optional[Path] = None,
    egt_cluster: Optional[Path] = None,
    genome_fasta: Optional[Path] = None,
) -> Path:
    """
    Full pipeline: IDAT -> GTC -> VCF.

    Args:
        idat_path: Path to one IDAT file
        output_vcf: Path for the output VCF
        bpm_manifest: Path to BPM manifest (auto-detected if None)
        egt_cluster: Path to EGT cluster file (auto-detected if None)
        genome_fasta: Path to reference FASTA (optional)

    Returns:
        Path to the generated VCF file
    """
    with tempfile.TemporaryDirectory(prefix="idat2vcf_") as tmpdir:
        tmpdir = Path(tmpdir)

        # Step 1: IDAT -> GTC
        gtc_path = convert_idat_to_gtc(
            idat_path, tmpdir, bpm_manifest, egt_cluster
        )

        # Step 2: GTC -> VCF
        return convert_gtc_to_vcf(
            gtc_path, output_vcf, bpm_manifest, genome_fasta
        )


def convert_to_vcf(
    filepath: Path,
    output_dir: Optional[Path] = None,
    bpm_manifest: Optional[Path] = None,
    egt_cluster: Optional[Path] = None,
    genome_fasta: Optional[Path] = None,
) -> Path:
    """
    Auto-detect format and convert IDAT or GTC to VCF.

    Main entry point for Illumina file conversion.

    Args:
        filepath: Path to IDAT or GTC file
        output_dir: Directory for output (uses temp dir if None)
        bpm_manifest: Optional BPM manifest path
        egt_cluster: Optional EGT cluster file path
        genome_fasta: Optional reference genome FASTA

    Returns:
        Path to the generated VCF file

    Raises:
        ValueError: If file format is not recognized
        RuntimeError: If conversion fails
    """
    filepath = Path(filepath)
    fmt = detect_illumina_format(filepath)

    if output_dir is None:
        output_dir = Path(tempfile.mkdtemp(prefix="illumina_convert_"))
    output_dir.mkdir(parents=True, exist_ok=True)

    output_vcf = output_dir / (filepath.stem + ".vcf")

    if fmt == "gtc":
        return convert_gtc_to_vcf(
            filepath, output_vcf, bpm_manifest, genome_fasta
        )
    elif fmt == "idat":
        return convert_idat_to_vcf(
            filepath, output_vcf, bpm_manifest, egt_cluster, genome_fasta
        )
    else:
        raise ValueError(
            f"Unrecognized Illumina format for {filepath.name}. "
            f"Expected .gtc or .idat file."
        )
