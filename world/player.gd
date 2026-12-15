extends CharacterBody3D
## First-person siege engineer.
## Mouse looks, WASD walks, Shift runs, Space jumps. E uses what you look at; R / F adjust it
## (hold to keep adjusting); E at a stone pile loads that stone. Right mouse raises the spyglass.
## The camera follows each thrown stone; C cuts back early (or rides along again).
## Esc frees the mouse; click to capture it again.

@export var walk_speed := 4.5
@export var sprint_speed := 8.0
@export var jump_velocity := 4.8
@export var mouse_sensitivity := 0.0022
@export var acceleration := 12.0

@onready var head: Node3D = $Head
@onready var cam: Camera3D = $Head/Camera3D
var gravity: float = ProjectSettings.get_setting("physics/3d/default_gravity")

var prompt := ""
var spyglass := false
var _target := {}
var _keys := {}
var _hold := {}
var _spawn: Transform3D
var _dead := 0.0
var _settle := 0.4               # ignore the jump in mouse motion when the cursor is first captured


func _ready() -> void:
	add_to_group("player")
	Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	_spawn = global_transform


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED and _settle <= 0.0:
		var s := mouse_sensitivity * (0.2 if spyglass else 1.0)
		rotate_y(-event.relative.x * s)
		head.rotation.x = clampf(head.rotation.x - event.relative.y * s, -1.45, 1.45)
	elif event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		if Input.mouse_mode != Input.MOUSE_MODE_CAPTURED:
			_settle = 0.15
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	elif event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE


func _pressed(key: Key) -> bool:
	var down := Input.is_physical_key_pressed(key)
	var was: bool = _keys.get(key, false)
	_keys[key] = down
	return down and not was


func _physics_process(delta: float) -> void:
	_settle = maxf(_settle - delta, 0.0)
	if _dead > 0.0:
		_dead -= delta
		if _dead <= 0.0:
			global_transform = _spawn
			velocity = Vector3.ZERO
		return

	spyglass = Input.is_mouse_button_pressed(MOUSE_BUTTON_RIGHT)
	cam.fov = lerpf(cam.fov, 12.0 if spyglass else 75.0, clampf(delta * 10.0, 0.0, 1.0))

	var game := get_tree().get_first_node_in_group("siege_game")
	if _pressed(KEY_C) and game:
		game.toggle_follow()

	_interact(delta)

	if not is_on_floor():
		velocity.y -= gravity * delta
	elif Input.is_physical_key_pressed(KEY_SPACE):
		velocity.y = jump_velocity

	var input := Vector2.ZERO
	if Input.is_physical_key_pressed(KEY_W): input.y -= 1.0
	if Input.is_physical_key_pressed(KEY_S): input.y += 1.0
	if Input.is_physical_key_pressed(KEY_A): input.x -= 1.0
	if Input.is_physical_key_pressed(KEY_D): input.x += 1.0
	if not cam.current:
		input = Vector2.ZERO          # watching a stone: A / D steer it instead (projectile.gd)
	var dir := (transform.basis * Vector3(input.x, 0.0, input.y)).normalized()
	var speed := sprint_speed if Input.is_physical_key_pressed(KEY_SHIFT) else walk_speed
	var target := dir * speed
	var blend := clampf(acceleration * delta, 0.0, 1.0)
	velocity.x = lerpf(velocity.x, target.x, blend)
	velocity.z = lerpf(velocity.z, target.z, blend)
	move_and_slide()


# ---------------------------------------------------------------- using things

func _interact(delta: float) -> void:
	var eye := cam.global_position
	var look := -cam.global_transform.basis.z
	_target = {}
	var treb := get_tree().get_first_node_in_group("trebuchet")
	if treb:
		_target = treb.interaction_at(eye, look)
	# Stone piles: pick one and the crew loads it.
	if _target.is_empty() and treb:
		for pile in get_tree().get_nodes_in_group("ammo_pile"):
			var to: Vector3 = pile.global_position + Vector3(0, 0.6, 0) - eye
			if Vector2(to.x, to.z).length() < 3.2 and look.dot(to.normalized()) > 0.6:
				var text: String = treb.pile_prompt(pile.get_meta("kg"))
				if text != "":
					_target = {"id": "pile", "pile": pile, "prompt": text}
				break
	prompt = _target.get("prompt", "")
	if _target.is_empty():
		return
	var id: String = _target["id"]
	if _pressed(KEY_E):
		if id == "pile":
			treb.load_stone(_target["pile"].get_meta("kg"))
		else:
			treb.interact(id, "E", 0.0, self)
	for k in [[KEY_R, "R"], [KEY_F, "F"]]:
		var key: Key = k[0]
		if _pressed(key):
			_hold[key] = 0.0
			treb.interact(id, k[1], 0.0, self)
		elif Input.is_physical_key_pressed(key):
			_hold[key] = _hold.get(key, 0.0) + delta
			if _hold[key] > 0.3:
				treb.interact(id, k[1], delta, self)


func crushed() -> void:
	_dead = 3.0
	var game := get_tree().get_first_node_in_group("siege_game")
	if game:
		game.say("You stood in the frame as the counterweight fell. Crushed. (Stand clear at the trigger peg.)")
