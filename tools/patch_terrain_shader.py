#!/usr/bin/env python3
"""Adds parallax occlusion mapping to Terrain3D's built-in terrain shader.

  godot --headless --path . --script res://tools/dump_terrain_shader.gd
  python3 tools/patch_terrain_shader.py ~/.local/share/godot/app_userdata/<project>/terrain_builtin.gdshader

Writes world/terrain_relief.gdshader (applied at runtime by world/surface_relief.gd).
Each texture layer's height (albedo alpha) is ray-marched along the view, on flat ground and on
the side-projected slopes alike. Search the output for "PARALLAX" to see every change.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
s = Path(sys.argv[1]).read_text()


def rep(a, b, count=1):
    global s
    n = s.count(a)
    assert n == count, f"expected {count}x, found {n}: {a[:80]!r}"
    s = s.replace(a, b)


s = ("// Terrain3D 1.1 built-in terrain shader (slope projection on) with parallax occlusion\n"
     "// mapping added by tools/patch_terrain_shader.py. Search for PARALLAX to see the changes.\n") + s

rep("group_uniforms world_background_noise;", """// PARALLAX: relief depth per texture slot in metres, and where it fades out.
group_uniforms parallax;
uniform bool parallax_enabled = true;
uniform float parallax_distance : hint_range(1.0, 300.0, 1.0) = 45.0;
uniform int parallax_max_steps : hint_range(4, 32) = 14;
uniform float parallax_depth_array[32];
group_uniforms;

group_uniforms world_background_noise;""")

rep("""vec2 rotate_vec2(const vec2 v, const vec2 cs) {
	return vec2(fma(cs.x, v.x,  cs.y * v.y), fma(cs.x, v.y, -cs.y * v.x));
}""", """vec2 rotate_vec2(const vec2 v, const vec2 cs) {
	return vec2(fma(cs.x, v.x,  cs.y * v.y), fma(cs.x, v.y, -cs.y * v.x));
}

// PARALLAX: march from the top of the relief down along `dir` (the UV shift that reaching the
// bottom of the relief takes), stop where the ray passes under the height map and refine between
// the last two steps. Gradients stay fixed so the mip level doesn't shimmer inside the loop.
vec2 parallax_uv(vec2 uv, vec2 dir, float layer, vec4 dd, int steps) {
	float dl = 1.0 / float(steps);
	vec2 duv = dir * dl;
	float ray = 1.0;
	vec2 cur = uv;
	float h = textureGrad(_texture_array_albedo, vec3(cur, layer), dd.xy, dd.zw).a;
	vec2 prev = cur;
	float prev_gap = h - ray;
	for (int i = 0; i < 32; i++) {
		if (i >= steps || h >= ray) {
			break;
		}
		prev = cur;
		prev_gap = h - ray;
		cur += duv;
		ray -= dl;
		h = textureGrad(_texture_array_albedo, vec3(cur, layer), dd.xy, dd.zw).a;
	}
	float gap = h - ray;
	float w = gap / max(gap - prev_gap, 1e-5);
	return mix(cur, prev, clamp(w, 0.0, 1.0));
}""")

rep("""	// Projection
	vec2 i_uv = i_vertex.xz;""", """	// PARALLAX: view ray, fade with distance, and whether this point is side-projected.
	vec3 pom_v = v_camera_pos - v_vertex;
	float pom_dist = length(pom_v);
	pom_v /= max(pom_dist, 1e-4);
	float pom_fade = parallax_enabled ? 1.0 - smoothstep(parallax_distance * 0.6, parallax_distance, pom_dist) : 0.0;
	int pom_steps = int(mix(4.0, float(parallax_max_steps), pom_fade));
	bool pom_projected = false;
	vec2 pom_axis = vec2(1.0, 0.0);

	// Projection
	vec2 i_uv = i_vertex.xz;""")

rep("""		xz = vec2(-xz.y, xz.x);
		i_pos = floor(vec2(dot(i_pos, xz), -h));""", """		xz = vec2(-xz.y, xz.x);
		pom_projected = true;
		pom_axis = xz;
		i_pos = floor(vec2(dot(i_pos, xz), -h));""")

rep("""	// Control map rotation. Must be applied seperatley from detiling to maintain UV continuity.""",
    """	// PARALLAX: going one metre down into the relief along the view ray moves the sample point
	// this far across the surface (in world units), then through the same projection as the UVs.
	float pom_vn = dot(pom_v, i_normal);
	vec3 pom_shift = -(pom_v - i_normal * pom_vn) / (abs(pom_vn) + 0.35);
	vec2 pom_dir = (pom_projected ? vec2(dot(pom_shift.xz, pom_axis), -pom_shift.y) : pom_shift.xz) * control_scale;

	// Control map rotation. Must be applied seperatley from detiling to maintain UV continuity.""")

rep("""		vec2 id_uv = rotate_vec2(fma(i_uv, vec2(id_scale), -uv_center), id_cs_angle) + uv_center + id_detile.y - 0.5;
		// Manual transpose""", """		vec2 id_uv = rotate_vec2(fma(i_uv, vec2(id_scale), -uv_center), id_cs_angle) + uv_center + id_detile.y - 0.5;
		// PARALLAX: the same rotations the UVs went through, applied to the view shift.
		float pom_depth = parallax_depth_array[id] * pom_fade;
		vec2 pom_uv_dir = rotate_vec2(rotate_vec2(pom_dir, c_cs_angle) * id_scale, id_cs_angle) * pom_depth;
		// Manual transpose""", count=2)

rep("""		vec4 alb = textureGrad(_texture_array_albedo, vec3(id_uv, float(id)), id_dd.xy, id_dd.zw);""",
    """		if (pom_depth > 0.001) {
			id_uv = parallax_uv(id_uv, pom_uv_dir, float(id), id_dd, pom_steps);
		}
		vec4 alb = textureGrad(_texture_array_albedo, vec3(id_uv, float(id)), id_dd.xy, id_dd.zw);""", count=2)

(ROOT / "world/terrain_relief.gdshader").write_text(s)
print("wrote world/terrain_relief.gdshader")
