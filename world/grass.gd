extends Node3D
## Short meadow grass around the active camera, only where the terrain shows its leafy-grass
## texture. world/siege_game.gd adds this node after the terrain and atmosphere are set up.
##
## The ground is tiled in CHUNK-metre squares; each square near the camera gets a
## MultiMeshInstance3D of blade clumps. All squares share one pattern of clumps (turned and
## mirrored per square so it never visibly repeats); world/grass.gdshader plants each blade on
## the terrain from the Terrain3D height and control maps, so nothing is rebuilt as the camera
## moves: squares are only handed from one place to another. Instances are sorted by a random
## rank, so a square further away simply draws a shorter prefix of the same list (with a
## lighter mesh), and the shader thins and dithers the rest out with distance.
##
## Trampling: everyone walking (the player, patrolling soldiers, rolling stones) stamps a small
## wrapping world-space map with the time and direction they pushed the grass; the shader bends
## blades by it and lets them stand back up over a few seconds.

const CHUNK := 8.0
const RADIUS := 46.0                    # chunks whose nearest point is within this of the camera
const CLUMPS := 2304                    # clumps per chunk at full density (36 per square metre)
const HI_DIST := 15.0                   # chunks nearer than this use the detailed clump mesh
const LO_FRACTIONS := [1.0, 0.6, 0.38, 0.24]
const TRAMPLE_SIZE := 256
const TRAMPLE_RES := 0.25
const MASK_RES := 0.5
const SHADER := preload("res://world/grass.gdshader")

var terrain: Node
var mat: ShaderMaterial
var hi_mm: MultiMesh
var lo_mms: Array[MultiMesh] = []
var pool: Array[MultiMeshInstance3D] = []
var active := {}                        # Vector2i -> MultiMeshInstance3D
var info := {}                          # Vector2i -> Vector2(min height, max height), or null
var center := Vector2i(1 << 30, 1 << 30)
var grass_id := 0
var auto_base := 1
var auto_overlay := 0
var auto_slope := 2.6
var auto_hr := 0.35
var water_level := 9.1
var max_height := 75.0
var min_normal_y := 0.86

var near_full := 9.0
var mid_dist := 30.0
var far_density := 0.22
var fade_end := 44.0

var trample_img: Image
var trample_tex: ImageTexture
var trample_dirty := false
var clock := 0.0
var walkers := {}                       # node -> last position


func _ready() -> void:
	terrain = get_tree().current_scene.find_child("Terrain3D", false, false)
	if terrain == null or terrain.data == null:
		push_warning("Grass: no Terrain3D found")
		return
	_read_terrain_settings()
	mat = ShaderMaterial.new()
	mat.shader = SHADER
	_upload_terrain_maps()
	if mat == null:
		return
	_setup_trample()
	mat.set_shader_parameter("grass_id", grass_id)
	mat.set_shader_parameter("auto_base_id", auto_base)
	mat.set_shader_parameter("auto_overlay_id", auto_overlay)
	mat.set_shader_parameter("auto_slope", auto_slope)
	mat.set_shader_parameter("auto_height_reduction", auto_hr)
	mat.set_shader_parameter("water_level", water_level)
	mat.set_shader_parameter("max_height", max_height)
	mat.set_shader_parameter("min_normal_y", min_normal_y)
	mat.set_shader_parameter("near_full", near_full)
	mat.set_shader_parameter("mid_dist", mid_dist)
	mat.set_shader_parameter("far_density", far_density)
	mat.set_shader_parameter("fade_end", fade_end)
	_match_tree_wind()
	_build_multimeshes()


# ---------------------------------------------------------------- terrain

func _read_terrain_settings() -> void:
	# The terrain's texture list: find the leafy-grass slot by name, slot 0 otherwise.
	if terrain.assets:
		for i in terrain.assets.get_texture_count():
			var ta = terrain.assets.get_texture(i)
			if ta and String(ta.name).to_lower().contains("grass"):
				grass_id = ta.id
				break
	var m = terrain.material
	if m:
		var v = m.get_shader_param("auto_base_texture")
		if v != null: auto_base = int(v)
		v = m.get_shader_param("auto_overlay_texture")
		if v != null: auto_overlay = int(v)
		v = m.get_shader_param("auto_slope")
		if v != null: auto_slope = float(v)
		v = m.get_shader_param("auto_height_reduction")
		if v != null: auto_hr = float(v)


func _upload_terrain_maps() -> void:
	var data = terrain.data
	var spacing: float = terrain.vertex_spacing
	var rs: float = float(terrain.region_size) * spacing
	var lo := Vector2(INF, INF)
	for loc in data.region_locations:
		lo = Vector2(minf(lo.x, loc.x), minf(lo.y, loc.y))
	var origin := lo * rs
	var hi: Image = data.layered_to_image(Terrain3DRegion.TYPE_HEIGHT)
	var ci: Image = data.layered_to_image(Terrain3DRegion.TYPE_CONTROL)
	if hi == null or ci == null or hi.is_empty():
		push_warning("Grass: terrain maps unavailable")
		mat = null
		return
	var height_tex := ImageTexture.create_from_image(hi)
	mat.set_shader_parameter("height_map", height_tex)
	mat.set_shader_parameter("map_origin", origin)
	mat.set_shader_parameter("map_spacing", spacing)
	mat.set_shader_parameter("map_size", Vector2(hi.get_size()))
	var size := Vector2(hi.get_size()) * spacing
	var mask := _build_mask(origin, size)
	_bake_ground(origin, size, spacing, height_tex, ImageTexture.create_from_image(ci), mask)


func _bake_ground(origin: Vector2, size: Vector2, spacing: float, height_tex: Texture2D, control_tex: Texture2D, mask_tex: Texture2D) -> void:
	# Decoding the control map (painted or autoshaded grass, slope, water, mask) for every blade
	# vertex would be wasted work: it is drawn once into a 0.5 m map the blades then sample.
	var n := Vector2i((size / MASK_RES).ceil())
	var sh := Shader.new()
	sh.code = BAKE_SHADER
	var sm := ShaderMaterial.new()
	sm.shader = sh
	for kv in [["height_map", height_tex], ["control_map", control_tex], ["mask_map", mask_tex],
			["map_origin", origin], ["map_spacing", spacing], ["ground_origin", origin],
			["ground_size", Vector2(n) * MASK_RES], ["grass_id", grass_id], ["auto_base_id", auto_base],
			["auto_overlay_id", auto_overlay], ["auto_slope", auto_slope], ["auto_height_reduction", auto_hr],
			["min_normal_y", min_normal_y], ["water_level", water_level], ["max_height", max_height]]:
		sm.set_shader_parameter(kv[0], kv[1])
	var vp := SubViewport.new()
	vp.name = "GroundBake"
	vp.size = n
	vp.disable_3d = true
	vp.transparent_bg = true
	vp.render_target_update_mode = SubViewport.UPDATE_ONCE
	var rect := ColorRect.new()
	rect.size = Vector2(n)
	rect.material = sm
	vp.add_child(rect)
	add_child(vp)
	mat.set_shader_parameter("ground_map", vp.get_texture())
	mat.set_shader_parameter("ground_origin", origin)
	mat.set_shader_parameter("ground_size", Vector2(n) * MASK_RES)


func _build_mask(origin: Vector2, size: Vector2) -> Texture2D:
	# No grass inside buildings, under the trebuchet and the camp's tents, crates and piles.
	var n := Vector2i((size / MASK_RES).ceil())
	var img := Image.create_empty(n.x, n.y, false, Image.FORMAT_L8)
	img.fill(Color.WHITE)
	var scene := get_tree().current_scene
	var blockers: Array[Node3D] = []
	var village := scene.find_child("Village", false, false)
	if village:
		for c in village.get_children():
			if c is Node3D:
				blockers.append(c)
	var camp := scene.find_child("SiegeCamp", false, false)
	if camp:
		for c in camp.get_children():
			if c is Node3D and not String(c.name).begins_with("Soldier"):
				blockers.append(c)
	for b in blockers:
		_stamp_footprint(img, origin, b)
	return ImageTexture.create_from_image(img)


func _stamp_footprint(img: Image, origin: Vector2, node: Node3D) -> void:
	# The node's footprint as an oriented box in its own frame, filled into the mask.
	var inv := node.global_transform.affine_inverse()
	var box := AABB()
	var first := true
	for vi in node.find_children("*", "VisualInstance3D", true, false):
		var v := vi as VisualInstance3D
		if not v.visible or v is Light3D:
			continue
		var a := v.get_aabb()
		if a.size.length() < 0.01:
			continue
		var xf := inv * v.global_transform
		for i in 8:
			var p: Vector3 = xf * a.get_endpoint(i)
			if first:
				box = AABB(p, Vector3.ZERO)
				first = false
			else:
				box = box.expand(p)
	if first:
		return
	var pad := 0.25
	var lo2 := Vector2(box.position.x - pad, box.position.z - pad)
	var hi2 := Vector2(box.end.x + pad, box.end.z + pad)
	var gx := node.global_transform
	var corners := [Vector3(lo2.x, 0, lo2.y), Vector3(hi2.x, 0, lo2.y), Vector3(lo2.x, 0, hi2.y), Vector3(hi2.x, 0, hi2.y)]
	var wmin := Vector2(INF, INF)
	var wmax := -wmin
	for c in corners:
		var w: Vector3 = gx * c
		wmin = Vector2(minf(wmin.x, w.x), minf(wmin.y, w.z))
		wmax = Vector2(maxf(wmax.x, w.x), maxf(wmax.y, w.z))
	var p0 := Vector2i(((wmin - origin) / MASK_RES).floor())
	var p1 := Vector2i(((wmax - origin) / MASK_RES).ceil())
	p0 = p0.clamp(Vector2i.ZERO, img.get_size() - Vector2i.ONE)
	p1 = p1.clamp(Vector2i.ZERO, img.get_size() - Vector2i.ONE)
	for y in range(p0.y, p1.y + 1):
		for x in range(p0.x, p1.x + 1):
			var w := origin + (Vector2(x, y) + Vector2(0.5, 0.5)) * MASK_RES
			var l: Vector3 = inv * Vector3(w.x, gx.origin.y, w.y)
			if l.x >= lo2.x and l.x <= hi2.x and l.z >= lo2.y and l.z <= hi2.y:
				img.set_pixel(x, y, Color.BLACK)


func _chunk_info(c: Vector2i):
	# Height range of a chunk, or null when no grass can grow anywhere in it.
	if info.has(c):
		return info[c]
	var data = terrain.data
	var hmin := INF
	var hmax := -INF
	var any := false
	var steps := 8
	for j in steps + 1:
		for i in steps + 1:
			var p := Vector3((c.x + float(i) / steps) * CHUNK, 0.0, (c.y + float(j) / steps) * CHUNK)
			var h: float = data.get_height(p)
			if is_nan(h):
				continue
			hmin = minf(hmin, h)
			hmax = maxf(hmax, h)
			if any or h < water_level + 0.1 or h > max_height:
				continue
			var ny: float = data.get_normal(p).y
			if ny < min_normal_y - 0.05:
				continue
			var base: int
			var over: int
			var blend: float
			if data.get_control_auto(p):
				base = auto_base
				over = auto_overlay
				blend = clampf(auto_slope * 2.0 * (ny - 1.0) + 1.0 - auto_hr * 0.01 * h, 0.0, 1.0)
			else:
				base = data.get_control_base_id(p)
				over = data.get_control_overlay_id(p)
				blend = data.get_control_blend(p)
			var w := (1.0 - blend if base == grass_id else 0.0) + (blend if over == grass_id else 0.0)
			if w > 0.05:
				any = true
	var r = Vector2(hmin, hmax) if any else null
	info[c] = r
	return r


func _match_tree_wind() -> void:
	# Lean the same way, and as hard, as the spruces' foliage.
	var assets = terrain.assets
	if assets == null or assets.get_mesh_count() == 0:
		return
	var ma = assets.get_mesh_asset(0)
	if ma == null or ma.scene_file == null:
		return
	var inst := ma.scene_file.instantiate() as Node
	for mi in inst.find_children("*", "MeshInstance3D", true, false):
		var m := (mi as MeshInstance3D)
		for s in m.mesh.get_surface_count() if m.mesh else 0:
			var sm := m.get_active_material(s) as ShaderMaterial
			if sm and sm.get_shader_parameter("wind_direction") != null:
				mat.set_shader_parameter("wind_direction", sm.get_shader_parameter("wind_direction"))
				mat.set_shader_parameter("wind_strength", sm.get_shader_parameter("wind_strength"))
				inst.free()
				return
	inst.free()


# ---------------------------------------------------------------- meshes

func _make_clump(blades: int, segs: int, radius: float, width: Vector2, height: Vector2, rng: RandomNumberGenerator) -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var cols := PackedColorArray()
	var uvs := PackedVector2Array()
	var uv2s := PackedVector2Array()
	var idx := PackedInt32Array()
	for b in blades:
		var a := rng.randf() * TAU
		var r := sqrt(rng.randf()) * radius
		var root := Vector3(cos(a) * r, 0.0, sin(a) * r)
		var L := rng.randf_range(height.x, height.y)
		var w := rng.randf_range(width.x, width.y)
		var face := rng.randf() * TAU
		var side := Vector3(cos(face), 0.0, sin(face))
		# Lean outward from the clump's centre, plus a little at random.
		var lean_dir := (root.normalized() if r > 0.005 else Vector3(cos(a), 0, sin(a)))
		lean_dir = (lean_dir + Vector3(rng.randf_range(-0.5, 0.5), 0, rng.randf_range(-0.5, 0.5))).normalized()
		var lean := rng.randf_range(0.12, 0.6)
		var twist := rng.randf_range(-0.6, 0.6)
		var rnd := rng.randf()
		var stiff := rng.randf_range(0.7, 1.2)
		var start := verts.size()
		for i in segs + 1:
			var t := float(i) / segs
			# The blade arcs over: its angle from vertical grows along it.
			var ang := lean * t * 1.4
			var pos := root
			# integrate the arc in a few steps for a smooth curve
			var steps := 6
			var acc := Vector3.ZERO
			for k in steps:
				var tk := t * (k + 0.5) / steps
				var ak := lean * tk * 1.4
				acc += (Vector3.UP * cos(ak) + lean_dir * sin(ak)) * (L * t / steps)
			pos += acc
			var tangent := (Vector3.UP * cos(ang) + lean_dir * sin(ang)).normalized()
			var sd := side.rotated(Vector3.UP, twist * t)
			sd = (sd - tangent * sd.dot(tangent)).normalized()
			var n := sd.cross(tangent).normalized()
			if i == segs:
				verts.append(pos)
				norms.append(n)
				cols.append(Color(1.0, rnd, stiff, 1.0))
				uvs.append(Vector2(0.5, 1.0))
				uv2s.append(Vector2(root.x, root.z))
			else:
				# Tapered: wide at the base, narrowing to a point; slightly folded along its midrib.
				var hw := w * 0.5 * pow(1.0 - t, 0.75) * (0.85 + 0.15 * sin(t * PI))
				for sgn in [-1.0, 1.0]:
					verts.append(pos + sd * hw * sgn + n * hw * 0.25)
					norms.append((n + sd * sgn * 0.45).normalized())
					cols.append(Color(t, rnd, stiff, 1.0))
					uvs.append(Vector2(0.5 + 0.5 * sgn, t))
					uv2s.append(Vector2(root.x, root.z))
		for i in segs - 1:
			var v0 := start + i * 2
			idx.append_array([v0, v0 + 2, v0 + 1, v0 + 1, v0 + 2, v0 + 3])
		var vt := start + (segs - 1) * 2
		idx.append_array([vt, vt + 2, vt + 1])
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	arr[Mesh.ARRAY_COLOR] = cols
	arr[Mesh.ARRAY_TEX_UV] = uvs
	arr[Mesh.ARRAY_TEX_UV2] = uv2s
	arr[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	mesh.surface_set_material(0, mat)
	return mesh


func _build_multimeshes() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 90210
	var hi_mesh := _make_clump(14, 4, 0.15, Vector2(0.010, 0.017), Vector2(0.12, 0.27), rng)
	var lo_mesh := _make_clump(9, 2, 0.15, Vector2(0.018, 0.028), Vector2(0.12, 0.25), rng)
	# One jittered grid of clumps, its instances sorted by random rank.
	var side := int(ceil(sqrt(float(CLUMPS))))
	var cell := CHUNK / side
	var xforms: Array[Transform3D] = []
	for j in side:
		for i in side:
			var p := Vector3((i + rng.randf()) * cell, 0.0, (j + rng.randf()) * cell)
			var s := rng.randf_range(0.8, 1.2)
			var basis := Basis(Vector3.UP, rng.randf() * TAU).scaled(Vector3(s, rng.randf_range(0.75, 1.25) * s, s))
			xforms.append(Transform3D(basis, p))
	# Shuffle: any prefix of the list is an even, random thinning of the whole.
	for i in range(xforms.size() - 1, 0, -1):
		var k := rng.randi_range(0, i)
		var tmp := xforms[i]
		xforms[i] = xforms[k]
		xforms[k] = tmp
	var count := xforms.size()
	hi_mm = _multimesh(hi_mesh, xforms, count, count, rng)
	for f in LO_FRACTIONS:
		lo_mms.append(_multimesh(lo_mesh, xforms, int(ceil(count * f)), count, rng))


func _multimesh(mesh: Mesh, xforms: Array[Transform3D], n: int, total: int, rng: RandomNumberGenerator) -> MultiMesh:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = n
	for i in n:
		mm.set_instance_transform(i, xforms[i])
		mm.set_instance_custom_data(i, Color((i + 0.5) / total, fposmod(i * 0.61803, 1.0), 0, 0))
	return mm


# ---------------------------------------------------------------- streaming

func _process(delta: float) -> void:
	if mat == null:
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var cp := cam.global_position
	var c := Vector2i(floori(cp.x / CHUNK), floori(cp.z / CHUNK))
	if c != center:
		center = c
		_restream(cp)
	_update_lods(cp)
	_trample(delta)


func _restream(cp: Vector3) -> void:
	var want := {}
	var reach := int(ceil(RADIUS / CHUNK)) + 1
	for j in range(-reach, reach + 1):
		for i in range(-reach, reach + 1):
			var k := center + Vector2i(i, j)
			var nearest := Vector2(clampf(cp.x, k.x * CHUNK, (k.x + 1) * CHUNK), clampf(cp.z, k.y * CHUNK, (k.y + 1) * CHUNK))
			if nearest.distance_to(Vector2(cp.x, cp.z)) > RADIUS:
				continue
			if _chunk_info(k) == null:
				continue
			want[k] = true
	for k in active.keys():
		if not want.has(k):
			var mmi: MultiMeshInstance3D = active[k]
			mmi.visible = false
			pool.append(mmi)
			active.erase(k)
	for k in want:
		if active.has(k):
			continue
		var mmi: MultiMeshInstance3D
		if pool.is_empty():
			mmi = MultiMeshInstance3D.new()
			mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
			add_child(mmi)
		else:
			mmi = pool.pop_back()
		var hr: Vector2 = info[k]
		# Turn and mirror the shared pattern per chunk so it never repeats visibly.
		var v: int = (k.x * 7 + k.y * 13) & 7
		var basis := Basis(Vector3.UP, (v & 3) * PI * 0.5)
		if v & 4:
			basis = basis * Basis.from_scale(Vector3(-1, 1, 1))
		var half := Vector3(CHUNK * 0.5, 0, CHUNK * 0.5)
		mmi.transform = Transform3D(basis, Vector3(k.x * CHUNK, 0, k.y * CHUNK) + half - basis * half)
		mmi.custom_aabb = AABB(Vector3(-0.5, hr.x - 0.5, -0.5), Vector3(CHUNK + 1.0, hr.y - hr.x + 1.5, CHUNK + 1.0))
		mmi.set_meta("hr", hr)
		mmi.set_meta("key", k)
		mmi.visible = true
		active[k] = mmi


func _update_lods(cp: Vector3) -> void:
	for k in active:
		var mmi: MultiMeshInstance3D = active[k]
		var hr: Vector2 = mmi.get_meta("hr")
		var nearest := Vector3(clampf(cp.x, k.x * CHUNK, (k.x + 1) * CHUNK), clampf(cp.y, hr.x, hr.y + 0.4),
			clampf(cp.z, k.y * CHUNK, (k.y + 1) * CHUNK))
		var d := nearest.distance_to(cp)
		var mm: MultiMesh = null
		if d < fade_end:
			if d < HI_DIST:
				mm = hi_mm
			else:
				var need := lerpf(1.0, far_density, smoothstep(near_full, mid_dist, d)) + 0.06
				mm = lo_mms[0]
				for i in LO_FRACTIONS.size():
					if LO_FRACTIONS[i] >= need:
						mm = lo_mms[i]
		if mmi.multimesh != mm:
			mmi.multimesh = mm
		mmi.visible = mm != null


# ---------------------------------------------------------------- trampling

func _setup_trample() -> void:
	trample_img = Image.create_empty(TRAMPLE_SIZE, TRAMPLE_SIZE, false, Image.FORMAT_RGBAF)
	trample_img.fill(Color(-100.0, 0, 0, 0))
	trample_tex = ImageTexture.create_from_image(trample_img)
	mat.set_shader_parameter("trample_map", trample_tex)
	mat.set_shader_parameter("trample_res", TRAMPLE_RES)
	mat.set_shader_parameter("trample_size", TRAMPLE_SIZE)


func _walkers() -> Array[Node3D]:
	var out: Array[Node3D] = []
	var p := get_tree().get_first_node_in_group("player") as Node3D
	if p == null:
		p = get_tree().current_scene.find_child("Player", true, false) as Node3D
	if p:
		out.append(p)
	var camp := get_tree().current_scene.find_child("SiegeCamp", false, false)
	if camp:
		for c in camp.get_children():
			if String(c.name).begins_with("Soldier") and c.get("mode") == "patrol":
				out.append(c)
	for s in get_tree().get_nodes_in_group("projectile"):
		if s is Node3D:
			out.append(s)
	return out


func _trample(delta: float) -> void:
	clock += delta
	mat.set_shader_parameter("trample_now", clock)
	var cam := get_viewport().get_camera_3d()
	var focus := Vector4(0, 0, 0, -1)
	var lo := Vector2(INF, INF)
	var hi := -lo
	for w in _walkers():
		var pos := w.global_position
		var ground: float = terrain.data.get_height(pos)
		if is_nan(ground) or pos.y - ground > 0.6:
			continue
		if cam and pos.distance_to(cam.global_position) > fade_end + 10.0:
			continue
		var last: Vector3 = walkers.get(w, pos)
		walkers[w] = pos
		var vel := Vector2(pos.x - last.x, pos.z - last.z) / maxf(delta, 1e-3)
		var radius := 0.5 if w is CharacterBody3D else 0.42
		if w is RigidBody3D:
			radius = 0.3
		_stamp(Vector2(pos.x, pos.z), vel, radius)
		lo = Vector2(minf(lo.x, pos.x), minf(lo.y, pos.z))
		hi = Vector2(maxf(hi.x, pos.x), maxf(hi.y, pos.z))
	# Keep the shader's trample lookups to where they can matter (recent trails included).
	if lo.x < INF:
		var c := (lo + hi) * 0.5
		var r := (hi - lo).length() * 0.5 + 40.0
		focus = Vector4(c.x, c.y, 0, r)
		set_meta("focus", focus)
		set_meta("focus_t", clock)
	elif clock - float(get_meta("focus_t", -100.0)) < 6.0:
		focus = get_meta("focus")
	mat.set_shader_parameter("trample_focus", focus)
	if trample_dirty:
		trample_tex.update(trample_img)
		trample_dirty = false


func _stamp(p: Vector2, vel: Vector2, radius: float) -> void:
	var speed := vel.length()
	var vdir := vel / speed if speed > 0.2 else Vector2.ZERO
	var r := int(ceil(radius / TRAMPLE_RES)) + 1
	var cx := floori(p.x / TRAMPLE_RES)
	var cy := floori(p.y / TRAMPLE_RES)
	for j in range(-r, r + 1):
		for i in range(-r, r + 1):
			var tx := cx + i
			var ty := cy + j
			var centre := (Vector2(tx, ty) + Vector2(0.5, 0.5)) * TRAMPLE_RES
			var off := centre - p
			var d := off.length()
			if d > radius:
				continue
			var s := 1.0 - pow(d / radius, 3.0)
			var radial := off / d if d > 0.01 else vdir
			var dir := (radial * 0.75 + vdir * 0.65)
			if dir.length() < 0.05:
				dir = radial if radial != Vector2.ZERO else Vector2(1, 0)
			dir = dir.normalized()
			var q := Vector2i(posmod(tx, TRAMPLE_SIZE), posmod(ty, TRAMPLE_SIZE))
			var old := trample_img.get_pixelv(q)
			var age := clock - old.r
			var old_s := old.a * (1.0 - smoothstep(0.25, 4.0, age))
			if s >= old_s * 0.9 or age > 0.25:
				var keep_s := maxf(s, old_s)
				trample_img.set_pixelv(q, Color(clock, dir.x, dir.y, keep_s))
				trample_dirty = true


const BAKE_SHADER := """shader_type canvas_item;
render_mode blend_disabled;
// One texel per 0.5 m: R = how much grass grows here, GB = ground normal xz, A = patchiness.
uniform sampler2D height_map : filter_nearest, repeat_disable;
uniform sampler2D control_map : filter_nearest, repeat_disable;
uniform sampler2D mask_map : filter_linear, repeat_disable;
uniform vec2 map_origin;
uniform float map_spacing = 1.0;
uniform vec2 ground_origin;
uniform vec2 ground_size;
uniform int grass_id = 0;
uniform int auto_base_id = 1;
uniform int auto_overlay_id = 0;
uniform float auto_slope = 2.6;
uniform float auto_height_reduction = 0.35;
uniform float min_normal_y = 0.86;
uniform float water_level = 9.1;
uniform float max_height = 75.0;

float hash12(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash12(i), hash12(i + vec2(1.0, 0.0)), u.x),
		mix(hash12(i + vec2(0.0, 1.0)), hash12(i + vec2(1.0, 1.0)), u.x), u.y);
}

float height_at(ivec2 p) {
	return texelFetch(height_map, clamp(p, ivec2(0), textureSize(height_map, 0) - 1), 0).r;
}

// How much of the terrain's grass texture shows at a control texel: painted base/overlay and
// blend, or the autoshader's slope rule (the same formula as the Terrain3D shader).
float grass_weight(ivec2 p, float ny, float h) {
	uint c = floatBitsToUint(texelFetch(control_map, clamp(p, ivec2(0), textureSize(control_map, 0) - 1), 0).r);
	int base = int((c >> 27u) & 0x1Fu);
	int over = int((c >> 22u) & 0x1Fu);
	float blend = float((c >> 14u) & 0xFFu) / 255.0;
	if ((c & 1u) != 0u) {
		base = auto_base_id;
		over = auto_overlay_id;
		blend = clamp(auto_slope * 2.0 * (ny - 1.0) + 1.0 - auto_height_reduction * 0.01 * h, 0.0, 1.0);
	}
	float w = 0.0;
	if (base == grass_id) w += 1.0 - blend;
	if (over == grass_id) w += blend;
	return w;
}

void fragment() {
	vec2 world = ground_origin + UV * ground_size;
	vec2 g = (world - map_origin) / map_spacing;
	ivec2 p0 = ivec2(floor(g));
	vec2 f = g - vec2(p0);
	float h00 = height_at(p0);
	float h10 = height_at(p0 + ivec2(1, 0));
	float h01 = height_at(p0 + ivec2(0, 1));
	float h11 = height_at(p0 + ivec2(1, 1));
	float h = mix(mix(h00, h10, f.x), mix(h01, h11, f.x), f.y);
	vec3 gn = normalize(vec3(-((h10 - h00) + (h11 - h01)) * 0.5, map_spacing, -((h01 - h00) + (h11 - h10)) * 0.5));
	float w = mix(mix(grass_weight(p0, gn.y, h), grass_weight(p0 + ivec2(1, 0), gn.y, h), f.x),
		mix(grass_weight(p0 + ivec2(0, 1), gn.y, h), grass_weight(p0 + ivec2(1, 1), gn.y, h), f.x), f.y);
	float edge_noise = vnoise(world * 0.45) * 0.6 + vnoise(world * 1.3) * 0.4;
	float grow = smoothstep(0.12, 0.5, w + (edge_noise - 0.5) * 0.45);
	grow *= texture(mask_map, UV).r;
	grow *= smoothstep(min_normal_y - 0.04, min_normal_y + 0.03, gn.y);
	grow *= smoothstep(water_level + 0.15, water_level + 0.45, h);
	grow *= 1.0 - smoothstep(max_height - 8.0, max_height, h);
	float patch = vnoise(world * 0.11 + 17.0) * 0.65 + vnoise(world * 0.37) * 0.35;
	COLOR = vec4(grow, gn.x * 0.5 + 0.5, gn.z * 0.5 + 0.5, patch);
}
"""
