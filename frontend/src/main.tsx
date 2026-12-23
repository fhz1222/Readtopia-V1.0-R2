import { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { chat, importBook, json, request, type Answer, type Book, type Health } from './api'
import type { Anchor } from './anchors'
import { indexRange, loadPdf, pdfError } from './pdf'
import { Reader, type Jump } from './Reader'
import { readPdfSelection, readTxtSelection, visibleTxtEnd, type VisiblePage } from './selection'
import { usePreferences } from './prefs'
import { HomePanel, type View } from './Home'
import { homeAction, type GameAction, type HomeCard, type HomeState } from './home-api'
import { Knowledge, plantCard, type SourceCard } from './Knowledge'
import { Practice, type PracticeSource } from './Practice'
import { useReadingReward } from './useReadingReward'
import './styles.css'

type OpenBook = Book & { pdf?: PDFDocumentProxy; txt?: string }
type CardOrigin = { view: 'blue' | 'knowledge' | 'practice'; id: number }
type CardJump = SourceCard & { view: CardOrigin['view'] }
const questionDefault = '请用通俗的话解释这段原文。'
const navigation: [View, string][] = [['home', '家园'], ['reader', '书房'], ['knowledge', '知识花园'],
  ['practice', '理解练习'], ['garden', '菜园'], ['animals', '图鉴']]
const samples = [
  { key: 'zh', file: 'lake-report-zh.pdf', title: '湖畔水温观测', type: '中文单栏 · PDF' },
  { key: 'en', file: 'trail-report-en.pdf', title: 'Trail Sensor Pilot', type: '英文双栏 · PDF' },
  { key: 'txt', file: 'reading-note.txt', title: '露台阅读札记', type: '纯文本 · TXT' },
]

function App() {
  const [view, setView] = useState<View>('home')
  const [home, setHome] = useState<HomeState>()
  const [cards, setCards] = useState<HomeCard[]>([])
  const [gameIssue, setGameIssue] = useState('')
  const [gameBusy, setGameBusy] = useState(false)
  const [cardOrigin, setCardOrigin] = useState<CardOrigin>()
  const [cardFocus, setCardFocus] = useState<CardOrigin>()
  const [planting, setPlanting] = useState(false)
  const [plantNotice, setPlantNotice] = useState('')
  const [practiceSource, setPracticeSource] = useState<PracticeSource>()
  const [preparingPractice, setPreparingPractice] = useState(false)
  const [readerMark, setReaderMark] = useState('')
  const gamePending = useRef(false)
  const lastGameRequest = useRef<{ action: string; id: string }>(null)
  const pendingCard = useRef<CardJump>(null)
  const keepDiscoveries = useRef(false)
  const locateReward = useRef<GameAction>(null)
  const bookmark = useRef<Book>(null)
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
  const [shelf, setShelf] = useState<Book[]>([])
  const [filter, setFilter] = useState('')
  const [scope, setScope] = useState<'read' | 'book'>('read')
  const [chatStatus, setChatStatus] = useState('')
  const [finished, setFinished] = useState(false)
  const running = useRef<AbortController>(null)
  const progress = useRef(Promise.resolve())
  const restore = useRef<{ top: number; left: number } | null>(null)
  const pages = useRef(new Map<number, VisiblePage>()).current
  const documentArea = useRef<HTMLDivElement>(null)
  const txt = useRef<HTMLPreElement>(null)
  const revision = useRef(0)
  const { zoom, rotation, zoomBy, rotate, reset } = usePreferences()
  const refresh = useCallback(async () => {
    try { setHealth(await json<Health>('/health')) }
    catch { setHealth(undefined) }
  }, [])
  const refreshShelf = useCallback(async () => setShelf(await json<Book[]>('/books')), [])
  const updateHome = useCallback((snapshot: HomeState) => {
    setHome(previous => ({ ...snapshot, notice: snapshot.notice || previous?.notice }))
  }, [])
  const refreshHome = useCallback(async () => {
    try { updateHome(await json<HomeState>('/home')) }
    catch (failure) { setGameIssue(failure instanceof Error ? failure.message : '暂时无法打开家园') }
  }, [updateHome])
  useEffect(() => {
    if (view === 'reader') return
    void refreshHome()
    let current = true
    if ((view === 'blue' && !keepDiscoveries.current) || view === 'home') {
      void json<HomeCard[]>('/discover').then(rows => { if (current) setCards(rows) }).catch(failure => {
        if (current && view === 'blue') setGameIssue(failure instanceof Error ? failure.message : '暂时无法打开来信')
      })
    }
    keepDiscoveries.current = false
    const timer = window.setInterval(() => void refreshHome(), 15_000)
    return () => { current = false; clearInterval(timer) }
  }, [view, refreshHome])
  useReadingReward(view === 'reader' && !loading ? book?.sha : undefined, updateHome)

  const doGame = useCallback(async (action: GameAction) => {
    if (gamePending.current) return false
    gamePending.current = true
    setGameBusy(true)
    setGameIssue('')
    const key = JSON.stringify(action)
    const id = lastGameRequest.current?.action === key ? lastGameRequest.current.id : crypto.randomUUID()
    lastGameRequest.current = { action: key, id }
    try {
      updateHome(await homeAction(action, id))
      lastGameRequest.current = null
      return true
    } catch (failure) {
      setGameIssue(failure instanceof Error ? failure.message : '操作失败，请重试')
      return false
    } finally {
      gamePending.current = false
      setGameBusy(false)
    }
  }, [updateHome])
  const savePosition = useCallback((sha: string, position: { page: number; top: number; left: number }) => {
    const screen = documentArea.current?.clientHeight || 500
    progress.current = progress.current.then(async () => {
      await json('/books/' + sha + '/progress', 'PUT', position)
      setShelf(items => {
        const current = items.find(item => item.sha === sha)
        return current ? [{ ...current, ...position }, ...items.filter(item => item.sha !== sha)] : items
      })
      if (bookmark.current?.sha === sha) {
        if (bookmark.current.kind === 'pdf' && position.page > (bookmark.current.page ?? 1)) {
          bookmark.current = null
          await refreshHome()
        } else if (position.top >= (bookmark.current.top ?? 0) + screen - 20) {
          if (await doGame({ action: 'bookmark_advance', sha })) bookmark.current = null
        }
      }
    }).catch(() => {})
  }, [doGame, refreshHome])

  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => { void refreshShelf().catch(() => setError('书架暂时无法加载')) }, [refreshShelf])
  useEffect(() => () => { if (book?.pdf) void book.pdf.destroy().catch(() => {}) }, [book])
  useEffect(() => {
    const area = documentArea.current
    if (!book || !area || view !== 'reader') return
    const sha = book.sha
    let timer: number | undefined
    const target = restore.current
    const observer = new ResizeObserver(() => {
      if (target && restore.current === target) {
        area.scrollTo(target.left, target.top)
        if (Math.abs(area.scrollTop - target.top) < 2 && Math.abs(area.scrollLeft - target.left) < 2) restore.current = null
      }
    })
    if (target && area.firstElementChild) observer.observe(area.firstElementChild)
    function save() {
      if (!area || restore.current || history.length) return
      savePosition(sha, { page: first, top: area.scrollTop, left: area.scrollLeft })
    }
    function scroll() {
      window.clearTimeout(timer)
      timer = window.setTimeout(save, 180)
    }
    function startScrolling() { restore.current = null }
    function pagehide() {
      if (!area || restore.current || history.length) return
      void request('/books/' + sha + '/progress', {
        method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ page: first, top: area.scrollTop, left: area.scrollLeft }),
      }).catch(() => {})
    }
    scroll()
    area.addEventListener('scroll', scroll)
    area.addEventListener('wheel', startScrolling, { passive: true })
    area.addEventListener('pointerdown', startScrolling)
    window.addEventListener('pagehide', pagehide)
    return () => {
      observer.disconnect()
      window.clearTimeout(timer)
      area.removeEventListener('scroll', scroll)
      area.removeEventListener('wheel', startScrolling)
      area.removeEventListener('pointerdown', startScrolling)
      window.removeEventListener('pagehide', pagehide)
    }
  }, [book, first, history.length, savePosition, view])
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

  async function open(getBook: () => Promise<Book>, card?: CardJump) {
    const area = documentArea.current
    if (view === 'reader' && book && area && !restore.current && !history.length) {
      savePosition(book.sha, { page: first, top: area.scrollTop, left: area.scrollLeft })
    }
    pendingCard.current = card ?? null
    locateReward.current = null
    setReaderMark('')
    setCardOrigin(card && { id: card.id, view: card.view })
    setPlantNotice('')
    setView('reader')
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
    setFinished(false)
    setScope('read')
    restore.current = null
    reset()
    try {
      await progress.current
      const requested = await getBook()
      const refreshed = await json<Book[]>('/books')
      setShelf(refreshed)
      const registered = refreshed.find(item => item.sha === requested.sha) ?? requested
      if (bookmark.current?.sha !== registered.sha) bookmark.current = null
      restore.current = { left: registered.left ?? 0, top: registered.top ?? 0 }
      const response = await request('/books/' + registered.sha + '/content')
      if (registered.kind === 'pdf') {
        const task = loadPdf(new Uint8Array(await response.arrayBuffer()))
        try {
          const pdf = await task.promise
          setFirst(Math.min(pdf.numPages, registered.page ?? 1))
          setBook({ ...registered, pdf })
        }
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
      pendingCard.current = null
      setError(failure instanceof Error ? failure.message : '打开文档失败')
    } finally {
      setLoading(false)
    }
  }

  async function indexSelection(anchors: Anchor[]) {
    for (const anchor of anchors) {
      if (anchor.page === null) continue
      const index = pendingPages.current.get(anchor.page) ?? pages.get(anchor.page)?.indexed
      if (!index) throw new Error('请返回原页并重新选文')
      await index()
    }
  }

  async function beginPractice() {
    if (!book || !selection.length) return
    const anchors = selection
    setPreparingPractice(true)
    setGameIssue('')
    try {
      if (anchors.reduce((sum, anchor) => sum + anchor.end - anchor.start, 0) > 6000) {
        throw new Error('请选择不超过 6000 字的原文')
      }
      await indexSelection(anchors)
      setPracticeSource({ title: book.name, selection: anchors })
      changeView('practice')
    } catch (failure) {
      setGameIssue(failure instanceof Error ? failure.message : '暂时无法载入选段')
    } finally { setPreparingPractice(false) }
  }

  async function plant(anchors: Anchor[], fromSelection: boolean) {
    setPlanting(true)
    setGameIssue('')
    setPlantNotice('')
    try {
      if (anchors.reduce((sum, item) => sum + item.end - item.start, 0) > 6000) {
        throw new Error('请选择不超过 6000 字的原文')
      }
      if (fromSelection) await indexSelection(anchors)
      const result = await plantCard(anchors)
      setPlantNotice(result.created ? '已种进知识花园' +
        (result.sunshine ? ' · 获得 ' + result.sunshine + ' 阳光' : '') : '这段原文已在知识花园')
      await refreshHome()
    } catch (failure) {
      setGameIssue(failure instanceof Error ? failure.message : '收藏失败，请重试')
    } finally { setPlanting(false) }
  }

  async function explain() {
    if (!book || asking || running.current) return
    if (selection.reduce((sum, item) => sum + item.end - item.start, 0) > 6000) {
      setError('请选择不超过 6000 字的原文')
      return
    }
    const controller = new AbortController()
    running.current = controller
    setAsking(true)
    setFinished(false)
    setAnswer(undefined)
    setError('')
    setChatStatus('正在准备原文')
    try {
      await indexSelection(selection)
      const lastPage = !selection.length && book.pdf ? (scope === 'book' ? book.pdf.numPages : first) : undefined
      const lastOffset = !selection.length && scope === 'read' && book.txt !== undefined && txt.current && documentArea.current
        ? visibleTxtEnd(txt.current, book.txt, documentArea.current.getBoundingClientRect().bottom) : undefined
      if (lastPage && book.pdf) await indexRange(book.sha, book.pdf, lastPage, controller.signal, setChatStatus)
      // The selection-less TXT mode uses the full original file.
      await chat({
        sha: book.sha, question: !selection.length && question === questionDefault ? '概述当前阅读范围的主要内容。' : question,
        selection, through_page: lastPage, through_offset: lastOffset,
      }, controller.signal, (event) => {
        if (event.type === 'status') setChatStatus(event.message)
        if (event.type === 'claim') setAnswer(previous => ({
          state: 'answered', claims: [...(previous?.claims ?? []), event.claim],
          citations: { ...previous?.citations, ...event.citations },
        }))
        if (event.type === 'result') {
          if (event.state !== 'answered') setAnswer(event)
          else setAnswer(previous => previous && { ...previous, missing: event.missing })
        }
      })
    } catch (failure) {
      if (controller.signal.aborted) setError('已停止。可以重试。')
      else setError(failure instanceof Error ? failure.message : '解释请求失败')
    } finally {
      running.current = null
      setAsking(false)
      setFinished(true)
    }
  }

  async function remove(item: Book) {
    if (!window.confirm('删除「' + item.name + '」及本地副本、索引、阅读进度、收藏笔记和相关练习题？')) return
    try {
      await progress.current
      await json('/books/' + item.sha, 'DELETE')
      if (book?.sha === item.sha) {
        setBook(undefined)
        setAnswer(undefined)
        setSelection([])
        setHistory([])
        setJump(null)
      }
      setPracticeSource(source => source?.selection[0]?.sha === item.sha ? undefined : source)
      await refreshShelf()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '删除失败')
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
    restore.current = null
    setFirst(Math.max(1, Math.min(page, book.pdf.numPages)))
    setStatus('')
    setJump(null)
    documentArea.current?.scrollTo(0, 0)
  }

  function locate(message: string) {
    setStatus(message)
    const reward = locateReward.current
    locateReward.current = null
    if (message === '已定位到原句' && reward) {
      setReaderMark(reward.action === 'card_open' ? '🪶 小蓝留下了一枚羽毛' : '🐾 麻薯留下了爪印')
      void doGame(reward).then(ok => {
        if (!ok) setReaderMark('')
        else if (reward.action === 'card_open') {
          setCards(rows => rows.map(card => card.id === reward.card ? { ...card, seen: true } : card))
        }
      })
    }
  }

  const onLocate = useCallback(locate, [doGame])

  function cite(anchor: Anchor, reward?: GameAction) {
    if (!book || anchor.sha !== book.sha || !documentArea.current) return
    locateReward.current = reward ?? null
    setReaderMark('')
    const { scrollTop: top, scrollLeft: left } = documentArea.current
    setHistory((items) => [...items, { first, top, left }])
    setStatus('')
    setReaderMark('')
    if (anchor.page !== null) {
      window.getSelection()?.removeAllRanges()
      if (anchor.page < first || anchor.page > first + 2) setFirst(anchor.page)
      setJump({ anchor, revision: ++revision.current })
    } else if (txt.current?.firstChild && book.txt !== undefined) {
      const chars = [...book.txt]
      if (chars.slice(anchor.start, anchor.end).join('') !== anchor.quote) {
        locate('未能定位原句')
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
      locate('已定位到原句')
    }
  }

  useEffect(() => {
    const card = pendingCard.current
    if (view !== 'reader' || !book || card?.anchor.sha !== book.sha) return
    const frame = requestAnimationFrame(() => {
      pendingCard.current = null
      restore.current = null
      cite(card.anchor, card.view === 'blue' ? { action: 'card_open', sha: card.anchor.sha, card: card.id } : undefined)
    })
    return () => cancelAnimationFrame(frame)
  }, [book, view])

  function changeView(next: View) {
    const area = documentArea.current
    if (view === 'reader' && next !== 'reader' && book && area && !history.length && !restore.current) {
      savePosition(book.sha, { page: first, top: area.scrollTop, left: area.scrollLeft })
      restore.current = { top: area.scrollTop, left: area.scrollLeft }
    }
    setGameIssue('')
    setPlantNotice('')
    setCardFocus(undefined)
    setView(next)
  }

  function openCard(card: SourceCard, origin: CardOrigin['view']) {
    void open(async () => {
      const items = await json<Book[]>('/books')
      const item = items.find(entry => entry.sha === card.anchor.sha)
      if (!item) throw new Error('这张卡片的原文已移除')
      return item
    }, { ...card, view: origin })
  }

  function returnToCard(origin: CardOrigin) {
    changeView(origin.view)
    setCardFocus(origin)
    if (origin.view === 'blue') keepDiscoveries.current = true
  }

  const recent = shelf.find(item => item.page != null)
  async function readFromHome(withBookmark: boolean) {
    if (withBookmark && recent) {
      if (!await doGame({ action: 'bookmark_open', sha: recent.sha })) return
      bookmark.current = recent
      await open(async () => recent)
    } else {
      changeView('reader')
      if (!book && recent) await open(async () => recent)
      if (!withBookmark) requestAnimationFrame(() => document.getElementById('question')?.focus())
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
  const bookmarkColor = home?.bookmark_style === 'lake' ? '#426c99' :
    home?.animals.find(animal => animal.id === home.bookmark_style)?.color
  return <main className="app">
    <header className="topbar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">R</span><div><strong>Readtopia</strong><small>湖畔书屋</small></div></div>
      <nav aria-label="主导航" className="main-navigation">
        {navigation.map(([key, name]) => <button key={key} aria-current={view === key ? 'page' : undefined}
          disabled={asking || loading || preparingPractice} onClick={() => changeView(key)}>{name}</button>)}
      </nav>
      <div className="connection" title={connection?.detail}>
        <span className={connection?.state === 'ready' ? 'dot ready' : 'dot'} aria-hidden="true" />
        {connection?.state === 'ready' ? '本地模型在线' : '离线阅读'}
        <button type="button" onClick={() => void refresh()}>刷新</button>
      </div>
    </header>
    {view !== 'reader' && view !== 'knowledge' && view !== 'practice' && <HomePanel view={view} state={home} cards={cards} recent={recent}
      issue={gameIssue} busy={gameBusy || planting} onAction={action => void doGame(action)}
      onRead={withBookmark => void readFromHome(withBookmark)} onNavigate={changeView}
      onCard={card => openCard(card, 'blue')} onPlant={anchors => void plant(anchors, false)}
      cardFocus={cardFocus?.view === 'blue' ? cardFocus.id : undefined} />}
    {view === 'blue' && plantNotice && <p className="lake-view plant-notice" role="status">{plantNotice}</p>}
    {(view === 'knowledge' || (view === 'reader' && cardOrigin?.view === 'knowledge')) &&
    <Knowledge active={view === 'knowledge'} balance={home?.balance} onRead={() => void readFromHome(false)}
      focus={cardFocus?.view === 'knowledge' ? cardFocus.id : undefined}
      onOpen={card => openCard(card, 'knowledge')} onChange={() => void refreshHome()} />}
    {(view === 'practice' || (view === 'reader' && cardOrigin?.view === 'practice')) &&
      <Practice active={view === 'practice'} source={practiceSource}
        focus={cardFocus?.view === 'practice' ? cardFocus.id : undefined}
        onRead={() => void readFromHome(false)} onOpen={(id, anchor) => openCard({ id, anchor }, 'practice')} />}
    <div className="workspace" hidden={view !== 'reader'}>
      <aside className="shelf">
        <h2>阅读台</h2>
        <label className={loading || asking ? 'import disabled' : 'import'}>
          打开 PDF 或 TXT
          <input type="file" accept=".pdf,.txt" disabled={loading || asking} onChange={(event) => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) void open(() => importBook(file, file.name))
          }} />
        </label>
        <h3>个人书架</h3>
        <input className="shelf-search" aria-label="搜索书架" placeholder="搜索书名" value={filter}
          onChange={event => setFilter(event.target.value)} />
        {shelf.filter(item => item.name.toLowerCase().includes(filter.trim().toLowerCase())).map(item =>
          <div className="library-entry" key={item.sha}>
            <button className={'sample ' + (book?.sha === item.sha ? 'active' : '')} disabled={loading || asking}
              onClick={() => void open(async () => item)}><span>{item.name}</span></button>
            <button type="button" className="remove-book" disabled={loading || asking}
              aria-label={'删除 ' + item.name} onClick={() => void remove(item)}>×</button>
          </div>
        )}
        <h3>内置样本</h3>
        {samples.map((sample) => <button key={sample.key} className={'sample ' + (book?.name === sample.file ? 'active' : '')}
          disabled={loading || asking} onClick={() => void open(async () => importBook(
            await (await request('/samples/' + sample.key)).blob(), sample.file
          ))}>
          <span className={'book-mark ' + sample.key} aria-hidden="true" /><span><strong>{sample.title}</strong><small>{sample.type}</small></span>
        </button>)}
      </aside>
      <section className="reading" aria-label="阅读区">
        <div className="reader-bar">
          <div className="file-name" title={book?.name} style={bookmarkColor ? { borderLeft: '3px solid ' + bookmarkColor, paddingLeft: 7 } : undefined}>
            {book?.name ?? '原文'}
          </div>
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
          {cardOrigin && <button disabled={loading || asking} onClick={() => returnToCard(cardOrigin)}>
            {cardOrigin.view === 'blue' ? '返回小蓝的来信' : cardOrigin.view === 'practice' ? '返回理解练习' : '返回知识花园'}
          </button>}
          {book && <button disabled={gameBusy} onClick={() => void doGame({ action: 'finish_book', sha: book.sha })}>标记读完</button>}
        </div>
        {status && <p className="locate-status" role="status"><span>{status}</span>{readerMark && <span> · {readerMark}</span>}</p>}
        <div className="document" ref={documentArea} tabIndex={0} aria-label="原文滚动区域">
          {book?.pdf && <Reader book={book} pdf={book.pdf} first={first} zoom={zoom} rotation={rotation}
            pages={pages} jump={jump} onLocate={onLocate} />}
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
        {home && book && <p className="reader-reward">☀ {home.balance} 阳光 · {home.reading_sunshine >= 30
          ? '今天阅读阳光已领满'
          : '下一次阅读奖励 ' + Math.floor(home.carry / 60) + ' 分 ' + home.carry % 60 + ' 秒 / 5 分钟'}</p>}
        {gameIssue && view === 'reader' && <p className="error" role="alert">{gameIssue}</p>}
        {home?.notice && view === 'reader' && <p className="reader-reward" role="status">{home.notice}</p>}
        {book && home?.ribbon?.sha === book.sha && <p className="reader-reward">鹿苔已放下缎带书签</p>}
        <p className="hint">{selection.length ? '已选原文' : '选择一段原文，或直接对当前文档提问。'}</p>
        {selection.length > 0 && <button className="citation" disabled={asking} onClick={() => {
          window.getSelection()?.removeAllRanges()
          setSelection([])
          setAnswer(undefined)
        }}>清除选文</button>}
        {selection.length > 0 && <blockquote>
          {selection.map((anchor) => <p key={anchor.page ?? 'txt'}>{anchor.page !== null && <small>第 {anchor.page} 页 </small>}{anchor.quote}</p>)}
        </blockquote>}
        {selection.length > 0 && <div className="knowledge-actions">
          <button className="lake-button" disabled={asking || planting || preparingPractice}
            onClick={() => void plant(selection, true)}>种进知识花园</button>
          <button className="lake-button" disabled={asking || planting || preparingPractice}
            onClick={() => void beginPractice()}>{preparingPractice ? '正在准备选段…' : '用选段出题'}</button>
        </div>}
        {plantNotice && view === 'reader' && <p className="reader-reward" role="status">{plantNotice}</p>}
        <form onSubmit={(event) => { event.preventDefault(); void explain() }}>
          <label htmlFor="question">向麻薯提问</label>
          <textarea id="question" value={question} maxLength={1000} onChange={(event) => setQuestion(event.target.value)} />
          {book?.pdf && !selection.length && <label className="range-control">检索范围 <select value={scope}
            disabled={asking} onChange={event => setScope(event.target.value as 'read' | 'book')}>
            <option value="read">第 1–{first} 页</option>
            <option value="book">整篇 PDF</option>
          </select></label>}
          {!selection.length && book?.txt !== undefined && <label className="range-control">检索范围 <select value={scope}
            disabled={asking} onChange={event => setScope(event.target.value as 'read' | 'book')}>
            <option value="read">截至当前可见位置</option>
            <option value="book">整篇 TXT</option>
          </select></label>}
          <button className="primary" disabled={!book || asking || !question.trim()}>
            {selection.length ? '解释选段' : '询问当前文档'}
          </button>
          {asking && <button type="button" className="citation" onClick={() => running.current?.abort()}>停止</button>}
          {finished && !asking && <button type="button" className="citation" onClick={() => void explain()}>重试</button>}
        </form>
        {asking && <p className="hint" aria-live="polite">{chatStatus}</p>}
        {book && error && <p role="alert" className="error">{error}</p>}
        {answer?.state === 'insufficient' && <p role="status" className="answer">当前材料不足。</p>}
        {answer?.state === 'offline' && <div className="answer">
          <p role="status">暂时无法使用本地模型。可查看已核对的原文摘录。</p>
          {Object.entries(answer.citations).map(([id, anchor]) => <p key={id}>
            <button className="citation" onClick={() => cite(anchor)}>原文 {id}{anchor.page !== null ? ' · 第 ' + anchor.page + ' 页' : ''}</button>
          </p>)}
        </div>}
        {answer?.state === 'answered' && <div className="answer">
          <h3>{selection.length ? '麻薯的解释' : '麻薯找到的原文'}</h3>
          {!!answer.missing && <p role="status">还有 {answer.missing} 个子问题缺少足够证据。</p>}
          {answer.claims.map((claim, index) => <div key={index}><p>{claim.explanation}</p>
            {[...new Set(claim.evidence_ids)].map((id) => <button key={id} className="citation" onClick={() => {
              const anchor = answer.citations[id]
              cite(anchor, selection.length ? { action: 'source_open', sha: anchor.sha, page: anchor.page, start: anchor.start, end: anchor.end } : undefined)
            }}>
              原文 {id}{answer.citations[id].page !== null ? ' · 第 ' + answer.citations[id].page + ' 页' : ''}
            </button>)}
          </div>)}
        </div>}
      </aside>
    </div>
  </main>
}

createRoot(document.getElementById('root')!).render(<App />)
