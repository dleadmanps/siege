shader_type spatial;
// Banner, standard, pennant and tent-flap fabric (tools/build_camp.py grids, driven by world/cloth.gd).
// The cloth's shape lives in pos_tex: one texel per simulated particle, in mesh-local space.
// Near cloth: cloth.gd runs a Verlet simulation and rewrites pos_tex every frame (wave_amp = 0).
// Far cloth: pos_tex holds the rest pose and a travelling wave, timed like world/foliage.gdshader,
// ripples it instead. The render grid is finer than the particle grid: positions are Catmull-Rom
// interpolated, and the normals come from the interpolated surface, so both sides shade smoothly.
render_mode cull_disabled, depth_draw_opaque, diffuse_burley, specular_schlick_ggx;

uniform sampler2D pos_tex : filter_nearest, repeat_disable;
uniform ivec2 grid = ivec2(9, 17);          // particles across u, down v
uniform vec2 cloth_size = vec2(1.2, 3.7);   // metres along u and v
uniform int pin_mode = 0;                   // 0: top row (v = 0) pinned, 1: u = 0 column pinned
uniform float wave_amp = 0.0;               // far-mode ripple, metres
uniform float wave_one_sided = 0.0;         // 1: only billow outwards (tent flap against its wall)
uniform vec3 wave_axis = vec3(0.0, 0.0, 1.0);
uniform vec3 wind_local = vec3(1.0, 0.0, 0.0);
uniform float lean = 0.0;                   // far mode: how far the free edge leans downwind
uniform float phase = 0.0;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D rough_tex : hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;
uniform float tex_density = 1.4;            // texture repeats per metre
uniform vec3 dye : source_color = vec3(0.42, 0.04, 0.035);
uniform vec3 trim_color : source_color = vec3(0.78, 0.55, 0.16);
uniform float trim = 1.0;
uniform float emblem = 0.0;
uniform int shape = 0;                      // 1 swallowtail banner, 2 pennon, 3 pennant, 4 plain flap
uniform float fray = 0.05;                  // longest loose threads on the free edges, metres
uniform float wear = 0.0;                   // rips and dirt
uniform float translucency = 0.9;
uniform float normal_depth = 1.0;

varying vec2 v_m;

vec3 fetch(ivec2 c) {
	return texelFetch(pos_tex, clamp(c, ivec2(0), grid - 1), 0).xyz;
}

vec4 cr(float t) {
	float t2 = t * t;
	float t3 = t2 * t;
	return vec4(-0.5 * t3 + t2 - 0.5 * t, 1.5 * t3 - 2.5 * t2 + 1.0, -1.5 * t3 + 2.0 * t2 + 0.5 * t, 0.5 * t3 - 0.5 * t2);
}

vec3 grid_pos(vec2 uv) {
	vec2 g = clamp(uv, 0.0, 1.0) * vec2(grid - 1);
	vec2 b = min(floor(g), vec2(grid - 2));
	vec2 f = g - b;
	vec4 wx = cr(f.x);
	vec4 wy = cr(f.y);
	ivec2 bi = ivec2(b);
	vec3 acc = vec3(0.0);
	for (int j = 0; j < 4; j++) {
		vec3 row = fetch(bi + ivec2(-1, j - 1)) * wx.x + fetch(bi + ivec2(0, j - 1)) * wx.y
			+ fetch(bi + ivec2(1, j - 1)) * wx.z + fetch(bi + ivec2(2, j - 1)) * wx.w;
		acc += row * wy[j];
	}
	return acc;
}

vec3 cloth_pos(vec2 uv, float t, float gust) {
	vec3 p = grid_pos(uv);
	if (wave_amp > 0.0) {
		float d = pin_mode == 0 ? uv.y : uv.x;            // 0 at the pinned edge, 1 at the free edge
		float across = pin_mode == 0 ? uv.x : uv.y;
		float along = d * (pin_mode == 0 ? cloth_size.y : cloth_size.x);
		float w = sin(along * 2.4 - t * 4.6 + phase + across * 1.1) * 0.6
			+ sin(along * 4.1 - t * 7.3 + across * 2.3 + phase * 1.7) * 0.28
			+ sin(t * 0.8 + phase) * 0.3;
		w = mix(w, w * 0.5 + 0.55, wave_one_sided);
		p += wave_axis * w * wave_amp * pow(d, 1.2) * (0.45 + 0.75 * gust);
		p += wind_local * lean * d * d * (0.4 + 0.8 * gust);
	}
	return p;
}

void vertex() {
	float t = TIME;
	vec3 origin = MODEL_MATRIX[3].xyz;
	float ph = dot(origin.xz, vec2(0.071, 0.113));
	float gust = sin(t * 0.35 + ph * 0.3) * 0.5 + 0.5;  // the trees' gust (world/foliage.gdshader)
	vec2 e = 0.5 / vec2(grid - 1);
	vec3 p = cloth_pos(UV, t, gust);
	vec3 du = cloth_pos(UV + vec2(e.x, 0.0), t, gust) - cloth_pos(UV - vec2(e.x, 0.0), t, gust);
	vec3 dv = cloth_pos(UV + vec2(0.0, e.y), t, gust) - cloth_pos(UV - vec2(0.0, e.y), t, gust);
	VERTEX = p;
	NORMAL = normalize(cross(dv, du));
	TANGENT = normalize(du);
	BINORMAL = normalize(-dv);
	v_m = UV * cloth_size;
}

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float noise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0)), f.x), f.y);
}

// Distance (metres) from a point of the cloth to its nearest free edge; negative outside the shape.
float edge_dist(vec2 m, out float hem_edge) {
	float W = cloth_size.x;
	float H = cloth_size.y;
	hem_edge = 1.0;
	if (shape == 1) {           // banner hung from the top, swallowtail bottom
		float notch = min(0.6, H * 0.16);
		float bottom = H - notch * (1.0 - abs(2.0 * m.x / W - 1.0)) - m.y;
		return min(bottom, min(m.x, W - m.x));
	} else if (shape == 2) {    // pennon: tapering along u, swallowtail at the fly end
		float hh = H * 0.5 * (1.0 - 0.5 * m.x / W);
		float side = hh - abs(m.y - H * 0.5);
		float tail = W - 0.9 * (1.0 - clamp(abs(m.y - H * 0.5) / hh, 0.0, 1.0)) - m.x;
		return min(side, tail);
	} else if (shape == 3) {    // pennant: a long triangle
		float hh = H * 0.5 * (1.0 - 0.94 * m.x / W);
		return min(hh - abs(m.y - H * 0.5), W - m.x);
	}
	hem_edge = 0.0;             // plain rectangle (tent flap)
	return min(min(m.x, W - m.x), H - m.y);
}

void fragment() {
	vec2 m = v_m;
	float hem_edge;
	float d = edge_dist(m, hem_edge);
	// Loose threads and a few small tears on the free edges.
	float thread = hash(vec2(floor((m.x + m.y) * 240.0), floor(m.x * 3.0 + m.y * 3.0)));
	float rag = noise(m * vec2(5.0, 5.0) + phase) * (0.03 + wear * 0.08);
	float cut = d - fray * thread * thread * thread - rag;
	if (pin_mode == 1 && m.x < 0.02) {
		cut = 1.0;              // the lashed edge never frays
	}
	if (pin_mode == 0 && m.y < 0.02) {
		cut = 1.0;
	}
	ALPHA = cut > 0.0 ? 1.0 : 0.0;
	ALPHA_SCISSOR_THRESHOLD = 0.5;

	vec2 tuv = m * tex_density;
	vec3 base = texture(albedo_tex, tuv).rgb / 0.7;
	vec3 col = base * dye;
	// Folded hem along the free edges (double fabric, a little darker) and a stitched gold border.
	float hem = 1.0 - smoothstep(0.03, 0.045, d);
	float border = smoothstep(0.075, 0.085, d) * (1.0 - smoothstep(0.115, 0.125, d)) * trim * hem_edge;
	col = mix(col, col * 0.62, hem * hem_edge);
	col = mix(col, base * trim_color, border);
	if (emblem > 0.0 && shape == 1) {
		// A gold sun in splendour: disc, ring and sixteen rays.
		vec2 c = m - vec2(cloth_size.x * 0.5, cloth_size.y * 0.33);
		float r = length(c);
		float ang = atan(c.y, c.x);
		float rays = step(0.5, fract(ang * 16.0 / 6.2831853)) * step(r, 0.37 + 0.05 * cos(ang * 8.0)) * step(0.25, r);
		float sun = step(r, 0.15) + smoothstep(0.195, 0.2, r) * (1.0 - smoothstep(0.225, 0.23, r)) + rays;
		col = mix(col, base * trim_color, clamp(sun, 0.0, 1.0) * emblem);
	}
	// Weather: dust and grime collect toward the free edge, the pinned edge stays cleaner.
	float dirt = (pin_mode == 0 ? m.y / cloth_size.y : m.x / cloth_size.x) * (0.15 + 0.25 * wear);
	col *= 1.0 - dirt * (0.6 + 0.4 * noise(m * 3.0));
	ALBEDO = col;
	ROUGHNESS = clamp(texture(rough_tex, tuv).r * 1.05, 0.7, 1.0);
	SPECULAR = 0.25;
	NORMAL_MAP = texture(normal_tex, tuv).rgb;
	NORMAL_MAP_DEPTH = normal_depth;
	// Thin wool glows where the low sun shines through it.
	BACKLIGHT = col * translucency;
}
