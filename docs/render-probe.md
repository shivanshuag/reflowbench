# Rendered EPUB diagnostic

The five-document pilot in render5.json evaluates the Calibre, Vermicell and
PyMuPDF artifacts from matrix50.json. The report records artifact statuses and
hashes, cohort, freeze and matrix hashes, and the Chromium version. Explicit refusals
have a status and hashes with no browser observations. Observations for returned
books sum chapter-level counts within each of four configurations. EPUB spine
documents render independently in spine order.

Run with a sandbox-capable Chrome installation, Node with native WebSocket
support, and the Python environment for this checkout.

Chromium has 45 seconds to start by default. For batches running under heavy
I/O, set `REFLOWBENCH_CHROME_STARTUP_SECONDS` to a whole decimal number from
1 to 300, such as `REFLOWBENCH_CHROME_STARTUP_SECONDS=300`.

    TMPDIR=/dev/shm python -m scripts.render_probe \
      --matrix docs/matrix50.json --ids work/layers5/ids --runs work/pilot50 \
      --freeze work/layers5/freeze.json \
      --freeze-sha256 7004d1575fe53b4a000b98809c7c3d3f5a4fab24b83adce8d5c5e0aaf0f220ca \
      --out work/layers5/render/reproduced.json --proof work/layers5/render/reproduced-proof

    TMPDIR=/dev/shm REFLOWBENCH_BROWSER_TESTS=1 python -m unittest discover \
      -s tests -p test_render_probe.py -v

The probe renders at 360 and 800 CSS pixels wide by 900 pixels high, at
one device pixel per CSS pixel. At each width, it measures native rendering
and a 200% font-size override applied to the body and its descendants
using their original computed sizes. The requested and applied counts check the override for laid-out
text runs. The override preserves explicit dimensions and line-height rules
and exercises text growth within the artifact's CSS. Rendering depends on
the browser and installed fallback fonts.

- **Viewport and local overflow.** A viewport overflow chapter has a
  scrolling element wider than the viewport by more than 1 CSS pixel.
  Text runs are nonblank DOM text nodes with geometrical text rectangles.
  The probe checks their rectangles and image rectangles against overflow
  ancestors and the viewport. Counts distinguish content beyond the
  viewport, content requiring an ancestor's local scroll container, and
  content crossing a hidden or clip boundary. Categories can overlap.
  Normal vertical page scrolling is excluded.
- **Small and missing content.** Text below 12 effective CSS pixels uses
  computed font size adjusted for CSS zoom and estimated transform scale.
  Images are checked for successful intrinsic sizing and displayed dimensions
  under 12 CSS pixels, or displayed width below a quarter of intrinsic
  width. These are screening thresholds. Intrinsic image dimensions vary
  with raster resolution, and the probe cannot read text inside images.
- **Accessibility evidence.** The probe counts root language declarations,
  valid explicit root direction, computed RTL direction and invalid direction
  attributes. It counts visible HTML headings and within-chapter forward
  heading-level jumps, tables with a caption, header cells or at least one
  explicit header association, figures with captions and MathML elements.
  Chromium's accessibility tree provides exposed counts and empty computed
  accessible-name counts for links, selected control roles, images, headings
  and tables. Some roles, including tables, may legitimately have no name.
  Missing, empty and nonblank HTML image alt are separate observations.
  A nonblank alternate or computed name says nothing about equivalence to
  the source. Decorative status, reading order, language correctness,
  table-header completeness and assistive-technology behavior require review.

The harness uses an ephemeral Chrome profile and serves EPUB members from a
read-only loopback HTTP handler without extracting the archive. DevTools filters
requests to the current book and chapter navigation. A restrictive content
security policy disables scripts, plug-ins and frames while allowing packaged
styles, fonts and images. A proxy and resolver restriction provide a second
barrier against remote fetches. The probe leaves controls and links inactive.

The public report contains identifiers, statuses, versions, hashes and counts.
The optional local screenshots show each book's first chapter and the first
chapter with reported overflow or clipping in each configuration. Screenshot
book numbers follow document order and then tool order in the command
(Calibre, Vermicell, PyMuPDF), skipping refusals. Screenshots can contain source
material and belong under the ignored work directory.


## Pilot observations

| Tool | Returned | Refused | Spine chapters | Overflow at 360 px | Overflow at 360 px and 200% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibre | 5 | 0 | 6 | 3 | 4 |
| Vermicell | 4 | 1 | 27 | 0 | 12 |
| PyMuPDF | 5 | 0 | 5 | 0 | 3 |

At 800 CSS pixels, the probe detected no viewport overflow at either font
size. Computed sizes reached 200% of baseline for every measured text run
in both enlarged configurations. The chapter denominators reflect how each
converter split its books, so the pooled counts measure different units.

At 360 CSS pixels and native sizing, Calibre had 452 text runs below 12
effective CSS pixels, Vermicell had one and PyMuPDF had zero. Calibre
exposed seven unnamed links and Vermicell exposed two. All 66 visible
Calibre HTML images had empty alt attributes. Of 50 visible Vermicell HTML
images, 19 had empty alt attributes and 31 had nonblank alt attributes.
PyMuPDF rendered no HTML images in the evaluated spine.
