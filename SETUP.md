# PRS Calculator - Vollstaendige Installations- und Betriebsanleitung

## Uebersicht

Polygenic Risk Score (PRS) Calculator mit lokaler BEAGLE-Imputation und Michigan Imputation Server Integration. Berechnet genetische Risikowerte fuer 59 Krankheiten aus Consumer-DNA-Daten (23andMe, AncestryDNA, VCF, Illumina GTC/IDAT).

---

## Was wurde veraendert (gegenueber Original-Repo suislanchez/polygenic-risk-score-calc)

### API Server (`api_server.py`)
- **Root-Route hinzugefuegt**: `localhost:7861/` zeigt jetzt eine Status-Seite statt 404
- **Imputation-Reihenfolge gefixt**: Imputation laeuft jetzt VOR dem Liftover, damit GRCh38-Dateien korrekt mit GRCh38-Referenzpanels imputiert werden (vorher: Koordinaten-Mismatch)
- **Michigan Imputation Server integriert**: `michigan_imputation` Modus im API-Server eingebaut (Job-Submit, Polling, Download, Merge)
- **Besseres Logging**: Imputation-Fortschritt und Warnungen werden im Server-Log angezeigt

### Lokale Imputation (`src/local_imputation.py`)
- **Mindest-Varianten-Pruefung**: Chromosomen mit <50 Varianten werden uebersprungen statt BEAGLE crashen zu lassen
- **Besserer Allel-Filter**: Nur Varianten mit validen Basen (A/C/G/T) werden akzeptiert
- **Skip-Gruende in Stats**: `chromosomes_skipped` und `warning` Felder in den Imputation-Stats
- **Klarere Fehlermeldungen**: User erfaehrt WARUM Imputation uebersprungen wurde

### Michigan Imputation (`src/imputation.py`)
- **Endpoint aktualisiert**: `minimac4` -> `imputationserver2@2.0.11` (Michigan Server v2)
- **BGZF-Kompression**: Pure-Python BGZF-Writer implementiert (tabix-kompatibel, ohne externe Tools)
- **5-Sample-Minimum**: 4 Dummy-Samples (./.) werden automatisch hinzugefuegt (Michigan v2 Requirement)
- **Monomorphe Varianten entfernt**: Nur heterozygote Varianten werden an Michigan gesendet

### Dependencies (`requirements.txt`)
- **`flask-cors` hinzugefuegt**: War vorher nicht in requirements.txt, wird aber von `api_server.py` benoetigt

### Dokumentation (`CLAUDE.md`)
- Vollstaendig ueberarbeitet mit korrekter Architektur-Beschreibung
- `api_server.py` als primaerer lokaler Backend-Server dokumentiert
- 2-Terminal-Dev-Workflow beschrieben
- `local_imputation.py` und BEAGLE-Setup dokumentiert

---

## Voraussetzungen

| Software | Version | Zweck | Pruefung |
|----------|---------|-------|----------|
| Python | 3.11+ | Backend | `python --version` |
| Node.js | 18+ | Frontend | `node --version` |
| Java | 17+ | BEAGLE Imputation | `java -version` |
| pip | aktuell | Python Packages | `pip --version` |
| npm | aktuell | Node Packages | `npm --version` |

### Optional
- **bcftools** - nur fuer Illumina GTC/IDAT Konvertierung
- **iaap-cli** - nur fuer Illumina IDAT Dateien (liegt in `tools/iaap-cli/`)

---

## Installation

### 1. Repository klonen

```bash
git clone https://github.com/Erwin2307-py/polygenic-risk-score-pipeline.git
cd polygenic-risk-score-pipeline
```

### 2. Python-Umgebung einrichten

```bash
python -m venv venv

# Linux/Mac:
source venv/bin/activate

# Windows:
venv\Scripts\activate
```

### 3. Python-Dependencies installieren

```bash
pip install -r requirements.txt
```

#### Vollstaendige Abhaengigkeitsliste

| Package | Version | Zweck |
|---------|---------|-------|
| `pandas` | >=2.0 | DataFrame-Operationen, Varianten-Matching |
| `numpy` | >=1.24 | Numerische Berechnungen |
| `scipy` | >=1.11 | Normalverteilung (norm.cdf) fuer PRS-Perzentile |
| `requests` | >=2.31 | Michigan Imputation Server API, PGS Catalog Downloads |
| `flask` | >=3.0 | Lokaler API-Server (Port 7861) |
| `flask-cors` | >=4.0 | CORS fuer Frontend-API-Kommunikation |
| `weasyprint` | >=60.0 | PDF-Report-Generierung |
| `modal` | >=0.60 | Serverless Deployment (optional) |
| `stripe` | >=7.0 | Payment Integration (optional) |
| `pyliftover` | >=0.4 | GRCh37/GRCh38 Koordinaten-Konvertierung |
| `cyvcf2` | >=0.30 | Schneller VCF-Parser |

### 4. Frontend-Dependencies installieren

```bash
cd frontend
npm install
cd ..
```

#### Frontend-Dependencies

| Package | Version | Zweck |
|---------|---------|-------|
| `next` | ^14.0.0 | React Framework (App Router) |
| `react` | ^18.2.0 | UI Library |
| `react-dom` | ^18.2.0 | React DOM Rendering |

### 5. BEAGLE Setup (fuer lokale Imputation)

Die BEAGLE-Referenzpanels muessen manuell heruntergeladen werden (zu gross fuer Git):

```bash
mkdir -p tools/bref3 tools/bref3_hg38

# BEAGLE 5.4 JAR herunterladen
curl -L -o tools/beagle5.jar \
  "https://faculty.washington.edu/browning/beagle/beagle.22Jul22.46e.jar"

# GRCh37 Referenzpanels (1000 Genomes Phase 3)
for chr in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22; do
  curl -L -o tools/bref3/chr${chr}.1kg.phase3.v5a.b37.bref3 \
    "https://bochet.gcc.biostat.washington.edu/beagle/1000_Genomes_phase3_v5a/b37.bref3/chr${chr}.1kg.phase3.v5a.b37.bref3"
done

# GRCh38 Referenzpanels (optional, fuer GRCh38-Dateien)
# Download von: https://bochet.gcc.biostat.washington.edu/beagle/1000_Genomes_phase3_v5a/
```

### 6. Michigan Imputation Server (optional)

1. Account erstellen: https://imputationserver.sph.umich.edu
2. API-Token generieren unter Account Settings
3. `.env` Datei im Projektroot erstellen:

```bash
echo "MICHIGAN_API_TOKEN=dein_token_hier" > .env
```

---

## Starten

### Lokale Entwicklung (2 Terminals)

**Terminal 1 - API Server (Pflicht):**
```bash
python api_server.py
# -> http://localhost:7861 (Status-Seite)
# -> POST http://localhost:7861/compute_prs (API Endpoint)
```

**Terminal 2 - Frontend (Pflicht):**
```bash
cd frontend
npm run dev
# -> http://localhost:3000
```

### Browser oeffnen

1. **http://localhost:3000** - Haupt-Interface
2. Runterscrollen zu "Calculate Your Risk Scores"
3. Datei hochladen oder lokalen Pfad eingeben
4. Ancestry und Imputation-Modus waehlen
5. "Calculate Risk Scores" klicken

### Alternative Interfaces

```bash
# Gradio standalone UI (kein Frontend noetig)
python app.py
# -> http://localhost:7860

# Flask mit eingebautem HTML
python web_app.py
```

### Docker

```bash
docker build -t prs-calculator .
docker run -p 7860:7860 prs-calculator
```

---

## Imputation-Modi

### 1. Fast (keine Imputation)
- **Dauer**: ~30 Sekunden
- **Varianten**: Nur genotypisierte (~600K fuer Consumer-Arrays)
- **Genauigkeit**: Basis (65-75% Variant-Matching)

### 2. Local BEAGLE
- **Dauer**: 5-15 Minuten
- **Varianten**: Bis zu ~40M (je nach Chromosom)
- **Voraussetzungen**: Java 17+, beagle5.jar, bref3 Referenzpanels
- **Vorteile**: Komplett lokal, keine Daten-Uebertragung, schnell
- **Minimum**: >=50 heterozygote Varianten pro Chromosom

### 3. Michigan Imputation Server
- **Dauer**: 30-120 Minuten
- **Varianten**: ~40M (1000 Genomes Phase 3)
- **Voraussetzungen**: API-Token, Internetverbindung, >=600K Varianten Input
- **Vorteile**: Hoechste Genauigkeit, professionelle QC-Pipeline
- **Minimum**: >=5 Samples (wird automatisch mit Dummy-Samples aufgefuellt)

---

## Unterstuetzte Dateiformate

| Format | Dateiendung | Typische Groesse | Varianten |
|--------|-------------|-------------------|-----------|
| 23andMe | .txt | 15-25 MB | ~600K |
| AncestryDNA | .txt | 15-25 MB | ~700K |
| VCF | .vcf, .vcf.gz | 10-500 MB | variabel |
| Illumina GTC | .gtc | 5-10 MB | ~600K |
| Illumina IDAT | .idat | 5-10 MB | ~600K |

### Grosse Dateien (>100 MB)
Statt Upload den **"Local File Path"** Modus verwenden:
- Pfad eingeben: `C:\Users\...\meine_datei.vcf`
- Datei wird direkt von der Festplatte gelesen, kein Upload noetig

---

## Projektstruktur

```
polygenic-risk-score-pipeline/
├── api_server.py              # Flask API Server (Port 7861) - Haupteinstiegspunkt
├── app.py                     # Gradio Interface (Port 7860)
├── web_app.py                 # Flask + HTML Interface
├── modal_app.py               # Modal Serverless Deployment
├── requirements.txt           # Python Dependencies
├── Dockerfile                 # Container-Konfiguration
├── docker-compose.yml         # Docker Compose
├── .env                       # Michigan API Token (nicht in Git)
│
├── src/                       # Python Backend
│   ├── dna_parser.py          # Multi-Format DNA Parser
│   ├── liftover.py            # GRCh37/GRCh38 Koordinaten-Konvertierung
│   ├── pgscatalog.py          # PGS Catalog API & Scoring-File-Parser
│   ├── prs_calculator.py      # PRS Berechnung (Dosage x Weight)
│   ├── populations.py         # Ancestry-spezifische Normalisierung
│   ├── local_imputation.py    # BEAGLE 5.4 lokale Imputation
│   ├── imputation.py          # Michigan Imputation Server API
│   ├── risk_integration.py    # Lifestyle/Familiengeschichte Modifier
│   ├── report_generator.py    # PDF Report (WeasyPrint)
│   └── illumina_converter.py  # IDAT/GTC zu VCF
│
├── frontend/                  # Next.js 14 Frontend
│   ├── app/
│   │   ├── page.js            # Hauptseite mit Calculator
│   │   ├── results/           # Ergebnis-Visualisierung
│   │   ├── questionnaire/     # Pre-Test Fragebogen
│   │   ├── methodology/       # Methodik-Dokumentation
│   │   ├── diseases/          # Krankheits-Katalog
│   │   └── api/compute/       # API-Proxy Route
│   ├── components/            # React Komponenten
│   ├── lib/                   # Client-Side Logik
│   └── package.json
│
├── data/cache/                # Gecachte PGS Scoring Files (gitignored)
├── test_data/                 # Test-Dateien
│   ├── sample_23andme.txt
│   ├── sample_ancestrydna.txt
│   ├── sample_vcf.vcf
│   └── eur_sample_23andme.txt
│
└── tools/                     # Externe Tools (gitignored)
    ├── beagle5.jar            # BEAGLE Imputation Engine
    ├── bref3/                 # GRCh37 Referenzpanels (22 Chromosomen)
    ├── bref3_hg38/            # GRCh38 Referenzpanels (23 Chromosomen)
    ├── plink.GRCh38.map/      # Genetische Maps
    └── iaap-cli/              # Illumina Array Analysis Platform
```

---

## Umgebungsvariablen

| Variable | Pflicht | Beschreibung |
|----------|---------|--------------|
| `MICHIGAN_API_TOKEN` | Nur fuer Michigan Imputation | JWT Token vom Michigan Server. In `.env` Datei ablegen. |
| `MODAL_TOKEN_ID` | Nur fuer Modal Deployment | Modal.com Zugangsdaten |
| `MODAL_TOKEN_SECRET` | Nur fuer Modal Deployment | Modal.com Zugangsdaten |
| `API_ENDPOINT` | Nein | Frontend-Override fuer Backend-URL (Default: `http://127.0.0.1:7861/compute_prs`) |

---

## API Endpoints

### `GET /` - Status-Seite
HTML-Seite mit Server-Status, Krankheitsanzahl, Imputation-Verfuegbarkeit.

### `GET /status` - JSON Status
```json
{
  "status": "ok",
  "diseases": 59,
  "cached_scoring_files": 59,
  "local_imputation": {
    "available": true,
    "grch37_refs": 23,
    "grch38_refs": 23
  },
  "michigan_token": true
}
```

### `POST /compute_prs` - PRS Berechnung

**Multipart Form (Browser Upload):**
```bash
curl -X POST http://localhost:7861/compute_prs \
  -F "file=@meine_dna.txt" \
  -F "ancestry=EUR" \
  -F "imputation_mode=local_imputation" \
  -F "build=auto"
```

**Lokaler Dateipfad (grosse Dateien):**
```bash
curl -X POST http://localhost:7861/compute_prs \
  -F "local_path=C:\Users\...\grosse_datei.vcf" \
  -F "ancestry=EUR" \
  -F "imputation_mode=fast"
```

**Parameter:**

| Parameter | Werte | Default | Beschreibung |
|-----------|-------|---------|--------------|
| `ancestry` | EUR, AFR, EAS, SAS, AMR | EUR | Ancestry fuer Normalisierung |
| `imputation_mode` | fast, local_imputation, michigan_imputation | fast | Imputation-Modus |
| `build` | auto, GRCh37, GRCh38 | auto | Genom-Build |

---

## Tests

```bash
# Alle Tests
pytest tests/test_pipeline.py -v

# Einzelner Test
pytest tests/test_pipeline.py::TestComputeDosage::test_dosage_heterozygous -v

# Mit Coverage
pytest tests/test_pipeline.py -v --cov=src --cov-report=html
```

---

## Fehlerbehebung

### "No heterozygous variants" / "only X variants (need >=50)"
Die Eingabedatei hat zu wenige Varianten fuer Imputation. Echte Genotyping-Arrays haben ~600K+ Varianten.

### "Imputation skipped for all chromosomes"
Gleiche Ursache. Die Stats zeigen den genauen Grund pro Chromosom.

### Michigan: "No chunks passed the QC step"
Die Eingabedatei hat zu wenige Varianten die mit dem Referenzpanel ueberlappen. Mindestens ~10K Varianten noetig.

### Michigan: "compression is not BGZF"
Sollte mit aktuellem Code nicht mehr auftreten. Die VCFs werden jetzt im BGZF-Format geschrieben.

### Port 7861 "Not Found"
API-Server auf http://localhost:7861/ zeigt jetzt eine Status-Seite. Der Compute-Endpoint ist `POST /compute_prs`.
