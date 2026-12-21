"""Reproduce text-only diagnostics for the frozen first-five comparisons."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from rapidfuzz.distance import Levenshtein


PINS = {
    "civic-qld-banana": "19007f18ad5da342ab7542902be52e8fc8cb4f1207f0bd84bf41aea01ffc4881",
    "civic-qld-intensive": "39b0656f36d7490eae177007c9080de7f07c7bf85d4ea5db9295d50a54e3ffd0",
    "hal-licenses-slides-fr": "0c569ab667802f3c1a72777e9db9eb67812b7f83a936ce3fb28c5982e3adcca4",
    "plos-one-0337884": "aa3b3da2ef95f588988f4ff835423a9274e99e8eac04e56eb8988f35d6a30023",
    "sbc-0087-ar-en": "0dff004c2850746b8d916c68f1ea59801adc133cfe8c30fe311cd5d7b8001a6e",
}
RASTER_FORMULAS = (1, 2, 8, 15, 16, 25, 35, 37, 38, 44, 45, 46, 47, 54, 55, 57, 58, 59)


def load_report(root, document):
    data = (root / document / "editorial.json").read_bytes()
    if sha256(data).hexdigest() != PINS[document]:
        raise ValueError(f"{document}: comparison report differs from the pinned input")
    return json.loads(data)


def counts(target, output):
    return {
        "edits": Levenshtein.distance(target, output),
        "ref_chars": len(target),
        "out_chars": len(output),
    }


def check_legacy(target, run):
    result = counts(target, run["normalized_text"])
    legacy = run["editorial_metrics"]
    if legacy["bounded"] or result != {key: legacy[key] for key in result}:
        raise ValueError("Computed counts differ from the legacy exact counts")
    return result


def remove_repeated_labels(output, labels):
    occurrences = []
    for label in labels:
        matches = list(re.finditer(re.escape(label) + r" ", output))
        occurrences.append(len(matches))
        for match in reversed(matches[1:]):
            output = output[:match.start()] + output[match.end():]
    return occurrences, output


def audit(document, report):
    target = report["target"]
    run = report["candidate"]
    output = run["normalized_text"]
    check_legacy(target, report["baseline"])
    result = check_legacy(target, run)
    result["refused"] = run["refused"]

    reference_tokens = Counter(target.split())
    result["reference_tokens"] = sum(reference_tokens.values())
    result["shared_tokens"] = sum((reference_tokens & Counter(output.split())).values())

    def phrase(element):
        return report["elements"][element]["phrase"]

    if document == "civic-qld-banana":
        ids = ("p001-r006", "p001-r018", "p001-r028")
        result["reference_label_counts"] = [target.count(phrase(key)) for key in ids]
        occurrences, deduplicated = remove_repeated_labels(
            output, [phrase(key) + ":" for key in ids]
        )
        result["output_label_counts"] = occurrences
        result["deduplicated_labels"] = counts(target, deduplicated)

    if document == "civic-qld-intensive":
        start = output.index(phrase("p001-r029"))
        end = output.index(" ".join(phrase("p001-r008").split()[:2]), start)
        destination = output.index(phrase("p001-r036"), end)
        moved = output[:start] + output[end:destination] + output[start:end] + output[destination:]
        result["implementation_block_moved"] = counts(target, moved)

    if document == "hal-licenses-slides-fr":
        license_list = output.index(phrase("p001-r008"))
        first_case = output.index(phrase("p001-r020"))
        moved = output[:first_case] + output[license_list:] + " " + output[first_case:license_list - 1]
        ids = report["target_order"]
        selectable = [key for key in ids if phrase(key) in output]
        result["exact_phrases"] = len(selectable)
        result["target_units"] = len(ids)
        result["phrases_out_of_order"] = selectable != sorted(
            selectable, key=lambda key: output.index(phrase(key))
        )
        result["license_list_moved"] = counts(target, moved)

    if document == "plos-one-0337884":
        for number in RASTER_FORMULAS:
            formula = phrase(f"pone.0337884.e{number:03}")
            label = re.search(r" \(\d+\)$", formula).group().strip()
            if target.count(formula) != 1:
                raise ValueError("Expected one occurrence of each reviewed display formula")
            target = target.replace(formula, label, 1)
        result["without_raster_formula_text"] = counts(target, output)

        article = output.index(phrase("r001").upper())
        abstract = output.index(phrase("r016") + " ", article)
        copyright_continuation = " ".join(phrase("r012").split()[26:29])
        copyright_tail = output.index(copyright_continuation, abstract)
        disclosures_end = output.index(phrase("coi001"), copyright_tail) + len(phrase("coi001")) + 1
        moved = (
            output[article:abstract] + output[:article] + output[copyright_tail:disclosures_end]
            + output[abstract:copyright_tail] + output[disclosures_end:]
        )
        result["without_raster_formula_text_and_metadata_moved"] = counts(target, moved)

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, help="Directory containing the pinned comparison reports")
    args = parser.parse_args()
    try:
        result = {key: audit(key, load_report(args.reports, key)) for key in PINS}
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
