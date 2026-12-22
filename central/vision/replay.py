"""Offline inspection of saved images, one JSON line per file in filename order."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import time

from central.vision.analyzer import Analyzer
from central.vision.inputs import load, saved


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    detector = Analyzer(load(args.reference), json.loads(args.config.read_text(encoding="utf8")))
    for index, (frame, captured, blocked) in enumerate(saved(args.folder), 1):
        result = detector.observe(frame, captured, time.perf_counter(), blocked)
        print(json.dumps(dict(index=index, valid=result.valid, **asdict(result))))


if __name__ == "__main__":
    main()
