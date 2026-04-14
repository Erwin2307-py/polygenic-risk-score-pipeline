FROM python:3.11-slim

WORKDIR /app

# System dependencies for weasyprint, cyvcf2, and Illumina conversion
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpango1.0-dev \
    libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    libcairo2 \
    libglib2.0-0 \
    shared-mime-info \
    bcftools \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create data/cache and Illumina support directories
RUN mkdir -p data/cache data/illumina_manifests data/illumina_clusters

# Expose port
EXPOSE 7860

# Run the Flask web app
CMD ["python", "web_app.py"]
