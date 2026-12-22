from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase

from reflowbench.reflow_controls import MATH, write_epub
from scripts.math_transfer import assess


CONTEXTS = (
    ("The lab team measured the model at ", ", then used the estimate ", " during the remaining observation period."),
    ("Η ομάδα μέτρησης στο εργαστήριο χρησιμοποίησε ", ", και μετά χρησιμοποίησε το ", " κατά την περίοδο παρατήρησης."),
    ("استخدم فريق القياس في المختبر ", "، ثم استخدم القيمة ", " خلال فترة المراقبة التالية."),
)


class MeaningTest(TestCase):
    def test_seeded_variants_and_content_mutations(self):
        rng = Random(65219)
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "observed.epub"
            for left, separator, right in CONTEXTS:
                for layout in ("plain", "native", "split"):
                    base, first, last, other = rng.sample("abcdefghjkmnpqrtvwxyz", 4)
                    source_formula = (f"<msub><mi mathvariant='italic'>{base}</mi>"
                                      f"<mi mathvariant='italic'>{first}{last}</mi></msub><mo>+</mo><mn>5</mn>")
                    variants = {
                        "italic": (f"{base}<sub>{first}{last}</sub>+5", other, "typography_variant"),
                        "lost_script": (f"{base}{first}{last}+5", other, "content_difference"),
                        "missing_sign": (f"{base}<sub>{first}{last}</sub>5", other, "content_difference"),
                        "changed_operator": (f"{base}<sub>{first}{last}</sub>×5", other, "content_difference"),
                        "moved": (f"{base}+5", f"{other}<sub>{first}{last}</sub>", "content_difference"),
                        "transposed": (f"{base}<sub>{last}{first}</sub>+5", other, "content_difference"),
                        "lookalike": (f"κ<sub>{first}{last}</sub>+5", other, "content_difference"),
                    }
                    for mutation, (observed, second, expected) in variants.items():
                        with self.subTest(context=left, layout=layout, mutation=mutation):
                            text = base + first + last + "+5"
                            nodes, ids = self.reference(left, separator, right, text, source_formula, other)
                            if layout == "native":
                                observed = MATH.format(
                                    f"<msub><mi>{base}</mi><mi>{first}{last}</mi></msub><mo>+</mo><mn>5</mn>"
                                ) if mutation == "italic" else observed
                            join = separator if layout != "split" else separator[:-1] + "</p><p>"
                            write_epub(epub, f"<p>{left}{observed}{join}{second}{right}</p>")
                            before = assess(epub, nodes)
                            after = assess(epub, nodes, meaning_diagnostics=True)
                            meaning = after.pop("meaning")
                            self.assertEqual(before, after)
                            self.assertIs(after["slots"][ids[0]]["after"]["structure"], False)
                            self.assertEqual(meaning[ids[0]]["status"], expected)
                            self.assertEqual(meaning[ids[1]]["status"],
                                             "content_difference" if mutation == "moved" else "exact")

    def reference(self, left, separator, right, text, mathml, other):
        rng = Random(left + text)
        anchor, first, second = (f"alias-{rng.getrandbits(80)}" for _ in range(3))
        second_start = len(left + text + separator)
        return ([
            {"id": anchor, "kind": "paragraph", "text": left + text + separator + other + right},
            {"id": first, "kind": "inline-math", "anchor": anchor, "text": text,
             "offset": len(left), "end": len(left) + len(text), "mathml": MATH.format(mathml)},
            {"id": second, "kind": "inline-math", "anchor": anchor, "text": other,
             "offset": second_start, "end": second_start + len(other), "mathml": MATH.format(f"<mi>{other}</mi>")},
        ], (first, second))

    def test_literal_ellipsis_and_semantically_significant_faces(self):
        left, separator, right = CONTEXTS[0]
        cases = (
            ("u,⋯,v", "<mi>u</mi><mo>,⋯,</mo><mi>v</mi>", "u, . . . ,v", "typography_variant"),
            ("u,⋯,v", "<mi>u</mi><mo>,⋯,</mo><mi>v</mi>", "u, … ,v", "typography_variant"),
            ("u,⋯,v", "<mi>u</mi><mo>,⋯,</mo><mi>v</mi>", "u, . . . . ,v", "content_difference"),
            ("1⋯2", "<mn>1</mn><mo>⋯</mo><mn>2</mn>", "1...2", "content_difference"),
            ("wk", "<msub><mi mathvariant='bold'>w</mi><mi>k</mi></msub>",
             "w<sub>k</sub>", "content_difference"),
            ("Rk", "<msub><mi mathvariant='double-struck'>R</mi><mi>k</mi></msub>",
             "R<sub>k</sub>", "content_difference"),
            ("dk+d", "<msub><mi mathvariant='italic'>d</mi><mi>k</mi></msub><mo>+</mo><mi>d</mi>",
             "d<sub>k</sub>+d", "content_difference"),
            ("q", "<mi>q</mi>", "<i><b>q</b></i>", "exact"),
            ("q", "<mi>q</mi>", "<img src='opaque.png' alt='q'/>", "unknown"),
        )
        with TemporaryDirectory() as folder:
            epub = Path(folder) / "observed.epub"
            for text, mathml, observed, expected in cases:
                with self.subTest(text=text, observed=observed):
                    nodes, (slot, _) = self.reference(left, separator, right, text, mathml, "z")
                    write_epub(epub, f"<p>{left}{observed}{separator}z{right}</p>")
                    result = assess(epub, nodes, meaning_diagnostics=True)
                    self.assertEqual(result["meaning"][slot]["status"], expected)
