import { cp, mkdir } from 'node:fs/promises'

await mkdir('dist/pdfjs', { recursive: true })
for (const directory of ['cmaps', 'standard_fonts', 'wasm', 'iccs']) {
  await cp('node_modules/pdfjs-dist/' + directory, 'dist/pdfjs/' + directory, { recursive: true })
}
