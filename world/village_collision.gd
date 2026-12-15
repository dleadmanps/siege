extends Node3D
## Gives the bridge and the fences solid collision when the game starts.
## (Buildings make their own collision out of their chunks: see destructible.gd.)

func _ready() -> void:
	for child in get_children():
		if child.is_in_group("destructible"):
			continue
		for mesh in child.find_children("*", "MeshInstance3D", true, false):
			(mesh as MeshInstance3D).create_trimesh_collision()
	var wheel := get_parent().get_node_or_null("WaterWheel")
	if wheel:
		# The wheel's frame is solid; the turning wheel itself is left free.
		var supports := wheel.find_child("Supports", true, false) as MeshInstance3D
		if supports:
			supports.create_trimesh_collision()
