import type { PageViewport } from 'pdfjs-dist'
import { interval, PDF_VERSION, resolve, TXT_VERSION, type Anchor, type Point, type Rect, type TextMap } from './anchors'

export type VisiblePage = {
  number: number
  map: TextMap
  layer: HTMLElement
  nodes: HTMLElement[]
  viewport: PageViewport
  indexed: () => Promise<unknown>
}

function compare(a: Point, b: Point) {
  return a[0] - b[0] || a[1] - b[1]
}

function rangeFor(page: VisiblePage, first: Point, last: Point) {
  const start = page.nodes[first[0]]?.firstChild
  const end = page.nodes[last[0]]?.firstChild
  if (!(start instanceof Text) || !(end instanceof Text) || !start.isConnected || !end.isConnected) return
  const range = document.createRange()
  range.setStart(start, first[1])
  range.setEnd(end, last[1])
  return range
}

function pdfRects(page: VisiblePage, range: Range): Rect[] {
  const origin = page.layer.parentElement!.getBoundingClientRect()
  return [...range.getClientRects()].filter((rect) => rect.width > 0 && rect.height > 0).map((rect) => {
    const [x1, y1] = page.viewport.convertToPdfPoint(rect.left - origin.left, rect.top - origin.top)
    const [x2, y2] = page.viewport.convertToPdfPoint(rect.right - origin.left, rect.bottom - origin.top)
    return [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)]
  })
}

export function readPdfSelection(sha: string, selection: Range, pages: VisiblePage[]) {
  const result: Anchor[] = []
  for (const page of pages) {
    if (!selection.intersectsNode(page.layer)) continue
    let first: Point | undefined
    let last: Point | undefined
    for (const [index, element] of page.nodes.entries()) {
      const node = element.firstChild
      if (!(node instanceof Text) || !node.isConnected || !selection.intersectsNode(node)) continue
      const start = selection.startContainer === node ? selection.startOffset : 0
      const end = selection.endContainer === node ? selection.endOffset : node.length
      if (end > start) {
        first ??= [index, start]
        last = [index, end]
      }
    }
    if (!first || !last) continue
    const characters = page.map.characters
    const start = characters.findIndex((character) => character.last && compare(character.last, first!) > 0)
    const right = characters.findLastIndex((character) => character.first && compare(character.first, last!) < 0)
    if (start < 0 || right < start) continue
    const mappedFirst = characters[start].first!
    const mappedLast = characters[right].last!
    const range = rangeFor(page, mappedFirst, mappedLast)
    if (!range) continue
    result.push({
      ...interval(characters.map(({ value }) => value), start, right + 1),
      sha, version: PDF_VERSION, page: page.number,
      first: mappedFirst, last: mappedLast, rects: pdfRects(page, range),
    })
  }
  return result
}

export function relocate(page: VisiblePage, anchor: Anchor) {
  const interval = resolve(page.map, anchor)
  if (!interval) return []
  const first = page.map.characters[interval[0]].first
  const last = page.map.characters[interval[1] - 1].last
  if (!first || !last) return []
  const range = rangeFor(page, first, last)
  return range ? pdfRects(page, range) : []
}

export function readTxtSelection(sha: string, node: HTMLElement, raw: string, range: Range): Anchor[] {
  if (range.startContainer !== node.firstChild || range.endContainer !== node.firstChild) return []
  const chars = [...raw]
  const start = [...raw.slice(0, range.startOffset)].length
  const end = [...raw.slice(0, range.endOffset)].length
  if (start >= end) return []
  return [{ ...interval(chars, start, end), sha, version: TXT_VERSION, page: null, first: null, last: null, rects: [] }]
}

export function visibleTxtEnd(node: HTMLElement, raw: string, bottom: number) {
  const text = node.firstChild
  if (!(text instanceof Text)) return 0
  const range = document.createRange()
  let low = 0
  let high = raw.length
  while (low < high) {
    const mid = Math.floor((low + high) / 2)
    range.setStart(text, mid)
    range.setEnd(text, mid + 1)
    if (range.getBoundingClientRect().top < bottom) low = mid + 1
    else high = mid
  }
  if (low < raw.length && /[\uDC00-\uDFFF]/.test(raw[low])) low--
  return [...raw.slice(0, low)].length
}
