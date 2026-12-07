"""Candidate optimizer: deliberately unsound arithmetic monotonicity folding."""
import argparse
import json
from pathlib import Path


def optimize(program):
    for row in program["expressions"]:
        expression = row["expr"]
        if (expression.get("op") == "gt" and expression["left"].get("op") == "add8"
                and expression["left"]["left"] == expression["right"]
                and expression["left"]["right"].get("op") == "u8"
                and expression["left"]["right"]["value"] > 0):
            row["expr"] = {"op": "bool", "value": True}
    return program


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    arguments = parser.parse_args()
    result = optimize(json.loads(Path(arguments.input).read_text(encoding="utf-8")))
    with Path(arguments.output).open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")
