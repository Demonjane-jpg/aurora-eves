#version 330 core

uniform vec2 u_virtual_res;
uniform vec2 u_span_slice;   // (offset, scale) for multi-monitor spanning
uniform float u_horizon;
uniform float u_sim_time;
uniform float u_flow_phase;
uniform float u_activity;
uniform float u_curtain_height;
uniform float u_curtain_folds;
uniform float u_intensity;
uniform float u_bass;
uniform float u_mids;
uniform float u_treble;
uniform float u_beat;
uniform float u_presence;

// Up to 8 traveling surge waves: x=curtain_idx, y=u_center, z=width, w=envelope
uniform vec4 u_surge_geom[8];
// x=pink_w, y=blue_w, z=white_w, w=crimson_w
uniform vec4 u_surge_color[8];
uniform int u_surge_count;

// Mouse disturbance: x=mx, y=my, z=active, w=strength
uniform vec4 u_mouse;
uniform vec2 u_mouse_vel;

out vec2 v_local_uv;   // x=u along curtain [0..1], y=v vertical [0..1]
out float v_edge_on;
out float v_depth_gain;
out float v_surge;
out vec4 v_surge_mix;  // pink, blue, white, crimson
out float v_curtain_id;
out float v_mouse_glow;

const int STRIPS_PER_CURTAIN = 360;
const int NUM_CURTAINS = 5;

// Evaluate smooth, gracefully undulating curtain 3D path: returns (screen_x, depth_z, base_y)
vec3 eval_curtain(int cid, float u, float fold_scale) {
    float t = u_flow_phase;
    float st = u_sim_time;
    float h = u_horizon;

    float base_y = h + 0.08;
    float span = 1.28;
    float x_shift = 0.0;
    float f1 = 3.6;
    float f2 = 7.4;
    float p1 = 0.0;
    float p2 = 0.0;
    float amp1 = 0.08;
    float amp2 = 0.035;
    float depth_z = 0.2;
    float arch = 0.07;

    if (cid == 0) {
        // Primary sweeping main arc
        base_y = h + 0.105;
        span = 1.36;
        x_shift = -0.02 + 0.03 * sin(st * 0.11);
        f1 = 3.8; f2 = 7.6;
        p1 = t * 0.55 + 0.4;
        p2 = -t * 0.78 + 1.3;
        amp1 = 0.085 * fold_scale;
        amp2 = 0.036 * fold_scale;
        depth_z = 0.14;
        arch = 0.095;
    } else if (cid == 1) {
        // Low wide horizon-hugging ribbon
        base_y = h + 0.055;
        span = 1.48;
        x_shift = 0.03 * cos(st * 0.09);
        f1 = 3.2; f2 = 6.3;
        p1 = -t * 0.42 + 2.1;
        p2 = t * 0.62 + 0.7;
        amp1 = 0.070 * fold_scale;
        amp2 = 0.028 * fold_scale;
        depth_z = 0.40;
        arch = 0.060;
    } else if (cid == 2) {
        // Upper graceful S-curved aurora sheet
        base_y = h + 0.145;
        span = 1.28;
        x_shift = 0.03 * sin(st * 0.13 + 1.7);
        f1 = 4.4; f2 = 8.9;
        p1 = t * 0.65 + 3.4;
        p2 = -t * 0.92 + 2.2;
        amp1 = 0.105 * fold_scale;
        amp2 = 0.042 * fold_scale;
        depth_z = 0.08;
        arch = 0.075;
    } else if (cid == 3) {
        // High soft background veil
        base_y = h + 0.185;
        span = 1.42;
        x_shift = -0.04 * cos(st * 0.08);
        f1 = 3.5; f2 = 6.8;
        p1 = -t * 0.34 + 4.8;
        p2 = t * 0.52 + 3.1;
        amp1 = 0.080 * fold_scale;
        amp2 = 0.030 * fold_scale;
        depth_z = 0.62;
        arch = 0.050;
    } else {
        // Secondary sinuous mid-curtain
        base_y = h + 0.125;
        span = 1.30;
        x_shift = 0.04 * sin(st * 0.10 + 0.9);
        f1 = 4.8; f2 = 9.4;
        p1 = -t * 0.54 + 5.5;
        p2 = t * 0.84 + 4.4;
        amp1 = 0.095 * fold_scale;
        amp2 = 0.038 * fold_scale;
        depth_z = 0.28;
        arch = 0.070;
    }

    float centered = (u - 0.5) * span;
    float fold_wave = amp1 * sin(u * f1 + p1)
                    + amp2 * sin(u * f2 + p2)
                    + 0.014 * fold_scale * sin(u * 14.0 - t * 1.1 + float(cid) * 1.7);

    fold_wave *= (1.0 + 0.22 * u_mids * u_presence);

    float x_world = 0.5 + x_shift + centered + fold_wave;
    float z_wave = 0.5 + 0.5 * cos(u * f1 * 0.92 + p1 + 0.7)
                 + 0.25 * sin(u * f2 * 0.8 + p2);
    float depth = clamp(depth_z + 0.24 * z_wave, 0.0, 1.0);

    float edge_dist = (u - 0.5) * 2.0;
    float y_hem = base_y
                + arch * (1.0 - edge_dist * edge_dist * 0.78)
                + 0.026 * sin(u * 6.2 + t * 0.52 + float(cid) * 2.1)
                + 0.015 * cos(u * 10.8 - t * 0.75 + float(cid));

    float sx = (x_world - u_span_slice.x) / max(u_span_slice.y, 1e-4);
    return vec3(sx, depth, y_hem);
}

void main() {
    int inst = gl_InstanceID;
    int cid = inst / STRIPS_PER_CURTAIN;
    int strip_idx = inst - cid * STRIPS_PER_CURTAIN;

    int corner = gl_VertexID;
    float side = (corner == 1 || corner == 2 || corner == 4) ? 1.0 : 0.0;
    float v = (corner == 2 || corner == 4 || corner == 5) ? 1.0 : 0.0;

    float u0 = float(strip_idx) / float(STRIPS_PER_CURTAIN);
    float u1 = float(strip_idx + 1) / float(STRIPS_PER_CURTAIN);
    float u_mid = 0.5 * (u0 + u1);

    float fold_scale = u_curtain_folds * (0.85 + 0.25 * u_activity);
    vec3 p0 = eval_curtain(cid, u0, fold_scale);
    vec3 p1 = eval_curtain(cid, u1, fold_scale);

    float raw_dx = p1.x - p0.x;
    float abs_dx = abs(raw_dx);
    float tiny_thresh = 0.45 / max(u_virtual_res.x, 320.0);
    float sx;
    float overlap_norm;
    if (abs_dx >= tiny_thresh) {
        // Exact shared endpoints eliminate double-additive rasterization seam moire
        sx = mix(p0.x, p1.x, side);
        overlap_norm = 1.0;
    } else {
        float half_w = 0.5 * tiny_thresh;
        float sx_mid = 0.5 * (p0.x + p1.x);
        sx = sx_mid + (side * 2.0 - 1.0) * half_w;
        overlap_norm = clamp(abs_dx / tiny_thresh, 0.08, 1.0);
    }

    // Gentle luminous edge-on fold enhancement without razor-thin laser spikes
    float cover = abs_dx * max(u_virtual_res.x, 320.0) * 0.28;
    float edge_on = min(1.50, 0.85 + 0.65 * exp(-cover / 0.35)) * overlap_norm;

    float y_hem = mix(p0.z, p1.z, side);
    float depth = mix(p0.y, p1.y, side);

    float surge_total = 0.0;
    vec4 surge_colors = vec4(0.0);
    for (int i = 0; i < 8; ++i) {
        if (i >= u_surge_count) break;
        vec4 g = u_surge_geom[i];
        int target_c = int(round(g.x));
        if (target_c != cid) continue;
        float du = abs(u_mid - g.y);
        du = min(du, 1.0 - du);
        float w = max(g.z, 0.08);
        float local_s = g.w * exp(-(du * du) / (2.0 * w * w));
        surge_total += local_s;
        surge_colors += u_surge_color[i] * local_s;
    }
    surge_total = clamp(surge_total, 0.0, 1.8);
    if (surge_total > 1e-4) {
        surge_colors /= surge_total;
    }

    float mouse_glow = 0.0;
    if (u_mouse.z > 0.01 && u_mouse.w > 0.01) {
        vec2 m_pos = u_mouse.xy;
        vec2 d = vec2(sx - m_pos.x, y_hem + 0.07 - m_pos.y);
        float dist2 = dot(d, d);
        float influence = exp(-dist2 / 0.018) * u_mouse.z * u_mouse.w;
        sx += (d.x * 0.12 + u_mouse_vel.x * 0.012) * influence;
        y_hem += 0.020 * influence;
        mouse_glow = 0.45 * influence;
    }

    // Smooth curtain height (avoid harsh local step jumps during surges)
    float audio_height = 1.0 + (0.28 * u_bass + 0.16 * u_beat) * u_presence;
    float curtain_h = (0.195 + 0.085 * u_activity + 0.045 * min(surge_total, 1.0))
                    * u_curtain_height
                    * audio_height
                    * mix(1.06, 0.72, depth);

    float bottom_skirt = 0.022;
    float y_pos = (y_hem - bottom_skirt) + v * (curtain_h + bottom_skirt);

    float zenith_lean = (sx - 0.5) * 0.06 * v * mix(1.0, 0.62, depth);
    float final_x = sx + zenith_lean;

    float end_fade = smoothstep(0.0, 0.15, u_mid) * smoothstep(1.0, 0.85, u_mid);
    float depth_gain = mix(1.0, 0.44, depth) * end_fade;

    v_local_uv = vec2(mix(u0, u1, side), v);
    v_edge_on = edge_on;
    v_depth_gain = depth_gain;
    v_surge = surge_total;
    v_surge_mix = surge_colors;
    v_curtain_id = float(cid);
    v_mouse_glow = mouse_glow;

    gl_Position = vec4(final_x * 2.0 - 1.0, y_pos * 2.0 - 1.0, 0.0, 1.0);
}
