import { useEffect, useState } from 'react'
import type { Book } from './api'
import type { Anchor } from './anchors'
import { crops, type Animal, type Crop, type GameAction, type HomeCard, type HomeState } from './home-api'
import './home.css'

export type View = 'home' | 'reader' | 'garden' | 'animals' | 'blue' | 'knowledge' | 'practice'

type Props = {
  view: View
  state: HomeState | undefined
  recent: Book | undefined
  cards: HomeCard[]
  issue: string
  busy: boolean
  onAction: (action: GameAction) => void
  onNavigate: (view: View) => void
  onRead: (withBookmark: boolean) => void
  onCard: (card: HomeCard) => void
  onPlant: (anchors: Anchor[]) => void
  cardFocus?: number
}

const emoji: Record<string, string> = { mochi: '🐈', moss: '🦌', blue: '🦚', sesame: '🦔', yolk: '🦆', tea: '🦊', chestnut: '🐿️', rice: '🐇' }
const ranks = [[100, '老朋友'], [60, '默契'], [30, '亲近'], [10, '熟悉'], [0, '初见']] as const
const rank = (points: number) => ranks.find(([threshold]) => points >= threshold)?.[1]
const minutes = (seconds: number) => Math.floor(seconds / 60)

function Picture({ animal }: { animal: Animal }) {
  return <div className="pet-picture" aria-hidden="true">
    <span>{emoji[animal.id]}</span>
    <img src={'/home-art/' + animal.id} alt="" onError={event => { event.currentTarget.hidden = true }} />
  </div>
}

export function HomePanel(props: Props) {
  const { state, view, recent, issue, cards, busy, onAction, onNavigate, onRead, onCard, onPlant, cardFocus } = props
  const [pet, setPet] = useState('mochi')
  const [plotChoice, setPlotChoice] = useState<number>()
  const [clock, setClock] = useState({ local: Date.now(), now: Date.now() / 1000 })
  const sampledAt = state?.now
  const canFocus = cards.some(card => card.id === cardFocus)
  useEffect(() => {
    if (view !== 'blue' || !canFocus) return
    const target = document.getElementById('discovery-card-' + cardFocus)
    target?.focus()
    target?.scrollIntoView({ block: 'nearest' })
  }, [view, canFocus, cardFocus])
  useEffect(() => {
    if (sampledAt !== undefined) setClock({ local: Date.now(), now: sampledAt })
  }, [sampledAt])
  useEffect(() => {
    const timer = window.setInterval(() => setClock(last => {
      const local = Date.now()
      return { local, now: last.now + Math.max(0, local - last.local) / 1000 }
    }), 1000)
    return () => clearInterval(timer)
  }, [])
  useEffect(() => {
    if (plotChoice === undefined) return
    function escape(event: KeyboardEvent) { if (event.key === 'Escape') setPlotChoice(undefined) }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [plotChoice])

  if (!state) return <div className="lake-view"><p>{issue || '正在打开湖畔书屋…'}</p></div>
  const current = state.animals.find(animal => animal.id === pet)
  return <div className="lake-view">
    {view === 'home' && <>
      <div className="view-title">
        <h1>湖畔露台</h1>
        <div className="sun-wallet"><span aria-hidden="true">☀</span> {state.balance} 阳光</div>
      </div>
      <div className="terrace">
        <img className="terrace-painting" src="/home-art/terrace" alt="湖畔露台上，橘猫睡在书堆旁，梅花鹿低头闻书，孔雀雏鸟站在湖边。"
          onError={event => { event.currentTarget.hidden = true }} />
        <button className="scene-animal mochi" onClick={() => { setPet('mochi'); onNavigate('animals') }} aria-label="查看麻薯档案"><span>麻薯</span></button>
        <button className="scene-animal moss" onClick={() => { setPet('moss'); onNavigate('animals') }} aria-label="查看鹿苔档案"><span>鹿苔</span></button>
        <button className="scene-animal blue" onClick={() => { setPet('blue'); onNavigate('animals') }} aria-label="查看小蓝档案"><span>小蓝</span></button>
      </div>
      <div className="home-choices">
        <section><h2>鹿苔的书签</h2><p>{recent?.name ?? '从书房选一本书开始'}</p>
          <button className="lake-button solid" onClick={() => onRead(true)}>{recent ? '继续阅读' : '打开书房'}</button>
        </section>
        <section><h2>麻薯伴读</h2><p>打开原文，选一段让麻薯帮你解释。</p>
          <button className="lake-button" onClick={() => onRead(false)}>打开阅读台</button>
        </section>
        <section><h2>小蓝的来信</h2><p>{cards.length ? '回看最近核对过的原文。' : '有可回看的原文后，小蓝会把它带来。'}</p>
          <button className="lake-button" onClick={() => onNavigate('blue')}>查看来信</button>
        </section>
      </div>
      <div className="reading-ledger">
        <p>累计有效阅读 <strong>{minutes(state.reading)} 分钟</strong></p>
        <p>今天阅读获得 <strong>{state.reading_sunshine} / 30 阳光</strong></p>
        <button className="lake-button" onClick={() => onNavigate('garden')}>去菜园</button>
      </div>
    </>}
    {view === 'garden' && <>
      <div className="view-title"><div><h1>露台菜园</h1><p>作物按本机时间成熟，成熟后可以随时收获。</p></div>
        <div className="sun-wallet"><span aria-hidden="true">☀</span> {state.balance} 阳光</div></div>
      <div className="garden-layout">
        <section className="garden-field">
          <h2>地块</h2>
          <p>今天还可以用 <b>{state.sunflower_remaining} 株</b>向日葵领取阳光。</p>
          <div className="plot-grid">{state.plots.map((crop, i) => {
            const left = crop ? Math.max(0, Math.ceil(crop.matures - clock.now)) : 0
            return <section className={'plot ' + (crop ? 'planted' : '')} key={i}>
              <small>第 {i + 1} 块</small>
              <span aria-hidden="true" className="plot-symbol">
                <span>{crop ? left ? '🌱' : crops[crop.crop].icon : '🟫'}</span>
                {crop?.crop === 'sunflower' && !left && <img alt="" src="/home-art/sunflower"
                  onError={event => { event.currentTarget.hidden = true }} />}
              </span>
              <strong>{crop ? crops[crop.crop].name : '空地'}</strong>
              {crop ? left ? <span className="maturity">{Math.floor(left / 60)}分 {left % 60}秒后成熟</span> :
                <button className="lake-button solid" disabled={busy} aria-label={'收获第 ' + (i + 1) + ' 块' + crops[crop.crop].name}
                  onClick={() => onAction({ action: 'harvest', plot: i + 1, planting: crop.id })}>收获</button> :
                <button className="lake-button" disabled={busy} aria-expanded={plotChoice === i} aria-label={'播种第 ' + (i + 1) + ' 块'}
                  onClick={() => setPlotChoice(plotChoice === i ? undefined : i)}>播种</button>}
              {plotChoice === i && !crop && <div className="plant-choices">
                {(Object.keys(crops) as Crop[]).map(key => <button className="lake-button" key={key} disabled={!state.inventory[key] || busy}
                  onClick={() => { setPlotChoice(undefined); onAction({ action: 'plant', item: key, plot: i + 1 }) }}>
                  {crops[key].name} · {state.inventory[key]} 颗
                </button>)}
              </div>}
            </section>
          })}</div>
        </section>
        <aside className="garden-shop">
          <section><h2>背包</h2><dl>
            <div><dt>向日葵种子</dt><dd>{state.inventory.sunflower}</dd></div>
            <div><dt>胡萝卜种子</dt><dd>{state.inventory.carrot}</dd></div>
            <div><dt>花材</dt><dd>{state.inventory.flowers}</dd></div>
            <div><dt>胡萝卜道具</dt><dd>{state.inventory.carrots}</dd></div>
          </dl>{state.free_seed && <button className="lake-button" disabled={busy} onClick={() => onAction({ action: 'free_seed' })}>免费补领向日葵种子</button>}</section>
          <section><h2>兑换</h2>
            {(Object.keys(crops) as Crop[]).map(key => <button className="shop-item lake-button" key={key} disabled={busy}
              onClick={() => onAction({ action: 'buy', item: key })}>
              <span>{crops[key].icon} {crops[key].name}种子<small>{crops[key].minutes} 分钟成熟</small></span><b>{crops[key].price} 阳光</b>
            </button>)}
            <button className="shop-item lake-button" disabled={state.bookmark_owned || busy} onClick={() => onAction({ action: 'buy', item: 'lake' })}>
              <span>湖蓝书签</span><b>{state.bookmark_owned ? '已拥有' : '35 阳光'}</b>
            </button>
          </section>
          <section><h2>书签外观</h2><select value={state.bookmark_style} aria-label="书签外观" disabled={busy}
            onChange={event => onAction({ action: 'bookmark_style', item: event.target.value })}>
            <option value="plain">默认书签</option>
            {state.bookmark_owned && <option value="lake">湖蓝书签</option>}
            {state.animals.filter(animal => (animal.points ?? 0) >= 30).map(animal =>
              <option key={animal.id} value={animal.id}>{animal.name}的纪念书签</option>
            )}
          </select></section>
        </aside>
      </div>
    </>}
    {view === 'animals' && <>
      <div className="view-title"><div><h1>幼崽档案</h1><p>已相遇 {state.animals.filter(animal => animal.points !== null).length} / 8</p></div></div>
      <div className="animals-layout">
        <div className="animal-grid" aria-label="幼崽列表">{state.animals.map(animal =>
          <button key={animal.id} className={'animal-tile ' + (animal.points === null ? 'unknown ' : '') + (pet === animal.id ? 'chosen' : '')}
            aria-pressed={pet === animal.id} onClick={() => setPet(animal.id)}>
            <Picture animal={animal} />
            <strong>{animal.name}</strong>
            <small>{animal.points === null ? '待相遇' : rank(animal.points)}</small>
          </button>
        )}</div>
        {current && <section className="animal-profile">
          <div className="profile-title"><h2>{current.name}</h2><span>{current.species}</span></div>
          {current.points === null ? <><h3>相遇线索</h3><p>{current.condition}</p></> : <>
            <div className="bond-row"><strong>{rank(current.points)}</strong><span>{current.points} / 100 亲密度</span></div>
            <progress aria-label="亲密度" value={current.points} max={100} />
            {current.welcome && <p>{current.welcome}</p>}
            {current.story && <p>{current.story}</p>}
            {current.points >= 30 && <p>已获得纪念书签，可在菜园切换外观。</p>}
            {current.points === 100 && <p>图鉴印章已获得。</p>}
            <div className="animal-actions">
              <button className="lake-button solid" disabled={busy} onClick={() => onAction({ action: 'pet', item: current.id })}>摸摸头</button>
              <button className="lake-button" disabled={busy}
                onClick={() => onAction({ action: 'companion', item: state.companion === current.id ? undefined : current.id })}>
                {state.companion === current.id ? '结束陪读' : '邀请陪读'}
              </button>
              {current.id === 'yolk' && <button className="lake-button" disabled={busy} onClick={() => onAction({ action: 'water', item: 'yolk' })}>点一下水盆</button>}
            </div>
            {state.companion === current.id && <p>今日本次陪读 {minutes(state.companion_seconds)} 分钟，有效陪读满 10 分钟可增加亲密度。</p>}
            {current.id === 'mochi' && <p>解释选段并点开原句，麻薯会留下爪印。</p>}
            {current.id === 'moss' && <p>从鹿苔的书签继续读一页，鹿苔会标记新位置。</p>}
            {current.id === 'blue' && <p>打开小蓝来信中的原文，可以收到一枚羽毛。</p>}
            {current.id === 'yolk' && state.notice?.includes('脚印') && <p className="footprints">🐾　🐾　水盆</p>}
          </>}
        </section>}
      </div>
    </>}
    {view === 'blue' && <>
      <div className="view-title"><div><h1>小蓝的来信</h1><p>回看核对过的原文，或把一段种进知识花园。</p></div></div>
      <div className="home-choices">{cards.map(card => <section key={card.id} id={'discovery-card-' + card.id} tabIndex={-1}>
        <h2>{card.title}{card.anchor.page !== null && ' · 第 ' + card.anchor.page + ' 页'}</h2>
        <small>{card.seen ? '已读' : '未读'}</small>
        <p>{card.prompt}</p><p className="blue-quote">{card.anchor.quote.length > 200 ? card.anchor.quote.slice(0, 200) + '…' : card.anchor.quote}</p>
        <div className="knowledge-actions">
          <button className="lake-button solid" onClick={() => onCard(card)}>阅读原文</button>
          <button className="lake-button" disabled={busy} onClick={() => onPlant([card.anchor])}>种进花园</button>
        </div>
      </section>)}</div>
      {!cards.length && <section className="blue-empty"><h2>信箱还是空的</h2><p>在阅读台选段收藏或提问后，这里可以回看核对过的选段。</p>
        <button className="lake-button" onClick={() => onRead(false)}>去阅读</button></section>}
    </>}
    {issue ? <p className="home-notice bad" role="alert">{issue}</p> : state.notice && <p className="home-notice" role="status">{state.notice}</p>}
  </div>
}
