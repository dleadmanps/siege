extends RigidBody3D
## A thrown stone: air drag on a sphere, and impacts that break buildings. While the camera follows
## it, A / D steer it left and right.
##
## Each physics step it looks one step ahead along its path. If a building chunk is in the way
## it hands its kinetic energy to that building first (which knocks the chunks loose), so it then
## ploughs on through the wreckage with what energy is left, instead of bouncing off a wall.

const AIR := 1.225
const CD := 0.47
const STEER_ACCEL := 1.2      # m/s^2 sideways while the player guides the stone (A / D): ~45 m over a full flight

var launched_from := Vector3.ZERO
var launch_basis := Basis()
var first_impact := true
var age := 0.0
var _k := 0.0


func _ready() -> void:
	continuous_cd = true
	contact_monitor = true
	max_contacts_reported = 4
	can_sleep = true
	collision_layer = 4
	collision_mask = 1 | 2
	# Only the real drag below slows it; not Godot's default damping on top.
	linear_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	linear_damp = 0.0
	angular_damp_mode = RigidBody3D.DAMP_MODE_REPLACE
	angular_damp = 0.05
	var r := pow(3.0 * mass / (4.0 * PI * 2500.0), 1.0 / 3.0)
	_k = 0.5 * AIR * CD * PI * r * r
	physics_material_override = PhysicsMaterial.new()
	physics_material_override.bounce = 0.15
	physics_material_override.friction = 0.9
	add_to_group("projectile")


func _integrate_forces(state: PhysicsDirectBodyState3D) -> void:
	var v := state.linear_velocity
	state.apply_central_force(-_k * v.length() * v)
	# Guided by the player while the camera rides along with it, until it first strikes something:
	# A / D push it left / right of its line of flight.
	if first_impact and _steering():
		var steer := 0.0
		if Input.is_physical_key_pressed(KEY_A):
			steer -= 1.0
		if Input.is_physical_key_pressed(KEY_D):
			steer += 1.0
		var right := v.cross(Vector3.UP)
		if steer != 0.0 and right.length() > 0.1:
			state.apply_central_force(right.normalized() * steer * STEER_ACCEL * mass)


func _steering() -> bool:
	var game := get_tree().get_first_node_in_group("siege_game")
	return game != null and game.get("follow") == self and game.follow_cam.current


func _physics_process(delta: float) -> void:
	age += delta
	if age > 40.0:
		queue_free()
		return
	var v := linear_velocity
	var speed := v.length()
	if speed < 2.0:
		return
	var space := get_world_3d().direct_space_state
	var q := PhysicsRayQueryParameters3D.create(global_position, global_position + v * delta * 2.0 + v.normalized() * 0.4)
	q.exclude = [get_rid()]
	q.collision_mask = 1 | 2
	var hit := space.intersect_ray(q)
	if hit.is_empty():
		return
	var energy := 0.5 * mass * speed * speed
	var game := get_tree().get_first_node_in_group("siege_game")
	var collider: Object = hit["collider"]
	var building: Node = null
	if collider is Node and (collider as Node).has_meta("building"):
		building = (collider as Node).get_meta("building")
	if building and building.has_method("impact"):
		var used: float = building.impact(hit["position"], v, energy, mass)
		# What the wreckage soaked up comes off the stone's speed.
		var left := maxf(energy - used, energy * 0.15)
		linear_velocity = v * sqrt(left / energy)
		if game:
			game.on_impact(self, hit["position"], "building", building, used)
	elif first_impact and speed > 8.0:
		var kind := "water" if hit["position"].y < 9.4 else "ground"
		if game:
			game.on_impact(self, hit["position"], kind, null, energy)
	if speed > 8.0:
		first_impact = false
