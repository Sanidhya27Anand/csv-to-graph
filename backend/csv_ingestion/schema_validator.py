"""
Schema Validator (Phase 1 - Permissive).
Validates LLM-generated Cypher for CSV ingestion.
CRUD operations are ALLOWED in this phase, but basic safety checks are enforced.
"""

import logging
import re
from typing import Any, Dict, List, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class SchemaValidator:
    """
    Validates Cypher statements for Phase 1 (CSV Ingestion).
    Permissive: allows CREATE, MERGE, SET, UNWIND.
    Blocks: DROP DATABASE, CALL dbms.*, and other dangerous operations.
    """

    # Allowed in Phase 1
    ALLOWED_KEYWORDS = {
        "CREATE", "MERGE", "SET", "MATCH", "RETURN", "WITH",
        "UNWIND", "WHERE", "ORDER", "LIMIT", "SKIP", "CASE", "WHEN",
        "AS", "AND", "OR", "NOT", "IN", "DISTINCT", "OPTIONAL",
        "CONSTRAINT", "INDEX", "IF", "EXISTS", "FOR", "REQUIRE",
        "IS", "UNIQUE", "ON",
    }

    # Dangerous operations blocked even in Phase 1
    BLOCKED_PATTERNS = [
        r"DROP\s+DATABASE",
        r"CALL\s+dbms\.",
        r"CALL\s+db\.(?!schema|labels|relationshipTypes|propertyKeys)",
        r"LOAD\s+CSV\s+FROM\s+['\"]https?://",  # Block remote URLs
        r"system\s*\(",
        r"apoc\.(?!convert|text)",  # Block most APOC unless safe
    ]

    # Neo4j 5.26 unsupported functions
    UNSUPPORTED_FUNCTIONS = config.CYPHER_FORBIDDEN_FUNCTIONS

    def validate_statement(self, statement: str) -> Tuple[bool, List[str]]:
        """
        Validate a single Cypher statement.

        Args:
            statement: A Cypher statement string.

        Returns:
            Tuple of (is_valid, list_of_issues).
        """
        issues: List[str] = []
        upper = statement.upper()

        # Check for blocked patterns
        for pattern in self.BLOCKED_PATTERNS:
            if re.search(pattern, statement, re.IGNORECASE):
                issues.append(f"BLOCKED: Dangerous operation detected ({pattern})")

        # Check for unsupported functions
        for func in self.UNSUPPORTED_FUNCTIONS:
            if func in statement:
                issues.append(f"UNSUPPORTED: {func} is not available in Neo4j 5.26")

        # Basic syntax checks
        if not statement.strip():
            issues.append("Empty statement")

        # Check balanced parentheses
        if statement.count("(") != statement.count(")"):
            issues.append("Unbalanced parentheses")

        # Check balanced brackets
        if statement.count("[") != statement.count("]"):
            issues.append("Unbalanced brackets")

        # Check balanced braces
        if statement.count("{") != statement.count("}"):
            issues.append("Unbalanced braces")

        is_valid = len(issues) == 0

        if not is_valid:
            logger.warning("Validation failed for statement: %s → %s", statement[:80], issues)
        else:
            logger.debug("Statement validated OK: %s", statement[:80])

        return is_valid, issues

    def validate_all(self, statements: List[str]) -> Dict[str, Any]:
        """
        Validate a list of Cypher statements.

        Args:
            statements: List of Cypher statement strings.

        Returns:
            Validation report with per-statement results.
        """
        results = []
        all_valid = True

        for i, stmt in enumerate(statements):
            is_valid, issues = self.validate_statement(stmt)
            results.append({
                "index": i,
                "statement": stmt[:200] + ("..." if len(stmt) > 200 else ""),
                "valid": is_valid,
                "issues": issues,
            })
            if not is_valid:
                all_valid = False

        report = {
            "allValid": all_valid,
            "totalStatements": len(statements),
            "validCount": sum(1 for r in results if r["valid"]),
            "invalidCount": sum(1 for r in results if not r["valid"]),
            "results": results,
        }

        logger.info(
            "Validation complete: %d/%d statements valid",
            report["validCount"],
            report["totalStatements"],
        )

        return report

    def get_human_readable_report(self, validation: Dict[str, Any]) -> str:
        """
        Format validation results for human review.

        Args:
            validation: Output from validate_all().

        Returns:
            Human-readable report string.
        """
        lines = [
            "=" * 60,
            "SCHEMA VALIDATION REPORT",
            "=" * 60,
            f"Total Statements: {validation['totalStatements']}",
            f"Valid: {validation['validCount']}",
            f"Invalid: {validation['invalidCount']}",
            f"Overall: {'✅ PASSED' if validation['allValid'] else '❌ FAILED'}",
            "-" * 60,
        ]

        for r in validation["results"]:
            status = "✅" if r["valid"] else "❌"
            lines.append(f"\n{status} Statement #{r['index'] + 1}:")
            lines.append(f"   {r['statement']}")
            if r["issues"]:
                for issue in r["issues"]:
                    lines.append(f"   ⚠️  {issue}")

        lines.append("=" * 60)
        return "\n".join(lines)
