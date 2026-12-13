/**
 * Jianpu Studio — browser half.
 *
 * Numbered-notation (jianpu) viewer built on top of the recognised scores of
 * Universal Score Studio. The conversion and SVG layout happen in the Host's
 * Python engine (engine/jianpu_engine.py) and are served from /jianpu/api; this
 * panel is the picker, part filter, pager, zoom control and exporter.
 *
 * 2026-12 前端重做：左侧作品栏 + 谱面工作区，关闭按钮移到左上角（Windows 的
 * 窗口按钮盖住右上角，旧版的 × 点不到），并补上 Esc / 再次点侧边栏退出。
 */
window.__ModuleLoader__.load({
  id: 'dsh-jianpu-studio',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useState, useEffect, useRef, useCallback } = React

    const API = '/jianpu/api'

    const tone = {
      label: 'var(--dsw-alias-label-primary)',
      label2: 'var(--dsw-alias-label-secondary)',
      border: 'var(--dsw-alias-border-l1)',
      border2: 'var(--dsw-alias-border-l2)',
      bg1: 'var(--dsw-alias-bg-layer-1)',
      bg2: 'var(--dsw-alias-bg-layer-2)',
      base: 'var(--dsw-alias-bg-base)',
      brand: 'var(--dsw-alias-brand-primary)',
      error: 'var(--dsw-alias-state-error-primary)',
      warn: 'var(--dsw-alias-state-warn-primary)',
    }

    const S = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 8: 32 }

    const css = `
      .jps-root, .jps-root * { box-sizing: border-box; }
      .jps-root { color: ${tone.label}; font-size: 13px; line-height: 1.5;
                  font-family: -apple-system, "Segoe UI", "Microsoft YaHei", system-ui, sans-serif; }
      /* 用 absolute 而不是 fixed：DSH 的 overlay 层在带 42px 标题栏内边距的 frame 里，
         绝对定位才能落在标题栏下面，不会盖住窗口按钮 / 拖拽条。 */
      .jps-panel { position: absolute; inset: 0; z-index: 41; display: flex; flex-direction: column;
                   background: ${tone.base};
                   --jps-line: var(--dsw-alias-border-l3, rgba(0,0,0,.12));
                   --jps-fill: color-mix(in srgb, var(--dsw-alias-label-primary) 5%, transparent); }

      /* header ---------------------------------------------------------- */
      .jps-head { display: flex; align-items: center; gap: 14px; min-height: 58px; padding: 8px 18px;
                  border-bottom: 1px solid var(--jps-line); flex: none; flex-wrap: wrap; }
      .jps-close { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 11px 0 9px;
                   border-radius: 8px; border: 1px solid ${tone.border2}; background: ${tone.bg2};
                   color: ${tone.label}; font: inherit; font-size: 12.5px; cursor: pointer; }
      .jps-close:hover { border-color: ${tone.brand}; color: ${tone.brand}; }
      .jps-head .divider { width: 1px; height: 22px; background: ${tone.border}; }
      .jps-brand { display: flex; flex-direction: column; min-width: 0; }
      .jps-brand b { font-size: 14px; font-weight: 650; letter-spacing: .2px;
                     overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .jps-brand span { font-size: 11.5px; color: ${tone.label2};
                       overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

      /* body ------------------------------------------------------------ */
      .jps-body { flex: 1; display: flex; min-height: 0; }
      .jps-rail { width: 288px; flex: none; display: flex; flex-direction: column; min-height: 0;
                  border-right: 1px solid var(--jps-line); background: ${tone.base}; }
      .jps-rail-head { display: flex; align-items: center; justify-content: space-between;
                       padding: 14px 14px 8px; flex: none; }
      .jps-rail-head b { font-size: 12px; font-weight: 600; color: ${tone.label2};
                         letter-spacing: .6px; text-transform: uppercase; }
      .jps-rail-body { flex: 1; overflow: auto; padding: 0 10px 14px; }
      .jps-item { display: block; width: 100%; text-align: left; border: 1px solid transparent;
                  background: transparent; border-radius: 10px; padding: 10px 11px; margin-bottom: 4px;
                  color: ${tone.label}; font: inherit; cursor: pointer; }
      .jps-item:hover { background: var(--jps-fill); }
      .jps-item.on { background: color-mix(in srgb, ${tone.brand} 10%, transparent);
                     border-color: color-mix(in srgb, ${tone.brand} 34%, transparent); }
      .jps-item .t { display: flex; align-items: center; gap: 7px; font-weight: 600; font-size: 13.5px; }
      .jps-item .t span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .jps-item .m { margin-top: 3px; font-size: 11.5px; color: ${tone.label2};
                     display: flex; gap: 8px; flex-wrap: wrap; }

      .jps-main { flex: 1; display: flex; flex-direction: column; min-width: 0; background: var(--jps-fill); }
      .jps-doc-head { display: flex; align-items: center; gap: 12px; padding: 12px 18px;
                      border-bottom: 1px solid var(--jps-line); background: ${tone.base}; flex: none; }
      .jps-doc-head .t { min-width: 0; }
      .jps-doc-head .t b { display: block; font-size: 15px; font-weight: 650;
                           overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .jps-doc-head .t span { font-size: 11.5px; color: ${tone.label2}; }
      .jps-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                     padding: 9px 18px; border-bottom: 1px solid var(--jps-line);
                     background: ${tone.base}; flex: none; }
      .jps-spacer { flex: 1; }

      .jps-btn { display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 10px;
                 border-radius: 7px; border: 1px solid ${tone.border2}; background: ${tone.bg2};
                 color: ${tone.label}; font: inherit; font-size: 12px; cursor: pointer; white-space: nowrap; }
      .jps-btn:hover { border-color: ${tone.brand}; color: ${tone.brand}; }
      .jps-btn.ghost { background: transparent; }
      .jps-btn.primary { background: ${tone.brand}; border-color: ${tone.brand};
                         color: var(--dsw-alias-label-primary-foreground, #fff); }
      .jps-btn.primary:hover { color: var(--dsw-alias-label-primary-foreground, #fff);
                               filter: brightness(1.06); }
      .jps-btn:disabled { opacity: .45; cursor: default; }
      .jps-btn:disabled:hover { border-color: ${tone.border2}; color: ${tone.label}; }
      .jps-btn.icon { width: 28px; padding: 0; justify-content: center; }

      .jps-seg { display: inline-flex; border: 1px solid ${tone.border2}; border-radius: 8px;
                 overflow: hidden; height: 28px; background: ${tone.bg2}; }
      .jps-seg button { border: none; background: transparent; color: ${tone.label2};
                        font: inherit; font-size: 12px; padding: 0 10px; cursor: pointer; }
      .jps-seg button.on { background: color-mix(in srgb, ${tone.brand} 14%, transparent); color: ${tone.brand}; }
      .jps-seg button + button { border-left: 1px solid ${tone.border2}; }

      .jps-chip { height: 26px; padding: 0 10px; border-radius: 13px; border: 1px solid ${tone.border2};
                  background: transparent; color: ${tone.label2}; font: inherit; font-size: 11.5px; cursor: pointer; }
      .jps-chip.on { border-color: ${tone.brand}; color: ${tone.brand};
                     background: color-mix(in srgb, ${tone.brand} 12%, transparent); }

      .jps-note { display: flex; gap: 8px; align-items: flex-start; padding: 8px 18px; font-size: 11.5px;
                  color: var(--dsw-alias-state-warn-primary);
                  background: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 11%, transparent);
                  border-bottom: 1px solid color-mix(in srgb, var(--dsw-alias-state-warn-primary) 26%, transparent);
                  flex: none; }
      .jps-note ul { margin: 0; padding-left: 16px; }
      .jps-note li + li { margin-top: 2px; }

      .jps-stage { flex: 1; overflow: auto; padding: 22px 24px 40px; display: flex; justify-content: center;
                   align-items: flex-start; }
      .jps-paper { width: 100%; max-width: 900px; background: #fff; border-radius: 3px;
                   box-shadow: 0 1px 2px rgba(16,20,30,.10), 0 12px 32px rgba(16,20,30,.12); overflow: hidden; }
      .jps-paper svg { width: 100%; height: auto; display: block; }
      .jps-paper.loading { min-height: 420px; }

      .jps-foot { display: flex; align-items: center; gap: 14px; height: 42px; padding: 0 18px;
                  border-top: 1px solid var(--jps-line); background: ${tone.base}; font-size: 11.5px;
                  color: ${tone.label2}; flex: none; }
      .jps-mono { font-variant-numeric: tabular-nums; }

      .jps-empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
                   gap: 10px; color: ${tone.label2}; text-align: center; padding: 40px; }
      .jps-empty .big { font-size: 15px; color: ${tone.label}; font-weight: 600; }
      .jps-empty .sub { max-width: 430px; line-height: 1.7; }
      .jps-skel { padding: 28px; display: flex; flex-direction: column; gap: 12px; }
      .jps-skel i { display: block; height: 12px; border-radius: 6px;
                    background: linear-gradient(90deg, ${tone.bg2}, ${tone.border}, ${tone.bg2});
                    background-size: 200% 100%; animation: jpsShimmer 1.2s infinite linear; }
      @keyframes jpsShimmer { from { background-position: 200% 0 } to { background-position: -200% 0 } }
      .jps-scroll::-webkit-scrollbar, .jps-stage::-webkit-scrollbar, .jps-rail-body::-webkit-scrollbar { width: 9px; height: 9px; }
      .jps-scroll::-webkit-scrollbar-thumb, .jps-stage::-webkit-scrollbar-thumb,
      .jps-rail-body::-webkit-scrollbar-thumb { background: ${tone.border2}; border-radius: 5px; }
      .jps-kbd { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-size: 10.5px;
                 border: 1px solid ${tone.border2}; border-bottom-width: 2px; border-radius: 4px;
                 padding: 0 4px; color: ${tone.label2}; }
      @media (max-width: 820px) {
        .jps-rail { width: 196px; }
        .jps-head { gap: 10px; padding: 0 12px; }
        .jps-brand span, .jps-foot span:last-child { display: none; }
        .jps-stage { padding: 14px 12px 28px; }
      }
    `

    /* ------------------------------------------------------------- store */

    const studioStore = (typeof window !== 'undefined' && window.__jpsStore) ? window.__jpsStore : {
      open: false,
      listeners: new Set(),
      set(open) {
        studioStore.open = open
        for (const listener of studioStore.listeners) listener(open)
      },
      toggle() { studioStore.set(!studioStore.open) },
      subscribe(listener) {
        studioStore.listeners.add(listener)
        return () => studioStore.listeners.delete(listener)
      },
    }
    if (typeof window !== 'undefined') window.__jpsStore = studioStore
    if (!studioStore.toggle) studioStore.toggle = () => studioStore.set(!studioStore.open)

    /* --------------------------------------------------------------- api */

    async function api(path, options) {
      const response = await fetch(API + path, options)
      const text = await response.text()
      let data = null
      try { data = text ? JSON.parse(text) : null } catch { data = null }
      if (!response.ok) throw new Error((data && data.error) || text || ('HTTP ' + response.status))
      return data
    }

    function query(params) {
      const search = new URLSearchParams()
      for (const [key, value] of Object.entries(params)) {
        if (value === undefined || value === null || value === '' || value === false) continue
        search.set(key, String(value))
      }
      const text = search.toString()
      return text ? '?' + text : ''
    }

    function downloadUrl(workId, format, parts, font, beats) {
      return API + '/works/' + encodeURIComponent(workId) + '/download' +
        query({ format, beats, parts: parts && parts.length ? parts.join(',') : '', font })
    }

    function printUrl(workId, parts, font, beats) {
      return API + '/works/' + encodeURIComponent(workId) + '/print' +
        query({ beats, parts: parts && parts.length ? parts.join(',') : '', font })
    }

    const ROLE_CN = {
      soprano: '女高音', alto: '女低音', tenor: '男高音', bass: '男低音',
      piano: '钢琴', voice: '人声', choir: '合唱',
    }

    function confidenceTone(value) {
      if (value >= 0.85) return 'var(--dsw-alias-state-success-primary)'
      if (value >= 0.7) return 'var(--dsw-alias-state-warn-primary)'
      return 'var(--dsw-alias-state-error-primary)'
    }

    function partLabel(part) {
      const cn = ROLE_CN[String(part.role || '').toLowerCase()]
      return cn && cn !== part.name ? part.name + ' · ' + cn : part.name
    }

    /* ------------------------------------------------------------ icons */

    function Icon({ name, size = 15 }) {
      const common = {
        width: size, height: size, viewBox: '0 0 24 24', fill: 'none',
        stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round',
      }
      const paths = {
        close: [h('path', { key: 'a', d: 'M6 6l12 12M18 6L6 18' })],
        left: [h('path', { key: 'a', d: 'M15 5l-7 7 7 7' })],
        right: [h('path', { key: 'a', d: 'M9 5l7 7-7 7' })],
        down: [h('path', { key: 'a', d: 'M12 5v12M6 12l6 6 6-6' })],
        print: [h('path', { key: 'a', d: 'M7 9V4h10v5M7 18H5a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2' }), h('rect', { key: 'b', x: 7, y: 14, width: 10, height: 6, rx: 1 })],
        zoomIn: [h('path', { key: 'a', d: 'M11 8v6M8 11h6M20 20l-4.5-4.5' }), h('circle', { key: 'b', cx: 10.5, cy: 10.5, r: 6.5 })],
        zoomOut: [h('path', { key: 'a', d: 'M8 11h6M20 20l-4.5-4.5' }), h('circle', { key: 'b', cx: 10.5, cy: 10.5, r: 6.5 })],
        sheet: [h('path', { key: 'a', d: 'M6 3h9l4 4v14H6zM15 3v4h4' }), h('path', { key: 'b', d: 'M9 12h7M9 16h7' })],
        refresh: [h('path', { key: 'a', d: 'M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6' })],
        warn: [h('path', { key: 'a', d: 'M12 4l9 16H3z' }), h('path', { key: 'b', d: 'M12 10v4M12 17h.01' })],
      }
      return h('svg', common, paths[name] || paths.sheet)
    }

    function Badge({ children, color }) {
      return h('span', {
        style: {
          display: 'inline-flex', alignItems: 'center', height: 18, padding: '0 7px', borderRadius: 9,
          fontSize: 10.5, lineHeight: 1, whiteSpace: 'nowrap',
          background: 'color-mix(in srgb, ' + color + ' 14%, transparent)',
          color, border: '1px solid color-mix(in srgb, ' + color + ' 32%, transparent)',
        },
      }, children)
    }

    /* ---------------------------------------------------------- work list */

    function WorkRail({ works, loading, currentId, onOpen, onRefresh }) {
      return h('aside', { className: 'jps-rail' },
        h('div', { className: 'jps-rail-head' },
          h('b', null, '作品'),
          h('button', { className: 'jps-btn ghost icon', onClick: onRefresh, disabled: loading, title: '重新读取乐谱列表' },
            h(Icon, { name: 'refresh', size: 13 }))),
        h('div', { className: 'jps-rail-body jps-scroll' },
          !works.length && !loading && h('div', { style: { padding: '8px 6px', color: tone.label2, fontSize: 12, lineHeight: 1.7 } },
            '还没有已识别的乐谱。先到侧边栏「乐谱工作室」上传一张五线谱，识别完成后回到这里。'),
          works.map((work) => {
            const stats = work.stats || {}
            const conf = Number(work.confidence || 0)
            return h('button', {
              key: work.id,
              className: 'jps-item' + (work.id === currentId ? ' on' : ''),
              onClick: () => onOpen(work),
              title: work.title,
            },
              h('div', { className: 't' },
                h('span', { style: { flex: 1, minWidth: 0 } }, work.title),
                conf > 0 && h(Badge, { color: confidenceTone(conf) }, Math.round(conf * 100) + '%')),
              h('div', { className: 'm' },
                [work.key, (work.timeSignature || []).join('/'),
                 (stats.measures || 0) + ' 小节',
                 work.tempoBpm ? '♩=' + work.tempoBpm : null].filter(Boolean).join(' · ')))
          })))
    }

    /* -------------------------------------------------------- score panel */

    function ScorePanel({ work, onClose }) {
      const [summary, setSummary] = useState(null)
      const [svg, setSvg] = useState('')
      const [pages, setPages] = useState(1)
      const [page, setPage] = useState(0)
      const [font, setFont] = useState(22)
      const [beats, setBeats] = useState(16)
      const [selected, setSelected] = useState(null)
      const [loading, setLoading] = useState(true)
      const [error, setError] = useState(null)
      const [showNotes, setShowNotes] = useState(false)
      const abortRef = useRef(null)
      const seqRef = useRef(0)

      const allPartIds = (work.parts || []).map((part) => part.id)
      const parts = selected === null ? allPartIds : allPartIds.filter((id) => selected.has(id))

      const loadSummary = useCallback(async (partList, beatCount) => {
        const data = await api('/works/' + encodeURIComponent(work.id) + '/summary' + query({
          parts: partList.length ? partList.join(',') : '',
          beats: beatCount,
        }))
        return data.summary
      }, [work.id])

      const loadSvg = useCallback(async (partList, beatCount, pageIndex, fontPx) => {
        if (abortRef.current) abortRef.current.abort()
        const controller = new AbortController()
        abortRef.current = controller
        try {
          const response = await fetch(API + '/works/' + encodeURIComponent(work.id) + '/svg' + query({
            parts: partList.length ? partList.join(',') : '',
            font: fontPx,
            beats: beatCount,
            page: pageIndex,
          }), { signal: controller.signal })
          if (!response.ok) {
            const body = await response.text()
            let message = body
            try { message = JSON.parse(body).error || body } catch { /* keep text */ }
            throw new Error(message || ('HTTP ' + response.status))
          }
          return {
            text: await response.text(),
            pageCount: Number(response.headers.get('x-jianpu-pages') || 1),
          }
        } finally {
          if (abortRef.current === controller) abortRef.current = null
        }
      }, [work.id])

      useEffect(() => {
        let alive = true
        const seq = ++seqRef.current
        setLoading(true)
        setSvg('')
        ;(async () => {
          try {
            const nextSummary = await loadSummary(allPartIds, beats)
            if (!alive || seq !== seqRef.current) return
            setSummary(nextSummary)
            const built = await loadSvg(allPartIds, beats, 0, font)
            if (!alive || seq !== seqRef.current) return
            setSvg(built.text)
            setPages(built.pageCount)
            setPage(0)
            setError(null)
          } catch (err) {
            if (!alive || seq !== seqRef.current || (err && err.name === 'AbortError')) return
            setError(err.message || String(err))
          } finally {
            if (alive && seq === seqRef.current) setLoading(false)
          }
        })()
        return () => { alive = false; if (abortRef.current) abortRef.current.abort() }
        // eslint-disable-next-line react-hooks/exhaustive-deps
      }, [work.id])

      async function refresh(partList, beatCount, fontPx, pageIndex) {
        const seq = ++seqRef.current
        setLoading(true)
        setError(null)
        try {
          const nextSummary = await loadSummary(partList, beatCount)
          if (seq !== seqRef.current) return
          setSummary(nextSummary)
          const built = await loadSvg(partList, beatCount, pageIndex, fontPx)
          if (seq !== seqRef.current) return
          setSvg(built.text)
          setPages(built.pageCount)
          setPage(pageIndex)
        } catch (err) {
          if (seq !== seqRef.current || (err && err.name === 'AbortError')) return
          setError(err.message || String(err))
        } finally {
          if (seq === seqRef.current) setLoading(false)
        }
      }

      function gotoPage(nextPage) {
        if (nextPage < 0 || nextPage >= pages || nextPage === page) return
        const seq = ++seqRef.current
        setPage(nextPage)
        loadSvg(parts, beats, nextPage, font)
          .then((built) => {
            if (seq !== seqRef.current) return
            setSvg(built.text)
            setPages(built.pageCount)
          })
          .catch((err) => {
            if (seq !== seqRef.current || (err && err.name === 'AbortError')) return
            setError(err.message || String(err))
          })
      }

      function togglePart(id) {
        const next = selected === null ? new Set(allPartIds) : new Set(selected)
        if (next.has(id)) next.delete(id)
        else next.add(id)
        if (!next.size) {
          setSelected(null)
          refresh(allPartIds, beats, font, 0)
          return
        }
        setSelected(next)
        refresh(allPartIds.filter((item) => next.has(item)), beats, font, 0)
      }

      function selectAll() {
        setSelected(null)
        refresh(allPartIds, beats, font, 0)
      }

      function changeFont(delta) {
        const next = Math.max(14, Math.min(36, font + delta))
        if (next === font) return
        setFont(next)
        refresh(parts, beats, next, 0)
      }

      function changeBeats(value) {
        const next = Number(value)
        setBeats(next)
        refresh(parts, next, font, 0)
      }

      // keyboard: ←/→ pages, +/− zoom, Esc closes the whole panel
      useEffect(() => {
        const onKey = (event) => {
          const tag = String((event.target && event.target.tagName) || '').toLowerCase()
          if (tag === 'input' || tag === 'select' || tag === 'textarea') return
          if (event.key === 'ArrowLeft') { event.preventDefault(); gotoPage(page - 1) }
          else if (event.key === 'ArrowRight') { event.preventDefault(); gotoPage(page + 1) }
          else if (event.key === '=' || event.key === '+') { event.preventDefault(); changeFont(2) }
          else if (event.key === '-') { event.preventDefault(); changeFont(-2) }
        }
        window.addEventListener('keydown', onKey)
        return () => window.removeEventListener('keydown', onKey)
        // eslint-disable-next-line react-hooks/exhaustive-deps
      }, [page, pages, font, beats, selected])

      const stats = summary?.stats || {}
      const warnings = summary?.warnings || []
      const confidence = summary?.source?.confidence || work.confidence || 0
      const lineLabels = (summary?.lines || []).map((line) => line.label).join(' / ')

      return h('section', { className: 'jps-main' },
        h('div', { className: 'jps-doc-head' },
          h('div', { className: 't', style: { flex: 1 } },
            h('b', null, work.title),
            h('span', null, [
              summary?.key?.label || work.key,
              summary?.time?.label || (work.timeSignature || []).join('/'),
              summary?.tempo ? '♩=' + summary.tempo : null,
              stats.measures ? stats.measures + ' 小节' : null,
              stats.notes ? stats.notes + ' 音符' : null,
            ].filter(Boolean).join('  ·  '))),
          h('a', { className: 'jps-btn', href: downloadUrl(work.id, 'svg', parts, font, beats), title: '下载整份 SVG' },
            h(Icon, { name: 'down', size: 13 }), '导出 SVG'),
          h('a', { className: 'jps-btn', href: printUrl(work.id, parts, font, beats), target: '_blank', rel: 'noreferrer', title: '打印或另存为 PDF' },
            h(Icon, { name: 'print', size: 13 }), '打印 / PDF')),

        h('div', { className: 'jps-toolbar' },
          h('span', { style: { fontSize: 11.5, color: tone.label2 } }, '声部'),
          (work.parts || []).map((part) => h('button', {
            key: part.id,
            className: 'jps-chip' + (parts.includes(part.id) ? ' on' : ''),
            onClick: () => togglePart(part.id),
            title: partLabel(part) + (part.confidence ? ' · 置信度 ' + Math.round(part.confidence * 100) + '%' : ''),
          }, partLabel(part))),
          h('button', { className: 'jps-btn ghost', onClick: selectAll, style: { height: 26, fontSize: 11.5 } }, '全选'),
          h('span', { className: 'jps-spacer' }),
          h('span', { style: { fontSize: 11.5, color: tone.label2 } }, '每行'),
          h('div', { className: 'jps-seg' },
            [8, 12, 16, 24].map((value) => h('button', {
              key: value,
              className: beats === value ? 'on' : '',
              onClick: () => changeBeats(value),
            }, value + ' 拍'))),
          h('span', { className: 'jps-spacer' }),
          h('button', { className: 'jps-btn icon', onClick: () => changeFont(-2), title: '缩小字号' }, h(Icon, { name: 'zoomOut', size: 13 })),
          h('span', { className: 'jps-mono', style: { minWidth: 22, textAlign: 'center', fontSize: 11.5, color: tone.label2 } }, font),
          h('button', { className: 'jps-btn icon', onClick: () => changeFont(2), title: '放大字号' }, h(Icon, { name: 'zoomIn', size: 13 }))),

        warnings.length > 0 && h('div', { className: 'jps-note' },
          h('span', { style: { marginTop: 1 } }, h(Icon, { name: 'warn', size: 13 })),
          h('div', { style: { flex: 1 } },
            h('div', { style: { cursor: 'pointer' }, onClick: () => setShowNotes(!showNotes) },
              '识别置信度 ' + Math.round(confidence * 100) + '%，' + warnings.length + ' 条待核对提示',
              h('span', { style: { marginLeft: 6, color: tone.brand } }, showNotes ? '收起' : '展开')),
            showNotes && h('ul', { style: { marginTop: 6 } }, warnings.map((warning, index) => h('li', { key: index }, warning))))),

        h('div', { className: 'jps-stage jps-scroll' },
          error
            ? h('div', { className: 'jps-empty' },
              h('div', { className: 'big' }, '这条简谱没能生成'),
              h('div', { className: 'sub' }, error),
              h('button', { className: 'jps-btn', onClick: () => refresh(parts, beats, font, page) }, '重试'))
            : svg
              ? h('div', { className: 'jps-paper' + (loading ? ' loading' : ''), dangerouslySetInnerHTML: { __html: svg } })
              : h('div', { className: 'jps-paper loading' },
                h('div', { className: 'jps-skel' },
                  Array.from({ length: 7 }).map((_, index) => h('i', {
                    key: index, style: { width: (index % 3 === 0 ? 62 : 92) + '%' },
                  }))))),

        h('div', { className: 'jps-foot' },
          h('span', null, stats.measures
            ? stats.measures + ' 小节 · ' + stats.lines + ' 行 · ' + stats.notes + ' 音符 · ' +
              stats.lyrics + ' 处歌词' + (stats.quantized ? ' · 量化 ' + stats.quantized : '')
            : '准备中'),
          h('span', { style: { flex: 1 } }),
          h('span', { className: 'jps-mono' }, '第 ' + (page + 1) + ' / ' + pages + ' 页'),
          h('button', { className: 'jps-btn icon', onClick: () => gotoPage(page - 1), disabled: page <= 0, title: '上一页（←）' },
            h(Icon, { name: 'left', size: 13 })),
          h('button', { className: 'jps-btn icon', onClick: () => gotoPage(page + 1), disabled: page >= pages - 1, title: '下一页（→）' },
            h(Icon, { name: 'right', size: 13 })),
          lineLabels && h('span', { style: { maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }, title: lineLabels },
            '显示：' + lineLabels))
      )
    }

    /* ------------------------------------------------------------- panel */

    function Studio() {
      const [works, setWorks] = useState([])
      const [loading, setLoading] = useState(true)
      const [error, setError] = useState(null)
      const [current, setCurrent] = useState(null)

      const refresh = useCallback(async () => {
        setLoading(true)
        setError(null)
        try {
          const list = await api('/works')
          setWorks(list.works || [])
        } catch (err) {
          setError(err.message || String(err))
        } finally {
          setLoading(false)
        }
      }, [])

      useEffect(() => { refresh() }, [refresh])

      const close = () => studioStore.set(false)

      return h('div', { className: 'jps-root jps-panel', role: 'dialog', 'aria-label': '简谱工作室' },
        h('style', null, css),
        h('header', { className: 'jps-head' },
          h('button', { className: 'jps-close', onClick: close, title: '关闭（Esc）' },
            h(Icon, { name: 'close', size: 14 }), '关闭'),
          h('span', { className: 'divider' }),
          h('div', { className: 'jps-brand' },
            h('b', null, '简谱工作室'),
            h('span', null, current ? current.title : '五线谱识别结果 → 简谱')),
          h('span', { style: { flex: 1 } }),
          h('span', { style: { fontSize: 11.5, color: tone.label2 } },
            h('span', { className: 'jps-kbd' }, 'Esc'), ' 关闭 · ', h('span', { className: 'jps-kbd' }, '←'), h('span', { className: 'jps-kbd' }, '→'), ' 翻页')),
        h('div', { className: 'jps-body' },
          h(WorkRail, {
            works,
            loading,
            currentId: current && current.id,
            onOpen: setCurrent,
            onRefresh: refresh,
          }),
          current
            ? h('div', { key: current.id, style: { flex: 1, display: 'flex', minWidth: 0 } },
              h(ScorePanel, { work: current, onClose: close }))
            : h('section', { className: 'jps-main' },
              error
                ? h('div', { className: 'jps-empty' }, h('div', { className: 'big' }, '读取作品失败'), h('div', null, error))
                : h('div', { className: 'jps-empty' },
                  h(Icon, { name: 'sheet', size: 30 }),
                  h('div', { className: 'big' }, works.length ? '选一份简谱开始' : '还没有可显示的作品'),
                  h('div', { style: { maxWidth: 420 } }, works.length
                    ? '从左边挑一份已识别的乐谱，右侧会按声部排出简谱。'
                    : '先去侧边栏「乐谱工作室」上传并识别一张五线谱，完成后回到这里。')))))
    }

    /* ------------------------------------------------------- sidebar entry */

    function mountSidebarEntry() {
      const stale = document.querySelectorAll('[data-jps-entry]')
      for (const node of stale) node.remove()
      const entry = document.createElement('button')
      entry.type = 'button'
      entry.setAttribute('data-jps-entry', '1')
      entry.setAttribute('aria-label', '简谱工作室')
      entry.setAttribute('title', '简谱工作室 · 五线谱转简谱，导出 SVG / 打印')
      entry.innerHTML =
        '<span style="display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-right:8px">' +
        '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">' +
        '<path d="M3 12.5V3.5M3 3.5h7"/><path d="M6.2 6.4c1 0 1.6.8 1.6 2s-.7 2-1.6 2S4.6 9.6 4.6 8.4s.7-2 1.6-2z"/>' +
        '<path d="M11.2 10.4c1 0 1.6.8 1.6 2s-.7 2-1.6 2-1.6-.8-1.6-2 .7-2 1.6-2z"/>' +
        '<path d="M12.8 12.4V6.2"/></svg></span><span>简谱工作室</span>'
      const applyState = (open) => {
        entry.style.cssText = 'display:flex;align-items:center;width:100%;height:32px;padding:0 10px;margin:2px 0;border:none;border-radius:7px;' +
          'font-family:inherit;font-size:13px;cursor:pointer;text-align:left;' +
          (open
            ? 'background:color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, transparent);color:var(--dsw-alias-brand-primary)'
            : 'background:transparent;color:var(--dsw-alias-label-secondary)')
      }
      applyState(studioStore.open)
      entry.onmouseenter = () => {
        if (studioStore.open) return
        entry.style.background = 'var(--dsw-alias-bg-layer-2)'
        entry.style.color = 'var(--dsw-alias-label-primary)'
      }
      entry.onmouseleave = () => applyState(studioStore.open)
      entry.onclick = () => studioStore.toggle()
      const unsubscribe = studioStore.subscribe(applyState)

      let root = null
      const place = () => {
        const column = document.querySelector('[data-pane="sidebar"], [class*="sidebarCol"]')
        if (!column) return false
        root = column.querySelector('[class*="logoRow"]')?.parentElement || column.firstElementChild
        if (!root) return false
        if (entry.parentElement !== root) {
          const anchor = Array.from(root.children).find((child) => child.tagName === 'BUTTON')
          if (anchor) root.insertBefore(entry, anchor.nextElementSibling)
          else root.appendChild(entry)
        }
        return true
      }
      const observer = new MutationObserver(() => {
        if (!entry.isConnected) place()
      })
      place()
      observer.observe(document.body, { childList: true, subtree: true })
      return () => { observer.disconnect(); unsubscribe(); entry.remove() }
    }

    /* ------------------------------------------------------------- register */

    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.effect(() => mountSidebarEntry(), 'jianpu-studio: sidebar entry')
        ctx.effect(() => {
          const onKey = (event) => {
            if (event.key !== 'Escape' || !studioStore.open) return
            const target = event.target
            const tag = String((target && target.tagName) || '').toLowerCase()
            if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
                (target && target.isContentEditable)) return
            event.stopPropagation()
            studioStore.set(false)
          }
          window.addEventListener('keydown', onKey)
          return () => window.removeEventListener('keydown', onKey)
        }, 'jianpu-studio: escape to close')
        ctx.slots.inject('shell.overlay', () => ctx.slots.register(
          { name: 'shell.overlay', id: 'jianpu-studio-overlay', label: 'Jianpu Studio' },
          function Overlay() {
            const [open, setOpen] = useState(studioStore.open)
            useEffect(() => studioStore.subscribe(setOpen), [])
            if (!open) return null
            return h(Studio)
          }))
      },
    }
  },
})
