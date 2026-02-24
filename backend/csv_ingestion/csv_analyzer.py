"""
CSV Analyzer.
Reads uploaded CSV files and extracts structure for LLM schema generation.
Detects column types, identifies potential IDs, and infers relationships.
"""

import csv
import io
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class CSVAnalyzer:
    """Analyzes CSV file structure for schema generation."""

    # Patterns that suggest an ID column
    ID_PATTERNS = re.compile(r"(?:^id$|_id$|id$|^pk$|^key$)", re.IGNORECASE)
    # Patterns that suggest a foreign key
    FK_PATTERNS = re.compile(r"(?:_id$|_fk$|_ref$)", re.IGNORECASE)

    def analyze_file(self, file_path: str) -> Dict[str, Any]:
        """
        Analyze a single CSV file.

        Args:
            file_path: Path to the CSV file.

        Returns:
            Dict with file metadata, columns, types, samples, and inferred info.
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {file_path}")

        with open(path, "r", encoding="utf-8-sig") as f:
            content = f.read()

        return self.analyze_content(content, path.stem)

    def analyze_content(self, csv_content: str, filename: str = "unknown") -> Dict[str, Any]:
        """
        Analyze CSV content from a string.

        Args:
            csv_content: Raw CSV text.
            filename: Name of the file (used as suggested node label).

        Returns:
            Analysis result dict.
        """
        reader = csv.DictReader(io.StringIO(csv_content))
        columns = reader.fieldnames or []

        if not columns:
            raise ValueError(f"CSV '{filename}' has no columns")

        # Collect rows and sample data
        rows: List[Dict[str, str]] = []
        for row in reader:
            rows.append(row)

        total_rows = len(rows)
        sample_rows = rows[:5]  # First 5 for LLM

        # Analyze each column
        column_analysis = []
        id_columns = []
        fk_columns = []

        for col in columns:
            values = [row.get(col, "") for row in rows if row.get(col, "").strip()]
            inferred_type = self._infer_type(values)
            unique_count = len(set(values))
            is_unique = unique_count == len(values) and len(values) > 0
            is_nullable = any(row.get(col, "").strip() == "" for row in rows)

            col_info = {
                "name": col,
                "inferredType": inferred_type,
                "sampleValues": [v for v in values[:3]],
                "uniqueValues": unique_count,
                "totalValues": len(values),
                "isUnique": is_unique,
                "isNullable": is_nullable,
            }

            # Detect ID columns
            if self.ID_PATTERNS.search(col) or (is_unique and not is_nullable):
                col_info["suggestedRole"] = "primary_key"
                id_columns.append(col)
            elif self.FK_PATTERNS.search(col):
                col_info["suggestedRole"] = "foreign_key"
                fk_columns.append(col)
            else:
                col_info["suggestedRole"] = "property"

            column_analysis.append(col_info)

        # Suggest a node label from the filename
        suggested_label = self._suggest_label(filename)

        analysis = {
            "filename": filename,
            "suggestedLabel": suggested_label,
            "totalRows": total_rows,
            "columns": column_analysis,
            "columnNames": columns,
            "idColumns": id_columns,
            "foreignKeyColumns": fk_columns,
            "sampleData": sample_rows,
            "allRows": rows,  # ALL rows for UNWIND import
        }

        logger.info(
            "Analyzed '%s': %d rows, %d columns, IDs=%s, FKs=%s",
            filename, total_rows, len(columns), id_columns, fk_columns,
        )
        return analysis

    def analyze_multiple(self, files: List[Dict[str, str]]) -> Dict[str, Any]:
        """
        Analyze multiple CSV files and infer cross-file relationships.

        Args:
            files: List of dicts with 'filename' and 'content' keys.

        Returns:
            Combined analysis with inferred relationships.
        """
        analyses = []
        for f in files:
            analysis = self.analyze_content(f["content"], f["filename"])
            analyses.append(analysis)

        # Infer relationships between files
        relationships = self._infer_relationships(analyses)

        return {
            "files": analyses,
            "inferredRelationships": relationships,
            "totalFiles": len(analyses),
        }

    def format_for_llm(self, analysis: Dict[str, Any]) -> str:
        """
        Format analysis results as a text block for the LLM prompt.

        Args:
            analysis: Output from analyze_file, analyze_content, or analyze_multiple.

        Returns:
            Formatted string describing the CSV structure.
        """
        lines = []

        # Handle single file or multi-file
        file_list = analysis.get("files", [analysis])

        for file_info in file_list:
            lines.append(f"=== FILE: {file_info['filename']} ===")
            lines.append(f"Suggested Node Label: {file_info['suggestedLabel']}")
            lines.append(f"Total Rows: {file_info['totalRows']}")
            lines.append(f"Columns ({len(file_info['columns'])}):")

            for col in file_info["columns"]:
                role = col.get("suggestedRole", "property")
                samples = ", ".join(str(v) for v in col.get("sampleValues", []))
                lines.append(
                    f"  - {col['name']} ({col['inferredType']}) "
                    f"[{role}] unique={col['isUnique']} "
                    f"samples: [{samples}]"
                )

            lines.append(f"\nSample Rows (first 3):")
            for i, row in enumerate(file_info.get("sampleData", [])[:3], 1):
                lines.append(f"  Row {i}: {row}")
            lines.append("")

        # Cross-file relationships
        rels = analysis.get("inferredRelationships", [])
        if rels:
            lines.append("=== INFERRED RELATIONSHIPS ===")
            for rel in rels:
                lines.append(
                    f"  {rel['fromFile']}.{rel['fromColumn']} → "
                    f"{rel['toFile']}.{rel['toColumn']} "
                    f"(suggested: {rel['suggestedRelationship']})"
                )

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _infer_type(self, values: List[str]) -> str:
        """Infer the data type from sample values."""
        if not values:
            return "string"

        sample = values[:50]  # Check first 50

        # Check integer
        if all(self._is_integer(v) for v in sample):
            return "integer"

        # Check float
        if all(self._is_float(v) for v in sample):
            return "float"

        # Check datetime
        if all(self._is_datetime(v) for v in sample):
            return "datetime"

        # Check boolean
        if all(v.lower() in ("true", "false", "0", "1", "yes", "no") for v in sample):
            return "boolean"

        return "string"

    @staticmethod
    def _is_integer(value: str) -> bool:
        try:
            int(value.strip())
            return True
        except (ValueError, AttributeError):
            return False

    @staticmethod
    def _is_float(value: str) -> bool:
        try:
            float(value.strip())
            return "." in value
        except (ValueError, AttributeError):
            return False

    @staticmethod
    def _is_datetime(value: str) -> bool:
        datetime_patterns = [
            r"\d{4}-\d{2}-\d{2}",
            r"\d{2}/\d{2}/\d{4}",
            r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}",
        ]
        return any(re.match(p, value.strip()) for p in datetime_patterns)

    @staticmethod
    def _suggest_label(filename: str) -> str:
        """Suggest a Neo4j node label from a filename."""
        name = Path(filename).stem
        # Remove common prefixes/suffixes
        name = re.sub(r"^(sample_|test_|data_)", "", name, flags=re.IGNORECASE)
        name = re.sub(r"(_data|_sample|_export)$", "", name, flags=re.IGNORECASE)
        # Convert to PascalCase or UPPER for Neo4j
        parts = re.split(r"[_\-\s]+", name)
        return "".join(p.capitalize() for p in parts)

    def _infer_relationships(self, analyses: List[Dict]) -> List[Dict]:
        """Detect possible relationships between files based on column name overlap."""
        relationships = []

        for i, a in enumerate(analyses):
            for j, b in enumerate(analyses):
                if i >= j:
                    continue

                a_cols = {c["name"].lower(): c["name"] for c in a["columns"]}
                b_cols = {c["name"].lower(): c["name"] for c in b["columns"]}

                # Find shared column names (potential join keys)
                shared = set(a_cols.keys()) & set(b_cols.keys())
                for col_lower in shared:
                    if self.ID_PATTERNS.search(col_lower) or self.FK_PATTERNS.search(col_lower):
                        rel_name = f"RELATED_TO"
                        # Try to make a meaningful name
                        if "department" in col_lower:
                            rel_name = "BELONGS_TO"
                        elif "patient" in col_lower or "ipid" in col_lower:
                            rel_name = "HAS_RECORD"
                        elif "service" in col_lower:
                            rel_name = "USES_SERVICE"

                        relationships.append({
                            "fromFile": a["filename"],
                            "fromColumn": a_cols[col_lower],
                            "toFile": b["filename"],
                            "toColumn": b_cols[col_lower],
                            "sharedColumn": col_lower,
                            "suggestedRelationship": rel_name,
                        })

        return relationships
