import * as fs from 'node:fs'
import * as fsp from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { join, dirname, basename, isAbsolute, extname } from 'node:path'
import { homedir } from 'node:os'
import { fileURLToPath } from 'node:url'
import { spawn } from 'node:child_process'

export const name = 'jianpu-studio'
export const inject = ['tools']

const ROUTE_PREFIX = '/jianpu/api'
const ENGINE_DIR = join(dirname(fileURLToPath(import.meta.url)), 'engine')
const MAX_BODY = 2 * 1024 * 1024
const PY_TIMEOUT = 3 * 60 * 1000
const SVG_TIMEOUT = 5 * 60 * 1000

/* ------------------------------------------------------------------ utils */

function serviceOf(ctx, serviceName) {
  try {
    return ctx.get(serviceName)
  } catch {
    return undefined
  }
}

function text(value) {
  return [{ type: 'text', text: value }]
}

function errorMessage(error) {
  if (!error) return '未知错误'
  if (typeof error === 'string') return error
  return error.message || String(error)
}

function sendJson(res, status, value) {
  const body = JSON.stringify(value)
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': String(Buffer.byteLength(body)),
    'cache-control': 'no-store',
  })
  res.end(body)
}

function isLoopbackRequest(req) {
  const host = String((req && req.headers && req.headers.host) || '').toLowerCase()
  const address = String((req && req.socket && req.socket.remoteAddress) || '')
  const hostOk = /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/.test(host)
  const peerOk = address === '' || address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1'
  return hostOk && peerOk
}

function trustRejection(ctx, req) {
  const connection = serviceOf(ctx, 'connection')
  if (connection && typeof connection.requestRejection === 'function') {
    try {
      const code = connection.requestRejection(req)
      return code === undefined ? 0 : (typeof code === 'number' ? code : 403)
    } catch {
      return 403
    }
  }
  return isLoopbackRequest(req) ? 0 : 403
}

function findPython(config) {
  const candidates = []
  if (config && typeof config.pythonPath === 'string' && config.pythonPath.trim()) candidates.push(config.pythonPath.trim())
  if (process.env.DSH_PYTHON) candidates.push(process.env.DSH_PYTHON)
  candidates.push(join(homedir(), '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe'))
  candidates.push('python')
  for (const candidate of candidates) {
    if (candidate === 'python') return candidate
    try {
      if (fs.existsSync(candidate)) return candidate
    } catch {
      /* ignore */
    }
  }
  return 'python'
}

function safeName(value, fallback = 'score') {
  return String(value || fallback).replace(/[\\/:*?"<>|]+/g, '_').replace(/\s+/g, ' ').trim().slice(0, 70) || fallback
}

function parseParts(value) {
  if (!value) return null
  const list = String(value).split(',').map((item) => item.trim()).filter(Boolean)
  return list.length ? list : null
}

/* ------------------------------------------------------------------ core */

function createStudio(ctx, config = {}) {
  const dataDir = config.dataDir
    ? (isAbsolute(config.dataDir) ? config.dataDir : join(process.cwd(), config.dataDir))
    : join(homedir(), '.dsh', 'dsh-jianpu-studio')
  const scoreDataDir = config.scoreDataDir
    ? (isAbsolute(config.scoreDataDir) ? config.scoreDataDir : join(process.cwd(), config.scoreDataDir))
    : join(homedir(), '.dsh', 'dsh-score-studio')
  const worksDir = join(scoreDataDir, 'works')
  const cacheDir = join(dataDir, 'cache')
  const exportDir = join(dataDir, 'exports')
  const pythonPath = findPython(config)
  fs.mkdirSync(cacheDir, { recursive: true })
  fs.mkdirSync(exportDir, { recursive: true })

  const summaries = new Map()
  const svgCache = new Map()
  const htmlCache = new Map()

  function worksRoot() {
    return worksDir
  }

  function scorePathOf(id) {
    if (!/^[a-z0-9]+$/i.test(String(id || ''))) throw new Error('非法作品编号')
    return join(worksDir, String(id), 'score.json')
  }

  async function statKey(file) {
    try {
      const stat = await fsp.stat(file)
      return String(stat.mtimeMs) + ':' + String(stat.size)
    } catch {
      return 'missing'
    }
  }

  /** Engine edits must invalidate the in-memory SVG/HTML caches too. */
  function engineStamp() {
    for (const name of ['jianpu_engine.py', 'cli.py']) {
      try {
        const stat = fs.statSync(join(ENGINE_DIR, name))
        return String(stat.mtimeMs) + ':' + String(stat.size)
      } catch {
        /* try the next file */
      }
    }
    return 'engine'
  }

  function runPython(args, timeout = PY_TIMEOUT) {
    return new Promise((resolve, reject) => {
      const child = spawn(pythonPath, [join(ENGINE_DIR, 'cli.py'), ...args], {
        cwd: ENGINE_DIR,
        env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
        windowsHide: true,
      })
      let stdout = ''
      let stderr = ''
      const timer = setTimeout(() => {
        try { child.kill() } catch { /* ignore */ }
        reject(new Error('简谱引擎超时（超过 ' + Math.round(timeout / 1000) + ' 秒）'))
      }, timeout)
      child.stdout.on('data', (chunk) => { stdout += chunk.toString('utf8') })
      child.stderr.on('data', (chunk) => { stderr += chunk.toString('utf8') })
      child.on('error', (error) => {
        clearTimeout(timer)
        reject(new Error('无法启动 Python 引擎：' + errorMessage(error)))
      })
      child.on('close', (code) => {
        clearTimeout(timer)
        const line = stdout.trim().split(/\r?\n/).filter(Boolean).pop() || ''
        try {
          const parsed = JSON.parse(line.replace(/^\uFEFF/, ''))
          if (code !== 0 || parsed.ok === false || parsed.error) {
            reject(new Error(parsed.error || stderr.slice(-900) || ('引擎退出码 ' + code)))
          } else {
            resolve(parsed)
          }
        } catch {
          reject(new Error(stderr.slice(-1200) || stdout.slice(-900) || ('引擎退出码 ' + code)))
        }
      })
    })
  }

  async function listWorks() {
    let entries = []
    try {
      entries = await fsp.readdir(worksRoot(), { withFileTypes: true })
    } catch {
      return []
    }
    const works = []
    for (const entry of entries) {
      if (!entry.isDirectory()) continue
      const file = join(worksRoot(), entry.name, 'score.json')
      let score
      try {
        score = JSON.parse(await fsp.readFile(file, 'utf8'))
      } catch {
        continue
      }
      const stat = await fsp.stat(file).catch(() => null)
      works.push({
        id: entry.name,
        title: safeName(score.title, entry.name),
        composer: score.composer || '',
        arranger: score.arranger || '',
        pageCount: score.pageCount || 0,
        key: score.meta?.keyName || '',
        keyFifths: score.meta?.keyFifths,
        timeSignature: score.meta?.timeSignature || null,
        tempoBpm: score.meta?.tempoBpm ?? null,
        confidence: Number(score.meta?.confidence || 0),
        stats: score.stats || {},
        ensemble: score.ensemble || null,
        parts: (score.parts || []).map((part) => ({ id: part.id, name: part.name, role: part.role, confidence: part.confidence })),
        issues: (score.issues || []).length,
        warnings: (score.warnings || []).length,
        scoreBytes: stat ? stat.size : 0,
        updatedAt: stat ? stat.mtime.toISOString() : null,
      })
    }
    works.sort((a, b) => String(a.title).localeCompare(String(b.title), 'zh'))
    return works
  }

  async function summaryOf(id, parts, beats) {
    const file = scorePathOf(id)
    const key = id + '|' + (parts ? parts.join(',') : 'all') + '|' + String(beats)
    const stamp = await statKey(file) + '|' + engineStamp() + '|' + key
    const cached = summaries.get(key)
    if (cached && cached.stamp === stamp) return cached.value
    const args = ['summary', '--score', file, '--beats', String(beats)]
    if (parts) args.push('--parts', parts.join(','))
    const result = await runPython(args)
    summaries.set(key, { stamp, value: result.summary })
    return result.summary
  }

  async function svgOf(id, options = {}) {
    const parts = options.parts || null
    const font = Number(options.font || 22)
    const beats = Number(options.beats || 16)
    const page = Number(options.page ?? 0)
    const all = Boolean(options.all)
    const file = scorePathOf(id)
    const stamp = await statKey(file) + '|' + engineStamp() + '|' + (parts ? parts.join(',') : 'all') + '|' + font + '|' + beats
    const key = stamp + '|' + (all ? 'all' : 'p' + page)
    const cached = svgCache.get(key)
    if (cached) return cached
    const out = join(cacheDir, createHash('sha1').update(key).digest('hex').slice(0, 20) + (all ? '-all' : '-p' + page) + '.svg')
    const args = ['svg', '--score', file, '--out', out, '--font', String(font), '--beats', String(beats)]
    if (parts) args.push('--parts', parts.join(','))
    if (all) args.push('--all')
    else args.push('--page', String(page))
    const result = await runPython(args, SVG_TIMEOUT)
    const svg = await fsp.readFile(out, 'utf8')
    const value = { svg, path: out, bytes: result.bytes, pages: result.pages, stats: result.stats }
    svgCache.set(key, value)
    return value
  }

  async function htmlOf(id, options = {}) {
    const parts = options.parts || null
    const font = Number(options.font || 22)
    const beats = Number(options.beats || 16)
    const file = scorePathOf(id)
    const stamp = await statKey(file) + '|' + engineStamp() + '|' + (parts ? parts.join(',') : 'all') + '|' + font + '|' + beats
    const cached = htmlCache.get(stamp)
    if (cached) return cached
    const out = join(cacheDir, createHash('sha1').update(stamp).digest('hex').slice(0, 20) + '.html')
    const args = ['html', '--score', file, '--out', out, '--font', String(font), '--beats', String(beats)]
    if (parts) args.push('--parts', parts.join(','))
    const result = await runPython(args, SVG_TIMEOUT)
    const html = await fsp.readFile(out, 'utf8')
    const value = { html, path: out, bytes: result.bytes, pages: result.pages, stats: result.stats }
    htmlCache.set(stamp, value)
    return value
  }

  function fileNameFor(summary, format, parts) {
    const partLabel = parts && parts.length ? '_' + safeName(parts.join('-'), 'parts') : ''
    const ext = format === 'html' ? '.html' : '.svg'
    return safeName(summary.work?.title, 'jianpu') + '_简谱' + partLabel + ext
  }

  async function exportWork(id, format, parts, font, beats) {
    const lineBeats = Number(beats || 16)
    const summary = await summaryOf(id, parts, lineBeats)
    const name = fileNameFor(summary, format, parts)
    const out = join(exportDir, name)
    let result
    if (format === 'html') {
      const built = await htmlOf(id, { parts, font, beats: lineBeats })
      await fsp.copyFile(built.path, out)
      result = { bytes: built.bytes, pages: built.pages }
    } else {
      const built = await svgOf(id, { parts, font, all: true, beats: lineBeats })
      await fsp.copyFile(built.path, out)
      result = { bytes: built.bytes, pages: built.pages }
    }
    return {
      path: out,
      name,
      bytes: result.bytes,
      pages: result.pages,
      format: format || 'svg',
      downloadUrl: `${ROUTE_PREFIX}/works/${id}/download?format=${format || 'svg'}${parts ? `&parts=${encodeURIComponent(parts.join(','))}` : ''}&font=${font || 22}&beats=${lineBeats}`,
    }
  }

  const api = {
    dataDir,
    scoreDataDir,
    pythonPath,
    listWorks,
    summaryOf,
    svgOf,
    htmlOf,
    exportWork,
    async status() {
      return {
        ok: true,
        dataDir,
        scoreDataDir,
        pythonPath,
        pythonExists: pythonPath === 'python' ? null : fs.existsSync(pythonPath),
        engineDir: ENGINE_DIR,
        workCount: (await listWorks()).length,
      }
    },
  }

  /* ------------------------------------------------------------ HTTP layer */

  async function handleHttp(req, res) {
    try {
      const url = new URL(req.url || '/', 'http://localhost')
      const path = url.pathname.startsWith(ROUTE_PREFIX)
        ? url.pathname.slice(ROUTE_PREFIX.length) || '/'
        : url.pathname
      const method = (req.method || 'GET').toUpperCase()
      const query = url.searchParams
      const parts = parseParts(query.get('parts'))
      const font = Number(query.get('font') || 22)
      const beats = Number(query.get('beats') || 16)

      if (method === 'GET' && path === '/status') {
        sendJson(res, 200, await api.status())
        return
      }
      if (method === 'GET' && path === '/works') {
        sendJson(res, 200, { works: await listWorks() })
        return
      }
      const pieces = path.split('/').filter(Boolean)
      if (pieces[0] === 'works' && pieces.length >= 2) {
        const id = decodeURIComponent(pieces[1])
        if (pieces.length === 2 && method === 'GET') {
          sendJson(res, 200, { work: (await listWorks()).find((item) => item.id === id) || null })
          return
        }
        if (pieces[2] === 'summary' && method === 'GET') {
          sendJson(res, 200, { summary: await summaryOf(id, parts, beats) })
          return
        }
        if (pieces[2] === 'svg' && method === 'GET') {
          const page = Number(query.get('page') || 0)
          const all = query.get('all') === '1'
          const built = await svgOf(id, { parts, font, beats, page, all })
          res.writeHead(200, {
            'content-type': 'image/svg+xml; charset=utf-8',
            'content-length': String(Buffer.byteLength(built.svg)),
            'cache-control': 'no-store',
            'x-jianpu-page': String(page),
            'x-jianpu-pages': String(built.pages?.pageCount || 1),
            'x-jianpu-systems': String(built.pages?.systems || 0),
            'x-jianpu-bytes': String(built.bytes),
          })
          res.end(built.svg)
          return
        }
        if (pieces[2] === 'print' && method === 'GET') {
          const built = await htmlOf(id, { parts, font, beats })
          res.writeHead(200, {
            'content-type': 'text/html; charset=utf-8',
            'content-length': String(Buffer.byteLength(built.html)),
            'cache-control': 'no-store',
          })
          res.end(built.html)
          return
        }
        if (pieces[2] === 'export' && method === 'GET') {
          const format = query.get('format') === 'html' ? 'html' : 'svg'
          const result = await exportWork(id, format, parts, font, beats)
          sendJson(res, 200, { file: result })
          return
        }
        if (pieces[2] === 'download' && method === 'GET') {
          const format = query.get('format') === 'html' ? 'html' : 'svg'
          const result = await exportWork(id, format, parts, font, beats)
          const bytes = await fsp.readFile(result.path)
          res.writeHead(200, {
            'content-type': format === 'html' ? 'text/html; charset=utf-8' : 'image/svg+xml; charset=utf-8',
            'content-length': String(bytes.length),
            'content-disposition': `attachment; filename="${encodeURIComponent(result.name)}"`,
            'cache-control': 'no-store',
          })
          res.end(bytes)
          return
        }
      }
      sendJson(res, 404, { error: `未知接口 ${method} ${path}` })
    } catch (error) {
      try {
        sendJson(res, 500, { error: errorMessage(error) })
      } catch {
        try { res.destroy() } catch { /* ignore */ }
      }
    }
  }

  return { api, handleHttp, dataDir, scoreDataDir }
}

/* ------------------------------------------------------------------ tools */

function statusTool(studio) {
  return {
    name: 'jianpu_studio_status',
    description: '查看简谱工作室状态：数据目录、Score Studio 数据目录、Python 引擎路径与可发现的乐谱数量。',
    parameters: { type: 'object', additionalProperties: false, properties: {} },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text(JSON.stringify(value, null, 1)),
    },
    async execute() {
      return await studio.api.status()
    },
  }
}

function worksTool(studio) {
  return {
    name: 'jianpu_studio_works',
    description: '列出 Score Studio 里已识别完成、可转简谱的乐谱作品（读取 score-studio-data/works/*/score.json）：标题、声部、小节数、拍号、调号、置信度与告警数量。',
    parameters: { type: 'object', additionalProperties: false, properties: {} },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text(value.works.map((work) =>
        work.title + ' · ' + (work.timeSignature || []).join('/') + ' · ' + (work.stats?.measures || 0) +
        ' 小节 · 置信度 ' + Math.round((work.confidence || 0) * 100) + '%').join('\n')),
    },
    async execute() {
      const works = await studio.api.listWorks()
      return { works, count: works.length }
    },
  }
}

function convertTool(studio) {
  return {
    name: 'jianpu_studio_convert',
    description: '把某个 Score Studio 作品（score.json）换算成简谱模型并返回统计：小节数、每小节拍数、音符数、歌词数、量化数量、超拍小节、告警，以及第 16/17 小节等处的歌词逐字内容。只读，不写文件。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号（jianpu_studio_works 返回的 id）' },
        parts: { type: 'array', items: { type: 'string' }, description: '只换算这些声部（id 或名称）；省略 = 全部' },
        beatsPerRow: { type: 'number', description: '每行目标拍数，默认 16（2/4 得 8 小节/行，4/4 得 4，12/8 得 2）' },
      },
      required: ['workId'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text([
        '简谱换算：' + value.work.title,
        '调号 ' + value.key.label + ' · 拍号 ' + value.time.label + ' · ♩=' + (value.tempo ?? '未标注'),
        '声部行 ' + value.lines.length + ' · 小节 ' + value.stats.measures + ' · 音符 ' + value.stats.notes +
          ' · 歌词 ' + value.stats.lyrics,
        '量化 ' + value.stats.quantized + ' · 超拍小节 ' + value.stats.overflowMeasures +
          ' · 空小节 ' + value.stats.emptyMeasures,
        '告警 ' + value.warnings.length + ' 条',
      ].join('\n')),
    },
    async execute(args) {
      return await studio.api.summaryOf(args.workId, args.parts || null, Number(args.beatsPerRow || 16))
    },
  }
}

function exportTool(studio) {
  return {
    name: 'jianpu_studio_export',
    description: '把简谱导出成 SVG 或打印用 HTML 文件（写入 jianpu-data/exports/），返回文件路径、字节数、页数和下载地址。',
    parameters: {
      type: 'object',
      additionalProperties: false,
      properties: {
        workId: { type: 'string', description: '作品编号' },
        format: { type: 'string', enum: ['svg', 'html'], description: 'svg = 整份长图；html = 分页打印/PDF 用页面' },
        parts: { type: 'array', items: { type: 'string' }, description: '只导出这些声部；省略 = 全部' },
        fontSize: { type: 'number', description: '字号（默认 22）' },
      },
      required: ['workId'],
    },
    output: {
      schema: { type: 'object', additionalProperties: true },
      render: (_args, value) => text('已导出 ' + value.format + '：' + value.path + '（' + value.bytes + ' 字节，' + (value.pages?.pageCount || 1) + ' 页）'),
    },
    async execute(args) {
      return await studio.api.exportWork(args.workId, args.format || 'svg', args.parts || null, Number(args.fontSize || 22))
    },
  }
}

/* ------------------------------------------------------------------- apply */

export function apply(ctx, config = {}) {
  const studio = createStudio(ctx, config)
  ctx.provide('jianpuStudio', studio.api)

  for (const tool of [statusTool(studio), worksTool(studio), convertTool(studio), exportTool(studio)]) {
    ctx.effect(() => ctx.tools.register(tool), `jianpu-studio: tool ${tool.name}`)
  }

  let routeRegistered = false
  const claimRoute = (webServer) => {
    if (routeRegistered || !webServer) return
    routeRegistered = true
    const handler = (req, res) => {
      const rejection = trustRejection(ctx, req)
      if (rejection) {
        sendJson(res, rejection, { error: rejection === 401 ? 'unauthorized' : 'forbidden' })
        return
      }
      void studio.handleHttp(req, res)
    }
    ctx.effect(() => webServer.register({ kind: 'prefix', path: ROUTE_PREFIX, handler }), 'jianpu-studio: http route')
  }
  claimRoute(ctx.get('webServer'))
  if (!routeRegistered) {
    ctx.on('internal/service', (serviceName, value) => {
      if (serviceName === 'webServer' && value) claimRoute(value)
    })
  }

  try {
    ctx.logger.info('jianpu-studio ready: scores at %s, data at %s', studio.scoreDataDir, studio.dataDir)
  } catch {
    /* logger unavailable */
  }
}
