#version 330 core

uniform sampler2D u_noise_tex;
uniform float u_ray_phase;
uniform float u_sim_time;
uniform float u_activity;
uniform float u_intensity;
uniform float u_ray_sharpness;
uniform float u_color_shift;
uniform float u_bass;
uniform float u_mids;
uniform float u_treble;
uniform float u_beat;
uniform float u_presence;

uniform vec3 u_col_hem;
uniform vec3 u_col_hem_alt;
uniform vec3 u_col_body;
uniform vec3 u_col_violet;
uniform vec3 u_col_crimson;
uniform vec3 u_col_surge_white;
uniform vec3 u_col_surge_pink;
uniform vec3 u_col_surge_blue;

in vec2 v_local_uv;
in float v_edge_on;
in float v_depth_gain;
in float v_surge;
in vec4 v_surge_mix;
in float v_curtain_id;
in float v_mouse_glow;

layout(location = 0) out vec4 frag_color;

vec3 shift_hue(vec3 col, float shift) {
    if (abs(shift) < 0.001) return col;
    float angle = shift * 3.14159265;
    const vec3 k = vec3(0.577350269);
    float c = cos(angle);
    float s = sin(angle);
    return col * c + cross(k, col) * s + k * dot(k, col) * (1.0 - c);
}

void main() {
    float u = v_local_uv.x;
    float v = v_local_uv.y;

    // Dual-layer scrolling vertical light rays (sharp vertical pillars separated by translucent dark gaps)
    float cid_off = v_curtain_id * 0.237;
    float fine_n = texture(u_noise_tex, vec2(u * 4.4 + u_ray_phase * 0.045 + cid_off, v * 0.12 + u_sim_time * 0.012)).r;
    float coarse_n = texture(u_noise_tex, vec2(u * 1.65 - u_ray_phase * 0.025 + cid_off * 1.7, v * 0.08 - u_sim_time * 0.008)).g;
    float shimmer_n = texture(u_noise_tex, vec2(u * 7.2 - u_ray_phase * 0.07, v * 0.18 + u_sim_time * 0.03)).a;

    float sharp = clamp(u_ray_sharpness + 0.35 * u_treble * u_presence, 0.2, 2.5);
    float ray_raw = 0.56 * fine_n + 0.29 * coarse_n + 0.15 * shimmer_n;
    float rays = pow(clamp(ray_raw * 1.24, 0.0, 1.0), 1.45 + 1.15 * sharp);
    rays = mix(0.14 + 0.86 * rays, 0.08 + 1.12 * rays, clamp(v_surge * 0.7, 0.0, 1.0));

    // Vertical emission profile:
    // 1) Soft underside fade + crisp glowing lower hem around v=0.09..0.16
    float underside = smoothstep(0.0, 0.14, v);
    float hem_band = smoothstep(0.03, 0.11, v) * exp(-max(v - 0.11, 0.0) * 14.0);
    // 2) Translucent upward ray body
    float body_band = underside * exp(-max(v - 0.11, 0.0) * (3.1 - 0.55 * min(v_surge, 1.1)));
    // 3) Soft violet crown in upper mid-to-top
    float violet_band = smoothstep(0.24, 0.50, v) * exp(-max(v - 0.50, 0.0) * 3.6);
    // 4) Crimson/magenta upper tips during high surges or strong treble
    float crimson_enable = clamp(0.14 * u_activity + 0.85 * v_surge + 0.50 * v_surge_mix.w + 0.38 * u_treble * u_presence, 0.0, 1.3);
    float crimson_band = smoothstep(0.42, 0.72, v) * smoothstep(1.0, 0.80, v) * crimson_enable;

    // Hem alternates smoothly between emerald-cyan and bright aqua
    float alt_mix = 0.5 + 0.5 * sin(u * 9.0 + u_sim_time * 0.4 + v_curtain_id);
    vec3 hem_col = mix(u_col_hem, u_col_hem_alt, alt_mix * 0.55);

    float s_amt = clamp(v_surge, 0.0, 1.0);
    hem_col = mix(hem_col, u_col_surge_pink, clamp(v_surge_mix.x * s_amt * 0.68, 0.0, 0.78));
    hem_col = mix(hem_col, u_col_surge_blue, clamp(v_surge_mix.y * s_amt * 0.62, 0.0, 0.75));
    hem_col = mix(hem_col, u_col_surge_white, clamp(v_surge_mix.z * s_amt * 0.72, 0.0, 0.82));

    vec3 body_col = mix(u_col_body, hem_col, 0.30);
    vec3 violet_col = mix(u_col_violet, u_col_surge_pink, clamp(v_surge_mix.x * s_amt * 0.35, 0.0, 0.5));
    vec3 crimson_col = u_col_crimson;

    float audio_energy = 0.45 * u_bass + 0.35 * u_mids + 0.20 * u_treble;
    float audio_hem = 1.0 + (0.45 * u_bass + 0.42 * u_beat) * u_presence;
    float audio_body = 1.0 + (0.35 * u_mids + 0.22 * audio_energy) * u_presence;
    float audio_upper = 1.0 + (0.45 * u_treble + 0.25 * u_mids) * u_presence;

    vec3 rgb = vec3(0.0);
    rgb += hem_col * hem_band * (0.65 + 0.60 * rays) * audio_hem;
    rgb += body_col * body_band * (0.08 + 0.88 * rays) * audio_body;
    rgb += violet_col * violet_band * (0.20 + 0.85 * rays) * (0.45 + 0.65 * u_activity + 0.55 * s_amt) * audio_upper;
    rgb += crimson_col * crimson_band * (0.18 + 1.05 * rays) * audio_upper;

    // Luminous white-cyan core pillar inside intense surges
    float white_pillar = v_surge_mix.z * s_amt * body_band * pow(rays, 1.55) * 0.72;
    rgb += u_col_surge_white * white_pillar;

    // Smooth upper fade guarantees zero hard rectangular curtain top edges
    float top_fade = smoothstep(1.0, 0.66, v) * pow(max(0.0, 1.0 - v * 0.85), 0.7);
    float total_gain = 0.34
                     * v_depth_gain
                     * v_edge_on
                     * u_intensity
                     * (0.44 + 0.52 * u_activity + 0.48 * s_amt + v_mouse_glow)
                     * top_fade;

    rgb = shift_hue(rgb * total_gain, u_color_shift);

    float alpha = clamp(max(rgb.r, max(rgb.g, rgb.b)), 0.0, 1.0);
    frag_color = vec4(rgb, alpha);
}
