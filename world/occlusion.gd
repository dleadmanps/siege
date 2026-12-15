extends Node3D
## Occlusion culling: what the camera can't see isn't drawn. Built at runtime by siege_game.gd.
##
##  - Terrain: a coarse occluder mesh that follows the ground but always stays a little *below* it,
##    so mountains and ridges hide the forest, rocks, fires and buildings behind them without ever
##    hiding something that should show over a crest.
##  - Buildings: a box inside each intact building (walls hide what's behind them). A building's box
##    is removed the moment it takes damage, so holes knocked in it never show missing scenery.
## Needs rendering/occlusion_culling/use_occlusion_culling=true (project.godot).
## SIEGE_NO_OCCLUSION=1 turns it off for comparisons.

const STEP := 8.0          # terrain occluder grid spacing (m)
const SINK := 1.5          # how far below the lowest nearby ground the occluder sits (m)

var _building_occluders := {}


func _ready() -> void:
	if OS.has_environment("SIEGE_NO_OCCLUSION"):
		return
	var scene := get_tree().current_scene
	var terrain := scene.find_child("Terrain3D", false, false)
	if terrain:
		_terrain_occluder(terrain)
	for b in get_tree().get_nodes_in_group("destructible"):
		_building_occluder(b)


func _terrain_occluder(terrain: Node) -> void:
	var data = terrain.data
	var half := 512.0
	var n := int(2.0 * half / STEP) + 1
	var raw := PackedFloat32Array()
	raw.resize(n * n)
	for j in n:
		for i in n:
			var h: float = data.get_height(Vector3(-half + i * STEP, 0, -half + j * STEP))
			raw[j * n + i] = h if is_finite(h) else 0.0
	# Each vertex takes the lowest ground in the cells around it, then sinks a bit more. The flat
	# triangles between vertices then never poke above the real (finer) terrain.
	var verts := PackedVector3Array()
	verts.resize(n * n)
	for j in n:
		for i in n:
			var lo := INF
			for dj in range(-1, 2):
				for di in range(-1, 2):
					var ii := clampi(i + di, 0, n - 1)
					var jj := clampi(j + dj, 0, n - 1)
					lo = minf(lo, raw[jj * n + ii])
			verts[j * n + i] = Vector3(-half + i * STEP, lo - SINK, -half + j * STEP)
	var idx := PackedInt32Array()
	for j in n - 1:
		for i in n - 1:
			var a := j * n + i
			idx.append_array([a, a + n, a + 1, a + 1, a + n, a + n + 1])
	var occ := ArrayOccluder3D.new()
	occ.set_arrays(verts, idx)
	var oi := OccluderInstance3D.new()
	oi.name = "TerrainOccluder"
	oi.occluder = occ
	add_child(oi)


func _building_occluder(b: Node3D) -> void:
	# Bounds in the building's own frame, so the box turns with it.
	var to_local := b.global_transform.affine_inverse()
	var box := AABB()
	var first := true
	for mi in b.find_children("*", "MeshInstance3D", true, false):
		var m := mi as MeshInstance3D
		if not m.visible or m.mesh == null:
			continue
		var w: AABB = (to_local * m.global_transform) * m.get_aabb()
		box = w if first else box.merge(w)
		first = false
	if first or box.size.x < 2.0 or box.size.z < 2.0:
		return
	# Walls only: well inside the footprint and below the roof line, so the box never pokes out of
	# thin walls, open porches or the roof's overhang.
	var size := Vector3(box.size.x * 0.7 - 0.8, box.size.y * 0.45, box.size.z * 0.7 - 0.8)
	if size.x <= 0.5 or size.z <= 0.5:
		return
	var centre := box.get_center()
	centre.y = box.position.y + size.y / 2.0
	var occ := BoxOccluder3D.new()
	occ.size = size
	var oi := OccluderInstance3D.new()
	oi.name = "Occluder_" + b.name
	oi.occluder = occ
	add_child(oi)
	oi.global_transform = b.global_transform * Transform3D(Basis(), centre)
	_building_occluders[b] = oi
	if b.has_signal("damaged"):
		b.damaged.connect(_on_damaged)


func _on_damaged(building: Node3D, _fraction: float, _newly: float) -> void:
	var oi = _building_occluders.get(building)
	if oi:
		oi.queue_free()
		_building_occluders.erase(building)
