shader_type spatial;
// Conifer foliage on alpha-cut needle cards (tools/build_spruce.py).
// Vertex colour: R = crown AO (dark inside the crown), G = per-card variation, B = 1 where the
// branch tips may flutter. Normals point out of the crown, so the cards shade as one mass.
render_mode cull_disabled, depth_draw_opaque, alpha_to_coverage, diffuse_burley, specular_schlick_ggx;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_disable;
uniform bool use_normal_map = true;
uniform float normal_depth = 0.7;
uniform float alpha_cut : hint_range(0.0, 1.0) = 0.42;
uniform float coverage_boost = 0.32;   // keeps the needles from thinning out in distant mipmaps
uniform vec3 young_tint : source_color = vec3(1.0, 1.0, 0.78);
uniform vec3 old_tint : source_color = vec3(0.78, 0.9, 0.95);
uniform float tree_tint_variation = 0.18;   // whole trees a little bluer or yellower than their neighbours
uniform float ao_strength = 1.0;
uniform float brightness = 1.0;
uniform float saturation = 1.0;
uniform float view_normal : hint_range(0.0, 1.0) = 0.0;   // impostors: light the picture as one surface facing you
uniform vec3 backlight_color : source_color = vec3(0.4, 0.5, 0.1);
uniform float backlight_strength = 0.6;
uniform float tree_height = 15.0;
uniform float wind_strength = 1.0;
uniform vec2 wind_direction = vec2(0.9, 0.4);
uniform float flutter = 1.0;

varying float v_ao;
varying float v_var;
varying float v_tree;

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

void vertex() {
	vec3 origin = MODEL_MATRIX[3].xyz;
	float phase = dot(origin.xz, vec2(0.071, 0.113));
	float h = clamp(VERTEX.y / tree_height, 0.0, 1.0);
	float gust = sin(TIME * 0.35 + phase * 0.3) * 0.5 + 0.5;
	float sway = (sin(TIME * 0.8 + phase) * 0.65 + sin(TIME * 1.9 + phase * 1.7) * 0.25) * (0.5 + gust);
	vec3 wd = normalize(vec3(wind_direction.x, 0.0, wind_direction.y));
	vec3 local_wd = normalize(transpose(mat3(MODEL_MATRIX)) * wd);
	VERTEX += local_wd * sway * h * h * 0.22 * wind_strength;
	// Branch tips bob, more the further they reach from the trunk.
	float r = length(VERTEX.xz);
	VERTEX.y += sin(TIME * 3.1 + phase * 3.0 + VERTEX.x * 1.7 + VERTEX.z * 1.3)
		* 0.025 * r * COLOR.b * flutter * wind_strength * (0.5 + gust);
	v_ao = mix(1.0, COLOR.r, ao_strength);
	v_var = COLOR.g;
	v_tree = hash(origin.xz);
}

void fragment() {
	vec4 tex = texture(albedo_tex, UV);
	vec2 px = UV * vec2(textureSize(albedo_tex, 0));
	float lod = max(0.0, log2(max(length(dFdx(px)), length(dFdy(px)))));
	ALPHA = clamp(tex.a * (1.0 + lod * coverage_boost), 0.0, 1.0);
	ALPHA_SCISSOR_THRESHOLD = alpha_cut;
	// With MSAA on, the cut-out edge resolves to sub-pixel coverage instead of a hard, flickering
	// stair-step: needles stay crisp and stop shimmering as the camera moves.
	ALPHA_ANTIALIASING_EDGE = 0.3;
	ALPHA_TEXTURE_COORDINATE = px;
	vec3 tint = mix(old_tint, young_tint, v_var);
	tint *= mix(vec3(1.0 - tree_tint_variation, 1.0, 1.0 + tree_tint_variation * 0.5),
		vec3(1.0 + tree_tint_variation, 1.0, 1.0 - tree_tint_variation), v_tree);
	vec3 col = tex.rgb * tint * v_ao * brightness;
	ALBEDO = mix(vec3(dot(col, vec3(0.3, 0.59, 0.11))), col, saturation);
	ROUGHNESS = 0.8;
	SPECULAR = 0.3;
	if (use_normal_map) {
		NORMAL_MAP = texture(normal_tex, UV).rgb;
		NORMAL_MAP_DEPTH = normal_depth;
	}
	if (!FRONT_FACING) {
		NORMAL = -NORMAL;   // undo the back-face flip: both sides of a card face out of the crown
	}
	NORMAL = normalize(mix(NORMAL, vec3(0.0, 0.35, 0.94), view_normal));
	BACKLIGHT = backlight_color * backlight_strength * v_ao;
}
