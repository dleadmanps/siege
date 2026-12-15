extends Node3D
## Spins the "Wheel" part of the water wheel model around its axle (local X).

@export var rpm := 5.0

var _wheel: Node3D

func _ready() -> void:
	_wheel = find_child("Wheel", true, false) as Node3D

func _process(delta: float) -> void:
	if _wheel:
		# Positive X rotation moves the bottom paddles downstream (-Z), with the current.
		_wheel.rotate_x(TAU * rpm / 60.0 * delta)
