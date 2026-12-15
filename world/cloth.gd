extends Node3D
## Cloth: banners, standards, pennants and tent canvas moving in the wind.
##
## Finds the cloth grids that tools/build_camp.py exports (MeshInstance3D names containing
## "Cloth"; "PinLeft" means the u = 0 column is lashed to a pole, otherwise the top row hangs from
## a crossbar) and drives them with world/cloth.gdshader. Each grid's shape lives in a small float
## texture, one texel per particle:
## - Cloth within SIM_RANGE of the camera (the nearest MAX_SIM) is simulated: Verlet integration,
##   gravity, wind with gusts on every quad (pressure on its normal, so flags flutter and banners
##   belly out), then distance constraints (structural, shear and bending) with the pinned edge
##   following its pole. The simulations run in parallel on the WorkerThreadPool while the frame
##   renders, and are uploaded the next frame.
## - Farther cloth keeps its rest pose and the shader ripples it with a matching travelling wave.
## Tent canvas gets world/canvas.gdshader (shader billowing only).
## It also plants extra war banners around the camp (EXTRA) unless nodes of those names exist.

const SIM_RANGE := 80.0
const MAX_SIM := 16
const STEP := 1.0 / 60.0
const MAX_STEPS := 3
const ITERATIONS := 6
const WIND_DIR := Vector3(0.9, 0.0, 0.4)   # world/foliage.gdshader's wind_direction (x, z)
const WIND_SPEED := 5.5                    # m/s at the height of a gust
const FAB := "res://assets/textures/fabric/"

# Extra banners in the trebuchet's frame (x right, -z toward the village), like the target's
# foreground: tall standards flanking the throwing line and banners among the tents. All clear of
# the throw path (|x| > 6 ahead of the engine), the stone piles (x 6.8, z -3..-11) and patrols.
const EXTRA := [
	["banner_tall", Vector3(-8.0, 0.0, -21.0), 0.3],
	["banner_tall", Vector3(10.0, 0.0, -19.0), -0.2],
	["banner_tall", Vector3(-19.0, 0.0, 7.0), 1.2],
	["banner_tall", Vector3(19.5, 0.0, 9.0), -1.0],
	["banner", Vector3(0.0, 0.0, 36.0), 0.2],
	["banner_tall", Vector3(-25.0, 0.0, 31.0), 0.5],
	["banner_tall", Vector3(26.0, 0.0, 39.0), -0.4],
	["banner", Vector3(-11.0, 0.0, 33.5), 0.9],
]


class Cloth:
	var mi: MeshInstance3D
	var mat: ShaderMaterial
	var w := 0
	var h := 0
	var size := Vector2.ONE
	var pin_left := false
	var simulate := true
	var wave := 0.1
	var lean := 0.0
	var rest := PackedVector3Array()       # mesh-local pose used at a distance and to start from
	var wave_axis := Vector3(0, 0, 1)
	var pos := PackedVector3Array()        # world space while simulating
	var prev := PackedVector3Array()
	var inv_mass := PackedFloat32Array()
	var force := PackedVector3Array()
	var ca := PackedInt32Array()
	var cb := PackedInt32Array()
	var crest := PackedFloat32Array()
	var cstiff := PackedFloat32Array()
	var area := 0.0
	var mass := 0.0
	var xf := Transform3D()
	var inv_xf := Transform3D()
	var gust_phase := 0.0
	var active := false
	var acc := 0.0
	var frame_dt := 0.0
	var time := 0.0
	var data := PackedFloat32Array()
	var img: Image
	var tex: ImageTexture

	func idx(i: int, j: int) -> int:
		return j * w + i

	func add_link(a: int, b: int, stiff: float) -> void:
		ca.append(a)
		cb.append(b)
		crest.append(rest[a].distance_to(rest[b]))
		cstiff.append(stiff)

	func build_constraints() -> void:
		for j in h:
			for i in w:
				if i + 1 < w:
					add_link(idx(i, j), idx(i + 1, j), 1.0)
				if j + 1 < h:
					add_link(idx(i, j), idx(i, j + 1), 1.0)
				if i + 1 < w and j + 1 < h:
					add_link(idx(i, j), idx(i + 1, j + 1), 0.4)
					add_link(idx(i + 1, j), idx(i, j + 1), 0.4)
				if i + 2 < w:
					add_link(idx(i, j), idx(i + 2, j), 0.12)
				if j + 2 < h:
					add_link(idx(i, j), idx(i, j + 2), 0.12)

	func pinned(i: int, j: int) -> bool:
		return i == 0 if pin_left else j == 0

	func write_local(points: PackedVector3Array, world: bool) -> void:
		for k in points.size():
			var p: Vector3 = inv_xf * points[k] if world else points[k]
			data[k * 3] = p.x
			data[k * 3 + 1] = p.y
			data[k * 3 + 2] = p.z

	func upload() -> void:
		img.set_data(w, h, false, Image.FORMAT_RGBF, data.to_byte_array())
		tex.update(img)

	func start() -> void:
		# Begin from the rest pose, in world space.
		var n := w * h
		pos.resize(n)
		prev.resize(n)
		force.resize(n)
		for k in n:
			pos[k] = xf * rest[k]
			prev[k] = pos[k]
		acc = 0.0

	# Runs on a worker thread: touches only this object's arrays.
	func advance() -> void:
		acc = minf(acc + frame_dt, STEP * MAX_STEPS)
		var steps := 0
		while acc >= STEP:
			acc -= STEP
			time += STEP
			step(STEP, time)
			steps += 1
		if steps > 0:
			write_local(pos, true)

	func step(dt: float, t: float) -> void:
		var n := w * h
		# Wind: the trees' gust envelope plus slower and faster swirls that differ along the cloth.
		var gust := sin(t * 0.35 + gust_phase * 0.3) * 0.5 + 0.5
		var base := WIND_DIR.normalized() * WIND_SPEED * (0.3 + 0.9 * gust)
		var side := Vector3(-WIND_DIR.z, 0.0, WIND_DIR.x).normalized()
		for k in n:
			force[k] = Vector3.ZERO
		var quad_area := area / float((w - 1) * (h - 1))
		for j in h - 1:
			for i in w - 1:
				var a := j * w + i
				var b := a + 1
				var c := a + w + 1
				var d := a + w
				var pa := pos[a]
				var pb := pos[b]
				var pc := pos[c]
				var pd := pos[d]
				var nrm := (pc - pa).cross(pd - pb)
				var nl := nrm.length()
				if nl < 1e-8:
					continue
				nrm /= nl
				var centre := (pa + pb + pc + pd) * 0.25
				var swirl := sin(t * 2.3 + centre.x * 0.8 + centre.z * 0.6 + centre.y * 1.3 + gust_phase)
				var swirl2 := sin(t * 5.1 + centre.y * 2.7 + centre.x * 1.9)
				var wind := base * (1.0 + 0.3 * swirl) + side * (swirl2 * 0.18 * base.length()) \
					+ Vector3(0.0, swirl * 0.4, 0.0)
				var vel := ((pa - prev[a]) + (pb - prev[b]) + (pc - prev[c]) + (pd - prev[d])) * (0.25 / dt)
				var rel := wind - vel
				var vn := nrm.dot(rel)
				# Pressure on the face, plus a little skin friction along it.
				var f := (nrm * (vn * 0.55) + (rel - nrm * vn) * 0.04) * (quad_area * 0.25)
				force[a] += f
				force[b] += f
				force[c] += f
				force[d] += f
		var g := Vector3(0.0, -9.81, 0.0)
		var pm := mass / float(n)
		for k in n:
			if inv_mass[k] == 0.0:
				pos[k] = xf * rest[k]
				prev[k] = pos[k]
				continue
			var p := pos[k]
			var v := (p - prev[k]) * 0.992
			if v.length_squared() > 0.25:
				v = v.normalized() * 0.5
			prev[k] = p
			pos[k] = p + v + (g + force[k] / pm) * (dt * dt)
		var m := ca.size()
		for it in ITERATIONS:
			for c in m:
				var a := ca[c]
				var b := cb[c]
				var wa := inv_mass[a]
				var wb := inv_mass[b]
				var ws := wa + wb
				if ws == 0.0:
					continue
				var dlt := pos[b] - pos[a]
				var l := dlt.length()
				if l < 1e-7:
					continue
				var corr := dlt * ((l - crest[c]) / (l * ws) * cstiff[c])
				pos[a] += corr * wa
				pos[b] -= corr * wb
		# Recover from anything that went non-finite.
		if not pos[n - 1].is_finite():
			start()


var cloths: Array = []
var _running: Array = []
var _task := -1
var _reselect := 0.0
var _textures := {}


func _ready() -> void:
	_plant_banners()
	_setup.call_deferred()


func _plant_banners() -> void:
	var camp := get_tree().current_scene.find_child("SiegeCamp", false, false) as Node3D
	var treb := camp.find_child("Trebuchet", false, false) as Node3D if camp else null
	var terrain := get_tree().current_scene.find_child("Terrain3D", false, false)
	if treb == null:
		return
	var yaw := treb.rotation.y
	var k := 0
	for e in EXTRA:
		var nm := "WarBanner%d" % k
		k += 1
		if camp.find_child(nm, false, false):
			continue
		var w: Vector3 = treb.position + Basis(Vector3.UP, yaw) * (e[1] as Vector3)
		var hgt := w.y
		if terrain and terrain.get("data"):
			var th: float = terrain.data.get_height(w)
			if is_finite(th):
				hgt = th
		w.y = hgt - 0.3
		var node := (load("res://assets/models/camp/%s.glb" % e[0]) as PackedScene).instantiate() as Node3D
		node.name = nm
		node.position = w
		node.rotation.y = yaw + e[2]
		camp.add_child(node)
		var body := StaticBody3D.new()
		var shape := CollisionShape3D.new()
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.09
		cyl.height = 9.5
		shape.shape = cyl
		shape.position.y = 4.75
		body.add_child(shape)
		node.add_child(body)


func _setup() -> void:
	var scene := get_tree().current_scene
	for mi in scene.find_children("*", "MeshInstance3D", true, false):
		var m3 := mi as MeshInstance3D
		var nm := String(m3.name)
		if nm.begins_with("TentCanvas"):
			m3.material_override = _canvas_material(nm.contains("Valance"))
		elif nm.contains("Cloth") and m3.mesh:
			# siege_game gives camp props trimesh collision; cloth must not be solid.
			for ch in m3.get_children():
				if ch is StaticBody3D:
					ch.queue_free()
			var c := _make_cloth(m3)
			if c:
				cloths.append(c)


func _tex(path: String) -> Texture2D:
	if not _textures.has(path):
		_textures[path] = load(FAB + path)
	return _textures[path]


func _canvas_material(valance: bool) -> ShaderMaterial:
	var key := "canvas_valance" if valance else "canvas"
	if _textures.has(key):
		return _textures[key]
	var mat := ShaderMaterial.new()
	mat.shader = load("res://world/canvas.gdshader")
	mat.set_shader_parameter("albedo_tex", _tex("hessian_380_dye.png"))
	mat.set_shader_parameter("normal_tex", _tex("hessian_380_normal.png"))
	mat.set_shader_parameter("rough_tex", _tex("hessian_380_rough.png"))
	mat.set_shader_parameter("valance", valance)
	if valance:
		mat.set_shader_parameter("tint", Color(0.12, 0.1, 0.09))
		mat.set_shader_parameter("translucency", 0.25)
	_textures[key] = mat
	return mat


func _make_cloth(m3: MeshInstance3D) -> Cloth:
	var arrays := m3.mesh.surface_get_arrays(0)
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var uvs: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV]
	if uvs.is_empty():
		return null
	# The render grid: count the distinct UV columns and rows.
	var us := {}
	var vs := {}
	for uv in uvs:
		us[snappedf(uv.x, 0.0005)] = true
		vs[snappedf(uv.y, 0.0005)] = true
	var nu := us.size() - 1
	var nv := vs.size() - 1
	var by_uv := {}
	for k in uvs.size():
		by_uv[Vector2i(roundi(uvs[k].x * nu), roundi(uvs[k].y * nv))] = verts[k]
	var c := Cloth.new()
	c.mi = m3
	var nm := String(m3.name)
	c.pin_left = nm.contains("PinLeft")
	# Particles on every other render vertex (Catmull-Rom fills in between).
	var su := 2 if nu % 2 == 0 else 1
	var sv := 2 if nv % 2 == 0 else 1
	c.w = nu / su + 1
	c.h = nv / sv + 1
	c.rest.resize(c.w * c.h)
	for j in c.h:
		for i in c.w:
			c.rest[c.idx(i, j)] = by_uv.get(Vector2i(i * su, j * sv), Vector3.ZERO)
	var x_len := c.rest[c.idx(0, 0)].distance_to(c.rest[c.idx(c.w - 1, 0)])
	var y_len := c.rest[c.idx(0, 0)].distance_to(c.rest[c.idx(0, c.h - 1)])
	c.size = Vector2(x_len, y_len)
	c.area = x_len * y_len
	c.build_constraints()
	c.inv_mass.resize(c.w * c.h)
	for j in c.h:
		for i in c.w:
			c.inv_mass[c.idx(i, j)] = 0.0 if c.pinned(i, j) else 1.0
	c.xf = m3.global_transform
	c.inv_xf = c.xf.affine_inverse()
	c.gust_phase = dot2(c.xf.origin)
	c.time = Time.get_ticks_msec() / 1000.0
	var wind_local := (c.inv_xf.basis * WIND_DIR).normalized()
	wind_local.y = 0.0
	wind_local = wind_local.normalized()

	var mat := ShaderMaterial.new()
	mat.shader = load("res://world/cloth.gdshader")
	var sd := absf(sin(c.xf.origin.x * 12.9898 + c.xf.origin.z * 78.233)) * 43758.5453
	var r := sd - floorf(sd)
	var canvas := nm.contains("Flap")
	var fabric := "hessian_380" if canvas else "rough_linen"
	mat.set_shader_parameter("albedo_tex", _tex(fabric + "_dye.png"))
	mat.set_shader_parameter("normal_tex", _tex(fabric + "_normal.png"))
	mat.set_shader_parameter("rough_tex", _tex(fabric + "_rough.png"))
	mat.set_shader_parameter("pin_mode", 1 if c.pin_left else 0)
	mat.set_shader_parameter("phase", r * 6.283)
	mat.set_shader_parameter("wear", r)
	if canvas:
		c.simulate = false        # it lies against the tent wall: shader billowing only
		c.wave = 0.06
		mat.set_shader_parameter("shape", 4)
		mat.set_shader_parameter("dye", Color(0.8, 0.74, 0.62))
		mat.set_shader_parameter("tex_density", 1.1)
		mat.set_shader_parameter("wave_one_sided", 1.0)
		mat.set_shader_parameter("translucency", 0.55)
		mat.set_shader_parameter("fray", 0.02)
	elif nm.contains("Pennant"):
		c.wave = 0.06
		mat.set_shader_parameter("shape", 3)
		mat.set_shader_parameter("dye", Color(0.5, 0.05, 0.04))
		mat.set_shader_parameter("fray", 0.02)
	elif c.pin_left:
		c.wave = 0.22
		mat.set_shader_parameter("shape", 2)
		mat.set_shader_parameter("dye", Color(0.42, 0.035, 0.03) if r < 0.7 else Color(0.06, 0.05, 0.055))
	else:
		c.wave = 0.14
		c.lean = 0.5
		mat.set_shader_parameter("shape", 1)
		mat.set_shader_parameter("dye", Color(0.4, 0.035, 0.03) if r < 0.7 else Color(0.06, 0.05, 0.055))
		mat.set_shader_parameter("emblem", 1.0)
	# Flags lashed to a pole stream downwind; turn their rest pose (about the pole) to match.
	if c.pin_left:
		var pole := c.rest[c.idx(0, 0)]
		var ang := atan2(-wind_local.z, wind_local.x)
		var rot := Basis(Vector3.UP, ang)
		for k in c.rest.size():
			var p := c.rest[k] - pole
			c.rest[k] = pole + rot * Vector3(p.x, p.y - p.x * 0.18, p.z)   # and droop a little
		c.wave_axis = rot * Vector3(0, 0, 1)
	mat.set_shader_parameter("grid", Vector2i(c.w, c.h))
	mat.set_shader_parameter("cloth_size", c.size)
	mat.set_shader_parameter("wave_axis", c.wave_axis)
	mat.set_shader_parameter("wind_local", wind_local)
	mat.set_shader_parameter("lean", c.lean)
	c.mass = c.area * (0.35 if not c.pin_left else 0.22)   # kg: heavy wool, lighter flags
	c.data.resize(c.w * c.h * 3)
	c.write_local(c.rest, false)
	c.img = Image.create_from_data(c.w, c.h, false, Image.FORMAT_RGBF, c.data.to_byte_array())
	c.tex = ImageTexture.create_from_image(c.img)
	mat.set_shader_parameter("pos_tex", c.tex)
	_set_far(c, mat)
	c.mat = mat
	m3.material_override = mat
	# The shader moves the vertices: make sure the cloth is never culled while it swings.
	var aabb := m3.mesh.get_aabb()
	m3.custom_aabb = aabb.grow(maxf(c.size.x, c.size.y))
	return c


static func dot2(o: Vector3) -> float:
	return o.x * 0.071 + o.z * 0.113


func _set_far(c: Cloth, mat: ShaderMaterial) -> void:
	c.active = false
	c.write_local(c.rest, false)
	c.upload()
	mat.set_shader_parameter("wave_amp", c.wave)


func _process(delta: float) -> void:
	if _task >= 0:
		WorkerThreadPool.wait_for_group_task_completion(_task)
		_task = -1
		for c in _running:
			c.upload()
	if cloths.is_empty():
		return
	_reselect -= delta
	if _reselect <= 0.0:
		_reselect = 0.5
		_select()
	_running.clear()
	var now := Time.get_ticks_msec() / 1000.0
	for c in cloths:
		if c.active:
			c.xf = c.mi.global_transform
			c.inv_xf = c.xf.affine_inverse()
			c.frame_dt = minf(delta, 0.1)
			_running.append(c)
	if not _running.is_empty():
		_task = WorkerThreadPool.add_group_task(_advance, _running.size(), -1, true, "cloth")


func _advance(i: int) -> void:
	_running[i].advance()


func _select() -> void:
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var eye := cam.global_position
	var near: Array = []
	for c in cloths:
		if c.simulate and c.mi.is_visible_in_tree():
			var d: float = c.mi.global_transform.origin.distance_to(eye)
			if d < SIM_RANGE:
				near.append([d, c])
	near.sort_custom(func(a, b): return a[0] < b[0])
	var want := {}
	for k in mini(near.size(), MAX_SIM):
		want[near[k][1]] = true
	for c in cloths:
		var on := want.has(c)
		if on and not c.active:
			c.active = true
			c.xf = c.mi.global_transform
			c.inv_xf = c.xf.affine_inverse()
			c.start()
			c.mat.set_shader_parameter("wave_amp", 0.0)
		elif not on and c.active:
			_set_far(c, c.mat)


func _exit_tree() -> void:
	if _task >= 0:
		WorkerThreadPool.wait_for_group_task_completion(_task)
		_task = -1
