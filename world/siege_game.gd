extends Node
## Runs the siege: HUD, damage tally, spotter reports, sounds (delayed by the speed of sound),
## impact dust and splashes, and the camera that can ride along with a stone (C).

const SOUND_SPEED := 343.0

var trebuchet: Node3D
var player: Node3D
var buildings: Array = []
var shots := 0
var hits := 0
var last_hit := ""
var follow: RigidBody3D = null
var follow_cam: Camera3D
var follow_end := 0.0
var in_flight: Array = []

var hud: CanvasLayer
var lbl_engine: Label
var lbl_damage: Label
var lbl_prompt: Label
var lbl_msg: Label
var lbl_help: Label
var crosshair: Label
var vignette: ColorRect
var msg_t := 0.0
var sounds := {}
var dust_material: StandardMaterial3D


func _ready() -> void:
	add_to_group("siege_game")
	for n in ["ratchet", "creak", "latch", "release", "whoosh", "smash", "thud", "collapse"]:
		sounds[n] = load("res://assets/sounds/%s.wav" % n)
	_build_hud()
	follow_cam = Camera3D.new()
	follow_cam.far = 3000.0
	follow_cam.fov = 60.0
	add_child(follow_cam)
	_make_dust_material()
	await get_tree().process_frame
	# Stones land hundreds of metres from the player: the whole terrain needs collision,
	# not just the patch Terrain3D builds around the camera by default.
	var terrain := get_tree().current_scene.find_child("Terrain3D", false, false)
	if terrain and terrain.get("collision"):
		terrain.collision.mode = Terrain3DCollision.FULL_GAME
	var atmosphere := Node3D.new()
	atmosphere.name = "SiegeAtmosphere"
	atmosphere.set_script(load("res://world/siege_atmosphere.gd"))
	get_tree().current_scene.add_child(atmosphere)
	var relief := Node.new()
	relief.name = "SurfaceRelief"
	relief.set_script(load("res://world/surface_relief.gd"))
	get_tree().current_scene.add_child(relief)
	# Occlusion culling: terrain and intact buildings hide what's behind them from the renderer.
	var occlusion := Node3D.new()
	occlusion.name = "Occlusion"
	occlusion.set_script(load("res://world/occlusion.gd"))
	get_tree().current_scene.add_child(occlusion)
	# The Imperial corvette hanging in the low sky past the village (and, rarely, its strike).
	if ResourceLoader.exists("res://world/corvette.gd"):
		var corvette := Node3D.new()
		corvette.name = "Corvette"
		corvette.set_script(load("res://world/corvette.gd"))
		get_tree().current_scene.add_child(corvette)
	# Cloth: banners, pennants and tent canvas that move in the wind.
	if ResourceLoader.exists("res://world/cloth.gd"):
		var cloth := Node3D.new()
		cloth.name = "Cloth"
		cloth.set_script(load("res://world/cloth.gd"))
		get_tree().current_scene.add_child(cloth)
	# Ground cover: short grass that sways in the wind and bends under the player.
	if ResourceLoader.exists("res://world/grass.gd") and not OS.has_environment("SIEGE_NO_GRASS"):
		var grass := Node3D.new()
		grass.name = "Grass"
		grass.set_script(load("res://world/grass.gd"))
		get_tree().current_scene.add_child(grass)
	var camp := get_tree().current_scene.find_child("SiegeCamp", false, false)
	if camp:
		for n in camp.get_children():
			if n.has_meta("solid"):
				for mi in n.find_children("*", "MeshInstance3D", true, false):
					(mi as MeshInstance3D).create_trimesh_collision()
	trebuchet = get_tree().get_first_node_in_group("trebuchet")
	player = get_tree().get_first_node_in_group("player")
	if trebuchet:
		trebuchet.fired.connect(_on_fired)
		trebuchet.message.connect(say)
	for b in get_tree().get_nodes_in_group("destructible"):
		buildings.append(b)
		b.damaged.connect(_on_damaged)
	say("Your engine stands ready. The village lies %d m to the north. Bring it down." % int(_village_distance()))


func _village_distance() -> float:
	if not trebuchet or buildings.is_empty():
		return 0.0
	var c := Vector3.ZERO
	for b in buildings:
		c += b.global_position
	c /= buildings.size()
	return Vector2(c.x - trebuchet.global_position.x, c.z - trebuchet.global_position.z).length()


# ---------------------------------------------------------------- HUD

func _label(size: int, align := HORIZONTAL_ALIGNMENT_LEFT) -> Label:
	var l := Label.new()
	var ls := LabelSettings.new()
	ls.font_size = size
	ls.outline_size = 6
	ls.outline_color = Color(0, 0, 0, 0.85)
	ls.font_color = Color(0.95, 0.92, 0.84)
	l.label_settings = ls
	l.horizontal_alignment = align
	hud.add_child(l)
	return l


func _build_hud() -> void:
	hud = CanvasLayer.new()
	add_child(hud)
	vignette = ColorRect.new()
	vignette.set_anchors_preset(Control.PRESET_FULL_RECT)
	vignette.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var sh := Shader.new()
	sh.code = """shader_type canvas_item;
uniform float strength = 0.0;
void fragment() {
	// A round eyepiece: black outside a circle, whatever the window's shape.
	float aspect = SCREEN_PIXEL_SIZE.y / SCREEN_PIXEL_SIZE.x;
	float d = length((UV - 0.5) * vec2(aspect, 1.0));
	COLOR = vec4(0.0, 0.0, 0.0, smoothstep(0.43, 0.47, d) * strength);
}"""
	var sm := ShaderMaterial.new()
	sm.shader = sh
	vignette.material = sm
	hud.add_child(vignette)

	lbl_engine = _label(16)
	var mono := SystemFont.new()
	mono.font_names = PackedStringArray(["JetBrainsMono Nerd Font", "DejaVu Sans Mono", "monospace"])
	lbl_engine.label_settings.font = mono
	lbl_damage = _label(18, HORIZONTAL_ALIGNMENT_RIGHT)
	crosshair = _label(22, HORIZONTAL_ALIGNMENT_CENTER)
	crosshair.text = "·"
	lbl_prompt = _label(19, HORIZONTAL_ALIGNMENT_CENTER)
	lbl_prompt.autowrap_mode = TextServer.AUTOWRAP_WORD
	lbl_msg = _label(20, HORIZONTAL_ALIGNMENT_CENTER)
	lbl_msg.autowrap_mode = TextServer.AUTOWRAP_WORD
	lbl_help = _label(14)
	lbl_help.text = "WASD walk · Shift run · Space jump · E use · R / F adjust\nRight mouse: spyglass · C: back to you / follow the stone · A / D: steer the stone in flight · Esc frees the mouse"


func _layout() -> void:
	# Placed from the window size every frame, so it follows resizes and fullscreen.
	var sz := get_viewport().get_visible_rect().size
	lbl_damage.size = Vector2(420, 160)
	lbl_damage.position = Vector2(sz.x - 444, 20)
	crosshair.size = Vector2(40, 30)
	crosshair.position = sz / 2.0 - Vector2(20, 16)
	lbl_prompt.size = Vector2(minf(1000.0, sz.x - 80.0), 70)
	lbl_prompt.position = Vector2((sz.x - lbl_prompt.size.x) / 2.0, sz.y / 2.0 + 30.0)
	lbl_msg.size = Vector2(minf(1200.0, sz.x - 80.0), 80)
	lbl_msg.position = Vector2((sz.x - lbl_msg.size.x) / 2.0, sz.y - 190.0)
	lbl_help.position = Vector2(24, sz.y - 80.0)


func say(text: String) -> void:
	lbl_msg.text = text
	msg_t = 7.0


func _process(delta: float) -> void:
	if msg_t > 0.0:
		msg_t -= delta
		lbl_msg.modulate.a = clampf(msg_t, 0.0, 1.0)
	if trebuchet:
		var lines := [
			"SIEGE ENGINE",
			"Counterweight   %s t" % trebuchet._t(trebuchet.counterweight),
			"Release prong   %d°" % int(round(trebuchet.prong_deg)),
			"Bearing         %03d°" % int(round(trebuchet.bearing_deg())),
			"Arm             %s" % trebuchet.arm_text(),
			"Stone           %s" % ("%d kg in pouch" % int(trebuchet.stone) if trebuchet.stone > 0.0 else "none"),
			"",
			"Next: " + trebuchet.next_step(),
		]
		lbl_engine.text = "\n".join(lines)
	_layout()
	var total := 0.0
	var lost := 0.0
	var razed := 0
	for b in buildings:
		total += b.total_mass
		lost += b.lost_mass
		if b.razed:
			razed += 1
	var pct := 100.0 * lost / maxf(total, 1.0)
	lbl_damage.text = "VILLAGE DESTROYED  %d%%\nBuildings razed  %d / %d\nDebris  %.1f t\nShots  %d   Hits  %d%s" % [
		int(pct), razed, buildings.size(), lost / 1000.0, shots, hits,
		("\nLast hit: " + last_hit) if last_hit != "" else ""]
	if player:
		lbl_prompt.text = player.get("prompt") if player.get("prompt") else ""
		var zoom: bool = player.get("spyglass") == true
		(vignette.material as ShaderMaterial).set_shader_parameter("strength", 1.0 if zoom else 0.0)
	_update_follow(delta)


# ---------------------------------------------------------------- shots and impacts

func _on_fired(stone: RigidBody3D) -> void:
	shots += 1
	in_flight.append(stone)
	stone.set_meta("reported", false)
	# The camera rides along with every throw; C cuts back early.
	follow = stone
	follow_end = 0.0
	follow_cam.current = true


func toggle_follow() -> void:
	if follow:
		follow = null
		_restore_camera()
		return
	in_flight = in_flight.filter(func(s): return is_instance_valid(s))
	if in_flight.is_empty():
		say("No stone in the air.")
		return
	follow = in_flight.back()
	follow_end = 0.0
	follow_cam.current = true


func _restore_camera() -> void:
	if player:
		var cam: Camera3D = player.find_child("Camera3D", true, false)
		if cam:
			cam.current = true


func _update_follow(delta: float) -> void:
	if follow == null:
		return
	if not is_instance_valid(follow):
		follow = null
		_restore_camera()
		return
	var v := follow.linear_velocity
	var back := -v.normalized() if v.length() > 3.0 else Vector3(0, 0, 1)
	var want := follow.global_position + back * 14.0 + Vector3.UP * 4.0
	follow_cam.global_position = follow_cam.global_position.lerp(want, clampf(delta * 4.0, 0.0, 1.0)) if follow_end > 0.0 else want
	follow_cam.look_at(follow.global_position, Vector3.UP)
	if not follow.get_meta("reported", false):
		return
	follow_end += delta
	if follow_end > 4.0:
		follow = null
		_restore_camera()


func on_impact(stone: RigidBody3D, pos: Vector3, kind: String, building: Node, energy: float) -> void:
	var first: bool = not stone.get_meta("reported", false)
	stone.set_meta("reported", true)
	match kind:
		"building":
			play_sound("smash", pos, 6.0)
			_dust(pos, Color(0.55, 0.48, 0.38), 2.5)
		"water":
			play_sound("thud", pos, -2.0)
			_dust(pos, Color(0.85, 0.9, 0.95), 1.6)
		_:
			play_sound("thud", pos, 3.0)
			_dust(pos, Color(0.45, 0.38, 0.3), 1.8)
	if building:
		# A stone counts as a hit the first time it breaks into a building, even after a bounce.
		if not stone.get_meta("hit", false):
			stone.set_meta("hit", true)
			hits += 1
			last_hit = building.display_name
			get_tree().create_timer(1.6).timeout.connect(func():
				say("Spotter: A HIT on %s! It is %d%% destroyed." % [building.display_name, int(100.0 * building.fraction_destroyed())]))
	elif first:
		var report := _spotter(pos, kind)
		get_tree().create_timer(1.6).timeout.connect(func():
			if not stone.get_meta("hit", false):
				say(report))


func _spotter(pos: Vector3, kind: String) -> String:
	if not trebuchet or buildings.is_empty():
		return ""
	var fwd := -trebuchet.global_transform.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized()
	var right := fwd.cross(Vector3.UP)
	var origin := trebuchet.global_position
	var best: Node3D = null
	var best_d := INF
	for b in buildings:
		var d := Vector2(b.global_position.x - pos.x, b.global_position.z - pos.z).length()
		if d < best_d and not b.razed:
			best_d = d
			best = b
	if best == null:
		best = buildings[0]
	var off := pos - best.global_position
	var along := off.dot(fwd)
	var side := off.dot(right)
	var thrown := Vector2(pos.x - origin.x, pos.z - origin.z).length()
	var where := "in the river" if kind == "water" else "on open ground"
	var parts: Array[String] = []
	if absf(along) > 3.0:
		parts.append("%d m %s" % [int(absf(along)), "long" if along > 0.0 else "short"])
	if absf(side) > 3.0:
		parts.append("%d m %s" % [int(absf(side)), "right" if side > 0.0 else "left"])
	if parts.is_empty():
		parts.append("right at it")
	return "Spotter: Landed %s, %d m out. Nearest target %s: %s." % [where, int(thrown), best.display_name, ", ".join(parts)]


func _on_damaged(building: Node3D, fraction: float, newly: float) -> void:
	if building.razed and building.get_meta("announced", false) == false:
		building.set_meta("announced", true)
		get_tree().create_timer(3.0).timeout.connect(func(): say("%s is razed!" % building.display_name.capitalize()))


# ---------------------------------------------------------------- effects

func _make_dust_material() -> void:
	var g := Gradient.new()
	g.set_color(0, Color(1, 1, 1, 0.9))
	g.set_color(1, Color(1, 1, 1, 0.0))
	var tex := GradientTexture2D.new()
	tex.gradient = g
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(1.0, 0.5)
	tex.width = 64
	tex.height = 64
	dust_material = StandardMaterial3D.new()
	dust_material.albedo_texture = tex
	dust_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dust_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dust_material.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	dust_material.vertex_color_use_as_albedo = true


func _dust(pos: Vector3, color: Color, size: float) -> void:
	var p := GPUParticles3D.new()
	p.one_shot = true
	p.amount = 48
	p.lifetime = 5.0
	p.explosiveness = 0.92
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = size
	pm.direction = Vector3.UP
	pm.spread = 75.0
	pm.initial_velocity_min = 1.5
	pm.initial_velocity_max = 6.0
	pm.gravity = Vector3(0, -0.6, 0)
	pm.damping_min = 1.5
	pm.damping_max = 3.0
	pm.scale_min = 1.5
	pm.scale_max = 3.5
	var curve := Curve.new()
	curve.add_point(Vector2(0, 0.4))
	curve.add_point(Vector2(1, 1.6))
	var ct := CurveTexture.new()
	ct.curve = curve
	pm.scale_curve = ct
	var fade := Gradient.new()
	fade.set_color(0, Color(color, 0.85))
	fade.set_color(1, Color(color, 0.0))
	var ft := GradientTexture1D.new()
	ft.gradient = fade
	pm.color_ramp = ft
	p.process_material = pm
	var quad := QuadMesh.new()
	quad.size = Vector2(size, size)
	quad.material = dust_material
	p.draw_pass_1 = quad
	get_tree().current_scene.add_child(p)
	p.global_position = pos
	p.emitting = true
	get_tree().create_timer(7.0).timeout.connect(p.queue_free)


# ---------------------------------------------------------------- sound

func play_sound(name: String, pos: Vector3, db := 0.0) -> void:
	var stream: AudioStream = sounds.get(name)
	if stream == null:
		return
	var ear := get_viewport().get_camera_3d()
	var dist := ear.global_position.distance_to(pos) if ear else 0.0
	var a := AudioStreamPlayer3D.new()
	a.stream = stream
	a.volume_db = db
	a.unit_size = 25.0
	a.max_db = 6.0
	a.max_distance = 2500.0
	a.attenuation_model = AudioStreamPlayer3D.ATTENUATION_INVERSE_DISTANCE
	get_tree().current_scene.add_child(a)
	a.global_position = pos
	a.finished.connect(a.queue_free)
	var delay := dist / SOUND_SPEED
	if delay > 0.05:
		get_tree().create_timer(delay).timeout.connect(a.play)
	else:
		a.play()
