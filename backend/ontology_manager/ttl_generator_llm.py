"""
TTL Generator (LLM).
Generates TTL ontology WITH synonyms based on:
  1. The actual data context (property names, sample values)
  2. Domain knowledge (healthcare billing)
  3. Existing synonym patterns in the current TTL

Post-generation: validates synonyms exist, injects fallback if missing.
Result is a COMPLETE new TTL = current + new sections (saved as new version).
"""

import json
import logging
import re
from typing import Any, Dict, List

from backend.core.llm_client import LLMClient
from backend.core.neo4j_client import Neo4jClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an ontology engineer for a healthcare billing graph database.

CURRENT ONTOLOGY (showing synonym patterns to follow):
{current_ttl_excerpt}

YOUR TASK: Generate NEW TTL for these schema changes. For EVERY class:

1. owl:Class with rdfs:subClassOf, rdfs:label, rdfs:comment
2. hcb:mapsToNeo4j with the EXACT Neo4j label string
3. skos:altLabel with 5-8 SMART synonyms based on the data

SYNONYM INTELLIGENCE — think about what real users would type:
- Look at the PROPERTY NAMES to understand what this node represents
- If properties include "doctorid, specialty, qualification" → this is a doctor
  → synonyms: "physician", "doc", "md", "medical doctor", "clinician", "attending"
- If properties include "amount, billno, fromdatetime" → this is a billing charge
  → synonyms: "bill", "fee", "cost", "payment", "invoice"
- Include: abbreviations, plurals, informal terms, domain jargon, common misspellings
- All synonyms LOWERCASE

EXAMPLE (follow this exact format):
hcb:Doctor a owl:Class ;
    rdfs:subClassOf  hcb:Person ;
    rdfs:label       "Doctor" ;
    rdfs:comment     "A medical professional. Maps to Neo4j :DOCTOR node." ;
    hcb:mapsToNeo4j  "DOCTOR" ;
    skos:altLabel    "physician" , "doc" , "md" , "medical doctor" , "clinician" , "practitioner" , "attending" , "doctors" .

RULES:
- Use prefix hcb: <http://example.org/healthcare-billing#>
- NO prefix declarations (already defined)
- NO explanations — ONLY valid Turtle RDF
- EVERY class MUST have skos:altLabel"""

USER_PROMPT = """Schema changes:
{change_summary}

Properties for new labels (USE THESE to determine smart synonyms):
{property_details}

{sample_data}

Return ONLY valid TTL with synonyms for every class."""


# Healthcare domain synonym fallback
_FALLBACK_SYNONYMS = {
    "DOCTOR": ["physician", "doc", "md", "medical doctor", "clinician", "practitioner", "attending", "doctors"],
    "NURSE": ["rn", "registered nurse", "nursing staff", "nurses", "caregiver", "carer"],
    "PATIENT": ["customer", "client", "person", "patients", "inpatient", "outpatient", "case"],
    "DEPARTMENT": ["dept", "unit", "division", "ward", "departments", "section"],
    "SERVICES": ["service", "treatment", "procedure", "medical service", "care", "therapy", "services"],
    "CHARGES": ["charge", "bill", "fee", "cost", "price", "expense", "billing", "amount", "charges"],
    "CATEGORIES": ["category", "class", "type", "group", "classification", "categories"],
    "MEDICATION": ["medicine", "drug", "meds", "prescription", "rx", "pharmaceutical", "medications"],
    "DIAGNOSIS": ["dx", "condition", "finding", "assessment", "diagnoses", "diagnostic"],
    "PROCEDURE": ["operation", "surgery", "intervention", "procedures", "op"],
    "INSURANCE": ["coverage", "plan", "payer", "policy", "insurer", "insurance"],
    "APPOINTMENT": ["visit", "encounter", "booking", "schedule", "appointments", "appt"],
    "LAB": ["laboratory", "test", "labs", "lab work", "diagnostics", "pathology"],
    "PHARMACY": ["dispensary", "drugstore", "pharmacies", "rx"],
    "ADMISSION": ["admit", "check-in", "intake", "admissions", "admitted"],
    "DISCHARGE": ["release", "checkout", "dismissal", "discharges", "discharged"],
    "BILLING": ["invoice", "account", "statement", "payment", "invoicing"],
    "CLAIM": ["reimbursement", "request", "filing", "claims", "claim"],
    "WARD": ["unit", "floor", "wing", "section", "wards"],
    "BED": ["room", "bay", "berth", "beds", "bed space"],
}


def _smart_fallback_synonyms(label: str, properties: List[str] = None) -> List[str]:
    """Generate synonyms from label name + property hints."""
    upper = label.upper()

    # Direct match
    if upper in _FALLBACK_SYNONYMS:
        return _FALLBACK_SYNONYMS[upper]

    # Try without trailing S
    if upper.endswith("S") and upper[:-1] in _FALLBACK_SYNONYMS:
        return _FALLBACK_SYNONYMS[upper[:-1]]

    # Property-based heuristics
    syns = [label.lower()]
    if label.lower().endswith("s"):
        syns.append(label.lower()[:-1])
    else:
        syns.append(label.lower() + "s")

    if properties:
        prop_str = " ".join(p.lower() for p in properties)
        if any(w in prop_str for w in ["doctor", "physician", "specialty"]):
            syns.extend(["physician", "doc", "clinician"])
        if any(w in prop_str for w in ["amount", "bill", "charge", "fee"]):
            syns.extend(["bill", "fee", "cost", "charge"])
        if any(w in prop_str for w in ["patient", "ipid", "admission"]):
            syns.extend(["patient", "client", "case"])
        if any(w in prop_str for w in ["medicine", "drug", "dose"]):
            syns.extend(["medicine", "drug", "meds", "rx"])

    # CamelCase / underscore split
    parts = re.findall(r'[A-Z][a-z]+|[a-z]+|[A-Z]+', label)
    if len(parts) > 1:
        syns.append(" ".join(p.lower() for p in parts))
        syns.append("".join(p[0].lower() for p in parts))

    return list(dict.fromkeys(syns))  # dedupe preserving order


class TTLGeneratorLLM:
    """Generates TTL with smart synonyms."""

    def __init__(self, llm_client: LLMClient = None):
        self.llm = llm_client or LLMClient(
            api_url=config.MODEL_2_URL, api_token=config.HF_API_TOKEN,
            model_id=config.MODEL_2_ID, model_name=config.MODEL_2_NAME,
        )

    def generate(self, current_ttl: str, change_events: List[Dict], property_details: Dict[str, List[str]] = None) -> str:
        change_summary = "\n".join(f"- {e.get('title', '?')}: {e.get('description', '')}" for e in change_events)
        prop_text = "\n".join(f"{l}: {', '.join(ps)}" for l, ps in (property_details or {}).items()) or "None"

        # Get sample data for smarter synonyms
        sample = self._get_sample_values(property_details)

        system = SYSTEM_PROMPT.format(current_ttl_excerpt=current_ttl[:2500])
        user = USER_PROMPT.format(change_summary=change_summary, property_details=prop_text, sample_data=sample)

        try:
            raw = self.llm.generate_ttl(system_prompt=system, user_prompt=user)
        except Exception as e:
            logger.error("LLM TTL gen failed: %s — using fallback", e)
            return self._full_fallback(change_events, property_details)

        cleaned = re.sub(r"```(?:ttl|turtle)?\s*\n?", "", raw)
        cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE).strip()

        if not cleaned:
            return self._full_fallback(change_events, property_details)

        # Ensure synonyms exist for every label
        if property_details:
            cleaned = self._ensure_synonyms(cleaned, property_details)

        return cleaned

    def _get_sample_values(self, property_details: Dict[str, List[str]] = None) -> str:
        """Get sample values from Neo4j to help LLM generate smarter synonyms."""
        if not property_details:
            return ""
        try:
            neo4j = Neo4jClient()
            lines = ["SAMPLE DATA FROM NEO4J:"]
            for label, props in property_details.items():
                sample = neo4j.run_query(f"MATCH (n:`{label}`) RETURN n LIMIT 2")
                if sample:
                    lines.append(f"  {label} sample: {[dict(s['n']) for s in sample[:2]]}")
            return "\n".join(lines) if len(lines) > 1 else ""
        except Exception:
            return ""

    def _ensure_synonyms(self, ttl: str, property_details: Dict[str, List[str]]) -> str:
        """Inject fallback synonyms for any label missing skos:altLabel."""
        for label, props in property_details.items():
            has_syns = bool(re.search(
                rf'mapsToNeo4j\s+"?{re.escape(label)}"?.*?skos:altLabel',
                ttl, re.DOTALL | re.IGNORECASE
            ))
            if not has_syns:
                logger.info("Injecting fallback synonyms for %s", label)
                syns = _smart_fallback_synonyms(label, props)
                syn_str = " , ".join(f'"{s}"' for s in syns)

                # Try to inject after mapsToNeo4j line
                pattern = rf'(hcb:mapsToNeo4j\s+"?{re.escape(label)}"?\s*)(\.)'
                repl = rf'\1;\n    skos:altLabel    {syn_str} .'
                new = re.sub(pattern, repl, ttl, count=1, flags=re.IGNORECASE)
                if new != ttl:
                    ttl = new
                else:
                    # Append standalone
                    pascal = label[0].upper() + label[1:].lower()
                    ttl += f'\n\nhcb:{pascal} skos:altLabel {syn_str} .\n'
        return ttl

    def _full_fallback(self, events: List[Dict], props: Dict[str, List[str]] = None) -> str:
        """Pure Python TTL generation when LLM fails."""
        if not props:
            props = {}
            for e in events:
                ch = e.get("changes", {})
                if isinstance(ch, dict) and ch.get("label"):
                    props[ch["label"]] = ch.get("properties", [])

        lines = []
        for label, prop_list in props.items():
            pascal = label[0].upper() + label[1:].lower()
            syns = _smart_fallback_synonyms(label, prop_list)
            syn_str = " , ".join(f'"{s}"' for s in syns)

            parent = "hcb:Entity"
            u = label.upper()
            if any(t in u for t in ["PATIENT", "DOCTOR", "NURSE", "STAFF"]): parent = "hcb:Person"
            elif any(t in u for t in ["DEPARTMENT", "WARD", "UNIT"]): parent = "hcb:Organization"
            elif any(t in u for t in ["CHARGE", "BILL", "PAYMENT"]): parent = "hcb:FinancialRecord"
            elif any(t in u for t in ["SERVICE", "PROCEDURE", "TEST"]): parent = "hcb:BillableItem"

            lines.append(f'hcb:{pascal} a owl:Class ;')
            lines.append(f'    rdfs:subClassOf  {parent} ;')
            lines.append(f'    rdfs:label       "{pascal}" ;')
            lines.append(f'    rdfs:comment     "Auto-generated for Neo4j :{label}." ;')
            lines.append(f'    hcb:mapsToNeo4j  "{label}" ;')
            lines.append(f'    skos:altLabel    {syn_str} .')
            lines.append('')

            for p in prop_list:
                pc = re.sub(r'[^a-zA-Z0-9_]', '', p)
                xsd = "xsd:string"
                pl = p.lower()
                if any(t in pl for t in ["id", "count", "number"]): xsd = "xsd:integer"
                elif any(t in pl for t in ["amount", "price", "cost", "rate"]): xsd = "xsd:double"
                elif any(t in pl for t in ["date", "time"]): xsd = "xsd:dateTime"

                lines.append(f'hcb:{pc} a owl:DatatypeProperty ;')
                lines.append(f'    rdfs:label "{p}" ; rdfs:domain hcb:{pascal} ; rdfs:range {xsd} ;')
                lines.append(f'    hcb:mapsToNeo4j "{p}" .')
                lines.append('')

        return "\n".join(lines)
