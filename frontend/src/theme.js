/**
 * 三态主题：auto（跟随系统，默认）/ light / dark。
 * - 持久化 localStorage('theme')；auto 模式监听系统配色变化实时切换
 * - 切换方式：html 根元素加/去 .dark 类（style.css 中 html.dark 覆盖变量）
 * - 防闪烁：index.html <head> 有同逻辑的内联脚本，先于 Vue 挂载设好初始类；
 *   本模块 apply() 与其幂等，重复执行无害
 * - isDarkMode：响应式的"当前是否深色"（含 auto 下的系统切换），
 *   供 WebGL 渐变等需要按主题换配方的组件使用
 */
import { ref, computed } from 'vue'

const KEY = 'theme'
const VALID = ['auto', 'light', 'dark']
const media = typeof window !== 'undefined' && window.matchMedia
  ? window.matchMedia('(prefers-color-scheme: dark)')
  : null

function readSaved() {
  try {
    const v = localStorage.getItem(KEY)
    return VALID.includes(v) ? v : 'auto'
  } catch { return 'auto' }
}

/* 系统深色状态做成 ref：auto 模式下系统切换时，依赖它的 computed 才能重算 */
const sysDark = ref(!!media?.matches)
media?.addEventListener?.('change', () => {
  sysDark.value = !!media?.matches
  if (theme.value === 'auto') apply()
})

function isDark(value) {
  return value === 'dark' || (value === 'auto' && sysDark.value)
}

/* 响应式的"当前是否深色"（供 WebGL 渐变等需要按主题换配方的组件使用） */
export const isDarkMode = computed(() => isDark(theme.value))

function apply() {
  document.documentElement.classList.toggle('dark', isDark(theme.value))
}

export const theme = ref(readSaved())

export function setTheme(v) {
  if (!VALID.includes(v)) return
  theme.value = v
  try { localStorage.setItem(KEY, v) } catch { /* ignore */ }
  apply()
}

apply()
