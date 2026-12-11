"""Open-vocabulary detector (OWLv2 via transformers) producing policy-ready structured detections.

Runs inside Isaac Sim's Python (torch + transformers are bundled there). Output is
pure data; the policy never receives the image.
"""
from __future__ import annotations

import re

import numpy as np

from policy import bearing_deg

MODEL_ID = "google/owlv2-base-patch16-ensemble"
BASE_VOCAB = ["sofa", "chair", "table", "desk", "door", "doorway", "wall", "plant", "cabinet", "shelf",
              "reception desk", "water cooler", "box", "person", "barrier", "glass wall", "pillar"]


class Detector:
    kind = "owlv2"
    decoding = "multi-label"

    def __init__(self, model_id: str = MODEL_ID, device: str | None = None, threshold: float = 0.25,
                 max_area_frac: float = 1.0):
        import torch
        from transformers import Owlv2ForObjectDetection, Owlv2Processor
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.processor = Owlv2Processor.from_pretrained(model_id)
        self.model = Owlv2ForObjectDetection.from_pretrained(model_id).to(self.device).eval()
        self.threshold = threshold
        # Area cap disabled in v0.7 (was 0.6 since v0.2): it removed the goal once the robot was close (a sofa at
        # 0.6+ of the frame vanished, the policy never saw it near). The v0.1 false positive it targeted (0.70
        # area) scored 0.19 and is already removed by threshold 0.25.
        self.max_area_frac = max_area_frac
        self.model_id = model_id

    def __call__(self, rgb: np.ndarray, queries: list[str], hfov_deg: float, **_) -> list[dict]:
        with self.torch.inference_mode():
            return self._detect(rgb, queries, hfov_deg)

    def _detect(self, rgb, queries, hfov_deg):
        torch = self.torch
        h, w = rgb.shape[:2]
        inputs = self.processor(text=[queries], images=rgb, return_tensors="pt").to(self.device)
        out = self.model(**inputs)
        # OWLv2 pads images to a square; boxes are relative to the padded square of side max(h, w).
        side = max(h, w)
        # Multi-label decoding (v0.7): every (box, query) pair above threshold is a detection. The stock
        # post-processing keeps only the argmax query per box, so a weaker goal label lost to a stronger
        # generic one (reception counter: "reception desk" 0.26 vs "barrier" 0.36 -> goal never reported).
        scores = out.logits[0].sigmoid()                      # [boxes, queries]
        cx, cy, bw, bh = out.pred_boxes[0].unbind(-1)         # normalised to the padded square
        corners = torch.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], -1) * side
        idx = (scores >= self.threshold).nonzero().tolist()
        dets = []
        for bi, qi in idx:
            box = corners[bi].tolist()
            score, label = scores[bi, qi].item(), qi
            x0, y0, x1, y1 = (max(0.0, box[0]), max(0.0, box[1]), min(float(w), box[2]), min(float(h), box[3]))
            if x1 <= x0 or y1 <= y0 or (x1 - x0) * (y1 - y0) / (w * h) > self.max_area_frac:
                continue
            dets.append({"label": queries[label], "score": float(score),
                         "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
                         "bearing_deg": bearing_deg((x0 + x1) / 2 / w, hfov_deg),
                         "area_frac": (x1 - x0) * (y1 - y0) / (w * h), "bottom": y1 / h})
        return nms_per_label(dets)


# Oracle: prim-name -> class label, applied as USD semantics so the simulator renders exact 2D boxes.
ORACLE_CLASSES = [
    (r"^SM_Sofa", "sofa"),
    (r"^SM_InformationDesk", "information desk"),
    (r"^SM_Reception(?!Closets)", "reception desk"),
    (r"^SM_ReceptionClosets|^SM_FileCabinet", "cabinet"),
    (r"^SM_WaterCooler", "water cooler"),
    (r"^SM_(SecretaryDesk|TableWorking)", "desk"),
    (r"^SM_(Table|StandTable)", "table"),
    (r"^SM_Chair", "chair"),
    (r"^SM_Plant", "plant"),
    (r"^SM_Rack", "shelf"),
    (r"(Door|door)", "door"),
    (r"^SM_Box", "box"),
    # Structure (v0.5): unlabeled obstacles were invisible to the oracle, e.g. a stanchion barrier
    # (SM_Personenleitsystem) at (2.98, 5.99) blocked sofa-from-c2 for 24 steps.
    (r"^SM_Personenleitsystem", "barrier"),
    (r"^SM_(Glass|Window)", "glass wall"),
    (r"^SM_(Wall|Partition)", "wall"),
    (r"^SM_Column", "pillar"),
]


def oracle_label(prim_name: str) -> str | None:
    for pattern, label in ORACLE_CLASSES:
        if re.search(pattern, prim_name):
            return label
    return None


class OracleDetector:
    """Ground-truth 2D boxes from the renderer; same output schema as Detector (score = 1 - occlusion)."""
    kind = "oracle"
    model_id = "simulator bounding_box_2d_tight"
    threshold = 0.0

    def __init__(self, min_area_frac: float = 0.0005):
        self.min_area_frac = min_area_frac

    def __call__(self, rgb: np.ndarray, queries: list[str], hfov_deg: float, boxes=None, info=None, **_) -> list[dict]:
        h, w = rgb.shape[:2]
        id_to_labels = (info or {}).get("idToLabels", {})
        dets = []
        for b in boxes if boxes is not None else []:
            label = id_to_labels.get(str(int(b["semanticId"])), id_to_labels.get(int(b["semanticId"]), {}))
            label = label.get("class") if isinstance(label, dict) else label
            if label not in queries:
                continue
            x0, y0, x1, y1 = (max(0.0, float(b["x_min"])), max(0.0, float(b["y_min"])),
                              min(float(w), float(b["x_max"])), min(float(h), float(b["y_max"])))
            area = (x1 - x0) * (y1 - y0) / (w * h)
            if x1 <= x0 or y1 <= y0 or area < self.min_area_frac:
                continue
            occ = float(b["occlusionRatio"]) if "occlusionRatio" in b.dtype.names else 0.0
            # occlusionRatio is -1 when the renderer did not compute it (v0.2 logged score 2.0).
            dets.append({"label": label, "score": 1.0 if occ < 0 else round(max(0.0, 1.0 - occ), 3),
                         "box": [round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4)],
                         "bearing_deg": bearing_deg((x0 + x1) / 2 / w, hfov_deg), "area_frac": area, "bottom": y1 / h})
        return dets


def nms_per_label(dets: list[dict], iou_thr: float = 0.5) -> list[dict]:
    """Greedy NMS within each label (OWL often returns near-duplicate boxes)."""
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
