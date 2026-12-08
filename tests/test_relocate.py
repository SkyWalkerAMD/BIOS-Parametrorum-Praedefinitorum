"""Metadata-only review regressions and checks against committed question maps."""

import copy
import json
import unittest
from pathlib import Path

from src.bios_patcher.relocate import analyze_str5_conflicts, relocate_setting, resolve_prerequisites


ROOT = Path(__file__).resolve().parents[1]
FORMSET = "11111111-1111-4111-a111-111111111111"
FFS = "22222222-2222-4222-a222-222222222222"
STORE = "33333333-3333-4333-a333-333333333333"


def question(qid, title="Fixture mode"):
    return {
        "module_sha256": "a" * 64, "module_offset": qid * 64, "source_sha256": "b" * 64,
        "ffs_guid": FFS, "formset_guid": FORMSET, "form_id": 71, "form_title": "Fixture form",
        "kind": "OneOf", "prompt": title, "question_id": qid, "prompt_token": 18,
        "store_id": 1, "store": {"kind": "VarStore", "guid": STORE, "name": "fixture", "size": 256},
        "width_bytes": 1, "byte_offset": qid, "bit_scope": False, "within_declared_store": True,
        "callback_flag": False, "conditions": [], "condition_definitions": {},
        "options": [{"text": f'OneOfOption Option: "{label}" Value: {value}', "conditions": []}
                    for value, label in enumerate(("A", "B", "C"))],
    }


def index(*rows):
    return {"board_slug": "metadata-test-only", "cap_sha256": "c" * 64, "records": list(rows)}


def setting(row, value=1):
    return {"module_sha256": row["module_sha256"], "module_offset": row["module_offset"], "value_encoded": value}


def routes(doc, *forms):
    entries = []
    for i, row in enumerate(doc["records"]):
        via = forms[i] if forms else "Fixture menu"
        entries.append({
            "module_sha256": row["module_sha256"], "module_offset": row["module_offset"],
            "complete": True, "evidence": "unit-test:synthetic-menu-metadata", "conditions": [],
            "path": [
                {"formset_guid": FORMSET, "form_title": "Synthetic root", "via": None},
                {"formset_guid": row["formset_guid"], "form_title": row["form_title"], "via": via},
            ],
        })
    return {"board_slug": doc["board_slug"], "cap_sha256": doc["cap_sha256"], "entries": entries}


def equality(qid, value, *, negated=True, line=1, kind="SuppressIf"):
    # A suppressing NOT Eq requires equality for the selected question/option.
    header = "1286" if negated else "1206"
    raw = header + qid.to_bytes(2, "little").hex() + value.to_bytes(2, "little").hex()
    return {"kind": kind, "line": line, "predicate_hex": raw + (" 1702 2902" if negated else "")}


class Relocation(unittest.TestCase):
    def setUp(self):
        self.old = index(question(1))
        self.new = copy.deepcopy(self.old)
        self.new["cap_sha256"] = "d" * 64
        row = self.new["records"][0]
        row.update(module_sha256="e" * 64, module_offset=1500, question_id=501,
                   prompt_token=7, byte_offset=31, store_id=6, form_id=8)
        self.setting = setting(self.old["records"][0])

    def run_match(self):
        return relocate_setting(self.old, self.new, self.setting,
                                source_paths=routes(self.old), target_paths=routes(self.new))

    def test_relocates_after_all_local_ids_and_coordinates_drift(self):
        result = self.run_match()
        self.assertEqual(result["status"], "UNIQUE_STATIC")
        self.assertEqual(result["target"], {"module_sha256": "e" * 64, "module_offset": 1500})
        self.assertEqual(result["target_value_encoded"], 1)
        self.assertEqual(result["decision"], "HOLD_FOR_REVIEW")

    def test_requires_root_to_form_identity_and_rejects_wrong_board(self):
        self.assertEqual(relocate_setting(self.old, self.new, self.setting)["status"], "UNRESOLVED")
        target_paths = routes(self.new, "Another incoming reference")
        result = relocate_setting(self.old, self.new, self.setting,
                                  source_paths=routes(self.old), target_paths=target_paths)
        self.assertEqual(result["status"], "UNRESOLVED")
        target_paths["entries"][0]["path"].pop(0)
        result = relocate_setting(self.old, self.new, self.setting,
                                  source_paths=routes(self.old), target_paths=target_paths)
        self.assertEqual(result["status"], "UNRESOLVED")
        self.new["board_slug"] = "test-sibling"
        self.assertEqual(self.run_match()["status"], "INCOMPATIBLE")

    def test_rejects_ambiguity_in_both_directions(self):
        for doc in (self.old, self.new):
            with self.subTest(cap=doc["cap_sha256"]):
                duplicate = copy.deepcopy(doc["records"][0])
                duplicate["module_offset"] += 17
                doc["records"].append(duplicate)
                self.assertEqual(self.run_match()["status"], "AMBIGUOUS")
                doc["records"].pop()

    def test_missing_competitor_path_cannot_create_false_unique_match(self):
        target_paths = routes(self.new)
        twin = copy.deepcopy(self.new["records"][0])
        twin["module_offset"] += 42
        self.new["records"].append(twin)
        result = relocate_setting(self.old, self.new, self.setting,
                                  source_paths=routes(self.old), target_paths=target_paths)
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertIsNone(result["target"])
        twin["width_bytes"] = None
        self.assertEqual(self.run_match()["status"], "UNRESOLVED")

    def test_storage_guid_callback_kind_width_and_formset_are_checked(self):
        for field, value in (("formset_guid", STORE), ("width_bytes", 2), ("kind", "Numeric"),
                             ("callback_flag", True), ("form_title", "Other")):
            with self.subTest(field=field):
                row = self.new["records"][0]
                before = row[field]
                row[field] = value
                self.assertNotEqual(self.run_match()["status"], "UNIQUE_STATIC")
                row[field] = before
        self.new["records"][0]["store"]["guid"] = FFS
        self.assertEqual(self.run_match()["status"], "UNRESOLVED")

    def test_option_reencoding_and_translation_are_held(self):
        row = self.new["records"][0]
        row["options"][1]["text"] = 'OneOfOption Option: "B" Value: 15'
        result = self.run_match()
        self.assertEqual((result["status"], result["target_value_encoded"]), ("REENCODE_REVIEW", 15))
        row["options"][1]["text"] = 'OneOfOption Option: "Translated B" Value: 1'
        result = self.run_match()
        self.assertEqual((result["status"], result["target_value_encoded"]), ("REENCODE_REVIEW", None))
        row["prompt"] = "Translated fixture mode"
        self.assertEqual(self.run_match()["status"], "UNRESOLVED")

    def test_numeric_codes_need_independent_scale_evidence(self):
        for doc in [self.old, self.new]:
            doc["records"][0].update(kind="Numeric", min_encoded=0, max_encoded=255, step_encoded=1)
        result = self.run_match()
        self.assertEqual(result["status"], "UNIQUE_STATIC")
        self.assertIsNone(result["target_value_encoded"])
        self.new["records"][0]["step_encoded"] = 2
        self.assertEqual(self.run_match()["status"], "REENCODE_REVIEW")

    def test_pin_and_duplicate_coordinate_validation(self):
        with self.assertRaises(ValueError):
            relocate_setting(self.old, self.new, self.setting,
                             source_paths=routes(self.old), target_paths=routes(self.old))
        self.old["records"].append(copy.deepcopy(self.old["records"][0]))
        with self.assertRaises(ValueError):
            self.run_match()

    def test_changed_or_unresolved_guard_cannot_carry_a_code(self):
        gate = equality(7, 2)
        self.new["records"][0]["conditions"] = [gate]
        result = self.run_match()
        self.assertEqual((result["status"], result["target_value_encoded"]), ("UNRESOLVED", None))
        self.old["records"][0]["conditions"] = [gate]
        result = self.run_match()
        self.assertEqual(result["status"], "UNIQUE_STATIC")
        self.assertEqual(result["guard_status"], "REQUIRES_SCOPED_PARENT_REVIEW")
        self.assertIsNone(result["target_value_encoded"])
        for doc in (self.old, self.new):
            doc["records"][0]["conditions"] = [{"kind": "SuppressIf", "predicate_hex": "4602"}]
        result = self.run_match()
        self.assertEqual((result["guard_status"], result["target_value_encoded"]), ("BLOCKED_GUARD", None))


class Prerequisites(unittest.TestCase):
    def setUp(self):
        self.mode, self.source, self.child = (question(1, "Mode"), question(2, "Source"), question(3, "Child"))
        self.child["conditions"] = [equality(2, 1)]
        self.source["conditions"] = [equality(1, 2)]
        self.doc = index(self.mode, self.source, self.child)
        self.request = [setting(self.child, 0)]
        self.approved = [setting(self.mode, 2), setting(self.source, 1)]

    def review(self, **kwargs):
        return resolve_prerequisites(self.doc, self.request, **kwargs)

    def test_suggestions_then_per_setting_opt_in_adds_atomic_closure(self):
        result = self.review()
        self.assertEqual(result["status"], "SUGGESTIONS")
        self.assertEqual(result["added_settings"], [])
        self.assertEqual(result["settings"], self.request)
        self.assertEqual([s["module_offset"] for s in result["suggestions"]], [64, 128])
        for kwargs in ({"complete": True, "approved": self.approved},
                       {"complete": True, "approved": self.approved[:1], "paths": routes(self.doc)},
                       {"complete": True, "approved": [setting(self.mode, 0), self.approved[1]], "paths": routes(self.doc)}):
            with self.subTest(kwargs=kwargs):
                result = self.review(**kwargs)
                self.assertEqual(result["status"], "UNRESOLVED")
                self.assertEqual(result["settings"], self.request)
        result = self.review(complete=True, approved=self.approved, paths=routes(self.doc))
        self.assertEqual(result["status"], "COMPLETE_FOR_REVIEW")
        self.assertEqual(result["added_settings"], self.approved)
        self.assertEqual(result["settings"], self.request + self.approved)
        self.assertEqual(len(self.request), 1)

    def test_explicit_conflict_cycle_external_and_malformed_guards(self):
        conflict = resolve_prerequisites(self.doc, self.request + [setting(self.source, 0)])
        self.assertEqual(conflict["status"], "CONFLICT")
        self.mode["conditions"] = [equality(3, 0)]
        cycle = self.review(complete=True, approved=self.approved, paths=routes(self.doc))
        self.assertIn("DEPENDENCY_CYCLE", [i["code"] for i in cycle["issues"]])
        self.assertEqual(cycle["added_settings"], [])
        for raw in ("1502", "2b02", "1206ffff0001", "4602", "128601000200", "1", "120601000100 4702"):
            with self.subTest(raw=raw):
                self.child["conditions"] = [{"line": 1, "kind": "DisableIf", "predicate_hex": raw}]
                self.assertEqual(self.review()["status"], "UNRESOLVED")

    def test_discrete_ambiguous_numeric_and_duplicate_parent_are_held(self):
        self.child["conditions"] = [equality(1, 0, negated=False)]
        self.assertIn("AMBIGUOUS_PARENT_VALUE", [i["code"] for i in self.review()["issues"]])
        self.mode.update(kind="Numeric", min_encoded=0, max_encoded=255, step_encoded=1)
        self.assertIn("NONDISCRETE_PARENT", [i["code"] for i in self.review()["issues"]])
        twin = copy.deepcopy(self.mode)
        twin["module_offset"] += 21
        self.doc["records"].append(twin)
        self.assertIn("AMBIGUOUS_PARENT", [i["code"] for i in self.review()["issues"]])

    def test_multi_gate_raw_predicate_and_option_scope(self):
        self.source["conditions"] = []
        self.child["conditions"] = []
        # Not(Mode == 2) OR Not(Source == 1) suppresses option A.
        guard = {"kind": "GrayOutIf", "line": 7,
                 "predicate_hex": "128601000200 1702 120602000100 1702 1602 2902"}
        self.child["condition_definitions"] = {"7": guard}
        self.child["options"][0]["conditions"] = [7]
        result = self.review(complete=True, approved=self.approved, paths=routes(self.doc))
        self.assertEqual(result["status"], "COMPLETE_FOR_REVIEW")
        self.assertEqual(result["added_settings"], self.approved)
        result = resolve_prerequisites(self.doc, [setting(self.child, 1)])
        self.assertEqual(result["status"], "SATISFIED")
        del self.child["condition_definitions"]["7"]
        self.assertEqual(self.review()["status"], "UNRESOLVED")

    def test_path_guard_scope_cannot_be_assigned_to_the_child_formset(self):
        self.child["conditions"] = []
        path = routes(self.doc)
        guard = equality(1, 2)
        path["entries"][2]["conditions"] = [guard]
        result = self.review(paths=path)
        self.assertIn("MISSING_GUARD_SCOPE", [i["code"] for i in result["issues"]])
        guard.update({key: self.child[key] for key in ("module_sha256", "formset_guid", "source_sha256")})
        self.assertEqual(self.review(paths=path)["status"], "SUGGESTIONS")
        guard["formset_guid"] = STORE
        self.assertIn("UNKNOWN_PARENT", [i["code"] for i in self.review(paths=path)["issues"]])

    def test_overlapping_storage_and_callback_never_complete(self):
        self.child["byte_offset"] = self.mode["byte_offset"]
        result = self.review(complete=True, approved=self.approved, paths=routes(self.doc))
        self.assertEqual(result["status"], "CONFLICT")
        self.assertEqual(result["added_settings"], [])
        self.child["byte_offset"] = 3
        self.mode["callback_flag"] = True
        result = self.review(complete=True, approved=self.approved, paths=routes(self.doc))
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertIn("UNKNOWN_CALLBACK", [i["code"] for i in result["issues"]])
        self.assertEqual(result["added_settings"], [])
        self.assertEqual(result["suggestions"], [])

    def test_alternatives_can_be_checked_with_explicit_values(self):
        self.source["conditions"] = []
        self.child["conditions"] = [
            {"kind": "DisableIf", "predicate_hex": "128601000200 120602000100 1502 2902"},
        ]
        self.assertEqual(self.review()["status"], "UNRESOLVED")
        safe = self.request + [setting(self.mode, 0), setting(self.source, 1)]
        self.assertEqual(resolve_prerequisites(self.doc, safe)["status"], "SATISFIED")
        conflict = self.request + [setting(self.mode, 2), setting(self.source, 1)]
        self.assertEqual(resolve_prerequisites(self.doc, conflict)["status"], "CONFLICT")


class PublishedMaps(unittest.TestCase):
    def test_wrx90e_same_version_menu_replay(self):
        slug = "asus-pro-ws-wrx90e-sage-se"
        doc = json.loads((ROOT / "boards" / slug / "maps" / "verified.json").read_bytes())
        row = next(r for r in doc["records"] if r["prompt"] == "FCLK Frequency" and r["kind"] == "OneOf")
        self.assertEqual(row["source_sha256"], "e370d6b9395c76f7f263e3c5539c5e48bff5b56f65cd2ecb88760d1f1fefdc11")
        entry = {
            "module_sha256": row["module_sha256"], "module_offset": row["module_offset"],
            "complete": True, "evidence": row["source"] + " lines 67, 70, 431, 600", "conditions": [],
            "path": [{"formset_guid": row["formset_guid"], "form_title": "Setup", "via": None},
                     {"formset_guid": row["formset_guid"], "form_title": "Ai Tweaker", "via": "Ai Tweaker"}],
        }
        paths = {"board_slug": slug, "cap_sha256": doc["cap_sha256"], "entries": [entry]}
        result = relocate_setting(doc, doc, setting(row, 0), source_paths=paths, target_paths=paths)
        self.assertEqual(result["status"], "UNIQUE_STATIC")
        self.assertEqual(result["target"], {"module_sha256": row["module_sha256"], "module_offset": row["module_offset"]})
        self.assertEqual(result["callback_status"], "UNKNOWN_EFFECT")
        self.assertIsNone(result["target_value_encoded"])

    def test_fclk_conflict_all_three_str5_boards(self):
        for slug in ("asus-pro-ws-wrx90e-sage-se", "asus-pro-ws-trx50-sage-wifi", "asus-pro-ws-trx50-sage-wifi-a"):
            doc = json.loads((ROOT / "boards" / slug / "maps" / "verified.json").read_bytes())
            with self.subTest(slug=slug):
                asus = next(r for r in doc["records"] if r["prompt"] == "FCLK Frequency" and r["kind"] == "OneOf")
                cbs = next(r for r in doc["records"] if r["prompt"] == "Infinity Fabric Frequency and Dividers"
                           and r["store"]["name"] == "AmdSetupSTP")
                # These reviewed surfaces encode the same 2000 MHz label differently.
                chosen = [setting(asus, 2000), setting(cbs, 48)]
                result = analyze_str5_conflicts(doc, chosen)
                self.assertEqual(result["status"], "CONFLICT")
                self.assertEqual(result["conflicts"][0]["resource"], "FCLK")
                self.assertIsNone(result["winner"])
                self.assertEqual(analyze_str5_conflicts(doc, chosen[:1])["status"], "NO_KNOWN_CONFLICT")
                self.assertEqual(resolve_prerequisites(doc, chosen)["status"], "CONFLICT")
                # A future CAP must supply its own review of the cross-route relationship.
                result = analyze_str5_conflicts({**doc, "cap_sha256": "f" * 64}, chosen)
                self.assertEqual(result["status"], "UNRESOLVED")

    def test_ppt_conflicts_across_units_and_unclassified_routes_are_held(self):
        slug = "asus-pro-ws-wrx90e-sage-se"
        doc = json.loads((ROOT / "boards" / slug / "maps" / "verified.json").read_bytes())
        asus = next(r for r in doc["records"] if r["prompt"] == "PPT Limit" and r["kind"] == "Numeric")
        cbs = next(r for r in doc["records"] if r["prompt"] == "PPT" and r["store"]["name"] == "AmdSetupSHP")
        aod = next(r for r in doc["records"] if r["prompt"] == "PPT Limit [mW]" and r["store"]["name"] == "AodSetupStp")
        result = analyze_str5_conflicts(doc, [setting(row, 0) for row in (asus, cbs, aod)])
        self.assertEqual(result["status"], "CONFLICT")
        self.assertEqual(result["conflicts"][0]["resource"], "PPT")
        # An equal raw number does not establish equal units or a winning route.
        self.assertIsNone(result["conflicts"][0]["winner"])
        pbo = next(r for r in doc["records"] if r["prompt"] == "PBO Limits" and r["store"]["name"] == "AodSetupStp")
        unresolved = analyze_str5_conflicts(doc, [setting(asus, 0), setting(pbo, 2)])
        self.assertEqual(unresolved["status"], "UNRESOLVED")

    def test_wrx90e_raw_aod_ppt_dependencies(self):
        slug = "asus-pro-ws-wrx90e-sage-se"
        doc = json.loads((ROOT / "boards" / slug / "maps" / "verified.json").read_bytes())
        ppt = next(r for r in doc["records"] if r["prompt"] == "PPT Limit [mW]" and r["store"]["name"] == "AodSetupStp")
        result = resolve_prerequisites(doc, [setting(ppt, 0)])
        self.assertEqual(result["status"], "SUGGESTIONS")
        names = {r["module_offset"]: r["prompt"] for r in doc["records"] if r["module_sha256"] == ppt["module_sha256"]}
        self.assertEqual([(names[s["module_offset"]], s["value_encoded"]) for s in result["suggestions"]],
                         [("Precision Boost Overdrive", 2), ("PBO Limits", 2)])
        self.assertTrue(result["missing_menu_evidence"])
        self.assertEqual(result["added_settings"], [])


if __name__ == "__main__":
    unittest.main()
