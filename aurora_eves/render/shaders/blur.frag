#version 330 core

uniform sampler2D u_source_tex;
uniform vec2 u_texel_step;  // (1/w, 0) for horizontal or (0, 1/h) for vertical

in vec2 v_uv;
layout(location = 0) out vec4 frag_color;

void main() {
    // 9-tap separable Gaussian kernel with bilinear sub-texel offsets for smooth bloom
    vec4 sum = texture(u_source_tex, v_uv) * 0.2270270270;
    sum += texture(u_source_tex, v_uv + u_texel_step * 1.3846153846) * 0.3162162162;
    sum += texture(u_source_tex, v_uv - u_texel_step * 1.3846153846) * 0.3162162162;
    sum += texture(u_source_tex, v_uv + u_texel_step * 3.2307692308) * 0.0702702703;
    sum += texture(u_source_tex, v_uv - u_texel_step * 3.2307692308) * 0.0702702703;
    frag_color = sum;
}
