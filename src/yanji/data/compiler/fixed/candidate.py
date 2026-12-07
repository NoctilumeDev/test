"""Preserve modular u8 semantics while removing the wrapping addition.

For 1 <= k <= 255 and u8 x, add8(x,k) > x iff x < 256-k.
The transformation simplifies this IR; the contract makes no performance claim.
"""
import argparse
import json
from pathlib import Path


def optimize(program):
    for row in program["expressions"]:
        expression = row["expr"]
        if expression.get("op") != "gt" or expression["left"].get("op") != "add8":
            continue
        addition = expression["left"]
        increment = addition["right"]
        if (addition["left"] == expression["right"] and increment.get("op") == "u8"
                and type(increment.get("value")) is int and 1 <= increment["value"] <= 255):
            row["expr"] = {"op": "lt", "left": expression["right"],
                           "right": {"op": "u8", "value": 256 - increment["value"]}}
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
