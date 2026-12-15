extends SceneTree
## GPU cost of the grass: renders the same views with the Grass node shown and hidden, in turns,
## and prints the mean GPU frame time of each (less sensitive to other programs than fps).
## Run: godot --path . --resolution 1920x1080 --script res://tools/grass_bench.gd
## Views: the player's own camera at the camp, then eye height in the camp meadow and the village.

const VIEWS := [[], [40.0, 270.0, 1.7, 30.0, 230.0, 0.3], [30.0, 60.0, 1.7, 0.0, 20.0, 0.5]]


func _initialize() -> void:
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 200:
		await process_frame
	var vp := root.get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(vp, true)
	var grass := scene.find_child("Grass", false, false) as Node3D
	var t = scene.find_child("Terrain3D", false, false)
	var cam := Camera3D.new()
	cam.fov = 60
	cam.far = 3000.0
	scene.add_child(cam)
	for v in VIEWS:
		if v.is_empty():
			print("view: player camera")
		else:
			var eye := Vector3(v[0], 0, v[1])
			eye.y = t.data.get_height(eye) + v[2]
			var tgt := Vector3(v[3], 0, v[4])
			tgt.y = t.data.get_height(tgt) + v[5]
			cam.look_at_from_position(eye, tgt, Vector3.UP)
			cam.current = true
			print("view: ", v)
		var on := []
		var off := []
		for round in 3:
			for shown in [true, false]:
				if grass:
					grass.visible = shown
				for i in 30:
					await process_frame
				var sum := 0.0
				for i in 90:
					await process_frame
					sum += RenderingServer.viewport_get_measured_render_time_gpu(vp)
				(on if shown else off).append(snappedf(sum / 90.0, 0.01))
		print("  GPU ms with grass ", on, "  without ", off, "  fps now ", Engine.get_frames_per_second())
	quit()
