"""Relationship/persona catalog, type evidence and proof paging on synthetic data."""
import json
import tempfile
import unittest
from pathlib import Path

from self_persona import DIMENSIONS, PersonaStore, dominant_type, parse_evidence
from self_store import Store
from kyf_plugin import persona as catalog


class RelationshipPersonaTests(unittest.TestCase):
    def test_new_dimensions_have_poles_sources_and_thirty_facets(self):
        expected = {"er_reappraise", "er_suppress", "need_auto_sat", "need_auto_frus", "ppr_understand",
                    "ppr_validate", "ppr_care", "cap_ac", "attrib_internal", "attrib_stable", "attrib_global",
                    "narr_agency", "narr_communion", "narr_redemption", "narr_contamination",
                    "ipc_agency", "ipc_communion"}
        self.assertTrue(expected <= set(catalog.ALL_POLES))
        self.assertTrue(expected <= set(catalog.SOURCES))
        self.assertEqual(len(catalog.FACET_DIMENSIONS), 30)
        self.assertTrue(all(key in catalog.ALL_POLES and catalog.SOURCES[key] for key in catalog.FACET_KEYS))
        self.assertTrue(expected <= {key for key, _ in DIMENSIONS})

    def test_conflict_evidence_and_dominance(self):
        items = [{"text": "我们各让一步吧", "context": {"before": [], "after": []}}]
        proposed = {"evidence": [{"i": 0, "key": "conflict", "kind": "support", "value": "合作", "topic": "",
                                  "scope": "这次分歧", "quote": "各让一步", "reason": "双方共同解决"}]}
        accepted = parse_evidence(items)(json.dumps(proposed, ensure_ascii=False))
        self.assertEqual([(row["key"], row["value"]) for row in accepted], [("conflict", "合作")])
        proposed["evidence"][0]["value"] = "讨好型"
        self.assertEqual(parse_evidence(items)(json.dumps(proposed, ensure_ascii=False)), [])
        evidence = [{"value": "合作", "time": day * 86400000} for day in (1, 2, 3)]
        self.assertEqual(dominant_type(evidence), {"type": "合作", "count": 3})
        self.assertIsNone(dominant_type(evidence[:2]))
        self.assertIsNone(dominant_type(evidence + [{"value": "回避", "time": 4 * 86400000},
                                                    {"value": "回避", "time": 5 * 86400000}, {"value": "回避", "time": 6 * 86400000}]))

    def test_type_evidence_pages_split_dominant_and_other_types(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(Path(folder.name), "synthetic-account")
        self.addCleanup(store.close)
        persona = PersonaStore(store)
        proofs = []
        for index, (value, time) in enumerate((("合作", 1000), ("合作", 2000), ("合作", 3000), ("回避", 4000))):
            proofs.append({"eid": f"sp_{index}", "key": "conflict", "kind": "support", "value": value,
                           "topic": "", "scope": "这次分歧", "id": f"m{index}", "time": time,
                           "quote": value, "reason": "合成冲突行为"})
        inference = {"text": "这几次分歧以合作为主", "confidence": "有一定依据", "scope": "这几次分歧",
                     "position": None, "counts": {}, "types": {"竞争": 0, "合作": 3, "妥协": 0, "回避": 1, "迁就": 0},
                     "dominant": {"type": "合作", "count": 3}, "evidence": [], "counter": []}
        dimensions = {key: (None, inference if key == "conflict" else None) for key, _ in DIMENSIONS + persona.reports}
        persona.begin("synthetic-identity", {})
        persona.publish("synthetic-identity", dimensions, {}, evidence=proofs)
        view = persona.view()
        self.assertEqual(view["dimensions"][-1]["key"], "conflict")
        self.assertEqual(view["dimensions"][-1]["inference"]["dominant"], {"type": "合作", "count": 3})
        support = persona.evidence_page("conflict", side="evidence")
        counter = persona.evidence_page("conflict", side="counter")
        self.assertEqual([row["quote"] for row in support["items"]], ["合作", "合作", "合作"])
        self.assertEqual([row["quote"] for row in counter["items"]], ["回避"])


if __name__ == "__main__":
    unittest.main()
