// Photoscanned rock (tools/build_rocks.py): scan albedo, the full scan baked into a tangent-space normal
// map, Poly Haven ARM (AO, roughness, metal). Rocks near the river get a wet, darker, glossier skirt
// that follows the water line in world space, so the same instanced mesh is dry up on the valley floor.
shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D arm_tex : hint_default_white, filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec3 tint : source_color = vec3(1.0);
uniform float saturation : hint_range(0.0, 1.5) = 0.75;
uniform float brightness : hint_range(0.2, 2.0) = 0.85;
uniform float normal_strength : hint_range(0.0, 2.0) = 1.1;
uniform float ao_strength : hint_range(0.0, 1.0) = 0.8;
uniform float roughness_scale : hint_range(0.5, 1.5) = 1.05;
uniform float roughness_floor : hint_range(0.0, 1.0) = 0.55;   // dry rock is never glossy
// Wet skirt: fully wet below wet_level, dry above wet_level + wet_band (world metres).
uniform float wet_level = 9.1;
uniform float wet_band = 0.4;
uniform float wet_darken : hint_range(0.0, 1.0) = 0.55;
uniform float wet_roughness : hint_range(0.0, 1.0) = 0.22;
// Grime where the rock meets the ground (object space: the origin is set into the ground).
uniform float base_grime : hint_range(0.0, 1.0) = 0.35;

varying vec3 world_pos;
varying float local_y;

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	local_y = VERTEX.y;
}

float hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float vnoise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}

void fragment() {
	vec3 c = texture(albedo_tex, UV).rgb;
	float l = dot(c, vec3(0.299, 0.587, 0.114));
	c = mix(vec3(l), c, saturation) * tint * brightness;
	vec3 arm = texture(arm_tex, UV).rgb;
	float rough = clamp(max(arm.g * roughness_scale, roughness_floor), 0.0, 1.0);

	// A ragged wet line: noise along the bank plus a little from the stone's own light/dark pattern.
	float edge = wet_level + wet_band * (0.55 * vnoise(world_pos.xz * 1.7) + 0.45 * (1.0 - l));
	float wet = 1.0 - smoothstep(edge - 0.12, edge + 0.12, world_pos.y);
	c *= mix(1.0, 1.0 - wet_darken, wet);
	rough = mix(rough, wet_roughness, wet);

	// Earth stain at the foot of the rock.
	float g = 1.0 - smoothstep(-0.05, 0.35, local_y);
	c *= 1.0 - base_grime * g;

	ALBEDO = c;
	ROUGHNESS = rough;
	SPECULAR = mix(0.4, 0.6, wet);
	AO = mix(1.0, arm.r, ao_strength);
	AO_LIGHT_AFFECT = 0.3;
	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = normal_strength;
}
