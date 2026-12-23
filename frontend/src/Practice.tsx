import { useEffect, useRef, useState } from 'react'
import { json } from './api'
import type { Anchor } from './anchors'

type Question = {
  id: number; title: string; question: string; selection: Anchor[]
  evidence: { quote: string; anchor: Anchor }[]
}

export type PracticeSource = { title: string; selection: Anchor[] }

export function Practice({ active, source, focus, onRead, onOpen }: {
  active: boolean; source?: PracticeSource; focus?: number; onRead: () => void
  onOpen: (id: number, anchor: Anchor) => void
}) {
  const [items, setItems] = useState<Question[]>()
  const [revealed, setRevealed] = useState<number>()
  const [newItem, setNewItem] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [issue, setIssue] = useState('')
  const revision = useRef(0)

  useEffect(() => {
    if (!active) return
    let current = true
    const pendingRevision = revision.current
    void json<Question[]>('/practice').then(rows => {
      if (current && pendingRevision === revision.current) setItems(rows)
    }).catch(failure => {
      if (current) setIssue(failure instanceof Error ? failure.message : '暂时无法打开理解练习')
    })
    return () => { current = false }
  }, [active])

  useEffect(() => { if (focus !== undefined) setNewItem(undefined) }, [focus])
  const target = newItem ?? focus
  const hasTarget = items?.some(item => item.id === target)
  useEffect(() => {
    if (!active || !hasTarget) return
    const element = document.getElementById('practice-question-' + target)
    element?.focus()
    element?.scrollIntoView({ block: 'nearest' })
  }, [active, hasTarget, target])

  async function generate(selection: Anchor[]) {
    setBusy(true)
    setNotice('正在从已读原文出题…')
    setIssue('')
    try {
      const result = await json<{ state: 'ready'; item: Question } | { state: 'offline' | 'insufficient' }>(
        '/practice', 'POST', { selection },
      )
      if (result.state === 'ready') {
        revision.current += 1
        setItems(rows => [result.item, ...(rows ?? []).filter(row => row.id !== result.item.id)])
        setRevealed(undefined)
        setNewItem(result.item.id)
        setNotice('新题已保存')
      } else {
        setNotice('')
        setIssue(result.state === 'offline'
          ? '本地模型离线，已保存的题目可以继续做。'
          : '这次没生成新的可核对题目。可以重试或换一段原文。')
      }
    } catch (failure) {
      setNotice('')
      setIssue(failure instanceof Error ? failure.message : '出题失败，请重试')
    } finally { setBusy(false) }
  }

  return <div className="lake-view knowledge" hidden={!active}>
    <div className="view-title"><div><h1>理解练习</h1><p>从书房选一段原文，让麻薯出题。</p></div>
      <button className="lake-button" disabled={busy} onClick={onRead}>去书房选段</button>
    </div>
    {source && <details className="knowledge-card">
      <summary>查看选段 · {source.title}</summary>
      <blockquote>{source.selection.map(anchor => anchor.quote).join('\n\n')}</blockquote>
    </details>}
    {source && <div className="practice-start"><button className="lake-button solid" disabled={busy}
      onClick={() => void generate(source.selection)}>让麻薯出理解题</button></div>}
    {notice && <p role="status">{notice}</p>}
    {issue && <p className="home-notice bad" role="alert">{issue}</p>}
    {!!items?.length && <><h2>已保存的题目</h2>
      <div className="knowledge-list">{items.map(item => <section className="knowledge-card" key={item.id}
        id={'practice-question-' + item.id} tabIndex={-1}>
        <div className="knowledge-card-title"><h3>{item.title}</h3></div>
        <p>{item.question}</p>
        {revealed === item.id && <div className="quiz-evidence">
          <h4>参考答案与原文</h4>
          {item.evidence.map(({ quote, anchor }, index) => <blockquote key={index}>
            <p>{quote}</p>
            <button className="lake-button" onClick={() => onOpen(item.id, anchor)}>
              {anchor.page === null ? `定位原文 ${index + 1}` : `定位第 ${anchor.page} 页原文`}
            </button>
          </blockquote>)}
        </div>}
        <div className="knowledge-actions">
          <button className="lake-button solid" onClick={() => setRevealed(revealed === item.id ? undefined : item.id)}>
            {revealed === item.id ? '收起答案' : '揭晓答案'}
          </button>
          <button className="lake-button" disabled={busy} onClick={() => void generate(item.selection)}>再出一道</button>
        </div>
      </section>)}</div>
    </>}
  </div>
}
