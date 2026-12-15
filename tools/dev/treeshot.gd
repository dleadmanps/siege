extends SceneTree
## Frames a real tree from the terrain. Args: out.png  near_x near_z  distance  [height]
func _initialize() -> void:
	var a := OS.get_cmdline_user_args()
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 3:
		await process_frame
	var t = scene.find_child("Terrain3D", false, false)
	var want := Vector2(float(a[1]), float(a[2]))
	var all: Array[Vector3] = []
	for region in t.data.get_regions_active():
		var inst: Dictionary = region.instances
		if not inst.has(0): continue
		for cell in inst[0]:
			for xf in inst[0][cell][0]:
				all.append((xf as Transform3D).origin + Vector3(region.location.x, 0, region.location.y) * t.region_size * t.vertex_spacing)
	# The most free-standing tree near `want`, shot from its open side.
	var best := Vector3.ZERO
	var bscore := INF
	var away := Vector3.ZERO
	for o in all:
		var dw := Vector2(o.x, o.z).distance_to(want)
		if dw > 120.0: continue
		var c := Vector3.ZERO
		var n := 0
		for q in all:
			var dd := Vector2(q.x - o.x, q.z - o.z).length()
			if dd > 0.1 and dd < 14.0:
				n += 1
				c += q - o
		var score := n * 30.0 + dw
		if score < bscore:
			bscore = score
			best = o
			away = -c.normalized() if n > 0 else Vector3(want.x - o.x, 0, want.y - o.z).normalized()
	print("TREE at ", best)
	var dist := float(a[3])
	var hgt := float(a[4]) if a.size() > 4 else 6.0
	var cam := Camera3D.new()
	scene.add_child(cam)
	cam.current = true
	var dir := Vector3(away.x, 0, away.z).normalized()
	if dir.length() < 0.5: dir = Vector3(0, 0, 1)
	var eye := best + dir * dist
	eye.y = t.data.get_height(eye) + hgt
	cam.look_at_from_position(eye, best + Vector3(0, 6.5, 0), Vector3.UP)
	for i in 150:
		await process_frame
	root.get_texture().get_image().save_png(a[0])
	print("SHOT ", a[0])
	quit()
