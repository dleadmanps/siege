class_name TrebuchetSim
extends RefCounted
## Planar dynamics of a counterweight trebuchet with a sling, integrated with RK4.
##
## Generalised coordinates: arm angle theta and absolute sling angle phi, both measured in the
## throwing plane from the forward horizontal toward up, about the axle. The throwing (long) arm
## points along (cos theta, sin theta); the counterweight hangs from the short end, treated as a
## point mass on its pin. The stone rides the trough (a stiff ground contact with friction) until
## the sling lifts it, and leaves the sling when the sling has swung to `release_deg` relative to
## the arm (set by bending the release prong). After release the same equations carry on with the
## empty pouch so the arm and sling keep swinging, with damping in the axle until it settles.

const G := 9.81

var axle_height := 11.0
var long_arm := 15.0
var short_arm := 4.0
var sling := 11.0
var arm_mass := 3000.0
var arm_inertia := 0.0       # about the axle, set in _init
var arm_com := 0.0           # metres from the axle toward the long end
var trough_height := 0.95    # above the ground
var pouch_mass := 3.0
var axle_damping := 0.0      # N·m·s, raised after release so the swinging dies away

var counterweight := 16000.0
var stone := 120.0
var release_deg := 38.0
var hooked := true           # release ring on the prong; if not, the stone never leaves the sling's loop... it slips off at once

# State
var theta := 0.0
var phi := 0.0
var w := 0.0
var v := 0.0
var t := 0.0
var released := false
var mass := 0.0              # what the sling carries now (stone, then the empty pouch)


func _init() -> void:
	var length := long_arm + short_arm
	arm_com = (long_arm - short_arm) / 2.0
	arm_inertia = arm_mass * (length * length / 12.0 + arm_com * arm_com)


static func cocked_theta(axle_h: float, long: float, trough: float) -> float:
	# Arm angle with the long end down at the back, its tip at trough height.
	return PI + asin((axle_h - trough) / long)


func start() -> void:
	theta = cocked_theta(axle_height, long_arm, trough_height)
	phi = 0.0                 # sling laid forward along the trough
	w = 0.0
	v = 0.0
	t = 0.0
	released = false
	mass = stone if stone > 0.0 else pouch_mass
	axle_damping = 2.0e4


func tip() -> Vector2:
	return Vector2(cos(theta), sin(theta)) * long_arm


func pouch() -> Vector2:
	return tip() + Vector2(cos(phi), sin(phi)) * sling


func pouch_velocity() -> Vector2:
	return Vector2(-sin(theta), cos(theta)) * long_arm * w + Vector2(-sin(phi), cos(phi)) * sling * v


func relative_deg() -> float:
	# Sling angle relative to the arm, wrapped to -180..180.
	return rad_to_deg(wrapf(phi - theta, -PI, PI))


func _accel(th: float, ph: float, wt: float, vp: float) -> Vector2:
	var m := mass
	var p := Vector2(cos(th), sin(th)) * long_arm + Vector2(cos(ph), sin(ph)) * sling
	var pv := Vector2(-sin(th), cos(th)) * long_arm * wt + Vector2(-sin(ph), cos(ph)) * sling * vp
	# Trough contact: stiff spring and damper on the stone, plus sliding friction.
	var f := Vector2.ZERO
	var pen := (trough_height - axle_height) - p.y
	if pen > 0.0 and not released:
		f.y = m * 4.0e4 * pen - (m * 400.0 * pv.y if pv.y < 0.0 else 0.0)
		if absf(pv.x) > 0.01:
			f.x = -0.3 * f.y * signf(pv.x)
	elif pen > 0.0:
		f.y = m * 4.0e4 * pen - m * 60.0 * pv.y
		f.x = -m * 20.0 * pv.x
	var m11 := arm_inertia + counterweight * short_arm * short_arm + m * long_arm * long_arm
	var m12 := m * long_arm * sling * cos(th - ph)
	var m22 := m * sling * sling
	var s := sin(th - ph)
	var q_t := f.dot(Vector2(-sin(th), cos(th)) * long_arm) - axle_damping * wt
	var q_p := f.dot(Vector2(-sin(ph), cos(ph)) * sling)
	var r1 := q_t - m * long_arm * sling * s * vp * vp - G * cos(th) * (arm_mass * arm_com - counterweight * short_arm + m * long_arm)
	var r2 := q_p + m * long_arm * sling * s * wt * wt - G * m * sling * cos(ph)
	var det := m11 * m22 - m12 * m12
	return Vector2((r1 * m22 - m12 * r2) / det, (m11 * r2 - m12 * r1) / det)


func step(dt: float) -> void:
	var k1a := _accel(theta, phi, w, v)
	var k2a := _accel(theta + dt / 2 * w, phi + dt / 2 * v, w + dt / 2 * k1a.x, v + dt / 2 * k1a.y)
	var w2 := w + dt / 2 * k1a.x
	var v2 := v + dt / 2 * k1a.y
	var k3a := _accel(theta + dt / 2 * w2, phi + dt / 2 * v2, w + dt / 2 * k2a.x, v + dt / 2 * k2a.y)
	var w3 := w + dt / 2 * k2a.x
	var v3 := v + dt / 2 * k2a.y
	var k4a := _accel(theta + dt * w3, phi + dt * v3, w + dt * k3a.x, v + dt * k3a.y)
	var w4 := w + dt * k3a.x
	var v4 := v + dt * k3a.y
	theta += dt / 6.0 * (w + 2.0 * w2 + 2.0 * w3 + w4)
	phi += dt / 6.0 * (v + 2.0 * v2 + 2.0 * v3 + v4)
	w += dt / 6.0 * (k1a.x + 2.0 * k2a.x + 2.0 * k3a.x + k4a.x)
	v += dt / 6.0 * (k1a.y + 2.0 * k2a.y + 2.0 * k3a.y + k4a.y)
	t += dt
	# The arm's long end must not dig into the ground in front: the frame's buffer stops it.
	var floor_theta := -asin(clampf((axle_height - 1.0) / long_arm, -1.0, 1.0))
	if theta < floor_theta and w < 0.0:
		theta = floor_theta
		w = -w * 0.25


## Runs the throw. Returns {frames: [[t, theta, phi]...] every `frame_dt`, release: {...} or {}}.
## `release` holds the stone's position (relative to the axle) and velocity in the throwing plane.
## Only the release point and velocity, without recording frames: for the aiming preview.
## Same step size and release rule as run(), so the preview matches the real throw.
func run_to_release(max_t := 4.5) -> Dictionary:
	start()
	var dt := 2.0e-4
	while t < max_t:
		step(dt)
		if t > 0.05:
			var lets_go := relative_deg() <= release_deg and v < 0.0
			if not hooked:
				lets_go = pouch().y > trough_height - axle_height + 0.3
			if lets_go or t > 4.0:
				return {"t": t, "pos": pouch(), "vel": pouch_velocity()} if stone > 0.0 else {}
	return {}


func run(duration: float, frame_dt: float) -> Dictionary:
	start()
	var frames: Array = []
	var release := {}
	var dt := 2.0e-4
	var next_frame := 0.0
	while t < duration:
		if t >= next_frame:
			frames.append([t, theta, phi, released])
			next_frame += frame_dt
		step(dt)
		if not released and t > 0.05:
			# Without its ring on the prong the sling opens as soon as it lifts the stone.
			var lets_go := relative_deg() <= release_deg and v < 0.0
			if not hooked:
				lets_go = pouch().y > trough_height - axle_height + 0.3
			if lets_go or t > 4.0:
				released = true
				if stone > 0.0:
					release = {"t": t, "pos": pouch(), "vel": pouch_velocity()}
				mass = pouch_mass
				# Friction in the axle and the frame's buffers bring the arm to rest.
				axle_damping = 6.0e5
	return {"frames": frames, "release": release}
