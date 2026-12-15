shader_type sky;
// Golden-hour siege sky: a huge low sun over the far end of the valley, the sky burning
// white-gold around it, orange through the middle and deep red-brown overhead, with heavy
// cloud banks lit gold from below and on their sun-facing edges and dark on top.
// The sun position comes from the DirectionalLight3D (LIGHT0).

uniform vec3 zenith_col : source_color = vec3(0.2, 0.05, 0.022);
uniform vec3 upper_col : source_color = vec3(0.5, 0.12, 0.03);
uniform vec3 horizon_col : source_color = vec3(1.0, 0.5, 0.16);
uniform float horizon_energy = 1.5;
uniform vec3 sun_col : source_color = vec3(1.0, 0.78, 0.45);
uniform float sun_energy = 9.0;
uniform float sun_size = 0.05;          // disc radius, radians (the target's sun is huge)
uniform float cloud_cover = 0.6;
uniform float cloud_scale = 1.6;

float hash(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
float noise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}
float fbm(vec2 p) {
	float v = 0.0, a = 0.5;
	for (int i = 0; i < 5; i++) { v += a * noise(p); p = mat2(vec2(1.6, 1.2), vec2(-1.2, 1.6)) * p + 17.1; a *= 0.5; }
	return v;
}

float cloud_density(vec2 uv, float t) {
	vec2 drift = vec2(t * 0.006, t * 0.0025);
	float big = fbm(uv * 0.18 + drift * 0.5);                  // banks and gaps
	float n = fbm(uv * 0.7 + drift + vec2(big * 1.6, 0.0));    // billows
	float v = big * 0.6 + n * 0.6;
	float c = smoothstep(1.0 - cloud_cover, 1.0 - cloud_cover + 0.16, v);
	// Erode the edges with fine detail so they read as torn, wind-blown cloud.
	float det = noise(uv * 4.0 - drift * 3.0) * 0.5 + noise(uv * 9.0) * 0.25;
	return clamp(c * 1.25 - det * (1.0 - c) * 1.2 - det * 0.25, 0.0, 1.0);
}

vec3 base_sky(vec3 d, vec3 sd, out float sunside) {
	float y = d.y;
	vec2 hd = d.xz / max(length(d.xz), 1e-4);
	vec2 hs = sd.xz / max(length(sd.xz), 1e-4);
	float az = dot(hd, hs);
	sunside = pow(0.5 + 0.5 * az, 2.0);
	// Horizon: white-gold toward the sun, burnt orange across the valley, red behind you.
	vec3 hz = horizon_col * horizon_energy * mix(0.28, 1.0, sunside);
	hz = mix(hz * vec3(0.9, 0.6, 0.55), hz, sunside);
	vec3 up = upper_col * mix(0.55, 1.15, sunside);
	float yy = max(y, 0.0);
	vec3 col = mix(hz, up, smoothstep(0.0, 0.22, pow(yy, 0.8)));
	col = mix(col, zenith_col, smoothstep(0.12, 0.75, yy));
	// A band of burning haze hugging the horizon, stretched along it toward the sun.
	col += vec3(1.0, 0.55, 0.2) * 1.2 * exp(-abs(y) * 14.0) * pow(sunside, 3.0);
	// Below the horizon: hazy ground glow (mostly hidden by terrain).
	col = mix(col, hz * 0.55, smoothstep(0.0, -0.1, y));
	return col;
}

void sky() {
	vec3 d = EYEDIR;
	vec3 sd = LIGHT0_ENABLED ? LIGHT0_DIRECTION : normalize(vec3(-0.2, 0.12, -1.0));
	float y = d.y;
	float mu = dot(d, sd);
	float sunside;
	vec3 col = base_sky(d, sd, sunside);

	// The sun's glare: a wide golden bloom and a tighter white-hot halo.
	float m = max(mu, 0.0);
	col += vec3(1.0, 0.42, 0.1) * 0.6 * pow(m, 8.0);
	col += vec3(1.0, 0.6, 0.25) * 0.9 * pow(m, 80.0);
	col += vec3(1.0, 0.8, 0.5) * 2.0 * pow(m, 900.0);

	if (AT_CUBEMAP_PASS) {
		// Lighting/reflection pass: no disc, a hint of cloud dimming overhead.
		col *= mix(1.0, 0.6, smoothstep(0.1, 0.6, y));
		COLOR = col;
	} else {
		float trans = 1.0;
		if (y > -0.02) {
			float yc = max(y, 0.0);
			vec2 uv = d.xz / (yc + 0.09) * cloud_scale;
			float dens = cloud_density(uv, TIME);
			// One step toward the sun through the layer: thick behind = shadowed, thin = lit.
			vec2 s2 = sd.xz / max(length(sd.xz), 1e-4);
			float occ = cloud_density(uv + s2 * 0.3, TIME);
			float shadow = exp(-occ * 2.5);
			float thin = 1.0 - dens;
			float fwd = pow(m, 5.0);                               // near the sun
			float under = 1.0 - smoothstep(0.0, 0.32, yc);          // low clouds: we see the lit undersides
			// Body: dark red-brown on top, warmer underneath.
			vec3 ccol = mix(vec3(0.11, 0.035, 0.02), vec3(0.42, 0.12, 0.04), under * mix(0.35, 1.0, sunside));
			// The low sun lights the undersides orange-gold, strongest toward it.
			ccol += vec3(1.0, 0.5, 0.15) * (0.7 + 2.5 * fwd) * mix(0.25, 1.0, sunside) * shadow * under;
			// Silver lining: thin edges near the sun burn white-gold; thick backlit cores stay dark.
			ccol += vec3(1.0, 0.75, 0.4) * 7.0 * pow(m, 12.0) * thin * thin * shadow;
			ccol *= mix(1.0, 0.5, fwd * dens);
			ccol *= 0.65 + 0.7 * (noise(uv * 2.3 + vec2(TIME * 0.01, 0.0)) * 0.6 + noise(uv * 5.1) * 0.4);   // billows
			// Haze swallows the clouds near the horizon.
			float haze = exp(-yc * 9.0);
			ccol = mix(ccol, col, haze * 0.75);
			float a = dens * smoothstep(-0.02, 0.04, y);
			col = mix(col, ccol, a);
			trans = 1.0 - a * 0.92;
		}
		// The disc itself, glowing through thin cloud.
		float disc = smoothstep(cos(sun_size), cos(sun_size * 0.7), mu);
		col += sun_col * sun_energy * disc * trans;
		COLOR = col;
	}
}
