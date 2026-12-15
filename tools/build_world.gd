extends SceneTree
## Generates the river valley: Terrain3D heights + texture painting, forest and boulders,
## water, the water wheel, sky and lighting. Saves res://main.tscn and the terrain data.
##
## Run: godot --headless --path . --script res://tools/build_world.gd
## Re-run it after changing the numbers below; it overwrites the generated files.

const SIZE := 1024              # terrain is SIZE x SIZE metres, one height sample per metre
const HALF := SIZE / 2
const FLOOR := 10.0             # valley floor height
const WATER := FLOOR - 0.9      # river surface
const RIVER_HALF := 7.0         # half the river's width at the surface
const SEED := 4242
# Terrain3D mesh asset id: [name, scene in assets/models/rocks/]. Banks get the river rocks and slabs,
# the valley the boulders (see add_vegetation).
const ROCK_SCENES := {
	1: ["Boulder", "boulder_jagged"],
	2: ["Boulder block", "boulder_block"],
	3: ["Boulder round", "boulder_round"],
	4: ["River rock", "river_rock"],
	5: ["Rock slab", "rock_slab"],
}

const DATA_DIR := "res://world/terrain_data"

# Texture slots
const T_GRASS := 0
const T_CLIFF := 1
const T_PEBBLES := 2
const T_FOREST := 3
const T_PATH := 4
const T_SNOW := 5               # snow dusting high on the mountains
const T_CRAG := 6               # bare, frost-shattered rock above the tree line

const ROAD_O := 22.0            # east-bank road, metres east of the river's centre line
const PATH_HALF := 2.0

# Village: [model, z along the valley, o = metres east of the river centre (negative = west bank),
#           yaw in degrees on top of the river's direction, pad half-size (x, z), pad height or NAN]
# Door/porch side of every building is its local +Z.
const VILLAGE := [
	["mill", 0.0, 10.3, 0.0, Vector2(5.5, 8.0), FLOOR + 1.1],
	["inn", -34.0, 37.0, -90.0, Vector2(11.0, 10.0), NAN],
	["house_porch", 22.0, 33.0, -90.0, Vector2(5.5, 8.0), NAN],
	["house_small", -4.0, 44.0, -90.0, Vector2(4.5, 5.5), NAN],
	["house_porch", -64.0, 31.0, -90.0, Vector2(5.5, 8.0), NAN],
	["storehouse", 22.0, 50.0, -90.0, Vector2(3.5, 4.0), NAN],
	["barn", 52.0, 48.0, -90.0, Vector2(6.0, 9.0), NAN],
	["house_small", 62.0, -31.0, 90.0, Vector2(4.5, 5.5), NAN],
	["house_porch", 24.0, -35.0, 90.0, Vector2(5.5, 8.0), NAN],
]
const NAMES := {"mill": "the mill", "inn": "the inn", "house_porch": "a porch house",
	"house_small": "a cottage", "storehouse": "the storehouse", "barn": "the barn"}
const BRIDGE_Z := 40.0

# Siege camp, about 300 m up the valley from the village, the trebuchet aimed roughly at it.
const CAMP := Vector2(38.0, 300.0)
const TARGET := Vector2(25.0, -5.0)
const AIM_ERROR_DEG := 4.0      # the crew set it up a little off; the player aims it
const CAMP_PAD := Vector2(17.0, 30.0)
const MILL_WALL := 3.8          # mill centre to the outer face of its stone base
const WHEEL_GAP := 1.05         # wall face to the wheel's centre plane

var hills := FastNoiseLite.new()
var ridges := FastNoiseLite.new()
var detail := FastNoiseLite.new()
var forest := FastNoiseLite.new()
var warp := FastNoiseLite.new()      # domain warp for the mountain ridges
var meso := FastNoiseLite.new()      # rolls and dips of the valley floor (3-30 m)
var bumps := FastNoiseLite.new()     # hummocks (~8 m)
var banks := FastNoiseLite.new()     # small earth banks (scarps along its zero line)
var snowline := FastNoiseLite.new()
var paths_ready := false             # the road network is planned; smooth the ground along it
var rng := RandomNumberGenerator.new()
var heights := PackedFloat32Array()
var pads: Array = []            # [Vector2 centre, yaw radians, Vector2 half size, height]
var path_segments: Array = []   # [Vector2 a, Vector2 b]
var camp_yaw := 0.0
var camp_height := 0.0


func river_slope(z: float) -> float:
	return 18.0 / 90.0 * cos(z / 90.0) + 8.0 / 37.0 * cos(z / 37.0 + 1.3)


func river_yaw(z: float) -> float:
	# Rotation about Y that turns local +Z to point along the river.
	return atan2(river_slope(z), 1.0)


func village_point(z: float, o: float) -> Vector2:
	# o metres across the river (east = +) from its centre line at z, measured square to the flow.
	var yaw := river_yaw(z)
	return Vector2(river_x(z), z) + Vector2(cos(yaw), -sin(yaw)) * o


func camp_local(p: Vector3) -> Vector3:
	# A point in the trebuchet's frame (forward -Z) to world space, on the ground.
	var w := Vector3(CAMP.x, 0.0, CAMP.y) + Basis(Vector3.UP, camp_yaw) * Vector3(p.x, 0.0, p.z)
	w.y = height_world(w.x, w.z) + p.y
	return w


func in_siege_field(x: float, z: float) -> bool:
	# The camp and a clear line of sight from it to the village.
	var p := Vector2(x, z)
	if p.distance_to(CAMP) < 80.0:
		return true
	var ab := TARGET - CAMP
	var t := clampf((p - CAMP).dot(ab) / ab.length_squared(), 0.0, 1.0)
	return p.distance_to(CAMP + ab * t) < 45.0


func river_x(z: float) -> float:
	return 18.0 * sin(z / 90.0) + 8.0 * sin(z / 37.0 + 1.3)


func _initialize() -> void:
	rng.seed = SEED
	hills.seed = SEED
	hills.frequency = 0.0035
	hills.fractal_octaves = 5
	ridges.seed = SEED + 1
	ridges.fractal_type = FastNoiseLite.FRACTAL_RIDGED
	detail.seed = SEED + 2
	detail.frequency = 0.05
	forest.seed = SEED + 3
	forest.frequency = 0.012
	ridges.frequency = 0.0036
	ridges.fractal_octaves = 6
	ridges.fractal_lacunarity = 2.1
	warp.seed = SEED + 4
	warp.frequency = 0.004
	warp.fractal_octaves = 3
	meso.seed = SEED + 5
	meso.frequency = 1.0 / 30.0
	meso.fractal_octaves = 3
	bumps.seed = SEED + 6
	bumps.frequency = 0.12
	bumps.fractal_type = FastNoiseLite.FRACTAL_NONE
	banks.seed = SEED + 7
	banks.frequency = 0.011
	banks.fractal_octaves = 2
	snowline.seed = SEED + 8
	snowline.frequency = 0.02
	snowline.fractal_octaves = 3

	var t0 := Time.get_ticks_msec()
	var aim := TARGET - CAMP
	camp_yaw = atan2(-aim.x, -aim.y) + deg_to_rad(AIM_ERROR_DEG)
	camp_height = base_height(CAMP.x, CAMP.y) + 0.1
	plan_village()
	paths_ready = true
	build_heights()
	print("heights: %d ms" % (Time.get_ticks_msec() - t0))

	build.call_deferred(t0)


func build(t0: int) -> void:
	# Start from empty terrain data: loading the old regions before importing can crash Terrain3D.
	var dir := DirAccess.open(DATA_DIR)
	if dir:
		for f in dir.get_files():
			dir.remove(f)
	var main := Node3D.new()
	main.name = "Main"
	root.add_child(main)

	var terrain := make_terrain(main)
	# Terrain3D sets up its data once it has been in the tree for a frame.
	await process_frame
	await process_frame
	import_terrain(terrain)
	add_vegetation(terrain)
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(DATA_DIR))
	terrain.data.save_directory(DATA_DIR)
	print("terrain saved to ", DATA_DIR)

	add_water(main)
	add_village(main)
	add_environment(main)
	add_camp(main)
	add_camera(main)
	var game := Node.new()
	game.name = "SiegeGame"
	game.set_script(load("res://world/siege_game.gd"))
	main.add_child(game)
	game.owner = main

	var scene := PackedScene.new()
	var err := scene.pack(main)
	if err == OK:
		err = ResourceSaver.save(scene, "res://main.tscn")
	print("main.tscn: ", error_string(err))
	ProjectSettings.set_setting("application/run/main_scene", "res://main.tscn")
	ProjectSettings.save()
	print("total: %d ms" % (Time.get_ticks_msec() - t0))
	quit()


# ---------------------------------------------------------------- heights

func height_at(x: float, z: float) -> float:
	var h := base_height(x, z)
	if absf(z) < 140.0:
		for p in pads:
			var rel: Vector2 = Vector2(x, z) - p[0]
			var lx := rel.x * cos(p[1]) - rel.y * sin(p[1])
			var lz := rel.x * sin(p[1]) + rel.y * cos(p[1])
			var outside := Vector2(maxf(absf(lx) - p[2].x, 0.0), maxf(absf(lz) - p[2].y, 0.0)).length()
			if outside < 7.0:
				h = lerpf(p[3], h, smoothstep(0.0, 7.0, outside))
	# Level ground for the siege camp.
	var rel := Vector2(x, z) - CAMP
	if rel.length() < 70.0:
		var lx := rel.x * cos(-camp_yaw) - rel.y * sin(-camp_yaw)
		var lz := rel.x * sin(-camp_yaw) + rel.y * cos(-camp_yaw)
		var outside := Vector2(maxf(absf(lx) - CAMP_PAD.x, 0.0), maxf(absf(lz - 12.0) - CAMP_PAD.y, 0.0)).length()
		if outside < 12.0:
			h = lerpf(camp_height, h, smoothstep(0.0, 12.0, outside))
	return carve_river(x, z, h)


func base_height(x: float, z: float) -> float:
	var d := absf(x - river_x(z))
	var n := hills.get_noise_2d(x, z)
	# Valley floor: low by the river, rising gently away from it, with the small relief of real
	# ground on top (rolls, hummocks, banks), smoothed along the river and the roads.
	var h := FLOOR + 1.0 * n + maxf(0.0, d - RIVER_HALF - 3.0) * 0.035
	var m := lerpf(0.3, 1.0, smoothstep(RIVER_HALF + 3.0, RIVER_HALF + 14.0, d))
	if paths_ready and absf(z) < 110.0 and d < 75.0:
		var pd := path_distance(Vector2(x, z))
		m *= lerpf(0.12, 1.0, smoothstep(PATH_HALF, PATH_HALF + 7.0, pd))
		h -= 0.12 * (1.0 - smoothstep(PATH_HALF - 0.5, PATH_HALF + 1.0, pd))   # worn into the ground
	h += m * ground_relief(x, z)
	# Mountain walls on both sides of the valley: domain-warped ridged noise, squared so the
	# crests are sharp and the gullies between them broad.
	var wx := x + 85.0 * warp.get_noise_2d(x, z)
	var wz := z + 85.0 * warp.get_noise_2d(x + 517.0, z - 331.0)
	var r := clampf(ridges.get_noise_2d(wx, wz) * 0.5 + 0.5, 0.0, 1.0)
	var wall := smoothstep(50.0, 270.0, d)
	h += wall * (70.0 + 45.0 * n + 140.0 * r * r * (0.4 + 0.6 * wall))
	# One big jagged peak to the north-west: a pointed cone broken up by the same ridges.
	var dx := x + 320.0
	var dz := z + 300.0
	var cone := pow(maxf(0.0, 1.0 - sqrt(dx * dx + dz * dz) / 360.0), 2.0)
	h += 290.0 * cone * (0.55 + 0.75 * r) * smoothstep(40.0, 220.0, d)
	return h


func ground_relief(x: float, z: float) -> float:
	# About +-0.3 to 1.2 m of walkable unevenness at 3-30 m scales, plus sub-metre roughness.
	var g := 1.3 * meso.get_noise_2d(x, z)                                  # rolls and dips
	var b := bumps.get_noise_2d(x, z)
	g += 0.45 * smoothstep(0.15, 0.75, b) - 0.25 * smoothstep(0.35, 0.85, -b)  # hummocks, hollows
	g += 0.55 * smoothstep(-0.05, 0.05, banks.get_noise_2d(x, z))            # small earth banks
	g += 0.07 * detail.get_noise_2d(x * 6.0, z * 6.0)                       # roughness
	return g


func carve_river(x: float, z: float, h: float) -> float:
	var d := absf(x - river_x(z))
	var n := hills.get_noise_2d(x, z)
	# River channel: a rounded bed that blends into the banks.
	var bank := RIVER_HALF + 4.5
	if d < bank:
		var bed := FLOOR - 2.6 + 0.35 * n
		var t := smoothstep(0.42, 1.0, d / bank)
		h = lerpf(bed, h, t)
	return h


func plan_village() -> void:
	for b in VILLAGE:
		var c := village_point(b[1], b[2])
		var yaw := river_yaw(b[1]) + deg_to_rad(b[3])
		var ph: float = b[5]
		if is_nan(ph):
			ph = base_height(c.x, c.y) + 0.15
		pads.append([c, yaw, b[4], ph])
		# A spur from the door (local +Z) to the road on its bank.
		var half_l: float = b[4].y
		var door := c + Vector2(sin(yaw), cos(yaw)) * (half_l + 1.5)
		var road_o := ROAD_O if b[2] > 0.0 else -ROAD_O
		path_segments.append([door, village_point(b[1], road_o)])
	# Roads along both banks, and onto the bridge.
	for side in [1.0, -1.0]:
		var z := -95.0
		while z < 85.0:
			path_segments.append([village_point(z, ROAD_O * side), village_point(z + 10.0, ROAD_O * side)])
			z += 10.0
		path_segments.append([village_point(BRIDGE_Z, 12.5 * side), village_point(BRIDGE_Z, ROAD_O * side)])


func path_distance(p: Vector2) -> float:
	var best := INF
	for seg in path_segments:
		var a: Vector2 = seg[0]
		var ab: Vector2 = seg[1] - a
		var t := clampf((p - a).dot(ab) / ab.length_squared(), 0.0, 1.0)
		best = minf(best, p.distance_to(a + ab * t))
	return best


func in_village(x: float, z: float) -> bool:
	var o := x - river_x(z)
	return z > -100.0 and z < 90.0 and o > -50.0 and o < 72.0


func build_heights() -> void:
	heights.resize(SIZE * SIZE)
	for j in SIZE:
		var z := float(j - HALF)
		for i in SIZE:
			heights[j * SIZE + i] = height_at(float(i - HALF), z)
	erode()


func erode() -> void:
	# Cheap stream-power erosion on the mountains, on a half-resolution copy: water runs down the
	# steepest way, collects, and cuts in by (catchment^0.5 * slope), carving dendritic gullies
	# and leaving sharp ribs between them. The valley floor (and everything on it) is masked out.
	const N := SIZE / 2
	const NN := N * N
	var g := PackedFloat32Array()
	g.resize(NN)
	var mask := PackedFloat32Array()
	mask.resize(NN)
	for j in N:
		var z := float(j * 2 - HALF) + 0.5
		var rx := river_x(z)
		for i in N:
			var a := (j * 2) * SIZE + i * 2
			g[j * N + i] = 0.25 * (heights[a] + heights[a + 1] + heights[a + SIZE] + heights[a + SIZE + 1])
			mask[j * N + i] = smoothstep(100.0, 170.0, absf(float(i * 2 - HALF) + 0.5 - rx))
	var orig := g.duplicate()
	var keys := PackedFloat64Array()
	keys.resize(NN)
	var acc := PackedFloat32Array()
	var slope := PackedFloat32Array()
	slope.resize(NN)
	var offs := PackedInt32Array([-1, 1, -N, N, -N - 1, -N + 1, N - 1, N + 1])
	var dist := PackedFloat32Array([2.0, 2.0, 2.0, 2.0, 2.83, 2.83, 2.83, 2.83])   # metres
	for it in 5:
		for k in NN:
			keys[k] = roundf(g[k] * 1000.0) * NN + k
		keys.sort()
		acc.resize(0)
		acc.resize(NN)
		acc.fill(1.0)
		slope.fill(0.0)
		for idx in range(NN - 1, -1, -1):
			var k := int(fmod(keys[idx], NN))
			var i := k % N
			var j := k / N
			if i == 0 or j == 0 or i == N - 1 or j == N - 1:
				continue
			var hk := g[k]
			var best := 0.0
			var nb := -1
			for o in 8:
				var s := (hk - g[k + offs[o]]) / dist[o]
				if s > best:
					best = s
					nb = k + offs[o]
			if nb >= 0:
				acc[nb] += acc[k]
				slope[k] = best
		for k in NN:
			if mask[k] > 0.0 and slope[k] > 0.0:
				g[k] -= minf(0.04 * sqrt(acc[k]) * slope[k], 2.5) * mask[k]
	# Soften the carved difference a little, then add it back at full resolution.
	var delta := PackedFloat32Array()
	delta.resize(NN)
	for j in range(1, N - 1):
		for i in range(1, N - 1):
			var k := j * N + i
			var s := 0.0
			for o in 8:
				s += g[k + offs[o]] - orig[k + offs[o]]
			delta[k] = 0.5 * (g[k] - orig[k]) + 0.5 * s / 8.0
	for j in SIZE:
		var fz := clampf((float(j) - 0.5) * 0.5, 0.0, N - 1.001)
		var j0 := int(fz)
		var tz := fz - j0
		for i in SIZE:
			var fx := clampf((float(i) - 0.5) * 0.5, 0.0, N - 1.001)
			var i0 := int(fx)
			var tx := fx - i0
			var k := j0 * N + i0
			var a := lerpf(delta[k], delta[k + 1], tx)
			var b := lerpf(delta[k + N], delta[k + N + 1], tx)
			heights[j * SIZE + i] += lerpf(a, b, tz)


func h_px(i: int, j: int) -> float:
	return heights[clampi(j, 0, SIZE - 1) * SIZE + clampi(i, 0, SIZE - 1)]


func normal_y(i: int, j: int) -> float:
	var dx := h_px(i + 1, j) - h_px(i - 1, j)
	var dz := h_px(i, j + 1) - h_px(i, j - 1)
	return 2.0 / sqrt(dx * dx + dz * dz + 4.0)


func height_world(x: float, z: float) -> float:
	# Bilinear sample of the generated heights (x, z in world metres).
	var fx := x + HALF
	var fz := z + HALF
	var i := floori(fx)
	var j := floori(fz)
	var tx := fx - i
	var tz := fz - j
	var a := lerpf(h_px(i, j), h_px(i + 1, j), tx)
	var b := lerpf(h_px(i, j + 1), h_px(i + 1, j + 1), tx)
	return lerpf(a, b, tz)


# ---------------------------------------------------------------- terrain

func control(base: int, overlay: int, blend: float, auto := false) -> float:
	var bits := ((base & 0x1F) << 27) | ((overlay & 0x1F) << 22) | ((int(clampf(blend, 0.0, 1.0) * 255.0) & 0xFF) << 14)
	if auto:
		bits |= 1
	return Terrain3DUtil.as_float(bits)


func mountain_control(alt: float, ny: float, sl: float) -> float:
	# Above the forest: grass thins out to bare crag, cliffs stay dark rock, and snow dusts the
	# upper slopes (thicker on ledges and gentler ground, streaks on the steep faces).
	var bare := smoothstep(95.0, 150.0, alt + 30.0 * sl)
	var snow := smoothstep(150.0, 230.0, alt + 45.0 * sl)
	if bare < 0.04:
		return control(T_GRASS, T_CRAG, 0.0, true)
	if ny < 0.78:
		# Cliff face (side-projected): dark rock, with snow caught in its cracks up high.
		if snow < 0.03:
			return control(T_CRAG, T_CLIFF, bare)
		return control(T_CLIFF, T_SNOW, snow * smoothstep(0.15, 0.6, ny))
	if snow > 0.03:
		return control(T_CRAG, T_SNOW, minf(1.0, snow * 1.3) * smoothstep(0.78, 0.9, ny + 0.05))
	if bare < 0.98:
		return control(T_GRASS, T_CRAG, bare)
	return control(T_CRAG, T_CLIFF, 0.25)


const TEXTURE_DISPLACEMENT := {   # metres of physical relief (full height range) per texture set
	"leafy_grass": 0.08, "dark_rock_02": 0.6, "river_small_rocks": 0.1, "forrest_ground_01": 0.1,
	"stony_dirt_path": 0.12, "snow_field_aerial": 0.3, "rock_face_03": 0.45,
}


func texture_asset(asset_name: String, file: String, uv: float, tint := Color.WHITE) -> Terrain3DTextureAsset:
	var ta := Terrain3DTextureAsset.new()
	ta.name = asset_name
	ta.albedo_texture = load("res://assets/textures/terrain/%s_albedo_height.png" % file)
	ta.normal_texture = load("res://assets/textures/terrain/%s_normal_rough.png" % file)
	ta.uv_scale = uv
	ta.albedo_color = tint
	ta.detiling_rotation = 0.5
	ta.detiling_shift = 0.5
	# Terrain3D's displacement is 0.04 tile-lengths per unit of scale, centred on mid-height so
	# the ground's average level (and everything standing on it) doesn't move.
	ta.displacement_scale = TEXTURE_DISPLACEMENT.get(file, 0.0) * uv / 0.04
	return ta


func make_terrain(main: Node3D) -> Terrain3D:
	var terrain := Terrain3D.new()
	terrain.name = "Terrain3D"
	main.add_child(terrain)
	terrain.owner = main
	terrain.region_size = Terrain3D.SIZE_256

	var assets := Terrain3DAssets.new()
	assets.set_texture_asset(T_GRASS, texture_asset("Grass", "leafy_grass", 0.22, Color(0.72, 0.92, 0.55)))
	assets.set_texture_asset(T_CLIFF, texture_asset("Cliff", "dark_rock_02", 0.06, Color(0.95, 0.95, 0.98)))
	assets.set_texture_asset(T_PEBBLES, texture_asset("Riverbed", "river_small_rocks", 0.35))
	assets.set_texture_asset(T_FOREST, texture_asset("Forest floor", "forrest_ground_01", 0.22))
	assets.set_texture_asset(T_PATH, texture_asset("Dirt path", "stony_dirt_path", 0.28))
	assets.set_texture_asset(T_SNOW, texture_asset("Snow", "snow_field_aerial", 0.05))
	assets.set_texture_asset(T_CRAG, texture_asset("Crag", "rock_face_03", 0.08, Color(0.74, 0.77, 0.84)))
	var spruce := Terrain3DMeshAsset.new()
	spruce.name = "Spruce"
	# Realistic spruce with LODs + impostor (tools/build_spruce.py, tools/make_spruce_scene.gd).
	spruce.scene_file = load("res://assets/models/spruce_real.tscn")
	spruce.lod0_range = 30.0
	spruce.lod1_range = 110.0
	spruce.lod2_range = 320.0
	spruce.lod3_range = 1200.0
	spruce.last_shadow_lod = 2
	assets.set_mesh_asset(0, spruce)
	# Photoscanned rocks with LODs (tools/fetch_rocks.py, build_rocks.py, make_rock_scenes.gd).
	for id in ROCK_SCENES:
		var rock := Terrain3DMeshAsset.new()
		rock.name = ROCK_SCENES[id][0]
		rock.scene_file = load("res://assets/models/rocks/%s.tscn" % ROCK_SCENES[id][1])
		rock.lod0_range = 35.0
		rock.lod1_range = 110.0
		rock.lod2_range = 600.0
		rock.last_lod = 2
		rock.last_shadow_lod = 1
		rock.fade_margin = 30.0
		assets.set_mesh_asset(id, rock)
	ResourceSaver.save(assets, "res://world/terrain_assets.tres")
	terrain.assets = load("res://world/terrain_assets.tres")
	terrain.data_directory = DATA_DIR

	var mat := terrain.material
	mat.world_background = Terrain3DMaterial.NOISE
	mat.auto_shader_enabled = true
	# Autoshader: the overlay covers flat ground, the base shows on slopes.
	mat.set_shader_param("auto_base_texture", T_CRAG)   # earthy rock on the valley's slopes
	mat.set_shader_param("auto_overlay_texture", T_GRASS)
	mat.set_shader_param("auto_slope", 2.6)
	mat.set_shader_param("auto_height_reduction", 0.35)
	mat.set_shader_param("blend_sharpness", 0.9)
	# Displacement: near the camera the mesh is tessellated and lifted by each texture's height
	# map (albedo alpha), so stones, tussocks and rock ledges have real sub-metre shape.
	# The shader override (world/terrain_relief.gdshader) is dumped with this code included.
	terrain.tessellation_level = 2
	terrain.displacement_scale = 1.0
	terrain.displacement_sharpness = 0.5
	return terrain


func import_terrain(terrain: Terrain3D) -> void:
	var height_img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RF)
	var control_img := Image.create_empty(SIZE, SIZE, false, Image.FORMAT_RF)
	for j in SIZE:
		var z := float(j - HALF)
		var rx := river_x(z)
		for i in SIZE:
			var h := heights[j * SIZE + i]
			height_img.set_pixel(i, j, Color(h, 0, 0, 1))
			var d := absf(float(i - HALF) - rx)
			var ny := normal_y(i, j)
			var c: float
			var pd := INF
			if absf(z) < 110.0 and absf(float(i - HALF) - rx) < 75.0:
				pd = path_distance(Vector2(float(i - HALF), z)) + 0.6 * detail.get_noise_2d(i * 3, j * 3)
			if pd < PATH_HALF + 1.2 and d > RIVER_HALF + 1.0:
				c = control(T_PATH, T_GRASS, smoothstep(PATH_HALF - 0.6, PATH_HALF + 1.2, pd))
			elif d < RIVER_HALF + 3.0:
				# Riverbed pebbles fading into forest earth at the waterline.
				var b := smoothstep(RIVER_HALF - 1.5, RIVER_HALF + 3.0, d + 1.2 * detail.get_noise_2d(i, j))
				c = control(T_PEBBLES, T_FOREST, b)
			elif ny > 0.93 and h < FLOOR + 60.0 and forest.get_noise_2d(i, j) > 0.05:
				# Patches of forest floor under the trees, grass between them.
				var f := smoothstep(0.05, 0.35, forest.get_noise_2d(i, j))
				c = control(T_GRASS, T_FOREST, f)
			elif h > FLOOR + 85.0:
				c = mountain_control(h - FLOOR, ny, snowline.get_noise_2d(i, j))
			else:
				c = control(T_GRASS, T_CRAG, 0.0, true)  # autoshader: grass, rock on slopes
			control_img.set_pixel(i, j, Color(c, 0, 0, 1))
	terrain.data.import_images([height_img, control_img, null], Vector3(-HALF, 0, -HALF), 0.0, 1.0)


# ---------------------------------------------------------------- vegetation

func add_vegetation(terrain: Terrain3D) -> void:
	var trees: Array[Transform3D] = []
	var step := 5.0
	var z := -HALF + 4.0
	while z < HALF - 4.0:
		var x := -HALF + 4.0
		while x < HALF - 4.0:
			var px := x + rng.randf_range(-2.0, 2.0)
			var pz := z + rng.randf_range(-2.0, 2.0)
			x += step
			var d := absf(px - river_x(pz))
			if d < 13.0 or in_village(px, pz) or in_siege_field(px, pz):
				continue
			var h := height_world(px, pz)
			if h > FLOOR + 135.0:
				continue  # tree line: bare rock up high
			var ny := normal_y(int(px) + HALF, int(pz) + HALF)
			if ny < 0.8:
				continue  # too steep
			var f := forest.get_noise_2d(px, pz)
			# Meadows on the valley floor, dense forest on the slopes.
			var need := 0.25 if d < 60.0 else -0.15
			if f < need or rng.randf() > 0.75:
				continue
			var s := rng.randf_range(0.65, 1.35)
			var basis := Basis(Vector3.UP, rng.randf() * TAU).scaled(Vector3(s, s * rng.randf_range(0.9, 1.15), s))
			trees.append(Transform3D(basis, Vector3(px, h - 0.3, pz)))
		z += step
	terrain.instancer.add_transforms(0, trees)

	var rocks := {}
	for id in ROCK_SCENES:
		var list: Array[Transform3D] = []
		rocks[id] = list
	var shape_rng := RandomNumberGenerator.new()   # own stream: the main rng sequence stays as it was
	shape_rng.seed = SEED + 77
	var n_rocks := 0
	for k in 1400:
		var pz := rng.randf_range(-HALF + 5.0, HALF - 5.0)
		var px: float
		if k < 500:
			# Along the banks and in the shallows.
			px = river_x(pz) + rng.randf_range(5.0, 13.0) * (1.0 if rng.randf() < 0.5 else -1.0)
		else:
			px = rng.randf_range(-HALF + 5.0, HALF - 5.0)
		if in_village(px, pz) and (k >= 500 or absf(pz) < 15.0 or absf(pz - BRIDGE_Z) < 6.0):
			continue
		if in_siege_field(px, pz) and Vector2(px, pz).distance_to(CAMP) < 90.0:
			continue
		var s := rng.randf_range(0.4, 1.8) if k < 500 else rng.randf_range(0.6, 3.0)
		var basis := Basis.from_euler(Vector3(rng.randf_range(-0.2, 0.2), rng.randf() * TAU, rng.randf_range(-0.2, 0.2)))
		# Shape: river rocks and slabs on the banks, boulders out in the valley.
		var u := shape_rng.randf()
		var id: int
		if k < 500:
			id = 4 if u < 0.55 else (5 if u < 0.85 else 3)
		else:
			id = 1 if u < 0.4 else (2 if u < 0.7 else 3)
		var sv := Vector3(shape_rng.randf_range(0.85, 1.15), shape_rng.randf_range(0.8, 1.1), shape_rng.randf_range(0.85, 1.15)) * s
		basis = basis * Basis.from_scale(sv)
		# Each scene already has the bottom 18% of the rock below its origin; sink it further on a
		# slope so the downhill side never shows a gap (the rocks are ~3 m across at scale 1).
		var grad := Vector2(height_world(px + 1.0, pz) - height_world(px - 1.0, pz),
			height_world(px, pz + 1.0) - height_world(px, pz - 1.0)).length() * 0.5
		var sink := 0.08 * s + minf(grad * 1.4 * s, 1.2 * s)
		rocks[id].append(Transform3D(basis, Vector3(px, height_world(px, pz) - sink, pz)))
		n_rocks += 1
	for id in rocks:
		terrain.instancer.add_transforms(id, rocks[id])
	print("trees: %d, rocks: %d" % [trees.size(), n_rocks])


# ---------------------------------------------------------------- water, wheel, sky

func noise_normal(seed_value: int, freq: float) -> NoiseTexture2D:
	var n := FastNoiseLite.new()
	n.seed = seed_value
	n.frequency = freq
	n.fractal_octaves = 3
	var tex := NoiseTexture2D.new()
	tex.width = 512
	tex.height = 512
	tex.seamless = true
	tex.as_normal_map = true
	tex.bump_strength = 4.0
	tex.noise = n
	return tex


func add_water(main: Node3D) -> void:
	var mat := ShaderMaterial.new()
	mat.shader = load("res://world/water.gdshader")
	# Tileable ripple normal + foam/streak noise, baked by tools/bake_water_textures.py.
	mat.set_shader_parameter("normal_tex", load("res://assets/textures/water/water_normal.png"))
	mat.set_shader_parameter("noise_tex", load("res://assets/textures/water/water_noise.png"))
	# The plane only carries the material: world/river.gd swaps it at runtime for a ribbon
	# that follows the channel, dense near the camera for the vertex waves.
	var plane := PlaneMesh.new()
	plane.size = Vector2(120, SIZE)
	plane.material = mat
	var water := MeshInstance3D.new()
	water.name = "River"
	water.set_script(load("res://world/river.gd"))
	water.mesh = plane
	water.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	water.position = Vector3(0, WATER, 0)
	main.add_child(water)
	water.owner = main


func place(main: Node3D, parent: Node3D, path: String, pos: Vector3, yaw: float, node_name: String) -> Node3D:
	var node := (load(path) as PackedScene).instantiate() as Node3D
	node.name = node_name
	node.position = pos
	node.rotation.y = yaw
	parent.add_child(node, true)
	node.owner = main
	return node


func add_village(main: Node3D) -> void:
	var village := Node3D.new()
	village.name = "Village"
	village.set_script(load("res://world/village_collision.gd"))
	main.add_child(village)
	village.owner = main
	for k in VILLAGE.size():
		var b: Array = VILLAGE[k]
		var p: Array = pads[k]
		var c: Vector2 = p[0]
		var node := Node3D.new()
		node.name = "%s_%d" % [b[0], k]
		node.set_script(load("res://world/destructible.gd"))
		node.set("display_name", NAMES.get(b[0], b[0]))
		node.position = Vector3(c.x, p[3], c.y)
		node.rotation.y = p[1]
		village.add_child(node, true)
		node.owner = main
		place(main, node, "res://assets/models/buildings/%s.glb" % b[0], Vector3.ZERO, 0.0, "Intact")
		place(main, node, "res://assets/models/buildings/fractured/%s.glb" % b[0], Vector3.ZERO, 0.0, "Chunks")
		if b[0] == "mill":
			add_wheel(main, node)
	# Bridge across the river; its span runs along local X.
	var bc := Vector2(river_x(BRIDGE_Z), BRIDGE_Z)
	place(main, village, "res://assets/models/buildings/bridge.glb", Vector3(bc.x, FLOOR + 0.15, bc.y), river_yaw(BRIDGE_Z), "Bridge")
	# Wattle fences along stretches of the east road.
	for run in [[6.0, 18.0], [-20.0, -8.0], [28.0, 37.0], [-58.0, -47.0]]:
		var z: float = run[0]
		while z < run[1]:
			var a := village_point(z, ROAD_O + 3.2)
			place(main, village, "res://assets/models/buildings/fence.glb", Vector3(a.x, height_world(a.x, a.y) - 0.05, a.y), river_yaw(z) + PI / 2, "Fence")
			z += 3.0


func add_wheel(main: Node3D, mill: Node3D) -> void:
	var wheel := (load("res://assets/models/water_wheel.glb") as PackedScene).instantiate() as Node3D
	wheel.name = "WaterWheel"
	wheel.set_script(load("res://world/water_wheel.gd"))
	# On the mill's river-side wall (its local -X), axle level with the bearing block,
	# wheel plane parallel to the current, bottom paddles ~0.6 m under the surface.
	wheel.transform = mill.transform * Transform3D(Basis(), Vector3(-(MILL_WALL + WHEEL_GAP), 0, 0))
	main.add_child(wheel)
	wheel.owner = main


func add_environment(main: Node3D) -> void:
	var sky_mat := ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = Color(0.33, 0.5, 0.72)
	sky_mat.sky_horizon_color = Color(0.72, 0.77, 0.8)
	sky_mat.ground_horizon_color = Color(0.72, 0.77, 0.8)
	sky_mat.ground_bottom_color = Color(0.2, 0.22, 0.2)
	sky_mat.sun_angle_max = 20.0
	var sky := Sky.new()
	sky.sky_material = sky_mat

	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.ssao_enabled = true
	env.glow_enabled = true
	env.glow_intensity = 0.4
	env.fog_enabled = true
	env.fog_light_color = Color(0.68, 0.74, 0.8)
	env.fog_density = 0.0016
	env.fog_aerial_perspective = 0.5
	env.fog_sky_affect = 0.3

	var world_env := WorldEnvironment.new()
	world_env.name = "WorldEnvironment"
	world_env.environment = env
	main.add_child(world_env)
	world_env.owner = main

	var sun := DirectionalLight3D.new()
	sun.name = "Sun"
	sun.rotation_degrees = Vector3(-38, 130, 0)
	sun.light_energy = 1.3
	sun.light_color = Color(1.0, 0.95, 0.86)
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 350.0
	main.add_child(sun)
	sun.owner = main


func add_camp(main: Node3D) -> void:
	var camp := Node3D.new()
	camp.name = "SiegeCamp"
	main.add_child(camp)
	camp.owner = main

	var treb := Node3D.new()
	treb.name = "Trebuchet"
	treb.position = camp_local(Vector3.ZERO)
	treb.rotation.y = camp_yaw
	camp.add_child(treb)
	treb.owner = main
	place(main, treb, "res://assets/models/trebuchet.glb", Vector3.ZERO, 0.0, "Model")
	treb.set_script(load("res://world/trebuchet.gd"))  # after its model, so its _ready finds it

	var props := [
		["ballast_stack", Vector3(-7.6, 0, -1.0), 0.0],
		["crates", Vector3(-9.0, 0, 14.0), 0.4], ["crates", Vector3(11.0, 0, 16.0), -0.8],
		["crates", Vector3(-12.0, 0, -6.0), 1.2],
		["banner", Vector3(-4.5, 0, 21.0), 0.0], ["banner", Vector3(4.5, 0, 21.0), 0.0],
		["banner", Vector3(-10.0, 0, -14.0), 0.0],
		["tent", Vector3(-14.0, 0, 26.0), 0.3], ["tent", Vector3(-5.0, 0, 31.0), 1.0],
		["tent", Vector3(5.0, 0, 28.0), 2.0], ["tent", Vector3(14.0, 0, 33.0), 0.6],
		["tent", Vector3(-19.0, 0, 40.0), 1.7], ["tent", Vector3(1.0, 0, 43.0), 2.6],
		["tent", Vector3(20.0, 0, 46.0), 0.2],
	]
	for pr in props:
		var at: Vector3 = camp_local(pr[1])
		var node := place(main, camp, "res://assets/models/camp/%s.glb" % pr[0], at - Vector3(0, 0.05, 0), camp_yaw + pr[2], pr[0])
		node.set_meta("solid", true)

	# Stone piles: 80, 120 and 160 kg roughly dressed granite stones. The meshes are photoscanned rocks
	# pulled towards a ball, with the volume of a unit-diameter sphere (tools/build_rocks.py), so a stone
	# of radius r is the mesh scaled by 2r: the same size and mass as the trebuchet throws.
	var stone_meshes := [load("res://assets/models/rocks/stone_a_mesh.tres"), load("res://assets/models/rocks/stone_b_mesh.tres")]
	var piles := [[80.0, Vector3(6.8, 0, -3.0)], [120.0, Vector3(6.8, 0, -6.8)], [160.0, Vector3(6.8, 0, -10.6)]]
	for pl in piles:
		var kg: float = pl[0]
		var pile := Node3D.new()
		pile.name = "Stones_%dkg" % int(kg)
		pile.position = camp_local(pl[1])
		pile.rotation.y = camp_yaw
		pile.set_meta("kg", kg)
		pile.add_to_group("ammo_pile", true)
		camp.add_child(pile)
		pile.owner = main
		var r := pow(3.0 * kg / (4.0 * PI * 2500.0), 1.0 / 3.0)
		var spots := [Vector3(-1, 0, -1), Vector3(1, 0, -1), Vector3(-1, 0, 1), Vector3(1, 0, 1), Vector3(0, 1.3, 0),
			Vector3(0, 0, -2.2), Vector3(0, 0, 2.2)]
		for si in spots.size():
			var sp: Vector3 = spots[si]
			var mi := MeshInstance3D.new()
			mi.name = "Stone%d" % si
			mi.mesh = stone_meshes[(si + int(kg)) % 2]
			# Fixed but varied tumble per stone (no rng: keep the world's random sequence unchanged).
			var rot := Vector3(fmod(si * 1.7 + kg * 0.013, TAU), fmod(si * 2.3 + kg * 0.031, TAU), fmod(si * 0.9, TAU))
			mi.transform = Transform3D(Basis.from_euler(rot).scaled(Vector3.ONE * 2.0 * r),
				Vector3(sp.x * r * 1.02, r * 0.92 + sp.y * r, sp.z * r * 1.02))
			pile.add_child(mi)
			mi.owner = main
		var sign := Label3D.new()
		sign.text = "%d kg" % int(kg)
		sign.font_size = 64
		sign.pixel_size = 0.004
		sign.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		sign.position = Vector3(0, r * 3.0 + 0.5, 0)
		pile.add_child(sign)
		sign.owner = main

	# Soldiers: one walking the other treadwheel, guards, a spotter at the sighting stake, patrols.
	var soldiers := [
		["wheel", Vector3(3.95, 0.25, 7.0), 0.0],
		["guard", Vector3(-11.0, 0, -9.0), 0.0], ["guard", Vector3(12.0, 0, 3.0), 0.3],
		["guard", Vector3(1.5, 0, -19.0), 0.0], ["guard", Vector3(-3.0, 0, 24.0), PI],
	]
	var k := 0
	for sd in soldiers:
		var at: Vector3 = camp_local(sd[1]) if sd[0] != "wheel" else treb.position + Basis(Vector3.UP, camp_yaw) * (sd[1] as Vector3)
		var soldier := place(main, camp, "res://assets/models/camp/soldier.glb", at, camp_yaw + sd[2], "Soldier%d" % k)
		soldier.set_script(load("res://world/soldier.gd"))
		soldier.set("mode", sd[0])
		soldier.set("face", camp_yaw + sd[2] + PI)
		k += 1
	var loops := [
		[Vector3(-22, 0, -16), Vector3(22, 0, -16), Vector3(24, 0, 20), Vector3(-22, 0, 20)],
		[Vector3(18, 0, 24), Vector3(-16, 0, 22), Vector3(-24, 0, 48), Vector3(22, 0, 52)],
		[Vector3(-16, 0, 4), Vector3(-16, 0, 18), Vector3(16, 0, 18), Vector3(16, 0, 4)],
	]
	for lp in loops:
		var pts: Array = []
		for v in lp:
			pts.append(camp_local(v))
		var soldier := place(main, camp, "res://assets/models/camp/soldier.glb", pts[0], camp_yaw, "Soldier%d" % k)
		soldier.set_script(load("res://world/soldier.gd"))
		soldier.set("mode", "patrol")
		soldier.set("waypoints", pts)
		k += 1


func add_camera(main: Node3D) -> void:
	# The siege engineer, standing behind and to the left of the trebuchet, facing the village.
	var start := camp_local(Vector3(-11.0, 1.0, 15.0))
	var player := CharacterBody3D.new()
	player.name = "Player"
	player.position = start
	main.add_child(player)
	player.owner = main
	player.rotation.y = camp_yaw

	var shape := CollisionShape3D.new()
	shape.name = "Collision"
	var capsule := CapsuleShape3D.new()
	capsule.radius = 0.35
	capsule.height = 1.8
	shape.shape = capsule
	shape.position.y = 0.9
	player.add_child(shape)
	shape.owner = main

	var head := Node3D.new()
	head.name = "Head"
	head.position.y = 1.65
	player.add_child(head)
	head.owner = main

	var cam := Camera3D.new()
	cam.name = "Camera3D"
	cam.far = 3000.0
	cam.fov = 75.0
	cam.current = true
	head.add_child(cam)
	cam.owner = main
	player.set_script(load("res://world/player.gd"))  # after its head and camera exist
