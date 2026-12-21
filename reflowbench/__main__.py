"""Dispatch ReflowBench commands."""

import argparse
import runpy
import sys


COMMANDS = {
    "fixtures": "fixtures",
    "glyphs": "glyphs",
    "layouts": "layouts",
    "registry": "registry",
    "catalog": "catalog",
    "annotations": "annotations",
    "compare": "compare",
    "editorial": "editorial",
    "equations": "equations",
    "inline-math": "inline_math",
    "math-quality": "math_quality",
    "structure-check": "structure_check",
    "run": "runner",
    "visual-match": "visual_match",
    "visual-freeze": "visual_freeze",
}


def main():
    parser = argparse.ArgumentParser(prog="reflowbench", description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    args = parser.parse_args(sys.argv[1:2])
    del sys.argv[1]
    runpy.run_module(f"reflowbench.{COMMANDS[args.command]}", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
