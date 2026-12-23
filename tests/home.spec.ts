import { execFileSync } from 'node:child_process'
import { relative, resolve } from 'node:path'
import { expect, test } from '../frontend/node_modules/@playwright/test/index.mjs'

const adjust = String.raw`
import sys, time
from pathlib import Path
from uuid import uuid4
from backend.app.db import open_database
from backend.app.documents import find_book
from backend.app.game import Game, Reading, save, state_from
directory, mode = Path(sys.argv[1]), sys.argv[2]
assert directory.parent == Path('.local').resolve() and directory.name.startswith('e2e-')
engine = open_database(directory)
if mode == 'read':
    sha = sys.argv[3]
    with engine.connect() as connection:
        find_book(connection, sha)
    clock = [time.time()+25]
    game = Game(engine, lambda: clock[0])
    tab = uuid4()
    for i in range(31):
        game.reading(Reading(sha=sha, tab=tab, active=True, active_until=180))
        clock[0] += 10
    game.reading(Reading(sha=sha, tab=tab, active=False, active_until=0))
else:
    with engine.begin() as connection:
        state = state_from(connection)
        assert state['plots'][0]['crop'] == 'sunflower'
        state['plots'][0]['matures'] = time.time()-1
        save(connection,state)
`

test('home to reading reward, sunflower harvest and duck encounter', async ({ page }, info) => {
  test.skip(process.env.READTOPIA_LIVE_TEST === '1', 'Uses the independent offline app')
  const data = String(info.config.metadata.testData)
  const root = resolve(data, '..', '..')
  const python = resolve(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
  expect(relative(resolve(root, '.local'), data)).toMatch(/^e2e-\d+$/)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '湖畔露台' })).toBeVisible()
  await expect(page.getByRole('button', { name: '查看麻薯档案' })).toBeVisible()
  await page.screenshot({ path: info.outputPath('terrace.png') })
  await page.getByRole('button', { name: '书房', exact: true }).click()
  const opened = page.waitForResponse(r => r.url().endsWith('/api/books') && r.request().method() === 'POST')
  await page.getByRole('button', { name: /露台阅读札记/ }).click()
  const book = await (await opened).json()
  await expect(page.locator('.txt-page')).toBeVisible()
  execFileSync(python, ['-c', adjust, data, 'read', book.sha], { cwd: root })
  await page.getByRole('button', { name: '家园', exact: true }).click()
  await expect(page.locator('.sun-wallet')).toContainText('15 阳光')
  await page.getByRole('button', { name: '查看来信' }).click()
  await expect(page.getByRole('heading', { name: '信箱还是空的' })).toBeVisible()
  await page.getByRole('button', { name: '书房', exact: true }).click()
  const excerpt = '结论有没有明确的适用范围？'
  await page.locator('.txt-page').evaluate((node, quote) => {
    const text = node.firstChild as Text
    const start = text.data.indexOf(quote)
    const range = document.createRange()
    range.setStart(text, start)
    range.setEnd(text, start + quote.length)
    window.getSelection()?.removeAllRanges()
    window.getSelection()?.addRange(range)
    node.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }))
  }, excerpt)
  await expect(page.locator('.connection')).toContainText('离线阅读')
  await page.getByRole('button', { name: '用选段出题' }).click()
  await page.getByRole('button', { name: '让麻薯出理解题' }).click()
  await expect(page.getByText('本地模型离线，已保存的题目可以继续做。')).toBeVisible()
  await page.getByRole('button', { name: '去书房选段' }).click()
  await page.getByRole('button', { name: '种进知识花园' }).click()
  await expect(page.getByText('已种进知识花园 · 获得 2 阳光')).toBeVisible()
  await page.getByRole('button', { name: '家园', exact: true }).click()
  await page.getByRole('button', { name: '查看来信' }).click()
  const letter = page.locator('.home-choices section').filter({ hasText: excerpt })
  await letter.getByRole('button', { name: '种进花园' }).click()
  await expect(page.getByText('这段原文已在知识花园')).toBeVisible()
  await letter.getByRole('button', { name: '阅读原文' }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe(excerpt)
  await page.getByRole('button', { name: '返回小蓝的来信' }).click()
  await expect(letter).toBeFocused()
  await expect(letter.getByText('已读', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '知识花园', exact: true }).click()
  const card = page.locator('.knowledge-card').filter({ hasText: 'reading-note.txt' })
  await expect(card.getByRole('button', { name: '记得', exact: true })).toBeDisabled()
  await card.getByRole('button', { name: '添加笔记' }).click()
  await card.getByRole('textbox', { name: '笔记' }).fill('先找结论，再看适用范围。')
  await card.getByRole('button', { name: '保存笔记' }).click()
  await expect(card.getByText('先找结论，再看适用范围。')).toBeVisible()
  await card.getByRole('button', { name: '查看收藏原文' }).click()
  await expect(card.locator('blockquote')).toHaveText(excerpt)
  await card.getByRole('button', { name: '阅读原文' }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '返回知识花园' }).click()
  await expect(card).toBeFocused()
  await card.getByRole('button', { name: '记得', exact: true }).click()
  await expect(page.getByText(/下次回顾 .* 获得 3 阳光/)).toBeVisible()
  await expect(card.getByText('🌿 幼苗')).toBeVisible()
  await expect(page.locator('.sun-wallet')).toContainText('20 阳光')
  await page.screenshot({ path: info.outputPath('knowledge.png') })
  await page.getByRole('button', { name: '菜园', exact: true }).click()
  await expect(page.locator('.plot')).toHaveCount(6)
  await page.getByRole('button', { name: '播种第 1 块' }).click()
  await page.getByRole('button', { name: '向日葵 · 1 颗' }).click()
  await expect(page.locator('.plot').first()).toContainText('后成熟')
  await page.screenshot({ path: info.outputPath('garden.png') })
  execFileSync(python, ['-c', adjust, data, 'mature'], { cwd: root })
  await page.reload()
  await page.getByRole('button', { name: '菜园', exact: true }).click()
  await page.getByRole('button', { name: '收获第 1 块向日葵' }).click()
  await expect(page.locator('.home-notice')).toContainText('遇见了蛋黄')
  await expect(page.locator('.sun-wallet')).toContainText('30 阳光')
  await page.getByRole('button', { name: '图鉴', exact: true }).click()
  await expect(page.locator('.animal-tile')).toHaveCount(8)
  await page.getByRole('button', { name: /蛋黄 初见/ }).click()
  await page.getByRole('button', { name: '点一下水盆' }).click()
  await expect(page.locator('.bond-row')).toContainText('2 / 100')
  await page.getByRole('button', { name: '摸摸头' }).click()
  await expect(page.locator('.bond-row')).toContainText('3 / 100')
  await page.getByRole('button', { name: '摸摸头' }).click()
  await expect(page.locator('.bond-row')).toContainText('3 / 100')
  await page.screenshot({ path: info.outputPath('animals.png') })
})

test('Ollama saves separate practice questions with links to original evidence', async ({ page }) => {
  test.skip(process.env.READTOPIA_LIVE_TEST !== '1', 'Requires local Ollama')
  const earlier = '因为暴雨使一楼进水，林舟担心箱子里的手稿被泡坏。'
  const selected = '林舟决定把装手稿的箱子搬到二楼。'
  const unread = '第二天，林舟才发现箱子里藏着一把铜钥匙。'
  await page.goto('/')
  await page.getByRole('button', { name: '书房', exact: true }).click()
  await page.locator('input[type=file]').setInputFiles({
    name: '手稿.txt', mimeType: 'text/plain', buffer: Buffer.from([earlier, selected, unread].join('\n\n')),
  })
  const original = page.locator('.txt-page')
  await expect(original).toContainText(selected)
  await original.evaluate((node, quote) => {
    const text = node.firstChild as Text
    const start = text.data.indexOf(quote)
    const range = document.createRange()
    range.setStart(text, start)
    range.setEnd(text, start + quote.length)
    window.getSelection()?.removeAllRanges()
    window.getSelection()?.addRange(range)
    node.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }))
  }, selected)
  await page.getByRole('button', { name: '用选段出题' }).click()
  await expect(page.getByRole('heading', { name: '理解练习' })).toBeVisible()
  await page.getByRole('button', { name: '让麻薯出理解题' }).click()
  const questions = page.locator('[id^=practice-question-]')
  const card = questions.first()
  await expect(card.getByText(/为什么|为何|什么原因|出于什么/)).toBeVisible({ timeout: 120_000 })
  await card.getByRole('button', { name: '揭晓答案' }).click()
  const evidence = card.locator('.quiz-evidence blockquote').filter({ hasText: earlier })
  await expect(evidence).toBeVisible()
  await expect(card).not.toContainText(unread)
  await evidence.getByRole('button', { name: /定位原文/ }).click()
  await expect(page.getByText('已定位到原句', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe(earlier)
  await page.getByRole('button', { name: '返回理解练习' }).click()
  await expect(card).toBeFocused()
  await card.getByRole('button', { name: '再出一道' }).click()
  await expect(questions).toHaveCount(2, { timeout: 120_000 })
  await page.getByRole('button', { name: '知识花园', exact: true }).click()
  await expect(page.getByRole('heading', { name: '花园里还没有收藏' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: '理解练习', exact: true }).click()
  await expect(questions).toHaveCount(2)
  await expect(questions.last().getByText(/为什么|为何|什么原因|出于什么/)).toBeVisible()
})
