import { useEffect, useRef, useState } from 'react'
import { json } from './api'
import type { Anchor } from './anchors'

export type SourceCard = { id: number; anchor: Anchor }
type Quiz = { question: string; evidence: { quote: string; anchor: Anchor }[] }
type Card = SourceCard & {
  title: string; prompt: string; note: string; due: string; level: number; round: number
  ready: boolean; skipped_today: boolean; quiz: Quiz | null
}
export type PlantResult = { ids: number[]; created: number; sunshine: number }
export function plantCard(selection: Anchor[]) {
  return json<PlantResult>('/cards', 'POST', { selection })
}

const feedbacks = [
  ['remembered', '记得'], ['fuzzy', '有点印象'], ['forgot', '忘了'], ['skip', '今天跳过'],
] as const
type Feedback = typeof feedbacks[number][0]
const growth = ['🌱 种子', '🌿 幼苗', '🪴 长叶', '🌷 开花', '🌻 成熟']

export function Knowledge({ active, balance, focus, onOpen, onChange, onRead }: {
  active: boolean; balance?: number; focus?: number
  onOpen: (card: SourceCard) => void; onChange: () => void; onRead: () => void
}) {
  const [cards, setCards] = useState<Card[]>()
  const [revealed, setRevealed] = useState<number>()
  const [editing, setEditing] = useState<number>()
  const [note, setNote] = useState('')
  const [issue, setIssue] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [generating, setGenerating] = useState<number>()
  const [quizNotice, setQuizNotice] = useState<{ card: number; message: string }>()
  const request = useRef<{ key: string; id: string }>(null)

  useEffect(() => {
    if (!active) return
    let current = true
    async function refresh() {
      try {
        const rows = await json<Card[]>('/cards')
        if (current) setCards(rows)
      } catch (failure) {
        if (current) setIssue(String(failure instanceof Error ? failure.message : failure))
      }
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), 30_000)
    return () => { current = false; clearInterval(timer) }
  }, [active])

  const canFocus = cards?.some(card => card.id === focus)
  useEffect(() => {
    if (!active || !canFocus) return
    const target = document.getElementById('knowledge-card-' + focus)
    target?.focus()
    target?.scrollIntoView({ block: 'nearest' })
  }, [active, canFocus, focus])

  function update(card: Card) {
    setCards(rows => rows?.map(entry => entry.id === card.id ? card : entry))
  }

  async function sendFeedback(card: Card, feedback: Feedback) {
    setBusy(true)
    setIssue('')
    setStatus('')
    const key = [card.id, card.round, feedback].join(':')
    const id = request.current?.key === key ? request.current.id : crypto.randomUUID()
    request.current = { key, id }
    try {
      const result = await json<{ card: Card; sunshine: number }>('/cards/' + card.id + '/reviews', 'POST', {
        request: id, round: card.round, feedback,
      })
      request.current = null
      update(result.card)
      setRevealed(undefined)
      setStatus(feedback === 'skip' ? '今天已跳过这张卡' :
        '下次回顾 ' + result.card.due + (result.sunshine ? ' · 获得 ' + result.sunshine + ' 阳光' : ''))
      onChange()
    } catch (failure) {
      setIssue(failure instanceof Error ? failure.message : '回顾保存失败')
    } finally { setBusy(false) }
  }

  async function saveNote(card: Card) {
    setBusy(true)
    setIssue('')
    try {
      update(await json<Card>('/cards/' + card.id, 'PATCH', { note }))
      setEditing(undefined)
      setStatus('笔记已保存')
    } catch (failure) {
      setIssue(failure instanceof Error ? failure.message : '笔记保存失败')
    } finally { setBusy(false) }
  }

  async function askForQuiz(card: Card) {
    setBusy(true)
    setGenerating(card.id)
    setQuizNotice(undefined)
    setIssue('')
    try {
      const result = await json<{ state: 'ready'; card: Card } | { state: 'offline' | 'insufficient' }>(
        '/cards/' + card.id + '/quiz', 'POST',
      )
      if (result.state === 'ready') {
        update(result.card)
        setRevealed(previous => previous === card.id ? undefined : previous)
      } else {
        setQuizNotice({ card: card.id, message: result.state === 'offline'
          ? '本地模型离线，可以继续用原文回顾这张卡。'
          : '收藏位置之前的原文暂时无法支持一道理解题，可以继续用原文回顾。' })
      }
    } catch (failure) {
      setQuizNotice({ card: card.id, message: failure instanceof Error ? failure.message : '出题失败，请重试。' })
    } finally {
      setGenerating(undefined)
      setBusy(false)
    }
  }

  const due = cards?.filter(card => card.ready) ?? []
  const saved = cards?.filter(card => !card.ready) ?? []
  const renderCard = (card: Card) => <section className="knowledge-card" id={'knowledge-card-' + card.id}
    tabIndex={-1} key={card.id}>
    <div className="knowledge-card-title">
      <h3>{card.title}{card.anchor.page !== null && ' · 第 ' + card.anchor.page + ' 页'}</h3>
      <span>{growth[card.level]}</span>
    </div>
    {(card.ready || card.quiz) && <p>{card.quiz?.question ?? card.prompt}</p>}
    {!card.ready && <p>{card.skipped_today ? '今天已跳过' : '下次回顾 ' + card.due}</p>}
    {revealed === card.id && (card.quiz ? <div className="quiz-evidence">
      <h4>参考答案与原文</h4>
      {card.quiz.evidence.map(({ quote, anchor }, index) => <blockquote key={index}>
        <p>{quote}</p>
        <button className="lake-button" onClick={() => onOpen({ id: card.id, anchor })}>
          {anchor.page === null ? `定位原文 ${index + 1}` : `定位第 ${anchor.page} 页原文`}
        </button>
      </blockquote>)}
    </div> : <blockquote>{card.anchor.quote}</blockquote>)}
    {card.note && editing !== card.id && <p className="knowledge-note">{card.note}</p>}
    {editing === card.id && <form className="knowledge-note-form" onSubmit={event => {
      event.preventDefault()
      void saveNote(card)
    }}>
      <label htmlFor="knowledge-note">笔记</label>
      <textarea id="knowledge-note" maxLength={2000} value={note} onChange={event => setNote(event.target.value)} />
      <div className="knowledge-actions">
        <button className="lake-button solid" disabled={busy}>保存笔记</button>
        <button type="button" className="lake-button" disabled={busy} onClick={() => setEditing(undefined)}>取消</button>
      </div>
    </form>}
    <div className="knowledge-actions">
      <button className="lake-button solid" onClick={() => setRevealed(revealed === card.id ? undefined : card.id)}>
        {revealed === card.id ? '收起答案' : card.ready || card.quiz ? '揭晓答案' : '查看收藏原文'}
      </button>
      <button className="lake-button" disabled={busy} onClick={() => onOpen(card)}>阅读原文</button>
      {!card.quiz && <button className="lake-button" disabled={busy} onClick={() => void askForQuiz(card)}>
        {generating === card.id ? '正在从已读原文出题…' : '让麻薯出理解题'}
      </button>}
      {editing !== card.id && <button className="lake-button" disabled={busy} onClick={() => {
        setEditing(card.id)
        setNote(card.note)
      }}>{card.note ? '编辑笔记' : '添加笔记'}</button>}
    </div>
    {quizNotice?.card === card.id && <p role="status">{quizNotice.message}</p>}
    {card.ready && <div className="knowledge-actions" aria-label="回顾反馈">
      {feedbacks.map(([value, label]) => <button key={value} className="lake-button"
        disabled={busy || (value !== 'skip' && revealed !== card.id)} onClick={() => void sendFeedback(card, value)}>{label}</button>)}
    </div>}
  </section>

  return <div hidden={!active} className="lake-view knowledge">
    <div className="view-title">
      <div><h1>知识花园</h1><p>回顾收藏的原文，记录自己的笔记。</p></div>
      {balance !== undefined && <div className="sun-wallet">☀ {balance} 阳光</div>}
    </div>
    {issue && <p className="home-notice bad" role="alert">{issue}</p>}
    {status && <p className="home-notice" role="status">{status}</p>}
    {cards === undefined && !issue && <p>正在打开知识花园…</p>}
    {cards?.length === 0 && <section className="blue-empty">
      <h2>花园里还没有收藏</h2><p>选中原文或打开一封小蓝的来信，就能种下第一张卡片。</p>
      <button className="lake-button" onClick={onRead}>去阅读</button>
    </section>}
    {!!cards?.length && <>
      <h2>待回顾 · {due.length} 张</h2>
      {due.length ? <div className="knowledge-list">{due.map(renderCard)}</div> : <p>今天的回顾已完成。</p>}
      {saved.length > 0 && <><h2>已收藏</h2><div className="knowledge-list">{saved.map(renderCard)}</div></>}
    </>}
  </div>
}
