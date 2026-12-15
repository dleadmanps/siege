// The aiming preview's arc, ring and beam: unlit, two-sided, fog-free and pushed past white so
// the glow picks it out against a fiery sky. `fade` brings it in and out.
shader_type spatial;
render_mode unshaded, cull_disabled, blend_mix, depth_draw_never, fog_disabled, shadows_disabled;

uniform vec3 color : source_color = vec3(1.0, 0.92, 0.7);
uniform float energy = 3.0;
uniform float opacity = 0.9;
uniform float fade = 1.0;
uniform bool dashes = false;      // the arc: marching dashes from the sling toward the target

varying float along;

void vertex() {
	along = UV.x;
}

void fragment() {
	float a = opacity * fade;
	if (dashes) {
		a *= step(0.35, fract(along * 0.25 - TIME * 1.6));
	}
	ALBEDO = color * energy;
	ALPHA = a;
}
