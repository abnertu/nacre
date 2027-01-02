#version 440
// The cloud of the assistant: a ball of smoke that turns, with a glow around
// it. ShaderCloud.qml sets the uniforms by their names.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
  mat4 qt_Matrix;
  float qt_Opacity;
  float presence;
  float thinks;
  float level;
  float glow;
  float turn;
  float drift;
  float body;
  vec2 size;
  vec4 primary;
  vec4 secondary;
  vec4 surface;
};

vec3 hash(vec3 p) {
  p = fract(p * vec3(.1031, .1030, .0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.xxy + p.yxx) * p.zyx) * 2. - 1.;
}

// Gradient noise, about -0.7 to 0.7.
float noise(vec3 p) {
  vec3 i = floor(p), f = p - i, u = f * f * f * (f * (f * 6. - 15.) + 10.);
  return mix(mix(mix(dot(hash(i), f),
                     dot(hash(i + vec3(1, 0, 0)), f - vec3(1, 0, 0)), u.x),
                 mix(dot(hash(i + vec3(0, 1, 0)), f - vec3(0, 1, 0)),
                     dot(hash(i + vec3(1, 1, 0)), f - vec3(1, 1, 0)), u.x),
                 u.y),
             mix(mix(dot(hash(i + vec3(0, 0, 1)), f - vec3(0, 0, 1)),
                     dot(hash(i + vec3(1, 0, 1)), f - vec3(1, 0, 1)), u.x),
                 mix(dot(hash(i + vec3(0, 1, 1)), f - vec3(0, 1, 1)),
                     dot(hash(i + 1.), f - 1.), u.x),
                 u.y),
             u.z);
}

float smoke(vec3 p) {
  return noise(p) + .34 * noise(p * 2.03 + 7.1) + .1 * noise(p * 4.1 + 3.7);
}

void main() {
  vec2 p = (qt_TexCoord0 - .5) * size / body;
  float pulse = .84 + .16 * presence + .17 * level - .05 * thinks;
  vec2 q = p / pulse;
  float r = length(q);

  // The edge: large soft bulges that move with the drift, more of them with
  // sound.
  float bulge = noise(vec3(q * .95 + 3.3, drift * 1.2)) * (.20 + .16 * level) +
                noise(vec3(q * 1.9, drift * 1.7 + 9.)) * .04;
  float d = r + bulge;
  float mask = 1. - smoothstep(.50, 1.12, d);

  // A volume: a point on the ball, turned around a tilted axis.
  float z = sqrt(max(0., 1.25 - min(r * r, 1.25)));
  vec3 s = vec3(q, z);
  float c = cos(turn), n = sin(turn);
  s.xy = mat2(.94, .34, -.34, .94) * s.xy;
  s.xz = mat2(c, n, -n, c) * s.xz;
  vec3 w = vec3(noise(s * .9 + drift), noise(s * .9 + 5.2 - drift),
                noise(s * .9 + 11.7 + drift * .5));
  float f = smoke(s * 1.0 + w * .55 + vec3(0., drift * .6, 0.));
  float g = smoke(s * .85 - w * .45 + vec3(4., -drift * .5, 2.));

  vec3 tone =
      mix(primary.rgb, secondary.rgb, thinks * smoothstep(-.35, .35, g));
  vec3 deep = mix(surface.rgb, tone * tone, .78);
  vec3 pale = mix(tone, vec3(1.), .72);

  float light = smoothstep(-.62, .55, f + .30 * (-q.y * .55 + z * .45 - .2));
  vec3 color = mix(deep, tone, light);
  color = mix(color, secondary.rgb,
              .42 * smoothstep(.05, .6, g) * (1. - thinks * .4));
  float shine = smoothstep(.02, .95, f + .26 * glow + .16 * z - .10 * thinks);
  color =
      mix(color, pale,
          shine * (1. - .75 * smoothstep(.55, 1.05, d)) * (.72 + .2 * glow));
  color += tone * .10 * glow;

  // The glow around it, gone before the border of the region.
  float reach = min(size.x, size.y) * .5 / body;
  float inside =
      1. - smoothstep(reach * .55, reach * 1.02, length(p * vec2(.72, 1.)));
  float halo = exp(-max(r + bulge * .4 - .45, 0.) * 1.5) *
               (.50 + .44 * glow - .12 * thinks) * inside;

  vec3 air = mix(tone, secondary.rgb, .25);
  float alpha = mask * (.97 - .1 * thinks);
  vec4 result =
      vec4(color * alpha, alpha) + vec4(air * halo, halo) * (1. - alpha);
  // Less than one step of 8 bits, against bands.
  float grain = fract(52.9829189 *
                      fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) -
                .5;
  result = clamp(result + grain / 255. * step(.002, result.a), 0., 1.);
  fragColor = result * qt_Opacity * smoothstep(0., 1., presence);
}
