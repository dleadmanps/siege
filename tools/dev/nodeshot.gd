extends SceneTree
## args: out.png node_name  side(+1/-1 along local z)  distance  eye_h  look_h  [sideways]
func _initialize() -> void:
	var a := OS.get_cmdline_user_args()
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 3:
		await process_frame
	var n: Node3D = scene.find_child(a[1], true, false)
	var aabb := AABB()
	var first := true
	for mi in n.find_children("*", "MeshInstance3D", true, false):
		var b: AABB = mi.global_transform * mi.get_aabb()
		aabb = b if first else aabb.merge(b)
		first = false
	var c := aabb.get_center()
	var fwd := n.global_transform.basis.z.normalized() * float(a[2])
	var right := n.global_transform.basis.x.normalized()
	var side := float(a[6]) if a.size() > 6 else 0.0
	var half: float = absf(aabb.size.dot(n.global_transform.basis.z.normalized().abs())) / 2.0
	var ground := aabb.position.y
	var eye := c + fwd.normalized() * (half + float(a[3])) + right * side
	eye.y = ground + float(a[4])
	var tgt := c + fwd.normalized() * half
	tgt.y = ground + float(a[5])
	var cam := Camera3D.new()
	cam.fov = 60
	scene.add_child(cam)
	cam.current = true
	cam.look_at_from_position(eye, tgt, Vector3.UP)
	for i in 150:
		await process_frame
	for cl in scene.find_children("*", "CanvasLayer", true, false):
		cl.visible = false
	await process_frame
	root.get_texture().get_image().save_png(a[0])
	print("SHOT ", a[0], " at ", eye)
	quit()
