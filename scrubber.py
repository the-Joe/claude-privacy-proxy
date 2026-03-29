"""
scrubber.py — Shared Presidio scrubbing engine.

Used by both proxy.py (API path) and mcp_server.py (vault-read path).
All detection runs 100% locally using a downloaded spaCy model.
Nothing is transmitted externally during scrubbing.
"""

import json
import re
import logging
from pathlib import Path
from presidio_analyzer import AnalyzerEngine, PatternRecognizer, Pattern
from presidio_anonymizer import AnonymizerEngine

log = logging.getLogger(__name__)

CUSTOM_ENTITIES_FILE = Path(__file__).parent / "custom_entities.json"

SCRUB_ENTITIES = [
    "PERSON",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SSN",
    "CREDIT_CARD",
    "LOCATION",
    "DATE_TIME",
    "NRP",
    "URL",
    "IP_ADDRESS",
    "IBAN_CODE",
    "US_BANK_NUMBER",
    "MEDICAL_LICENSE",
    "COMPANY_NAME",
]


class Scrubber:
    def __init__(self):
        self.analyzer = AnalyzerEngine()
        self.anonymizer = AnonymizerEngine()
        self._load_custom_entities()
        log.info("Scrubber initialized.")

    def _load_custom_entities(self):
        """Load user-defined sensitive terms from custom_entities.json."""
        if not CUSTOM_ENTITIES_FILE.exists():
            return
        try:
            data = json.loads(CUSTOM_ENTITIES_FILE.read_text())
            count = 0
            for entry in data.get("companies", []):
                recognizer = PatternRecognizer(
                    supported_entity="COMPANY_NAME",
                    patterns=[Pattern(
                        name=f"company_{entry['name']}",
                        regex=re.escape(entry["name"]),
                        score=0.95,
                    )]
                )
                self.analyzer.registry.add_recognizer(recognizer)
                count += 1
            if count:
                log.info(f"Loaded {count} custom entity patterns from custom_entities.json")
        except Exception as e:
            log.warning(f"Could not load custom_entities.json: {e}")

    @staticmethod
    def _remove_overlaps(results: list) -> list:
        """
        Greedy non-overlapping span selection.

        Sort by span width descending (wider = more specific wins), then
        by score descending. Walk the list and drop any result whose span
        overlaps — even partially — with an already-accepted span.
        """
        # Wider spans first; ties broken by higher confidence score
        candidates = sorted(results, key=lambda r: (-(r.end - r.start), -r.score))
        accepted = []
        for result in candidates:
            overlaps = any(
                result.start < acc.end and result.end > acc.start
                for acc in accepted
            )
            if not overlaps:
                accepted.append(result)
        return accepted

    def scrub(self, text: str) -> tuple[str, dict]:
        """
        Detect and replace sensitive entities with placeholders.

        Returns:
            (scrubbed_text, entity_map)
            entity_map: { "[ENTITY_TYPE_N]": "original value" }
        """
        if not text or not text.strip():
            return text, {}

        results = self.analyzer.analyze(
            text=text,
            entities=SCRUB_ENTITIES,
            language="en",
        )

        # Greedy non-overlapping selection, then sort right-to-left for
        # safe in-place replacement (later offsets replaced first so earlier
        # offsets remain valid).
        accepted = self._remove_overlaps(results or [])
        accepted.sort(key=lambda r: r.start, reverse=True)

        counters: dict[str, int] = {}
        entity_map: dict[str, str] = {}
        scrubbed = text

        for result in accepted:
            etype = result.entity_type
            counters[etype] = counters.get(etype, 0) + 1
            placeholder = f"[{etype}_{counters[etype]}]"
            original = text[result.start:result.end]
            entity_map[placeholder] = original
            scrubbed = scrubbed[:result.start] + placeholder + scrubbed[result.end:]

        # Belt-and-suspenders SSN pass — Presidio sometimes misses dashed
        # NNN-NN-NNNN patterns. Catch any that slipped through.
        ssn_pattern = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
        for match in reversed(list(ssn_pattern.finditer(scrubbed))):
            if match.group() not in entity_map.values():
                counters["US_SSN"] = counters.get("US_SSN", 0) + 1
                placeholder = f"[US_SSN_{counters['US_SSN']}]"
                entity_map[placeholder] = match.group()
                scrubbed = scrubbed[:match.start()] + placeholder + scrubbed[match.end():]

        log.debug(f"Scrubbed {len(entity_map)} entities.")
        return scrubbed, entity_map

    def restore(self, text: str, entity_map: dict) -> str:
        """Swap placeholders back to original values in a response."""
        for placeholder, original in entity_map.items():
            text = text.replace(placeholder, original)
        return text
