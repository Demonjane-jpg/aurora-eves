#version 330 core

uniform sampler2D u_sky_scene_tex;
uniform sampler2D u_noise_tex;

uniform vec2 u_virtual_res;
uniform vec2 u_span_slice;
uniform float u_aspect;
uniform float u_horizon;
uniform float u_sim_time;

uniform float u_water_reflection;
uniform float u_ripple_intensity;
uniform float u_ripple_speed;
uniform float u_water_glints;
uniform float u_water_striation;
uniform float u_snowfall;

uniform float u_bass;
uniform float u_treble;
uniform float u_presence;

uniform vec3 u_water_deep;
uniform vec3 u_water_shallow;
uniform vec3 u_water_highlight;
uniform vec4 u_ambient_scatter;

// Up to 16 circular expanding mouse water ripples: (x, y, age, strength)
uniform vec4 u_ripples[16];
uniform int u_ripple_count;

in vec2 v_uv;
layout(location = 0) out vec4 frag_color;

float snow_hash21(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

vec2 snow_hash22(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}

float eval_snow(vec2 uv, float aspect, float t, float amount) {
    if (amount <= 0.001) return 0.0;
    float acc = 0.0;
    for (int layer = 0; layer < 3; ++layer) {
        float fl = float(layer);
        float scale = (layer == 0) ? 16.0 : ((layer == 1) ? 26.0 : 40.0);
        float fall_spd = (layer == 0) ? 0.105 : ((layer == 1) ? 0.072 : 0.046);
        float sway_amp = (layer == 0) ? 0.032 : ((layer == 1) ? 0.022 : 0.014);
        float prob = clamp((0.18 + 0.06 * fl) * amount, 0.0, 0.72);

        vec2 p = vec2(uv.x * aspect, uv.y);
        p.y += t * fall_spd;
        p.x += sin(t * (0.75 + 0.25 * fl) + p.y * 2.8 + fl * 2.1) * sway_amp;

        vec2 g = p * scale;
        vec2 cell = floor(g);
        vec2 f = fract(g);
        float rnd = snow_hash21(cell + fl * 53.7);
        if (rnd > prob) continue;

        vec2 j = snow_hash22(cell + fl * 19.3);
        vec2 center = 0.22 + 0.56 * j;
        center.x += 0.12 * sin(t * (1.8 + j.y * 2.0) + rnd * 6.28318);
        float d = length(f - center);
        float rad = ((layer == 0 ? 1.55 : (layer == 1 ? 1.25 : 0.95)) / max(u_virtual_res.y, 240.0)) * scale;
        float flake = smoothstep(rad, rad * 0.22, d);
        float bright = (layer == 0 ? 0.95 : (layer == 1 ? 0.68 : 0.45)) * (0.65 + 0.35 * j.x);
        acc += flake * bright;
    }
    return clamp(acc, 0.0, 1.2);
}

void main() {
    vec2 uv = v_uv;
    float horizon = u_horizon;

    if (uv.y >= horizon) {
        vec3 sky_col = texture(u_sky_scene_tex, uv).rgb;
        if (u_snowfall > 0.001) {
            float snow = eval_snow(uv, u_aspect, u_sim_time, u_snowfall);
            vec3 snow_tint = mix(vec3(0.92, 0.96, 1.0), u_ambient_scatter.rgb + vec3(0.55), 0.18);
            sky_col += snow_tint * snow * 0.85;
        }
        frag_color = vec4(sky_col, 1.0);
        return;
    }

    // Distance below horizon & perspective depth onto the Arctic lake plane
    float py = max(horizon - uv.y, 0.0012);
    float dist_norm = clamp(py / max(horizon, 0.05), 0.0, 1.0);
    float z = 0.52 / (py + 0.012);

    float wx = ((uv.x * u_span_slice.y + u_span_slice.x) - 0.5) * u_aspect;
    float lake_x = wx * (0.65 + 0.25 * z);

    // Slow undulating horizontal wave field (matching reference water bands)
    float t = u_sim_time * u_ripple_speed;
    float bass_swell = 1.0 + 0.35 * u_bass * u_presence;

    float n_broad = texture(u_noise_tex, vec2(lake_x * 0.26 + t * 0.015, z * 0.095 - t * 0.032)).b;
    float n_fine = texture(u_noise_tex, vec2(lake_x * 0.82 - t * 0.028, z * 0.24 + t * 0.055)).r;
    float n_shimmer = texture(u_noise_tex, vec2(lake_x * 1.45 + t * 0.04, z * 0.38 - t * 0.07)).a;

    // Signature horizontal ripple troughs & bright horizontal wave striations
    float wave_a = sin(z * 2.4 - t * 1.15 + n_broad * 4.8 + lake_x * 0.9);
    float wave_b = sin(z * 5.6 + t * 1.45 + n_fine * 5.2 - lake_x * 1.6);
    float wave_c = sin(py * 135.0 - t * 1.6 + (n_broad - 0.5) * 3.5);
    float ripple_signal = 0.46 * wave_a + 0.32 * wave_b + 0.22 * wave_c;

    // Interactive circular expanding mouse water ripples
    vec2 mouse_disp = vec2(0.0);
    float mouse_crest = 0.0;
    for (int i = 0; i < 16; ++i) {
        if (i >= u_ripple_count) break;
        vec4 rp = u_ripples[i];
        float age = rp.z;
        float strength = rp.w;
        float r_sx = (rp.x - u_span_slice.x) / max(u_span_slice.y, 1e-4);
        vec2 delta = vec2((uv.x - r_sx) * u_aspect, (uv.y - rp.y) * 1.75);
        float d = length(delta);
        float radius = age * 0.145;
        float ring_dist = d - radius;
        float env = exp(-age * 1.35) * exp(-(ring_dist * ring_dist) / 0.00055);
        float osc = sin(ring_dist * 170.0 - age * 8.5);
        vec2 dir = (d > 1e-4) ? (delta / d) : vec2(0.0, 1.0);
        mouse_disp += dir * (osc * env * strength * 0.0085);
        mouse_crest += max(0.0, osc) * env * strength;
    }

    // Perspective-scaled reflection distortion (calmer right near shoreline, deeper troughs foreground)
    float rip_amp = u_ripple_intensity * bass_swell * (0.35 + 0.85 * dist_norm);
    float disp_x = ((n_fine - 0.5) * 0.012 + wave_b * 0.0045) * rip_amp + mouse_disp.x;
    float disp_y = (ripple_signal * 0.014 + (n_broad - 0.5) * 0.010) * rip_amp + mouse_disp.y;

    // Mirrored sky coordinate above horizon (naturally reflects treeline shadow, aurora, stars, shooting stars!)
    float ref_y = horizon + py + disp_y;
    vec2 ref_uv = vec2(clamp(uv.x + disp_x, 0.002, 0.998), clamp(ref_y, horizon + 0.001, 0.996));

    // 5-tap anisotropic vertical reflection filter to replicate glossy broken water reflections
    float spread = (0.003 + 0.010 * dist_norm) * clamp(u_ripple_intensity, 0.2, 2.0);
    vec3 refl = texture(u_sky_scene_tex, ref_uv).rgb * 0.36;
    refl += texture(u_sky_scene_tex, vec2(ref_uv.x, clamp(ref_uv.y + spread, horizon + 0.001, 0.996))).rgb * 0.22;
    refl += texture(u_sky_scene_tex, vec2(ref_uv.x, clamp(ref_uv.y - spread, horizon + 0.001, 0.996))).rgb * 0.22;
    refl += texture(u_sky_scene_tex, vec2(clamp(ref_uv.x + spread * 0.45, 0.002, 0.998), ref_uv.y)).rgb * 0.10;
    refl += texture(u_sky_scene_tex, vec2(clamp(ref_uv.x - spread * 0.45, 0.002, 0.998), ref_uv.y)).rgb * 0.10;

    // Deep Arctic water body gradient + ambient aurora tint
    vec3 water_base = mix(u_water_shallow, u_water_deep, pow(dist_norm, 0.72));
    water_base += u_ambient_scatter.rgb * (0.045 * u_ambient_scatter.a);

    // Reference-style horizontal striated wave bands (dark glossy troughs & illuminated crests)
    float striation = 0.5 + 0.5 * ripple_signal;
    float band_mod = mix(1.0, 0.38 + 0.98 * smoothstep(0.18, 0.86, striation), u_water_striation);

    // Realistic Fresnel reflection factor (strong near grazing horizon, crisp dark troughs closer to viewer)
    float fresnel = mix(0.58, 0.88, pow(1.0 - dist_norm, 1.35)) * u_water_reflection;
    vec3 water_col = mix(water_base, refl * band_mod, clamp(fresnel, 0.0, 1.0));

    // Darken shoreline treeline shadow band just under the horizon
    float shore_shadow = smoothstep(0.0, 0.022, py);
    water_col *= mix(0.62, 1.0, shore_shadow);

    // Crisp horizontal glistening ripple crests & water glints (like the video's shimmering cyan/white streaks)
    float refl_luma = dot(refl, vec3(0.25, 0.55, 0.20));
    float crest_mask = smoothstep(0.60, 0.95, striation) * smoothstep(0.46, 0.84, n_shimmer);
    float glint_sparkle = pow(max(0.0, n_shimmer * 0.72 + n_fine * 0.38 - 0.36), 3.4);
    float treble_glint = 1.0 + 0.55 * u_treble * u_presence;

    vec3 glint_tint = mix(u_water_highlight, refl + vec3(0.18), 0.35);
    water_col += glint_tint * (crest_mask * 0.16 + glint_sparkle * 0.42) * (0.20 + 0.88 * refl_luma) * u_water_glints * treble_glint;

    // Mouse ripple highlight ring
    water_col += u_water_highlight * (mouse_crest * 0.36 * (0.4 + 0.8 * refl_luma));

    // Tiny subtle dark shoreline seam right at py -> 0
    float seam = 1.0 - smoothstep(0.0, 0.0025, py);
    water_col = mix(water_col, u_water_deep * 0.55, seam * 0.75);

    // Gentle foreground snowflakes drifting softly over the winter lake
    if (u_snowfall > 0.001) {
        float snow = eval_snow(uv, u_aspect, u_sim_time, u_snowfall);
        vec3 snow_tint = mix(vec3(0.88, 0.94, 1.0), u_ambient_scatter.rgb + vec3(0.5), 0.22);
        water_col += snow_tint * snow * 0.65;
    }

    frag_color = vec4(water_col, 1.0);
}
