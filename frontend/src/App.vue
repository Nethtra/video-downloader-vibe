<script setup>
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import MindMap from './components/MindMap.vue'
import GradientCanvas from './components/GradientCanvas.vue'
import { t, tl, locale, setLocale, LANGS } from './i18n'
import { theme, setTheme } from './theme'
import { approx } from './currency'

const THEMES = ['auto', 'light', 'dark']

/* ---------------- 滚动：导航进度条 + 玻璃态 + Hero 面板视差 ---------------- */
const scrollPct = ref(0)
const navScrolled = ref(false)   // 滚过 24px 后导航变玻璃底
const heroProg = ref(0)          // hero 滚出进度 0..1（面板三层视差）
let scrollRaf = false
function onScroll() {
  if (scrollRaf) return
  scrollRaf = true
  requestAnimationFrame(() => {
    const doc = document.documentElement
    const max = doc.scrollHeight - window.innerHeight
    scrollPct.value = max > 0 ? Math.min(100, (doc.scrollTop || 0) / max * 100) : 0
    navScrolled.value = (doc.scrollTop || 0) > 24
    const hero = document.getElementById('hero')
    if (hero) {
      const total = hero.offsetHeight || 1
      heroProg.value = Math.min(1, Math.max(0, (doc.scrollTop || 0) / Math.max(1, total - 120)))
    }
    scrollRaf = false
  })
}

/* 平台跑马灯：品牌名不翻译；渲染两遍实现无缝循环 */
const marqueePlatforms = [
  '哔哩哔哩', '抖音', 'YouTube', '小红书', '微博', '快手',
  'X (Twitter)', 'Instagram', 'TikTok', 'Vimeo',
]

/* ---------------- 移动端菜单（1024 以下折叠为 Sheet） ---------------- */
const menuOpen = ref(false)
watch(menuOpen, (v) => { document.body.style.overflow = v ? 'hidden' : '' })
function onKeydown(e) { if (e.key === 'Escape') menuOpen.value = false }

/* ---------------- Hero 面板：指针 tilt（CSS transition 近似弹簧） ---------------- */
const heroTilt = ref({ x: 10, y: -16, z: 2 })
function onHeroPointer(e) {
  const hero = document.getElementById('hero')
  if (!hero) return
  const r = hero.getBoundingClientRect()
  const nx = (e.clientX - r.left) / r.width - 0.5
  const ny = (e.clientY - r.top) / r.height - 0.5
  heroTilt.value = { x: 10 - ny * 4, y: -16 + nx * 6, z: 2 }
}
function onHeroLeave() { heroTilt.value = { x: 10, y: -16, z: 2 } }
const tiltStyle = computed(() => ({
  transform: `rotateX(${heroTilt.value.x}deg) rotateY(${heroTilt.value.y}deg) rotateZ(${heroTilt.value.z}deg)`,
}))
/* 面板滚动视差：三层不同速度，向上分离并后仰 */
const PANEL_SPEEDS = [60, 150, 220]
function panelStyle(i) {
  return { transform: `translateY(${-PANEL_SPEEDS[i] * heroProg.value}px)` }
}

/* ---------------- 指标带：数字滚动（进入视口 40% 触发，1.4s，只跑一次） ---------------- */
const metricsEl = ref(null)
const metricsStarted = ref(false)
const metricVals = ref([0, 0, 0, 0])
let metricsIo = null
function metricDisplay(i) {
  const raw = t('stats.v' + (i + 1)).trim()
  const m = /^(\d+)([\s\S]*)$/.exec(raw)
  if (!m) return raw
  if (!metricsStarted.value) return '0' + m[2]
  return Math.round(metricVals.value[i]) + m[2]
}
function startMetrics() {
  metricsStarted.value = true
  for (let i = 0; i < 4; i++) {
    const m = /^(\d+)([\s\S]*)$/.exec(t('stats.v' + (i + 1)).trim())
    if (!m) continue
    const target = +m[1]
    setTimeout(() => {
      const t0 = performance.now()
      const dur = 1400
      const tick = (now) => {
        const p = Math.min(1, (now - t0) / dur)
        metricVals.value[i] = target * (1 - Math.pow(1 - p, 3))  // ease-out cubic
        if (p < 1) requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    }, i * 100)
  }
}

/* ---------------- 登录 / 会员状态 ---------------- */
const user = ref(null)            // {email, vip_until, is_vip} | null
const authModal = ref(false)
const authMode = ref('login')     // login | register
const authForm = ref({ email: '', password: '' })
const authError = ref('')
const authBusy = ref(false)
// 记录"登录前想做的事"：登录成功后自动继续（如完成购买）
let pendingAction = null

async function refreshUser() {
  try {
    const r = await fetch('/api/auth/me')
    if (r.ok) user.value = (await r.json()).user
  } catch { /* 忽略 */ }
}

function openAuth(mode, intent) {
  authMode.value = mode
  authError.value = ''
  authForm.value = { email: user.value?.email || '', password: '' }
  pendingAction = intent || null
  authModal.value = true
}

async function submitAuth() {
  if (authBusy.value) return
  authBusy.value = true
  authError.value = ''
  try {
    const res = await fetch(`/api/auth/${authMode.value}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(authForm.value),
    })
    const data = await readJson(res)
    if (!res.ok) {
      const detail = data.detail || ''
      authError.value = detail.includes('已注册') ? t('auth.emailTaken')
        : detail.includes('密码') ? detail
        : detail.includes('错误') ? t('auth.badCredentials') : detail
      return
    }
    authModal.value = false
    await refreshUser()
    const act = pendingAction
    pendingAction = null
    if (act) act()   // 登录成功，继续之前被拦下的动作（如购买）
  } catch (e) {
    authError.value = e.message
  } finally {
    authBusy.value = false
  }
}

async function logout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }) } catch { /* 忽略 */ }
  user.value = null
  await loadQuota()
}

const isVip = computed(() => !!user.value?.is_vip)
const vipUntilText = computed(() => {
  if (!user.value?.vip_until) return ''
  const d = new Date(user.value.vip_until)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
})
/* 会员剩余天数（向上取整，最少显示 1 天），导航栏直观展示 */
const vipDaysLeft = computed(() => {
  if (!user.value?.vip_until) return 0
  const diff = new Date(user.value.vip_until).getTime() - Date.now()
  return Math.max(1, Math.ceil(diff / 86400000))
})

refreshUser()


/* ---------------- 分析与下载 ---------------- */
const url = ref('')
const analyzing = ref(false)
const errorMsg = ref('')
const info = ref(null)
const selectedFormat = ref('')
const task = ref(null)
let pollTimer = null

const canSubmit = computed(() => url.value.trim().length > 4 && !analyzing.value)

const videoFormats = computed(() =>
  (info.value?.formats || []).filter(f => f.height > 0)
)

async function analyze() {
  if (!canSubmit.value) return
  analyzing.value = true
  errorMsg.value = ''
  info.value = null
  task.value = null
  try {
    const res = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: url.value.trim() }),
    })
    const data = await readJson(res)
    if (!res.ok) throw new Error(data.detail || data.message || t('err.analyze'))
    // 轮询解析结果（YouTube 等平台解析较慢，后端异步执行）
    const analyzeId = data.analyze_id
    for (let i = 0; i < 100; i++) {
      await new Promise(r => setTimeout(r, 1500))
      const sres = await fetch(`/api/analyze/${analyzeId}`)
      const sdata = await readJson(sres)
      if (!sres.ok) throw new Error(sdata.detail || t('err.analyzeStatus'))
      if (sdata.status === 'running') continue
      if (sdata.status === 'error') throw new Error(sdata.detail || t('err.analyzeFail'))
      info.value = sdata.info
      const best = sdata.info.formats.find(f => f.height > 0) || sdata.info.formats[0]
      selectedFormat.value = best ? best.format_id : ''
      return
    }
    throw new Error(t('err.analyzeTimeout'))
  } catch (e) {
    errorMsg.value = e.message
  } finally {
    analyzing.value = false
  }
}

async function readJson(res) {
  const text = await res.text()
  try {
    return JSON.parse(text)
  } catch {
    throw new Error(res.ok ? t('err.service')
      : t('err.serviceCode', { c: res.status }))
  }
}

async function startDownload() {
  if (!info.value) return
  errorMsg.value = ''
  try {
    const mode = selectedFormat.value === '__audio__' ? 'audio' : 'video'
    const fid = selectedFormat.value === '__audio__' ? 'best' : selectedFormat.value
    const res = await fetch('/api/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: info.value.webpage_url, format_id: fid, mode }),
    })
    const data = await readJson(res)
    if (!res.ok) throw new Error(data.detail || t('err.downloadTask'))
    task.value = { task_id: data.task_id, status: 'downloading', progress: 0 }
    pollTimer = setInterval(pollTask, 1200)
  } catch (e) {
    errorMsg.value = e.message
  }
}

async function pollTask() {
  if (!task.value) return
  try {
    const res = await fetch(`/api/task/${task.value.task_id}`)
    const data = await res.json()
    if (res.ok) {
      task.value = data
      if (data.status === 'done' || data.status === 'error') {
        clearInterval(pollTimer)
        if (data.status === 'error') errorMsg.value = data.error || t('err.downloadFail')
      }
    }
  } catch { /* 网络抖动时下一轮重试 */ }
}

function saveFile() {
  window.open(`/api/file/${task.value.task_id}`, '_blank')
}

function reset() {
  info.value = null
  task.value = null
  errorMsg.value = ''
  url.value = ''
}

/* ---------------- 会员购买（Stripe Checkout / Mock 回退） ---------------- */
const plans = ref([])
const payModal = ref(false)
const payOrder = ref(null)
const payState = ref('qr') // redirecting | qr | paying | confirming | paid
let payPoll = null

async function loadPlans() {
  try {
    const res = await fetch('/api/plans')
    plans.value = await res.json()
  } catch { /* 忽略 */ }
}
loadPlans()

/* 套餐文案本地化：后端 name/features 为中文，前端按 plan.id 用字典覆盖（缺失回退后端原文） */
const plansView = computed(() => plans.value.map(p => {
  const nameKey = `plans.${p.id}.name`, pKey = `plans.${p.id}.p`, fKey = `plans.${p.id}.f`
  return {
    ...p,
    name: t(nameKey) === nameKey ? p.name : t(nameKey),
    period: t(pKey) === pKey ? p.period : t(pKey),
    features: tl(fKey).length ? tl(fKey) : p.features,
  }
}))

const selectedPlan = ref(null)

function openPay(plan) {
  selectedPlan.value = plan
  payModal.value = true
  payState.value = 'qr'
}

async function createOrder(plan) {
  const res = await fetch('/api/pay/order', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ plan_id: plan.id, locale: locale.value }),
  })
  const data = await res.json()
  if (!res.ok) throw new Error(data.detail || t('err.order'))
  return data
}

async function startPay(plan) {
  if (!user.value) {
    // 未登录先登录，成功后自动继续本次购买
    openAuth('login', () => startPay(plan))
    return
  }
  try {
    selectedPlan.value = plan
    payOrder.value = null
    payState.value = 'redirecting'
    payModal.value = true
    const order = await createOrder(plan)
    if (order.pay?.pay_type === 'stripe_redirect') {
      // 跳 Stripe 托管支付页；支付完成后重定向回 ?pay=success&order=xxx
      window.location.href = order.pay.pay_url
      return
    }
    // mock 渠道（后端未配 STRIPE_API_KEY）：模拟收银台
    payOrder.value = order
    payState.value = 'paying'
    pollPaid(order.order_id)
  } catch (e) {
    payModal.value = false
    errorMsg.value = e.message
  }
}

function pollPaid(orderId) {
  // 轮询订单状态；后端在 paying 时会主动向 Stripe 同步（webhook 未达的兜底）
  payPoll = setInterval(async () => {
    try {
      const r = await fetch(`/api/pay/order/${orderId}`)
      if (!r.ok) return
      const d = await r.json()
      if (d.status === 'paid') {
        payState.value = 'paid'
        clearInterval(payPoll)
        await refreshUser()
        await loadQuota()
      }
    } catch { /* 网络抖动，下一轮重试 */ }
  }, 1500)
}

/* Stripe 支付完成回跳：/?pay=success&order=xxx -> 弹「确认中」并轮询到 paid */
function handlePayRedirect() {
  const q = new URLSearchParams(location.search)
  if (q.get('pay') === 'success' && q.get('order')) {
    const orderId = q.get('order')
    history.replaceState({}, '', location.pathname + location.hash) // 清参数，防刷新重复弹
    selectedPlan.value = null
    payOrder.value = { order_id: orderId }
    payState.value = 'confirming'
    payModal.value = true
    pollPaid(orderId)
  }
}
handlePayRedirect()

async function confirmMockPay() {
  if (!payOrder.value) return
  // 模拟渠道的"支付成功通知"
  await fetch('/api/pay/mock/confirm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ order_id: payOrder.value.order_id }),
  })
}

function closePay() {
  payModal.value = false
  clearInterval(payPoll)
}

/* 清晰度选择：4K 为会员专享（服务端同样强制），非会员点击给出提示 */
function selectFormat(f) {
  if (f.height >= 2160 && !isVip.value) {
    errorMsg.value = t('fmt.vipLock')
    return
  }
  selectedFormat.value = f.format_id
}

/* ---------------- AI 视频总结 v2（SSE 流式 + 页内选项卡） ---------------- */
const summaryTask = ref(null)   // {status, basis, title, webpage_url, ...}
const summaryPanel = ref(false) // 结果卡下方面板
const activeTab = ref('ai')     // ai | timeline | mindmap
const summaryMsg = ref('')
const streamText = ref('')      // 流式原始输出（AI 总结 tab 实时显示）
const summaryData = ref(null)   // done 后的结构化结果
const transcript = ref([])      // 字幕时间线 [{time, text}]
const quota = ref(null)         // {used, limit, remaining}
// 旧版「字幕设置」（B站 SESSDATA）已下线：dm/view 字幕通道免登录免 Cookie，
// 顺手清理老用户浏览器里的遗留数据
localStorage.removeItem('bili_sessdata')
let es = null                   // EventSource
let pollFallbackTimer = null
let pollElapsed = 0

const summaryBusy = computed(() =>
  !!summaryTask.value && ['fetching_subtitles', 'summarizing'].includes(summaryTask.value.status)
)

const summaryPhaseText = computed(() => {
  if (!summaryTask.value || !summaryBusy.value) return t('ai.btn')
  return {
    fetching_subtitles: t('ai.fetching'),
    summarizing: t('ai.summarizing'),
  }[summaryTask.value.status] || t('ai.summarizing')
})

const basisLabel = computed(() => {
  const b = summaryTask.value?.basis
  if (!b) return ''
  return b === 'subtitles' ? t('ai.basis.sub') : t('ai.basis.meta')
})

const basisTip = computed(() =>
  summaryTask.value?.basis === 'subtitles' ? t('ai.basisSubTip') : t('ai.basisMetaTip'))

async function loadQuota() {
  try {
    const r = await fetch('/api/summary/quota')
    if (r.ok) quota.value = await r.json()
  } catch { /* 忽略 */ }
}

function resetSummaryState() {
  summaryTask.value = null
  summaryPanel.value = false
  summaryMsg.value = ''
  streamText.value = ''
  summaryData.value = null
  transcript.value = []
  closeSummaryStream()
  clearInterval(pollFallbackTimer)
}

function closeSummaryStream() {
  if (es) { es.close(); es = null }
}

async function startSummary() {
  if (!info.value || summaryBusy.value) return
  summaryMsg.value = ''
  streamText.value = ''
  summaryData.value = null
  transcript.value = []
  try {
    const res = await fetch('/api/summary', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: info.value.webpage_url }),
    })
    const data = await readJson(res)
    if (!res.ok) throw new Error(data.detail || t('err.summaryTask'))
    summaryTask.value = { status: 'fetching_subtitles', webpage_url: info.value.webpage_url }
    summaryPanel.value = true
    activeTab.value = 'ai'
    openSummaryStream(data.task_id)
  } catch (e) {
    summaryMsg.value = e.message
  }
}

function openSummaryStream(taskId) {
  closeSummaryStream()
  es = new EventSource(`/api/summary/${taskId}/stream`)

  es.addEventListener('meta', (e) => {
    try { Object.assign(summaryTask.value, JSON.parse(e.data)) } catch { /* 忽略 */ }
  })

  es.addEventListener('delta', (e) => {
    try { streamText.value += JSON.parse(e.data).t } catch { /* 忽略 */ }
  })

  es.addEventListener('done', (e) => {
    try {
      const d = JSON.parse(e.data)
      Object.assign(summaryTask.value, { status: 'done', ...d })
      summaryData.value = d.result || {}
      transcript.value = d.transcript || []
    } catch { /* 忽略 */ }
    closeSummaryStream()
    loadQuota()
  })

  // 服务端业务错误（带 data 的 error 事件）
  es.addEventListener('error', (e) => {
    if (!e.data) return // 无 data = 连接层错误，交给 onerror 处理
    let msg = t('err.summaryFail')
    try { msg = JSON.parse(e.data).error || msg } catch { /* 忽略 */ }
    summaryMsg.value = msg
    summaryTask.value = { ...(summaryTask.value || {}), status: 'error' }
    closeSummaryStream()
    loadQuota()
  })

  // 连接层错误：若还没拿到结果，回退到轮询兜底
  es.onerror = () => {
    if (summaryTask.value?.status === 'done') { closeSummaryStream(); return }
    closeSummaryStream()
    startPollFallback(taskId)
  }
}

function startPollFallback(taskId) {
  pollElapsed = 0
  clearInterval(pollFallbackTimer)
  pollFallbackTimer = setInterval(async () => {
    pollElapsed += 2
    if (pollElapsed > 600) {  // 长视频分块摘要可达数分钟，兜底轮询同步放宽
      clearInterval(pollFallbackTimer)
      summaryMsg.value = t('err.summaryTimeout')
      summaryTask.value = { ...(summaryTask.value || {}), status: 'error' }
      return
    }
    try {
      const res = await fetch(`/api/summary/${taskId}`)
      if (!res.ok) return
      const d = await res.json()
      summaryTask.value = d
      if (d.status === 'done') {
        clearInterval(pollFallbackTimer)
        summaryData.value = d.result || {}
        transcript.value = d.transcript || []
        loadQuota()
      } else if (d.status === 'error') {
        clearInterval(pollFallbackTimer)
        summaryMsg.value = d.error || t('err.summaryFail')
      }
    } catch { /* 下一轮重试 */ }
  }, 2000)
}

function fmtTime(sec) {
  const m = Math.floor(sec / 60)
  const s = Math.round(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

function chapterHref(time) {
  const u = summaryTask.value?.webpage_url || info.value?.webpage_url || ''
  if (/bilibili\.com|youtube\.com/.test(u)) {
    return u + (u.includes('?') ? '&' : '?') + 't=' + (time | 0)
  }
  return u
}

async function copySummary() {
  const r = summaryData.value
  if (!r) return
  const lines = [r.overview, '', ...r.points.map(p => `· ${p}`), '']
  if (r.chapters?.length) {
    lines.push(t('ai.summaryOf'))
    r.chapters.forEach(c => lines.push(`  [${c.label}] ${c.title}${c.detail ? ' — ' + c.detail : ''}`))
    lines.push('')
  }
  lines.push(t('ai.from') + (summaryTask.value?.webpage_url || ''))
  try {
    await navigator.clipboard.writeText(lines.join('\n'))
    alert(t('ai.copied'))
  } catch {
    alert(t('ai.copyFail'))
  }
}

/* ---------------- 字幕文件下载（SRT / TXT，浏览器本地生成） ---------------- */
function _fileBaseName() {
  return (summaryTask.value?.title || info.value?.title || t('ai.subtitleFile'))
    .replace(/[\\/:*?"<>|]+/g, '_').slice(0, 60) || t('ai.subtitleFile')
}

function _triggerDownload(content, filename, mime) {
  const blob = new Blob([content], { type: mime })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

function _srtTime(sec) {
  const t = Math.max(0, Math.floor(sec))
  const h = String(Math.floor(t / 3600)).padStart(2, '0')
  const m = String(Math.floor((t % 3600) / 60)).padStart(2, '0')
  const s = String(t % 60).padStart(2, '0')
  return `${h}:${m}:${s},000`
}

function downloadSubtitle(kind) {
  if (!transcript.value.length) return
  if (kind === 'srt') {
    // 起始时间为该句时间戳，结束时间取下一句开始（最后一句 +2s 兜底）
    const body = transcript.value.map((t, i) => {
      const end = transcript.value[i + 1] ? transcript.value[i + 1].time : t.time + 2
      return `${i + 1}\n${_srtTime(t.time)} --> ${_srtTime(end)}\n${t.text}`
    }).join('\n\n')
    _triggerDownload(body + '\n', `${_fileBaseName()}.srt`, 'text/plain;charset=utf-8')
  } else {
    _triggerDownload(transcript.value.map(t => t.text).join('\n') + '\n',
      `${_fileBaseName()}.txt`, 'text/plain;charset=utf-8')
  }
}

// 追加式钩子：info 变化时联动总结状态（不动 analyze/reset 原有逻辑）
watch(info, (v) => {
  resetSummaryState()
  if (v) loadQuota()
})

/* ---------------- FAQ 手风琴（单开模式，默认第一项展开） ---------------- */
const openFaq = ref(0)
function toggleFaq(i) { openFaq.value = openFaq.value === i ? -1 : i }

/* ---------------- 展示区 Tab 走查（模板规格：7s 自动轮播 + 进度条 + hover/点击暂停 + 方向键） ---------------- */
/* Tab 顺序：高清下载是核心功能排第一，AI 总结四项顺延；sc.f5* 为下载文案，sc.f1-4 为 AI 文案 */
const SCW_TABS = [5, 1, 2, 3, 4]
const SCW_CHIPS = ['scw.c5', 'scw.c1', 'scw.c2', 'scw.c3', 'scw.c4']
const SCW_COUNT = 5
const scwTab = ref(0)
const scwProgress = ref(0)      // 0..1，当前 Tab 进度条填充
const scwHover = ref(false)
let scwPausedUntil = 0
let scwRaf = 0
let scwStart = performance.now()
const SCW_PERIOD = 7000
const reduceMotionAll = typeof window !== 'undefined' && window.matchMedia
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches

function scwSelect(i) {
  scwTab.value = i
  scwStart = performance.now()
  scwProgress.value = 0
  scwPausedUntil = Date.now() + 15000   // 点击后暂停自动轮播 15s
}
function scwKey(e) {
  if (e.key === 'ArrowDown' || e.key === 'ArrowRight') { e.preventDefault(); scwSelect((scwTab.value + 1) % SCW_COUNT) }
  else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') { e.preventDefault(); scwSelect((scwTab.value + SCW_COUNT - 1) % SCW_COUNT) }
}
function scwFrame(now) {
  if (scwHover.value || Date.now() < scwPausedUntil) {
    scwStart = now - scwProgress.value * SCW_PERIOD   // 冻结进度，恢复时接续
  } else {
    const elapsed = now - scwStart
    scwProgress.value = Math.min(1, elapsed / SCW_PERIOD)
    if (elapsed >= SCW_PERIOD) {
      scwTab.value = (scwTab.value + 1) % SCW_COUNT
      scwStart = now
      scwProgress.value = 0
    }
  }
  scwRaf = requestAnimationFrame(scwFrame)
}

/* ---------------- 用户评价轮播（模板规格：9s 自动 + 拖拽 + 方向键，滑动方向感知） ---------------- */
const revIdx = ref(0)
const revDir = ref('next')        // Transition 方向感知
const revDx = ref(0)              // 拖拽中的实时偏移
const revHover = ref(false)
let revDragStart = null
let revTimer = null
const REV_PERIOD = 9000
const REV_INIT = ['林', '棠', '舟', '叔']  // 头像 initials（虚构示例人物）

function revGo(d) {
  revDir.value = d > 0 ? 'next' : 'prev'
  revIdx.value = (revIdx.value + d + 4) % 4
}
function revSet(i) { revDir.value = i > revIdx.value ? 'next' : 'prev'; revIdx.value = i }
function revInitials(i) {
  const n = t('rev.n' + (i + 1)).trim()
  return n.slice(0, 2)
}
function startRev() {
  if (reduceMotionAll) return
  clearInterval(revTimer)
  revTimer = setInterval(() => { if (!revHover.value && revDragStart == null) revGo(1) }, REV_PERIOD)
}
function onRevDown(e) { revDragStart = e.clientX }
function onRevMove(e) { if (revDragStart != null) revDx.value = e.clientX - revDragStart }
function onRevUp() {
  if (revDragStart == null) return
  const dx = revDx.value
  revDragStart = null
  revDx.value = 0
  if (dx < -80) revGo(1)
  else if (dx > 80) revGo(-1)
}
function revKey(e) {
  if (e.key === 'ArrowRight') { e.preventDefault(); revGo(1) }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); revGo(-1) }
}
const dragStyle = computed(() =>
  revDragStart != null ? { transform: `translateX(${revDx.value}px)`, transition: 'none' } : {})

/* ---------------- Bento：yt-dlp 命令示例复制 ---------------- */
const ytdlpCmd = 'yt-dlp "https://example.com/video" -f "bv*+ba/b"'
const cmdCopied = ref(false)
async function copyCmd() {
  try {
    await navigator.clipboard.writeText(ytdlpCmd)
    cmdCopied.value = true
    setTimeout(() => { cmdCopied.value = false }, 1600)
  } catch { /* 剪贴板不可用时忽略 */ }
}

/* ---------------- 工具函数 ---------------- */
function fmtDuration(sec) {
  if (!sec) return ''
  const m = Math.floor(sec / 60)
  const s = Math.round(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

function fmtSize(bytes) {
  if (!bytes) return ''
  if (bytes > 1024 * 1024 * 1024) return (bytes / 1024 / 1024 / 1024).toFixed(2) + ' GB'
  return (bytes / 1024 / 1024).toFixed(1) + ' MB'
}

function fmtSpeed(bps) {
  if (!bps) return ''
  return (bps / 1024 / 1024).toFixed(1) + ' MB/s'
}

const platformNames = {
  BiliBili: '哔哩哔哩', Douyin: '抖音', Youtube: 'YouTube', Xiaohongshu: '小红书',
  TikTok: 'TikTok', Weibo: '微博', Kuaishou: '快手', Twitter: 'X (Twitter)',
  Instagram: 'Instagram', 'EveryonesAmazing': '人人视频',
}
function platformName(key) {
  return platformNames[key] || key
}

const qrCanvas = ref(null)

/* 模拟二维码：根据订单号生成确定性伪随机方块（仅演示用） */
function drawQr() {
  const canvas = qrCanvas.value
  if (!canvas || !payOrder.value) return
  const ctx = canvas.getContext('2d')
  const seed = payOrder.value.order_id
  let s = 0
  for (const ch of seed) s = (s * 31 + ch.charCodeAt(0)) >>> 0
  const rand = () => { s = (s * 1103515245 + 12345) >>> 0; return (s >>> 16) / 65536 }
  const n = 21, cell = canvas.width / n
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#1f2329'
  for (let y = 0; y < n; y++)
    for (let x = 0; x < n; x++)
      if (rand() > 0.52) ctx.fillRect(x * cell, y * cell, cell - 1, cell - 1)
  const eye = (ex, ey) => {
    ctx.fillStyle = '#1f2329'
    ctx.fillRect(ex, ey, cell * 5, cell * 5)
    ctx.fillStyle = '#fff'
    ctx.fillRect(ex + cell, ey + cell, cell * 3, cell * 3)
    ctx.fillStyle = '#1f2329'
    ctx.fillRect(ex + cell * 2, ey + cell * 2, cell, cell)
  }
  eye(cell * 1, cell * 1); eye(cell * 15, cell * 1); eye(cell * 1, cell * 15)
}

watch([payModal, payOrder, payState], () => nextTick(drawQr))

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKeydown)
  onScroll()
  // 指标带数字滚动：40% 进入视口触发（reduced-motion 直接显示终值）
  const reduceMotion = window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (metricsEl.value && !reduceMotion && 'IntersectionObserver' in window) {
    metricsIo = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting) {
        startMetrics()
        metricsIo?.disconnect()
        metricsIo = null
      }
    }, { threshold: 0.4 })
    metricsIo.observe(metricsEl.value)
  } else {
    metricsStarted.value = true
  }
  // 展示区自动轮播：reduced-motion 时不启动（进度条隐藏、面板只淡入）
  if (!reduceMotionAll) {
    scwRaf = requestAnimationFrame(scwFrame)
    startRev()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = ''
  metricsIo?.disconnect()
  if (scwRaf) cancelAnimationFrame(scwRaf)
  clearInterval(revTimer)
  clearInterval(pollTimer)
  clearInterval(payPoll)
  clearInterval(pollFallbackTimer)
  closeSummaryStream()
})
</script>

<template>
  <!-- ===== 导航栏：渐变上透明起效，滚动 24px 后玻璃化 ===== -->
  <header class="nav" :class="{ scrolled: navScrolled, open: menuOpen }">
    <div class="container nav-inner">
      <a class="logo" href="#hero" aria-label="极易下">
        <span class="logo-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
            <defs>
              <linearGradient id="lg-logo" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stop-color="#FF9E7A" />
                <stop offset="0.5" stop-color="#B39DFF" />
                <stop offset="1" stop-color="#8FD3FF" />
              </linearGradient>
            </defs>
            <rect width="32" height="32" rx="9" fill="url(#lg-logo)" />
            <path d="M10 21.5 C 13 15, 18 13, 24 11.5" stroke="#fff" stroke-width="2.6" stroke-linecap="round" fill="none" />
            <circle cx="23" cy="23" r="2.2" fill="#fff" />
          </svg>
        </span>
        <span class="logo-word">极易下</span>
      </a>
      <nav class="nav-links" aria-label="主导航">
        <a href="#showcase">{{ t('nav.ai') }}</a>
        <a href="#features">{{ t('nav.features') }}</a>
        <a href="#pricing">{{ t('nav.pricing') }}</a>
        <a href="#faq">{{ t('nav.faq') }}</a>
      </nav>
      <div class="nav-actions">
        <select class="nav-select" v-model="locale" :aria-label="t('nav.lang')" @change="setLocale(locale)">
          <option v-for="l in LANGS" :key="l.value" :value="l.value">{{ l.label }}</option>
        </select>
        <select class="nav-select" :value="theme" :aria-label="t('nav.theme')" @change="setTheme($event.target.value)">
          <option v-for="th in THEMES" :key="th" :value="th">{{ t('theme.' + th) }}</option>
        </select>
        <template v-if="user">
          <span class="user-chip" :class="{ vip: isVip }"
                :title="isVip ? t('nav.vipUntil', { d: vipUntilText }) : user.email">
            <span class="user-name">{{ user.email.split('@')[0] }}</span>
            <b v-if="isVip" class="vip-badge">
              <svg viewBox="0 0 24 24" width="9" height="9" fill="currentColor" aria-hidden="true"><path d="M13 2L3 14h7l-1 8 10-12h-7l1-8z"/></svg>
              {{ t('nav.vip') }}
            </b>
            <span v-if="isVip" class="vip-days">{{ t('nav.vipDays', { d: vipDaysLeft }) }}</span>
          </span>
          <button class="link-btn" @click="logout">{{ t('nav.logout') }}</button>
        </template>
        <button v-else class="link-btn" @click="openAuth('login')">{{ t('nav.login') }}</button>
        <a class="btn btn-primary btn-sm" href="#hero">{{ t('nav.start') }}
          <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </a>
        <button class="menu-btn" :aria-expanded="menuOpen" :aria-label="t('nav.menu')" @click="menuOpen = !menuOpen">
          <svg v-if="!menuOpen" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
          <svg v-else viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
        </button>
      </div>
    </div>
    <!-- 移动端折叠菜单 -->
    <div class="nav-sheet" v-show="menuOpen">
      <nav class="sheet-links" aria-label="移动端导航">
        <a href="#showcase" @click="menuOpen = false">{{ t('nav.ai') }}</a>
        <a href="#features" @click="menuOpen = false">{{ t('nav.features') }}</a>
        <a href="#pricing" @click="menuOpen = false">{{ t('nav.pricing') }}</a>
        <a href="#faq" @click="menuOpen = false">{{ t('nav.faq') }}</a>
      </nav>
      <div class="sheet-row">
        <select class="nav-select" v-model="locale" :aria-label="t('nav.lang')" @change="setLocale(locale)">
          <option v-for="l in LANGS" :key="l.value" :value="l.value">{{ l.label }}</option>
        </select>
        <select class="nav-select" :value="theme" :aria-label="t('nav.theme')" @change="setTheme($event.target.value)">
          <option v-for="th in THEMES" :key="th" :value="th">{{ t('theme.' + th) }}</option>
        </select>
        <template v-if="user">
          <button class="link-btn" @click="logout(); menuOpen = false">{{ t('nav.logout') }}</button>
        </template>
        <button v-else class="link-btn" @click="openAuth('login'); menuOpen = false">{{ t('nav.login') }}</button>
      </div>
      <a class="btn btn-primary sheet-cta" href="#hero" @click="menuOpen = false">{{ t('nav.start') }}</a>
    </div>
    <span class="nav-progress" :style="{ width: scrollPct + '%' }" aria-hidden="true"></span>
  </header>

  <!-- ===== Hero：WebGL 渐变 + 玻璃浮动面板 + 弧形收口 ===== -->
  <section id="hero" class="hero" @pointermove="onHeroPointer" @pointerleave="onHeroLeave">
    <GradientCanvas :seed="1" />
    <div class="hero-arc" aria-hidden="true">
      <svg viewBox="0 0 1440 160" preserveAspectRatio="none">
        <path d="M0 56 C 360 150, 1080 150, 1440 56 L1440 160 L0 160 Z" fill="var(--canvas)" />
      </svg>
    </div>
    <div class="container hero-grid">
      <div class="hero-copy">
        <a class="hero-chip anim" style="--d: 0.05s" href="#showcase">
          <span class="chip-new">{{ t('hero.new') }}</span>
          <span class="chip-text">{{ t('hero.pill') }}</span>
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </a>
        <h1 class="hero-title anim" style="--d: 0.12s">{{ t('hero.t1') }}<br />{{ t('hero.t2') }}</h1>
        <p class="hero-sub anim" style="--d: 0.24s">{{ t('hero.sub') }}</p>
        <div class="input-card anim" style="--d: 0.32s">
          <input
            v-model="url"
            class="url-input"
            type="text"
            :placeholder="t('hero.ph')"
            @keyup.enter="analyze"
          />
          <button class="btn btn-primary" :disabled="!canSubmit" @click="analyze">
            {{ analyzing ? t('hero.analyzing') : t('hero.analyze') }}
          </button>
        </div>
        <p v-if="errorMsg" class="error-tip hero-error">{{ errorMsg }}</p>
        <p class="hero-trust anim" style="--d: 0.40s">{{ t('hero.trust') }}</p>
      </div>

      <!-- 玻璃面板堆栈（示例演示数据） -->
      <div class="hero-stage anim-soft" style="--d: 0.3s">
        <div class="panel-stack" :style="tiltStyle">
          <!-- A：解析结果 -->
          <div class="panel panel-a" :style="panelStyle(0)">
            <div class="panel-bob" style="--bob-dur: 7s; --bob-delay: 0s">
              <div class="panel-card">
                <div class="p-head">
                  <span class="dot-ok" aria-hidden="true"></span>
                  <b>{{ t('hp.aTitle') }}</b>
                  <span class="chip-tint">{{ t('hp.chip') }}</span>
                </div>
                <div class="p-ring-row">
                  <svg class="p-ring" viewBox="0 0 64 64" width="64" height="64" aria-hidden="true">
                    <defs>
                      <linearGradient id="lg-ring" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0" stop-color="#FF9E7A" />
                        <stop offset="1" stop-color="#B39DFF" />
                      </linearGradient>
                    </defs>
                    <circle cx="32" cy="32" r="26" fill="none" stroke="#EEEAF6" stroke-width="6" />
                    <circle cx="32" cy="32" r="26" fill="none" stroke="url(#lg-ring)" stroke-width="6"
                            stroke-linecap="round" stroke-dasharray="163.4 163.4" transform="rotate(-90 32 32)" />
                  </svg>
                  <div class="p-ring-txt">
                    <b>{{ t('hp.ringTitle') }}</b>
                    <span>{{ t('hp.ringSub') }}</span>
                  </div>
                </div>
                <div class="p-divider" role="presentation"></div>
                <div class="p-row p-row-done">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/></svg>
                  <span>1080P · MP4</span>
                  <small>412 MB</small>
                </div>
                <div class="p-row p-row-done">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/></svg>
                  <span>720P · MP4</span>
                  <small>186 MB</small>
                </div>
                <div class="p-row">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>
                  <span>{{ t('r.audio') }} · M4A</span>
                  <small>32 MB</small>
                </div>
                <div class="p-row">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/></svg>
                  <span>4K</span>
                  <small>{{ t('nav.vip') }}</small>
                </div>
              </div>
            </div>
          </div>
          <!-- B：AI 总结 -->
          <div class="panel panel-b" :style="panelStyle(1)">
            <div class="panel-bob" style="--bob-dur: 6s; --bob-delay: 1.2s">
              <div class="panel-card">
                <p class="p-label">{{ t('hp.bLabel') }}</p>
                <p class="p-value">{{ t('hp.bVal') }}<span class="p-value-sub">{{ t('hp.bSub') }}</span></p>
                <svg class="p-spark" viewBox="0 0 218 84" width="218" height="84" aria-hidden="true">
                  <defs>
                    <linearGradient id="lg-spark" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0" stop-color="rgba(179,157,255,0.35)" />
                      <stop offset="1" stop-color="rgba(179,157,255,0)" />
                    </linearGradient>
                  </defs>
                  <path d="M6 66 L24 58 L42 61 L60 46 L78 52 L96 38 L114 44 L132 28 L150 34 L168 20 L186 24 L204 12 L204 78 L6 78 Z" fill="url(#lg-spark)" />
                  <path d="M6 66 L24 58 L42 61 L60 46 L78 52 L96 38 L114 44 L132 28 L150 34 L168 20 L186 24 L204 12" fill="none" stroke="var(--accent)" stroke-width="2" />
                  <circle cx="204" cy="12" r="4" fill="var(--accent)" stroke="#fff" stroke-width="2" />
                </svg>
                <div class="p-spark-labels">
                  <span>{{ t('hp.bFrom') }}</span>
                  <span>{{ t('hp.bTo') }}</span>
                </div>
              </div>
            </div>
          </div>
          <!-- C：下载完成 toast -->
          <div class="panel panel-c" :style="panelStyle(2)">
            <div class="panel-bob" style="--bob-dur: 8s; --bob-delay: 2.4s">
              <div class="panel-card panel-row">
                <span class="check-circle" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>
                </span>
                <div class="panel-row-txt">
                  <b>{{ t('hp.cTitle') }}</b>
                  <span>{{ t('hp.cSub') }}</span>
                </div>
                <span class="p-link">{{ t('hp.cLink') }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 平台支持：Logo 跑马灯 ===== -->
  <section class="brandbar" aria-label="Supported platforms">
    <p class="brandbar-label">{{ t('brand.caption') }}</p>
    <div class="container">
      <div class="marquee">
        <div class="marquee-track">
          <span class="marquee-item" v-for="p in marqueePlatforms" :key="p">{{ p }}</span>
          <span class="marquee-item" v-for="p in marqueePlatforms" :key="'dup-' + p" aria-hidden="true">{{ p }}</span>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 指标带：数字滚动 ===== -->
  <section id="metrics" class="metrics">
    <div class="container">
      <div class="metrics-grid" ref="metricsEl">
        <div class="metric" v-for="i in 4" :key="i">
          <p class="metric-num">{{ metricDisplay(i - 1) }}</p>
          <p class="metric-label">{{ t('stats.p' + i) }}</p>
          <p class="metric-note">{{ t('stats.n' + i) }}</p>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 解析结果 / 下载进度（功能区：逻辑不变，换肤） ===== -->
  <section v-if="info" class="result">
    <div class="container">
      <div class="result-card">
        <aside class="result-side">
          <div class="result-media">
            <img v-if="info.thumbnail" :src="info.thumbnail" alt="" :aria-label="t('alt.cover')" referrerpolicy="no-referrer" />
            <div v-else class="thumb-fallback">{{ t('r.nocover') }}</div>
          </div>
          <div class="result-title-row">
            <h3 class="result-title">{{ info.title }}</h3>
            <button class="icon-btn" :title="t('r.reparse')" @click="reset">
              <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
            </button>
          </div>
          <p class="result-meta">
            <span class="platform-tag">{{ platformName(info.platform) }}</span>
            <span v-if="info.uploader">{{ info.uploader }}</span>
            <span v-if="info.duration">{{ t('r.duration', { d: fmtDuration(info.duration) }) }}</span>
          </p>

          <p class="fmt-label">{{ t('r.clarity') }}</p>
          <div class="fmt-list">
            <button
              v-for="f in videoFormats"
              :key="f.format_id"
              class="fmt-chip"
              :class="{ active: selectedFormat === f.format_id, vip: f.height >= 2160 && !isVip }"
              @click="selectFormat(f)"
            >
              {{ f.label }}
              <svg v-if="f.height >= 2160 && !isVip" class="vip-lock" viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/></svg>
              <small v-if="f.filesize">{{ fmtSize(f.filesize) }}</small>
            </button>
            <button
              class="fmt-chip"
              :class="{ active: selectedFormat === '__audio__' }"
              @click="selectedFormat = '__audio__'"
            >{{ t('r.audio') }}</button>
          </div>

          <div v-if="task" class="progress-area">
            <template v-if="task.status === 'downloading' || task.status === 'processing'">
              <div class="progress-head">
                <span>{{ task.status === 'processing' ? t('r.merging') : t('r.downloading') }}</span>
                <span>{{ task.progress }}%</span>
              </div>
              <div class="progress-bar"><div class="progress-fill" :style="{ width: task.progress + '%' }"></div></div>
              <p class="progress-meta" v-if="task.speed">{{ t('r.speed', { s: fmtSpeed(task.speed) }) }}<template v-if="task.eta"> · {{ t('r.eta', { e: task.eta }) }}</template></p>
            </template>
            <template v-else-if="task.status === 'done'">
              <div class="done-row">
                <span class="done-badge">{{ t('r.done', { s: fmtSize(task.filesize) }) }}</span>
                <button class="btn btn-primary" @click="saveFile">{{ t('r.saving') }}</button>
              </div>
              <p class="progress-meta">{{ t('r.keep') }}</p>
            </template>
            <template v-else-if="task.status === 'error'">
              <p class="error-tip">{{ t('r.fail', { e: task.error }) }}</p>
            </template>
          </div>

          <button v-else class="btn btn-primary btn-lg btn-block" @click="startDownload">
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 19h16"/></svg>
            {{ t('r.download') }}
          </button>
        </aside>

        <section class="result-main">
          <div class="ai-row">
            <button class="btn btn-outline ai-btn" :disabled="summaryBusy" @click="startSummary">
              <span v-if="summaryBusy" class="spinner"></span>{{ summaryPhaseText }}
            </button>
            <span v-if="quota && quota.vip" class="quota-tip vip">{{ t('ai.quotaVip') }}</span>
            <span v-else-if="quota" class="quota-tip">{{ t('ai.quota', { r: quota.remaining, l: quota.limit }) }}</span>
          </div>
          <p v-if="summaryMsg" class="error-tip">{{ summaryMsg }}</p>

          <div v-if="summaryPanel" class="summary-panel">
            <div class="summary-tabs">
              <button class="stab" :class="{ active: activeTab === 'ai' }" @click="activeTab = 'ai'">
                <svg class="stab-ico" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8"/></svg>
                {{ t('ai.tab.ai') }}
              </button>
              <button class="stab" :class="{ active: activeTab === 'timeline' }" @click="activeTab = 'timeline'">
                <svg class="stab-ico" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                {{ t('ai.tab.timeline') }}
              </button>
              <button class="stab" :class="{ active: activeTab === 'mindmap' }" @click="activeTab = 'mindmap'">
                <svg class="stab-ico" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.59 13.51l6.83 3.98M15.41 6.51l-6.82 3.98"/></svg>
                {{ t('ai.tab.mindmap') }}
              </button>
              <span class="stab-right">
                <span v-if="basisLabel" class="basis-badge" :class="summaryTask?.basis" :title="basisTip">{{ basisLabel }}</span>
                <template v-if="activeTab === 'timeline' && transcript.length">
                  <button class="link-btn copy-link" :title="t('ai.srtTip')" @click="downloadSubtitle('srt')">{{ t('ai.srt') }}</button>
                  <button class="link-btn copy-link" :title="t('ai.txtTip')" @click="downloadSubtitle('txt')">{{ t('ai.txt') }}</button>
                </template>
                <button v-if="summaryData" class="link-btn copy-link" @click="copySummary">{{ t('ai.copy') }}</button>
              </span>
            </div>

            <div class="summary-content">
              <template v-if="activeTab === 'ai'">
                <pre v-if="!summaryData" class="stream-box">{{ streamText || t('ai.preparing') }}</pre>
                <template v-else>
                  <p class="summary-line">{{ summaryData.overview }}</p>
                  <ul class="summary-points">
                    <li v-for="p in summaryData.points" :key="p">{{ p }}</li>
                  </ul>
                  <template v-if="summaryData.chapters?.length">
                    <h4 class="summary-sec">{{ t('ai.chapters') }} <small>{{ t('ai.chaptersHint') }}</small></h4>
                    <div v-for="c in summaryData.chapters" :key="c.time + c.title" class="chapter-row">
                      <a class="ts-chip" :href="chapterHref(c.time)" target="_blank" rel="noopener">{{ c.label }}</a>
                      <div class="chapter-text">
                        <b>{{ c.title }}</b>
                        <p v-if="c.detail">{{ c.detail }}</p>
                      </div>
                    </div>
                  </template>
                </template>
              </template>

              <template v-if="activeTab === 'timeline'">
                <div v-if="transcript.length" class="transcript-list">
                  <div v-for="(t2, i) in transcript" :key="i" class="chapter-row tl-row">
                    <a class="ts-chip" :href="chapterHref(t2.time)" target="_blank" rel="noopener">{{ fmtTime(t2.time) }}</a>
                    <p class="tl-text">{{ t2.text }}</p>
                  </div>
                </div>
                <p v-else class="empty-tip">{{ summaryBusy ? t('ai.loadingSubs') : t('ai.noSubs') }}</p>
              </template>

              <template v-if="activeTab === 'mindmap'">
                <MindMap v-if="summaryData?.mindmap" :data="summaryData.mindmap" />
                <p v-else class="empty-tip">{{ summaryBusy ? t('ai.mmGenerating') : t('ai.mmFailed') }}</p>
              </template>
            </div>
          </div>
          <div v-else class="summary-empty">
            <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8"/></svg>
            <p>{{ t('ai.placeholder') }}</p>
          </div>
        </section>
      </div>
    </div>
  </section>

  <!-- ===== 三步流程 ===== -->
  <section class="steps">
    <div class="container">
      <div class="steps-grid">
        <div class="step" v-for="i in 3" :key="i" v-reveal="(i - 1) * 80">
          <span class="step-num">{{ String(i).padStart(2, '0') }}</span>
          <h4>{{ t('steps.t' + i) }}</h4>
          <p>{{ t('steps.d' + i) }}</p>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== AI 总结走查：4 Tab 自动轮播 + Mist 舞台面板交换 ===== -->
  <section id="showcase" class="showcase">
    <div class="container">
      <div class="sec-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.ai') }}</span>
        <div>
          <h2 class="sec-title">{{ t('sc.t1') }}<span class="grad"> {{ t('sc.t2') }}</span></h2>
          <p class="sec-sub">{{ t('sc.sub') }}</p>
        </div>
      </div>
      <div class="scw-grid" v-reveal="80"
           @mouseenter="scwHover = true" @mouseleave="scwHover = false">
        <div class="scw-tabs" role="tablist" :aria-label="t('nav.ai')" @keydown="scwKey">
          <button
            v-for="(ti, i) in SCW_TABS"
            :key="ti"
            class="scw-tab"
            :class="{ active: scwTab === i }"
            role="tab"
            :aria-selected="scwTab === i"
            @click="scwSelect(i)"
          >
            <span class="scw-tab-head">
              <span class="scw-tab-num">{{ String(i + 1).padStart(2, '0') }}</span>
              <span class="scw-tab-title">{{ t('sc.f' + ti + 't') }}</span>
            </span>
            <span class="scw-tab-more">
              <span class="scw-tab-desc">{{ t('sc.f' + ti + 'd') }}</span>
            </span>
            <span v-if="scwTab === i" class="scw-progress" aria-hidden="true">
              <span class="scw-progress-fill" :style="{ transform: 'scaleX(' + scwProgress + ')' }"></span>
            </span>
          </button>
        </div>

        <div class="showcase-stage scw-stage">
          <span class="stage-chip stage-chip-a">
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3 1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3Z"/></svg>
            {{ t(SCW_CHIPS[scwTab]) }}
          </span>
          <Transition name="panel-swap" mode="out-in">
            <div class="scw-panel" :key="scwTab">
              <!-- 01 高清下载（核心功能） -->
              <template v-if="scwTab === 0">
                <div class="demo-head">
                  <span class="demo-thumb">
                    <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M8 5.5v13l11-6.5-11-6.5z"/></svg>
                  </span>
                  <div class="demo-head-txt">
                    <span class="demo-tag">{{ t('sc.demo.tag') }}</span>
                    <b>{{ t('sc.demo.title') }}</b>
                  </div>
                </div>
                <div class="scw-dl-fmts">
                  <span class="scw-dl-fmt active">1080P</span>
                  <span class="scw-dl-fmt">720P</span>
                  <span class="scw-dl-fmt">{{ t('r.audio') }}</span>
                  <span class="scw-dl-fmt">
                    4K
                    <svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/></svg>
                  </span>
                </div>
                <div class="scw-dl-progress">
                  <div class="scw-dl-head">
                    <span>{{ t('r.downloading') }}</span>
                    <span>64%</span>
                  </div>
                  <div class="scw-dl-bar"><div class="scw-dl-fill"></div></div>
                  <p class="scw-dl-meta">{{ t('r.speed', { s: '3.2 MB/s' }) }} · {{ t('r.eta', { e: 12 }) }}</p>
                </div>
              </template>
              <!-- 02 章节速览 -->
              <template v-else-if="scwTab === 1">
                <div class="demo-head">
                  <span class="demo-thumb">
                    <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M8 5.5v13l11-6.5-11-6.5z"/></svg>
                  </span>
                  <div class="demo-head-txt">
                    <span class="demo-tag">{{ t('sc.demo.tag') }}</span>
                    <b>{{ t('sc.demo.title') }}</b>
                  </div>
                </div>
                <div class="demo-chapters demo-chapters-lg">
                  <span class="demo-ch"><i>00:00</i>{{ t('sc.demo.c1') }}</span>
                  <span class="demo-ch"><i>08:30</i>{{ t('sc.demo.c2') }}</span>
                  <span class="demo-ch"><i>21:45</i>{{ t('sc.demo.c3') }}</span>
                </div>
                <div class="demo-chips">
                  <span class="demo-chip">
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="5" cy="12" r="2"/><circle cx="19" cy="5.5" r="2"/><circle cx="19" cy="18.5" r="2"/><path d="M7 12h10M17 7.2L9.5 10.7M17 16.8L9.5 13.3"/></svg>
                    {{ t('sc.demo.map') }}
                  </span>
                  <span class="demo-chip">
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15h5M14 15h3"/></svg>
                    {{ t('sc.demo.srt') }}
                  </span>
                </div>
              </template>
              <!-- 03 要点提炼 -->
              <template v-else-if="scwTab === 2">
                <p class="scw-panel-label">{{ t('sc.demo.tag') }} · {{ t('sc.demo.title') }}</p>
                <p class="demo-ov">{{ t('sc.demo.ov') }}</p>
                <ul class="demo-points">
                  <li>{{ t('sc.demo.p1') }}</li>
                  <li>{{ t('sc.demo.p2') }}</li>
                  <li>{{ t('sc.demo.p3') }}</li>
                </ul>
              </template>
              <!-- 04 思维导图 -->
              <template v-else-if="scwTab === 3">
                <p class="scw-panel-label">{{ t('ai.tab.mindmap') }} · {{ t('sc.demo.tag') }}</p>
                <svg class="scw-mindmap" viewBox="0 0 440 232" aria-hidden="true">
                  <path d="M128 116 C 160 116, 164 44, 196 44" fill="none" stroke="var(--line)" stroke-width="1.5" />
                  <path d="M128 116 C 160 116, 164 116, 196 116" fill="none" stroke="var(--line)" stroke-width="1.5" />
                  <path d="M128 116 C 160 116, 164 188, 196 188" fill="none" stroke="var(--line)" stroke-width="1.5" />
                  <rect x="16" y="94" width="112" height="44" rx="12" fill="var(--ink)" />
                  <text x="72" y="121" text-anchor="middle" fill="var(--canvas)" font-size="12" font-weight="600">{{ t('sc.demo.title').slice(0, 8) }}</text>
                  <rect x="196" y="26" width="228" height="36" rx="10" fill="var(--surface)" stroke="var(--accent)" />
                  <text x="310" y="49" text-anchor="middle" fill="var(--ink)" font-size="12.5" font-weight="600">{{ t('sc.demo.c1') }}</text>
                  <rect x="196" y="98" width="228" height="36" rx="10" fill="var(--surface)" stroke="var(--accent)" />
                  <text x="310" y="121" text-anchor="middle" fill="var(--ink)" font-size="12.5" font-weight="600">{{ t('sc.demo.c2') }}</text>
                  <rect x="196" y="170" width="228" height="36" rx="10" fill="var(--surface)" stroke="var(--accent)" />
                  <text x="310" y="193" text-anchor="middle" fill="var(--ink)" font-size="12.5" font-weight="600">{{ t('sc.demo.c3') }}</text>
                </svg>
                <div class="demo-chips">
                  <span class="demo-chip">
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="5" cy="12" r="2"/><circle cx="19" cy="5.5" r="2"/><circle cx="19" cy="18.5" r="2"/><path d="M7 12h10M17 7.2L9.5 10.7M17 16.8L9.5 13.3"/></svg>
                    {{ t('sc.demo.map') }}
                  </span>
                </div>
              </template>
              <!-- 05 字幕下载 -->
              <template v-else>
                <p class="scw-panel-label">{{ t('ai.tab.timeline') }} · {{ t('sc.demo.tag') }}</p>
                <div class="scw-file">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>
                  <div class="scw-file-txt">
                    <b>{{ t('ai.subtitleFile') }}.srt</b>
                    <small>~28 KB</small>
                  </div>
                  <svg class="scw-file-dl" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
                </div>
                <div class="scw-file">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>
                  <div class="scw-file-txt">
                    <b>{{ t('ai.subtitleFile') }}.txt</b>
                    <small>~12 KB</small>
                  </div>
                  <svg class="scw-file-dl" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>
                </div>
                <p class="scw-file-hint">{{ t('ai.srtTip') }}</p>
              </template>
            </div>
          </Transition>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 大字陈述 ===== -->
  <section class="statement">
    <div class="container statement-inner" v-reveal>
      <p class="statement-line">{{ t('stmt.lines') }}</p>
      <p class="statement-sub">{{ t('stmt.sub') }}</p>
    </div>
  </section>

  <!-- ===== 平台能力：Bento ===== -->
  <section id="features" class="features">
    <div class="container">
      <div class="sec-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.features') }}</span>
        <div>
          <h2 class="sec-title">{{ t('features.t1') }}<span class="grad">{{ t('features.t2') }}</span></h2>
          <p class="sec-sub">{{ t('features.sub') }}</p>
        </div>
      </div>
      <div class="bento">
        <article class="bento-card bento-main" v-reveal>
          <h3>{{ t('features.f1t') }}</h3>
          <p class="bento-text">{{ t('features.f1d') }}</p>
          <div class="tile-grid">
            <span class="tile" v-for="p in marqueePlatforms" :key="'tile-' + p">{{ p }}</span>
          </div>
        </article>
        <article class="bento-card bento-dark" v-reveal="80">
          <h3>{{ t('bento.engine') }}</h3>
          <p class="bento-text">{{ t('bento.engineSub') }}</p>
          <div class="code-window">
            <div class="code-bar">
              <span class="code-dots" aria-hidden="true"><i></i><i></i><i></i></span>
              <span class="code-tab">sh</span>
              <button class="code-copy" @click="copyCmd">
                <svg v-if="!cmdCopied" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                <svg v-else viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>
              </button>
            </div>
            <pre class="code-body"><code><span class="tok-cmd">yt-dlp</span> <span class="tok-str">"https://example.com/video"</span> \
  <span class="tok-flag">-f</span> <span class="tok-str">"bv*+ba/b"</span></code></pre>
          </div>
          <p class="code-note"><span class="dot-ok pulse" aria-hidden="true"></span>yt-dlp · open source</p>
        </article>
        <article class="bento-card bento-wide" v-reveal="140">
          <div class="bento-cols">
            <div>
              <h3>{{ t('features.f2t') }}</h3>
              <p class="bento-text">{{ t('features.f2d') }}</p>
            </div>
            <div class="chip-grid">
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f6a') }}
              </span>
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f2b') }}
              </span>
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f3a') }}
              </span>
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f4a') }}
              </span>
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f6b') }}
              </span>
              <span class="safe-chip">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
                {{ t('features.f3b') }}
              </span>
            </div>
          </div>
        </article>
      </div>
    </div>
  </section>

  <!-- ===== 三种方式对比 ===== -->
  <section id="compare" class="compare">
    <div class="container">
      <div class="sec-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.features') }}</span>
        <div>
          <h2 class="sec-title">{{ t('cmp.title') }}</h2>
          <p class="sec-sub">{{ t('cmp.sub') }}</p>
        </div>
      </div>
      <div class="cmp-card" v-reveal="80">
        <table class="cmp-table">
          <thead>
            <tr>
              <th scope="col" class="cmp-corner"></th>
              <th scope="col" class="cmp-us">{{ t('cmp.h1') }}</th>
              <th scope="col">{{ t('cmp.h2') }}</th>
              <th scope="col">{{ t('cmp.h3') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="i in 4" :key="i">
              <th scope="row">{{ t('cmp.r' + i) }}</th>
              <td class="cmp-us" :class="{ on: i <= 3 }">{{ i <= 3 ? '✓' : '—' }}</td>
              <td :class="{ on: i === 4 }">{{ i === 4 ? '✓' : '—' }}</td>
              <td :class="{ on: i === 4 }">{{ i === 4 ? '✓' : '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="cmp-legend">{{ t('cmp.legend') }}</p>
    </div>
  </section>

  <!-- ===== 使用场景 ===== -->
  <section id="scene" class="scene">
    <div class="container">
      <div class="sec-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.features') }}</span>
        <div>
          <h2 class="sec-title">{{ t('scene.t1') }}<span class="grad"> {{ t('scene.t2') }}</span></h2>
          <p class="sec-sub">{{ t('scene.sub') }}</p>
        </div>
      </div>
      <div class="scene-grid">
        <div class="scene-card" v-for="i in 4" :key="i" v-reveal="(i - 1) * 60">
          <span class="scene-num">{{ String(i).padStart(2, '0') }}</span>
          <h4>{{ t('scene.c' + i + 't') }}</h4>
          <p>{{ t('scene.c' + i + 'd') }}</p>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 用户反馈轮播（人物为虚构示例，模板惯例；文案可随时替换为真实反馈） ===== -->
  <section id="reviews" class="stories">
    <div class="container">
      <div class="sec-head sec-head-center" v-reveal>
        <span class="sec-eyebrow">{{ t('rev.eyebrow') }}</span>
        <h2 class="sec-title">{{ t('rev.title') }}</h2>
      </div>
      <div
        class="rev-frame"
        v-reveal="80"
        tabindex="0"
        role="region"
        aria-roledescription="carousel"
        :aria-label="t('rev.eyebrow')"
        @mouseenter="revHover = true"
        @mouseleave="revHover = false"
        @keydown="revKey"
        @pointerdown="onRevDown"
        @pointermove="onRevMove"
        @pointerup="onRevUp"
        @pointercancel="onRevUp"
      >
        <Transition :name="'rev-' + revDir">
          <figure class="rev-slide" :key="revIdx" :style="dragStyle">
            <span class="rev-quote-mark" aria-hidden="true"><i></i><i></i></span>
            <blockquote>{{ t('rev.q' + (revIdx + 1)) }}</blockquote>
            <figcaption class="rev-meta">
              <span class="rev-avatar" :class="'rev-av-' + revIdx" aria-hidden="true">{{ revInitials(revIdx) }}</span>
              <span class="rev-who">
                <b>{{ t('rev.n' + (revIdx + 1)) }}</b>
                <i>{{ t('rev.r' + (revIdx + 1)) }}</i>
              </span>
              <span class="rev-chip">{{ t('rev.c' + (revIdx + 1)) }}</span>
            </figcaption>
          </figure>
        </Transition>
        <div class="rev-controls">
          <span class="rev-dots">
            <button v-for="i in 4" :key="i" class="rev-dot" :class="{ on: revIdx === i - 1 }"
                    :aria-label="String(i)" @click="revSet(i - 1)"></button>
          </span>
          <span class="rev-counter">{{ String(revIdx + 1).padStart(2, '0') }} / 04</span>
          <span class="rev-arrows">
            <button class="rev-arrow" aria-label="previous" @click="revGo(-1)">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M12 19l-7-7 7-7"/></svg>
            </button>
            <button class="rev-arrow" aria-label="next" @click="revGo(1)">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
            </button>
          </span>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 定价 ===== -->
  <section id="pricing" class="pricing">
    <div class="container">
      <div class="sec-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.pricing') }}</span>
        <div>
          <h2 class="sec-title">{{ t('pricing.t1') }}<span class="grad">{{ t('pricing.t2') }}</span></h2>
          <p class="sec-sub">{{ t('pricing.sub') }}</p>
        </div>
      </div>
      <div class="plan-grid">
        <div
          v-for="(p, i) in plansView"
          :key="p.id"
          v-reveal="i * 80"
          class="plan-card"
          :class="{ highlight: p.highlight }"
        >
          <span v-if="p.highlight" class="plan-badge">{{ t('pricing.popular') }}</span>
          <h4>{{ p.name }}</h4>
          <div class="plan-price">
            <template v-if="p.price > 0"><em>¥</em>{{ p.price }}<small>{{ p.period }}</small></template>
            <template v-else><em>¥</em>0<small>{{ t('plans.free.p') }}</small></template>
            <small v-if="approx(p.price, locale)" class="price-approx">{{ approx(p.price, locale) }}</small>
          </div>
          <ul class="plan-feats">
            <li v-for="f in p.features" :key="f">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>
              {{ f }}
            </li>
          </ul>
          <button
            class="btn btn-block"
            :class="p.highlight ? 'btn-primary btn-lg' : 'btn-outline'"
            @click="p.price > 0 ? startPay(p) : null"
          >
            {{ p.price > 0 ? (isVip ? t('pricing.renew') : t('pricing.buy')) : t('pricing.freeBtn') }}
          </button>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== FAQ：左标题右手风琴 ===== -->
  <section id="faq" class="faq">
    <div class="container faq-inner">
      <div class="faq-head" v-reveal>
        <span class="sec-eyebrow">{{ t('nav.faq') }}</span>
        <h2 class="sec-title">{{ t('faq.title') }}</h2>
        <p class="sec-sub">{{ t('faq.contact') }}</p>
      </div>
      <div class="faq-list" v-reveal="80">
        <div class="faq-item" v-for="i in 7" :key="i" :class="{ open: openFaq === i - 1 }">
          <button class="faq-q" :aria-expanded="openFaq === i - 1" @click="toggleFaq(i - 1)">
            <span>{{ t('faq.q' + i) }}</span>
            <span class="faq-plus" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
            </span>
          </button>
          <div class="faq-a-wrap">
            <div class="faq-a"><p>{{ t('faq.a' + i) }}</p></div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <!-- ===== 终 CTA：第二个渐变实例 ===== -->
  <section class="cta-band" id="start">
    <div class="container">
      <div class="cta-frame" v-reveal>
        <GradientCanvas :seed="7" />
        <div class="cta-content">
          <h2>{{ t('cta.t') }}</h2>
          <p class="cta-sub">{{ t('cta.sub') }}</p>
          <div class="cta-btns">
            <a class="btn btn-primary btn-lg" href="#hero">
              {{ t('cta.btn') }}
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
            </a>
            <a class="btn-glass" href="#pricing">{{ t('nav.pricing') }}</a>
          </div>
          <p class="cta-note">{{ t('hero.trust') }}</p>
        </div>
        <span class="stage-chip cta-chip-a">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3 1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3Z"/></svg>
          {{ t('cta.chip2') }}
        </span>
        <span class="stage-chip cta-chip-b">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/></svg>
          {{ t('cta.chip1') }}
        </span>
      </div>
    </div>
  </section>

  <!-- ===== 页脚 ===== -->
  <footer class="footer">
    <div class="container footer-grid" v-reveal>
      <div class="footer-brand">
        <p class="footer-logo">
          <span class="logo-mark" aria-hidden="true">
            <svg viewBox="0 0 32 32" width="26" height="26" fill="none">
              <rect width="32" height="32" rx="9" fill="url(#lg-logo)" />
              <path d="M10 21.5 C 13 15, 18 13, 24 11.5" stroke="#fff" stroke-width="2.6" stroke-linecap="round" fill="none" />
              <circle cx="23" cy="23" r="2.2" fill="#fff" />
            </svg>
          </span>
          极易下
        </p>
        <p class="footer-desc">{{ t('hero.sub') }}</p>
        <p class="footer-status"><span class="dot-ok pulse" aria-hidden="true"></span>{{ t('footer.status') }}</p>
      </div>
      <nav class="footer-col" aria-label="Footer">
        <h5>{{ t('footer.links') }}</h5>
        <a href="#showcase">{{ t('nav.ai') }}</a>
        <a href="#features">{{ t('nav.features') }}</a>
        <a href="#pricing">{{ t('nav.pricing') }}</a>
        <a href="#faq">{{ t('nav.faq') }}</a>
      </nav>
      <p class="footer-disclaimer">{{ t('footer.disclaimer') }}</p>
    </div>
    <div class="container footer-bottom">
      <p>{{ t('footer.copy') }}</p>
    </div>
  </footer>

  <!-- ===== 登录 / 注册弹窗 ===== -->
  <div v-if="authModal" class="modal-mask" @click.self="authModal = false">
    <div class="modal auth-modal">
      <h3 class="modal-title">{{ authMode === 'login' ? t('auth.loginTitle') : t('auth.registerTitle') }}</h3>
      <form class="auth-form" @submit.prevent="submitAuth">
        <label class="auth-field">
          <span>{{ t('auth.email') }}</span>
          <input v-model="authForm.email" type="email" required autocomplete="email" />
        </label>
        <label class="auth-field">
          <span>{{ t('auth.password') }}</span>
          <input v-model="authForm.password" type="password" minlength="8" required
                 :autocomplete="authMode === 'login' ? 'current-password' : 'new-password'" />
        </label>
        <p v-if="authError" class="error-tip">{{ authError }}</p>
        <button class="btn btn-primary btn-block btn-lg" type="submit" :disabled="authBusy">
          {{ authMode === 'login' ? t('auth.submitLogin') : t('auth.submitRegister') }}
        </button>
      </form>
      <button class="link-btn" @click="authMode = authMode === 'login' ? 'register' : 'login'; authError = ''">
        {{ authMode === 'login' ? t('auth.toRegister') : t('auth.toLogin') }}
      </button>
    </div>
  </div>

  <!-- ===== 支付弹窗（Stripe 跳转 / 模拟收银台 / 结果确认） ===== -->
  <div v-if="payModal" class="modal-mask" @click.self="closePay">
    <div class="modal">
      <template v-if="payState === 'redirecting'">
        <h3 class="modal-title">{{ selectedPlan?.name }}</h3>
        <div class="pay-success">
          <span class="spinner"></span>
          <p>{{ t('pay.redirecting') }}</p>
        </div>
      </template>
      <template v-else-if="payState === 'confirming'">
        <div class="pay-success">
          <span class="spinner"></span>
          <h3>{{ t('pay.confirming') }}</h3>
        </div>
        <button class="link-btn" @click="closePay">{{ t('pay.cancel') }}</button>
      </template>
      <template v-else-if="payState === 'paying'">
        <h3 class="modal-title">{{ selectedPlan?.name }}</h3>
        <p class="modal-amount">¥ {{ selectedPlan?.price }}</p>
        <div class="fake-qr" aria-hidden="true">
          <canvas ref="qrCanvas" width="180" height="180"></canvas>
          <p class="qr-tip">{{ t('pay.scan') }}<br />{{ t('pay.mockTip') }}</p>
        </div>
        <button class="btn btn-primary btn-block btn-lg" @click="confirmMockPay">{{ t('pay.confirm') }}</button>
        <button class="link-btn" @click="closePay">{{ t('pay.cancel') }}</button>
      </template>
      <template v-else-if="payState === 'paid'">
        <div class="pay-success">
          <div class="success-icon">✓</div>
          <h3>{{ t('pay.success') }}</h3>
          <p>
            <template v-if="selectedPlan">{{ t('pay.successDesc', { n: selectedPlan.name }) }}<br /></template>
            <template v-if="vipUntilText">{{ t('nav.vipUntil', { d: vipUntilText }) }}<br /></template>
            <template v-if="payOrder?.pay?.pay_type === 'mock_qr'">{{ t('pay.mockNote') }}</template>
          </p>
        </div>
        <button class="btn btn-primary btn-block btn-lg" @click="closePay">{{ t('pay.ok') }}</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
/* ==========================================================================
   极易下 · WebGL 渐变玻璃风 · 组件层
   药丸按钮 / 玻璃面板 / 圆角卡片 / 绿色强调 / 两种缓动（entrance + swap）
   ========================================================================== */

/* ---------- 按钮体系 ---------- */
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 48px;
  padding: 0 22px;
  border-radius: var(--r-pill);
  background: var(--ink);
  color: var(--canvas);
  border: 1px solid var(--ink);
  font-size: 15.5px;
  font-weight: 600;
  font-family: var(--font-sans);
  letter-spacing: 0;
  transition: background 0.25s var(--ease-swap), color 0.25s var(--ease-swap),
    border-color 0.25s var(--ease-swap), transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
.btn:hover { background: var(--accent); border-color: var(--accent); color: #fff; transform: translateY(-1px); }
.btn:active { transform: translateY(0); }
.btn:disabled { background: var(--btn-disabled); border-color: var(--btn-disabled); color: var(--btn-disabled-text); cursor: not-allowed; transform: none; }
.btn-lg { height: 52px; padding: 0 26px; }
.btn-sm { height: 40px; padding: 0 18px; font-size: 14.5px; }
.btn-block { width: 100%; }
.btn-outline {
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--line);
}
.btn-outline:hover { background: var(--surface); color: var(--ink); border-color: var(--ink); transform: translateY(-1px); }
.btn-primary { background: var(--ink); border-color: var(--ink); color: var(--canvas); }
.btn-primary:hover { background: var(--accent); border-color: var(--accent); }

/* 文字链按钮 */
.link-btn {
  background: none;
  border: none;
  padding: 0;
  color: var(--ink-soft);
  font-size: 14px;
  font-weight: 500;
  font-family: var(--font-sans);
  transition: color 0.15s;
}
.link-btn:hover { color: var(--ink); }

/* 强调 span（标题里的高亮词）：绿色 */
.grad { color: var(--accent); }

/* ---------- 区块标题：eyebrow + 大标题 + sub ---------- */
.sec-head {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-bottom: 56px;
}
.sec-eyebrow {
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--accent);
}
.sec-title {
  font-size: clamp(34px, 4vw, 56px);
  font-weight: 600;
  letter-spacing: -0.03em;
  line-height: 1.06;
  color: var(--ink);
}
.sec-sub {
  font-size: 18px;
  line-height: 1.6;
  color: var(--ink-soft);
  max-width: 720px;
}

/* ---------- 通用小件 ---------- */
.error-tip {
  color: var(--negative);
  font-size: 14px;
  line-height: 1.5;
}
.dot-ok {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  flex: none;
}
.dot-ok.pulse { animation: pulse-dot 2s ease-out infinite; }
.spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  flex: none;
}

/* ---------- 导航栏 ---------- */
.nav {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 50;
  height: 72px;
  transition: background-color 0.3s, border-color 0.3s, backdrop-filter 0.3s;
  border-bottom: 1px solid transparent;
}
.nav.scrolled {
  background: rgba(251, 250, 248, 0.78);
  -webkit-backdrop-filter: blur(14px) saturate(140%);
  backdrop-filter: blur(14px) saturate(140%);
  border-bottom-color: rgba(14, 21, 37, 0.06);
}
html.dark .nav.scrolled {
  background: rgba(15, 19, 26, 0.78);
  border-bottom-color: rgba(240, 242, 246, 0.08);
}
.nav-inner {
  height: 72px;
  display: flex;
  align-items: center;
  gap: 20px;
}
.logo {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex: none;
}
.logo-mark { display: inline-flex; }
.logo-word {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 20px;
  letter-spacing: -0.02em;
  color: var(--ink);
}
.nav-links {
  display: flex;
  gap: 32px;
  margin: 0 auto;
}
.nav-links a {
  font-size: 15px;
  font-weight: 500;
  color: var(--ink-soft);
  transition: color 0.15s;
}
.nav-links a:hover { color: var(--ink); }
.nav-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-left: auto;
  flex: none;
}
.nav-select {
  appearance: none;
  -webkit-appearance: none;
  background: transparent;
  border: 1px solid transparent;
  border-radius: var(--r-pill);
  padding: 6px 10px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ink-soft);
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
  max-width: 120px;
}
.nav-select:hover { background: rgba(14, 21, 37, 0.05); }
html.dark .nav-select:hover { background: rgba(240, 242, 246, 0.08); }
.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: 13px;
  color: var(--ink-soft);
  max-width: 220px;
}
.user-chip.vip { border-color: var(--accent); background: var(--accent-tint); }
.user-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.vip-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  color: #fff;
  background: var(--accent);
  border-radius: var(--r-pill);
  padding: 2px 8px;
  font-size: 11px;
  flex: none;
}
.vip-days { font-family: var(--font-mono); font-size: 11px; color: var(--muted); flex: none; }
.menu-btn {
  display: none;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  align-items: center;
  justify-content: center;
}
.nav-progress {
  position: absolute;
  left: 0;
  bottom: -1px;
  height: 2px;
  background: var(--accent);
  transition: width 0.1s linear;
}
.nav-sheet {
  display: none;
}

/* ---------- Hero ---------- */
.hero {
  position: relative;
  overflow: hidden;
  min-height: 880px;
  padding-top: 152px;
}
.hero-arc {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 160px;
  pointer-events: none;
  z-index: 2;
}
.hero-arc svg { width: 100%; height: 100%; display: block; }
.hero-grid {
  position: relative;
  z-index: 10;
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  gap: 24px;
  align-items: start;
}
.hero-copy { grid-column: 1 / 7; padding-top: 16px; }
.hero-chip {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  height: 32px;
  padding: 0 14px 0 6px;
  border-radius: var(--r-pill);
  background: var(--glass-soft);
  border: 1px solid var(--glass-border);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ink);
  transition: transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
.hero-chip:hover { transform: translateY(-1px); box-shadow: var(--shadow-card); }
.chip-new {
  background: var(--ink);
  color: var(--canvas);
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: var(--r-pill);
  flex: none;
}
.chip-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hero-title {
  font-size: clamp(42px, 5.5vw, 78px);
  font-weight: 600;
  line-height: 1.04;
  letter-spacing: -0.03em;
  color: var(--ink);
  max-width: 660px;
  margin-top: 28px;
}
.hero-sub {
  font-size: 19px;
  line-height: 1.6;
  color: var(--ink-soft);
  max-width: 520px;
  margin-top: 24px;
}
.input-card {
  margin-top: 32px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px;
  border-radius: var(--r-pill);
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  -webkit-backdrop-filter: var(--glass-blur);
  backdrop-filter: var(--glass-blur);
  box-shadow: var(--shadow-panel), 0 0 0 1px rgba(14, 21, 37, 0.06);
  max-width: 620px;
}
.url-input {
  flex: 1;
  min-width: 0;
  height: 48px;
  padding: 0 18px;
  border: none;
  background: transparent;
  font-size: 15px;
  color: var(--ink);
  outline: none;
}
.url-input::placeholder { color: var(--muted); }
.hero-error { margin-top: 12px; }
.hero-trust {
  margin-top: 18px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ink-soft);
}

/* Hero 载入动画（reduced-motion 由全局规则冻结） */
.anim, .anim-soft {
  animation: hero-in 0.8s var(--ease-entrance) both;
  animation-delay: var(--d, 0s);
}
.anim-soft { animation-name: hero-in-soft; }
@keyframes hero-in {
  from { opacity: 0; transform: translateY(20px); }
  to   { opacity: 1; transform: none; }
}
@keyframes hero-in-soft {
  from { opacity: 0; }
  to   { opacity: 1; }
}

/* 面板堆栈 */
.hero-stage {
  grid-column: 7 / 13;
  perspective: 1800px;
  height: 540px;
}
.panel-stack {
  position: relative;
  height: 100%;
  transform-style: preserve-3d;
  transition: transform 0.6s var(--ease-swap);
  will-change: transform;
}
.panel { position: absolute; }
.panel-a { left: 6%; top: 96px; width: 440px; max-width: 100%; }
.panel-b { right: 0; top: 24px; width: 250px; }
.panel-c { left: 0; top: 392px; width: 300px; }
.panel-bob { animation: bob var(--bob-dur, 6s) ease-in-out var(--bob-delay, 0s) infinite; }
.panel-card {
  background: var(--glass-bg);
  -webkit-backdrop-filter: var(--glass-blur);
  backdrop-filter: var(--glass-blur);
  border: 1px solid var(--glass-border);
  border-radius: var(--r-panel);
  box-shadow: var(--shadow-panel), 0 0 0 1px rgba(14, 21, 37, 0.06);
  padding: 20px;
}
.p-head {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 15px;
  color: var(--ink);
}
.p-head b { font-weight: 600; }
.chip-tint {
  margin-left: auto;
  background: var(--accent-tint);
  color: var(--accent-dark);
  font-size: 12px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: var(--r-pill);
  flex: none;
}
.p-ring-row {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 16px;
}
.p-ring-txt b { display: block; font-size: 15px; font-weight: 600; color: var(--ink); }
.p-ring-txt span { font-size: 13px; color: var(--muted); }
.p-divider {
  height: 1px;
  background: var(--line);
  margin: 16px 0;
}
.p-row {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 40px;
  font-size: 13.5px;
  color: var(--ink);
}
.p-row small {
  margin-left: auto;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--muted);
}
.p-row-done span { color: var(--ink); }
.p-label { font-size: 12.5px; color: var(--muted); }
.p-value {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 28px;
  letter-spacing: -0.02em;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  margin-top: 4px;
}
.p-value-sub {
  display: block;
  font-family: var(--font-sans);
  font-weight: 400;
  font-size: 12.5px;
  color: var(--muted);
  letter-spacing: 0;
  margin-top: 4px;
}
.p-spark { margin-top: 12px; width: 100%; height: auto; }
.p-spark-labels {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--muted);
  margin-top: 4px;
}
.panel-row { display: flex; align-items: center; gap: 12px; }
.check-circle {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--accent-tint);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.panel-row-txt b { display: block; font-size: 14px; font-weight: 600; color: var(--ink); }
.panel-row-txt span { font-size: 12.5px; color: var(--muted); }
.p-link {
  margin-left: auto;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-dark);
  flex: none;
}

/* ---------- 平台跑马灯 ---------- */
.brandbar { padding-top: 16px; padding-bottom: 72px; }
.brandbar-label {
  text-align: center;
  font-size: 14px;
  font-weight: 500;
  color: var(--muted);
  margin-bottom: 32px;
}
.marquee {
  overflow: hidden;
  height: 56px;
  -webkit-mask-image: linear-gradient(90deg, transparent, #000 12%, #000 88%, transparent);
  mask-image: linear-gradient(90deg, transparent, #000 12%, #000 88%, transparent);
}
.marquee-track {
  display: flex;
  align-items: center;
  gap: 72px;
  height: 100%;
  width: max-content;
  animation: marquee 38s linear infinite;
}
.marquee:hover .marquee-track { animation-play-state: paused; }
.marquee-item {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 19px;
  letter-spacing: -0.01em;
  color: var(--logo-gray);
  white-space: nowrap;
  transition: color 0.2s;
}
.marquee-item:hover { color: var(--ink); }

/* ---------- 指标带 ---------- */
.metrics { padding-block: 40px; }
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border-block: 1px solid var(--line);
  padding-block: 48px;
}
.metric { padding: 0 32px; }
.metric:first-child { padding-left: 0; }
.metric-num {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: clamp(40px, 4.4vw, 60px);
  letter-spacing: -0.03em;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  line-height: 1.05;
}
.metric-label { font-size: 16px; font-weight: 500; color: var(--ink); margin-top: 8px; }
.metric-note { font-size: 13.5px; color: var(--muted); margin-top: 4px; max-width: 220px; }

/* ---------- 三步流程 ---------- */
.steps { padding-block: 64px 32px; }
.steps-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 24px;
}
.step {
  border-top: 1px solid var(--line);
  padding-top: 24px;
}
.step-num {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  color: var(--accent);
}
.step h4 {
  font-size: 22px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--ink);
  margin-top: 12px;
}
.step p {
  font-size: 15px;
  line-height: 1.6;
  color: var(--ink-soft);
  margin-top: 8px;
}

/* ---------- 解析结果 / 下载（功能区换肤） ---------- */
.result { padding-block: 24px 48px; }
.result-card {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: 24px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--r-card);
  box-shadow: var(--shadow-card);
  padding: 24px;
}
.result-side { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.result-media {
  border-radius: var(--r-tile);
  overflow: hidden;
  aspect-ratio: 16 / 10;
  background: var(--mist);
}
.result-media img { width: 100%; height: 100%; object-fit: cover; display: block; }
.thumb-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: var(--muted);
  font-size: 13px;
}
.result-title-row { display: flex; align-items: flex-start; gap: 8px; }
.result-title {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--ink);
  flex: 1;
  min-width: 0;
}
.icon-btn {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  transition: color 0.15s, border-color 0.15s;
}
.icon-btn:hover { color: var(--ink); border-color: var(--ink); }
.result-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12.5px;
  color: var(--muted);
  align-items: center;
}
.platform-tag {
  background: var(--accent-tint);
  color: var(--accent-dark);
  font-weight: 600;
  border-radius: var(--r-chip);
  padding: 3px 8px;
  font-size: 12px;
}
.fmt-label { font-size: 13px; font-weight: 600; color: var(--ink); margin-top: 4px; }
.fmt-list { display: flex; flex-wrap: wrap; gap: 8px; }
.fmt-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-soft);
  transition: border-color 0.15s, background 0.15s, color 0.15s;
}
.fmt-chip:hover { border-color: var(--ink); color: var(--ink); }
.fmt-chip.active {
  background: var(--ink);
  border-color: var(--ink);
  color: var(--canvas);
}
.fmt-chip.vip { color: var(--muted); }
.fmt-chip small { font-family: var(--font-mono); font-size: 11px; opacity: 0.75; }
.vip-lock { flex: none; }
.progress-area { margin-top: 4px; }
.progress-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: var(--ink-soft);
  margin-bottom: 8px;
}
.progress-bar {
  height: 8px;
  border-radius: var(--r-pill);
  background: var(--mist);
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  border-radius: var(--r-pill);
  background: linear-gradient(90deg, var(--grad-1), var(--grad-2), var(--grad-3));
  transition: width 0.4s var(--ease-swap);
}
.progress-meta { font-size: 12px; color: var(--muted); margin-top: 8px; }
.done-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.done-badge {
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-dark);
  background: var(--accent-tint);
  padding: 6px 12px;
  border-radius: var(--r-pill);
}

/* AI 总结工作台 */
.result-main { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.ai-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.ai-btn { min-width: 160px; }
.quota-tip { font-size: 12.5px; color: var(--muted); }
.quota-tip.vip {
  color: var(--accent-dark);
  background: var(--accent-tint);
  padding: 4px 12px;
  border-radius: var(--r-pill);
  font-weight: 600;
}
.summary-panel {
  border: 1px solid var(--line);
  border-radius: var(--r-panel);
  overflow: hidden;
  background: var(--surface);
}
.summary-tabs {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  background: var(--mist);
  flex-wrap: wrap;
}
.stab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 16px;
  border-radius: var(--r-pill);
  border: 1px solid transparent;
  background: transparent;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--muted);
  transition: background 0.2s var(--ease-swap), color 0.2s var(--ease-swap);
}
.stab:hover { color: var(--ink); }
.stab.active { background: var(--ink); color: var(--canvas); }
.stab-ico { flex: none; }
.stab-right {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.basis-badge {
  font-size: 12px;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: var(--r-pill);
  background: var(--accent-tint);
  color: var(--accent-dark);
}
.basis-badge.meta {
  background: var(--caution-tint);
  color: var(--caution);
}
.copy-link { font-size: 13px; }
.summary-content { padding: 18px; max-height: 480px; overflow-y: auto; }
.stream-box {
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--ink-soft);
}
.summary-line { font-size: 15px; line-height: 1.7; color: var(--ink); }
.summary-points { margin: 12px 0 0 0; padding: 0; list-style: none; }
.summary-points li {
  position: relative;
  padding-left: 18px;
  font-size: 14.5px;
  line-height: 1.65;
  color: var(--ink-soft);
  margin-top: 8px;
}
.summary-points li::before {
  content: "";
  position: absolute;
  left: 2px;
  top: 0.62em;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}
.summary-sec {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
  margin-top: 20px;
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.summary-sec small { font-size: 12px; font-weight: 400; color: var(--muted); }
.chapter-row {
  display: flex;
  gap: 12px;
  padding: 12px 0;
  border-top: 1px solid var(--line);
}
.chapter-row:first-of-type { border-top: none; }
.ts-chip {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent-dark);
  background: var(--accent-tint);
  border-radius: var(--r-chip);
  padding: 4px 8px;
  height: fit-content;
  flex: none;
  transition: background 0.15s;
}
.ts-chip:hover { background: var(--accent); color: #fff; }
.chapter-text b { font-size: 14px; color: var(--ink); font-weight: 600; }
.chapter-text p { font-size: 13.5px; color: var(--ink-soft); margin-top: 4px; line-height: 1.6; }
.transcript-list { display: flex; flex-direction: column; }
.tl-row { border-top: none; padding: 8px 0; }
.tl-text { font-size: 14px; color: var(--ink-soft); line-height: 1.6; padding-top: 4px; }
.empty-tip { font-size: 14px; color: var(--muted); }
.summary-empty {
  border: 1px dashed var(--line);
  border-radius: var(--r-panel);
  padding: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--muted);
  font-size: 14px;
}

/* ---------- AI 总结走查：Tab 自动轮播 + 舞台面板 ---------- */
.showcase { padding-block: 96px 64px; }
.scw-grid {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
  gap: 24px;
  align-items: start;
}
.scw-tabs { display: flex; flex-direction: column; gap: 8px; }
.scw-tab {
  position: relative;
  display: block;
  width: 100%;
  text-align: left;
  padding: 20px 24px 24px;
  border-radius: var(--r-panel);
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  transition: background 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap), border-color 0.25s var(--ease-swap);
}
.scw-tab-head { display: flex; align-items: baseline; gap: 12px; }
.scw-tab-num {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  flex: none;
}
.scw-tab-title {
  font-family: var(--font-display);
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--muted);
  transition: color 0.2s;
}
.scw-tab:hover .scw-tab-title { color: var(--ink-soft); }
.scw-tab-more {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.35s var(--ease-swap);
}
.scw-tab-desc {
  overflow: hidden;
  font-size: 15px;
  line-height: 1.6;
  color: var(--ink-soft);
  opacity: 0;
  transition: opacity 0.3s var(--ease-swap);
}
.scw-tab.active { background: var(--surface); border-color: var(--line); box-shadow: var(--shadow-card); }
.scw-tab.active .scw-tab-title { color: var(--ink); }
.scw-tab.active .scw-tab-more { grid-template-rows: 1fr; }
.scw-tab.active .scw-tab-desc { opacity: 1; }
.scw-progress {
  position: absolute;
  left: 24px;
  right: 24px;
  bottom: 12px;
  height: 2px;
  border-radius: 2px;
  background: var(--line);
  overflow: hidden;
}
.scw-progress-fill {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #ff9e7a, #b39dff, #8fd3ff);
  transform-origin: left;
  will-change: transform;
}
.scw-stage {
  height: 540px;
  min-height: 0;
  perspective: 1600px;
}
.scw-panel {
  position: relative;
  z-index: 1;
  width: 88%;
  max-width: 480px;
  background: var(--glass-bg);
  -webkit-backdrop-filter: var(--glass-blur);
  backdrop-filter: var(--glass-blur);
  border: 1px solid var(--glass-border);
  border-radius: var(--r-panel);
  box-shadow: var(--shadow-panel), 0 0 0 1px rgba(14, 21, 37, 0.06);
  padding: 28px;
  transform: rotateX(4deg) rotateY(-6deg);
}
.scw-panel-label { font-size: 12.5px; color: var(--muted); }
.demo-chapters-lg { gap: 12px; margin-top: 20px; }
.demo-chapters-lg .demo-ch { font-size: 14px; padding: 6px 0; }
.scw-mindmap { width: 100%; height: auto; margin-top: 12px; }
.scw-file {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  margin-top: 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-tile);
  background: var(--surface);
}
.scw-file-txt b { display: block; font-size: 14px; font-weight: 600; color: var(--ink); }
.scw-file-txt small { font-family: var(--font-mono); font-size: 12px; color: var(--muted); }
.scw-file-dl { margin-left: auto; color: var(--accent); }
.scw-file-hint { font-size: 12.5px; color: var(--muted); margin-top: 12px; line-height: 1.6; }
/* 下载演示面板（Tab 01） */
.scw-dl-fmts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.scw-dl-fmt {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 14px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-soft);
}
.scw-dl-fmt.active { background: var(--ink); border-color: var(--ink); color: var(--canvas); }
.scw-dl-progress { margin-top: 18px; }
.scw-dl-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: var(--ink-soft);
  margin-bottom: 8px;
}
.scw-dl-bar {
  height: 8px;
  border-radius: var(--r-pill);
  background: var(--mist);
  overflow: hidden;
}
.scw-dl-fill {
  height: 100%;
  width: 64%;
  border-radius: var(--r-pill);
  background: linear-gradient(90deg, var(--grad-1), var(--grad-2), var(--grad-3));
}
.scw-dl-meta {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--muted);
  margin-top: 8px;
}
/* 面板交换动画（out-in） */
.panel-swap-enter-active { transition: opacity 0.35s var(--ease-swap), transform 0.45s var(--ease-swap); }
.panel-swap-leave-active { transition: opacity 0.22s var(--ease-swap), transform 0.22s var(--ease-swap); }
.panel-swap-enter-from { opacity: 0; transform: rotateX(4deg) rotateY(-6deg) translateX(32px); }
.panel-swap-leave-to { opacity: 0; transform: rotateX(4deg) rotateY(-6deg) translateX(-24px); }

/* ---------- 用户评价轮播（Mist 带，模板 stories 区） ---------- */
.stories { background: var(--mist); padding-block: 96px; }
.sec-head-center { align-items: center; text-align: center; }
.sec-head-center .sec-title { max-width: 720px; }
.rev-frame {
  position: relative;
  max-width: 880px;
  margin: 0 auto;
  touch-action: pan-y;
  cursor: grab;
  outline-offset: 6px;
}
.rev-frame:active { cursor: grabbing; }
.rev-slide { margin: 0; }
.rev-quote-mark { display: inline-flex; gap: 6px; }
.rev-quote-mark i {
  width: 18px;
  height: 24px;
  border-radius: 3px 12px 12px 3px;
  background: linear-gradient(135deg, #ff9e7a, #b39dff);
}
.rev-quote-mark i:last-child { opacity: 0.55; }
.rev-slide blockquote {
  font-family: var(--font-display);
  font-weight: 500;
  font-size: clamp(24px, 2.8vw, 36px);
  line-height: 1.3;
  letter-spacing: -0.02em;
  color: var(--ink);
  margin: 24px 0 40px;
}
.rev-meta { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
.rev-avatar {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 18px;
  color: var(--ink);
  flex: none;
}
.rev-av-0 { background: linear-gradient(135deg, #ffe08a, #ff9e7a); }
.rev-av-1 { background: linear-gradient(135deg, #b39dff, #8fd3ff); }
.rev-av-2 { background: linear-gradient(135deg, #9eecd0, #8fd3ff); }
.rev-av-3 { background: linear-gradient(135deg, #ffe08a, #b39dff); }
.rev-who b { display: block; font-size: 16px; font-weight: 600; color: var(--ink); }
.rev-who i { font-style: normal; font-size: 14px; color: var(--muted); }
.rev-chip {
  margin-left: auto;
  height: 36px;
  display: inline-flex;
  align-items: center;
  padding: 0 16px;
  border-radius: var(--r-pill);
  border: 1.5px solid transparent;
  background:
    linear-gradient(var(--surface), var(--surface)) padding-box,
    linear-gradient(135deg, #ff9e7a, #b39dff, #8fd3ff) border-box;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.rev-controls { margin-top: 48px; display: flex; align-items: center; gap: 16px; }
.rev-dots { display: inline-flex; align-items: center; gap: 8px; }
.rev-dot {
  width: 8px;
  height: 8px;
  border-radius: var(--r-pill);
  border: none;
  padding: 0;
  background: var(--logo-gray);
  opacity: 0.5;
  transition: width 0.3s var(--ease-swap), background 0.3s, opacity 0.3s;
}
.rev-dot.on {
  width: 24px;
  opacity: 1;
  background: linear-gradient(90deg, #ff9e7a, #b39dff);
}
.rev-counter { font-family: var(--font-mono); font-size: 13px; color: var(--muted); margin-left: 8px; }
.rev-arrows { margin-left: auto; display: inline-flex; gap: 10px; }
.rev-arrow {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.2s, color 0.2s, border-color 0.2s;
}
.rev-arrow:hover { background: var(--ink); color: var(--canvas); border-color: var(--ink); }
/* 轮播滑动（方向感知） */
.rev-next-enter-active, .rev-next-leave-active,
.rev-prev-enter-active, .rev-prev-leave-active {
  transition: opacity 0.55s var(--ease-swap), transform 0.55s var(--ease-swap);
}
.rev-next-leave-active, .rev-prev-leave-active { position: absolute; inset: 0; }
.rev-next-enter-from { opacity: 0; transform: translateX(80px); }
.rev-next-leave-to { opacity: 0; transform: translateX(-80px); }
.rev-prev-enter-from { opacity: 0; transform: translateX(-80px); }
.rev-prev-leave-to { opacity: 0; transform: translateX(80px); }
.showcase-stage {
  position: relative;
  border-radius: var(--r-card);
  background: var(--mist);
  padding: 40px;
  min-height: 480px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.showcase-stage::before {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background:
    radial-gradient(rgba(255, 158, 122, 0.40) 0%, transparent 45%) 15% 10% no-repeat,
    radial-gradient(rgba(179, 157, 255, 0.35) 0%, transparent 45%) 95% 40% no-repeat,
    radial-gradient(rgba(143, 211, 255, 0.35) 0%, transparent 45%) 40% 100% no-repeat;
  pointer-events: none;
}
.stage-chip {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 38px;
  padding: 0 14px;
  border-radius: var(--r-pill);
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  box-shadow: var(--shadow-card);
  z-index: 2;
}
.stage-chip-a { top: 20px; right: 24px; animation: bob 6s ease-in-out infinite; }
.demo-head { display: flex; align-items: center; gap: 12px; }
.demo-thumb {
  width: 40px;
  height: 40px;
  border-radius: var(--r-tile);
  background: var(--ink);
  color: var(--canvas);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.demo-tag {
  font-size: 11px;
  font-weight: 600;
  color: var(--accent-dark);
  background: var(--accent-tint);
  border-radius: var(--r-chip);
  padding: 2px 8px;
}
.demo-head-txt b { display: block; font-size: 15px; font-weight: 600; color: var(--ink); margin-top: 4px; }
.demo-ov { font-size: 14px; line-height: 1.65; color: var(--ink-soft); margin-top: 14px; }
.demo-points { margin: 12px 0 0; padding: 0; list-style: none; }
.demo-points li {
  position: relative;
  padding-left: 20px;
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--ink-soft);
  margin-top: 6px;
}
.demo-points li::before {
  content: "✓";
  position: absolute;
  left: 0;
  color: var(--accent);
  font-weight: 700;
  font-size: 12px;
}
.demo-chapters { display: flex; flex-direction: column; gap: 8px; margin-top: 16px; }
.demo-ch {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: var(--ink);
}
.demo-ch i {
  font-family: var(--font-mono);
  font-style: normal;
  font-size: 11.5px;
  color: var(--accent-dark);
  background: var(--accent-tint);
  border-radius: var(--r-chip);
  padding: 2px 7px;
}
.demo-chips { display: flex; gap: 8px; margin-top: 16px; flex-wrap: wrap; }
.demo-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-soft);
  border: 1px solid var(--line);
  background: var(--surface);
  border-radius: var(--r-pill);
  padding: 5px 12px;
}

/* ---------- 大字陈述 ---------- */
.statement { padding-block: 96px; }
.statement-inner { text-align: center; }
.statement-line {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: clamp(34px, 4.6vw, 64px);
  line-height: 1.1;
  letter-spacing: -0.03em;
  color: var(--ink);
  white-space: pre-line;
}
.statement-sub { font-size: 18px; color: var(--ink-soft); margin-top: 24px; }

/* ---------- Bento ---------- */
.features { padding-block: 96px 64px; }
.bento {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  gap: 24px;
}
.bento-card {
  border-radius: var(--r-card);
  border: 1px solid var(--line);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  padding: 32px;
  transition: transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
.bento-card:hover { transform: translateY(-4px); box-shadow: var(--shadow-lift); }
.bento-card h3 { font-size: 22px; font-weight: 600; letter-spacing: -0.015em; color: var(--ink); }
.bento-text { font-size: 15px; line-height: 1.6; color: var(--ink-soft); margin-top: 8px; }
.bento-main { grid-column: 1 / 8; grid-row: 1; }
/* 深色代码卡：刻意恒深（主题翻转只会把 --ink 变浅色，这里锁死） */
.bento-dark {
  grid-column: 8 / 13;
  grid-row: 1 / 3;
  background: #0e1525;
  border-color: rgba(255, 255, 255, 0.08);
}
html.dark .bento-dark {
  background: #0b111e;
  border-color: rgba(255, 255, 255, 0.1);
  box-shadow: var(--shadow-card);
}
.bento-dark h3 { color: #fff; }
.bento-dark .bento-text { color: rgba(255, 255, 255, 0.7); }
.bento-wide { grid-column: 1 / 8; grid-row: 2; }
.tile-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 16px;
  margin-top: 28px;
}
.tile {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 56px;
  border-radius: 16px;
  background: var(--surface);
  border: 1px solid var(--line);
  box-shadow: var(--shadow-card);
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 14px;
  color: var(--ink-soft);
  animation: bob 6s ease-in-out infinite;
  animation-delay: calc(var(--tile-i, 0) * 0.35s);
}
.tile-grid .tile:nth-child(2n) { animation-delay: 0.35s; }
.tile-grid .tile:nth-child(3n) { animation-delay: 0.7s; }
.tile-grid .tile:nth-child(5n) { animation-delay: 1.05s; }
.code-window {
  margin-top: 24px;
  background: #151d30;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  overflow: hidden;
}
.code-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.code-dots { display: inline-flex; gap: 6px; }
.code-dots i {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #3a4458;
}
.code-tab {
  font-family: var(--font-mono);
  font-size: 12px;
  color: rgba(255, 255, 255, 0.6);
}
.code-copy {
  margin-left: auto;
  background: none;
  border: none;
  color: rgba(255, 255, 255, 0.6);
  display: inline-flex;
  padding: 4px;
  border-radius: 6px;
  transition: color 0.15s;
}
.code-copy:hover { color: #fff; }
.code-body {
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.7;
  padding: 20px;
  overflow-x: auto;
  color: #e8eaf0;
}
.tok-cmd { color: #8fd3ff; }
.tok-str { color: #ffd49a; }
.tok-flag { color: #c4b5fd; }
.code-note {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: rgba(255, 255, 255, 0.6);
  margin-top: 14px;
}
.bento-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  align-items: start;
}
.chip-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.safe-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 14px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: 14px;
  font-weight: 500;
  color: var(--ink);
}

/* ---------- 对比表 ---------- */
.compare { padding-block: 96px 64px; }
.cmp-card {
  border: 1px solid var(--line);
  border-radius: var(--r-card);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}
.cmp-table { width: 100%; border-collapse: collapse; }
.cmp-table th, .cmp-table td {
  padding: 18px 24px;
  font-size: 15px;
  text-align: left;
  border-top: 1px solid var(--line);
}
.cmp-table thead th {
  border-top: none;
  background: var(--mist);
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--muted);
}
.cmp-table tbody th {
  font-weight: 500;
  color: var(--ink-soft);
  width: 32%;
}
.cmp-table td { color: var(--muted); }
.cmp-us { color: var(--ink); background: rgba(18, 162, 107, 0.05); }
.cmp-table td.on { color: var(--accent-dark); font-weight: 700; }
.cmp-corner { width: 32%; }
.cmp-legend { font-size: 13px; color: var(--muted); margin-top: 16px; }

/* ---------- 场景 ---------- */
.scene { padding-block: 96px 64px; }
.scene-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 24px;
}
.scene-card {
  border-radius: var(--r-panel);
  border: 1px solid var(--line);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  padding: 28px 24px;
  transition: transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
.scene-card:hover { transform: translateY(-4px); box-shadow: var(--shadow-lift); }
.scene-num {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  color: var(--accent);
}
.scene-card h4 { font-size: 20px; font-weight: 600; color: var(--ink); margin-top: 12px; }
.scene-card p { font-size: 14px; line-height: 1.65; color: var(--ink-soft); margin-top: 8px; }

/* ---------- 定价 ---------- */
.pricing { padding-block: 96px 64px; }
.plan-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 24px;
  align-items: stretch;
}
.plan-card {
  position: relative;
  display: flex;
  flex-direction: column;
  border-radius: var(--r-card);
  border: 1px solid var(--line);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  padding: 32px;
  transition: transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
.plan-card:hover { transform: translateY(-4px); box-shadow: var(--shadow-lift); }
.plan-card.highlight {
  border: 1.5px solid transparent;
  background:
    linear-gradient(var(--surface), var(--surface)) padding-box,
    linear-gradient(135deg, #ff9e7a, #b39dff, #8fd3ff) border-box;
  box-shadow: var(--shadow-lift);
}
@media (min-width: 1025px) {
  .plan-card.highlight { transform: translateY(-12px); }
  .plan-card.highlight:hover { transform: translateY(-16px); }
}
.plan-badge {
  position: absolute;
  top: 20px;
  right: 20px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  padding: 0 12px;
  border-radius: var(--r-pill);
  background: linear-gradient(135deg, #ff9e7a, #b39dff, #8fd3ff);
  color: #0e1525;
  font-size: 12px;
  font-weight: 600;
}
.plan-card h4 { font-size: 22px; font-weight: 600; color: var(--ink); }
.plan-price {
  margin-top: 28px;
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}
.plan-price em { font-style: normal; font-size: 22px; font-weight: 600; color: var(--ink); }
.plan-price {
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 52px;
  letter-spacing: -0.03em;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  line-height: 1;
}
.plan-price small { font-family: var(--font-sans); font-size: 16px; font-weight: 500; color: var(--muted); letter-spacing: 0; }
.price-approx { font-family: var(--font-mono); font-size: 13px; color: var(--muted); letter-spacing: 0; width: 100%; margin-top: 6px; }
.plan-feats {
  list-style: none;
  margin: 24px 0 28px;
  padding: 24px 0 0;
  border-top: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 14px;
  flex: 1;
}
.plan-feats li {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 15px;
  color: var(--ink-soft);
}
.plan-feats li svg { flex: none; margin-top: 3px; }

/* ---------- FAQ ---------- */
.faq { padding-block: 96px 64px; }
.faq-inner {
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 7fr);
  gap: 48px;
  align-items: start;
}
.faq-head { position: sticky; top: 120px; }
.faq-head .sec-sub { font-size: 16px; }
.faq-item { border-top: 1px solid var(--line); }
.faq-item:last-child { border-bottom: 1px solid var(--line); }
.faq-q {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 24px 0;
  background: none;
  border: none;
  text-align: left;
  font-family: var(--font-display);
  font-size: 19px;
  font-weight: 600;
  color: var(--ink);
}
.faq-plus {
  margin-left: auto;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-soft);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  transition: transform 0.25s var(--ease-swap), background 0.25s, color 0.25s;
}
.faq-item.open .faq-plus {
  transform: rotate(45deg);
  background: var(--ink);
  color: var(--canvas);
  border-color: var(--ink);
}
.faq-a-wrap {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.3s var(--ease-swap);
}
.faq-item.open .faq-a-wrap { grid-template-rows: 1fr; }
.faq-a { overflow: hidden; }
.faq-a p {
  font-size: 16px;
  line-height: 1.65;
  color: var(--ink-soft);
  max-width: 600px;
  padding-bottom: 24px;
  opacity: 0;
  transition: opacity 0.3s var(--ease-swap);
}
.faq-item.open .faq-a p { opacity: 1; }

/* ---------- 终 CTA ---------- */
.cta-band { padding-block: 96px 64px; }
.cta-frame {
  position: relative;
  border-radius: var(--r-cta);
  overflow: hidden;
  min-height: 440px;
  box-shadow: 0 0 0 1px rgba(14, 21, 37, 0.06);
}
.cta-content {
  position: relative;
  z-index: 10;
  min-height: 440px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 64px 24px;
}
.cta-content h2 {
  font-size: clamp(36px, 4.6vw, 64px);
  font-weight: 600;
  line-height: 1.05;
  letter-spacing: -0.03em;
  color: var(--ink);
  max-width: 760px;
}
.cta-sub { font-size: 18px; color: var(--ink-soft); max-width: 520px; margin-top: 20px; }
.cta-btns {
  display: flex;
  gap: 12px;
  margin-top: 32px;
  flex-wrap: wrap;
  justify-content: center;
}
.btn-glass {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 52px;
  padding: 0 26px;
  border-radius: var(--r-pill);
  background: rgba(255, 255, 255, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.8);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
  color: var(--ink);
  font-size: 15.5px;
  font-weight: 600;
  transition: transform 0.25s var(--ease-swap), box-shadow 0.25s var(--ease-swap);
}
html.dark .btn-glass {
  background: var(--glass-soft);
  border-color: var(--glass-border);
  color: var(--ink);
}
.btn-glass:hover { transform: translateY(-1px); box-shadow: var(--shadow-card); }
.cta-note { font-size: 13.5px; font-weight: 500; color: var(--ink-soft); margin-top: 16px; }
.cta-chip-a { top: 32px; right: 40px; animation: bob 6s ease-in-out infinite; }
.cta-chip-b { bottom: 32px; left: 40px; animation: bob 7s ease-in-out 1.2s infinite; }

/* ---------- 页脚 ---------- */
.footer { border-top: 1px solid var(--line); padding: 72px 0 32px; }
.footer-grid {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 2fr) minmax(0, 5fr);
  gap: 32px;
}
.footer-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: var(--font-display);
  font-weight: 600;
  font-size: 20px;
  color: var(--ink);
}
.footer-desc {
  font-size: 14px;
  line-height: 1.6;
  color: var(--ink-soft);
  max-width: 320px;
  margin-top: 14px;
}
.footer-status {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  height: 30px;
  padding: 0 12px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  font-size: 13px;
  font-weight: 500;
  color: var(--ink);
}
.footer-col h5 {
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--ink);
  margin-bottom: 14px;
}
.footer-col { display: flex; flex-direction: column; gap: 10px; }
.footer-col a { font-size: 14.5px; color: var(--ink-soft); transition: color 0.15s; }
.footer-col a:hover { color: var(--ink); }
.footer-disclaimer {
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--muted);
}
.footer-bottom {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  border-top: 1px solid var(--line);
  margin-top: 56px;
  padding-top: 24px;
  flex-wrap: wrap;
}
.footer-bottom p { font-size: 13px; color: var(--muted); }

/* ---------- 弹窗 ---------- */
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: rgba(14, 21, 37, 0.45);
  -webkit-backdrop-filter: blur(6px);
  backdrop-filter: blur(6px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.modal {
  width: 100%;
  max-width: 400px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--r-panel);
  box-shadow: var(--shadow-panel);
  padding: 32px;
  animation: hero-in 0.4s var(--ease-entrance) both;
}
.modal-title { font-size: 22px; font-weight: 600; color: var(--ink); }
.auth-form { display: flex; flex-direction: column; gap: 16px; margin-top: 24px; }
.auth-field span { display: block; font-size: 13px; font-weight: 500; color: var(--ink-soft); margin-bottom: 6px; }
.auth-field input {
  width: 100%;
  height: 46px;
  padding: 0 14px;
  border-radius: var(--r-tile);
  border: 1px solid var(--line);
  background: var(--canvas);
  color: var(--ink);
  font-size: 15px;
  outline: none;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.auth-field input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--ring); }
.modal .link-btn { margin-top: 16px; }
.modal-amount {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 34px;
  font-weight: 600;
  color: var(--ink);
  margin-top: 12px;
}
.fake-qr { text-align: center; margin: 20px 0; }
.fake-qr canvas { border-radius: var(--r-tile); }
.qr-tip { font-size: 13px; color: var(--muted); margin-top: 10px; line-height: 1.6; }
.pay-success { text-align: center; padding: 16px 0; }
.pay-success h3 { margin-top: 12px; }
.pay-success p { font-size: 14px; color: var(--ink-soft); line-height: 1.7; margin-top: 12px; }
.success-icon {
  width: 56px;
  height: 56px;
  margin: 0 auto;
  border-radius: 50%;
  background: var(--accent-tint);
  color: var(--accent-dark);
  font-size: 26px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.modal .btn { margin-top: 16px; }

/* ---------- 响应式 ---------- */
@media (max-width: 1024px) {
  .nav-links { display: none; }
  .menu-btn { display: inline-flex; }
  .nav-sheet {
    display: block;
    background: rgba(251, 250, 248, 0.96);
    -webkit-backdrop-filter: blur(14px);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--line);
    padding: 8px 24px 24px;
  }
  html.dark .nav-sheet { background: rgba(15, 19, 26, 0.96); }
  .sheet-links { display: flex; flex-direction: column; }
  .sheet-links a {
    font-family: var(--font-display);
    font-size: 24px;
    font-weight: 600;
    color: var(--ink);
    padding: 10px 0;
  }
  .sheet-row {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
    margin-top: 12px;
  }
  .sheet-cta { margin-top: 12px; width: 100%; }

  .hero { min-height: 0; padding-top: 120px; padding-bottom: 96px; }
  .hero-copy { grid-column: 1 / 13; }
  .hero-stage {
    grid-column: 1 / 13;
    width: 100%;
    max-width: 420px;
    margin: 48px auto 0;
    height: 440px;
  }
  .panel-a { left: 0; top: 60px; width: 400px; }
  .panel-b { right: 0; top: 0; width: 230px; }
  .panel-c { left: 8px; top: 330px; width: 280px; }
  /* 堆栈整体缩放（模板移动端方案），避免面板被视口裁剪 */
  .panel-stack {
    transform: scale(0.8) !important;
    transform-origin: top center;
  }

  .showcase-stage { min-height: 0; }
  /* Tab 走查移动端：横向药丸 chips（模板方案） */
  .scw-grid { grid-template-columns: 1fr; }
  .scw-tabs {
    flex-direction: row;
    overflow-x: auto;
    scroll-snap-type: x mandatory;
    gap: 8px;
    padding-bottom: 4px;
  }
  .scw-tab { min-width: max-content; padding: 10px 18px; border-radius: var(--r-pill); scroll-snap-align: center; }
  .scw-tab-head { gap: 8px; }
  .scw-tab-title { font-size: 14px; }
  .scw-tab-more, .scw-progress { display: none; }
  .scw-tab.active { background: var(--ink); border-color: var(--ink); }
  .scw-tab.active .scw-tab-title { color: var(--canvas); }
  .scw-tab.active .scw-tab-num { color: var(--btn-disabled-text); }
  .scw-stage { height: 420px; }
  .scw-panel { transform: none; width: 94%; }
  .panel-swap-enter-from { transform: translateX(24px); }
  .panel-swap-leave-to { transform: translateX(-24px); }
  .bento-main, .bento-dark, .bento-wide { grid-column: 1 / 13; grid-row: auto; }
  .metrics-grid { grid-template-columns: repeat(2, 1fr); row-gap: 40px; }
  .metric:nth-child(odd) { padding-left: 0; }
  .scene-grid { grid-template-columns: repeat(2, 1fr); }
  .plan-grid { grid-template-columns: 1fr; max-width: 480px; margin: 0 auto; }
  .faq-inner { grid-template-columns: 1fr; gap: 24px; }
  .faq-head { position: static; }
  .footer-grid { grid-template-columns: 1fr; }
}

@media (max-width: 768px) {
  .hero-arc { height: 72px; }
  .hero-title { max-width: none; }
  .input-card { flex-direction: column; border-radius: var(--r-panel); padding: 12px; }
  .url-input { width: 100%; }
  .input-card .btn { width: 100%; }
  .metrics-grid { grid-template-columns: 1fr 1fr; padding-block: 32px; }
  .metric { padding: 0 16px; }
  .metric:nth-child(2n+1) { padding-left: 0; }
  .scene-grid { grid-template-columns: 1fr; }
  .steps-grid { grid-template-columns: 1fr; }
  .bento-cols { grid-template-columns: 1fr; }
  .tile-grid { grid-template-columns: repeat(3, 1fr); }
  .rev-slide blockquote { font-size: 22px; }
  .rev-chip { margin-left: 0; }
  .rev-controls { margin-top: 32px; }
  .result-card { grid-template-columns: 1fr; }
  .stage-chip { display: none; }
  .cta-chip-a, .cta-chip-b { display: none; }
}

@media (max-width: 640px) {
  .nav-select { max-width: 90px; }
  .marquee-track { gap: 48px; }
  .marquee-item { font-size: 16px; }
  .cta-btns .btn, .cta-btns .btn-glass { width: 100%; }
}

@media (max-width: 700px) {
  /* 顶栏放不下：语言/主题/登录收进抽屉（抽屉里都有），只留 logo + CTA + 菜单 */
  .nav-select { display: none; }
  .nav-actions .link-btn { display: none; }
  .user-chip { display: none; }
  .nav-inner { gap: 12px; }
  .nav-actions { gap: 10px; }
}

/* ---------- 动效降级（补充组件层） ---------- */
@media (prefers-reduced-motion: reduce) {
  .anim, .anim-soft, .panel-bob, .stage-chip, .tile, .cta-chip-a, .cta-chip-b { animation: none !important; }
  .panel-stack { transition: none !important; }
  .panel-swap-enter-active, .panel-swap-leave-active,
  .rev-next-enter-active, .rev-next-leave-active,
  .rev-prev-enter-active, .rev-prev-leave-active { transition: opacity 0.2s !important; }
  .panel-swap-enter-from, .panel-swap-leave-to,
  .rev-next-enter-from, .rev-next-leave-to,
  .rev-prev-enter-from, .rev-prev-leave-to { transform: none !important; }
}
</style>

