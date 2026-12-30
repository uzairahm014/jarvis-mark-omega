"use strict";
/* JARVIS native core - the hologram itself, drawn on the GPU (WebGL2).
   One energy sphere on a deep blue field: warped plasma inside a glass shell, tilted light rings
   that pass behind and in front of it, and a particle shell that reacts to voice and hands.
   holo.js feeds it the live state every frame; if WebGL2 is missing, holo.js draws its 2D version. */
const HoloGL = (() => {
  const VS = `#version 300 es
  in vec2 p; void main(){ gl_Position = vec4(p, 0., 1.); }`;

  const FS = `#version 300 es
  precision highp float;
  out vec4 o;
  uniform vec2 uRes; uniform vec2 uC; uniform float uUnit;
  uniform float uT, uE, uLive, uThink, uBoot, uScan, uYaw, uPitch;
  uniform vec3 uHand;            // x, y (sphere space), strength
  uniform vec2 uRip[4];          // progress, strength
  uniform vec3 uTint;

  float h31(vec3 p){ p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
  float n3(vec3 p){
    vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
    return mix(mix(mix(h31(i), h31(i + vec3(1,0,0)), f.x), mix(h31(i + vec3(0,1,0)), h31(i + vec3(1,1,0)), f.x), f.y),
               mix(mix(h31(i + vec3(0,0,1)), h31(i + vec3(1,0,1)), f.x), mix(h31(i + vec3(0,1,1)), h31(i + vec3(1,1,1)), f.x), f.y), f.z);
  }
  float fbm(vec3 p){ float a = .5, s = 0.; for (int i = 0; i < 4; i++){ s += a * n3(p); p = p * 2.03 + 7.1; a *= .5; } return s; }
  mat3 rot(float y, float x){
    float cy = cos(y), sy = sin(y), cx = cos(x), sx = sin(x);
    return mat3(cy, 0., -sy, 0., 1., 0., sy, 0., cy) * mat3(1., 0., 0., 0., cx, sx, 0., -sx, cx);
  }
  // thin glowing filaments: bright where warped noise crosses its middle value
  float fil(vec3 q, float w){
    vec3 d = vec3(fbm(q + uT * .11), fbm(q.yzx - uT * .09), fbm(q.zxy + 3.));
    float v = fbm(q * 1.25 + d * 1.9);
    return w / (abs(v - .5) + w);
  }
  // one light ring of radius r in a tilted plane; returns brightness, depth in z
  vec2 ring(vec2 p, float r, vec3 n, float w, float dash, float spin){
    float z = -(n.x * p.x + n.y * p.y) / n.z;
    vec3 q = vec3(p, z);
    float d = abs(length(q) - r);
    vec3 u = normalize(cross(n, vec3(0., 1., .01))), v = cross(n, u);
    float a = atan(dot(q, v), dot(q, u)) + spin;
    float m = dash < .5 ? 1. : smoothstep(.12, .2, abs(fract(a / 6.28318 * dash) - .5) * 2.);
    float comet = pow(.5 + .5 * cos(a - uT * 1.1), 14.);
    float k = abs(n.z) * .85 + .15;                       // keep edge-on rings thin
    float b = (w * k / (d * k + w * .5)) * smoothstep(.10, 0., d * k);
    return vec2(b * (.45 * m + 1.7 * comet), z);
  }

  void main(){
    vec2 p = (gl_FragCoord.xy - uC) / uUnit;                // sphere radius is about 1
    vec2 s = gl_FragCoord.xy / uRes;
    float r = length(p);

    // blue field: deep, softly moving, brighter behind the sphere
    float cloud = fbm(vec3(p * .55, uT * .035));
    vec3 col = mix(vec3(.002, .016, .060), vec3(.010, .085, .270), exp(-r * r * .20));
    col += vec3(.0, .060, .190) * cloud * exp(-r * .42);
    col += uTint * (.20 + .26 * uE) * exp(-max(0., r - .9) * 2.3) * uBoot;
    // slow projector scan lines give the field a hologram texture
    col *= .965 + .035 * sin(gl_FragCoord.y * 1.55 - uT * 3.);

    // sphere surface breathes with the voice and swells toward the hand
    float ang = atan(p.y, p.x);
    float wob = uLive * (.050 * sin(ang * 5. + uT * 7.) + .032 * sin(ang * 9. - uT * 11.) + .018 * sin(ang * 17. + uT * 19.));
    wob += .010 * sin(ang * 3. + uT * .8);
    float toHand = uHand.z * .20 * pow(max(0., dot(normalize(p + 1e-4), normalize(uHand.xy + 1e-4))), 6.) * min(1., length(uHand.xy));
    float R = (.90 + .05 * uLive + wob + toHand) * smoothstep(0., .8, uBoot);
    R = max(R, .001);
    float x = r / R;
    float aa = 2.5 / uUnit;
    float inside = smoothstep(R + aa, R - aa, r);
    mat3 M = rot(uYaw, uPitch);

    vec3 orb = vec3(0.);
    if (x < 1.02){
      float zf = sqrt(max(0., 1. - x * x));
      vec3 sp = vec3(p / R, zf);
      float fres = pow(1. - zf, 2.6);
      // glass body over the blue field: not fully transparent
      orb = mix(vec3(.004, .040, .150), vec3(.0, .115, .36), zf * zf);
      // plasma at four depths, each turning at its own rate, so it reads as volume
      float speed = .16 + uThink * .7;
      for (int i = 0; i < 4; i++){
        float k = float(i) / 3.;
        vec3 q = vec3(sp.xy, mix(zf, -zf, k)) * mix(1., .72, k);
        q = rot(uT * speed * (.5 + .35 * k), .0) * (M * q);
        float f = fil(q * (1.35 + .25 * k) + float(i) * 4.7, .020 + .016 * uE);
        float fade = mix(1., .32, k) * (.55 + .45 * zf);
        orb += mix(uTint, vec3(.62, .93, 1.), f * f) * f * f * fade * (.50 + .85 * uE + .5 * uLive);
      }
      // fine latitude / longitude lattice etched on the front of the shell
      vec3 g = M * sp;
      float lon = atan(g.x, g.z), lat = asin(clamp(g.y, -1., 1.));
      float fw = 1.4 / (uUnit * max(.18, zf));
      float la = abs(fract(lat * 5.73 + .5) - .5) / 5.73, lo = abs(fract(lon * 3.8197 + .5) - .5) / 3.8197 * cos(lat);
      orb += uTint * .20 * (smoothstep(fw * 1.6, 0., la) + smoothstep(fw * 1.6, 0., lo)) * (.35 + .65 * zf);
      // white-hot heart
      float hr = r / (.30 + .10 * uLive + .03 * sin(uT * 2.1));
      orb += vec3(.55, .88, 1.) * exp(-hr * hr * 2.4) * (.50 + .75 * uE);
      orb += vec3(.95, .99, 1.) * exp(-hr * hr * 13.) * (.55 + .55 * uE);
      // rim light, stronger at the upper left like a real glass ball
      float key = .72 + .45 * dot(normalize(p + 1e-4), normalize(vec2(-.55, .8)));
      orb += mix(uTint, vec3(.75, .96, 1.), .45) * fres * (1.05 + .9 * uE) * key;
      vec3 hv = normalize(vec3(-.42, .58, .75));
      orb += vec3(.8, .95, 1.) * pow(max(0., dot(sp, hv)), 70.) * .38;
    }
    col = mix(col, orb, inside);
    // tight halo right outside the shell
    col += mix(uTint, vec3(.7, .95, 1.), .3) * (1. - inside) * exp(-(r - R) * 15.) * (.42 + .5 * uE) * uBoot;

    // tilted rings: hidden where they pass behind the sphere
    float gr = smoothstep(.35, 1., uBoot);
    if (gr > 0. && r < 2.2){
      float sy = uYaw * .5;
      vec3 n1 = normalize(vec3(.30 * sin(uT * .21 + sy), .93, .36 + .08 * sin(uT * .3) + uPitch * .3));
      vec3 n2 = normalize(vec3(.78, .46 * cos(uT * .17 + sy), .42));
      vec3 n3v = normalize(vec3(-.70, .55, .40 + .10 * sin(uT * .24 + sy)));
      float zS = sqrt(max(0., R * R - r * r));
      vec2 a = ring(p, mix(.4, 1.24, gr), n1, .0062, 0., uT * .25);
      vec2 b = ring(p, mix(.4, 1.38, gr), n2, .0044, 36., -uT * .16);
      vec2 c = ring(p, mix(.4, 1.52, gr), n3v, .0040, 3., uT * (.30 + uThink * 1.4));
      float va = r < R && a.y < zS ? .10 : 1., vb = r < R && b.y < zS ? .10 : 1., vc = r < R && c.y < zS ? .10 : 1.;
      col += mix(uTint, vec3(.75, .96, 1.), .5) * (a.x * va + b.x * vb * .8 + c.x * vc) * (.62 + .70 * uE) * gr;
    }

    // voice corona: spectrum-like spokes that exist only while someone is talking
    float sect = ang / 6.28318 * 120.;
    float id = floor(sect), fr = abs(fract(sect) - .5);
    float amp = uLive * (.05 + .26 * pow(n3(vec3(id * .43, uT * 5.5, 2.)), 2.2));
    float in0 = 1.62;
    col += uTint * 1.5 * smoothstep(.30, .16, fr) * smoothstep(in0 + amp, in0 + amp - .02, r) * smoothstep(in0 - .012, in0, r) * step(.012, amp);

    // shockwaves
    for (int i = 0; i < 4; i++){
      if (uRip[i].y <= 0.) continue;
      float q = uRip[i].x, d = abs(r - (.9 + q * 2.6));
      col += mix(uTint, vec3(.8, .97, 1.), .4) * uRip[i].y * pow(1. - q, 2.2) * (.010 / (d + .010)) * .85;
    }
    // full-height scan sheet on a double tap
    if (uScan > 0.){
      float y = mix(-1.9, 1.9, 1. - uScan), d = p.y - y;
      col += uTint * (exp(-abs(d) * 60.) * 1.1 + step(0., d) * exp(-d * 5.) * .22) * smoothstep(1.9, .6, abs(p.x)) * min(1., uScan * 4.);
    }

    col *= 1. - .42 * smoothstep(.45, 1.05, length(s - .5) * 1.25);
    col = 1. - exp(-col * 1.35);                            // soft shoulder: no hard clipping
    col += (h31(vec3(gl_FragCoord.xy, 1.)) - .5) / 255.;    // dither away banding
    o = vec4(col, 1.);
  }`;

  const PVS = `#version 300 es
  precision highp float;
  in vec4 a;                       // lon, z, radius, seed
  uniform vec2 uRes, uC; uniform float uUnit, uT, uE, uLive, uThink, uBoot, uYaw, uPitch, uDpr; uniform vec3 uHand;
  out float vA;
  void main(){
    float lon = a.x + uT * (.06 + .16 * a.w) * (1. + 3.5 * uThink);
    float c = sqrt(max(0., 1. - a.y * a.y));
    float rad = mix(3.2, a.z + .035 * sin(uT * 1.7 + a.w * 40.) + uLive * .22 * a.w, smoothstep(.1, .95, uBoot));
    vec3 q = vec3(c * sin(lon), a.y, c * cos(lon)) * rad;
    float cy = cos(uYaw), sy = sin(uYaw), cx = cos(uPitch), sx = sin(uPitch);
    q = vec3(q.x * cy + q.z * sy, q.y, -q.x * sy + q.z * cy);
    q = vec3(q.x, q.y * cx - q.z * sx, q.y * sx + q.z * cx);
    vec2 d = uHand.xy - q.xy; float hd = length(d);
    q.xy += d * uHand.z * .55 * exp(-hd * hd * 2.2);       // particles gather at the fingertip
    float per = 1. / (1. - q.z * .16);
    vec2 px = uC + q.xy * per * uUnit;
    gl_Position = vec4(px / uRes * 2. - 1., 0., 1.);
    float hidden = (q.z < 0. && length(q.xy) < .9) ? .0 : 1.;
    vA = hidden * (.20 + .80 * smoothstep(-1.4, 1.4, q.z)) * (.35 + .75 * uE) * smoothstep(.02, .3, uBoot);
    gl_PointSize = max(1.5, (1.3 + 2.4 * a.w * a.w) * per * uDpr * (1. + .5 * uLive));
  }`;
  const PFS = `#version 300 es
  precision mediump float; in float vA; out vec4 o; uniform vec3 uTint;
  void main(){ float d = length(gl_PointCoord - .5) * 2.; float k = exp(-d * d * 3.2) * vA; o = vec4(mix(uTint, vec3(.85, .98, 1.), .6) * k, k); }`;

  const N = 1500;
  let gl = null, prog, pprog, U, PU, quad, pts, canvas, scale = 1, avg = .016, since = -60, trial = null, locked = false;

  function build(vs, fs){
    const pr = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]){
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src); gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(sh));
      gl.attachShader(pr, sh);
    }
    gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(gl.getProgramInfoLog(pr));
    return pr;
  }
  function locs(pr, names){ const o = {}; for (const n of names) o[n] = gl.getUniformLocation(pr, n); return o; }
  function setup(){
    prog = build(VS, FS); pprog = build(PVS, PFS);
    const common = ['uRes', 'uC', 'uUnit', 'uT', 'uE', 'uLive', 'uThink', 'uBoot', 'uYaw', 'uPitch', 'uHand', 'uTint'];
    U = locs(prog, common.concat(['uScan', 'uRip'])); PU = locs(pprog, common.concat(['uDpr']));
    quad = gl.createVertexArray(); gl.bindVertexArray(quad);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    let l = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, 2, gl.FLOAT, false, 0, 0);
    const data = new Float32Array(N * 4);
    for (let i = 0; i < N; i++){
      data[i * 4] = Math.random() * 6.2832; data[i * 4 + 1] = Math.random() * 2 - 1;
      data[i * 4 + 2] = i % 4 ? 1.02 + Math.random() * .20 : 1.25 + Math.random() * .75;
      data[i * 4 + 3] = Math.random();
    }
    pts = gl.createVertexArray(); gl.bindVertexArray(pts);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    l = gl.getAttribLocation(pprog, 'a'); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, 4, gl.FLOAT, false, 0, 0);
  }

  function init(cv){
    canvas = cv;
    try{
      gl = cv.getContext('webgl2', {alpha: false, antialias: false, depth: false, powerPreference: 'high-performance'});
      if (!gl) return false;
      setup();
    }catch(e){ console.error('Hologram shader:', e.message); gl = null; return false; }
    // phones drop the GPU context when the app is in the background: rebuild it on return
    cv.addEventListener('webglcontextlost', e => e.preventDefault());
    cv.addEventListener('webglcontextrestored', () => { try { setup(); } catch(e){ gl = null; } });
    return true;
  }

  /* s: w,h (css px) dpr, cx,cy,unit (css px) + state values */
  function draw(s, dt){
    if (!gl || gl.isContextLost()) return;
    // hold a smooth frame rate: lower the internal resolution on slow GPUs, raise it when there is room
    avg += (dt - avg) * .06;
    if (++since > 50){
      if (trial && avg > trial.avg * .88){ scale = trial.scale; locked = true; }   // no faster: put the sharpness back
      trial = null;
      if (!locked && avg > .022 && scale > .5){ trial = {avg, scale}; scale = Math.max(.5, scale * .75); }
      since = 0;
    }
    const cap = Math.sqrt(2.2e6 / Math.max(1, s.w * s.h));
    const k = Math.min(s.dpr, cap) * scale;
    const w = Math.max(1, Math.round(s.w * k)), h = Math.max(1, Math.round(s.h * k));
    if (canvas.width !== w || canvas.height !== h){ canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    const put = u => {
      gl.uniform2f(u.uRes, w, h); gl.uniform2f(u.uC, s.cx * k, (s.h - s.cy) * k); gl.uniform1f(u.uUnit, s.unit * k);
      gl.uniform1f(u.uT, s.t); gl.uniform1f(u.uE, s.energy); gl.uniform1f(u.uLive, s.live); gl.uniform1f(u.uThink, s.think);
      gl.uniform1f(u.uBoot, s.boot); gl.uniform1f(u.uYaw, s.yaw); gl.uniform1f(u.uPitch, s.pitch);
      gl.uniform3f(u.uHand, s.hand[0], s.hand[1], s.hand[2]); gl.uniform3f(u.uTint, s.tint[0], s.tint[1], s.tint[2]);
    };
    gl.disable(gl.BLEND);
    gl.useProgram(prog); put(U); gl.uniform1f(U.uScan, s.scan);
    gl.uniform2fv(U.uRip, s.rip); gl.bindVertexArray(quad); gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    gl.useProgram(pprog); put(PU); gl.uniform1f(PU.uDpr, k); gl.bindVertexArray(pts); gl.drawArrays(gl.POINTS, 0, N);
  }
  return {init, draw, get on(){ return !!gl; }, get scale(){ return scale; }};
})();
