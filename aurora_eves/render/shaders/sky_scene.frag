#version 330 core

uniform sampler2D u_aurora_tex;
uniform sampler2D u_glow_tight_tex;
uniform sampler2D u_glow_wide_tex;
uniform sampler2D u_noise_tex;

uniform vec2 u_virtual_res;
uniform vec2 u_span_slice;   // (offset, scale)
uniform float u_aspect;
uniform float u_horizon;
uniform float u_sim_time;
uniform float u_glow;
uniform float u_star_density;
uniform float u_star_twinkle;
uniform float u_treble;
uniform float u_presence;

uniform vec4 u_ambient_scatter;  // rgb + energy
uniform vec3 u_sky_zenith;
uniform vec3 u_sky_horizon;
uniform vec3 u_sky_mist;
uniform vec3 u_star_primary;
uniform vec3 u_star_secondary;
uniform vec3 u_shooting_star_col;
uniform vec3 u_landscape_near;
uniform vec3 u_landscape_far;
uniform vec3 u_shoreline_col;

uniform float u_village_enabled;
uniform float u_village_density;
uniform float u_village_window_lights;

// Up to 4 shooting stars:
// pos_dir[i] = (start_x, start_y, dir_x, dir_y)
// meta[i]    = (length, progress, brightness, active_flag)
uniform vec4 u_star_pos_dir[4];
uniform vec4 u_star_meta[4];
uniform int u_shooting_star_count;

in vec2 v_uv;
layout(location = 0) out vec4 frag_color;

// Fast deterministic hashes
float hash11(float p) {
    p = fract(p * 0.1031);
    p *= p + 33.33;
    p *= p + p;
    return fract(p);
}

float hash21(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

vec2 hash22(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}

float star_layer(vec2 p, float grid_scale, float density_prob, float size_px) {
    vec2 g = p * grid_scale;
    vec2 cell = floor(g);
    vec2 f = fract(g);
    float rnd = hash21(cell);
    if (rnd > density_prob) return 0.0;

    vec2 j = hash22(cell);
    vec2 star_pos = 0.18 + 0.64 * j;
    float d = length(f - star_pos);

    float radius = (size_px / max(u_virtual_res.y, 240.0)) * grid_scale * (0.7 + 0.7 * j.x);
    float core = smoothstep(radius, radius * 0.12, d);

    // Individual multi-harmonic twinkle
    float phase = j.y * 6.283185 + rnd * 19.0;
    float rate = 1.6 + 2.8 * j.x;
    float tw = 0.68 + 0.32 * sin(u_sim_time * rate + phase) * cos(u_sim_time * (rate * 0.61) - phase * 0.5);
    tw = mix(1.0, tw, clamp(u_star_twinkle, 0.0, 1.5));
    tw *= (1.0 + 0.25 * u_treble * u_presence * (0.5 + 0.5 * sin(u_sim_time * 9.0 + phase)));

    return core * tw * (0.45 + 0.75 * fract(rnd * 37.0));
}

// Compute silhouettes at world X coordinate wx.
// Returns vec4(near_height, far_height, window_light_mask, is_building)
vec4 eval_landscape(float wx) {
    // Far hazy mountain/hill silhouette (smooth organic rolling contours, no sawtooth)
    float far_ridge = 0.036
                    + 0.016 * sin(wx * 0.92 + 0.8)
                    + 0.010 * cos(wx * 2.15 - 1.3)
                    + 0.005 * sin(wx * 4.8 + 2.1)
                    + 0.002 * cos(wx * 9.7 - 0.5);
    float far_h = max(0.016, far_ridge);

    // Near crisp Nordic conifer treeline + lakeside village
    float base_bank = 0.011 + 0.004 * sin(wx * 2.1 + 0.3);

    // Multi-scale overlapping spruce/pine trees forming a rich Nordic shoreline forest
    float tree_h = 0.0;
    for (int layer = 0; layer < 2; ++layer) {
        float freq = (layer == 0) ? 16.0 : 25.0;
        float seed_off = float(layer) * 71.3;
        for (int n = -1; n <= 1; ++n) {
            float cell = floor(wx * freq) + float(n);
            float h_rnd = hash11(cell + seed_off);
            if (h_rnd < 0.16) continue;
            float center = (cell + 0.20 + 0.60 * hash11(cell + seed_off + 9.1)) / freq;
            float dx = abs(wx - center) * freq;
            float w = 0.44 + 0.34 * hash11(cell + seed_off + 3.7);
            if (dx < w) {
                float u = dx / w;
                float peak = (layer == 0 ? 0.020 : 0.014) + 0.026 * pow(h_rnd, 1.45);
                float boughs = 1.0 + 0.13 * sin(u * 13.0 + h_rnd * 6.0);
                float profile = peak * pow(max(0.0, 1.0 - u), 0.72) * boughs;
                tree_h = max(tree_h, profile);
            }
        }
    }

    // Nordic lakeside cottages, cabins, barns, and occasional steeple
    float bldg_h = 0.0;
    float win_mask = 0.0;
    float is_bldg = 0.0;
    if (u_village_enabled > 0.5 && u_village_density > 0.01) {
        float vfreq = 6.2;
        float vcell = floor(wx * vfreq);
        float vrnd = hash11(vcell + 313.7);
        float cluster = 0.5 + 0.5 * sin(vcell * 0.45 + 1.1);
        float spawn_prob = clamp(0.54 * u_village_density * (0.45 + 0.75 * cluster), 0.0, 0.94);
        if (vrnd < spawn_prob) {
            float center = (vcell + 0.25 + 0.5 * hash11(vcell + 401.2)) / vfreq;
            float dx = (wx - center) * vfreq;
            float half_w = 0.14 + 0.11 * hash11(vcell + 419.5);
            if (abs(dx) < half_w) {
                is_bldg = 1.0;
                float wall_h = 0.020 + 0.011 * hash11(vcell + 431.9);
                float roof_h = 0.015 + 0.010 * hash11(vcell + 449.1);
                float ux = abs(dx) / half_w;
                float roof = wall_h + roof_h * (1.0 - ux);

                float chim_x = (hash11(vcell + 467.3) - 0.5) * half_w * 0.9;
                if (abs(dx - chim_x) < 0.028) {
                    roof = max(roof, wall_h + roof_h * 0.85 + 0.007);
                }
                if (hash11(vcell + 499.7) > 0.86 && abs(dx) < half_w * 0.24) {
                    roof = max(roof, wall_h + roof_h + 0.018 * (1.0 - abs(dx) / (half_w * 0.24)));
                }
                bldg_h = roof;

                if (u_village_window_lights > 0.005) {
                    float wx_local = (dx / half_w + 1.0) * 0.5;
                    float w_grid = fract(wx_local * 3.0);
                    float w_col = floor(wx_local * 3.0);
                    if (w_grid > 0.34 && w_grid < 0.66 && hash11(vcell * 7.0 + w_col + 51.0) > 0.38) {
                        win_mask = wall_h;
                    }
                }
            }
        }
    }

    float near_h = base_bank + max(tree_h, bldg_h);
    return vec4(near_h, far_h, win_mask, is_bldg);
}

void main() {
    vec2 uv = v_uv;
    float horizon = u_horizon;

    // World horizontal coordinate preserves proportions on ultrawide and multi-monitor spans
    float world_x = ((uv.x * u_span_slice.y + u_span_slice.x) - 0.5) * u_aspect;

    // 1) Sky vertical gradient + horizon mist + ambient aurora scatter
    float sky_t = clamp((uv.y - horizon) / max(1.0 - horizon, 0.05), 0.0, 1.0);
    vec3 sky = mix(u_sky_horizon, u_sky_zenith, pow(sky_t, 0.68));

    // Low atmospheric mist band near horizon
    float mist = exp(-pow(max(uv.y - horizon, 0.0) / 0.14, 1.35));
    sky = mix(sky, u_sky_mist, mist * 0.52);

    // Real-time aurora atmospheric sky illumination (subtle deep-blue tint, never washes out sky)
    float scatter_h = exp(-max(uv.y - horizon - 0.06, 0.0) * 2.4);
    sky += u_ambient_scatter.rgb * u_ambient_scatter.a * (0.06 + 0.09 * scatter_h);

    // 2) Crisp twinkling procedural starfield (only above horizon)
    if (uv.y > horizon && u_star_density > 0.01) {
        vec2 star_uv = vec2(world_x, uv.y);
        float dens = clamp(u_star_density, 0.0, 2.5);
        float s1 = star_layer(star_uv, 26.0, min(0.55, 0.11 * dens), 1.45);
        float s2 = star_layer(star_uv + vec2(3.7, 1.9), 48.0, min(0.65, 0.16 * dens), 1.10);
        float s3 = star_layer(star_uv + vec2(8.1, 5.3), 85.0, min(0.70, 0.18 * dens), 0.85);

        float hor_fade = smoothstep(horizon + 0.01, horizon + 0.16, uv.y);
        float star_amt = (s1 * 1.15 + s2 * 0.80 + s3 * 0.52) * hor_fade;
        vec3 star_tint = mix(u_star_secondary, u_star_primary, clamp(s1 * 1.4, 0.0, 1.0));
        sky += star_tint * star_amt;
    }

    // 3) Diagonal tapered shooting stars (rendered before aurora & land so water reflects them!)
    if (uv.y > horizon) {
        for (int i = 0; i < 4; ++i) {
            if (i >= u_shooting_star_count) break;
            vec4 pd = u_star_pos_dir[i];
            vec4 mt = u_star_meta[i];
            if (mt.w < 0.5) continue;

            float prog = mt.y;
            float len = mt.x;
            float bright = mt.z;
            // Convert global span position to monitor slice UV
            float sx = (pd.x - u_span_slice.x) / max(u_span_slice.y, 1e-4);
            vec2 head = vec2(sx, pd.y) + pd.zw * (prog * 0.34);
            vec2 tail = head - pd.zw * (len * smoothstep(0.0, 0.25, prog) * (1.0 - 0.55 * prog));

            // Aspect-corrected distance to streak segment
            vec2 p_a = vec2(uv.x * u_aspect, uv.y);
            vec2 a = vec2(tail.x * u_aspect, tail.y);
            vec2 b = vec2(head.x * u_aspect, head.y);
            vec2 ab = b - a;
            float ab2 = max(dot(ab, ab), 1e-6);
            float t_seg = clamp(dot(p_a - a, ab) / ab2, 0.0, 1.0);
            vec2 closest = a + ab * t_seg;
            float dist = length(p_a - closest);

            float px_w = 1.6 / max(u_virtual_res.y, 240.0);
            float core = smoothstep(px_w * 1.5, 0.0, dist);
            float halo = exp(-dist / (px_w * 4.5)) * 0.38;
            float life_fade = smoothstep(0.0, 0.14, prog) * smoothstep(1.0, 0.72, prog);
            float taper = pow(t_seg, 1.65);
            sky += u_shooting_star_col * ((core + halo) * taper * life_fade * bright * 1.55);
        }
    }

    // 4) Composite aurora ribbon pass + tight glow + wide atmospheric halo
    vec3 aurora_sharp = texture(u_aurora_tex, uv).rgb;
    vec3 glow_tight = texture(u_glow_tight_tex, uv).rgb;
    vec3 glow_wide = texture(u_glow_wide_tex, uv).rgb;

    float horizon_aurora_fade = smoothstep(horizon - 0.01, horizon + 0.045, uv.y);
    vec3 aurora_total = aurora_sharp * 0.90 + (glow_tight * 0.34 + glow_wide * 0.20) * u_glow;
    // Slightly dim stars behind dense aurora cores while keeping translucent glow
    float aurora_luma = max(aurora_sharp.r, max(aurora_sharp.g, aurora_sharp.b));
    sky *= mix(1.0, 0.72, clamp(aurora_luma * 0.65, 0.0, 0.45));
    vec3 col = sky + aurora_total * horizon_aurora_fade;

    // 5) Distant & near silhouetted Nordic landscape along the horizon
    if (uv.y >= horizon) {
        float y_above = uv.y - horizon;
        vec4 land = eval_landscape(world_x);
        float near_h = land.x;
        float far_h = land.y;
        float win_h = land.z;

        // Soft pixel-crisp edge
        float edge_px = 1.2 / max(u_virtual_res.y, 240.0);

        if (y_above < far_h + edge_px) {
            float far_mask = 1.0 - smoothstep(far_h - edge_px, far_h + edge_px, y_above);
            vec3 far_col = mix(u_landscape_far, u_sky_mist, 0.18) + u_ambient_scatter.rgb * (0.025 * u_ambient_scatter.a);
            col = mix(col, far_col, far_mask);
        }

        if (y_above < near_h + edge_px) {
            float near_mask = 1.0 - smoothstep(near_h - edge_px, near_h + edge_px, y_above);
            vec3 near_col = u_landscape_near + u_ambient_scatter.rgb * (0.012 * u_ambient_scatter.a);
            // Subtle shoreline rim right at the water edge
            float shore_band = 1.0 - smoothstep(0.0, 0.0045, y_above);
            near_col = mix(near_col, u_shoreline_col, shore_band * 0.65);

            // Optional tiny warm cottage windows (off at 0.0 by default)
            if (win_h > 0.001 && y_above > 0.004 && y_above < win_h * 0.72) {
                float wy_grid = fract((y_above / max(win_h, 0.01)) * 3.0);
                if (wy_grid > 0.35 && wy_grid < 0.72) {
                    near_col = mix(near_col, vec3(1.0, 0.74, 0.36), u_village_window_lights * 0.85);
                }
            }
            col = mix(col, near_col, near_mask);
        }
    }

    frag_color = vec4(col, 1.0);
}
