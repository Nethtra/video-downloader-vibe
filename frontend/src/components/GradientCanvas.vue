<script setup>
/**
 * GradientCanvas —— WebGL mesh gradient（参考 VibeFather "WebGL Gradient SaaS" 规格）
 *
 * 视觉：暖底色上五色粉彩（apricot/lilac/glacier/butter/seafoam）缓慢流动，
 *       约 40s 一个完整周期，并向鼠标方向"弯曲"（color field 被拉向指针）。
 * 实现：原生 WebGL 零依赖 —— 全屏三角形 + 手写 3D simplex noise 片元着色器
 *       （噪声函数来自 webgl-noise，Ian McEwan / Stefan Gustavson，MIT）。
 * 性能与可访问性（全部按规格实现）：
 *       - dpr 上限 1.5，视口 <768px 时为 1
 *       - 鼠标位置 0.045 缓动跟随；非精细指针（触屏）走 Lissajous 慢漂
 *       - 离屏（IntersectionObserver）或 document.hidden 时暂停 rAF
 *       - 卸载时 cancelAnimationFrame + WEBGL_lose_context 释放上下文
 *       - prefers-reduced-motion 或 WebGL 不可用 → CSS 多层 radial-gradient 兜底
 *       - 首帧渲染后 canvas 0.8s 淡入，避免闪烁
 * 深色模式：isDarkMode 切换低饱和"暗夜极光"色板（uniform 换色）。
 */
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { isDarkMode } from '../theme'

const props = defineProps({
  seed: { type: Number, default: 0 },
})

const host = ref(null)          // 外层容器（填满父元素，pointer 判定以它为界）
const canvasEl = ref(null)
const ready = ref(false)        // 首帧已渲染 → canvas 淡入
const failed = ref(false)       // WebGL 不可用/初始化失败 → CSS 兜底

/* ---------- 色板（浅/深双主题；深色为低饱和"暗夜极光"组） ---------- */
const PALETTES = {
  light: { base: '#FFF1E4', colors: ['#FF9E7A', '#B39DFF', '#8FD3FF', '#FFE08A', '#9EECD0'] },
  dark:  { base: '#1B2230', colors: ['#B5715A', '#7D6BC4', '#5E93C4', '#B09A56', '#5FAE8F'] },
}

function hexToVec3(hex) {
  const n = parseInt(hex.slice(1), 16)
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255]
}

/* ---------- Shaders ---------- */
// 3D simplex noise —— webgl-noise (MIT), by Ian McEwan, Ashima Arts / Stefan Gustavson
const NOISE_GLSL = `
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 permute(vec4 x) { return mod289(((x * 34.0) + 1.0) * x); }
vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }

float snoise(vec3 v) {
  const vec2 C = vec2(1.0/6.0, 1.0/3.0);
  const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);

  vec3 i  = floor(v + dot(v, C.yyy));
  vec3 x0 = v - i + dot(i, C.xxx);

  vec3 g = step(x0.yzx, x0.xyz);
  vec3 l = 1.0 - g;
  vec3 i1 = min(g.xyz, l.zxy);
  vec3 i2 = max(g.xyz, l.zxy);

  vec3 x1 = x0 - i1 + C.xxx;
  vec3 x2 = x0 - i2 + C.yyy;
  vec3 x3 = x0 - D.yyy;

  i = mod289(i);
  vec4 p = permute(permute(permute(
            i.z + vec4(0.0, i1.z, i2.z, 1.0))
          + i.y + vec4(0.0, i1.y, i2.y, 1.0))
          + i.x + vec4(0.0, i1.x, i2.x, 1.0));

  float n_ = 0.142857142857;
  vec3 ns = n_ * D.wyz - D.xzx;

  vec4 j = p - 49.0 * floor(p * ns.z * ns.z);

  vec4 x_ = floor(j * ns.z);
  vec4 y_ = floor(j - 7.0 * x_);

  vec4 x = x_ * ns.x + ns.yyyy;
  vec4 y = y_ * ns.x + ns.yyyy;
  vec4 h = 1.0 - abs(x) - abs(y);

  vec4 b0 = vec4(x.xy, y.xy);
  vec4 b1 = vec4(x.zw, y.zw);

  vec4 s0 = floor(b0) * 2.0 + 1.0;
  vec4 s1 = floor(b1) * 2.0 + 1.0;
  vec4 sh = -step(h, vec4(0.0));

  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
  vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;

  vec3 p0 = vec3(a0.xy, h.x);
  vec3 p1 = vec3(a0.zw, h.y);
  vec3 p2 = vec3(a1.xy, h.z);
  vec3 p3 = vec3(a1.zw, h.w);

  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x;
  p1 *= norm.y;
  p2 *= norm.z;
  p3 *= norm.w;

  vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
  m = m * m;
  return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}
`

const VERT = `
attribute vec2 position;
attribute vec2 uv;
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position, 0.0, 1.0);
}
`

// 片元着色器主体（按模板规格逐行实现）：网格场 + 指针弯曲 swell + 左侧提亮 + 轻噪 dither
const FRAG = `
precision highp float;
uniform float uTime;
uniform vec2 uRes;
uniform vec2 uMouse;
uniform float uStrength;
uniform float uSeed;
uniform vec3 uBase;
uniform vec3 uC0;
uniform vec3 uC1;
uniform vec3 uC2;
uniform vec3 uC3;
uniform vec3 uC4;
varying vec2 vUv;

${NOISE_GLSL}

void main() {
  float aspect = uRes.x / uRes.y;
  vec2 p = vec2(vUv.x * aspect, vUv.y);
  vec2 m = vec2(uMouse.x * aspect, uMouse.y);
  vec2 d = p - m;
  float fall = exp(-dot(d, d) * 3.2) * uStrength;
  p -= d * fall * 0.24;

  float t = uTime * 0.035 + uSeed;
  vec2 q = vec2(snoise(vec3(p * 0.9, t)), snoise(vec3(p * 0.9 + 4.7, t + 1.3)));
  vec2 w = p + q * 0.55;

  float n0 = snoise(vec3(w * 1.10, t * 1.2));
  float n1 = snoise(vec3(w * 1.40 + 9.1, t * 0.9));
  float n2 = snoise(vec3(w * 0.80 - 3.3, t * 1.1));
  float n3 = snoise(vec3(w * 1.70 + 2.2, t * 0.7));
  float n4 = snoise(vec3(w * 1.25 - 7.4, t * 0.8));

  vec3 col = uBase;
  col = mix(col, uC0, smoothstep(-0.35, 0.65, n0));
  col = mix(col, uC1, smoothstep(-0.10, 0.80, n1) * 0.90);
  col = mix(col, uC2, smoothstep(0.00, 0.85, n2) * 0.85);
  col = mix(col, uC3, smoothstep(0.15, 0.95, n3) * 0.70);
  col = mix(col, uC4, smoothstep(0.25, 1.00, n4) * 0.55);
  col += vec3(fall * 0.07);
  col = mix(col, vec3(1.0), 0.16 * (1.0 - smoothstep(0.0, 0.55, vUv.x)));

  float g = fract(sin(dot(gl_FragCoord.xy + fract(uTime) * 61.0, vec2(12.9898, 78.233))) * 43758.5453);
  col += (g - 0.5) * 0.018;
  gl_FragColor = vec4(col, 1.0);
}
`

/* ---------- 环境 ---------- */
const reduceMotion = typeof window !== 'undefined' && window.matchMedia
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches
const finePointer = typeof window !== 'undefined' && window.matchMedia
  ? window.matchMedia('(pointer: fine)').matches
  : false

/* ---------- WebGL 状态 ---------- */
let gl = null
let u = {}                     // uniform locations
let raf = 0
let running = false
let inView = true
let startMs = performance.now()
let elapsedMs = 0               // 暂停时已流逝的渲染时间（恢复时接续）

// 指针状态：0.045 缓动跟随；初始 (0.7, 0.6)、strength 0
const mouse = { x: 0.7, y: 0.6 }
const target = { x: 0.7, y: 0.6 }
let strength = 0
let strengthTarget = 0
let inside = false

function initGL() {
  const canvas = canvasEl.value
  if (!canvas) return false
  gl = canvas.getContext('webgl', { alpha: false, antialias: false })
    || canvas.getContext('experimental-webgl', { alpha: false, antialias: false })
  if (!gl) return false

  const compile = (type, src) => {
    const sh = gl.createShader(type)
    gl.shaderSource(sh, src)
    gl.compileShader(sh)
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      console.warn('[GradientCanvas] shader:', gl.getShaderInfoLog(sh))
      return null
    }
    return sh
  }
  const vs = compile(gl.VERTEX_SHADER, VERT)
  const fs = compile(gl.FRAGMENT_SHADER, FRAG)
  if (!vs || !fs) return false

  const prog = gl.createProgram()
  gl.attachShader(prog, vs)
  gl.attachShader(prog, fs)
  gl.linkProgram(prog)
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    console.warn('[GradientCanvas] link:', gl.getProgramInfoLog(prog))
    return false
  }
  gl.useProgram(prog)

  // 全屏三角形：3 顶点覆盖视口（uv 随插值在可见区域恰为 0..1）
  const verts = new Float32Array([-1, -1, 3, -1, -1, 3])   // position
  const uvs = new Float32Array([0, 0, 2, 0, 0, 2])          // uv
  const bind = (name, data) => {
    const buf = gl.createBuffer()
    gl.bindBuffer(gl.ARRAY_BUFFER, buf)
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW)
    const loc = gl.getAttribLocation(prog, name)
    gl.enableVertexAttribArray(loc)
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0)
  }
  bind('position', verts)
  bind('uv', uvs)

  u = {
    time: gl.getUniformLocation(prog, 'uTime'),
    res: gl.getUniformLocation(prog, 'uRes'),
    mouse: gl.getUniformLocation(prog, 'uMouse'),
    strength: gl.getUniformLocation(prog, 'uStrength'),
    seed: gl.getUniformLocation(prog, 'uSeed'),
    base: gl.getUniformLocation(prog, 'uBase'),
    c: [
      gl.getUniformLocation(prog, 'uC0'),
      gl.getUniformLocation(prog, 'uC1'),
      gl.getUniformLocation(prog, 'uC2'),
      gl.getUniformLocation(prog, 'uC3'),
      gl.getUniformLocation(prog, 'uC4'),
    ],
  }
  gl.uniform1f(u.seed, props.seed)
  return true
}

function applyPalette() {
  if (!gl) return
  const pal = isDarkMode.value ? PALETTES.dark : PALETTES.light
  gl.uniform3fv(u.base, hexToVec3(pal.base))
  pal.colors.forEach((hex, i) => gl.uniform3fv(u.c[i], hexToVec3(hex)))
}

function resize() {
  if (!gl || !host.value) return
  const w = host.value.clientWidth
  const h = host.value.clientHeight
  if (!w || !h) return
  const dpr = w < 768 ? 1 : Math.min(window.devicePixelRatio || 1, 1.5)
  const W = Math.round(w * dpr)
  const H = Math.round(h * dpr)
  if (canvasEl.value.width !== W || canvasEl.value.height !== H) {
    canvasEl.value.width = W
    canvasEl.value.height = H
    gl.viewport(0, 0, W, H)
  }
  gl.uniform2f(u.res, W, H)
}

/* ---------- 指针 ---------- */
function onPointerMove(e) {
  const rect = host.value?.getBoundingClientRect()
  if (!rect || !rect.width || !rect.height) return
  target.x = (e.clientX - rect.left) / rect.width
  target.y = 1 - (e.clientY - rect.top) / rect.height
}

/* 非精细指针（触屏等）：鼠标目标沿 Lissajous 路径慢漂 */
function lissajous(t) {
  target.x = 0.5 + 0.28 * Math.sin(t * 0.21)
  target.y = 0.55 + 0.2 * Math.sin(t * 0.17)
}

/* ---------- 渲染循环 ---------- */
function frame() {
  raf = 0
  if (!gl) return
  const t = (performance.now() - startMs) / 1000

  if (!finePointer) lissajous(t)
  strengthTarget = finePointer && inside ? 1 : (finePointer ? 0 : 0.6)
  mouse.x += (target.x - mouse.x) * 0.045
  mouse.y += (target.y - mouse.y) * 0.045
  strength += (strengthTarget - strength) * 0.045

  gl.uniform1f(u.time, t)
  gl.uniform2f(u.mouse, mouse.x, mouse.y)
  gl.uniform1f(u.strength, strength)
  gl.drawArrays(gl.TRIANGLES, 0, 3)

  if (!ready.value) ready.value = true
  raf = requestAnimationFrame(frame)
}

function updateRunning() {
  const should = inView && !document.hidden && !reduceMotion && !!gl
  if (should && !running) {
    running = true
    startMs = performance.now() - elapsedMs   // 接续暂停前的时间轴，避免画面跳变
    raf = requestAnimationFrame(frame)
  } else if (!should && running) {
    running = false
    elapsedMs = performance.now() - startMs   // 暂停时记住已流逝时间
    if (raf) { cancelAnimationFrame(raf); raf = 0 }
  }
}

function onVisibility() { updateRunning() }

/* ---------- 生命周期 ---------- */
let ro = null
let io = null

onMounted(() => {
  if (reduceMotion) { failed.value = true; return }
  if (!initGL()) { failed.value = true; return }
  applyPalette()
  resize()

  ro = new ResizeObserver(() => { resize() })
  ro.observe(host.value)

  io = new IntersectionObserver((entries) => {
    inView = entries[0]?.isIntersecting ?? true
    updateRunning()
  }, { threshold: 0 })
  io.observe(host.value)

  document.addEventListener('visibilitychange', onVisibility)

  if (finePointer) {
    window.addEventListener('pointermove', onPointerMove, { passive: true })
    host.value.addEventListener('pointerenter', () => { inside = true })
    host.value.addEventListener('pointerleave', () => { inside = false })
  } else {
    inside = true   // Lissajous 模式常开
  }

  updateRunning()
})

onBeforeUnmount(() => {
  updateRunning()
  running = false
  if (raf) cancelAnimationFrame(raf)
  ro?.disconnect()
  io?.disconnect()
  document.removeEventListener('visibilitychange', onVisibility)
  if (finePointer) window.removeEventListener('pointermove', onPointerMove)
  if (gl) {
    gl.getExtension('WEBGL_lose_context')?.loseContext()
    gl = null
  }
})

/* 主题切换 → 换色板（uniform 立即生效） */
watch(isDarkMode, () => applyPalette())

watch(() => props.seed, (v) => { if (gl) gl.uniform1f(u.seed, v) })
</script>

<template>
  <div ref="host" class="gc-host" aria-hidden="true">
    <!-- CSS 兜底层：常驻在最底，WebGL 就绪前也由它垫色，避免闪白 -->
    <div class="gc-fallback"></div>
    <canvas v-if="!failed" ref="canvasEl" class="gc-canvas" :class="{ 'is-ready': ready }"></canvas>
  </div>
</template>

<style scoped>
.gc-host {
  position: absolute;
  inset: 0;
  overflow: hidden;
}

/* 兜底渐变（规格原文，色值走主题变量以适配深色） */
.gc-fallback {
  position: absolute;
  inset: 0;
  background-color: var(--grad-base);
  background-image:
    radial-gradient(60% 70% at 18% 30%, var(--grad-1) 0%, transparent 60%),
    radial-gradient(55% 65% at 62% 18%, var(--grad-2) 0%, transparent 62%),
    radial-gradient(60% 70% at 90% 62%, var(--grad-3) 0%, transparent 60%),
    radial-gradient(50% 60% at 38% 88%, var(--grad-4) 0%, transparent 60%),
    radial-gradient(45% 55% at 76% 96%, var(--grad-5) 0%, transparent 60%),
    linear-gradient(90deg, rgba(255, 255, 255, 0.18), transparent 55%);
}

.gc-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  opacity: 0;
  transition: opacity 0.8s ease;
}
.gc-canvas.is-ready { opacity: 1; }
</style>
