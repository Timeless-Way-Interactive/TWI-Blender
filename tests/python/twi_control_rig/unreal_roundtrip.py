# SPDX-License-Identifier: GPL-2.0-or-later

from pathlib import Path
import unreal
folder = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()))
task=unreal.AssetImportTask()
task.filename=str(folder/'ControlBody.fbx')
task.destination_path='/Game/RigCheck'
task.automated=True
task.replace_existing=False
task.save=False
options=unreal.FbxImportUI()
options.automated_import_should_detect_type=False
options.mesh_type_to_import=unreal.FBXImportType.FBXIT_SKELETAL_MESH
options.import_as_skeletal=True
options.import_mesh=True
options.import_animations=True
options.import_materials=False
options.import_textures=False
options.create_physics_asset=False
task.options=options
task.factory=unreal.FbxFactory()
unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
assets=task.get_objects()
unreal.log("TWI ASSETS "+str([(type(o).__name__,o.get_name()) for o in assets]))
anim=unreal.load_asset("/Game/RigCheck/ControlBody_Anim")
out=unreal.AssetExportTask()
out.object=anim
out.filename=str(folder/'UE_Return.fbx')
out.automated=True
out.prompt=False
out.replace_identical=True
out.exporter=unreal.AnimSequenceExporterFBX()
out.options=unreal.FbxExportOption()
out.options.export_preview_mesh=False
out.options.force_front_x_axis=False
out.options.ascii=False
assert unreal.Exporter.run_asset_export_task(out)
unreal.log("TWI ROUNDTRIP SUCCESS "+str(unreal.SystemLibrary.get_engine_version()))
