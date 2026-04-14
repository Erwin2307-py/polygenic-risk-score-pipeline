# PRS Calculator - Schnellstart

## Voraussetzungen
- Python 3.11+ (`python --version`)
- Node.js 18+ (`node --version`)
- Java 17+ (`java -version`) — nur für lokale BEAGLE Imputation

## Setup (einmalig)

```bash
# 1. In das Projektverzeichnis wechseln
cd polygenic-risk-score-calc

# 2. Python Dependencies installieren
pip install -r requirements.txt
pip install flask flask-cors pyliftover

# 3. Frontend Dependencies installieren
cd frontend
npm install
cd ..
```

## Starten (3 Terminals)

### Terminal 1: API Server (Pflicht)
```bash
python api_server.py
# -> http://localhost:7861
```

### Terminal 2: Frontend (Pflicht)
```bash
cd frontend
npm run dev
# -> http://localhost:3000
```

### Terminal 3: Gradio UI (Optional)
```bash
python app.py
# -> http://localhost:7860
```

## Benutzen

1. Browser öffnen: **http://localhost:3000**
2. Runterscrollen zu "Calculate Your Risk Scores"
3. **Upload File** oder **Local File Path** wählen
4. Ancestry, Genome Build, Imputation Mode auswählen
5. "Calculate Risk Scores" klicken

### Für große Dateien (>100 MB)
- **Local File Path** wählen
- Pfad eingeben: `C:\Users\...\meine_datei.vcf`
- Datei wird direkt von Disk gelesen, kein Upload nötig

## Unterstützte Formate
- 23andMe (.txt)
- AncestryDNA (.txt)
- VCF (.vcf, .vcf.gz)
- Illumina GTC (.gtc) — braucht bcftools
- Illumina IDAT (.idat) — braucht iaap-cli

## Krankheit hinzufügen
1. PGS-ID finden auf https://www.pgscatalog.org/
2. In `src/pgscatalog.py` im `DISEASE_CATALOG` eintragen
3. API Server neu starten

## Dateien
- `api_server.py` — Lokaler API Server (Flask, Port 7861)
- `app.py` — Gradio Interface (Port 7860)
- `frontend/` — Next.js Frontend (Port 3000)
- `src/` — Python Backend (Parser, PRS, Imputation)
- `tools/` — BEAGLE JAR + Referenzpanels
- `data/cache/` — Gecachte PGS Scoring Files
- `.env` — Michigan Imputation Server Token
