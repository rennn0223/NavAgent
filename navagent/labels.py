"""Object classes for the Office scene, keyed on USD prim names (SPEC Part IV).

Copied from experiments/vision_nav/detector.py ORACLE_CLASSES so v2 does not import experiment code.
Used only to build the oracle semantic memory and to score episodes (NTB-6).
"""
from __future__ import annotations

import re

CLASSES = [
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
    (r"^SM_Personenleitsystem", "barrier"),
    (r"^SM_(Glass|Window)", "glass wall"),
    (r"^SM_(Wall|Partition)", "wall"),
    (r"^SM_Column", "pillar"),
]
# Structure is scored against and avoided by Nav2, but is not something a user asks to go to.
STRUCTURE = {"glass wall", "wall", "pillar"}


def label_of(prim_name: str) -> str | None:
    for pattern, label in CLASSES:
        if re.search(pattern, prim_name):
            return label
    return None
