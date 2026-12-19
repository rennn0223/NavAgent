"""Check a scene object list (objects.json, written by scripts/navagent_sim.py dump_objects) against the one the
experiments used. Stdlib only; no simulator needed for the check itself.

Two SHA-256 digests are printed:
  file    : the whole file. Matches 9b7ec2ec... only if the "scene" field (the absolute path of the .usd the simulator
            opened) is also the same, i.e. on the author's machine.
  objects : json.dumps of the "objects" array alone (the same serialisation navagent_sim.write_json uses). This one
            does not depend on where the scene file lives and is the one to compare on another machine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

FILE_SHA256 = "9b7ec2ec9769f4c19fe853cfc118cdbe121f6ae30415201fc4c17c957788eb58"
OBJECTS_SHA256 = "0cbab509646ad5460b80a608ec19f3ba3b88507370e3b9d7cf9b3470aaf5852a"
N_OBJECTS = 1100


def digests(path: Path) -> dict:
    raw = path.read_bytes()
    d = json.loads(raw)
    return {"file": hashlib.sha256(raw).hexdigest(),
            "objects": hashlib.sha256(json.dumps(d["objects"]).encode()).hexdigest(),
            "n_objects": len(d["objects"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("objects_json", type=Path)
    a = ap.parse_args(argv)
    got = digests(a.objects_json)
    ok = got["objects"] == OBJECTS_SHA256
    print(f"objects  {got['objects']}  {'same as the experiments' if ok else 'DIFFERENT from ' + OBJECTS_SHA256}")
    print(f"file     {got['file']}  "
          f"{'same' if got['file'] == FILE_SHA256 else 'differs (expected if the scene path differs)'}")
    print(f"count    {got['n_objects']} (experiments: {N_OBJECTS})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
