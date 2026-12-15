extends Node3D
## Golden hour over a burning valley: a huge low sun just over the far end of the valley, a sky
## going white-gold -> orange -> red-brown with cloud banks lit from below, orange haze that
## thickens with distance into layered mountain silhouettes, and fires burning across the village
## and the land beyond it, with sparks drifting through the whole view.
##
## Built at runtime by siege_game.gd, so it survives tools/build_world.gd regenerating main.tscn.
## Dev switches: SIEGE_CLEAR_SKY (skip all of this, neutral daylight), ATMO_NOVOL (no volumetric fog).

const SKY_SHADER := "res://world/fx/siege_sky.gdshader"
const FLAME_SHADER := "res://world/fx/flame.gdshader"

# The sun: just above the far (north, -Z) end of the valley, a little west, so the player looking
# from the camp at the village faces into it.
const SUN_ELEVATION_DEG := 7.0
const SUN_TOWARD := Vector2(-0.24, -1.0)   # horizontal direction toward the sun (x, z)

# Blazes: [x, z, size]. The village is at z ~ -60..60 around x ~ 0, the camp at (38, 300).
const FIRES := [
	# In and around the village.
	[-24.0, 8.0, 5.0],        # hay ricks on the west bank
	[-46.0, -22.0, 6.5],      # west-bank farm
	[66.0, -12.0, 5.5],       # behind the inn
	[72.0, 62.0, 4.5],        # wagons past the barn
	[-14.0, 52.0, 4.0],       # by the bridge
	[48.0, -62.0, 6.0],       # north edge of the village
	# Outlying farms and fields the besiegers fired, between the camp and the village.
	[-36.0, 112.0, 8.0],
	[62.0, 92.0, 6.5],
	[82.0, 150.0, 7.0],
	[-58.0, 196.0, 6.0],
	[-22.0, 160.0, 5.0],
	# The town beyond, burning street by street down the valley.
	[12.0, -88.0, 8.0],
	[-30.0, -112.0, 9.0],
	[58.0, -128.0, 11.0],
	[-72.0, -160.0, 10.0],
	[22.0, -175.0, 15.0],
	[96.0, -195.0, 11.0],
	[-38.0, -235.0, 16.0],
	[62.0, -268.0, 18.0],
	[-8.0, -315.0, 20.0],
	[-110.0, -300.0, 13.0],
	[120.0, -330.0, 14.0],
	[30.0, -385.0, 22.0],
	[-60.0, -420.0, 20.0],
	# Scattered on the slopes.
	[165.0, -90.0, 6.0],
	[-115.0, 45.0, 5.0],
	[-195.0, -165.0, 8.0],
	[135.0, 120.0, 5.0],
]

# Braziers around the engine, in the trebuchet's own frame (forward is -Z), so you can see to work.
const BRAZIERS := [
	Vector3(10.0, 0.0, -3.0),
	Vector3(-10.5, 0.0, 4.0),
	Vector3(11.0, 0.0, 16.0),
]

var terrain: Node
var lights: Array = []        # [OmniLight3D, base energy, phase]
var _t := 0.0
var _puff: Texture2D
var _dot: Texture2D
var _flame_mat: ShaderMaterial
var _sheet: QuadMesh
var _ground_emit: Texture2D
var _ground_char: Texture2D
var _embers_near: GPUParticles3D

# Effects budget (industry-standard particle LOD): every fire registers its emitters here, and a
# time-sliced pass scales them by distance to the camera: full detail close up, thinned smoke
# further out, sparks paused and hidden beyond EMBER_RANGE (too small to see there anyway). Only
# the SHADOW_LIGHTS fire lights nearest the camera cast shadows. SIEGE_FX=<0.2..1> scales every
# particle count for slower machines.
const EMBER_RANGE := 160.0
const SMOKE_NEAR := 250.0
const SMOKE_FAR := 600.0
const SHADOW_LIGHTS := 2
const LOD_PER_FRAME := 6          # fires re-evaluated each frame (round robin)
var _fx: Array = []               # {root, embers, smoke, light, shadow_ok}
var _fx_next := 0
var _shadow_t := 0.0
var fx_quality := 1.0
var _rng := RandomNumberGenerator.new()


func _ready() -> void:
	if OS.has_environment("SIEGE_CLEAR_SKY"):
		return   # dev switch: judge models and materials in the plain daylight of the world build
	_rng.seed = 7151
	if OS.has_environment("SIEGE_FX"):
		fx_quality = clampf(float(OS.get_environment("SIEGE_FX")), 0.2, 1.0)
	terrain = get_tree().current_scene.find_child("Terrain3D", false, false)
	_sky_and_light()
	_dot = _radial_texture()
	_puff = _puff_texture()
	_make_ground_textures()
	_flame_mat = ShaderMaterial.new()
	_flame_mat.shader = load(FLAME_SHADER)
	_sheet = QuadMesh.new()
	_sheet.size = Vector2.ONE
	_sheet.center_offset = Vector3(0.0, 0.5, 0.0)   # base of the flame at the origin
	_sheet.material = _flame_mat
	for f in FIRES:
		if _ground(f[0], f[1]) < 45.0:   # the valley floor and low slopes; no flames on cliffs
			_fire(Vector2(f[0], f[1]), f[2])
	var treb := get_tree().get_first_node_in_group("trebuchet") as Node3D
	if treb:
		for b in BRAZIERS:
			var at: Vector3 = treb.to_global(b)
			_brazier(at)
			_fire(Vector2(at.x, at.z), 0.55, _ground(at.x, at.z) + 1.22)
	_ember_fields()


func _ground(x: float, z: float) -> float:
	if terrain and terrain.get("data"):
		var h: float = terrain.data.get_height(Vector3(x, 0.0, z))
		if not is_nan(h):
			return h
	return 10.0


# ---------------------------------------------------------------- sky, sun, fog

func _sky_and_light() -> void:
	var we := get_tree().current_scene.find_child("WorldEnvironment", false, false) as WorldEnvironment
	if we == null:
		return
	var env := we.environment
	var sky_mat := ShaderMaterial.new()
	sky_mat.shader = load(SKY_SHADER)
	env.background_mode = Environment.BG_SKY
	env.sky.sky_material = sky_mat
	env.sky.process_mode = Sky.PROCESS_MODE_REALTIME
	env.sky.radiance_size = Sky.RADIANCE_SIZE_256

	# Fill: the sky itself (orange toward the sun, red-brown behind) under a warm floor, plus
	# real bounce light (SDFGI + SSIL) and contact shadows (SSAO).
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_color = Color(0.55, 0.26, 0.14)
	env.ambient_light_sky_contribution = 0.6
	env.ambient_light_energy = 0.35
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	env.sdfgi_enabled = true
	env.sdfgi_use_occlusion = true
	env.sdfgi_cascades = 4
	env.sdfgi_min_cell_size = 0.4
	env.sdfgi_bounce_feedback = 0.6
	env.sdfgi_energy = 1.2
	env.ssil_enabled = true
	env.ssil_intensity = 1.2
	env.ssao_enabled = true
	env.ssao_radius = 1.6
	env.ssao_intensity = 1.8
	env.ssao_light_affect = 0.1

	# Grade: warm, saturated, contrasty; the sun and the fires bloom.
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.85
	env.adjustment_enabled = true
	env.adjustment_contrast = 1.18
	env.adjustment_saturation = 1.05
	env.glow_enabled = true
	env.glow_normalized = false
	env.glow_intensity = 0.35
	env.glow_strength = 1.0
	env.glow_bloom = 0.0
	env.glow_hdr_threshold = 2.5
	env.glow_hdr_scale = 1.0
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
	for i in 7:
		env.set_glow_level(i, [0.0, 1.0, 0.8, 0.4, 0.0, 0.0, 0.0][i])

	# Aerial perspective: sun-coloured haze thickening with distance, brightest toward the sun.
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_light_color = Color(0.5, 0.21, 0.08)
	env.fog_light_energy = 1.0
	env.fog_sun_scatter = 0.08
	env.fog_density = 0.0007
	env.fog_aerial_perspective = 0.12
	env.fog_sky_affect = 0.1
	env.fog_height = 30.0
	env.fog_height_density = 0.0

	# Volumetric fog: forward-scattering haze, so the sun pours through gaps in the ridges.
	env.volumetric_fog_enabled = OS.get_environment("ATMO_NOVOL") == ""
	env.volumetric_fog_density = 0.00045
	env.volumetric_fog_albedo = Color(1.0, 0.78, 0.6)
	env.volumetric_fog_emission = Color(0.0, 0.0, 0.0)
	env.volumetric_fog_length = 500.0
	env.volumetric_fog_ambient_inject = 0.25
	env.volumetric_fog_detail_spread = 1.6
	env.volumetric_fog_anisotropy = 0.3
	env.volumetric_fog_sky_affect = 0.0
	env.volumetric_fog_temporal_reprojection_enabled = true
	# Smooth, not grainy: higher-quality SSAO/SSIL and filtered volumetric fog (set here, not in
	# project.godot, so the shared [rendering] section stays untouched).
	RenderingServer.environment_set_ssao_quality(RenderingServer.ENV_SSAO_QUALITY_HIGH, true, 0.5, 2, 50.0, 300.0)
	RenderingServer.environment_set_ssil_quality(RenderingServer.ENV_SSIL_QUALITY_HIGH, true, 0.5, 4, 50.0, 300.0)
	RenderingServer.environment_set_volumetric_fog_filter_active(true)

	var sun := get_tree().current_scene.find_child("Sun", false, false) as DirectionalLight3D
	if sun:
		var to_sun := Vector3(SUN_TOWARD.x, 0.0, SUN_TOWARD.y).normalized()
		to_sun.y = tan(deg_to_rad(SUN_ELEVATION_DEG))
		to_sun = to_sun.normalized()
		sun.global_basis = Basis.looking_at(-to_sun, Vector3.UP)
		sun.light_color = Color(1.0, 0.62, 0.32)
		sun.light_energy = 3.2
		sun.light_volumetric_fog_energy = 0.25
		sun.shadow_enabled = true
		sun.shadow_blur = 1.5
		sun.directional_shadow_max_distance = 700.0
		sun.directional_shadow_split_1 = 0.04
		sun.directional_shadow_split_2 = 0.15
		sun.directional_shadow_split_3 = 0.45
		sun.directional_shadow_blend_splits = true
		sun.light_angular_distance = 1.5
		sun.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_AND_SKY


# ---------------------------------------------------------------- textures

func _radial_texture() -> GradientTexture2D:
	var g := Gradient.new()
	g.set_color(0, Color(1, 1, 1, 1))
	g.set_color(1, Color(1, 1, 1, 0))
	g.add_point(0.25, Color(1, 1, 1, 0.6))
	var tex := GradientTexture2D.new()
	tex.gradient = g
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(1.0, 0.5)
	tex.width = 32
	tex.height = 32
	return tex


func _puff_texture() -> ImageTexture:
	# A soft, lumpy smoke puff: radial falloff broken up by noise.
	var n := FastNoiseLite.new()
	n.frequency = 0.03
	n.fractal_octaves = 4
	var img := Image.create(128, 128, false, Image.FORMAT_RGBA8)
	for y in 128:
		for x in 128:
			var d := Vector2(x - 63.5, y - 63.5).length() / 64.0
			var a := clampf(1.0 - d, 0.0, 1.0)
			a = a * a * clampf(0.65 + n.get_noise_2d(x, y) * 0.8, 0.0, 1.0)
			img.set_pixel(x, y, Color(1, 1, 1, a))
	return ImageTexture.create_from_image(img)


func _make_ground_textures() -> void:
	# Burning ground: glowing cracks and embers (emission) over a charred, blackened patch.
	var n := FastNoiseLite.new()
	n.noise_type = FastNoiseLite.TYPE_SIMPLEX
	n.frequency = 0.035
	n.fractal_octaves = 3
	var m := FastNoiseLite.new()
	m.frequency = 0.012
	m.seed = 9
	var s := 192
	var emit := Image.create(s, s, false, Image.FORMAT_RGBA8)
	var char_img := Image.create(s, s, false, Image.FORMAT_RGBA8)
	for y in s:
		for x in s:
			var d := Vector2(x - s * 0.5 + 0.5, y - s * 0.5 + 0.5).length() / (s * 0.5)
			var blob := clampf(1.0 - d + m.get_noise_2d(x, y) * 0.45, 0.0, 1.0)
			var crack := pow(1.0 - absf(n.get_noise_2d(x, y)), 6.0)
			var heat := clampf(crack * smoothstep(0.05, 0.6, blob) * 1.3 + smoothstep(0.55, 1.0, blob) * 0.5, 0.0, 1.0)
			var c := Color(1.0, 0.35, 0.05).lerp(Color(1.0, 0.8, 0.35), heat * heat)
			emit.set_pixel(x, y, Color(c.r * heat, c.g * heat, c.b * heat, 1.0))
			char_img.set_pixel(x, y, Color(0.03, 0.02, 0.015, smoothstep(0.0, 0.35, blob) * 0.92))
	emit.generate_mipmaps()
	char_img.generate_mipmaps()
	_ground_emit = ImageTexture.create_from_image(emit)
	_ground_char = ImageTexture.create_from_image(char_img)


func _ramp(colors: Array, offsets := []) -> GradientTexture1D:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array()
	g.colors = PackedColorArray()
	for i in colors.size():
		var o: float = offsets[i] if offsets.size() == colors.size() else float(i) / (colors.size() - 1)
		g.add_point(o, colors[i])
	var t := GradientTexture1D.new()
	t.gradient = g
	t.use_hdr = true
	return t


func _curve(a: float, b: float) -> CurveTexture:
	var c := Curve.new()
	c.max_value = maxf(1.0, maxf(a, b))
	c.add_point(Vector2(0, a))
	c.add_point(Vector2(1, b))
	var t := CurveTexture.new()
	t.curve = c
	return t


func _particle_material(tex: Texture2D, additive: bool, fog := true) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_texture = tex
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD if additive else BaseMaterial3D.BLEND_MODE_MIX
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	m.vertex_color_use_as_albedo = true
	m.disable_fog = not fog
	return m


func _emitter(amount: int, lifetime: float, quad_size: float, mat: Material, pm: ParticleProcessMaterial,
		aabb: AABB) -> GPUParticles3D:
	var p := GPUParticles3D.new()
	p.amount = amount
	p.lifetime = lifetime
	p.preprocess = minf(lifetime, 20.0)
	p.process_material = pm
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * quad_size
	quad.material = mat
	p.draw_pass_1 = quad
	p.visibility_aabb = aabb
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# Simulate at 30 Hz and interpolate: half the GPU work at 60 fps, a quarter at 120.
	p.fixed_fps = 30
	p.interpolate = true
	p.amount_ratio = fx_quality
	return p


# ---------------------------------------------------------------- fires

func _fire(at: Vector2, size: float, y := NAN) -> Node3D:
	var root := Node3D.new()
	root.name = "Fire"
	add_child(root)
	var base_y := _ground(at.x, at.y) if is_nan(y) else y
	root.global_position = Vector3(at.x, base_y, at.y)
	var small := size < 2.0

	# Flame sheets: a cluster of noise-animated flame billboards, tallest in the middle.
	var count := 2 if small else clampi(int(size * 1.6), 6, 26)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = _sheet
	mm.instance_count = count
	# Burning patches are ragged and stretched (a row of roofs, a hedge, a field), not round.
	var stretch := 1.0 if small else _rng.randf_range(1.3, 2.4)
	var yaw := _rng.randf() * TAU
	for i in count:
		var r := sqrt(_rng.randf()) * (0.25 if small else 0.75)
		var a := _rng.randf() * TAU
		var off := Vector2(cos(a) * stretch, sin(a) / stretch).rotated(yaw) * r * size
		var centre := 1.0 - r
		var h := size * _rng.randf_range(1.1, 1.9) * (0.55 + 0.6 * centre) * (2.2 if small else 1.0)
		var w := h * _rng.randf_range(0.8, 1.2)
		var gy := 0.0 if small else _ground(at.x + off.x, at.y + off.y) - base_y
		mm.set_instance_transform(i, Transform3D(Basis.from_scale(Vector3(w, h, w)),
			Vector3(off.x, gy - h * 0.04, off.y)))
	var mmi := MultiMeshInstance3D.new()
	mmi.multimesh = mm
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.custom_aabb = AABB(Vector3(-size * 2, -size, -size * 2), Vector3(size * 4, size * 5, size * 4))
	root.add_child(mmi)

	# The burning ground under it: charred earth with glowing embers in the cracks.
	if not small:
		var decal := Decal.new()
		decal.size = Vector3(size * 3.2, 16.0, size * 3.2)
		decal.texture_albedo = _ground_char
		decal.texture_emission = _ground_emit
		decal.emission_energy = 4.0
		decal.modulate = Color(1, 1, 1)
		decal.upper_fade = 0.2
		decal.lower_fade = 0.2
		decal.distance_fade_enabled = false
		root.add_child(decal)

	# Sparks carried up on the heat.
	var epm := ParticleProcessMaterial.new()
	epm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	epm.emission_box_extents = Vector3(size * 0.6, size * 0.3, size * 0.6)
	epm.direction = Vector3.UP
	epm.spread = 30.0
	epm.initial_velocity_min = 2.0 + size * 0.5
	epm.initial_velocity_max = 4.0 + size * 1.2
	epm.gravity = Vector3(1.2, 0.6, 0.5)
	epm.damping_min = 0.5
	epm.damping_max = 1.5
	epm.turbulence_enabled = true
	epm.turbulence_noise_strength = 3.0
	epm.turbulence_noise_scale = 6.0
	epm.turbulence_influence_min = 0.05
	epm.turbulence_influence_max = 0.2
	epm.scale_min = 0.5
	epm.scale_max = 1.3
	epm.color_ramp = _ramp([Color(8.0, 4.0, 1.2, 1.0), Color(5.0, 1.6, 0.3, 1.0), Color(2.0, 0.4, 0.05, 0.0)])
	var embers := _emitter(10 if small else int(20 + size * 4), 5.0, 0.12 + size * 0.025,
		_particle_material(_dot, true, false), epm,
		AABB(Vector3(-size * 4 - 10, -5, -size * 4 - 10), Vector3(size * 8 + 40, size * 10 + 40, size * 8 + 30)))
	root.add_child(embers)

	# The smoke column: lit orange by the blaze at its foot, then brown-grey, leaning with the
	# wind and fading into the haze as it climbs.
	var spm: ParticleProcessMaterial
	if not small:
		spm = ParticleProcessMaterial.new()
		spm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
		spm.emission_sphere_radius = size * 0.5
		spm.direction = Vector3.UP
		spm.spread = 10.0
		spm.initial_velocity_min = 4.0 + size * 0.3
		spm.initial_velocity_max = 7.0 + size * 0.5
		spm.gravity = Vector3(1.8, 0.5, 0.8)   # the wind
		spm.damping_min = 0.2
		spm.damping_max = 0.5
		spm.angle_min = -180.0
		spm.angle_max = 180.0
		spm.scale_min = 0.8
		spm.scale_max = 1.4
		spm.scale_curve = _curve(0.45, 5.0)
		spm.color_ramp = _ramp([Color(2.4, 0.75, 0.18, 0.0), Color(1.2, 0.36, 0.1, 0.85),
			Color(0.14, 0.07, 0.045, 0.9), Color(0.11, 0.065, 0.05, 0.6), Color(0.1, 0.065, 0.05, 0.0)],
			[0.0, 0.04, 0.16, 0.55, 1.0])
	var smoke: GPUParticles3D = null
	if not small:
		smoke = _emitter(int(clampf(size * 3.0, 14.0, 40.0)), 20.0, size * 3.8,
			_particle_material(_puff, false, true), spm,
			AABB(Vector3(-100, -5, -100), Vector3(400, 400, 300)))
		smoke.draw_order = GPUParticles3D.DRAW_ORDER_VIEW_DEPTH
		root.add_child(smoke)
		smoke.position.y = size * 0.9

	# Firelight on the ground, the buildings and in the haze.
	var light := OmniLight3D.new()
	light.light_color = Color(1.0, 0.45, 0.14)
	var near := small or Vector2(at.x, at.y).length() < 90.0
	light.omni_range = maxf(size * 10.0, 14.0)
	light.omni_attenuation = 1.4
	light.light_energy = 9.0 + size * 0.8 if not small else 3.0
	light.light_volumetric_fog_energy = 3.0
	light.shadow_enabled = near
	light.shadow_blur = 1.5
	light.position.y = size * 0.7 + (0.4 if small else 0.0)
	light.distance_fade_enabled = not near
	light.distance_fade_begin = 500.0
	light.distance_fade_length = 150.0
	root.add_child(light)
	lights.append([light, light.light_energy, _rng.randf() * 100.0])
	light.shadow_enabled = false            # handed out to the nearest few by _update_fx
	_fx.append({"root": root, "embers": embers, "smoke": smoke, "light": light, "shadow_ok": near and not small})
	return root


## Puts a fire out (the corvette keeps only its newest few burning).
func remove_fire(root: Node3D) -> void:
	for i in range(_fx.size() - 1, -1, -1):
		if _fx[i].root == root:
			var light: OmniLight3D = _fx[i].light
			for j in range(lights.size() - 1, -1, -1):
				if lights[j][0] == light:
					lights.remove_at(j)
			_fx.remove_at(i)
	root.queue_free()


func _update_fx(delta: float) -> void:
	var cam := get_viewport().get_camera_3d()
	if cam == null or _fx.is_empty():
		return
	var eye := cam.global_position
	# Round robin: a few fires per frame, so the cost is flat however many are burning.
	for n in mini(LOD_PER_FRAME, _fx.size()):
		_fx_next = (_fx_next + 1) % _fx.size()
		var f: Dictionary = _fx[_fx_next]
		var d := eye.distance_to((f.root as Node3D).global_position)
		var embers: GPUParticles3D = f.embers
		# Hysteresis (10%) so an emitter at the boundary doesn't flick on and off.
		var on := d < EMBER_RANGE * (1.1 if embers.visible else 0.9)
		if on != embers.visible:
			embers.visible = on
			embers.speed_scale = 1.0 if on else 0.0   # paused: no simulation while hidden
		var smoke: GPUParticles3D = f.smoke
		if smoke:
			var r := 1.0 if d < SMOKE_NEAR else (0.6 if d < SMOKE_FAR else 0.35)
			smoke.amount_ratio = r * fx_quality
	# Shadows: twice a second, give them to the nearest few fires that may cast them.
	_shadow_t -= delta
	if _shadow_t <= 0.0:
		_shadow_t = 0.5
		var cands := _fx.filter(func(f): return f.shadow_ok)
		cands.sort_custom(func(a, b): return eye.distance_squared_to((a.light as Node3D).global_position) < eye.distance_squared_to((b.light as Node3D).global_position))
		for i in cands.size():
			(cands[i].light as OmniLight3D).shadow_enabled = i < SHADOW_LIGHTS


func _brazier(at: Vector3) -> void:
	# An iron fire basket on a post.
	var g := _ground(at.x, at.z)
	var iron := StandardMaterial3D.new()
	iron.albedo_color = Color(0.09, 0.08, 0.075)
	iron.metallic = 0.6
	iron.roughness = 0.7
	var post := MeshInstance3D.new()
	var pm := CylinderMesh.new()
	pm.top_radius = 0.06
	pm.bottom_radius = 0.09
	pm.height = 1.0
	pm.material = iron
	post.mesh = pm
	add_child(post)
	post.global_position = Vector3(at.x, g + 0.5, at.z)
	var bowl := MeshInstance3D.new()
	var bm := CylinderMesh.new()
	bm.top_radius = 0.55
	bm.bottom_radius = 0.3
	bm.height = 0.35
	bm.material = iron
	bowl.mesh = bm
	add_child(bowl)
	bowl.global_position = Vector3(at.x, g + 1.1, at.z)


# ---------------------------------------------------------------- embers in the air

func _ember_fields() -> void:
	# Near field: follows the camera, so sparks drift past wherever you stand.
	var mat := _particle_material(_dot, true, false)
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(45.0, 18.0, 45.0)
	pm.direction = Vector3(0.4, 1.0, 0.3)
	pm.spread = 60.0
	pm.initial_velocity_min = 0.3
	pm.initial_velocity_max = 1.5
	pm.gravity = Vector3(0.9, 0.35, 0.45)
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 2.0
	pm.turbulence_noise_scale = 9.0
	pm.turbulence_influence_min = 0.05
	pm.turbulence_influence_max = 0.15
	pm.scale_min = 0.4
	pm.scale_max = 1.4
	pm.color_ramp = _ramp([Color(6.0, 2.2, 0.5, 0.0), Color(7.0, 2.8, 0.7, 1.0),
		Color(4.0, 1.2, 0.2, 1.0), Color(1.5, 0.3, 0.05, 0.0)], [0.0, 0.1, 0.7, 1.0])
	_embers_near = _emitter(600, 9.0, 0.06, mat, pm, AABB(Vector3(-80, -40, -80), Vector3(160, 80, 160)))
	_embers_near.name = "EmbersNear"
	_embers_near.draw_pass_1.material = _near_fade(mat, 1.0, 4.0)
	add_child(_embers_near)
	_embers_near.global_position = Vector3(30.0, 30.0, 250.0)

	# Far field: sparks swirling over the burning town, big enough to read at a distance.
	var fpm := pm.duplicate() as ParticleProcessMaterial
	fpm.emission_box_extents = Vector3(160.0, 45.0, 240.0)
	fpm.initial_velocity_max = 3.0
	var far := _emitter(1100, 10.0, 0.6, mat, fpm, AABB(Vector3(-220, -80, -300), Vector3(440, 200, 600)))
	far.name = "EmbersFar"
	far.draw_pass_1.material = _near_fade(mat, 6.0, 20.0)
	add_child(far)
	far.global_position = Vector3(10.0, _ground(10.0, -170.0) + 30.0, -170.0)


func _near_fade(mat: StandardMaterial3D, from: float, to: float) -> StandardMaterial3D:
	# Sparks right in front of the lens read as blurry orbs: fade them out up close.
	var m := mat.duplicate() as StandardMaterial3D
	m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
	m.distance_fade_min_distance = from
	m.distance_fade_max_distance = to
	return m


func _process(delta: float) -> void:
	_t += delta
	for l in lights:
		var p: float = l[2]
		var flick := 0.8 + 0.12 * sin(_t * 9.0 + p) + 0.08 * sin(_t * 23.0 + p * 2.3)
		(l[0] as OmniLight3D).light_energy = l[1] * flick
	if _embers_near:
		var cam := get_viewport().get_camera_3d()
		if cam:
			_embers_near.global_position = cam.global_position - cam.global_basis.z * 25.0
	_update_fx(delta)
