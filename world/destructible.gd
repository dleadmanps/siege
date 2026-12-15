extends Node3D
## A building that breaks apart. Children: "Intact" (the whole model, drawn until the first hit)
## and "Chunks" (the same model cut into a grid of pieces by tools/blend_kit.py).
##
## Every chunk becomes a frozen rigid body with a convex collision shape. A hit frees the chunks
## within a radius set by the impact energy and throws them; then anything no longer connected to
## the ground through intact chunks loses its support and falls too, so a wall knocked out from
## under a roof brings the roof down.

signal damaged(building: Node3D, fraction: float, newly: float)

const DENSITY := {"thatch": 160.0, "stone": 2300.0, "planks": 550.0, "logs": 550.0, "trim": 550.0,
	"dark": 550.0}
const FILL := 0.35            # how much of a chunk's box is solid material

@export var display_name := "Building"

var chunks: Array[RigidBody3D] = []
var neighbours: Array = []     # chunk index -> Array[int]
var anchored: Array[bool] = []
var broken: Array[bool] = []
var masses: PackedFloat32Array = []
var total_mass := 0.0
var lost_mass := 0.0
var razed := false
var _shown := false
var _ground := 0.0


func _ready() -> void:
	add_to_group("destructible")
	_ground = global_position.y
	var holder := get_node_or_null("Chunks")
	if holder == null:
		return
	holder.visible = false
	var meshes := holder.find_children("*", "MeshInstance3D", true, false)
	for mi in meshes:
		_make_chunk(mi as MeshInstance3D)
	_link()


func _make_chunk(mi: MeshInstance3D) -> void:
	var body := RigidBody3D.new()
	body.name = mi.name
	body.freeze = true
	body.freeze_mode = RigidBody3D.FREEZE_MODE_STATIC
	body.collision_layer = 2
	body.collision_mask = 1 | 2 | 4
	body.can_sleep = true
	body.set_meta("building", self)
	var xf := mi.global_transform
	var parent := mi.get_parent()
	parent.add_child(body)
	body.global_transform = xf
	mi.reparent(body, false)
	mi.transform = Transform3D.IDENTITY
	var shape := CollisionShape3D.new()
	var aabb := mi.get_aabb()
	# The pieces come from a grid cut, so a box fits each closely. Exact hulls for ~2000 pieces
	# held up the first frame by a minute and a half while the physics engine built them.
	var box := BoxShape3D.new()
	box.size = aabb.size.max(Vector3.ONE * 0.06)
	shape.shape = box
	shape.position = aabb.get_center()
	body.add_child(shape)
	var kind := "planks"
	var mat := mi.mesh.surface_get_material(0)
	if mat and mat.resource_name in DENSITY:
		kind = mat.resource_name
	var m: float = maxf(aabb.get_volume() * FILL * DENSITY[kind], 20.0)
	body.mass = m
	masses.append(m)
	total_mass += m
	chunks.append(body)
	broken.append(false)


func _world_aabb(i: int) -> AABB:
	var mi := chunks[i].get_child(0) as MeshInstance3D
	return chunks[i].global_transform * mi.get_aabb()


func _link() -> void:
	var boxes: Array[AABB] = []
	for i in chunks.size():
		boxes.append(_world_aabb(i).grow(0.06))
	neighbours.resize(chunks.size())
	anchored.resize(chunks.size())
	for i in chunks.size():
		neighbours[i] = []
		anchored[i] = boxes[i].position.y < _ground + 0.5
	for i in chunks.size():
		for j in range(i + 1, chunks.size()):
			if boxes[i].intersects(boxes[j]):
				neighbours[i].append(j)
				neighbours[j].append(i)


func _show_chunks() -> void:
	if _shown:
		return
	_shown = true
	var intact := get_node_or_null("Intact")
	if intact:
		intact.queue_free()
	get_node("Chunks").visible = true


## A stone hit at `point` moving with `velocity` and `energy` joules. Returns the energy used.
func impact(point: Vector3, velocity: Vector3, energy: float, stone_mass: float) -> float:
	_show_chunks()
	var start := lost_mass
	var radius := clampf(2.5 * pow(energy / 1.0e5, 1.0 / 3.0), 1.5, 6.5)
	var dir := velocity.normalized()
	var used := 0.0
	var freed: Array[int] = []
	for i in chunks.size():
		if broken[i]:
			continue
		var box := _world_aabb(i)
		var c := box.get_center()
		# Distance from the impact to the chunk's box, so long beams count from their nearest end.
		var nearest := point.clamp(box.position, box.end)
		var d := nearest.distance_to(point)
		var reach := radius
		# The stone keeps going: chunks just ahead along its path are hit too.
		var ahead := (c - point).dot(dir)
		if ahead > 0.0 and ahead < radius * 1.6:
			reach = radius * 1.25
		if d < reach or (d < reach * 1.5 and randf() < 0.35):
			freed.append(i)
	for i in freed:
		var c := _world_aabb(i).get_center()
		var share := clampf(1.0 - c.distance_to(point) / (radius * 1.5), 0.15, 1.0)
		var away := (c - point).normalized()
		var push := (dir * 0.75 + away * 0.6 + Vector3.UP * 0.15).normalized()
		var impulse := push * stone_mass * velocity.length() * share * 0.5
		_free_chunk(i, impulse)
		used += masses[i] * 900.0 * share
	_collapse(start)
	return minf(used, energy * 0.85)


func _free_chunk(i: int, impulse: Vector3) -> void:
	if broken[i]:
		return
	broken[i] = true
	var body := chunks[i]
	body.freeze = false
	body.apply_central_impulse(impulse)
	body.apply_torque_impulse(Vector3(randf_range(-1, 1), randf_range(-1, 1), randf_range(-1, 1)) * body.mass * 0.6)
	lost_mass += masses[i]


func _collapse(start: float) -> void:
	# Breadth-first from the chunks resting on the ground; whatever isn't reached has no support.
	var supported := []
	supported.resize(chunks.size())
	supported.fill(false)
	var queue: Array[int] = []
	for i in chunks.size():
		if anchored[i] and not broken[i]:
			supported[i] = true
			queue.append(i)
	while not queue.is_empty():
		var i: int = queue.pop_back()
		for j in neighbours[i]:
			if not supported[j] and not broken[j]:
				supported[j] = true
				queue.append(j)
	var falling := 0
	for i in chunks.size():
		if not broken[i] and not supported[i]:
			var nudge := Vector3(randf_range(-1, 1), 0.0, randf_range(-1, 1)) * masses[i] * 0.4
			_free_chunk(i, nudge)
			falling += 1
	var fraction := lost_mass / maxf(total_mass, 1.0)
	if falling > 6:
		var game := get_tree().get_first_node_in_group("siege_game")
		if game:
			game.play_sound("collapse", global_position + Vector3(0, 4, 0), 2.0)
	var newly := (lost_mass - start) / maxf(total_mass, 1.0)
	if fraction > 0.5 and not razed:
		razed = true
	damaged.emit(self, fraction, newly)


func fraction_destroyed() -> float:
	return lost_mass / maxf(total_mass, 1.0)


func footprint_center() -> Vector3:
	return global_position
