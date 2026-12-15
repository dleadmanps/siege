extends MeshInstance3D
## The river surface. Replaces the flat build-time plane with a ribbon that follows the channel
## (river_x, same curve as tools/build_world.gd), cut into 32 m chunks. Each chunk has a dense
## near mesh (0.5 m grid, for the vertex waves in water.gdshader) and a coarse far mesh, swapped by
## visibility range. Also feeds the sun's direction and colour to the shader for the glints.

const HALF_LEN := 512.0      # river runs the full map, z in [-512, 512]
const CHUNK := 32.0
const CORE := 12.0           # |u| covered by the fine grid; the banks are at about 11.5 m
const APRON := 16.0          # total half width; the terrain is above the water past ~11 m
const NEAR_END := 120.0

var mat: ShaderMaterial
var sun: DirectionalLight3D
var glow: DirectionalLight3D
var _sun_t := 0.0


static func river_x(z: float) -> float:
	return 18.0 * sin(z / 90.0) + 8.0 * sin(z / 37.0 + 1.3)


func _ready() -> void:
	# Deferred, so tools/build_world.gd (which adds this node and saves the scene in one go)
	# still saves the plane and its material.
	_build.call_deferred()


func _build() -> void:
	mat = _material()
	mesh = null   # the chunks below take over
	var z := -HALF_LEN
	while z < HALF_LEN - 0.01:
		_chunk(z, minf(z + CHUNK, HALF_LEN))
		z += CHUNK


func _material() -> ShaderMaterial:
	var m: Material = null
	if mesh:
		m = mesh.surface_get_material(0) if mesh.get_surface_count() > 0 else null
		if m == null and mesh is PrimitiveMesh:
			m = (mesh as PrimitiveMesh).material
	var sm := m as ShaderMaterial
	if sm == null:
		sm = ShaderMaterial.new()
		sm.shader = load("res://world/water.gdshader")
	if sm.get_shader_parameter("normal_tex") == null:
		sm.set_shader_parameter("normal_tex", load("res://assets/textures/water/water_normal.png"))
	if sm.get_shader_parameter("noise_tex") == null:
		sm.set_shader_parameter("noise_tex", load("res://assets/textures/water/water_noise.png"))
	return sm


func _columns(step_core: float, step_apron: float) -> PackedFloat32Array:
	var us := PackedFloat32Array()
	var u := -APRON
	while u < -CORE - 0.01:
		us.append(u)
		u += step_apron
	u = -CORE
	while u < CORE + 0.01:
		us.append(u)
		u += step_core
	u = CORE + step_apron
	while u < APRON + 0.01:
		us.append(u)
		u += step_apron
	return us


func _chunk(z0: float, z1: float) -> void:
	var zc := (z0 + z1) * 0.5
	var origin := Vector3(river_x(zc), 0.0, zc)
	var near := _grid(z0, z1, 0.5, _columns(0.5, 2.0), origin)
	var far := _grid(z0, z1, 4.0, _columns(2.0, 4.0), origin)
	for k in 2:
		var mi := MeshInstance3D.new()
		mi.name = "Near" if k == 0 else "Far"
		mi.mesh = near if k == 0 else far
		mi.position = origin
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.extra_cull_margin = 0.5
		if k == 0:
			mi.visibility_range_end = NEAR_END
		else:
			mi.visibility_range_begin = NEAR_END
		add_child(mi)


func _grid(z0: float, z1: float, step_z: float, us: PackedFloat32Array, origin: Vector3) -> ArrayMesh:
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var idx := PackedInt32Array()
	var rows := int(round((z1 - z0) / step_z)) + 1
	var cols := us.size()
	for r in rows:
		var z := lerpf(z0, z1, float(r) / float(rows - 1))
		var rx := river_x(z)
		for u in us:
			verts.append(Vector3(rx + u, 0.0, z) - origin)
			normals.append(Vector3.UP)
	for r in rows - 1:
		for c in cols - 1:
			var a := r * cols + c
			var b := a + cols
			idx.append_array([a, a + 1, b, a + 1, b + 1, b])
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = normals
	arr[Mesh.ARRAY_INDEX] = idx
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	am.surface_set_material(0, mat)
	return am


func _process(delta: float) -> void:
	if mat == null:
		return
	_sun_t -= delta
	if (sun == null or glow == null) and _sun_t <= 0.0:
		_sun_t = 1.0
		var scene := get_tree().current_scene
		if scene:
			sun = scene.find_child("Sun", true, false) as DirectionalLight3D
			glow = scene.find_child("FireGlow", true, false) as DirectionalLight3D
	_feed(sun, "sun")
	_feed(glow, "glow")


func _feed(light: DirectionalLight3D, prefix: String) -> void:
	var on := is_instance_valid(light) and light.is_visible_in_tree()
	mat.set_shader_parameter(prefix + "_energy", light.light_energy if on else 0.0)
	if on:
		mat.set_shader_parameter(prefix + "_dir", light.global_transform.basis.z.normalized())
		mat.set_shader_parameter(prefix + "_color", light.light_color)
