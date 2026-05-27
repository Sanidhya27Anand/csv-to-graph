"""Tests for Schema Detector."""

import unittest
from unittest.mock import MagicMock, patch


class TestSchemaDetector(unittest.TestCase):

    @patch("backend.schema_manager.schema_detector.Neo4jClient")
    def test_detect_returns_snapshot(self, MockNeo4j):
        mock = MockNeo4j.return_value
        mock.get_node_labels.return_value = ["Patient", "SERVICES", "owl__Class"]
        mock.get_relationship_types.return_value = ["RECEIVES"]
        mock.get_node_properties.return_value = ["ipid", "billno"]
        mock.get_node_count.return_value = 120
        mock.run_query_single.return_value = {"fromLabel": "Patient", "toLabel": "SERVICES", "count": 100}

        from backend.schema_manager.schema_detector import SchemaDetector
        detector = SchemaDetector(mock)
        snapshot = detector.detect()

        self.assertIn("labels", snapshot)
        self.assertIn("Patient", snapshot["labels"])
        self.assertNotIn("owl__Class", snapshot["labels"])  # Filtered
        self.assertEqual(snapshot["totalLabels"], 2)


class TestSchemaDiffer(unittest.TestCase):

    def test_diff_detects_added_labels(self):
        from backend.schema_manager.schema_differ import SchemaDiffer

        old = {"labels": ["Patient"], "relationships": [], "nodeDetails": {"Patient": {"properties": ["ipid"], "count": 10}}}
        new = {"labels": ["Patient", "DOCTOR"], "relationships": [], "nodeDetails": {"Patient": {"properties": ["ipid"], "count": 10}, "DOCTOR": {"properties": ["doctorid"], "count": 5}}}

        differ = SchemaDiffer()
        diff = differ.diff(old, new)

        self.assertTrue(diff["hasChanges"])
        self.assertIn("DOCTOR", diff["addedLabels"])

    def test_diff_no_changes(self):
        from backend.schema_manager.schema_differ import SchemaDiffer

        snap = {"labels": ["Patient"], "relationships": [], "nodeDetails": {"Patient": {"properties": ["ipid"], "count": 10}}}
        differ = SchemaDiffer()
        diff = differ.diff(snap, snap)

        self.assertFalse(diff["hasChanges"])


class TestQueryValidator(unittest.TestCase):

    def test_blocks_create(self):
        from backend.query_generation.query_validator import QueryValidator
        v = QueryValidator()
        valid, issues = v.validate("CREATE (n:Hacker)")
        self.assertFalse(valid)

    def test_blocks_delete(self):
        from backend.query_generation.query_validator import QueryValidator
        v = QueryValidator()
        valid, issues = v.validate("MATCH (n) DELETE n")
        self.assertFalse(valid)

    def test_blocks_set(self):
        from backend.query_generation.query_validator import QueryValidator
        v = QueryValidator()
        valid, issues = v.validate("MATCH (n) SET n.hacked = true")
        self.assertFalse(valid)

    def test_allows_match_return(self):
        from backend.query_generation.query_validator import QueryValidator
        v = QueryValidator()
        valid, issues = v.validate("MATCH (n:Patient) RETURN n LIMIT 10")
        self.assertTrue(valid)

    def test_blocks_merge(self):
        from backend.query_generation.query_validator import QueryValidator
        v = QueryValidator()
        valid, issues = v.validate("MERGE (n:Evil {id: 1})")
        self.assertFalse(valid)


class TestCSVAnalyzer(unittest.TestCase):

    def test_analyze_content(self):
        from backend.csv_ingestion.csv_analyzer import CSVAnalyzer
        analyzer = CSVAnalyzer()
        result = analyzer.analyze_content(
            "id,name,age\n1,Alice,30\n2,Bob,25",
            "people"
        )
        self.assertEqual(result["totalRows"], 2)
        self.assertEqual(len(result["columns"]), 3)
        self.assertEqual(result["suggestedLabel"], "People")

    def test_type_inference(self):
        from backend.csv_ingestion.csv_analyzer import CSVAnalyzer
        analyzer = CSVAnalyzer()
        result = analyzer.analyze_content(
            "id,amount,name\n1,99.5,Alice\n2,150.0,Bob",
            "test"
        )
        types = {c["name"]: c["inferredType"] for c in result["columns"]}
        self.assertEqual(types["id"], "integer")
        self.assertEqual(types["name"], "string")


class TestTTLValidator(unittest.TestCase):

    def test_valid_ttl(self):
        from backend.ontology_manager.ttl_validator import TTLValidator
        v = TTLValidator()
        ttl = """
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        <http://example.org/Test> a owl:Class ;
            rdfs:label "Test" .
        """
        valid, error = v.validate(ttl)
        self.assertTrue(valid)

    def test_invalid_ttl(self):
        from backend.ontology_manager.ttl_validator import TTLValidator
        v = TTLValidator()
        valid, error = v.validate("this is not valid TTL {{{")
        self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
