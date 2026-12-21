import { useEffect, useRef, useState } from 'react'
import { TextLayer, type PDFDocumentProxy } from 'pdfjs-dist'
import { normalize, PDF_VERSION, type Anchor, type Rect } from './anchors'
import { json, type Book } from './api'
import { relocate, type VisiblePage } from './selection'
import type { PageViewport } from 'pdfjs-dist'

export type Jump = { anchor: Anchor; revision: number }

type Props = {
  book: Book
  pdf: PDFDocumentProxy
  first: number
  zoom: number
  rotation: number
  pages: Map<number, VisiblePage>
  jump: Jump | null
  onLocate: (message: string) => void
}

export function Reader(props: Props) {
  const { first, pdf } = props
  const count = Math.min(3, pdf.numPages - first + 1)
  return <div className="pdf-stack" aria-label="PDF 原文">
    {Array.from({ length: count }, (_, offset) => first + offset).map((number) =>
      <PdfPage key={number} {...props} number={number} jump={props.jump?.anchor.page === number ? props.jump : null} />
    )}
  </div>
}

function PdfPage({ book, pdf, number, zoom, rotation, pages, jump, onLocate }: Props & { number: number }) {
  const frame = useRef<HTMLElement>(null)
  const painted = useRef<HTMLCanvasElement>(null)
  const textLayer = useRef<HTMLDivElement>(null)
  const [loaded, setLoaded] = useState<VisiblePage>()
  const [size, setSize] = useState({ width: 550, height: 735 })
  const [scan, setScan] = useState(false)
  const [error, setError] = useState('')
  const [highlight, setHighlight] = useState<Rect[]>([])

  useEffect(() => {
    const wrapper = frame.current!
    const canvas = painted.current!
    const layer = textLayer.current!
    const context = canvas.getContext('2d', { alpha: false })!
    let disposed = false
    let text: TextLayer | undefined
    let rendering: ReturnType<Awaited<ReturnType<typeof pdf.getPage>>['render']> | undefined
    let indexed: Promise<unknown> | undefined
    setLoaded(undefined)
    setHighlight([])
    setError('')
    layer.replaceChildren()
    async function render() {
      const page = await pdf.getPage(number)
      const viewport = page.getViewport({ scale: zoom, rotation: (page.rotate + rotation) % 360 })
      const extracted = await page.getTextContent({ disableNormalization: true })
      if (disposed) return
      setSize({ width: viewport.width, height: viewport.height })
      const ratio = window.devicePixelRatio || 1
      canvas.width = Math.ceil(viewport.width * ratio)
      canvas.height = Math.ceil(viewport.height * ratio)
      wrapper.style.setProperty('--total-scale-factor', String(viewport.scale))
      wrapper.style.setProperty('--scale-round-x', '1px')
      wrapper.style.setProperty('--scale-round-y', '1px')
      rendering = page.render({ canvasContext: context, canvas, viewport, transform: [ratio, 0, 0, ratio, 0, 0] })
      text = new TextLayer({ textContentSource: extracted, container: layer, viewport })
      await Promise.all([rendering.promise, text.render()])
      if (disposed) return
      const items = extracted.items.flatMap((item) => 'str' in item ? [{
        str: item.str, transform: item.transform, width: item.width, height: item.height, hasEOL: item.hasEOL,
      }] : [])
      const map = normalize(items)
      const current: VisiblePage = {
        number, viewport, map, layer, nodes: text.textDivs,
        indexed: () => {
          indexed ??= json('/books/' + book.sha + '/pages/' + number, 'PUT', {
            version: PDF_VERSION, text: map.text, items,
            reverseMap: map.characters.map(({ first, last }) => first ? [first, last] : null),
          }).catch((failure: unknown) => {
            indexed = undefined
            throw failure
          })
          return indexed
        },
      }
      setScan(!map.text.trim())
      pages.set(number, current)
      setLoaded(current)
    }
    void render().catch(() => { if (!disposed) setError('这一页无法渲染') })
    return () => {
      disposed = true
      pages.delete(number)
      rendering?.cancel()
      text?.cancel()
    }
  }, [book.sha, pdf, number, zoom, rotation, pages])

  useEffect(() => {
    if (!loaded || !jump || !frame.current) {
      setHighlight([])
      return
    }
    const rects = relocate(loaded, jump.anchor)
    setHighlight(rects)
    const page = frame.current
    const animation = requestAnimationFrame(() => {
      if (rects.length) page.querySelector('.citation-rect')?.scrollIntoView({ block: 'center', inline: 'nearest' })
      else page.scrollIntoView({ block: 'start', inline: 'nearest' })
    })
    onLocate(rects.length ? '已定位到原句' : '已跳到原页，未能唯一定位原句')
    return () => cancelAnimationFrame(animation)
  }, [loaded, jump, onLocate])

  return <div className="page-block">
    <div className="page-caption">第 {number} 页 {scan && !error ? ' · 此页没有可选文字' : ''}</div>
    <article ref={frame} className="pdf-page" style={size} data-page={number} data-ready={loaded ? 'true' : undefined} aria-label={'第 ' + number + ' 页'}>
      <canvas ref={painted} aria-hidden="true" />
      <div ref={textLayer} className="textLayer" />
      {loaded && highlight.map((rect, index) =>
        <div key={index} className="citation-rect" style={projectRect(loaded.viewport, rect)} />
      )}
      {error && <p className="page-error">{error}</p>}
    </article>
  </div>
}

function projectRect(viewport: PageViewport, rect: Rect) {
  const [a, b, c, d] = viewport.convertToViewportRectangle(rect)
  return { left: Math.min(a, c), top: Math.min(b, d), width: Math.abs(c - a), height: Math.abs(d - b) }
}
