# Setup Guide

## Prerequisites

- Python 3.9+
- Neo4j 5.26+ with Neosemantics (n10s) plugin
- HuggingFace API access (DeepSeek-V3)

## Installation

```bash
git clone <repo>
cd dynamic-schema-system
python -m venv .venv
source .venv/bin/activate        # macOS/Linux
# .venv\Scripts\activate         # Windows
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env
```

Edit `.env`:
```
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password
NEO4J_DATABASE=neo4j

HF_API_TOKEN=hf_your_token_here
MODEL_1_ID=deepseek/deepseek-v3-0324
MODEL_1_URL=https://router.huggingface.co/novita/v3/openai/chat/completions

FLASK_PORT=5001
```

## Neo4j Setup

1. Install n10s plugin: https://neo4j.com/labs/neosemantics/
2. Initialize n10s config (run once):
```cypher
CALL n10s.graphconfig.init({handleVocabUris: "SHORTEN", handleRDFTypes: "LABELS"});
```
3. Load the ontology:
```cypher
CALL n10s.rdf.import.fetch("file:///path/to/data/healthcare_billing.ttl", "Turtle");
```

## Run

```bash
python -m api.app
```

Open:
- http://localhost:5001/query — Query Generator
- http://localhost:5001/monitor — Dashboard
- http://localhost:5001/auditor — Billing Auditor

## Run Tests

```bash
python -m pytest tests/ -v
```

## macOS Port Conflict

If port 5000 is in use (AirPlay Receiver), set `FLASK_PORT=5001` in `.env`.
