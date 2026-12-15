shader_type spatial;
// Short meadow grass on procedural blade clumps (world/grass.gd builds the meshes and the chunks).
// Every blade is planted on the terrain here, in the vertex shader: its height comes from the
// Terrain3D height map, and whether it grows at all from the control map (the leafy-grass slot,
// painted or chosen by the autoshader), an exclusion mask (buildings, camp) and the distance.
// Blades lean with the wind (gusts travel across the field) and lie down where someone walks.
//
// Mesh attributes: COLOR.r = height along the blade (0 root, 1 tip), COLOR.g = per-blade random,
// COLOR.b = blade stiffness; UV.x = across the blade (0..1); UV2 = blade root (x, z) in clump space.
// INSTANCE_CUSTOM.x = instance rank (0..1, instances are sorted by it), .y = random.
render_mode cull_disabled, world_vertex_coords, diffuse_burley, specular_schlick_ggx, shadows_disabled;

// --- terrain
uniform sampler2D height_map : filter_linear, repeat_disable;   // FORMAT_RF, metres
uniform sampler2D ground_map : filter_linear, repeat_disable;   // baked by grass.gd: R grow, GB normal xz, A patch
uniform vec2 map_origin = vec2(-512.0);   // world xz of the height map's first texel
uniform vec2 map_size = vec2(1024.0);     // height map size in texels
uniform float map_spacing = 1.0;          // metres per height texel
uniform vec2 ground_origin = vec2(-512.0);
uniform vec2 ground_size = vec2(1024.0);

// --- distance
uniform float near_full = 9.0;            // full density inside this
uniform float mid_dist = 30.0;            // density reaches far_density here
uniform float far_density = 0.22;
uniform float fade_start = 32.0;
uniform float fade_end = 44.0;

// --- look
uniform vec3 root_color : source_color = vec3(0.17, 0.21, 0.06);
uniform vec3 mid_color : source_color = vec3(0.42, 0.50, 0.17);
uniform vec3 tip_color : source_color = vec3(0.68, 0.70, 0.33);
uniform vec3 dry_color : source_color = vec3(0.62, 0.50, 0.26);
uniform float dry_amount = 0.45;
uniform float brightness = 1.0;
uniform float ground_normal_blend = 0.7; // softens blade lighting toward the ground's
uniform vec3 backlight_color : source_color = vec3(0.55, 0.62, 0.22);
uniform float backlight_strength = 0.75;
uniform float roughness = 0.62;
uniform float specular = 0.32;

// --- wind, matched to world/foliage.gdshader
uniform float wind_strength = 1.0;
uniform vec2 wind_direction = vec2(0.9, 0.4);
uniform float gust_scale = 0.03;          // gust noise frequency, per metre
uniform float gust_speed = 0.11;          // noise units per second (about 4 m/s across the field)

// --- trample: a wrapping world-space map, RGBA = (time stamped, push x, push z, strength)
uniform sampler2D trample_map : filter_nearest, repeat_enable;
uniform float debug_scale = 1.0;
uniform int debug_mode = 0;
uniform float trample_res = 0.25;         // metres per texel
uniform int trample_size = 256;
uniform float trample_now = 0.0;
uniform float trample_recover = 4.0;      // seconds to stand back up
uniform vec4 trample_focus = vec4(0.0, 0.0, 0.0, -1.0);   // xz + radius where any trampling is

varying float v_t;
varying float v_rand;
varying float v_dry;
varying float v_fade;
varying float v_flat;
varying vec3 v_ground_n;

float hash12(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash12(i), hash12(i + vec2(1.0, 0.0)), u.x),
		mix(hash12(i + vec2(0.0, 1.0)), hash12(i + vec2(1.0, 1.0)), u.x), u.y);
}

vec3 rotate_toward(vec3 v, vec3 axis, float a) {
	float c = cos(a);
	float s = sin(a);
	return v * c + cross(axis, v) * s + axis * dot(axis, v) * (1.0 - c);
}

void vertex() {
	vec3 root = (MODEL_MATRIX * vec4(UV2.x, 0.0, UV2.y, 1.0)).xyz;
	vec3 rel = VERTEX - root;
	float t = COLOR.r;
	v_t = t;
	v_rand = COLOR.g;

	// Terrain under the blade root: height, and the baked grass cover, ground normal and patchiness.
	float h = texture(height_map, ((root.xz - map_origin) / map_spacing + 0.5) / map_size).r;
	vec4 gm = texture(ground_map, (root.xz - ground_origin) / ground_size);
	vec2 gnxz = gm.gb * 2.0 - 1.0;
	v_ground_n = vec3(gnxz.x, sqrt(max(1.0 - dot(gnxz, gnxz), 0.0)), gnxz.y);
	float grow = gm.r;
	if (debug_mode == 1) grow = 1.0;
	// Patch variation: taller lusher hollows, shorter drier knolls.
	float patch = gm.a;
	v_dry = smoothstep(0.45, 0.85, patch) * dry_amount;
	float tall = mix(1.15, 0.75, patch) * mix(0.85, 1.15, hash12(root.xz * 13.7));

	// Distance: thin the instances out, then shrink and dither the last ones away.
	float dist = length(root + vec3(0.0, h, 0.0) - CAMERA_POSITION_WORLD);
	float density = mix(1.0, far_density, smoothstep(near_full, mid_dist, dist)) * grow;
	float rank = INSTANCE_CUSTOM.x;
	float keep = clamp((density - rank) / 0.06, 0.0, 1.0);
	v_fade = 1.0 - smoothstep(fade_start, fade_end, dist);
	float shrink = keep * mix(0.35, 1.0, v_fade) * mix(0.55, 1.0, clamp(grow * 1.6, 0.0, 1.0));
	rel *= shrink;
	rel.y *= tall;

	// Wind: the trees' sway, plus gusts rolling across the meadow in the wind direction.
	vec2 wd = normalize(wind_direction);
	float phase = dot(root.xz, vec2(0.071, 0.113));
	vec2 guv = root.xz * gust_scale - wd * TIME * gust_speed;
	float gust = smoothstep(0.3, 0.85, vnoise(guv) * 0.7 + vnoise(guv * 2.7 + 5.0) * 0.3);
	float sway = (sin(TIME * 0.8 + phase) * 0.65 + sin(TIME * 1.9 + phase * 1.7) * 0.25) * (0.5 + gust);
	float flutter = sin(TIME * (3.5 + v_rand * 3.0) + v_rand * 40.0 + dot(root.xz, vec2(1.7, 2.3)));
	float stiff = COLOR.b;
	vec2 bend = wd * wind_strength * (0.10 + 0.55 * gust + 0.16 * sway) * stiff;
	bend += vec2(-wd.y, wd.x) * flutter * 0.07 * (0.4 + gust) * wind_strength;
	bend += wd * flutter * 0.05 * (0.3 + gust) * wind_strength;

	// Trample: bilinear over the four nearest texels of the wrapping map.
	v_flat = 0.0;
	if (trample_focus.w > 0.0 && distance(root.xz, trample_focus.xy) < trample_focus.w) {
		vec2 tg = root.xz / trample_res - 0.5;
		ivec2 t0 = ivec2(floor(tg));
		vec2 tf = tg - vec2(t0);
		vec2 push = vec2(0.0);
		float sum = 0.0;
		for (int k = 0; k < 4; k++) {
			ivec2 o = ivec2(k & 1, k >> 1);
			ivec2 q = ivec2(((t0 + o) % trample_size + trample_size) % trample_size);
			vec4 tr = texelFetch(trample_map, q, 0);
			float age = trample_now - tr.r;
			float s = tr.a * (1.0 - smoothstep(0.25, trample_recover, age)) * step(0.0, age);
			// Springs most of the way back quickly, the last bit slowly.
			s *= mix(1.0, 0.55, smoothstep(0.3, 1.2, age));
			float wk = (o.x == 1 ? tf.x : 1.0 - tf.x) * (o.y == 1 ? tf.y : 1.0 - tf.y);
			push += tr.gb * s * wk;
			sum += s * wk;
		}
		v_flat = clamp(sum, 0.0, 1.0);
		bend = mix(bend, bend * 0.25, v_flat) + push * 1.35;
	}

	// Bend each blade about its root: the angle grows along the blade, so it curves.
	float ang = length(bend);
	if (ang > 1e-4) {
		ang = min(ang, 1.45);
		vec3 dir = vec3(bend.x, 0.0, bend.y) / length(bend);
		vec3 axis = normalize(cross(vec3(0.0, 1.0, 0.0), dir));
		float a = ang * mix(t, t * t, 0.35);
		rel = rotate_toward(rel, axis, a);
		NORMAL = rotate_toward(NORMAL, axis, a);
	}
	VERTEX = root + vec3(0.0, h - 0.02, 0.0) + rel * debug_scale;
}

void fragment() {
	float t = v_t;
	vec3 col = mix(root_color, mid_color, smoothstep(0.0, 0.45, t));
	col = mix(col, tip_color, smoothstep(0.4, 1.0, t) * mix(0.55, 1.0, v_rand));
	col = mix(col, dry_color * mix(0.6, 1.0, t), v_dry * mix(0.4, 1.0, v_rand));
	col *= mix(0.82, 1.12, v_rand);
	// Trampled blades lie flat and show their paler undersides.
	col = mix(col, col * vec3(1.08, 1.06, 0.92), v_flat * 0.6);
	float ao = mix(0.55, 1.0, smoothstep(0.0, 0.5, t));
	ALBEDO = col * brightness;
	AO = ao;
	AO_LIGHT_AFFECT = 0.6;
	ROUGHNESS = roughness;
	SPECULAR = specular * t;
	vec3 up = normalize((VIEW_MATRIX * vec4(v_ground_n, 0.0)).xyz);
	NORMAL = normalize(mix(NORMAL, up, ground_normal_blend));
	BACKLIGHT = backlight_color * backlight_strength * smoothstep(0.1, 1.0, t);
	// Dither the last few metres away rather than cutting them off.
	float dither = hash12(floor(FRAGCOORD.xy) + v_rand * 61.0);
	ALPHA = v_fade > dither ? 1.0 : 0.0;
	ALPHA_SCISSOR_THRESHOLD = 0.5;
}
