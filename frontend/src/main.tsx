import { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { importBook, json, request, type Answer, type Book, type Health } from './api'
import type { Anchor } from './anchors'
import { loadPdf, pdfError } from './pdf'
import { Reader, type Jump } from './Reader'
import { readPdfSelection, readTxtSelection, type VisiblePage } from './selection'
import { usePreferences } from './prefs'
import './styles.css'

type OpenBook = Book & { pdf?: PDFDocumentProxy; txt?: string }
const questionDefault = '请用通俗的话解释这段原文。'
const samples = [
  { key: 'zh', file: 'lake-report-zh.pdf', title: '湖畔水温观测', type: '中文单栏 · PDF' },
  { key: 'en', file: 'trail-report-en.pdf', title: 'Trail Sensor Pilot', type: '英文双栏 · PDF' },
  { key: 'txt', file: 'reading-note.txt', title: '露台阅读札记', type: '纯文本 · TXT' },
]

function App() {
  const [book, setBook] = useState<OpenBook>()
  const [health, setHealth] = useState<Health>()
  const [selection, setSelection] = useState<Anchor[]>([])
  const [question, setQuestion] = useState(questionDefault)
  const [answer, setAnswer] = useState<Answer>()
  const [first, setFirst] = useState(1)
  const [jump, setJump] = useState<Jump | null>(null)
  const [history, setHistory] = useState<{ first: number; top: number; left: number }[]>([])
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [asking, setAsking] = useState(false)
  const pages = useRef(new Map<number, VisiblePage>()).current
  const documentArea = useRef<HTMLDivElement>(null)
  const txt = useRef<HTMLPreElement>(null)
  const revision = useRef(0)
  const { zoom, rotation, zoomBy, rotate, reset } = usePreferences()
  const refresh = useCallback(async () => {
    try { setHealth(await json<Health>('/health')) }
    catch { setHealth(undefined) }
  }, [])

  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => () => { if (book?.pdf) void book.pdf.destroy().catch(() => {}) }, [book])
  useEffect(() => {
    function capture(event: Event) {
      if (!book || asking || loading) return
      if (!(event.target instanceof Node) || !documentArea.current?.contains(event.target)) return
      const selected = window.getSelection()
      if (!selected || selected.isCollapsed || !selected.rangeCount) return
      const range = selected.getRangeAt(0)
      if (!documentArea.current?.contains(range.startContainer) || !documentArea.current.contains(range.endContainer)) return
      const anchors = book.pdf
        ? readPdfSelection(book.sha, range, [...pages.values()].sort((a, b) => a.number - b.number))
        : txt.current ? readTxtSelection(book.sha, txt.current, book.txt ?? '', range) : []
      const useful = anchors.filter((anchor) => anchor.quote.trim())
      if (useful.length) {
        const changed = selection.length !== useful.length || useful.some((anchor, index) =>
          anchor.page !== selection[index]?.page || anchor.start !== selection[index]?.start || anchor.end !== selection[index]?.end
        )
        setSelection(useful)
        if (changed) setAnswer(undefined)
        setError('')
      }
    }
    document.addEventListener('pointerup', capture)
    document.addEventListener('keyup', capture)
    return () => {
      document.removeEventListener('pointerup', capture)
      document.removeEventListener('keyup', capture)
    }
  }, [book, pages, asking, loading, selection])

  async function open(getFile: () => Promise<Blob>, name: string) {
    setLoading(true)
    setBook(undefined)
    setAnswer(undefined)
    setSelection([])
    setJump(null)
    setHistory([])
    setFirst(1)
    setStatus('')
    setError('')
    setQuestion(questionDefault)
    reset()
    try {
      const registered = await importBook(await getFile(), name)
      const response = await request('/books/' + registered.sha + '/content')
      if (registered.kind === 'pdf') {
        const task = loadPdf(new Uint8Array(await response.arrayBuffer()))
        try { setBook({ ...registered, pdf: await task.promise }) }
        catch (failure) {
          await task.destroy().catch(() => {})
          throw new Error(pdfError(failure))
        }
      } else {
        const decoded = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await response.arrayBuffer())
        setBook({ ...registered, txt: decoded })
      }
      documentArea.current?.scrollTo(0, 0)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '打开文档失败')
    } finally {
      setLoading(false)
    }
  }

  async function explain() {
    if (!book || !selection.length || asking) return
    if (selection.reduce((sum, item) => sum + item.end - item.start, 0) > 6000) {
      setError('请选择不超过 6000 字的原文')
      return
    }
    setAsking(true)
    setAnswer(undefined)
    setError('')
    try {
      for (const anchor of selection) {
        if (anchor.page !== null) {
          const page = pages.get(anchor.page)
          // Selected pages are indexed at selection time, even if the view has moved since.
          const index = pendingPages.current.get(anchor.page) ?? page?.indexed
          if (!index) throw new Error('请返回原页并重新选文')
          await index()
        }
      }
      setAnswer(await json<Answer>('/chat/explain', 'POST', { sha: book.sha, question, selection }))
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '解释请求失败')
    } finally {
      setAsking(false)
    }
  }

  const pendingPages = useRef(new Map<number, VisiblePage['indexed']>())
  useEffect(() => { pendingPages.current.clear() }, [book])
  useEffect(() => {
    for (const anchor of selection) {
      const page = anchor.page === null ? undefined : pages.get(anchor.page)
      if (page) pendingPages.current.set(page.number, page.indexed)
    }
  }, [selection, pages])

  function navigate(page: number) {
    if (!book?.pdf) return
    setFirst(Math.max(1, Math.min(page, book.pdf.numPages)))
    setStatus('')
    setJump(null)
    documentArea.current?.scrollTo(0, 0)
  }

  function cite(anchor: Anchor) {
    if (!book || anchor.sha !== book.sha || !documentArea.current) return
    const { scrollTop: top, scrollLeft: left } = documentArea.current
    setHistory((items) => [...items, { first, top, left }])
    setStatus('')
    if (anchor.page !== null) {
      window.getSelection()?.removeAllRanges()
      if (anchor.page < first || anchor.page > first + 2) setFirst(anchor.page)
      setJump({ anchor, revision: ++revision.current })
    } else if (txt.current?.firstChild && book.txt !== undefined) {
      const chars = [...book.txt]
      if (chars.slice(anchor.start, anchor.end).join('') !== anchor.quote) {
        setStatus('未能定位原句')
        return
      }
      const start = chars.slice(0, anchor.start).join('').length
      const node = txt.current.firstChild
      const range = document.createRange()
      range.setStart(node, start)
      range.setEnd(node, start + anchor.quote.length)
      window.getSelection()?.removeAllRanges()
      window.getSelection()?.addRange(range)
      const area = documentArea.current
      area.scrollTop += range.getBoundingClientRect().top - area.getBoundingClientRect().top - 60
      setStatus('已定位到原句')
    }
  }

  function back() {
    const position = history.at(-1)
    if (!position) return
    setFirst(position.first)
    setHistory(history.slice(0, -1))
    setJump(null)
    setStatus('')
    window.getSelection()?.removeAllRanges()
    requestAnimationFrame(() => documentArea.current?.scrollTo(position.left, position.top))
  }

  const connection = health?.ollama
  return <main className="app">
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">R</span><div><strong>Readtopia</strong><small>湖畔书屋</small></div></div>
      <div className="connection" title={connection?.detail}>
        <span className={connection?.state === 'ready' ? 'dot ready' : 'dot'} aria-hidden="true" />
        {connection?.state === 'ready' ? '本地模型在线' : '离线阅读'}
        <button type="button" onClick={() => void refresh()}>刷新</button>
      </div>
    </header>
    <div className="workspace">
      <aside className="shelf">
        <h2>阅读台</h2>
        <label className={loading || asking ? 'import disabled' : 'import'}>
          打开 PDF 或 TXT
          <input type="file" accept=".pdf,.txt" disabled={loading || asking} onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) void open(async () => file, file.name)
          }} />
        </label>
        <h3>内置样本</h3>
        {samples.map((sample) => <button key={sample.key} className={'sample ' + (book?.name === sample.file ? 'active' : '')}
          disabled={loading || asking} onClick={() => void open(async () => (await request('/samples/' + sample.key)).blob(), sample.file)}>
          <span className={'book-mark ' + sample.key} aria-hidden="true" /><span><strong>{sample.title}</strong><small>{sample.type}</small></span>
        </button>)}
      </aside>
      <section className="reading" aria-label="阅读区">
        <div className="reader-bar">
          <div className="file-name" title={book?.name}>{book?.name ?? '原文'}</div>
          {book?.pdf && <div className="tools">
            <button onClick={() => navigate(first - 1)} disabled={first === 1} aria-label="上一页">‹</button>
            <input aria-label="页码" type="number" min={1} max={book.pdf.numPages} value={first}
              onChange={(event) => { if (event.target.valueAsNumber >= 1) navigate(event.target.valueAsNumber) }} />
            <span>/ {book.pdf.numPages}</span>
            <button onClick={() => navigate(first + 1)} disabled={first === book.pdf.numPages} aria-label="下一页">›</button>
            <button onClick={() => zoomBy(-0.2)} disabled={zoom <= 0.6} aria-label="缩小">−</button>
            <span>{Math.round(zoom * 100)}%</span>
            <button onClick={() => zoomBy(0.2)} disabled={zoom >= 2} aria-label="放大">+</button>
            <button onClick={rotate} aria-label="旋转 90 度">↻</button>
          </div>}
          {history.length > 0 && <button onClick={back}>返回阅读位置</button>}
        </div>
        {status && <p className="locate-status" role="status">{status}</p>}
        <div className="document" ref={documentArea} tabIndex={0} aria-label="原文滚动区域">
          {book?.pdf && <Reader book={book} pdf={book.pdf} first={first} zoom={zoom} rotation={rotation}
            pages={pages} jump={jump} onLocate={setStatus} />}
          {book?.txt !== undefined && <pre className="txt-page" ref={txt}>{book.txt}</pre>}
          {!book && <div className="welcome">
            <span className="paper-mark" aria-hidden="true">R</span>
            <h1>{loading ? '正在打开文档' : '在湖边读一页'}</h1>
            {!loading && (error ? <p className="error" role="alert">{error}</p> : <p>从左侧打开一本书，或先读一份样本。</p>)}
          </div>}
        </div>
      </section>
      <aside className="companion" aria-label="选文伴读">
        <div className="companion-title"><span className="paw" aria-hidden="true">🐾</span><h2>麻薯伴读</h2></div>
        <p className="hint">{selection.length ? '已选原文' : '在原文中选择一段文字，麻薯会结合选段解释。'}</p>
        {selection.length > 0 && <blockquote>
          {selection.map((anchor) => <p key={anchor.page ?? 'txt'}>{anchor.page !== null && <small>第 {anchor.page} 页 </small>}{anchor.quote}</p>)}
        </blockquote>}
        <form onSubmit={(event) => { event.preventDefault(); void explain() }}>
          <label htmlFor="question">向麻薯提问</label>
          <textarea id="question" value={question} maxLength={1000} onChange={(event) => setQuestion(event.target.value)} />
          <button className="primary" disabled={!selection.length || asking || !question.trim()}>{asking ? '正在核对选段…' : '解释选段'}</button>
        </form>
        {book && error && <p role="alert" className="error">{error}</p>}
        {answer?.state === 'insufficient' && <p role="status" className="answer">当前材料不足。</p>}
        {answer?.state === 'offline' && <div className="answer">
          <p role="status">暂时无法使用本地模型。可查看已核对的原文摘录。</p>
          {Object.entries(answer.citations).map(([id, anchor]) => <p key={id}>
            <button className="citation" onClick={() => cite(anchor)}>原文 {id}{anchor.page !== null ? ' · 第 ' + anchor.page + ' 页' : ''}</button>
          </p>)}
        </div>}
        {answer?.state === 'answered' && <div className="answer">
          <h3>麻薯的解释</h3>
          {answer.claims.map((claim, index) => <div key={index}><p>{claim.explanation}</p>
            {[...new Set(claim.evidence_ids)].map((id) => <button key={id} className="citation" onClick={() => cite(answer.citations[id])}>
              原文 {id}{answer.citations[id].page !== null ? ' · 第 ' + answer.citations[id].page + ' 页' : ''}
            </button>)}
          </div>)}
        </div>}
      </aside>
    </div>
  </main>
}

createRoot(document.getElementById('root')!).render(<App />)
