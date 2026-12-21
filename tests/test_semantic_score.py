from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from reflowbench.semantic_score import score_epub


PROSE = {
    "first": "Hier steht der erste ausführliche erklärende Absatz.",
    "second": "Hier steht der zweite ausführliche erklärende Absatz.",
    "third": "Hier steht der dritte ausführliche erklärende Absatz.",
}
NOTES = {"1": "Die Quelle enthält weitere Angaben.", "2": "Diese Aussage erfordert einen Beleg."}


def graph(placements=("inline", "after-paragraph", "section-end", "book-end")):
    nodes = [
        dict(id="h1", kind="heading", text="Einleitung", level=1, parent=None, toc=True),
        dict(id="h2", kind="heading", text="Schluss", level=2, parent="h1", toc=True),
        *(dict(id=key, kind="paragraph", text=text) for key, text in PROSE.items()),
    ]
    for n, anchor in zip(NOTES, ("first", "second")):
        nodes.extend([
            dict(id=f"ref{n}", kind="noteref", text=n, anchor=anchor, target=f"note{n}"),
            dict(id=f"note{n}", kind="note", text=NOTES[n], label=n,
                 marker=f"ref{n}", placements=list(placements)),
        ])
    return {"id": "synthetic", "nodes": nodes,
            "order": [["first", "second"], ["second", "third"]]}


def paragraph(key, number="", href=None, typed=True):
    link = ""
    if number:
        type_attr = ' epub:type="noteref"' if typed else ""
        link = f'<a id="ref{number}" href="{href}"{type_attr}>[{number}]</a>'
    return f'<p>{PROSE[key]}{link}</p>'


def body(n, href=None, inline=False, typed=True):
    tag = "span" if inline else "aside"
    type_attr = ' role="doc-footnote"' if typed else ""
    back = f'<a href="{href or f"#ref{n}"}" role="doc-backlink">↩</a>'
    return f'<{tag} id="note{n}"{type_attr}>{n}. {NOTES[n]} {back}</{tag}>'


def make_epub(tmp_path, placement="book-end", *, damage="", typed=True):
    path = tmp_path / "synthetic.epub"
    h1 = "<h1 id='h1'>Einleitung</h1>"
    h2 = "<h2 id='h2'>Schluss</h2>"
    if damage == "heading":
        h2 = "<h3 id='h2'>Schluss</h3>"
    if damage == "hierarchy":
        h2 = "<h1 id='h2'>Schluss</h1>"
    targets = {n: f'{"notes.xhtml" if placement == "book-end" else ""}#note{n}' for n in NOTES}
    if damage == "swapped":
        targets["1"], targets["2"] = targets["2"], targets["1"]
    first = paragraph("first", "1", targets["1"], typed)
    second = paragraph("second", "2", targets["2"], typed)
    third = paragraph("third")
    if damage == "anchor":
        first = paragraph("first")
        misplaced = paragraph("second", "1", targets["1"]).split("<a", 1)[1]
        second = second[:-4] + "<a" + misplaced
    if damage == "numbered":
        first = paragraph("first")[:-4] + '<sup>1</sup></p>'
    note1 = body("1", "missing.xhtml#ref1" if damage == "backlink" else
                 ("chapter.xhtml#ref1" if placement == "book-end" else None),
                 placement == "inline", typed)
    note2 = body("2", "chapter.xhtml#ref2" if placement == "book-end" else None,
                 placement == "inline", typed)
    if damage == "missing":
        note1 = ""
    if placement == "inline":
        content, end = first[:-4] + note1 + "</p>" + second[:-4] + note2 + "</p>" + third, ""
    elif placement == "after-paragraph":
        content, end = first + note1 + second + note2 + third, ""
    elif placement == "section-end":
        content, end = first + second + third + note1 + note2, ""
    else:
        content, end = first + second + third, note1 + note2
    other = "h1" if damage == "nav-target" else "h2"
    label = "Anhang" if damage == "nav-label" else "Schluss"
    nested = f'<ol><li><a href="chapter.xhtml#{other}">{label}</a></li></ol>'
    toc = f'<nav epub:type="toc"><ol><li><a href="chapter.xhtml#h1">Einleitung</a>{nested}</li></ol></nav>'

    def html(text):
        return ('<html xmlns="http://www.w3.org/1999/xhtml" '
                'xmlns:epub="http://www.idpf.org/2007/ops"><body>' + text + '</body></html>')

    members = {"chapter": html(h1 + content + h2 + "<p>Weitere Informationen folgen.</p>"),
               "nav": html(toc), "notes": html(end)}
    spine = '<itemref idref="chapter"/>'
    if end:
        spine += '<itemref idref="notes" linear="no"/>'
    manifest = "".join(f'<item id="{key}" href="{key}.xhtml" media-type="application/xhtml+xml"'
                       + (' properties="nav"' if key == "nav" else '') + '/>' for key in members)
    with ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml",
                         '<container><rootfiles><rootfile full-path="OEBPS/package.opf"/>'
                         '</rootfiles></container>')
        archive.writestr("OEBPS/package.opf", f"<package><manifest>{manifest}</manifest>"
                         f"<spine>{spine}</spine></package>")
        for name, value in members.items():
            archive.writestr(f"OEBPS/{name}.xhtml", value)
    return path



class SemanticScoreTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def test_equivalent_placements(self):
        truth = graph()
        baseline = {}
        for placement in ("inline", "after-paragraph", "section-end", "book-end"):
            for typed in (True, False):
                with self.subTest(placement=placement, typed=typed):
                    epub = make_epub(self.path, placement, typed=typed)
                    result = score_epub(epub, truth)
                    self.assertEqual(result, baseline.setdefault(typed, result))
                    strict = score_epub(epub, graph((placement,)))
                    self.assertEqual(strict["notes"]["placement"]["matched"], 2)
                    for metric in ("body_text", "marker", "forward", "round_trip",
                                   "placement", "complete"):
                        self.assertEqual(result["notes"][metric]["matched"], 2, metric)
                    self.assertEqual(result["main_order"]["matched"], 2)
                    self.assertEqual(result["headings"]["levels"]["matched"], 2)
                    self.assertEqual(result["toc"]["pairs"]["matched"], 2)
                    self.assertEqual(result["toc"]["hierarchy"]["matched"], 2)

    def test_note_damage(self):
        cases = [
            ("missing", (1, 2, 1, 1, 1)),
            ("backlink", (2, 2, 2, 1, 2)),
            ("swapped", (2, 2, 0, 0, 0)),
            ("numbered", (2, 1, 1, 1, 1)),
            ("anchor", (2, 1, 1, 1, 1)),
        ]
        for damage, counts in cases:
            with self.subTest(damage=damage):
                notes = score_epub(make_epub(self.path, damage=damage), graph())["notes"]
                keys = ("body_text", "marker", "forward", "round_trip", "placement")
                self.assertEqual(tuple(notes[key]["matched"] for key in keys), counts)

    def test_subparagraph_anchor(self):
        truth = graph()
        truth["nodes"][2]["text"] = "der erste ausführliche"
        epub = make_epub(self.path)
        with ZipFile(epub) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        chapter = "OEBPS/chapter.xhtml"
        first = paragraph("first", "1", "notes.xhtml#note1")
        marker = first[first.index("<a "):first.index("</p>")]
        for text, expected in [
            (f"<p>Hier steht der erste {marker}ausführliche erklärende Absatz.</p>", 2),
            (f"<p>{marker}{PROSE['first']}</p>", 1),
        ]:
            with self.subTest(expected=expected):
                content = members[chapter].replace(first.encode(), text.encode())
                with ZipFile(epub, "w") as archive:
                    for name, value in members.items():
                        archive.writestr(name, content if name == chapter else value)
                notes = score_epub(epub, truth)["notes"]
                self.assertEqual(notes["marker"]["matched"], expected)

    def test_marker_offset_in_same_paragraph(self):
        truth = graph()
        truth["nodes"][5]["offset"] = len("Hier steht der erste")
        epub = make_epub(self.path)
        with ZipFile(epub) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        chapter = "OEBPS/chapter.xhtml"
        first = paragraph("first", "1", "notes.xhtml#note1")
        marker = first[first.index("<a "):first.index("</p>")]
        for cut, expected in [(truth["nodes"][5]["offset"], 2), (len(PROSE["first"]), 1)]:
            with self.subTest(cut=cut):
                text = f"<p>{PROSE['first'][:cut]}{marker}{PROSE['first'][cut:]}</p>"
                with ZipFile(epub, "w") as archive:
                    for name, value in members.items():
                        if name == chapter:
                            value = value.replace(first.encode(), text.encode())
                        archive.writestr(name, value)
                notes = score_epub(epub, truth)["notes"]
                self.assertEqual(notes["complete"]["matched"], expected)

    def test_order_allows_independent_heads_but_checks_transitive_precedence(self):
        truth = graph()
        truth["nodes"].append(dict(id="h3", kind="heading", text="Weiteres", level=1,
                                   parent=None, toc=True))
        truth["order"] += [["h1", "first"], ["third", "h2"]]
        epub = make_epub(self.path)
        with ZipFile(epub) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        cases = [("h3", "h1", "h2"), ("h1", "h2", "h3"), ("h2", "h3", "h1")]
        labels = {"h1": "Einleitung", "h2": "Schluss", "h3": "Weiteres"}
        for index, order in enumerate(cases):
            with self.subTest(order=order):
                tag = "<h1 id='{key}'>{label}</h1>"
                headings = "".join(tag.format(key=key, label=labels[key]) for key in order)
                entries = "".join(f'<li><a href="chapter.xhtml#{key}">{labels[key]}</a></li>'
                                  for key in order)
                with ZipFile(epub, "w") as archive:
                    for name, value in members.items():
                        if name.endswith("/chapter.xhtml"):
                            value = value[:value.index(b"<body>") + 6] + headings.encode() + b"</body></html>"
                        elif name.endswith("/nav.xhtml"):
                            value = (value[:value.index(b"<ol>")] + b"<ol>" + entries.encode()
                                     + b"</ol></nav></body></html>")
                        archive.writestr(name, value)
                result = score_epub(epub, truth)
                for dimension in ("headings", "toc"):
                    self.assertEqual(result[dimension]["labels"]["matched"], 3)
                    metric = result[dimension]["order"]
                    self.assertEqual((metric["matched"], metric["expected"], metric["eligible"]),
                                     (int(index < 2), 1, 1))

    def test_disallowed_placement_preserves_round_trip(self):
        notes = score_epub(make_epub(self.path), graph(("inline",)))["notes"]
        self.assertEqual(notes["round_trip"]["matched"], 2)
        self.assertEqual(notes["placement"]["matched"], 0)

    def test_structure_damage(self):
        cases = [
            ("heading", "headings", "levels"),
            ("hierarchy", "headings", "hierarchy"),
            ("nav-target", "toc", "targets"),
            ("nav-target", "toc", "pairs"),
            ("nav-label", "toc", "labels"),
            ("nav-label", "toc", "pairs"),
        ]
        for damage, dimension, metric in cases:
            with self.subTest(damage=damage, dimension=dimension, metric=metric):
                result = score_epub(make_epub(self.path, damage=damage), graph())
                self.assertEqual(result[dimension][metric]["matched"], 1)

    def test_flattened_notes_get_text_only_credit_once_per_occurrence(self):
        epub = make_epub(self.path)
        with ZipFile(epub) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        chapter = "OEBPS/chapter.xhtml"
        for number, key in zip(NOTES, ("first", "second")):
            marker = paragraph(key, number, f"notes.xhtml#note{number}")
            members[chapter] = members[chapter].replace(marker.encode(), paragraph(key).encode())
        notes_path = "OEBPS/notes.xhtml"
        opening = members[notes_path].split(b"<body>", 1)[0] + b"<body>"
        # The same exact body is first expected twice with only one physical
        # occurrence. Repeat it physically to earn the second text witness.
        truth = graph()
        truth["nodes"][-1]["text"] = NOTES["1"]
        for expected in (1, 2):
            paragraphs = f"<p>1{NOTES['1']}</p>" * expected
            members[notes_path] = opening + paragraphs.encode() + b"</body></html>"
            with ZipFile(epub, "w") as archive:
                for name, value in members.items():
                    archive.writestr(name, value)
            with self.subTest(expected=expected):
                notes = score_epub(epub, truth)["notes"]
                self.assertEqual(notes["selectable_text"]["matched"], expected)
                self.assertEqual(notes["body_text"]["matched"], 0)
                self.assertEqual(notes["marker"]["matched"], 0)
                self.assertEqual(notes["complete"]["matched"], 0)

    def test_unresolved_and_absent_outputs(self):
        reference = dict(resolved=False, deferred={"uncertainties": 1})
        result = score_epub(None, graph(), reference_state=reference)
        self.assertEqual(result["status"], "unresolved_reference")
        self.assertEqual(score_epub(None, graph(), status="refused")["status"], "refused")
        self.assertEqual(score_epub(self.path / "absent.epub", graph())["status"], "missing")
        bad = self.path / "invalid.epub"
        bad.write_bytes(b"a")
        self.assertEqual(score_epub(bad, graph())["status"], "unreadable_epub")

    def test_internal_round_trip_can_work_for_wrong_body(self):
        epub = make_epub(self.path)
        truth = graph()
        truth["nodes"][-1]["text"] = "Ein anderer Text."
        notes = score_epub(epub, truth)["notes"]
        self.assertEqual(notes["internal_typed_round_trip"]["matched"], 2)
        self.assertEqual(notes["round_trip"]["matched"], 1)

    def test_exploratory_results_carry_deferrals(self):
        reference = dict(resolved=False, deferred={"uncertainties": 1})
        result = score_epub(make_epub(self.path), graph(), reference_state=reference, exploratory=True)
        self.assertEqual(result["status"], "exploratory")
        self.assertEqual(result["deferred"], reference["deferred"])
        self.assertEqual(result["notes"]["round_trip"]["matched"], 2)


if __name__ == "__main__":
    unittest.main()
