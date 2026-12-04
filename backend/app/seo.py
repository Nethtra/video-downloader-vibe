"""SEO 模块（新增功能，不改动任何既有 API）：
- inject(): 生产环境下把完整 SEO 信号注入 index.html —— 爬虫读到的是含正文的完整 HTML，
  真实用户加载后 Vue 挂载 #app 自动替换静态正文，交互行为零变化（JS 关闭时静态正文可读，属优雅降级）
- /robots.txt、/sitemap.xml、/llms.txt：真实文件路由（此前不存在，SPA 兜底返回的是 HTML）；
  robots 显式放行 AI 爬虫、llms.txt 提供 LLM 可读摘要（GEO）

站点域名（部署相关）：
- **零配置自适应**：未配置 SITE_URL 时，从当前请求动态推导（访问哪个域名/协议就输出哪个，
  X-Forwarded-Proto/Host 头优先），因此沙箱、本地、自部署任何环境开箱即用，无硬编码默认域名
- **显式配置仍推荐**（SEO 最佳实践：canonical 必须稳定）：backend/.env 加一行
  `SITE_URL=https://你的域名`，或设置同名系统环境变量——显式值优先于动态推导
- 惰性解析显式配置（进程内只读一次）：因 main.py 中 seo 先于 summarizer 导入，
  而 .env 由 summarizer 在导入时加载——import 时读 env 会拿不到 .env 的值
- 注意：动态推导依赖反向代理传递 `Host` 与 `X-Forwarded-Proto` 头（宝塔默认会传）

维护约定（重要）：
- 页面文案（hero/features/FAQ）在 frontend/src/i18n.js 的 zh-CN 段调整时，
  本文件 TITLE / DESCRIPTION / _FAQ / _FEATURES 需同步（两处内容必须一致，避免搜索降权）
"""

import json
import os
import re
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import Response

# ---------- 单点配置 ----------
SITE_NAME = "极易下"
PUBLISH_DATE = "2026-10-09"  # 站点首次上线日（datePublished 用，真实日期勿虚构）
YTDLP_URL = "https://github.com/yt-dlp/yt-dlp"  # 引用来源（GEO：权威引用 +40%）
TITLE = "极易下 - 万能视频下载工具：B站/抖音/YouTube 视频一键保存"
DESCRIPTION = ("粘贴链接即可免费下载 B站、抖音、YouTube、小红书等 1000+ 平台视频，"
               "无需登录，手机电脑都能用，还支持 AI 一键总结视频内容、生成思维导图。")
KEYWORDS = ("视频下载,万能视频下载,视频下载工具,免费视频下载,B站视频下载,抖音视频下载,"
            "YouTube视频下载,小红书下载,无水印视频下载,视频转音频,AI视频总结")

_UNSET = object()          # 三态哨兵：区分「未解析过」和「解析过、结论是未配置」
_explicit_url_cache = _UNSET


def _explicit_site_url() -> "str | None":
    """显式配置（环境变量 SITE_URL > backend/.env 的 SITE_URL），进程内只解析一次。
    未配置返回 None（结果也缓存，避免每个请求重复读文件）。"""
    global _explicit_url_cache
    if _explicit_url_cache is not _UNSET:
        return _explicit_url_cache
    url = os.environ.get("SITE_URL")
    if not url:
        env_file = Path(__file__).resolve().parent.parent / ".env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("SITE_URL="):
                    url = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    _explicit_url_cache = url.rstrip("/") if url else None
    return _explicit_url_cache


def _site_url(request: Request = None) -> "str | None":
    """解析站点域名：显式配置优先；未配置时从当前请求动态推导（零硬编码默认值）。
    动态推导按 X-Forwarded-Proto / Host 头（反向代理标准转发头）还原用户真实访问的
    协议与域名。返回 None 表示完全无法确定，调用方应跳过依赖域名的 SEO 输出。"""
    explicit = _explicit_site_url()
    if explicit:
        return explicit
    if request is not None:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        host = request.headers.get("host") or request.url.netloc
        if host:
            return f"{proto}://{host}".rstrip("/")
    return None

# ---------- 与页面真实内容一致的文案（同步自 frontend/src/i18n.js zh-CN 段） ----------
_HERO_TITLE = "全网视频下载，一键保存"
_HERO_SUB = ("支持 B站 / 抖音 / YouTube / 小红书 等 1000+ 平台，无需登录、不限设备，手机电脑都能用")

_STEPS = [
    ("粘贴链接", "在任意平台复制视频分享链接"),
    ("选择清晰度", "从 360p 到 4K，按需选择"),
    ("保存本地", "秒级解析，高速下载到手机或电脑"),
]

_FEATURES = [
    ("1000+ 平台支持", "基于开源 yt-dlp 引擎，覆盖主流国内外视频平台，持续更新"),
    ("高清原画下载", "最高支持 4K 原画下载，不二压、不带水印，画质如一"),
    ("手机直接用", "无需安装 App，手机浏览器打开网页即可下载保存到相册"),
    ("一键提取音频", "演讲、播客、课程想只留声音？一键提取为 m4a 音频文件"),
    ("AI 视频总结", "基于视频字幕生成概述、要点、章节大纲（时间戳可跳转）与思维导图"),
    ("隐私安全", "不注册、不登录、不收集个人信息，下载记录自动清理"),
]

_FAQ = [
    ("支持哪些平台的视频下载？",
     "基于 yt-dlp 引擎，支持 B站、抖音、YouTube、小红书、微博、快手、X、Instagram 等 1000+ 平台。粘贴链接解析一下就知道能不能下。"),
    ("手机上怎么保存到相册？",
     "用手机浏览器打开本站，下载完成后点击「保存到本地」，再到浏览器的下载管理中选择「保存到相册/文件」即可。"),
    ("下载的视频有水印吗？",
     "我们下载的是平台原始视频流，不带任何额外水印（平台本身水印以原视频为准）。"),
    ("会员和免费用户的区别？",
     "免费用户可下载标准清晰度；会员解锁全部清晰度（最高 4K）、仅音频提取与极速下载通道。"),
    ("AI 视频总结是什么？",
     "粘贴链接解析后，点击结果卡上的「AI 总结」按钮：有字幕的平台会基于字幕生成概述、要点、章节大纲（可点击时间戳跳转）与思维导图；无字幕平台会基于标题简介做简略总结并如实标注。每天有免费次数。"),
    ("下载的视频可以随便传播吗？",
     "不可以。下载内容仅供个人学习与备份，请尊重版权，遵守各平台用户协议及相关法律法规。"),
    ("AI 总结支持哪些平台？效果如何？",
     "B站、YouTube 等提供字幕的平台效果最佳，可生成概述、要点、章节与思维导图；无字幕视频会基于标题与简介生成简略总结，并如实标注总结依据。"),
]

_DISCLAIMER = ("本工具基于开源项目 yt-dlp 构建，仅提供技术演示。所有视频内容版权归原平台及作者所有，"
               "请勿下载受版权保护的内容用于商业用途或传播。下载内容仅供个人学习与研究，"
               "使用本站产生的一切行为由用户自行承担。")


# ---------- JSON-LD 结构化数据 ----------
def _jsonld(u: "str | None") -> str:
    u = u or "https://example.invalid"  # 防御分支：正常调用链必有域名（有请求即有 Host）
    graph = [
        {
            "@type": "WebSite",
            "@id": f"{u}/#website",
            "url": f"{u}/",
            "name": SITE_NAME,
            "alternateName": "万能视频下载器",
            "description": DESCRIPTION,
            "inLanguage": "zh-CN",
        },
        {
            # GEO（Copilot 等）：清晰的实体定义
            "@type": "Organization",
            "@id": f"{u}/#org",
            "name": SITE_NAME,
            "url": f"{u}/",
            "logo": f"{u}/favicon.svg",
            "description": f"{SITE_NAME}——免费在线万能视频下载工具，基于开源引擎 yt-dlp 构建",
        },
        {
            "@type": "WebApplication",
            "@id": f"{u}/#app",
            "url": f"{u}/",
            "name": SITE_NAME,
            "applicationCategory": "MultimediaApplication",
            "operatingSystem": "Web",
            "browserRequirements": "需要支持 JavaScript 的现代浏览器",
            "description": DESCRIPTION,
            "inLanguage": "zh-CN",
            "isAccessibleForFree": True,
            "datePublished": PUBLISH_DATE,
            "featureList": [f"{t}：{d}" for t, d in _FEATURES],
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
            # GEO（引用来源）：标注底层引擎这一权威可验证来源
            "citation": {"@type": "CreativeWork", "name": "yt-dlp", "url": YTDLP_URL},
        },
        {
            # GEO：AI 引擎对"如何下载视频"类问题的直接答案来源
            "@type": "HowTo",
            "@id": f"{u}/#howto",
            "name": "如何使用极易下下载视频",
            "totalTime": "PT1M",
            "tool": [{"@type": "HowToTool", "name": "浏览器（手机或电脑）"}],
            "step": [
                {"@type": "HowToStep", "position": i + 1, "name": t, "text": d}
                for i, (t, d) in enumerate(_STEPS)
            ],
        },
        {
            "@type": "FAQPage",
            "@id": f"{u}/#faq",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": a},
                }
                for q, a in _FAQ
            ],
        },
    ]
    return json.dumps(
        {"@context": "https://schema.org", "@graph": graph},
        ensure_ascii=False, separators=(",", ":"),
    )


# ---------- 注入内容（由 inject() 按构建结果统一缓存，此处不再独立缓存） ----------
def _head_tags(u: "str | None") -> str:
    lines = [f'<meta name="keywords" content="{KEYWORDS}">']
    if u:
        lines += [
            f'<link rel="canonical" href="{u}/">',
            f'<meta property="og:url" content="{u}/">',
            f'<meta property="og:image" content="{u}/og-image.png">',
        ]
    lines += [
        '<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{SITE_NAME}">',
        f'<meta property="og:title" content="{TITLE}">',
        f'<meta property="og:description" content="{DESCRIPTION}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta property="og:locale" content="zh_CN">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{TITLE}">',
        f'<meta name="twitter:description" content="{DESCRIPTION}">',
    ]
    if u:
        lines.append(f'<meta name="twitter:image" content="{u}/og-image.png">')
    lines.append(f"""<style>
      .seo-fallback{{max-width:1080px;margin:0 auto;padding:48px 28px;line-height:1.7;
        background:#fbfaf8;color:#0e1525;
        font-family:Inter,"Instrument Sans","Segoe UI","Noto Sans SC","PingFang SC","Microsoft YaHei",sans-serif}}
      .seo-fallback h1{{font-size:clamp(34px,5vw,64px);line-height:1.06;letter-spacing:-.03em;margin:0 0 18px;font-weight:600}}
      .seo-fallback h2{{font-size:24px;line-height:1.1;letter-spacing:-.02em;margin:40px 0 12px;padding-top:12px;
        border-top:1px solid #e6e2dc;font-weight:600}}
      .seo-fallback h3{{font-size:16px;margin:18px 0 4px;font-weight:600}}
      .seo-fallback p{{max-width:74ch}}
      .seo-fallback p,.seo-fallback li{{font-size:14px;margin:6px 0;color:#3a4458}}
      .seo-fallback ol,.seo-fallback ul{{padding-left:22px}}
      .seo-fallback small{{color:#6b7487;font-size:11px}}
    </style>
    <script type="application/ld+json">{_jsonld(u)}</script>""")
    return "\n    ".join(lines)


def _body_html(u: "str | None") -> str:
    host_disp = f"（{u.split('://', 1)[-1].rstrip('/')}）" if u else ""
    steps = "".join(f"<li><strong>{t}</strong>——{d}</li>" for t, d in _STEPS)
    feats = "".join(f"<h3>{t}</h3><p>{d}</p>" for t, d in _FEATURES)
    faqs = "".join(f"<h3>{q}</h3><p>{a}</p>" for q, a in _FAQ)
    # 开头一段为"可引用定义"（GEO）：AI 引擎回答"视频下载工具推荐"类问题时倾向
    # 摘录信息密度高、一句话可独立成立的定义句；结尾附权威来源引用（GEO 研究：引用 +40%）
    return f"""<div class="seo-fallback">
      <h1>{_HERO_TITLE}</h1>
      <p><strong>{SITE_NAME}</strong>{host_disp}是一款免费在线万能视频下载工具：粘贴视频链接即可下载 B站、抖音、YouTube、小红书等 1000+ 平台的视频，支持最高 4K 原画画质与仅音频提取，并提供 AI 视频总结（概述、要点、章节时间线与思维导图）。无需注册登录，手机与电脑浏览器均可直接使用。技术底层为开源项目 yt-dlp（GitHub 社区持续维护）。</p>
      <p>{_HERO_SUB}</p>
      <h2>使用步骤</h2>
      <ol>{steps}</ol>
      <h2>功能特点</h2>
      {feats}
      <h2>常见问题</h2>
      {faqs}
      <p><small>{_DISCLAIMER}</small></p>
    </div>"""


# ---------- 注入逻辑 ----------
_TITLE_RE = re.compile(r"<title>.*?</title>", re.IGNORECASE | re.DOTALL)
_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="[^"]*"\s*/?>', re.IGNORECASE)
_APP_RE = re.compile(r'(<div id="app">)\s*(</div>)')

_cache = {"key": None, "html": ""}


def inject(raw_html: str, mtime: float, request: Request = None) -> str:
    """把 SEO meta 与静态正文注入 index.html 文本。
    缓存键 = (文件 mtime, 站点域名)：显式配置时域名恒定；动态推导时不同域名各自缓存。"""
    u = _site_url(request)
    key = (mtime, u)
    if _cache["key"] == key and _cache["html"]:
        return _cache["html"]
    html = _TITLE_RE.sub(lambda m: f"<title>{TITLE}</title>", raw_html, count=1)
    new_desc = f'<meta name="description" content="{DESCRIPTION}">'
    if _DESC_RE.search(html):
        html = _DESC_RE.sub(lambda m: new_desc, html, count=1)
    else:
        html = html.replace("</head>", f"    {new_desc}\n</head>", 1)
    html = html.replace("</head>", _head_tags(u) + "</head>", 1)
    body = _body_html(u)
    html = _APP_RE.sub(lambda m: m.group(1) + body + m.group(2), html, count=1)
    _cache.update(key=key, html=html)
    return html


# ---------- robots.txt / sitemap.xml / llms.txt ----------
def _robots_txt(u: "str | None") -> str:
    # 命名组各自独立生效（互不继承 * 的规则）：显式 Allow = GEO 基础信号。
    # 覆盖：OpenAI/Anthropic/Perplexity/Google/Bing(Copilot)/Brave(Claude 搜索源)/字节/苹果/Meta/Amazon/You
    ai_bots = ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User",
               "anthropic-ai", "PerplexityBot", "Googlebot", "Google-Extended",
               "Bingbot", "DuckDuckBot", "Bravebot", "Applebot-Extended",
               "Bytespider", "meta-externalagent", "Amazonbot", "YouBot")
    groups = ["User-agent: *\nAllow: /\nDisallow: /api/\n"]
    groups += [f"User-agent: {b}\nAllow: /\n" for b in ai_bots]
    if u:
        groups.append(f"Sitemap: {u}/sitemap.xml\n")
    return "\n".join(groups)


def _llms_txt(u: "str | None") -> str:
    """llms.txt 约定（llmstxt.org）：面向 LLM 的站点摘要，Markdown 结构。
    AI 搜索/助手（Perplexity、ChatGPT 浏览等）抓取后可直接引用本站信息。
    写法遵循 GEO 研究结论：answer-first + 权威引用 + 具体统计数字（引用提升最大）。"""
    faqs = "\n".join(f"### {q}\n{a}" for q, a in _FAQ)
    feats = "\n".join(f"- **{t}**：{d}" for t, d in _FEATURES)
    entry = f"- [首页（工具入口）]({u}/)：粘贴视频链接 → 解析 → 选择清晰度 → 下载\n" if u else ""
    return f"""# {SITE_NAME}（JiYiXia）

> {SITE_NAME}是一款免费在线万能视频下载工具：粘贴视频链接即可下载 B站、抖音、YouTube、小红书等 1000+ 平台的视频，支持最高 4K 原画画质与仅音频提取，并提供 AI 视频总结（概述、要点、章节时间线与思维导图）。无需注册登录，手机与电脑浏览器均可直接使用。底层引擎为开源项目 yt-dlp（GitHub 社区维护）。

{entry}
## 关键数据

- 支持 1000+ 视频平台（国内外主流平台全覆盖）
- 最高 4K 原画画质，不二次压缩
- 支持仅音频提取（m4a，适合播客/课程）
- AI 视频总结每日免费额度，含章节时间线与思维导图
- 下载文件服务器端保管 30 分钟后自动删除（不留存用户记录）
- 界面支持 6 种语言（简中/英/日/韩/西/法）

## 核心功能

{feats}

## 使用步骤

1. 粘贴链接：在任意平台复制视频分享链接
2. 选择清晰度：从 360p 到 4K，按需选择
3. 保存本地：秒级解析，高速下载到手机或电脑

## 常见问题

{faqs}

## 来源与合规

- 底层下载引擎：开源项目 [yt-dlp]({YTDLP_URL})（GitHub，社区持续维护）
- 使用条款：下载内容仅供个人学习与备份，请尊重版权，遵守各平台用户协议及相关法律法规。
"""


def _sitemap_xml(u: "str | None") -> str:
    # 正常调用链必有域名（路由带 Request）；防御分支用相对占位避免输出错误域名
    loc = f"{u}/" if u else "/"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{loc}</loc>
    <lastmod>{date.today().isoformat()}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
"""


router = APIRouter()


@router.get("/robots.txt", include_in_schema=False)
def robots(request: Request):
    return Response(_robots_txt(_site_url(request)), media_type="text/plain",
                    headers={"Cache-Control": "public, max-age=3600"})


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request):
    return Response(_sitemap_xml(_site_url(request)), media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600"})


@router.get("/llms.txt", include_in_schema=False)
def llms_txt(request: Request):
    return Response(_llms_txt(_site_url(request)), media_type="text/markdown; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=3600"})
