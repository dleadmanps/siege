extends SceneTree
## args: out.png  x z eye_height  tx tz target_height
func _initialize() -> void:
	var a := OS.get_cmdline_user_args()
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 3:
		await process_frame
	var t = scene.find_child("Terrain3D", false, false)
	var eye := Vector3(float(a[1]), 0, float(a[2]))
	eye.y = maxf(t.data.get_height(eye), 9.3) + float(a[3])
	var tgt := Vector3(float(a[4]), 0, float(a[5]))
	tgt.y = t.data.get_height(tgt) + float(a[6])
	var cam := Camera3D.new()
	cam.fov = 60
	scene.add_child(cam)
	cam.current = true
	cam.look_at_from_position(eye, tgt, Vector3.UP)
	# Hide the HUD for clean comparisons.
	for c in scene.find_children("*", "CanvasLayer", true, false):
		c.visible = false
	for i in 150:
		await process_frame
	for c in scene.find_children("*", "CanvasLayer", true, false):
		c.visible = false
	await process_frame
	root.get_texture().get_image().save_png(a[0])
	print("SHOT ", a[0])
	quit()
