"""Shot 4 again, with the hair in front of the ears ending at the chin. Lit from below, its tips looked like a beard."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "figures")]

import numpy as np

import indoors


class Closeup(indoors.Label):
    def make(self):
        super().make()
        eye = next(bone for bone in self.ida.arm.data.bones if bone.name.endswith("FaceEye")).head_local
        low, back = eye.z - 0.062, eye.y + 0.105              # a little above the chin; what hangs behind the ears stays
        for thing in self.ida.meshes:
            if "hair" not in thing.name:
                continue
            rest = np.empty(len(thing.data.vertices) * 3, np.float32)
            thing.data.vertices.foreach_get("co", rest)
            at = rest.reshape(-1, 3)
            up = np.where((at[:, 2] < low) & (at[:, 1] < back), (low - at[:, 2]) * 0.9, 0)
            print("RESULT hair", thing.name, "shorter at", int((up > 0).sum()), "of", len(up), flush=True)
            blocks = thing.data.shape_keys.key_blocks if thing.data.shape_keys else []
            for data in [thing.data.vertices, *(block.data for block in blocks)]:
                co = np.empty(len(data) * 3, np.float32)
                data.foreach_get("co", co)
                co[2::3] += up
                data.foreach_set("co", co)
            thing.data.update()


def build(scene, job, common):
    Closeup(scene, job, common)
