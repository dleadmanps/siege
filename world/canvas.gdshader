shader_type spatial;
// Tent canvas (tools/build_camp.py TentCanvas / TentCanvasValance), set up by world/cloth.gd.
// The canvas billows a little between the guy ropes, pushed in on the windward side, with the
// trees' gust timing (world/foliage.gdshader). The valance's scalloped edge is cut by alpha.
render_mode cull_disabled, depth_draw_opaque, diffuse_burley, specular_schlick_ggx;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D rough_tex : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 tint : source_color = vec3(0.86, 0.8, 0.68);
uniform float tex_density = 1.1;           // repeats per metre (the mesh UVs are in 2 m units)
uniform bool valance = false;
uniform int scallops = 24;
uniform float billow = 0.035;
uniform vec2 wind_direction = vec2(0.9, 0.4);
uniform float wall_height = 1.3;
uniform float top_height = 4.2;
uniform float translucency = 0.55;

varying float v_h;
varying float v_ang;

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0)), f.x), f.y);
}

void vertex() {
	vec3 origin = MODEL_MATRIX[3].xyz;
	float ph = dot(origin.xz, vec2(0.071, 0.113));
	float gust = sin(TIME * 0.35 + ph * 0.3) * 0.5 + 0.5;
	float a = atan(VERTEX.z, VERTEX.x);
	float y = VERTEX.y;
	float between = 0.5 - 0.5 * cos(8.0 * a);           // panels between the guy ropes
	float w = y > wall_height
		? sin(3.14159 * clamp((y - wall_height) / (top_height - wall_height), 0.0, 1.0))
		: 0.6 * sin(3.14159 * clamp(y / wall_height, 0.0, 1.0));
	if (valance) {
		w = 0.6 * clamp((wall_height - y) / 0.42, 0.0, 1.0);   // the free hem flaps a little more
		between = 1.0;
	}
	vec3 wd = normalize(transpose(mat3(MODEL_MATRIX)) * vec3(wind_direction.x, 0.0, wind_direction.y));
	float windward = dot(normalize(vec3(VERTEX.x, 0.0, VERTEX.z)), wd);   // -1 facing into the wind
	float flutter = sin(TIME * 1.7 + ph + a * 3.0) * 0.55 + sin(TIME * 3.3 + ph * 1.3 + a * 5.0 + y) * 0.3;
	float push = (windward * 0.8 + flutter) * (0.35 + 0.9 * gust);
	VERTEX += NORMAL * push * w * between * billow;
	v_h = y;
	v_ang = a;
}

void fragment() {
	vec2 tuv = UV * 2.0 * tex_density;
	vec3 base = texture(albedo_tex, tuv).rgb / 0.7;
	vec3 col = base * tint;
	if (valance) {
		float f = fract((v_ang / 6.2831853 + 0.5) * float(scallops));
		float edge = 0.6 + 0.4 * sqrt(max(0.0, 1.0 - pow(2.0 * f - 1.0, 2.0)));
		if (UV.y > edge) {
			discard;
		}
	} else {
		// Mud splashed up the wall, rain streaks and soot darkening the roof toward the apex.
		float mud = (1.0 - smoothstep(0.0, 0.55, v_h)) * (0.55 + 0.45 * noise(vec2(v_ang * 20.0, v_h * 6.0)));
		col = mix(col, col * vec3(0.45, 0.38, 0.3), mud * 0.8);
		float streak = noise(vec2(v_ang * 70.0, v_h * 1.2)) * smoothstep(wall_height, top_height, v_h);
		col *= 1.0 - 0.18 * streak - 0.25 * smoothstep(top_height - 0.8, top_height, v_h);
	}
	ALBEDO = col;
	ROUGHNESS = clamp(texture(rough_tex, tuv).r, 0.75, 1.0);
	SPECULAR = 0.2;
	NORMAL_MAP = texture(normal_tex, tuv).rgb;
	BACKLIGHT = col * translucency;
}
