// Fast mountain river. Everything is laid out in channel space, worked out from the same curve
// build_world.gd carves (river_x): u runs across the river (east +), s runs downstream (-z).
// - vertex: travelling, choppy waves riding the current (on the dense near-camera mesh of river.gd)
// - fragment: two-phase flow-mapped ripple normals, streaks and foam carried by the current,
//   bank/rock foam from scene depth, clear shallows over a teal-dark deep, refraction,
//   Godot's own sky reflection (Fresnel) and an extra sparkle term for the low sun.
shader_type spatial;
render_mode blend_mix, depth_draw_always, cull_back, specular_schlick_ggx;

// River curve (must match river_x in tools/build_world.gd).
uniform vec4 curve = vec4(18.0, 90.0, 8.0, 37.0);   // amp1, period1, amp2, period2
uniform float curve_phase = 1.3;
uniform float half_width = 8.5;                      // metres from the centre line to the bank

uniform float flow_speed = 2.6;                      // m/s at the centre line
uniform float flow_cycle = 1.1;                      // seconds per flow-map phase
uniform float wave_height = 0.065;                    // metres, at the centre line
uniform float wave_fade_start = 45.0;
uniform float wave_fade_end = 105.0;

uniform vec3 deep_color : source_color = vec3(0.05, 0.17, 0.16);
uniform vec3 shallow_tint : source_color = vec3(0.78, 0.93, 0.88);
uniform vec3 absorption = vec3(0.55, 0.16, 0.13);  // per metre of water: red goes first
uniform float scatter = 0.55;                        // how fast the teal body colour takes over
uniform vec3 foam_color : source_color = vec3(0.72, 0.75, 0.74);
uniform float foam_distance = 0.4;
uniform float normal_strength = 0.85;
uniform float refraction = 0.035;
uniform float ssr_strength = 1.0;                    // screen-space reflection of banks, haze and sky

uniform vec3 sun_dir = vec3(0.0, 0.37, 0.93);       // towards the sun, set by river.gd
uniform vec3 sun_color : source_color = vec3(1.0, 0.55, 0.32);
uniform float sun_energy = 2.4;
uniform float sparkle = 6.0;
uniform vec3 glow_dir = vec3(0.0, 0.14, -0.99);      // second low light (the fire glow), set by river.gd
uniform vec3 glow_color : source_color = vec3(1.0, 0.32, 0.08);
uniform float glow_energy = 0.0;

uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D noise_tex : filter_linear_mipmap, repeat_enable;   // R fbm, G cells, B streaks
uniform sampler2D depth_tex : hint_depth_texture, filter_linear;
uniform sampler2D screen_tex : hint_screen_texture, filter_linear_mipmap;

varying vec3 world_pos;
varying vec2 chan;        // (u, s)
varying float wave;       // displacement relative to wave_height
varying float speed;

float river_x(float z) {
	return curve.x * sin(z / curve.y) + curve.z * sin(z / curve.w + curve_phase);
}

float river_slope(float z) {
	return curve.x / curve.y * cos(z / curve.y) + curve.z / curve.w * cos(z / curve.w + curve_phase);
}

float speed_at(float u) {
	float a = clamp(abs(u) / half_width, 0.0, 1.2);
	return flow_speed * clamp(1.0 - 0.65 * a * a, 0.15, 1.0);
}

// One travelling wave with a choppy profile (sharp crests, wide troughs).
// Returns height and its derivatives d/du, d/ds.
vec3 wv(vec2 p, vec2 dir, float len, float amp, float spd, float t) {
	float k = 6.2831853 / len;
	float ph = k * (dot(p, dir) - spd * t);
	float c = sin(ph) * 0.5 + 0.5;
	float h = c * c * 2.0 - 0.6;
	float dh = 2.0 * c * cos(ph) * k;
	return vec3(h * amp, dir * dh * amp);
}

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float u = world_pos.x - river_x(world_pos.z);
	float s = -world_pos.z;
	chan = vec2(u, s);
	speed = speed_at(u);

	vec3 cam = (INV_VIEW_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	float fade = 1.0 - smoothstep(wave_fade_start, wave_fade_end, length(world_pos - cam));
	float bank = 1.0 - smoothstep(0.6, 1.15, abs(u) / half_width);
	// Low-frequency turbulence drifting with the water, so the waves come in groups.
	float grp = textureLod(noise_tex, vec2(u * 0.025, (s - speed * TIME * 0.8) * 0.012), 0.0).r;
	float amp = wave_height * fade * bank * (0.35 + 1.3 * grp) * (speed / flow_speed);
	float t = TIME;
	vec3 w = wv(chan, normalize(vec2(0.18, 1.0)), 4.3, 1.0, speed * 0.9, t)
		+ wv(chan, normalize(vec2(-0.35, 1.0)), 2.6, 0.6, speed * 0.95, t)
		+ wv(chan, normalize(vec2(0.55, 1.0)), 1.7, 0.35, speed, t)
		+ wv(chan, normalize(vec2(-0.1, 1.0)), 7.5, 0.7, speed * 0.85, t);
	w *= amp;
	wave = w.x / max(wave_height, 0.001);
	VERTEX.y += w.x;
	// Channel gradient -> world gradient (u = x - river_x(z), s = -z).
	float sl = river_slope(world_pos.z);
	float dhdx = w.y;
	float dhdz = -w.y * sl - w.z;
	NORMAL = normalize(vec3(-dhdx, 1.0, -dhdz));
}

// Two-phase flow-mapped sample: the pattern is dragged along the flow and restarted half a
// cycle out of phase, so it moves with the current but never stretches.
float flow_uv(vec2 p, vec2 f, float tiling, float offs, out vec2 a, out vec2 b) {
	float c = TIME / flow_cycle + offs;
	float t0 = fract(c);
	float t1 = fract(c + 0.5);
	a = (p - f * t0 * flow_cycle) * tiling + vec2(0.0, floor(c) * 0.37);
	b = (p - f * t1 * flow_cycle) * tiling + vec2(0.5, floor(c + 0.5) * 0.37 + 0.21);
	return 1.0 - abs(1.0 - 2.0 * t0);
}

vec4 flow_normal(vec2 p, vec2 f, float tiling, float offs) {
	vec2 a; vec2 b;
	float w = flow_uv(p, f, tiling, offs, a, b);
	return mix(texture(normal_tex, b), texture(normal_tex, a), w);
}

vec4 flow_noise(vec2 p, vec2 f, float tiling, float offs) {
	vec2 a; vec2 b;
	float w = flow_uv(p, f, tiling, offs, a, b);
	return mix(texture(noise_tex, b), texture(noise_tex, a), w);
}

// Screen-space reflection: march the reflected ray against the depth buffer with growing steps.
// Rays that reach open sky take the (already fogged) sky colour from the screen too.
vec4 ssr(vec3 P, vec3 R, mat4 proj, mat4 iproj) {
	float t = 0.25;
	float prev_t = 0.0;
	vec2 uv = vec2(0.0);
	for (int i = 0; i < 18; i++) {
		vec3 Q = P + R * t;
		vec4 c = proj * vec4(Q, 1.0);
		if (c.w <= 0.0) break;
		uv = c.xy / c.w * 0.5 + 0.5;
		if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) return vec4(0.0);
		float d = textureLod(depth_tex, uv, 0.0).r;
		if (d <= 0.00001) {
			prev_t = t;
			t = t * 1.5 + 0.3;
			continue;
		}
		vec4 sv = iproj * vec4(uv * 2.0 - 1.0, d, 1.0);
		float sz = sv.z / sv.w;
		float diff = sz - Q.z;
		if (diff > 0.0 && diff < max(t * 0.5, 0.8)) {
			// Refine between the last two steps.
			float a = prev_t;
			float b = t;
			for (int j = 0; j < 4; j++) {
				float m = (a + b) * 0.5;
				vec3 M = P + R * m;
				vec4 mc = proj * vec4(M, 1.0);
				vec2 muv = mc.xy / mc.w * 0.5 + 0.5;
				vec4 msv = iproj * vec4(muv * 2.0 - 1.0, textureLod(depth_tex, muv, 0.0).r, 1.0);
				if (msv.z / msv.w - M.z > 0.0) { b = m; uv = muv; } else { a = m; }
			}
			vec2 e = smoothstep(vec2(0.0), vec2(0.08), uv) * smoothstep(vec2(0.0), vec2(0.08), 1.0 - uv);
			return vec4(textureLod(screen_tex, uv, 0.0).rgb, e.x * e.y);
		}
		prev_t = t;
		t = t * 1.5 + 0.3;
	}
	// Ran out into the distance: open sky if the screen shows sky there.
	if (textureLod(depth_tex, uv, 0.0).r <= 0.00001) {
		vec2 e = smoothstep(vec2(0.0), vec2(0.08), uv) * smoothstep(vec2(0.0), vec2(0.08), 1.0 - uv);
		return vec4(textureLod(screen_tex, uv, 0.0).rgb, e.x * e.y);
	}
	return vec4(0.0);
}

// Glitter off the ripples towards a low light: hard sparkles plus a soft sun path.
float glint_lobe(vec3 refl, vec3 ldir, float twinkle) {
	float sd = max(dot(refl, normalize(ldir)), 0.0);
	float g = pow(sd, 700.0) * 4.0 * mix(0.2, 1.8, twinkle) + pow(sd, 60.0) * 0.12;
	return g;
}

void fragment() {
	vec2 p = chan;
	// Flow in channel space: down the channel, faster in the middle, bent by slow eddies.
	float edd = texture(noise_tex, p * vec2(0.03, 0.015) + vec2(0.13, 0.71)).r - 0.5;
	vec2 f = vec2(edd * 0.9 * speed, speed);

	// Ripple normals at two scales, plus a slower broad layer.
	vec3 n1 = flow_normal(p, f, 0.22, 0.0).rgb * 2.0 - 1.0;
	vec3 n2 = flow_normal(p, f * 1.15, 0.53, 0.33).rgb * 2.0 - 1.0;
	vec3 n3 = flow_normal(p, f * 0.8, 0.09, 0.66).rgb * 2.0 - 1.0;
	float view_d = length(VERTEX);
	float detail = normal_strength * (0.55 + 0.45 * speed / flow_speed);
	vec2 tn = (n1.xy * 0.9 + n2.xy * 0.6 * (1.0 - smoothstep(25.0, 70.0, view_d)) + n3.xy * 0.7) * detail;

	// World-space frame: across (u) and downstream (s).
	float sl = river_slope(world_pos.z);
	vec3 sdir = -normalize(vec3(sl, 0.0, 1.0));
	vec3 udir = vec3(-sdir.z, 0.0, sdir.x);
	udir *= sign(udir.x);
	vec3 nbase = normalize((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz);
	vec3 nw = normalize(nbase + udir * tn.x + sdir * tn.y);
	NORMAL = normalize((VIEW_MATRIX * vec4(nw, 0.0)).xyz);

	// Water thickness along the view ray, and the depth straight down.
	float raw = texture(depth_tex, SCREEN_UV).r;
	vec4 bv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, raw, 1.0);
	bv.xyz /= bv.w;
	float thick = max(VERTEX.z - bv.z, 0.0);
	vec3 bw = (INV_VIEW_MATRIX * vec4(bv.xyz, 1.0)).xyz;
	float vdepth = max(world_pos.y - bw.y, 0.0);

	// Refraction, rejected where the offset sample lands on something in front of the water.
	vec2 ruv = SCREEN_UV + NORMAL.xy * refraction * clamp(thick, 0.0, 1.5);
	float rraw = texture(depth_tex, ruv).r;
	vec4 rv = INV_PROJECTION_MATRIX * vec4(ruv * 2.0 - 1.0, rraw, 1.0);
	rv.xyz /= rv.w;
	if (rv.z > VERTEX.z) {
		ruv = SCREEN_UV;
	}
	vec3 behind = textureLod(screen_tex, ruv, 0.0).rgb;

	// Beer-Lambert absorption, plus in-scattered teal body colour.
	float path = thick * 0.5 + vdepth;
	vec3 trans = exp(-absorption * path);
	float body = 1.0 - exp(-scatter * path);
	vec3 refracted = behind * trans * shallow_tint;

	// ---- foam
	float fspd = speed / flow_speed;
	vec4 fz = flow_noise(p, f, 0.16, 0.17);
	vec4 fz2 = flow_noise(p, f * 1.1, 0.41, 0.52);
	// Bank and rock foam: where the water is thin against something.
	// A thin lip right at the waterline, then broken, drifting bubbles a little further out.
	float edge = 1.0 - smoothstep(0.0, foam_distance * (0.5 + fz.r), vdepth);
	float bank_foam = edge * edge * smoothstep(0.5, 0.8, fz.g * 0.6 + fz2.g * 0.6 - 0.1)
		+ (1.0 - smoothstep(0.0, 0.07, vdepth)) * 0.7;
	// Foam lines dragged out along the current.
	// The lines meander: their across-stream position is warped by noise that drifts too.
	float warp = texture(noise_tex, vec2(p.x * 0.05, (p.y - TIME * speed) * 0.02) + vec2(0.4, 0.2)).r - 0.5;
	float st = texture(noise_tex, vec2(p.x * 0.11 + warp * 0.35 + edd * 0.4, (p.y - TIME * speed) * 0.006)).b;
	float st2 = texture(noise_tex, vec2(p.x * 0.27 - 0.3 + warp * 0.6, (p.y - TIME * speed * 1.05) * 0.011 + 0.5)).b;
	float lines = smoothstep(0.74, 0.86, st) * 0.6 + smoothstep(0.8, 0.9, st2) * 0.4;
	lines *= smoothstep(0.45, 0.8, fz2.g) * smoothstep(0.3, 0.7, fz.r) * fspd;
	// White water on the crests of the bigger waves.
	float crest = smoothstep(0.8, 1.25, wave) * smoothstep(0.55, 0.8, fz.g);
	float foam = clamp(bank_foam + lines * 0.6 + crest * 0.5, 0.0, 0.9);
	foam *= smoothstep(0.15, 0.55, fz2.r + foam * 0.5);

	// ---- sun sparkle: a sharp lobe off the ripples, broken into glints by the fine normals.
	vec3 vdir = normalize((INV_VIEW_MATRIX * vec4(VERTEX, 0.0)).xyz);   // camera -> surface
	vec3 refl = reflect(vdir, nw);
	float twinkle = smoothstep(0.5, 0.9, fz2.b * 0.5 + fz.r * 0.5 + n2.x * 0.3);
	vec3 glints = sun_color * sun_energy * glint_lobe(refl, sun_dir, twinkle)
		+ glow_color * glow_energy * glint_lobe(refl, glow_dir, twinkle);
	glints *= 1.0 - foam;

	// Reflections: Fresnel-weighted SSR where the screen has the answer, Godot's sky radiance
	// (through SPECULAR) where it doesn't.
	vec3 vview = normalize(VERTEX);
	vec3 rview = reflect(vview, NORMAL);
	float cosv = clamp(dot(-vview, NORMAL), 0.0, 1.0);
	float fres = 0.02 + 0.98 * pow(1.0 - cosv, 5.0);
	vec4 refl_ss = ssr(VERTEX, rview, PROJECTION_MATRIX, INV_PROJECTION_MATRIX) * ssr_strength;

	ALBEDO = mix(deep_color * body, foam_color, foam);
	EMISSION = (refracted * (1.0 - body * 0.85) * (1.0 - fres) + refl_ss.rgb * fres * refl_ss.a) * (1.0 - foam)
		+ glints * sparkle * 0.1;
	ROUGHNESS = mix(0.035, 0.75, foam);
	SPECULAR = mix(0.5 * (1.0 - refl_ss.a), 0.2, foam);
}
