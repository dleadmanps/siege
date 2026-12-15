extends Node3D
## Aiming aid on the trebuchet: whenever the throw changes (ballast, prong, bearing, the stone in
## the pouch), the predicted flight is drawn for a few seconds, then fades: a glowing arc from the
## sling to where the stone comes down, and a ring and a beam of light on that spot, bright enough
## to find through the spyglass.
##
## The prediction is the real thing: the trebuchet's own simulation up to the release
## (Trebuchet.predict_launch), then the same flight the stone has (gravity and the drag in
## projectile.gd, stepped at the physics rate), traced against the terrain and buildings.
## It doesn't know about steering in flight (A / D) or about wind.

const SHOW_TIME := 3.0          # seconds on screen after the last change
const FADE_TIME := 0.8
const SETTLE := 0.12            # wait this long after a change before recomputing...
const MAX_STALE := 0.3          # ...but never show a path older than this while adjusting
const DEFAULT_KG := 120.0       # predicted for this stone when none is loaded yet
const COLOR := Color(1.0, 0.95, 0.8)

var _treb: Node3D
var _last_sig := []
var _show := 0.0
var _dirty := false
var _quiet := 0.0
var _stale := 0.0
var _points: PackedVector3Array = []
var _impact := Vector3.ZERO
var _hit := false
var _last_kg := DEFAULT_KG

var _line: MeshInstance3D
var _imesh: ImmediateMesh
var _ring: MeshInstance3D
var _beam: MeshInstance3D
var _mat_line: ShaderMaterial
var _mat_ring: ShaderMaterial
var _mat_beam: ShaderMaterial


func _ready() -> void:
	_treb = get_parent()
	top_level = true                 # draws in world space whatever the trebuchet does
	global_transform = Transform3D.IDENTITY
	_mat_line = _material(0.95, 3.0)
	_mat_line.set_shader_parameter("dashes", true)
	_mat_ring = _material(0.95, 4.0)
	_mat_beam = _material(0.3, 2.0)
	_imesh = ImmediateMesh.new()
	_line = MeshInstance3D.new()
	_line.mesh = _imesh
	_line.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_line.material_override = _mat_line
	add_child(_line)
	var torus := TorusMesh.new()
	torus.inner_radius = 3.2
	torus.outer_radius = 3.8
	torus.rings = 48
	_ring = MeshInstance3D.new()
	_ring.mesh = torus
	_ring.material_override = _mat_ring
	_ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_ring)
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.6
	cyl.bottom_radius = 1.4
	cyl.height = 60.0
	cyl.cap_top = false
	cyl.cap_bottom = false
	_beam = MeshInstance3D.new()
	_beam.mesh = cyl
	_beam.material_override = _mat_beam
	_beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_beam)
	visible = false
	_last_sig = _signature()


func _material(opacity: float, energy: float) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = preload("res://world/trajectory_preview.gdshader")
	m.set_shader_parameter("color", COLOR)
	m.set_shader_parameter("opacity", opacity)
	m.set_shader_parameter("energy", energy)
	return m


func _signature() -> Array:
	var b: Basis = _treb.global_transform.basis
	return [_treb.get("counterweight"), _treb.get("prong_deg"), snappedf(atan2(b.z.x, b.z.z), 1e-4),
			_treb.get("stone")]


func _process(delta: float) -> void:
	var sig := _signature()
	if sig != _last_sig:
		var first := _last_sig.is_empty()
		_last_sig = sig
		if not first:
			_dirty = true
			_quiet = 0.0
			_show = SHOW_TIME
	if float(_treb.get("stone")) > 0.0:
		_last_kg = float(_treb.get("stone"))
	if _treb.get("arm_state") == 3:          # Arm.FIRING: the real stone is on its way
		_show = 0.0
	if _dirty:
		_quiet += delta
		_stale += delta
		if _quiet >= SETTLE or _stale >= MAX_STALE:
			_compute()
			_dirty = false
			_stale = 0.0
	if _show <= 0.0 or _points.size() < 2:
		visible = false
		return
	_show -= delta
	visible = true
	var a := clampf(_show / FADE_TIME, 0.0, 1.0)
	for m in [_mat_line, _mat_ring, _mat_beam]:
		m.set_shader_parameter("fade", a)
	_draw_ribbon()


func _compute() -> void:
	var kg := _last_kg
	var launch: Dictionary = _treb.predict_launch(kg)
	_points = PackedVector3Array()
	_hit = false
	if launch.is_empty():
		return
	var p: Vector3 = launch["pos"]
	var v: Vector3 = launch["vel"]
	# the same drag as projectile.gd: F = -k |v| v, with k from the stone's size
	var r := pow(3.0 * kg / (4.0 * PI * 2500.0), 1.0 / 3.0)
	var k := 0.5 * 1.225 * 0.47 * PI * r * r / kg
	var g := Vector3.DOWN * float(ProjectSettings.get_setting("physics/3d/default_gravity", 9.8))
	var dt := 1.0 / float(Engine.physics_ticks_per_second)
	var space := get_world_3d().direct_space_state
	_points.append(p)
	var t := 0.0
	while t < 40.0:
		var acc := g - k * v.length() * v
		var nv := v + acc * dt
		var np := p + nv * dt
		var q := PhysicsRayQueryParameters3D.create(p, np, 1 | 2)
		var hit := space.intersect_ray(q) if t > 0.15 else {}   # clear of the trebuchet's own frame
		if not hit.is_empty():
			_impact = hit["position"]
			_points.append(_impact)
			_hit = true
			break
		p = np
		v = nv
		t += dt
		if fmod(t, dt * 3.0) < dt:            # keep the drawn line light: every third step
			_points.append(p)
	if _hit:
		_ring.global_position = _impact + Vector3.UP * 0.4
		_beam.global_position = _impact + Vector3.UP * 30.0
	_ring.visible = _hit
	_beam.visible = _hit


## A flat band facing the camera, widening with distance so it reads at any range.
func _draw_ribbon() -> void:
	_imesh.clear_surfaces()
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var eye := cam.global_position
	_imesh.surface_begin(Mesh.PRIMITIVE_TRIANGLE_STRIP)
	var n := _points.size()
	var dist := 0.0
	for i in n:
		if i > 0:
			dist += _points[i].distance_to(_points[i - 1])
		var p := _points[i]
		var tangent := (_points[mini(i + 1, n - 1)] - _points[maxi(i - 1, 0)]).normalized()
		var to_eye := eye - p
		var side := tangent.cross(to_eye).normalized()
		var width := clampf(to_eye.length() * 0.004, 0.06, 2.5)
		_imesh.surface_set_uv(Vector2(dist, 0.0))     # metres along the arc, for the dashes
		_imesh.surface_add_vertex(p - side * width)
		_imesh.surface_set_uv(Vector2(dist, 1.0))
		_imesh.surface_add_vertex(p + side * width)
	_imesh.surface_end()
