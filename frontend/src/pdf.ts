import { getDocument, GlobalWorkerOptions, type PDFPageProxy } from 'pdfjs-dist'
import { normalize, PDF_VERSION } from './anchors'
import { json } from './api'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = worker

export async function extractPage(page: PDFPageProxy) {
  const extracted = await page.getTextContent({ disableNormalization: true })
  const items = extracted.items.flatMap((item) => 'str' in item ? [{
    str: item.str, transform: item.transform, width: item.width, height: item.height, hasEOL: item.hasEOL,
  }] : [])
  const map = normalize(items)
  return { extracted, map, payload: {
    version: PDF_VERSION, text: map.text, items,
    reverseMap: map.characters.map(({ first, last }) => first ? [first, last] : null),
  } }
}

export async function indexRange(sha: string, pdf: Awaited<ReturnType<typeof loadPdf>['promise']>, last: number,
  signal: AbortSignal, report: (message: string) => void) {
  const indexed = new Set(await json<number[]>('/books/' + sha + '/pages', 'GET', undefined, signal))
  for (let number = 1; number <= last; number++) {
    signal.throwIfAborted()
    if (indexed.has(number)) continue
    report('正在索引第 ' + number + ' / ' + last + ' 页')
    const { payload } = await extractPage(await pdf.getPage(number))
    await json('/books/' + sha + '/pages/' + number, 'PUT', payload, signal)
  }
}

export function loadPdf(data: Uint8Array) {
  return getDocument({
    data,
    cMapUrl: '/pdfjs/cmaps/',
    cMapPacked: true,
    standardFontDataUrl: '/pdfjs/standard_fonts/',
    wasmUrl: '/pdfjs/wasm/',
    iccUrl: '/pdfjs/iccs/',
    isEvalSupported: false,
    stopAtErrors: true,
  })
}

export function pdfError(error: unknown): string {
  if (error instanceof Error && error.name === 'PasswordException') return '这是加密 PDF，当前阅读台无法打开。'
  return 'PDF 无法读取，文件可能已损坏。'
}
