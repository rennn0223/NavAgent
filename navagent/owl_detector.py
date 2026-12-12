"""Camera perception adapter (SPEC M2): OWLv2 detections lifted to 3D points in base_link.

Third-party (torch, transformers, numpy) like ros_backend.py is for ROS (NTB-8): runs in Isaac Sim's
python, which bundles them. Output is robot-relative only; turning it into map coordinates needs the
robot's *estimated* pose at the frame's time and happens on the agent side (mapping.py), so no
simulator truth enters the memory (NTB-6).

Detection decoding is the vision-nav v0.7 one: multi-label (every box x query above threshold) and
per-label NMS, threshold 0.25, OWLv2 base patch16 ensemble.
"""
from __future__ import annotations

import numpy as np

from .labels import CLASSES

MODEL_ID = "google/owlv2-base-patch16-ensemble"
VOCAB = list(dict.fromkeys(label for _, label in CLASSES))  # the oracle label space, structure included
MIN_DEPTH, MAX_DEPTH = 0.3, 8.0  # m; beyond 8 m depth and box are too coarse to place an object


class OwlDetector:
    kind = "owlv2"
    decoding = "multi-label"

    def __init__(self, model_id: str = MODEL_ID, threshold: float = 0.25, device: str | None = None):
        import torch
        from transformers import Owlv2ForObjectDetection, Owlv2Processor
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.processor = Owlv2Processor.from_pretrained(model_id)
        self.model = Owlv2ForObjectDetection.from_pretrained(model_id).to(self.device).eval()
        self.threshold, self.model_id = threshold, model_id

    def manifest(self) -> dict:
        return {"kind": self.kind, "model": self.model_id, "threshold": self.threshold, "decoding": self.decoding,
                "vocab": VOCAB, "depth_range_m": [MIN_DEPTH, MAX_DEPTH],
                "preprocess": "auto_exposure(p99, gamma 0.6)"}

    def detect(self, rgb: np.ndarray, queries=VOCAB) -> list[dict]:
        torch = self.torch
        h, w = rgb.shape[:2]
        with torch.inference_mode():
            inputs = self.processor(text=[list(queries)], images=rgb, return_tensors="pt").to(self.device)
            out = self.model(**inputs)
            side = max(h, w)  # boxes are relative to the padded square
            scores = out.logits[0].sigmoid()
            cx, cy, bw, bh = out.pred_boxes[0].unbind(-1)
            corners = torch.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1) * side
            idx = (scores >= self.threshold).nonzero().tolist()
            dets = []
            for bi, qi in idx:
                x0, y0, x1, y1 = corners[bi].tolist()
                x0, y0, x1, y1 = max(0.0, x0), max(0.0, y0), min(float(w), x1), min(float(h), y1)
                if x1 <= x0 or y1 <= y0:
                    continue
                dets.append({"label": queries[qi], "score": round(float(scores[bi, qi].item()), 3),
                             "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)]})
        return nms_per_label(dets)


def auto_exposure(rgb: np.ndarray, percentile: float = 99.0, gamma: float = 0.6) -> np.ndarray:
    """Software auto-exposure, as a real camera's AE would do: scale so the given percentile maps to white,
    then gamma-lift the shadows. The Office scene renders at a mean of ~17/255, where OWLv2 scores stay
    below 0.2 (tested on a lobby frame: no detection >= 0.2 raw, 2 after this step). Scene lighting is
    unchanged (an experimental condition); this only processes the image.
    """
    x = rgb.astype(np.float32)
    hi = max(float(np.percentile(x, percentile)), 1.0)
    return (np.clip(x / hi, 0.0, 1.0) ** gamma * 255.0).astype(np.uint8)


EXTENT_MIN_PX = 20


def lift(dets: list[dict], depth: np.ndarray, cam: dict) -> list[dict]:
    """Adds ``p_base`` [x, y, z] (m, base_link), ``width_m`` and ``depth_extent_m`` to each detection with
    usable depth.

    Depth is the 25th percentile of the central half of the box: the object's near surface, robust to
    background pixels around it. The point is placed on the ray through the box centre.
    ``depth_extent_m`` (environment v1.1): spread of the same depths, 75th minus 10th percentile, or None
    with fewer than EXTENT_MIN_PX valid pixels; the memory uses it for the box side along the view.
    """
    h, w = depth.shape
    fx, fy, cx, cy = cam["fx"], cam["fy"], cam["cx"], cam["cy"]
    mx, my, mz = cam["mount_xyz_base_link"]
    out = []
    for d in dets:
        x0, y0, x1, y1 = d["box"][0] * w, d["box"][1] * h, d["box"][2] * w, d["box"][3] * h
        bw, bh = x1 - x0, y1 - y0
        patch = depth[int(y0 + bh / 4):int(y1 - bh / 4) + 1, int(x0 + bw / 4):int(x1 - bw / 4) + 1].astype(np.float32)
        vals = patch[np.isfinite(patch) & (patch > 0.05)]
        if vals.size < 4:
            continue
        z = float(np.percentile(vals, 25))
        if not (MIN_DEPTH <= z <= MAX_DEPTH):
            continue
        u, v = (x0 + x1) / 2, (y0 + y1) / 2
        xo, yo = (u - cx) / fx * z, (v - cy) / fy * z  # optical: x right, y down, z forward
        extent = (round(float(np.percentile(vals, 75) - np.percentile(vals, 10)), 3)
                  if vals.size >= EXTENT_MIN_PX else None)
        out.append({**d, "p_base": [round(mx + z, 3), round(my - xo, 3), round(mz - yo, 3)],
                    "depth_m": round(z, 3), "width_m": round(bw / fx * z, 3), "depth_extent_m": extent})
    return out


def nms_per_label(dets: list[dict], iou_thr: float = 0.5) -> list[dict]:
    def iou(a, b):
        ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / union if union > 0 else 0.0
    keep = []
    for d in sorted(dets, key=lambda d: -d["score"]):
        if all(k["label"] != d["label"] or iou(k["box"], d["box"]) < iou_thr for k in keep):
            keep.append(d)
    return keep
