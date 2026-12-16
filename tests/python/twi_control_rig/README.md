# MetaHuman body controls for TWI Blender

TWI Blender includes **Body Controls** for the licensed Poly Hammer Character DNA Pro system extension. Install Pro separately. The controls use the existing rig instance, face board, RigLogic evaluation, visibility controls and animation bake. Tested with TWI Blender 5.3.1 RC and Character DNA Pro 0.15.1 on Windows.

## Build and pose

1. In TWI Blender, enable Character DNA Pro. Import a MetaHuman body DNA or import head DNA with **Include Body** and the face board enabled.
2. Open the 3D Viewport sidebar with **N** and choose **Character DNA**. Select the rig instance that owns the body. In scenes with separate head and body instances, choose the body entry.
3. In Object or Pose Mode, click **Body Controls → Build Body Controls**. The controller starts in FK at the current frame. This captures one pose. The original action stays on the body. Use **Use Body Animation** to bypass the controls and **Use Controls** to resume.
4. Use **Pose Body** to return to the controls. **Pose Face** selects the face board when it belongs to the same instance. The character's left controls are blue, right controls red and center controls gold.
5. Move the root to travel with both IK targets. To squat, switch both legs to **IK** and lower the double ring at the pelvis. Move the foot boxes to step, move the diamonds to aim the knees and rotate the ball rings to lift the heels. Arms use the same target and pole workflow.
6. Click **IK** or **FK** to match a limb before switching. The slider between them blends the existing poses without matching. Only the active controls appear at either endpoint. Stretch is off by default.
7. Use **Grip** and **Spread** for each hand, then rotate individual finger rings to refine contact. Show **Toes** for individual toe controls. The visibility buttons affect display only.

## Existing controllers

Restart TWI Blender after installing. On a character built with the first TWI rig, open **Body Controls → Spaces and Mechanics → Add Advanced Controls**. This adds helper bones and drivers in place. Save a copy before upgrading a customized rig. Ordinary MetaHuman body armatures still use **Build Body Controls**. External controllers are left alone.

## Maya Workflow Kit

With Maya mode enabled, select a generated control in Pose Mode. The installed integration targets Maya Workflow Kit 0.27.2.

- Use the arrow keys to walk between controllers. Selecting a hand or foot shows relevant sliders in the Channel Box. **S** keys the selected transforms and those extra sliders. **Shift+W/E/R** retains the kit's channel-specific behavior.
- In the kit's **Key → IK/FK Keys** menu, **Set IK/FK Key** records the selected limb. **Move IK to FK** aligns the target and pole without changing the blend. **Enable IK Solver** toggles the selected limb and transfers selection. The joint marking menu also offers **Match FK**, **Match IK** and **Key Body** on a limb.
- **Key Body** delegates to the kit's animation layer solver. Members key on the selected layer. Other controls key on BaseAnimation. Unlock and unmute the destination layers and use positive weights. Keep Maya mode enabled while working with its layers.

## Spaces, foot pivots and poses

Open **Spaces and Mechanics**. Each limb has independent controls. To plant a foot while moving the root, switch to IK and choose **World**. **Root**, **Hips** and **Chest** follow the character. To hold an object, first assign an independent prop object in the Prop field and then click **Prop**. The target and pole change parent together and retain their pose at the switch frame. Key the previous frame and the switch frame for a cut. The prop assignment itself is fixed for each limb. Use uniform object scale.

Raise **FK isolation** to keep the limb oriented relative to the root as the torso rotates. The chest and head have separate isolation sliders. Raise **IK stretch** to extend past normal reach. Use **Heel**, **Bank** and **Toe** with the ball ring for foot contact. These pivots estimate the sole from the skeleton. Check the contact with the actual shoe or floor.

**Body Picker and Poses** lays out right and left controls from a front view. Shift-click to extend a selection. **R to L** and **L to R** copy one side, while **Flip Pose** mirrors the full pose across the character's X axis. Poses are local to this controller and saved in the blend. They include hand, limb and space settings. The face board retains its own pose system. Removing the controller also removes its saved pose library.

## Convert motion

1. For compatible MetaHuman FBX motion, select **Use Body Animation**, then **Animation → Body Animation → Import**. Review the clip and frame range.
2. Choose **Body Controls → Convert Motion → Body Action to FK**. Specify an inclusive range. The command samples the body's evaluated pose on integer frames, creates an editable FK action, and enables controls. It assumes the existing MetaHuman skeleton and rigid joint transforms.
3. **Limb to IK** or **Limb to FK** copies the current control action and matches the specified limb on each frame. Check transitions at the range boundaries. The original action is retained. Use a separate unlayered control action for conversion. The converter refuses NLA stacks to avoid overwriting layered work.

## Animate and bake

**Key Body** keys the controller transforms, hand properties and limb blends. Key before and after an IK switch to define the transition length. Auto Key records a match or reset on the current frame. **Reset Body** returns to FK rest and retains existing keys.

To bake, key the controls, then use **Character DNA → Animation → Body Animation → Bake**. Choose a new action name and disable **Replace Action** to preserve existing actions. The bake assigns its result to the body and disables automatic body evaluation. Click **Use Body Animation** to check playback. To continue posing with live correctives, switch back to **Use Controls** and re-enable body evaluation.

**Remove Controls** deletes the generated armature and its body constraints after confirmation. The current control action gets a fake user so it survives saving. Save a copy first if you need custom rig edits or unkeyed poses. Shared rigs, rigs with children and controllers with NLA tracks require those references to be resolved before removal.

## Installation and tests

The standard Blender build copies [the rig and adapters](../../../scripts/modules/_twi/) with the Python scripts. When Blender enables `bl_ext.system.character_dna_pro`, it adds the controls to Pro's class registry and corrects the 0.15.1 visual bake for offset armatures. The optional `bl_ext.system.allset` adapter connects Maya Workflow Kit commands to the active controller. Ordinary selections retain the kit's commands. Both adapters operate in memory and leave the extension files unchanged.

From the TWI Blender repository root in PowerShell, run

```powershell
& "install/blender.exe" --background --factory-startup --offline-mode --addons bl_ext.system.character_dna_pro --python-exit-code 1 --python tests/python/twi_control_rig/test_blender.py
```

Append `-- path/to/body.dna` to test another character. The test uses a temporary copy and checks duplicate-build protection, all four limb switches, target accuracy, foot roll, hand shaping, original constraints, save and reload, visual baking on an offset character and removal. The expected duplicate-build rejection prints an error before the final `PASS`.

Substitute these scripts for `test_blender.py` to run the other checks.

- `test_maya.py` checks the bundled kit in background Maya mode. The locked-layer rejection is intentional.
- `test_extensions.py` disables and re-enables the two extensions independently and checks for duplicate registration.
- `test_unreal.py` compares the generated FK rig with all 215 poses of the upstream Unreal 5.8.4 Ada capture. It requires the Character DNA test files, including their Git LFS data.
- `test_motion.py` uses the upstream Ada DNA and BodyROM FBX to test a seven-frame moving segment through FK transfer, IK conversion, FK conversion and bake.

For a live interchange check, run `test_motion.py -- <scratch-project>/ControlBody.fbx`. Use an empty temporary Unreal 5.8 project with PythonScriptPlugin and EditorScriptingUtilities enabled and the legacy FBX importer (`Interchange.FeatureFlags.Import.FBX=False`). Run `UnrealEditor-Cmd.exe <project.uproject> -run=pythonscript -script=<absolute-path-to-unreal_roundtrip.py> -nullrhi -unattended -nop4`. Then run `check_roundtrip.py -- <scratch-project>` in TWI Blender. The comparison checks matching named joint channels and any extra trailing held samples. It does not validate materials, skin weights, gameplay or a production Unreal animation blueprint.
