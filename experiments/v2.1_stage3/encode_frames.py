"""Pre-encode tour frames as the live VLM perception worker sends them (auto_exposure p99/gamma 0.6, PNG), for
bench_concurrent.py. Needs numpy + PIL: run with Isaac Sim's python.

    ~/isaacsim-5.1.0/python.sh experiments/v2.1_stage3/encode_frames.py --tour <runs/tour_dir> --n 40 --out <dir>
"""
import argparse
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.owl_detector import auto_exposure  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--tour", type=Path, required=True)
ap.add_argument("--n", type=int, default=40)
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()
files = sorted((a.tour / "frames").glob("*.npz"))
pick = [files[round(i * (len(files) - 1) / (a.n - 1))] for i in range(a.n)]
a.out.mkdir(parents=True, exist_ok=True)
for f in pick:
    buf = io.BytesIO()
    Image.fromarray(auto_exposure(np.load(f)["rgb"])).save(buf, format="PNG")
    (a.out / (f.stem + ".png")).write_bytes(buf.getvalue())
print(len(pick), "frames ->", a.out)
