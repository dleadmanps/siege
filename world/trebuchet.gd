extends Node3D
## A great counterweight trebuchet. The crew does the heavy work; you make the choices:
##
##   1. Set the ballast in the counterweight box (only while the arm is at rest).
##   2. Order the arm lowered: the crew winds it down, sets the trigger, lays the sling
##      and hooks the release ring by themselves in a few seconds.
##   3. Pick a stone at one of the piles; the crew sets it in the pouch.
##   4. Bend the prong to set the release, swing the frame with the levers to aim.
##   5. Stand clear and pull the trigger rope.
##
## The throw is computed by TrebuchetSim (real masses and lengths); the stone leaves the sling
## with the velocity the physics gives it, so range comes only from how it was set up.

signal fired(projectile: RigidBody3D)
signal message(text: String)

const SIM_FRAME := 1.0 / 120.0
const REST_THETA := PI / 2.0
const BALLAST_STEP := 1000.0
const BALLAST_MIN := 6000.0
const BALLAST_MAX := 30000.0
const PRONG_MIN := 0.0
const PRONG_MAX := 80.0
const DENSITY := 2500.0        # granite, kg/m^3
const STONE_MESH := preload("res://assets/models/rocks/stone_a_mesh.tres")
const LOWER_TIME := 2.5        # seconds for the crew to wind the arm down

# Geometry, matching tools/build_trebuchet.py (Godot local: forward is -Z, axle along X).
const H := 11.0
const L1 := 15.0
const L2 := 4.0
const SLING := 11.0
const TROUGH := 0.95
const WINCH := Vector3(0.0, 2.6, 7.0)
const TRIGGER := Vector3(0.0, 1.25, 11.7)
const PEG := Vector3(7.5, 1.0, 11.7)

enum Arm { REST, LOWERING, COCKED, FIRING }

var counterweight := 16000.0
var prong_deg := 38.0
var arm_state := Arm.REST
var wind := 0.0                # 0 at rest .. 1 wound fully down
var rope_on := false           # winch rope on the arm (while the crew winds it down)
var sling_laid := false        # the crew lays these when the arm is down
var stone := 0.0               # kg in the pouch
var ring_on := false
var busy := 0.0                # seconds left on a timed job (hoisting ballast)
var busy_job := ""
var shots := 0

var theta := REST_THETA
var phi := -PI / 2.0
var frames: Array = []
var frame_t := 0.0
var release := {}
var projectile_out := false
var settle_t := 0.0

@onready var model: Node3D = $Model
@onready var arm: Node3D = model.find_child("Arm", true, false)
@onready var cw: Node3D = model.find_child("Counterweight", true, false)
@onready var ballast: Node3D = model.find_child("Ballast", true, false)
@onready var winch: Node3D = model.find_child("Winch", true, false)
@onready var trigger: Node3D = model.find_child("Trigger", true, false)
@onready var prong: Node3D = model.find_child("Prong", true, false)
@onready var pouch: Node3D = model.find_child("Pouch", true, false)

var ropes := {}
var stone_mesh: MeshInstance3D
var stone_material: StandardMaterial3D
var creak: AudioStreamPlayer3D


func _ready() -> void:
	# Aiming aid: the predicted flight shows for a few seconds after any change to the throw.
	var preview := Node3D.new()
	preview.name = "TrajectoryPreview"
	preview.set_script(load("res://world/trajectory_preview.gd"))
	add_child.call_deferred(preview)
	add_to_group("trebuchet")
	var frame := model.find_child("Frame", true, false) as MeshInstance3D
	if frame:
		frame.create_trimesh_collision()
	# A photoscanned granite stone pulled towards a ball, with the volume of a unit-diameter sphere
	# (tools/build_rocks.py): scaled by 2r it is the stone of radius stone_radius(kg), as in the piles.
	stone_mesh = MeshInstance3D.new()
	stone_mesh.mesh = STONE_MESH
	stone_material = STONE_MESH.surface_get_material(0)
	stone_mesh.visible = false
	add_child(stone_mesh)
	for r in ["sling_a", "sling_b", "winch", "trigger"]:
		var mi := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.035 if r != "winch" else 0.05
		cyl.bottom_radius = cyl.top_radius
		cyl.height = 1.0
		cyl.radial_segments = 5
		cyl.rings = 1
		var m := StandardMaterial3D.new()
		m.albedo_color = Color(0.55, 0.45, 0.3) if r != "trigger" else Color(0.65, 0.58, 0.42)
		m.roughness = 1.0
		cyl.material = m
		mi.mesh = cyl
		add_child(mi)
		ropes[r] = mi
	creak = AudioStreamPlayer3D.new()
	var s := load("res://assets/sounds/creak.wav") as AudioStreamWAV
	if s:
		s.loop_mode = AudioStreamWAV.LOOP_FORWARD
		s.loop_end = int(s.get_length() * s.mix_rate)
	creak.stream = s
	creak.unit_size = 12.0
	creak.position = WINCH
	add_child(creak)
	_pose()


# ---------------------------------------------------------------- geometry helpers

func cocked_theta() -> float:
	return TrebuchetSim.cocked_theta(H, L1, TROUGH)


func plane_to_local(p: Vector2) -> Vector3:
	# Throwing plane (forward, up) about the axle -> this node's local space.
	return Vector3(0.0, H + p.y, -p.x)


func tip_local() -> Vector3:
	return plane_to_local(Vector2(cos(theta), sin(theta)) * L1)


func pouch_local() -> Vector3:
	if arm_state == Arm.FIRING:
		return plane_to_local(Vector2(cos(theta), sin(theta)) * L1 + Vector2(cos(phi), sin(phi)) * SLING)
	var tip := tip_local()
	if sling_laid:
		# Laid forward along the trough from the tip.
		return Vector3(0.0, TROUGH + 0.05, tip.z - SLING)
	# Hanging from the tip, lying on the ground if the sling is longer than the drop.
	var hang := Vector3(tip.x, maxf(tip.y - SLING, 0.25), tip.z)
	if tip.y - SLING < 0.25:
		hang.z -= sqrt(maxf(SLING * SLING - (tip.y - 0.25) * (tip.y - 0.25), 0.0)) * 0.8
	return hang


func stone_radius(kg: float) -> float:
	return pow(3.0 * kg / (4.0 * PI * DENSITY), 1.0 / 3.0)


func bearing_deg() -> float:
	var f := -global_transform.basis.z
	return fposmod(rad_to_deg(atan2(f.x, -f.z)), 360.0)


# ---------------------------------------------------------------- interaction
# Each point: id -> [local position, reach]. The player asks for the one in front of it.

func _points() -> Dictionary:
	var tip := tip_local()
	return {
		"ballast": [Vector3(-7.6, 1.0, -1.0), 2.6],
		"winch": [Vector3(0.0, 1.2, WINCH.z), 4.5],
		"prong": [tip + Vector3(0, 0.2, 0), 2.2],
		"lever_l": [Vector3(-3.4, 0.8, 9.2), 2.0],
		"lever_r": [Vector3(3.4, 0.8, 9.2), 2.0],
		"peg": [PEG, 2.2],
	}


func interaction_at(eye: Vector3, look: Vector3) -> Dictionary:
	if arm_state == Arm.FIRING:
		return {}
	var best := {}
	var best_score := -INF
	var pts := _points()
	for id in pts:
		var p: Vector3 = to_global(pts[id][0])
		var reach: float = pts[id][1]
		var to := p - eye
		var flat := Vector2(to.x, to.z).length()
		if flat > reach + 1.0 or absf(to.y) > 3.0:
			continue
		var facing := look.dot(to.normalized())
		if facing < 0.55:
			continue
		var score := facing - flat * 0.15
		if score > best_score:
			var prompt := prompt_for(id)
			if prompt != "":
				best_score = score
				best = {"id": id, "prompt": prompt}
	return best


func prompt_for(id: String) -> String:
	var at_rest := arm_state == Arm.REST
	match id:
		"ballast":
			if busy > 0.0:
				return "Crew hoisting a block… %d%%" % int(100.0 * (1.0 - busy / 3.0))
			if not at_rest:
				return "Ballast can only be changed with the arm at rest (counterweight down)"
			return "[R] Hoist a 1 t block into the counterweight box   [F] Take one out   (%s t)" % _t(counterweight)
		"winch":
			return _lower_prompt()
		"prong":
			if arm_state != Arm.COCKED:
				return ""
			return "[R/F] Bend prong (%d°): higher = earlier release" % int(prong_deg)
		"lever_l", "lever_r":
			return "[R] Lever the frame left   [F] Lever it right   (bearing %03d°)" % int(round(bearing_deg()))
		"peg":
			if arm_state == Arm.COCKED and stone > 0.0:
				return "[E] PULL THE TRIGGER ROPE"
			if arm_state == Arm.COCKED:
				return "Load a stone first (E at a stone pile)"
			return _lower_prompt()
	return ""


func _lower_prompt() -> String:
	match arm_state:
		Arm.REST:
			return "[E] Lower the arm"
		Arm.LOWERING:
			return "Crew winding the arm down… %d%%" % int(wind * 100.0)
	return ""


## Prompt for a stone pile of `kg` stones (the player asks while looking at one).
func pile_prompt(kg: float) -> String:
	if arm_state == Arm.FIRING:
		return ""
	if stone == kg:
		return "A %d kg stone is loaded" % int(kg)
	if stone > 0.0:
		return "[E] Swap the %d kg stone for a %d kg one" % [int(stone), int(kg)]
	return "[E] Load a %d kg stone" % int(kg)


func load_stone(kg: float) -> void:
	if arm_state == Arm.FIRING or stone == kg:
		return
	stone = kg
	_sound("thud", pouch_local())
	_say("Crew sets a %d kg stone in the pouch." % int(kg))


## The player pressed (or holds) a key at an interaction point.
## key: "E" pressed once, "R"/"F" held each frame (delta > 0) or pressed once (delta == 0).
func interact(id: String, key: String, delta: float, player: Node) -> void:
	match id:
		"ballast":
			if arm_state != Arm.REST or busy > 0.0 or delta > 0.0:
				return
			if key == "R" and counterweight < BALLAST_MAX:
				_start_job("add")
			elif key == "F" and counterweight > BALLAST_MIN:
				_start_job("remove")
		"winch":
			if key == "E":
				lower_arm()
		"prong":
			if arm_state == Arm.COCKED and (key == "R" or key == "F"):
				var step := (1.0 if key == "R" else -1.0) * (15.0 * delta if delta > 0.0 else 1.0)
				prong_deg = clampf(prong_deg + step, PRONG_MIN, PRONG_MAX)
		"lever_l", "lever_r":
			if (key == "R" or key == "F") and arm_state != Arm.FIRING:
				# A crowbar under the frame shifts it a little each heave.
				var rate := deg_to_rad(1.2) * (delta if delta > 0.0 else 0.4)
				rotate_y(rate if key == "R" else -rate)
		"peg":
			if key != "E":
				return
			if arm_state == Arm.REST:
				lower_arm()
			elif arm_state == Arm.COCKED and stone > 0.0:
				fire(player)


func lower_arm() -> void:
	if arm_state != Arm.REST or busy > 0.0:
		return
	arm_state = Arm.LOWERING
	rope_on = true
	wind = 0.0
	_sound("ratchet", WINCH)
	_say("Crew to the treadwheels: winding the arm down.")


func _start_job(job: String) -> void:
	busy = 3.0
	busy_job = job
	_sound("creak", Vector3(-7.6, 1.0, -1.0))


func _t(kg: float) -> String:
	return ("%d" % int(kg / 1000.0)) if fmod(kg, 1000.0) == 0.0 else ("%.1f" % (kg / 1000.0))


## How far along the drill is, for the HUD.
func next_step() -> String:
	match arm_state:
		Arm.REST:
			return "Lower the arm (E at the winch or the trigger peg)"
		Arm.LOWERING:
			return "Crew winding the arm down (%d%%)" % int(wind * 100.0)
		Arm.COCKED:
			if stone == 0.0:
				return "Pick a stone (E at a stone pile)"
			return "Aim with the levers, stand clear, pull the trigger rope (peg, right)"
		Arm.FIRING:
			return "Loosed!"
	return ""


func arm_text() -> String:
	return ["At rest", "Lowering %d%%" % int(wind * 100.0), "COCKED", "Throwing"][arm_state]


# ---------------------------------------------------------------- lowering

func _lower(delta: float) -> void:
	var before := wind
	wind = minf(1.0, wind + delta / LOWER_TIME)
	winch.rotation.x -= delta * 3.0
	if int(before * 12.0) != int(wind * 12.0):
		_sound("ratchet", WINCH, -8.0)
	if not creak.playing:
		creak.play()
	_creak_t = 0.3
	if wind >= 1.0:
		# Trigger hooked, rope cast off, sling laid, ring on the prong: ready to throw.
		arm_state = Arm.COCKED
		rope_on = false
		sling_laid = true
		ring_on = true
		_sound("latch", TRIGGER)
		_say("The arm is down and the trigger set." + ("" if stone > 0.0 else " Pick a stone."))


var _creak_t := 0.0


# ---------------------------------------------------------------- firing

func fire(player: Node) -> void:
	# Anyone standing in the frame when the counterweight falls is crushed.
	if player:
		var p := to_local(player.global_position)
		if (absf(p.x) < 2.4 and absf(p.z) < 6.5) or (absf(p.x) < 1.2 and p.z > 6.0 and p.z < 13.0):
			player.call_deferred("crushed")
	var sim := TrebuchetSim.new()
	sim.counterweight = counterweight
	sim.stone = stone if sling_laid else 0.0
	sim.release_deg = prong_deg
	sim.hooked = ring_on
	sim.trough_height = TROUGH
	var out := sim.run(9.0, SIM_FRAME)
	frames = out["frames"]
	release = out["release"]
	frame_t = 0.0
	projectile_out = false
	arm_state = Arm.FIRING
	shots += 1
	trigger.rotation.x = -1.2
	_sound("release", Vector3(0, 2, 0), 4.0)


## Where and how fast a stone of `kg` would leave the sling with the current ballast, prong and
## bearing (world space): {"pos", "vel", "kg"}, or {} if it wouldn't be thrown.
func predict_launch(kg: float) -> Dictionary:
	var sim := TrebuchetSim.new()
	sim.counterweight = counterweight
	sim.stone = kg
	sim.release_deg = prong_deg
	sim.hooked = true
	sim.trough_height = TROUGH
	var rel := sim.run_to_release()
	if rel.is_empty():
		return {}
	var pos: Vector2 = rel["pos"]
	var vel: Vector2 = rel["vel"]
	return {"pos": to_global(plane_to_local(pos)), "vel": global_transform.basis * Vector3(0.0, vel.y, -vel.x), "kg": kg}


func _launch() -> void:
	projectile_out = true
	var kg := stone
	stone = 0.0
	if release.is_empty() or kg <= 0.0:
		return
	var pos: Vector2 = release["pos"]
	var vel: Vector2 = release["vel"]
	var body := RigidBody3D.new()
	body.set_script(load("res://world/projectile.gd"))
	body.mass = kg
	var r := stone_radius(kg)
	var shape := CollisionShape3D.new()
	var sphere := SphereShape3D.new()
	sphere.radius = r
	shape.shape = sphere
	body.add_child(shape)
	# The collision stays a sphere of radius r (rolls and bounces true); the mesh is the same stone the
	# crew loaded, scaled to that ball's size, so what you see matches what flies.
	var mi := MeshInstance3D.new()
	mi.mesh = STONE_MESH
	mi.scale = Vector3.ONE * 2.0 * r
	body.add_child(mi)
	get_tree().current_scene.add_child(body)
	body.global_position = to_global(plane_to_local(pos))
	var v_local := Vector3(0.0, vel.y, -vel.x)
	body.linear_velocity = global_transform.basis * v_local
	body.angular_velocity = global_transform.basis.x * (-vel.length() / r * 0.2)
	body.set("launched_from", global_position)
	body.set("launch_basis", global_transform.basis)
	_sound("whoosh", plane_to_local(pos), -2.0)
	fired.emit(body)


func _finish_throw() -> void:
	arm_state = Arm.REST
	theta = REST_THETA
	phi = -PI / 2.0
	wind = 0.0
	sling_laid = false
	ring_on = false
	stone = 0.0
	trigger.rotation.x = 0.0
	frames = []


# ---------------------------------------------------------------- per frame

func _process(delta: float) -> void:
	if busy > 0.0:
		busy -= delta
		if busy <= 0.0:
			busy = 0.0
			counterweight += BALLAST_STEP if busy_job == "add" else -BALLAST_STEP
			_sound("thud", Vector3(0, 4, 0))
			_say("Counterweight now %s t." % _t(counterweight))
	if _creak_t > 0.0:
		_creak_t -= delta
		if _creak_t <= 0.0:
			creak.stop()

	if arm_state == Arm.FIRING and not frames.is_empty():
		frame_t += delta
		var i := mini(int(frame_t / SIM_FRAME), frames.size() - 1)
		var f: Array = frames[i]
		theta = f[1]
		phi = f[2]
		if f[3] and not projectile_out:
			_launch()
		if i >= frames.size() - 1:
			# The physics has had 9 s; ease the last of the swing to rest.
			settle_t += delta
			theta = lerp_angle(theta, REST_THETA, minf(1.0, settle_t * 0.6))
			phi = lerp_angle(phi, -PI / 2.0, minf(1.0, settle_t * 0.6))
			if settle_t > 2.5:
				settle_t = 0.0
				_finish_throw()
	elif arm_state != Arm.FIRING:
		if arm_state == Arm.LOWERING:
			_lower(delta)
		# Ease in and out, like a crew taking up the strain and then holding it.
		theta = lerpf(REST_THETA, cocked_theta(), smoothstep(0.0, 1.0, wind))
	_pose()


func _pose() -> void:
	if arm == null:
		return
	arm.rotation = Vector3(theta, 0.0, 0.0)
	# The counterweight box hangs from its pin, always upright.
	cw.position = arm.position + Vector3(0.0, -L2 * sin(theta), L2 * cos(theta))
	cw.rotation = Vector3.ZERO
	var fill := clampf(counterweight / BALLAST_MAX, 0.12, 1.0)
	ballast.scale = Vector3(1.0, fill, 1.0)
	prong.rotation.x = deg_to_rad(prong_deg - 38.0) * 0.6

	var tip := tip_local()
	var pp := pouch_local()
	pouch.position = pp
	pouch.rotation = Vector3.ZERO
	var showing := stone > 0.0 and (arm_state != Arm.FIRING or not projectile_out)
	stone_mesh.visible = showing
	if showing:
		var r := stone_radius(stone)
		stone_mesh.scale = Vector3.ONE * r * 2.0
		stone_mesh.position = pp + Vector3(0, r * 0.6, 0)
	# Sling cords: the fixed one from the tip, the other from the ring on the prong (or loose).
	var ring := to_local(prong.global_position) if (ring_on or arm_state != Arm.FIRING) else pp + (tip - pp) * 0.4
	_rope("sling_a", tip, pp)
	_rope("sling_b", ring if ring_on else tip + Vector3(0.15, 0, 0), pp)
	ropes["winch"].visible = rope_on
	if rope_on:
		_rope("winch", WINCH + Vector3(0, 0.55, 0), tip)
	_rope("trigger", TRIGGER + Vector3(0, 0.3, 0), PEG + Vector3(0, 0.3, 0))


func _rope(key: String, a: Vector3, b: Vector3) -> void:
	var mi: MeshInstance3D = ropes[key]
	var d := b - a
	var length := d.length()
	if length < 0.01:
		mi.visible = false
		return
	mi.visible = true
	var y := d / length
	var x := y.cross(Vector3.FORWARD if absf(y.dot(Vector3.FORWARD)) < 0.9 else Vector3.RIGHT).normalized()
	var z := x.cross(y)
	mi.transform = Transform3D(Basis(x, y * length, z), (a + b) / 2.0)


func _say(text: String) -> void:
	message.emit(text)


func _sound(name: String, local_pos: Vector3, db := 0.0) -> void:
	var game := get_tree().get_first_node_in_group("siege_game")
	if game:
		game.play_sound(name, to_global(local_pos), db)
