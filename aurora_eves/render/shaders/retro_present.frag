#version 330 core

uniform sampler2D u_scene_tex;
uniform sampler2D u_ascii_atlas;

uniform vec2 u_phys_res;
uniform vec2 u_virtual_res;
uniform int u_retro_mode;     // 0=pixel, 1=ascii_stipple, 2=crt_soft, 3=smooth
uniform float u_brightness;
uniform float u_dither_strength;
uniform float u_vignette;

in vec2 v_uv;
layout(location = 0) out vec4 frag_color;

float bayer4x4(vec2 pos) {
    int x = int(mod(pos.x, 4.0));
    int y = int(mod(pos.y, 4.0));
    int idx = x + y * 4;
    const float m[16] = float[16](
        0.0/16.0,  8.0/16.0,  2.0/16.0, 10.0/16.0,
        12.0/16.0, 4.0/16.0, 14.0/16.0,  6.0/16.0,
        3.0/16.0, 11.0/16.0,  1.0/16.0,  9.0/16.0,
        15.0/16.0, 7.0/16.0, 13.0/16.0,  5.0/16.0
    );
    return m[idx] - 0.5;
}

// Hue-preserving soft HDR roll-off keeps cyan/emerald/violet/crimson vivid without clipping to white
vec3 soft_filmic(vec3 x) {
    float luma = max(dot(x, vec3(0.2126, 0.7152, 0.0722)), 1e-5);
    float mapped_luma = luma / (1.0 + luma * 0.42);
    vec3 hue_kept = x * (mapped_luma / luma);
    // Gentle desaturation only at extreme surge cores (> 1.6) so blazing pillars glow white-cyan
    float hi = smoothstep(1.25, 2.8, luma);
    vec3 desaturated = mix(hue_kept, vec3(mapped_luma), hi * 0.35);
    return clamp(desaturated, 0.0, 1.0);
}

void main() {
    vec3 col;

    if (u_retro_mode == 1) {
        // ASCII stipple density micro-glyph lattice (6x10 glyph aspect)
        vec2 cell_count = max(vec2(32.0), floor(u_virtual_res / vec2(2.0, 3.0)));
        vec2 cell_uv = (floor(v_uv * cell_count) + 0.5) / cell_count;
        vec2 in_cell = fract(v_uv * cell_count);

        col = texture(u_scene_tex, cell_uv).rgb * u_brightness;
        col = soft_filmic(col);

        float luma = clamp(dot(col, vec3(0.299, 0.587, 0.114)), 0.0, 1.0);
        int g_idx = clamp(int(floor(luma * 9.99)), 0, 9);
        float atlas_u = (float(g_idx) + clamp(in_cell.x, 0.02, 0.98)) / 10.0;
        float glyph = texture(u_ascii_atlas, vec2(atlas_u, clamp(in_cell.y, 0.02, 0.98))).r;

        // Blend crisp stipple glyph texture over luminous base pixel tone
        col = col * (0.48 + 0.72 * glyph);
    } else if (u_retro_mode == 0) {
        // Reference-faithful retro pixel grid: nearest-snapped virtual texel + very subtle row micro-shading
        vec2 snap_uv = (floor(v_uv * u_virtual_res) + 0.5) / u_virtual_res;
        col = texture(u_scene_tex, snap_uv).rgb * u_brightness;
        col = soft_filmic(col);

        float row_phase = fract(v_uv.y * u_virtual_res.y);
        float micro_scan = 1.0 - 0.06 * smoothstep(0.35, 0.95, abs(row_phase - 0.5) * 2.0);
        col *= micro_scan;
    } else if (u_retro_mode == 2) {
        // Soft CRT glow with delicate scanlines
        col = texture(u_scene_tex, v_uv).rgb * u_brightness;
        col = soft_filmic(col);
        float scan = 0.93 + 0.07 * sin(v_uv.y * u_virtual_res.y * 6.283185);
        col *= scan;
    } else {
        // Smooth high-resolution mode
        col = texture(u_scene_tex, v_uv).rgb * u_brightness;
        col = soft_filmic(col);
    }

    // Subtle atmospheric vignette
    if (u_vignette > 0.001) {
        vec2 dv = v_uv - 0.5;
        float vig = 1.0 - dot(dv, dv) * (0.85 * u_vignette);
        col *= clamp(vig, 0.45, 1.0);
    }

    // 4x4 ordered Bayer dithering on virtual pixel grid (or physical pixels in smooth mode)
    if (u_dither_strength > 0.001) {
        vec2 grid_pos = (u_retro_mode == 3) ? gl_FragCoord.xy : floor(v_uv * u_virtual_res);
        float dither = bayer4x4(grid_pos) * (u_dither_strength * (1.0 / 38.0));
        col = clamp(col + dither, 0.0, 1.0);
    }

    frag_color = vec4(col, 1.0);
}
