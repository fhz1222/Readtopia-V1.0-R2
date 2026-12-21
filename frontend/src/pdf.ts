import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = worker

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
