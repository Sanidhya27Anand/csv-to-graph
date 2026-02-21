# Healthcare Intelligence Platform — Dynamic Schema System

Automated Neo4j schema evolution with AI-powered ontology management and natural language query generation.

## Three Integrated Apps

| App | URL | Purpose |
|-----|-----|---------|
| **Query Generator** | `/query` | Natural language → Cypher via DeepSeek-V3 + TTL ontology |
| **Dashboard** | `/monitor` | Schema change monitoring, ontology viewer, event timeline |
| **Billing Auditor** | `/auditor` | Natural language billing rule creation + violation detection |

## Architecture

```
User Question → Synonym Resolution (TTL) → Context Build (Schema+Ontology) → LLM → Validate → Execute
```

**Automated Pipeline (every 5 min):**
```
Schema Detector → Differ → Change Events → TTL Generator (LLM) → Validate (rdflib) → Import (n10s) → Context Refresh
```

**Security:**
- CSV Import: CRUD allowed with human approval
- Query Generation: STRICT read-only (all CRUD blocked)

## Quick Start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Edit with your credentials
python -m api.app
```

## API Endpoints

See `docs/API.md` for full reference. Key endpoints:

- `POST /api/compare` — Generate + execute Cypher from natural language
- `POST /api/csv/upload` — Upload CSV for AI schema generation
- `POST /api/rules` — Create billing audit rule
- `GET /api/health` — System health

## Tech Stack

Python 3.9+, Flask, Neo4j 5.26, n10s, DeepSeek-V3, rdflib, APScheduler
