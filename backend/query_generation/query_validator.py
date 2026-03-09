"""
Query Validator (Phase 5 - STRICT READ-ONLY).
Blocks ALL write operations: CREATE, DELETE, SET, MERGE, REMOVE, DROP.
This is the security gate that prevents LLM-generated queries from modifying the database.
"""

import logging
import re
from typing import List, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class QueryValidator:
    """
    STRICT read-only validator for LLM-generated queries.
    Phase 5: No CRUD operations allowed whatsoever.
    """

    FORBIDDEN_KEYWORDS = config.CYPHER_CRUD_KEYWORDS  # CREATE, DELETE, SET, MERGE, REMOVE, DROP
    FORBIDDEN_FUNCTIONS = config.CYPHER_FORBIDDEN_FUNCTIONS  # dateTrunc, etc.

    BLOCKED_PATTERNS = [
        r"\bCREATE\b",
        r"\bDELETE\b",
        r"\bDETACH\s+DELETE\b",
        r"\bSET\b",
        r"\bMERGE\b",
        r"\bREMOVE\b",
        r"\bDROP\b",
        r"\bCALL\s+dbms\.",
        r"\bCALL\s+db\.(?!schema|labels|relationshipTypes|propertyKeys)",
        r"\bLOAD\s+CSV\b",
        r"\bFOREACH\b",
    ]

    def validate(self, cypher: str) -> Tuple[bool, List[str]]:
        """
        Validate a Cypher query is strictly read-only.

        Args:
            cypher: The Cypher query string.

        Returns:
            Tuple of (is_valid, list_of_issues).
        """
        issues: List[str] = []

        if not cypher or not cypher.strip():
            return False, ["Empty query"]

        # Check forbidden patterns
        for pattern in self.BLOCKED_PATTERNS:
            if re.search(pattern, cypher, re.IGNORECASE):
                issues.append(f"BLOCKED: Write operation detected ({pattern.strip()})")
                logger.warning("SECURITY: Write operation blocked in query: %s", cypher[:100])

        # Check forbidden functions
        for func in self.FORBIDDEN_FUNCTIONS:
            if func in cypher:
                issues.append(f"UNSUPPORTED: {func} not available in Neo4j 5.26")

        # Check balanced brackets
        if cypher.count("(") != cypher.count(")"):
            issues.append("Syntax: Unbalanced parentheses")
        if cypher.count("[") != cypher.count("]"):
            issues.append("Syntax: Unbalanced brackets")
        if cypher.count("{") != cypher.count("}"):
            issues.append("Syntax: Unbalanced braces")

        # Must contain MATCH or RETURN
        upper = cypher.upper()
        if "MATCH" not in upper and "RETURN" not in upper and "CALL" not in upper:
            issues.append("Query must contain MATCH, RETURN, or CALL")

        is_valid = len(issues) == 0

        if not is_valid:
            logger.warning("Query validation FAILED: %s", issues)
        else:
            logger.debug("Query validation PASSED: %s", cypher[:80])

        return is_valid, issues
