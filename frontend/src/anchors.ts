export const PDF_VERSION = 'pdfjs-5.4.624-n1'
export const TXT_VERSION = 'txt-raw-v1'
const CONTEXT = 48

export type TextItem = {
  str: string
  transform: number[]
  width: number
  height: number
  hasEOL: boolean
}
export type Point = [number, number]
export type Rect = [number, number, number, number]
export type Anchor = {
  sha: string
  version: string
  page: number | null
  start: number
  end: number
  quote: string
  before: string
  after: string
  first: Point | null
  last: Point | null
  rects: Rect[]
}
export type Character = { value: string; first?: Point; last?: Point }
export type TextMap = { characters: Character[]; text: string }
const han = /\p{Script=Han}/u
const whitespace = /\s/u

export function normalize(items: TextItem[]): TextMap {
  const characters: Character[] = []
  let previous: TextItem | undefined
  let pending = ''
  for (const [index, item] of items.entries()) {
    if (!item.str.trim()) {
      if (item.str || item.hasEOL) pending = ' '
      continue
    }
    if (previous) {
      const rise = item.transform[5] - previous.transform[5]
      const gap = item.transform[4] - (previous.transform[4] + previous.width)
      const height = Math.max(Math.min(previous.height || item.height, item.height || previous.height), 1)
      if (rise > height * 1.15 || rise < -height * 1.7) pending = '\n\n'
      else if (previous.hasEOL || Math.abs(rise) > height * 0.45 || gap > height * 0.22) pending = ' '
    }
    let offset = 0
    for (const value of item.str) {
      if (whitespace.test(value)) {
        pending ||= ' '
      } else {
        const last = characters.at(-1)?.value ?? ''
        if (characters.length && pending && (pending !== ' ' || !(han.test(last) && han.test(value)))) {
          for (const separator of pending) characters.push({ value: separator })
        }
        pending = ''
        characters.push({ value, first: [index, offset], last: [index, offset + value.length] })
      }
      offset += value.length
    }
    previous = item
  }
  return { characters, text: characters.map(({ value }) => value).join('') }
}

export function interval(chars: string[], from: number, to: number) {
  return {
    start: from,
    end: to,
    quote: chars.slice(from, to).join(''),
    before: chars.slice(Math.max(0, from - CONTEXT), from).join(''),
    after: chars.slice(to, to + CONTEXT).join(''),
  }
}

export function resolve(map: TextMap, anchor: Anchor): [number, number] | undefined {
  const chars = map.characters.map(({ value }) => value)
  const agrees = (start: number, end: number) => {
    const candidate = interval(chars, start, end)
    return candidate.quote === anchor.quote && candidate.before === anchor.before && candidate.after === anchor.after
  }
  if (anchor.version === PDF_VERSION && anchor.first && anchor.last) {
    const first = anchor.first
    const last = anchor.last
    const start = map.characters.findIndex(({ first: point }) => point?.[0] === first[0] && point?.[1] === first[1])
    const lastIndex = map.characters.findIndex(({ last: point }) => point?.[0] === last[0] && point?.[1] === last[1])
    if (start >= 0 && lastIndex >= start && agrees(start, lastIndex + 1)) return [start, lastIndex + 1]
  }
  const matches: [number, number][] = []
  const contextual: [number, number][] = []
  const length = [...anchor.quote].length
  let raw = map.text.indexOf(anchor.quote)
  let priorRaw = 0
  let codePoints = 0
  while (raw >= 0) {
    codePoints += [...map.text.slice(priorRaw, raw)].length
    const candidate: [number, number] = [codePoints, codePoints + length]
    matches.push(candidate)
    if (agrees(...candidate)) contextual.push(candidate)
    priorRaw = raw
    raw = map.text.indexOf(anchor.quote, raw + ([...anchor.quote][0]?.length ?? 1))
  }
  if (matches.length === 1) return matches[0]
  return contextual.length === 1 ? contextual[0] : undefined
}
