# Ideal EPUB editorial specification

Version 0.1 draft

This specification defines the editorial target from the rendered source
independently of converters and their output. See the companion
[ground-truth guidance](ground-truth.md).

**MUST** defines a requirement, **SHOULD** the default unless an exception
is justified in the annotation, and **MAY** an acceptable option. Prioritize
intentional concealment, then visible meaning and relationships, then reading
flow and presentation. MUST takes precedence over SHOULD and MAY.

## Profiles

- **Reflowable.** Use this profile when meaningful content and relationships
  can survive changes in viewport size. Local visual fallbacks MAY represent
  elements with essential spatial relationships.
- **Refusal.** Use this profile when the work depends throughout on fixed
  spatial relationships or when essential content or order cannot be
  established and local visual fallbacks cannot preserve it. Record the
  affected regions and reasons. Local uncertainty SHOULD trigger local review.
  Record editorial refusal separately from converter refusals, errors, and
  timeouts.

## Evidence and dispositions

Under the case's documented rendering conditions, visible marks govern
transcription and inclusion. Authored files, tags, text layers, and OCR MAY
resolve uncertainty when consistent with rendered evidence. Record material
conflicts, the evidence considered, and why the chosen reading prevails.
Mark materially ambiguous decisions for review.

Text or images wholly outside the page, hidden in invisible layers, or
fully covered MUST be excluded. OCR or text layers MAY transcribe visible
marks. Ordinary overlap may be interpreted using visible evidence. Redacted
or intentionally concealed content MUST remain concealed in all EPUB assets,
selectable text, navigation, metadata, accessibility descriptions, and
published annotations. Visual fallbacks MUST preserve the visible occlusion
even when their images are extracted or magnified.

Each adjudicated unit MUST have a stable case-scoped ID and source page and
region evidence. IDs remain stable across corrections to text and output
order. Record supersession when units split or merge. Give repeated source
occurrences separate IDs and use IDs for relationships. Record source
position separately from intended reading position.

| Disposition | Required record or outcome |
| --- | --- |
| retain | Preserve visible content and role in the reading flow. |
| exclude | Omit the unit and record the reason. |
| relocate | Preserve it at a documented destination and preserve references. |
| visual | Preserve visible presentation and provide an accessible equivalent suited to the content. |
| needs-review | Record the uncertainty, visible evidence, and plausible alternatives. |

## Content and structure

- **Reading flow.** Reconstruct paragraphs, lists, heading levels, and
  sections across page and column boundaries. Use continuation cues and
  the visible argument or narrative to establish order. Anchor sidebars
  where they are meaningful. Record competing orders if the evidence
  leaves them unresolved.
- **Repeats and page furniture.** Exclude decorative running heads, footers,
  standalone folios, and watermarks. Retain an occurrence with an independent
  reading role, such as a refrain or quoted repetition. Preserve substantive
  watermark text, such as a status designation. Source folios MAY survive as
  semantic page breaks and a page list for citation or navigation.
- **Hyphenation.** Remove a hyphen introduced solely by wrapping and join
  the word. Retain lexical hyphens, dashes, signs, and intentional breaks.
  Use visible repetitions as evidence and flag meaning-changing uncertainty.
- **Math.** Keep inline expressions within the sentence and display math in
  blocks. Preserve notation, equation labels, and reference targets. Prefer
  semantic text for simple notation and structured math where faithful and
  usable. Use a visual fallback with a meaningful accessible equivalent
  where essential notation requires it.
- **Tables and figures.** Preserve units, spanning cells, header associations,
  and meaningful figures. Linearize or split a complex table only when
  relationships survive. If spatial structure is essential, use a visual
  fallback with structured data or an equivalent description. Associate
  captions, labels, and credits with the corresponding figure or table.
- **Code and bidirectional text.** Preserve code characters, indentation,
  and meaningful line breaks. Retain line numbers that serve references.
  Encode bidirectional text in logical order and identify language and
  direction where applicable. Inspect mixed-direction punctuation, numbers,
  formulas, and code in the rendered EPUB.
- **Navigation and notes.** Provide a linked table of contents that follows
  the visible heading hierarchy and use spine order that follows the
  intended reading sequence. Preserve note markers, unique targets, and
  return paths. Footnotes MAY move to endnotes. Original endnotes SHOULD
  remain grouped with their work or section.
- **Accessibility.** Provide document language and mark language changes
  where needed. Keep semantic text selectable where practical. Meaningful
  visual fallbacks MUST provide an accessible equivalent appropriate to their
  purpose, with adjacent structured detail when needed. Decorative art
  SHOULD be skipped by assistive technologies.

## Review examples

| Visible evidence | Expected check |
| --- | --- |
| A running head also appears as a chapter title. | Only the title enters the reading flow and links from navigation. |
| Two stanzas end in the same refrain. | Both refrains appear in reading order and have distinct IDs. |
| “read-” wraps to “able” while “well-known” appears mid-line. | The reference contains “readable” and “well-known.” |
| A black rectangle covers text present in a hidden layer. | Selectable text, image assets, metadata, and accessible names preserve concealment. |
| A numbered display follows a sentence with inline notation. | Inline math stays in the sentence and the equation reference resolves to the display. |
| A results table contains grouped headers and a shared caption. | Verify header associations or the fallback equivalent and the caption association. |
| An RTL paragraph has an embedded part number and a note marker. | Verify visual order and both note link directions. |

## Scoring scope

Record the editorial profile and unresolved decisions alongside each case.
Define how annotations enter evaluation before comparing outputs. Exact
assertions require adjudication or a documented rule for accepting multiple
answers. Apply the rule consistently across outputs and report its effect
on coverage. The [benchmark metrics](metrics.md) describe measured
properties and denominators. Rendering, redaction, visual fidelity, and
accessibility can require human review. This draft defines expectations
and makes no claim that the scorer implements them.
