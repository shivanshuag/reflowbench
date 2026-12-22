from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase

from reflowbench.math_displacement import assess_math_displacement, assess_script_relocation
from reflowbench.reflow_controls import MATH, write_epub


LEFT = "The independent measurement in the experiment uses "
RIGHT = " before the remaining observation period begins."
BETWEEN = ", while "


class MathDisplacementTest(TestCase):
    def assess(self, formulas, result, *, duplicate=False, separator=BETWEEN):
        text, nodes = LEFT, []
        for i, (literal, markup) in enumerate(formulas):
            start = len(text)
            text += literal
            nodes.append({"id": f"slot-{i}", "anchor": "paragraph", "kind": "inline-math",
                          "offset": start, "end": len(text), "text": literal,
                          "mathml": MATH.format(markup)})
            if i < len(formulas) - 1:
                text += separator
        nodes.append({"id": "paragraph", "kind": "paragraph", "text": text + RIGHT})
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.epub"
            body = f"<p>{result}</p>"
            if duplicate:
                body += f"<p>{LEFT}{'z' * 300}{RIGHT}</p>"
            write_epub(path, body)
            return assess_math_displacement(path, {"nodes": nodes})

    def test_generated_slot_moves_and_one_sided_controls(self):
        for symbol, base in (("·", "a"), ("×", "q"), ("−", "z"), ("+", "v")):
            with self.subTest(symbol=symbol):
                formulas = [(f"{base}{symbol}b", f"<mi>{base}</mi><mo>{symbol}</mo><mi>b</mi>"),
                            ("k=3", "<mi>k</mi><mo>=</mo><mn>3</mn>")]
                moved = self.assess(formulas, f"{LEFT}{base}b{BETWEEN}k{symbol}=3{RIGHT}")
                self.assertEqual(moved, [{"anchor_id": "paragraph", "slot_ids": ["slot-0", "slot-1"],
                                          "donor_slot_ids": ["slot-0"], "recipient_slot_ids": ["slot-1"],
                                          "candidate_count": 1, "fragment_glyph_count": 1,
                                          "status": "moved_across_slots"}])
                duplicated = self.assess(formulas, f"{LEFT}{base}{symbol}b{BETWEEN}k{symbol}=3{RIGHT}")
                self.assertEqual(duplicated[0]["status"], "duplicated_fragment")
                deleted = self.assess(formulas, f"{LEFT}{base}b{BETWEEN}k=3{RIGHT}")
                self.assertEqual(deleted[0]["status"], "no_matching_fragment")

    def test_script_fragment_in_nearby_prose_is_identified(self):
        formulas = [("q²+1", "<msup><mi>q</mi><mn>2</mn></msup><mo>+</mo><mn>1</mn>")]
        moved = self.assess(formulas, f"{LEFT}q+1 before the<sup>2</sup> remaining observation period begins.")
        self.assertEqual(moved[0]["status"], "moved_to_prose")
        self.assertEqual(moved[0]["recipient_slot_ids"], [])
        flat = self.assess(formulas, f"{LEFT}q+1 before the2 remaining observation period begins.")
        self.assertEqual(flat[0]["status"], "unresolved")

    def test_existing_intact_fraction_alternative_is_recognized(self):
        formulas = [("a/b", "<mfrac><mi>a</mi><mi>b</mi></mfrac>")]
        result = self.assess(formulas, f"{LEFT}a/b{RIGHT}")
        self.assertEqual(result[0]["status"], "intact")

    def test_duplicate_at_donor_start_is_recognized(self):
        formulas = [("−ab", "<mo>−</mo><mi>a</mi><mi>b</mi>"),
                    ("k=3", "<mi>k</mi><mo>=</mo><mn>3</mn>")]
        result = self.assess(formulas, f"{LEFT}−ab{BETWEEN}k−=3{RIGHT}")
        self.assertEqual(result[0]["status"], "duplicated_fragment")

    def test_two_glyph_run_is_detected_as_one_prose_move(self):
        formulas = [("a+βc", "<mi>a</mi><mo>+</mo><mi>β</mi><mi>c</mi>")]
        result = self.assess(formulas, f"{LEFT}ac before the +β remaining observation period begins.")
        self.assertEqual(result[0]["status"], "moved_to_prose")
        self.assertEqual(result[0]["fragment_glyph_count"], 2)

    def test_oversized_duplicate_passage_blocks_evidence(self):
        formulas = [("a+b", "<mi>a</mi><mo>+</mo><mi>b</mi>"),
                    ("k=3", "<mi>k</mi><mo>=</mo><mn>3</mn>")]
        result = self.assess(formulas, f"{LEFT}ab{BETWEEN}k+=3{RIGHT}", duplicate=True)
        self.assertEqual(result[0]["status"], "ambiguous_anchor")

    def test_duplicate_internal_separator_blocks_evidence(self):
        formulas = [("a+b", "<mi>a</mi><mo>+</mo><mi>b</mi>"),
                    ("k=3", "<mi>k</mi><mo>=</mo><mn>3</mn>")]
        result = self.assess(formulas, f"{LEFT}ab{BETWEEN}k+{BETWEEN}=3{RIGHT}")
        self.assertEqual(result[0]["status"], "ambiguous_split")

    def test_repeated_source_fragment_blocks_unique_attribution(self):
        formulas = [("a+b+c", "<mi>a</mi><mo>+</mo><mi>b</mi><mo>+</mo><mi>c</mi>"),
                    ("k=3", "<mi>k</mi><mo>=</mo><mn>3</mn>")]
        result = self.assess(formulas, f"{LEFT}ab+c{BETWEEN}k+=3{RIGHT}")
        self.assertEqual(result[0]["status"], "repeated_fragment")

    def test_same_fragment_has_two_possible_destination_positions(self):
        formulas = [("a+b", "<mi>a</mi><mo>+</mo><mi>b</mi>"),
                    ("k+3", "<mi>k</mi><mo>+</mo><mn>3</mn>")]
        result = self.assess(formulas, f"{LEFT}ab{BETWEEN}k++3{RIGHT}")
        self.assertEqual(result[0]["status"], "ambiguous_fragment")
        self.assertEqual(result[0]["candidate_count"], 2)

    def test_opposite_role_requires_independent_loss_and_intact_neighbor(self):
        rng = Random(99341)
        contexts = (
            ("We checked the reliability of", "during calibration. The team estimated the final value", RIGHT),
            ("Η ομάδα έλεγξε την αξιοπιστία", "κατά τη μέτρηση. Η ομάδα υπολόγισε την τελική τιμή",
             " πριν από το τέλος της εργαστηριακής μέτρησης."),
            ("تحقق الفريق من دقة", "أثناء القياس. حسب الفريق القيمة النهائية",
             " خلال المرحلة الأخيرة من تجربة المراقبة."),
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "role-change.epub"
            for left, middle, right in contexts:
                for role, other in (("sup", "sub"), ("sub", "sup")):
                    base, char, neighbor, replacement = rng.sample("abcdemnpqrvwxyz", 4)
                    donor = f"<m{role}><mi>{base}</mi><mi>{char}</mi></m{role}>"
                    plain = base + char
                    start = len(left + " " + neighbor + " " + middle + " ")
                    nodes = [
                        {"id": "paragraph", "kind": "paragraph",
                         "text": f"{left} {neighbor} {middle} {plain}{right}"},
                        {"id": "neighbor", "kind": "inline-math", "anchor": "paragraph",
                         "text": neighbor, "offset": len(left) + 1, "end": len(left) + 2,
                         "mathml": MATH.format(f"<mi>{neighbor}</mi>")},
                        {"id": "donor", "kind": "inline-math", "anchor": "paragraph",
                         "text": plain, "offset": start, "end": start + len(plain), "mathml": MATH.format(donor)},
                    ]
                    inserted = f"<{other}>{char}</{other}>"
                    for change, (prose, adjacent, old) in {
                        "move": (left + inserted, neighbor, base),
                        "split_move": (left + inserted, neighbor, "</p><p>" + base),
                        "deletion": (left, neighbor, base),
                        "duplication": (left + inserted, neighbor, f"{base}<{role}>{char}</{role}>"),
                        "tampered_neighbor": (left + inserted, replacement, base),
                        "different_glyph": (left + f"<{other}>{replacement}</{other}>", neighbor, base),
                        "same_role": (left + f"<{role}>{char}</{role}>", neighbor, base),
                        "unattached": (left + " " + inserted, neighbor, base),
                    }.items():
                        with self.subTest(language=left, role=role, change=change):
                            write_epub(path, f"<p>{prose} {adjacent} {middle} {old}{right}</p>")
                            result = assess_script_relocation(path, {"nodes": nodes})
                            if change in {"move", "split_move"}:
                                self.assertEqual(result, [{
                                    "anchor_id": "paragraph", "candidate_count": 1, "donor_slot_ids": ["donor"],
                                    "neighbor_slot_ids": ["neighbor"], "status": "candidate_role_change",
                                    "source_role": role, "observed_role": other, "donor_evidence": "exact_remainder",
                                }])
                            else:
                                self.assertEqual(result, [])

    def test_fraction_shell_requires_full_glyph_inventory_and_absent_exponent(self):
        from reflowbench.math_displacement import _script_losses

        equation = {"mathml": MATH.format(
            "<mi>y</mi><mo>=</mo><msup><mrow><mo>(</mo>"
            "<mfrac><mi>x</mi><mrow><mi>v</mi><mo>+</mo><mi>z</mi></mrow></mfrac>"
            "<mo>)</mo></mrow><mi>m</mi></msup>"
        )}
        intact_inventory = tuple((char, ()) for char in "y=(v+zx)")
        self.assertEqual(list(_script_losses(equation, intact_inventory)),
                         [("m", ("sup",), "fenced_fraction_inventory")])
        self.assertEqual(list(_script_losses(equation, intact_inventory[:-2] + ((")", ()),))), [])
        self.assertEqual(list(_script_losses(equation, intact_inventory + (("m", ("sup",)),))), [])
