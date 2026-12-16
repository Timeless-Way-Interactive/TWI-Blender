# SPDX-License-Identifier: GPL-2.0-or-later

"""Run in TWI Blender after unreal_roundtrip.py, passing the temporary project after --."""

from pathlib import Path
import sys

import numpy as np
from bl_ext.system.character_dna_pro.fbx.reader import load_fbx_animation

root = Path(sys.argv[sys.argv.index("--") + 1])
src = load_fbx_animation(root / "ControlBody.fbx")
dst = load_fbx_animation(root / "UE_Return.fbx")
assert len(dst.node_names) == 342 and src.frame_rate == dst.frame_rate
order = [src.node_names.index(name) for name in dst.node_names]
# The SDK can expose extra held samples in the FBX scene range. Compare the
# seven authored frames, and check any additional return samples hold frame 7.
count = len(dst.rotations)
assert count >= 7
samples = np.minimum(np.arange(count), 6)
q = src.rotations[samples][:, order]
t = src.translations[samples][:, order]
rotation = np.minimum(np.linalg.norm(q - dst.rotations, axis=-1), np.linalg.norm(q + dst.rotations, axis=-1))
translation = np.linalg.norm(t - dst.translations, axis=-1)
print("UE FBX local channel deltas", count, "samples", rotation.max(), translation.max())
assert rotation.max() < 1e-5 and translation.max() < .001
