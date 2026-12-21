"""Negative controls for the offline publisher prose alignment pilot."""

from hashlib import sha256
import unittest

from reflowbench.edition import align_prose, candidate_result, legacy_misses, tex_prose

try:
    import pymupdf
except ImportError:
    pymupdf = None


def passage(index):
    return " ".join(f"word{index}{letter}" for letter in "abcdefgh")


def document():
    return [(f"paragraph:{index}", [passage(index)]) for index in range(15)]


class EditionTests(unittest.TestCase):
    def test_page_positions_include_cross_page_matches(self):
        units = document()
        pages = [" ".join(parts[0] for _, parts in units[:5]),
                 " ".join(parts[0] for _, parts in units[5:10]),
                 " ".join(parts[0] for _, parts in units[10:])]
        leading, tail = pages[1].split(" ", 4)[0:4], pages[1].split(" ", 4)[4]
        pages[0] += " " + " ".join(leading)
        pages[1] = tail
        summary, details = align_prose(units, pages)
        self.assertEqual(summary["status"], "distributed_prose_evidence")
        self.assertEqual(summary["counts"], {"ordered": 15})
        self.assertEqual(details["samples"][5]["pdf"], [{"page": 1, "page_word": 41, "end_page": 2}])

    def test_missing_bands_and_reversed_order(self):
        units = document()
        partial, _ = align_prose(units, [passage(i) for i in range(9)])
        self.assertEqual(partial["status"], "insufficient_distributed_evidence")
        self.assertIn("sparse_source_band", partial["flags"])
        reordered, _ = align_prose(units, [passage(i) for i in reversed(range(15))])
        self.assertEqual(reordered["counts"], {"ordered": 1, "out_of_order": 14})
        self.assertEqual(reordered["status"], "insufficient_distributed_evidence")

    def test_repeated_source_or_pdf_matches_do_not_supply_ordered_evidence(self):
        summary, details = align_prose([("a", [passage(0)]), ("b", [passage(1)]),
                                        ("c", [passage(1)])],
                                       [passage(0), passage(1), passage(0)])
        self.assertEqual(summary["counts"], {"ambiguous": 3})
        self.assertEqual([hit["page"] for hit in details["samples"][0]["pdf"]], [1, 3])

    def test_tex_excludes_commands_displays_comments_and_unknown_envs(self):
        source = r"""\title{Body Check}
\begin{document}
% invisible comment
\begin{theorem}[invisible option]
A plain body passage with ample words for sampling.
\begin{equation}
not rendered in this evidence
\end{equation}
\end{theorem}
\begin{mystery}
\begin{mystery}hidden inside nested environment\end{mystery}
hidden outside nested environment
\end{mystery}
\unexpanded{an invisible macro argument}
\input{a-file}
\bibliography{references}
This bibliography tail is outside the evidence scope.
\end{document}
"""
        units, gaps = tex_prose(source)
        self.assertEqual([parts[0].strip() for _, parts in units],
                         ["A plain body passage with ample words for sampling."])
        kinds = {gap["kind"] for gap in gaps}
        self.assertTrue({"tex-external-input", "tex-environment:equation", "tex-environment:mystery",
                         "tex-bibliography-tail"}.issubset(kinds))

    def test_legacy_recovery_is_a_diagnostic(self):
        units = [("a", [passage(1)]), ("b", [passage(2)])]
        altered = passage(2).replace("word2e", "substitution")
        misses = legacy_misses(units, [altered], [passage(1)])
        self.assertEqual([entry["classification"] for entry in misses],
                         ["alternate_text_order_hit", "near_text_variant"])

    @unittest.skipIf(pymupdf is None, "requires the review extra")
    def test_same_title_and_doi_wrong_body_and_changed_bytes(self):
        candidate = "alco-1"
        title = "Body Check"
        base = "https://alco.centre-mersenne.org"
        doi = "10.5802/alco.1"
        with pymupdf.open() as pdf_doc:
            pdf_doc.set_metadata({"title": title})
            for index in range(15):
                page = pdf_doc.new_page()
                page.insert_text((72, 72), f"{title}\n{doi}\n{passage(index + 20)}")
            pdf = pdf_doc.tobytes()
        source = ("\\title{Body Check}\n\\begin{document}\n" +
                  "\n\n".join(parts[0] for _, parts in document()) + "\n\\end{document}").encode()
        pdf_hash = sha256(pdf).hexdigest()
        row = {"id": candidate, "title": title, "url": f"{base}/item/{doi}.pdf",
               "sha256": pdf_hash, "provenance": f"{base}/item/{doi}/"}
        inventory = {"id": candidate, "pdf_sha256": pdf_hash, "status": "retrieved", "kind": "tex",
                     "url": f"{base}/article/{doi}/file/src/tex/ALCO_X.tex"}
        pin = {"pdf_sha256": pdf_hash, "tex_sha256": sha256(source).hexdigest()}
        summary, _ = candidate_result(row, inventory, pin, pdf, source)
        self.assertTrue(all(summary["identity"].values()))
        self.assertEqual(summary["status"], "insufficient_distributed_evidence")
        self.assertEqual(summary["counts"], {"absent": 15})
        self.assertEqual(summary["review"], "required")
        with self.assertRaisesRegex(ValueError, "source SHA-256"):
            candidate_result(row, inventory, pin, pdf, source + b" ")
        with self.assertRaisesRegex(ValueError, "PDF SHA-256"):
            candidate_result(row, inventory, pin, pdf + b" ", source)
