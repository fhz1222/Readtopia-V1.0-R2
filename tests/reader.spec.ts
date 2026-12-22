import { expect, test, type Page } from '../frontend/node_modules/@playwright/test/index.mjs'

const pageText = (page: Page, n: number) => page.locator('[data-page="' + n + '"][data-ready] .textLayer span')

async function openLibrary(page: Page) {
  await page.goto('/')
  await page.getByRole('button', { name: '书房', exact: true }).click()
}

async function mark(page: Page, from: { page: number; text: string; occurrence?: number; edge?: boolean },
    to = from) {
  await expect(pageText(page, from.page).filter({ hasText: from.text }).nth(from.occurrence ?? 0)).toBeAttached()
  await expect(pageText(page, to.page).filter({ hasText: to.text }).nth(to.occurrence ?? 0)).toBeAttached()
  await page.evaluate(({ from, to }) => {
    function endpoint(target: typeof from, end: boolean) {
      const items = [...document.querySelectorAll('[data-page="' + target.page + '"] .textLayer span')]
        .filter((item) => item.textContent?.includes(target.text))
      const node = items[target.occurrence ?? 0]?.firstChild as Text
      const offset = node.data.indexOf(target.text)
      return [node, target.edge ? (end ? node.length : 0) : offset + (end ? target.text.length : 0)] as const
    }
    const range = document.createRange()
    range.setStart(...endpoint(from, false))
    range.setEnd(...endpoint(to, true))
    window.getSelection()?.removeAllRanges()
    window.getSelection()?.addRange(range)
    range.startContainer.parentElement?.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }))
  }, { from, to })
  await expect(page.getByRole('button', { name: '解释选段' })).toBeEnabled()
}

async function ask(page: Page) {
  await page.getByRole('button', { name: '解释选段' }).click()
  await expect(page.getByRole('button', { name: /^原文 S1/ })).toBeVisible({
    timeout: process.env.READTOPIA_LIVE_TEST === '1' ? 130_000 : 8_000,
  })
}

test('Chinese PDF selection, zoom, rotation, citation and return', async ({ page }, info) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await openLibrary(page)
  await page.getByRole('button', { name: /湖畔水温观测/ }).click()
  const live = process.env.READTOPIA_LIVE_TEST === '1'
  const original = live ? '调查在六月的六个无雨日开展。' : '未记录风速。'
  await mark(page, { page: 1, text: original })
  await expect(page.locator('blockquote')).toContainText(original)
  await expect(page.locator('[data-page="1"] canvas')).toBeVisible()
  await page.screenshot({ path: info.outputPath('chinese-reader.png') })
  if (live) {
    await page.getByLabel('向麻薯提问').fill('原文说调查在几个无雨日开展？')
  }
  await ask(page)
  if (live) {
    await expect(page.getByText('麻薯的解释')).toBeVisible()
    await expect(page.locator('.answer')).toContainText(/[六6]/)
  } else {
    await expect(page.getByText('暂时无法使用本地模型。', { exact: false })).toBeVisible()
  }
  await page.getByRole('button', { name: '下一页' }).click()
  await page.getByRole('button', { name: /^原文 S1/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  if (live) await expect(page.getByText(/麻薯留下了爪印/)).toBeVisible()
  await expect(page.locator('[data-page="1"] .citation-rect')).toHaveCount(1)
  for (const operation of ['放大', '旋转 90 度']) {
    await page.getByRole('button', { name: operation }).click()
    await expect(page.locator('[data-page="1"] .citation-rect')).toHaveCount(1)
    await expect.poll(() => page.evaluate(() => {
      const hit = document.querySelector('[data-page="1"] .citation-rect')
      if (!hit?.parentElement) return false
      const hi = hit.getBoundingClientRect()
      const doc = hit.parentElement.getBoundingClientRect()
      return hi.width > 0 && hi.height > 0 && hi.left >= doc.left - 1 && hi.top >= doc.top - 1 &&
        hi.bottom <= doc.bottom + 1 && hi.right <= doc.right + 1
    })).toBe(true)
  }
  await page.getByRole('button', { name: '返回阅读位置' }).click()
  await expect(page.getByRole('spinbutton', { name: '页码' })).toHaveValue('2')
  if (live) {
    await page.getByRole('button', { name: '上一页' }).click()
    await mark(page, { page: 1, text: original })
    await page.getByLabel('向麻薯提问').fill('第二天的平均风速是多少？')
    await page.getByRole('button', { name: '解释选段' }).click()
    await expect(page.getByText('当前材料不足。', { exact: true })).toBeVisible({ timeout: 30_000 })
    await expect(page.getByRole('button', { name: /^原文 S1/ })).toHaveCount(0)
  }
  expect(errors).toEqual([])
})

test('English double column duplicate and cross-page citation', async ({ page }, info) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Offline fallback regression')
  await openLibrary(page)
  await page.getByRole('button', { name: /Trail Sensor Pilot/ }).click()
  await mark(page, { page: 1, text: 'Rainfall was not logged.', occurrence: 1 })
  await page.screenshot({ path: info.outputPath('english-reader.png') })
  await ask(page)
  await page.getByRole('button', { name: /^原文 S1/ }).click()
  const rect = await page.locator('[data-page="1"] .citation-rect').boundingBox()
  const left = await page.locator('[data-page="1"]').boundingBox()
  expect(rect!.x).toBeGreaterThan(left!.x + left!.width / 2)
  await mark(page, { page: 1, text: 'rate.', edge: true }, { page: 2, text: 'Quality control', edge: true })
  await ask(page)
  await page.getByRole('button', { name: /^原文 S2/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  await expect(page.locator('[data-page="2"] .citation-rect').first()).toBeVisible()
})

test('UTF-8 selection preserves Unicode code-point offsets', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Offline fallback regression')
  await openLibrary(page)
  await page.getByRole('button', { name: /露台阅读札记/ }).click()
  const original = page.locator('.txt-page')
  await expect(original).toContainText('☕')
  await original.evaluate((node) => {
    const text = node.firstChild as Text
    const last = text.data.lastIndexOf('先读原文。')
    const range = document.createRange()
    range.setStart(text, last)
    range.setEnd(text, last + '先读原文。'.length)
    window.getSelection()?.removeAllRanges()
    window.getSelection()?.addRange(range)
    node.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }))
  })
  await ask(page)
  await page.getByRole('button', { name: /^原文 S1/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe('先读原文。')
  await page.getByRole('button', { name: '返回阅读位置' }).click()
  await page.getByRole('button', { name: '家园', exact: true }).click()
  await page.getByRole('button', { name: '查看来信' }).click()
  await page.locator('.home-choices section').filter({ hasText: '先读原文。' })
    .getByRole('button', { name: '阅读原文' }).click()
  await expect(page.getByText(/小蓝留下了一枚羽毛/)).toBeVisible()
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe('先读原文。')
})

test('five source positions in each PDF', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Offline citation regression')
  await openLibrary(page)
  const samples = [
    { label: /湖畔水温观测/, positions: [
      { page: 1, text: '六个无雨日' }, { page: 1, text: '水面下十厘米' },
      { page: 1, text: '三次读数的中位数' }, { page: 2, text: '未记录风速。' },
      { page: 2, text: '去离子' },
    ] },
    { label: /Trail Sensor Pilot/, positions: [
      { page: 1, text: 'timestamps in UTC' }, { page: 1, text: '96 of 100' },
      { page: 1, text: 'Rainfall was not logged.', occurrence: 1 }, { page: 2, text: 'twenty-three minutes' },
      { page: 2, text: 'two seconds.' },
    ] },
  ]
  for (const sample of samples) {
    await page.getByRole('button', { name: sample.label }).click()
    const pageNumber = page.getByRole('spinbutton', { name: '页码' })
    await expect(pageNumber).toBeVisible()
    await pageNumber.fill('1')
    for (const position of sample.positions) {
      await mark(page, position)
      const submitted = page.waitForRequest((request) => request.url().endsWith('/api/chat/stream'))
      await ask(page)
      expect((await submitted).postDataJSON().selection[0]).toMatchObject({ page: position.page, quote: position.text })
      await page.getByRole('button', { name: /^原文 S1/ }).click()
      await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
      await expect(page.locator('[data-page="' + position.page + '"] .citation-rect').first()).toBeVisible()
    }
  }
})

test('bookshelf deduplicates and restores progress after reload', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Library regression')
  await openLibrary(page)
  await page.getByRole('button', { name: /湖畔水温观测/ }).click()
  const number = page.getByRole('spinbutton', { name: '页码' })
  await expect(number).toBeVisible()
  const saved = page.waitForResponse(response => response.url().endsWith('/progress') &&
    response.request().postDataJSON().page === 2 && response.ok())
  await number.fill('2')
  await saved
  await page.reload()
  await page.getByRole('button', { name: '书房', exact: true }).click()
  await page.getByRole('textbox', { name: '搜索书架' }).fill('lake-report')
  const entry = page.getByRole('button', { name: 'lake-report-zh.pdf', exact: true })
  await expect(entry).toHaveCount(1)
  await entry.click()
  await expect(number).toHaveValue('2')
  const firstPageSaved = page.waitForResponse(r => r.url().endsWith('/progress') &&
    r.request().postDataJSON().page === 1 && r.ok())
  await number.fill('1')
  await firstPageSaved
  await page.getByRole('button', { name: '家园', exact: true }).click()
  await page.getByRole('button', { name: '继续阅读', exact: true }).click()
  await expect(number).toHaveValue('1')
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.getByText('鹿苔已放下缎带书签', { exact: true })).toBeVisible()
})

test('whole-document stream scopes PDF pages and allows stopping and retrying', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Stream control regression')
  await openLibrary(page)
  await page.getByRole('button', { name: /Trail Sensor Pilot/ }).click()
  await expect(page.getByRole('spinbutton', { name: '页码' })).toBeVisible()
  await page.getByRole('combobox', { name: /检索范围/ }).selectOption('book')
  await page.getByLabel('向麻薯提问').fill('Which time standard did both devices use?')
  let release: () => void = () => {}
  const pause = new Promise<void>(resolve => { release = resolve })
  let firstAttempt = true
  await page.route('**/api/chat/stream', async route => {
    expect(route.request().postDataJSON()).toMatchObject({ through_page: 2, selection: [] })
    if (firstAttempt) {
      firstAttempt = false
      await pause
      await route.abort().catch(() => {})
    } else await route.continue()
  })
  const initial = page.waitForRequest('**/api/chat/stream')
  await page.getByRole('button', { name: '询问当前文档' }).click()
  await initial
  await page.getByRole('button', { name: '停止', exact: true }).click()
  release()
  await expect(page.getByRole('alert')).toContainText('已停止')
  await page.getByRole('button', { name: '重试' }).click()
  await expect(page.getByRole('button', { name: /^原文 S1/ })).toBeVisible({ timeout: 20_000 })
  await page.getByRole('button', { name: /^原文 S1/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
})

test('real model streams a whole-document answer with a clickable source', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST !== '1', 'Requires local Ollama')
  await openLibrary(page)
  await page.getByRole('button', { name: /Trail Sensor Pilot/ }).click()
  await page.getByRole('combobox', { name: /检索范围/ }).selectOption('book')
  await page.getByLabel('向麻薯提问').fill('Which time standard did the two trail counters use?')
  await page.getByRole('button', { name: '询问当前文档' }).click()
  await expect(page.locator('.answer')).toContainText('UTC', { timeout: 130_000 })
  await page.getByRole('button', { name: /^原文 S1/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
})
