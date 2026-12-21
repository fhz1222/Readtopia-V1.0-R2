import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'
import { getDocument, version } from 'pdfjs-dist/legacy/build/pdf.mjs'
import { normalize, PDF_VERSION } from '../src/anchors.ts'

const [filename, output] = process.argv.slice(2)
if (!filename || !output) throw new Error('Usage: npm run export:fixtures -- input.pdf output.json')
if (!PDF_VERSION.startsWith('pdfjs-' + version + '-')) throw new Error('PDF.js normalization version must match the parser')
const local = (folder) => fileURLToPath(new URL('../node_modules/pdfjs-dist/' + folder + '/', import.meta.url)).replaceAll('\\', '/')
const input = readFileSync(filename)
const sha = createHash('sha256').update(input).digest('hex')
const pdf = await getDocument({
  data: Uint8Array.from(input),
  cMapUrl: local('cmaps'), cMapPacked: true, standardFontDataUrl: local('standard_fonts'),
  iccUrl: local('iccs'), wasmUrl: local('wasm'), isEvalSupported: false, useSystemFonts: false,
}).promise
try {
  const pages = []
  for (let number = 1; number <= pdf.numPages; number++) {
    const page = await pdf.getPage(number)
    const content = await page.getTextContent({ disableNormalization: true })
    const items = content.items.filter((item) => 'str' in item)
    const map = normalize(items)
    pages.push({ page: number, text: map.text, items, reverseMap: map.characters.map(({ first, last }) => first ? [first, last] : null) })
  }
  writeFileSync(output, JSON.stringify({ sha, version: PDF_VERSION, pages }, null, 2) + '\n')
} finally {
  await pdf.destroy()
}
