shader_type spatial;
// A sheet of fire: an upright, camera-facing (Y-axis billboard) quad whose flame is carved out
// of scrolling, domain-warped noise. A white-yellow core at the base, orange tongues licking up,
// dark-red tips breaking off. Each instance gets its own seed from its world position, so a
// patch of sheets never moves in step. Additive and HDR, so it blooms.

render_mode blend_premul_alpha, unshaded, cull_disabled, depth_draw_never, fog_disabled, shadows_disabled;

uniform float intensity = 2.4;
uniform float speed = 1.0;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

varying float seed;

float hash(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
float noise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}
float fbm(vec2 p) {
	float v = 0.0, a = 0.5;
	for (int i = 0; i < 4; i++) { v += a * noise(p); p = p * 2.07 + 3.1; a *= 0.5; }
	return v;
}

void vertex() {
	vec3 o = MODEL_MATRIX[3].xyz;
	seed = hash(o.xz * 0.731 + o.y);
	vec3 up = vec3(0.0, 1.0, 0.0);
	vec3 right = normalize(cross(up, INV_VIEW_MATRIX[2].xyz));
	vec3 fwd = cross(right, up);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(right * length(MODEL_MATRIX[0].xyz), 0.0),
		vec4(up * length(MODEL_MATRIX[1].xyz), 0.0),
		vec4(fwd * length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(o, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
}

void fragment() {
	float h = 1.0 - UV.y;                       // 0 at the base, 1 at the top
	float t = TIME * speed + seed * 37.0;
	float x = UV.x - 0.5;
	vec2 q = vec2(x * 2.2 + seed * 11.0, h * 1.6 - t * 1.7);
	float n1 = fbm(q * 1.3);
	float n2 = fbm(q * 2.6 + vec2(n1 * 1.8 - 0.9, -t * 0.9));
	// Tongues lick sideways, more the higher they climb.
	x += (n1 - 0.5) * 0.6 * h;
	// Envelope: wide at the base, pinching to ragged tips; the whole sheet breathes.
	float breathe = 0.8 + 0.25 * noise(vec2(t * 1.1, seed * 9.0));
	float hh = h / breathe;
	float width = 0.5 * (1.0 - pow(clamp(hh, 0.0, 1.0), 1.3)) + 0.02;
	float body = 1.0 - smoothstep(width * 0.15, width, abs(x));
	float f = body * (0.2 + n2 * 1.5) - pow(hh, 1.15) * 0.85 + (1.0 - h) * 0.12;
	f = clamp(f * 1.6, 0.0, 1.0);
	// Heat ramp: deep red edge -> orange -> yellow, white only in the hottest core.
	vec3 c = mix(vec3(0.5, 0.03, 0.0), vec3(1.0, 0.22, 0.01), smoothstep(0.02, 0.3, f));
	c = mix(c, vec3(1.0, 0.5, 0.08), smoothstep(0.3, 0.62, f));
	c = mix(c, vec3(1.0, 0.82, 0.45), smoothstep(0.78, 1.0, f));
	float a = smoothstep(0.0, 0.18, f) * smoothstep(0.0, 0.06, h);
	// Soft where it meets the ground or a wall.
	float zd = texture(depth_tex, SCREEN_UV).r;
	vec4 vp = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, zd, 1.0);
	float scene_z = -vp.z / vp.w;
	a *= clamp((scene_z + VERTEX.z) / 0.6, 0.0, 1.0);
	ALBEDO = c * intensity * (0.35 + f * 1.1) * a;   // premultiplied: glows, but overlaps don't sum to white
	ALPHA = a * 0.55;
}
