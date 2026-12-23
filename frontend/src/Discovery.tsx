import { useEffect, useRef, useState } from 'react'
import { json, type Book } from './api'
import type { Anchor } from './anchors'

export type Letter = {
  id: number
  title: string
  hint: string
  body: string
  book: string
  anchors: Anchor[]
  sample?: string
}

type Snapshot = {
  current: Letter | null
  history: Letter[]
  has_next: boolean
  state: 'ready' | 'waiting' | 'generating' | 'offline' | 'need_material' | 'insufficient'
  examples: Letter[]
}

const exampleKey = 'readtopia-discovery-example'

export function Discovery({ active, focus, recent, onRead, onOpen, onCollect }: {
  active: boolean
  focus?: number
  recent?: Book
  onRead: () => void
  onOpen: (letter: Letter, anchor: Anchor) => void
  onCollect: (letter: Letter, anchor: Anchor) => Promise<string>
}) {
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [selected, setSelected] = useState<number>()
  const [expanded, setExpanded] = useState<number>()
  const [exampleId, setExampleId] = useState(() => Number(localStorage.getItem(exampleKey)) || -1)
  const [showHistory, setShowHistory] = useState(false)
  const [issue, setIssue] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const revision = useRef(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const answer = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (!active) return
    let current = true
    let requesting = false
    async function load() {
      if (requesting) return
      requesting = true
      const started = revision.current
      try {
        const next = await json<Snapshot>('/discover')
        if (current && started === revision.current) {
          setSnapshot(next)
          setIssue(previous => previous === '暂时无法打开来信' ? '' : previous)
        }
      } catch (failure) {
        if (current && started === revision.current) setIssue('暂时无法打开来信')
      } finally { requesting = false }
    }
    void load()
    const timer = window.setInterval(() => void load(), 3_000)
    return () => { current = false; window.clearInterval(timer) }
  }, [active])

  const examples = snapshot?.examples ?? []
  const exampleIndex = Math.max(0, examples.findIndex(letter => letter.id === exampleId))
  const chosen = [...(snapshot?.history ?? []), ...examples].find(letter => letter.id === selected)
  const letter = chosen ?? snapshot?.current ?? examples[exampleIndex]
  const current = snapshot?.current
  const canAdvance = !!snapshot?.has_next || (!!current && letter?.id !== current.id) ||
    (!current && exampleIndex + 1 < examples.length)
  const isExpanded = !!letter && expanded === letter.id
  const history = [...(snapshot?.history ?? []), ...examples.slice(0, exampleIndex + 1).reverse()]

  useEffect(() => {
    if (active && focus !== undefined && focus === letter?.id) (answer.current ?? heading.current)?.focus()
  }, [active, focus, letter?.id])

  function select(id?: number) {
    setSelected(id)
    setExpanded(undefined)
    setNotice('')
    setIssue('')
    setShowHistory(false)
    requestAnimationFrame(() => heading.current?.focus())
  }

  async function advance() {
    if (!canAdvance || busy) return
    if (current && letter?.id !== current.id) {
      select()
      return
    }
    if (!current && !snapshot?.has_next) {
      const next = examples[exampleIndex + 1]
      setExampleId(next.id)
      localStorage.setItem(exampleKey, String(next.id))
      select(next.id)
      return
    }
    revision.current += 1
    setBusy(true)
    setIssue('')
    try {
      setSnapshot(await json<Snapshot>('/discover/next', 'POST', { current: current?.id ?? null }))
      select()
    } catch (failure) {
      setIssue(failure instanceof Error ? failure.message : '暂时无法换一封来信')
    } finally { setBusy(false) }
  }

  async function collect(item: Letter, anchor: Anchor) {
    setBusy(true)
    setIssue('')
    setNotice('')
    try { setNotice(await onCollect(item, anchor)) }
    catch (failure) { setIssue(failure instanceof Error ? failure.message : '收藏失败，请重试') }
    finally { setBusy(false) }
  }

  const state = snapshot?.state
  const status = !snapshot ? (issue ? '' : '正在打开来信…') : state === 'offline' ? '本地模型离线，已保存的来信可以继续读。' :
    state === 'generating' ? '小蓝正在从原文里找下一条发现。' :
    state === 'need_material' ? '打开一本书，或选中一段原文，给小蓝一点线索。' :
    state === 'insufficient' ? '暂时没有新的发现。可以继续读，或换一本书。' :
    '下一封来信准备好后会出现在这里。'

  return <section className="discovery-view" hidden={!active} aria-labelledby="discovery-title">
    <div className="discovery-landscape" aria-hidden="true">
      <img src="/home-art/terrace" alt="" onError={event => { event.currentTarget.hidden = true }} />
    </div>
    <div className="discovery-content">
      <div className="discovery-header">
        <h1 id="discovery-title">发现</h1>
        <div className="discovery-actions">
          {!!history.length && <button className="lake-button" aria-expanded={showHistory}
            onClick={() => setShowHistory(open => !open)}>来信历史</button>}
          <button className="lake-button" disabled={busy} onClick={onRead}
            title={recent?.name}>{recent ? '继续阅读' : '打开书房'}</button>
        </div>
      </div>
      {showHistory && <section className="discovery-history" aria-label="来信历史">
        <h2>来信历史</h2>
        <ul>{history.map(item => <li key={item.id}>
          <button className="lake-button" onClick={() => select(item.id)}>{item.title}</button>
        </li>)}</ul>
      </section>}
      <article className="discovery-letter">
        {letter && <>
          <div className="letter-byline"><span>小蓝的来信</span><small>{letter.sample ? '示例 · 虚构观测' : letter.book}</small></div>
          <h2 ref={heading} tabIndex={-1}>{letter.title}</h2>
          <p className="letter-hint">{letter.hint}</p>
          {letter.sample && <p className="letter-book">来源 · {letter.book}</p>}
          {isExpanded && <section className="letter-expanded" aria-label="发现内容">
            <h3 ref={answer} tabIndex={-1}>{letter.body}</h3>
            {letter.anchors.map((anchor, index) => <div className="letter-source" key={index}>
              {letter.sample && <blockquote>{anchor.quote}</blockquote>}
              <div className="discovery-actions">
                <button className="lake-button" disabled={busy} onClick={() => {
                  setSelected(letter.id)
                  onOpen(letter, anchor)
                }}>{letter.anchors.length === 1 ? '读原文' : `读原文 ${index + 1}`}</button>
                <button className="lake-button" disabled={busy} onClick={() => void collect(letter, anchor)}>
                  {letter.anchors.length === 1 ? '收藏这段' : `收藏第 ${index + 1} 段`}
                </button>
              </div>
            </div>)}
          </section>}
          <div className="discovery-actions letter-actions">
            <button className="lake-button solid" aria-expanded={isExpanded} onClick={() => {
              setSelected(letter.id)
              setExpanded(isExpanded ? undefined : letter.id)
              if (!isExpanded) requestAnimationFrame(() => answer.current?.focus())
            }}>{isExpanded ? '收起来信' : '看看发现'}</button>
            <button className="lake-button" disabled={!canAdvance || busy} onClick={() => void advance()}>换一条</button>
          </div>
        </>}
        {(!letter || !canAdvance || state === 'need_material') && status && <p className="letter-status" role="status">{status}</p>}
        {notice && <p className="letter-status" role="status">{notice}</p>}
        {issue && <p className="error" role="alert">{issue}</p>}
      </article>
    </div>
  </section>
}
