extends Node3D
## A crusader of the siege camp (assets/models/camp/soldier.glb, sculpted in tools/crusader/ (s1_body … s6_game)):
## a skinned humanoid whose bones are animated here, procedurally. Modes:
##   "patrol" walks a loop of waypoints, keeping to the ground;
##   "guard"  stands at ease facing `face`: breathes, shifts his weight, looks about;
##   "wheel"  stands in the trebuchet's second treadwheel and walks it whenever it turns.
## The walk: hips bob and sway, thighs swing with the knees flexing through the swing, the ankles
## keep the sabatons flat and push off at the toe; the arms counter-swing; the right hand keeps the
## spear upright whatever the elbow does. Model frame: +X his left, +Y up, +Z forward.

@export var mode := "guard"
@export var speed := 1.35
@export var waypoints: Array = []
@export var face := 0.0

const STRIDE := 1.37          # metres per full gait cycle (two steps)
const ANIMATE_RANGE := 120.0  # beyond this from the camera the pose is left as it is

var _i := 0
var _phase := 0.0
var _t := 0.0
var _gait := 0.0              # 0 standing .. 1 walking, eased
var _look := 0.0
var _look_target := 0.0
var _look_timer := 0.0
var _treb: Node3D
var _skel: Skeleton3D
var _bones := {}              # name -> [index, rest rotation, global rest rotation, rest origin]


func _ready() -> void:
	_phase = randf() * TAU
	_t = randf() * 100.0
	_treb = get_tree().get_first_node_in_group("trebuchet")
	if mode == "guard" or mode == "wheel":
		rotation.y = face
	var found := find_children("*", "Skeleton3D", true, false)
	if found.is_empty():
		return
	_skel = found[0]
	for i in _skel.get_bone_count():
		var rest := _skel.get_bone_rest(i)
		_bones[_skel.get_bone_name(i)] = [i, rest.basis.get_rotation_quaternion(),
				_skel.get_bone_global_rest(i).basis.get_rotation_quaternion(), rest.origin]


## Pose a bone by rotations about the model's axes: pitch (X),
## yaw (Y) and roll (Z), applied on top of its rest pose. A positive pitch moves the end of a
## down-pointing bone (legs, arms) backward and of an up-pointing one (spine, head) forward.
func _rot(bone: String, pitch: float, yaw := 0.0, roll := 0.0) -> void:
	var b = _bones.get(bone)
	if b == null:
		return
	var g: Quaternion = b[2]
	var r := Quaternion(Vector3.UP, yaw) * Quaternion(Vector3.RIGHT, pitch) * Quaternion(Vector3.BACK, roll)
	_skel.set_bone_pose_rotation(b[0], (b[1] as Quaternion) * (g.inverse() * r * g))


func _hips_offset(v: Vector3) -> void:
	var b = _bones.get("Hips")
	if b:
		_skel.set_bone_pose_position(b[0], (b[3] as Vector3) + v)


func _ground(p: Vector3) -> float:
	var space := get_world_3d().direct_space_state
	var q := PhysicsRayQueryParameters3D.create(p + Vector3.UP * 40.0, p + Vector3.DOWN * 40.0, 1)
	var hit := space.intersect_ray(q)
	return hit["position"].y if hit else p.y


func _physics_process(delta: float) -> void:
	_t += delta
	var walking := false
	match mode:
		"patrol":
			if not waypoints.is_empty():
				var to: Vector3 = waypoints[_i] - global_position
				to.y = 0.0
				if to.length() < 0.6:
					_i = (_i + 1) % waypoints.size()
				else:
					var dir := to.normalized()
					global_position += dir * speed * _gait * delta
					global_position.y = _ground(global_position)
					rotation.y = lerp_angle(rotation.y, atan2(dir.x, dir.z), clampf(delta * 4.0, 0.0, 1.0))
					walking = true
		"wheel":
			walking = _treb != null and float(_treb.get("_creak_t")) > 0.0
		_:
			rotation.y = face + sin(_t * 0.11) * 0.1
	_gait = move_toward(_gait, 1.0 if walking else 0.0, delta * 2.5)
	if walking:
		_phase = fmod(_phase + delta * TAU * speed / STRIDE, TAU)
	if _skel == null:
		return
	var cam := get_viewport().get_camera_3d()
	if cam and cam.global_position.distance_to(global_position) > ANIMATE_RANGE:
		return
	_animate(delta)


func _animate(delta: float) -> void:
	var w := _gait
	var still := 1.0 - w
	var p := _phase
	# head: a slow look around while standing, mostly eyes front while walking
	_look_timer -= delta
	if _look_timer <= 0.0:
		_look_timer = randf_range(2.5, 6.0)
		_look_target = randf_range(-0.7, 0.7) if randf() < 0.7 else 0.0
	_look = lerpf(_look, _look_target * (1.0 - 0.8 * w), clampf(delta * 1.5, 0.0, 1.0))
	# standing: breathing, weight shifting from foot to foot
	var breath := sin(_t * 1.5)
	var shift := sin(_t * 0.31) * still

	# legs: the left leads at phase p, the right half a cycle later. Forward swing = negative pitch.
	for side in ["L", "R"]:
		var ph := p if side == "L" else p + PI
		var thigh := 0.42 * sin(ph) * w                                   # + = knee forward
		var knee := (0.1 + 0.75 * pow(maxf(0.0, cos(ph + 0.35)), 2.0)) * w  # flex, most in the swing
		var toe_off := 0.35 * pow(maxf(0.0, -sin(ph - 0.4)), 3.0) * w
		var soft := (0.06 + (0.05 if side == "L" else -0.05) * shift) * still  # relaxed knee at ease
		_rot("Thigh." + side, -thigh - soft * 0.5)
		_rot("Shin." + side, knee + soft)
		# the shin's pitch is (knee - thigh); the ankle cancels it to keep the foot level
		_rot("Foot." + side, thigh - knee - soft * 0.5 + toe_off)   # + tips the toe down: push-off

	# pelvis and spine: bob twice a cycle, sway and counter-twist
	var bob := (-0.022 * cos(2.0 * p) - 0.012) * w - 0.01 * still
	_hips_offset(Vector3(0.012 * shift, bob, 0.0))
	_rot("Hips", 0.03 * w, 0.08 * sin(p) * w, 0.035 * cos(p) * w + 0.025 * shift)
	_rot("Spine", 0.02 * w - 0.01 * breath * still, -0.06 * sin(p) * w, -0.02 * cos(p) * w)
	_rot("Chest", -0.015 * breath, -0.04 * sin(p) * w + 0.08 * _look, -0.015 * shift)
	_rot("Neck", 0.02 * w, _look * 0.35)
	_rot("Head", -0.02 * sin(2.0 * p) * w + 0.03, _look * 0.6)

	# arms: the left swings against the left leg; the right carries the spear upright
	var swing_l := 0.32 * sin(p) * w                     # + = hand back (left leg forward)
	_rot("UpperArm.L", swing_l + 0.03, 0.0, 0.06)
	_rot("ForeArm.L", -(0.2 + 0.25 * maxf(0.0, -swing_l)) * w - 0.12 * still)
	var up_r := 0.18 + 0.08 * sin(p) * w                 # shoulder forward
	var el_r := 0.55 + 0.04 * breath * still             # elbow bent, spear held at the side
	_rot("UpperArm.R", -up_r, 0.0, -0.05)
	_rot("ForeArm.R", -el_r)
	_rot("Hand.R", up_r + el_r)                          # cancel the arm: the spear stays upright
