"""
TTL Version Control.
Stores COMPLETE TTL files as versions (not patches/diffs).
v1 = base healthcare_billing.ttl
v2 = base + new classes from CSV import
Each version is a full, standalone .ttl file.
"""

import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import config

logger = logging.getLogger(__name__)


class TTLVersionControl:
    """Manages full-file TTL versions."""

    def __init__(self):
        self.ttl_file = config.TTL_FILE_PATH
        self.versions_dir = config.STORAGE_DIR / "ttl_versions"
        self.versions_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.versions_dir / "manifest.json"
        self._ensure_v1()

    def _ensure_v1(self):
        """If no versions exist and base TTL exists, create v1 from it."""
        manifest = self._load_manifest()
        if manifest["versions"] and len(manifest["versions"]) > 0:
            return

        if self.ttl_file.exists():
            content = self.ttl_file.read_text(encoding="utf-8")
            self._create_version("Base ontology", content, is_init=True)
            logger.info("Created TTL v1 from base file: %s", self.ttl_file)

    def _load_manifest(self) -> Dict:
        if self.manifest_path.exists():
            try:
                return json.loads(self.manifest_path.read_text())
            except Exception:
                pass
        return {"currentVersion": 0, "activeVersion": 0, "versions": []}

    def _save_manifest(self, manifest: Dict):
        self.manifest_path.write_text(json.dumps(manifest, indent=2, default=str))

    def _create_version(self, description: str, content: str, is_init: bool = False) -> Dict:
        manifest = self._load_manifest()
        new_num = manifest["currentVersion"] + 1
        label = f"v{new_num}"
        filename = f"{label}.ttl"
        filepath = self.versions_dir / filename

        # Write full TTL file
        filepath.write_text(content, encoding="utf-8")

        # Mark all as inactive
        for v in manifest["versions"]:
            v["isActive"] = False

        entry = {
            "version": label,
            "number": new_num,
            "filename": filename,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "description": description,
            "sizeBytes": len(content.encode("utf-8")),
            "isActive": True,
        }

        manifest["versions"].insert(0, entry)
        manifest["currentVersion"] = new_num
        manifest["activeVersion"] = new_num
        self._save_manifest(manifest)

        # Also update the main TTL file to match the new version
        if not is_init:
            try:
                self.ttl_file.write_text(content, encoding="utf-8")
            except Exception as e:
                logger.warning("Could not update main TTL file: %s", e)

        return entry

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_current(self) -> str:
        """Read the active TTL version content."""
        manifest = self._load_manifest()
        active = next((v for v in manifest["versions"] if v["isActive"]), None)
        if active:
            path = self.versions_dir / active["filename"]
            if path.exists():
                return path.read_text(encoding="utf-8")

        # Fallback to main file
        if self.ttl_file.exists():
            return self.ttl_file.read_text(encoding="utf-8")
        return ""

    def save_version(self, new_ttl_section: str, change_summary: str = "") -> Dict:
        """
        Create a new version by APPENDING new_ttl_section to the current active version.
        The result is a COMPLETE new file = old content + new section.
        """
        current_content = self.get_current()
        separator = f"\n\n# --- {change_summary} ({datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}) ---\n"
        full_content = current_content + separator + new_ttl_section + "\n"

        entry = self._create_version(change_summary, full_content)
        logger.info("TTL version %s created: %s", entry["version"], change_summary)
        return entry

    def save_full_version(self, full_content: str, description: str) -> Dict:
        """Save a complete TTL file as a new version (used by synonym editor)."""
        entry = self._create_version(description, full_content)
        return entry

    def list_versions(self) -> List[Dict]:
        manifest = self._load_manifest()
        return manifest["versions"]

    def get_active_version(self) -> str:
        manifest = self._load_manifest()
        return f"v{manifest['activeVersion']}" if manifest["activeVersion"] else "v1"

    def get_version_content(self, version_label: str) -> Optional[str]:
        manifest = self._load_manifest()
        entry = next((v for v in manifest["versions"] if v["version"] == version_label), None)
        if not entry:
            return None
        path = self.versions_dir / entry["filename"]
        return path.read_text(encoding="utf-8") if path.exists() else None

    def switch_version(self, version_label: str) -> bool:
        """Switch active version. Updates main TTL file + reimports to n10s."""
        manifest = self._load_manifest()
        found = False

        for v in manifest["versions"]:
            if v["version"] == version_label:
                v["isActive"] = True
                manifest["activeVersion"] = v["number"]
                found = True
            else:
                v["isActive"] = False

        if not found:
            return False

        self._save_manifest(manifest)

        # Update main TTL file
        content = self.get_version_content(version_label)
        if content:
            try:
                self.ttl_file.write_text(content, encoding="utf-8")
                logger.info("Main TTL file updated to %s", version_label)
            except Exception as e:
                logger.warning("Could not update main TTL: %s", e)

            # Reimport to n10s
            try:
                from backend.core.n10s_manager import N10sManager
                n10s = N10sManager()
                from backend.ontology_manager.ttl_validator import TTLValidator
                validator = TTLValidator()
                full_import = validator.STANDARD_PREFIXES + "\n" + content
                n10s.import_ttl_inline(full_import)
                logger.info("n10s reimported %s", version_label)
            except Exception as e:
                logger.warning("n10s reimport failed: %s", e)

        return True
