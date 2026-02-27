"""
Configuration loader for Dynamic Schema System.
Reads all settings from .env file and exposes them as module-level constants.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ============================================================================
# Load .env from project root
# ============================================================================

PROJECT_ROOT = Path(__file__).parent
load_dotenv(PROJECT_ROOT / ".env")

# ============================================================================
# Neo4j Configuration
# ============================================================================

NEO4J_URI: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER: str = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD: str = os.getenv("NEO4J_PASSWORD", "")
NEO4J_DATABASE: str = os.getenv("NEO4J_DATABASE", "neo4j")

# ============================================================================
# LLM Configuration
# ============================================================================

HF_API_TOKEN: str = os.getenv("HF_API_TOKEN", "")
MODEL_1_NAME: str = os.getenv("MODEL_1_NAME", "DeepSeek-V3")
MODEL_1_ID: str = os.getenv("MODEL_1_ID", "deepseek/deepseek-v3-0324")
MODEL_1_URL: str = os.getenv("MODEL_1_URL", "")

# Model 2: Ontology updater (can be a smaller/cheaper model)
MODEL_2_NAME: str = os.getenv("MODEL_2_NAME", "DeepSeek-V3")
MODEL_2_ID: str = os.getenv("MODEL_2_ID", os.getenv("MODEL_1_ID", "deepseek/deepseek-v3-0324"))
MODEL_2_URL: str = os.getenv("MODEL_2_URL", os.getenv("MODEL_1_URL", ""))

# ============================================================================
# Flask Configuration
# ============================================================================

FLASK_HOST: str = os.getenv("FLASK_HOST", "0.0.0.0")
FLASK_PORT: int = int(os.getenv("FLASK_PORT", "5000"))
FLASK_DEBUG: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"

# ============================================================================
# Scheduler Configuration
# ============================================================================

SCHEMA_POLL_INTERVAL_MINUTES: int = int(os.getenv("SCHEMA_POLL_INTERVAL_MINUTES", "5"))

# ============================================================================
# File Paths
# ============================================================================

TTL_FILE_PATH: Path = PROJECT_ROOT / os.getenv("TTL_FILE_PATH", "data/healthcare_billing.ttl")
STORAGE_DIR: Path = PROJECT_ROOT / "storage"
SCHEMA_SNAPSHOTS_DIR: Path = STORAGE_DIR / "schema_snapshots"
CONTEXT_CACHE_DIR: Path = STORAGE_DIR / "context_cache"
AUDIT_LOGS_DIR: Path = STORAGE_DIR / "audit_logs"
LOGS_DIR: Path = PROJECT_ROOT / "logs"

# ============================================================================
# Neosemantics (n10s) Configuration
# ============================================================================

N10S_NAMESPACE: str = "http://example.org/healthcare-billing#"
N10S_PREFIX: str = "hcb"

# ============================================================================
# Neo4j 5.26 Cypher Constraints (for validators)
# ============================================================================

CYPHER_FORBIDDEN_FUNCTIONS = ["dateTrunc", "date().week", "date().month"]
CYPHER_CRUD_KEYWORDS = ["CREATE", "DELETE", "SET", "MERGE", "REMOVE", "DROP", "DETACH"]
CYPHER_READONLY_KEYWORDS = ["MATCH", "RETURN", "WITH", "WHERE", "ORDER BY", "LIMIT", "SKIP",
                            "OPTIONAL MATCH", "UNWIND", "CALL", "UNION", "CASE", "WHEN"]
