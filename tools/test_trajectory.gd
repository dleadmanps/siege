extends SceneTree
## Headless test of the aiming aids:
##   1. turning the trebuchet shows the predicted path, which ends where a real throw lands;
##   2. holding D while the camera follows a stone steers it to the right of an unsteered one.
## Run: godot --headless --path . --script res://tools/test_trajectory.gd

var scene: Node
var t: Node3D
var p: Node3D
var game: Node


func _initialize() -> void:
	scene = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 30:
		await process_frame
	t = scene.find_child("Trebuchet", true, false)
	p = scene.find_child("Player", true, false)
	game = scene.find_child("SiegeGame", true, false)
	var preview: Node3D = t.find_child("TrajectoryPreview", false, false)

	# 1. A change to the aim brings the preview up with an impact point.
	t.load_stone(120.0)
	t.rotate_y(deg_to_rad(2.0))
	for i in 20:
		await process_frame
	print("TEST preview visible after aiming: ", preview.visible, " hit=", preview._hit,
			" points=", preview._points.size())
	var predicted: Vector3 = preview._impact
	var straight := await _throw(0.0)
	print("TEST predicted impact %s, real landing %s: %.1f m apart" % [predicted, straight,
			Vector2(predicted.x - straight.x, predicted.z - straight.z).length()])
	for i in 200:
		await process_frame
	print("TEST preview hidden again: ", not preview.visible)

	# 2. Same throw, holding D while following the stone.
	var steered := await _throw(1.0)
	var fwd := -t.global_transform.basis.z
	var right := fwd.cross(Vector3.UP).normalized()
	var off := (steered - straight).dot(right)
	print("TEST steering right moved the landing %.1f m to the right" % off)
	quit()


func _throw(steer: float) -> Vector3:
	t.load_stone(120.0)
	t.interact("winch", "E", 0.0, p)
	var t0 := Time.get_ticks_msec()
	while t.arm_state != t.Arm.COCKED and Time.get_ticks_msec() - t0 < 10000:
		await process_frame
	p.global_position = t.to_global(t.PEG + Vector3(0.5, 0.5, 0.5))
	var fired: Array = []
	var cb := func(s): fired.append(s)
	t.fired.connect(cb)
	t.interact("peg", "E", 0.0, p)
	var landed := Vector3.ZERO
	var key := InputEventKey.new()
	key.physical_keycode = KEY_D
	for i in 60 * 22:
		await physics_frame
		if fired.size() > 0 and is_instance_valid(fired[0]):
			var s: RigidBody3D = fired[0]
			if steer != 0.0 and landed == Vector3.ZERO:
				key.pressed = true
				Input.parse_input_event(key)
			if s.get_meta("reported", false) and landed == Vector3.ZERO:
				landed = s.global_position
				key.pressed = false
				Input.parse_input_event(key)
	t.fired.disconnect(cb)
	while t.arm_state != t.Arm.REST:
		await process_frame
	return landed
