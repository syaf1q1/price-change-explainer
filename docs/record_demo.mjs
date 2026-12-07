// Records the Scenario 1 demo video (README). Needs Node.js with Playwright (for example run from a folder where
// `npm i -D @playwright/test` was done) and this repository's .venv:
//   node docs/record_demo.mjs <output.webm>
// It starts the real program with an empty settings folder and the full course data, and walks through it with
// captions on screen. The first-run pop-up is shown from a run WITHOUT a key, so no part of the key can appear.
// One AI call (about US$0.01). DEMO_PACE stretches the pauses (default 1.45).
import { chromium } from '@playwright/test'
import { spawn, execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, existsSync, readdirSync, renameSync, rmSync } from 'node:fs'
import { tmpdir, homedir } from 'node:os'
import { join, resolve } from 'node:path'

const repo = process.env.PCE_REPO ? resolve(process.env.PCE_REPO) : resolve('.')
const outFile = resolve(process.argv[2] ?? 'demo.webm')
const envFile = join(repo, '.env')
const key = process.env.LLM_API_KEY || (existsSync(envFile) ? readFileSync(envFile, 'utf8').match(/^LLM_API_KEY=([^\s#]*)/m)?.[1] : '') || ''
if (!key) throw new Error('Put LLM_API_KEY in .env first')
const exportsDir = resolve(repo, '..', 'Capstone1_student', 'exports')
const companyDir = resolve(repo, '..', 'Capstone1_student', 'company_files')
const python = join(repo, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const port = 8799
const base = `http://127.0.0.1:${port}`
const appdata = mkdtempSync(join(tmpdir(), 'pce-demo-'))
const serve = extra => spawn(python, ['-m', 'pce', 'serve', '--port', String(port), '--no-browser'], {
  cwd: appdata, // not the repo: the program also reads a .env in its working folder
  env: { ...process.env, PYTHONPATH: join(repo, 'src'), APPDATA: appdata, PCE_LOG_DIR: join(appdata, 'logs'), LLM_API_KEY: '', LLM_MODEL: 'gpt-4.1-mini',
    PCE_EXPORTS_DIR: '', PCE_COMPANY_DIR: '', PCE_USE_SAMPLE: '0', ...extra },
  stdio: 'ignore',
})
const stopped = c => new Promise(r => { if (c.exitCode !== null) return r(); c.once('exit', r); c.kill() })
const PACE = Number(process.env.DEMO_PACE || 1.45)
const raw = ms => new Promise(r => setTimeout(r, ms))
const sleep = ms => raw(ms * PACE)
const up = async () => { for (let i = 0; i < 150; i++) { try { if ((await fetch(base + '/api/health')).status < 500) return } catch { /* starting */ } await raw(300) } throw new Error('server did not start') }

const videoDir = mkdtempSync(join(tmpdir(), 'pce-video-'))
const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || undefined })
const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: videoDir, size: { width: 1280, height: 720 } } })
await ctx.addInitScript(() => {
  const draw = () => {
    if (!document.body) return
    const t = sessionStorage.getItem('demo-cap') || ''
    let el = document.getElementById('demo-cap')
    if (!el) {
      el = document.createElement('div')
      el.id = 'demo-cap'
      Object.assign(el.style, { position: 'fixed', left: '50%', bottom: '18px', transform: 'translateX(-50%)', maxWidth: '1100px', zIndex: '9999',
        background: 'rgba(8,22,45,.92)', color: '#fff', font: '600 20px/1.35 "Segoe UI",system-ui,sans-serif', padding: '12px 22px',
        borderRadius: '12px', boxShadow: '0 6px 24px rgba(0,0,0,.3)', textAlign: 'center', pointerEvents: 'none' })
      document.body.appendChild(el)
    }
    if (el.textContent !== t) el.textContent = t
    el.style.display = t ? 'block' : 'none'
  }
  setInterval(draw, 200)
  document.addEventListener('DOMContentLoaded', draw)
})
const p = await ctx.newPage()
const t0 = Date.now()
let firstCap = 0
async function cap(text, ms = 0) {
  if (!firstCap) firstCap = (Date.now() - t0) / 1000
  for (let i = 0; i < 5; i++) {
    try { await p.evaluate(t => sessionStorage.setItem('demo-cap', t), text); break }
    catch { await raw(300) }
  }
  await raw(250)
  if (ms) await sleep(ms)
}
async function scrollTo(locator) { await locator.evaluate(e => e.scrollIntoView({ behavior: 'smooth', block: 'center' })); await sleep(900) }
async function scrollBy(px, steps = 6) { for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, px / steps); await raw(120) } await sleep(400) }

let child = serve({})
try {
  // 1. first-run pop-up, no key on this run
  await up()
  await p.goto(base + '/setup')
  await cap('Price Change Explainer (Scenario 1): the company keeps working as today, and this tool finds why a product\'s cost changed', 5500)
  await cap('First run: the user pastes their own AI key (Test key checks it) and points to the SAP export folder and the company\'s Excel folder', 1500)
  await p.locator('#exports').fill(exportsDir)
  await sleep(500)
  await p.locator('#company').fill(companyDir)
  await sleep(500)
  await p.locator('#btn-check').click()
  await p.waitForFunction(() => (document.getElementById('folder-result')?.textContent || '').trim().length > 5, null, { timeout: 30_000 })
  await scrollTo(p.locator('#folder-result'))
  await cap('The files are only read, never changed. The program never connects to the SAP database', 4000)
  await stopped(child)

  // 2. the same program with the key and the folders set (off screen)
  child = serve({ LLM_API_KEY: key, PCE_EXPORTS_DIR: exportsDir, PCE_COMPANY_DIR: companyDir })
  await up()
  await p.goto(base + '/')
  await p.waitForLoadState('networkidle').catch(() => {})
  await cap('Every product: last year\'s BOM sheet against SAP\'s costed BOM today, cleaned from the messy exports and Excel files', 5000)
  await scrollBy(300)
  await cap('Prices per 1, 100 or 1000, foreign currencies and SAP\'s number formats are all converted in code, never by the AI', 4000)
  await scrollBy(-300, 3)
  await p.getByRole('link', { name: /data problems flagged/ }).click()
  await p.waitForLoadState('networkidle').catch(() => {})
  await cap('Messy data is flagged, not hidden: unreadable dates, Excel and SAP prices that disagree, unknown suppliers', 4500)
  await scrollBy(400)
  await sleep(1500)
  await p.goto(base + '/')
  await p.waitForLoadState('networkidle').catch(() => {})

  // 3. one product and the AI answer
  await cap('Procurement asks: why did the rice cooker cost more?', 1500)
  await p.getByRole('link', { name: '200001', exact: true }).click()
  await p.waitForURL(/product\/200001/)
  await cap('The program\'s answer appears at once. The AI is then asked to group the remarks into themes; the numbers stay the program\'s', 0)
  await p.locator('.answer.mode-ai').waitFor({ timeout: 75_000 })
  await sleep(800)
  await scrollTo(p.locator('#ans-h'))
  await cap('The AI answer is checked against the data: every remark it cites must exist and belong to that item', 5000)
  await scrollBy(320)
  await cap('By theme, with the money per theme calculated in code and the remark ids behind each theme', 4500)
  const unexplained = p.locator('ul.unexplained')
  if (await unexplained.count()) {
    await scrollTo(unexplained)
    await cap('Part of the change has no usable remark: blank or vague remarks give "no reason recorded". The AI may not guess a reason', 5000)
  }
  const flagged = p.locator('tr:not(.q-ok) .flag').first()
  if (await flagged.count()) {
    await scrollTo(flagged)
    await cap('Hard case: a remark that is blank, vague, for another item or against the price direction is flagged here and not used as a reason', 5000)
  }
  const quotes = p.locator('.answer table.grid.compact').nth(1)
  if (await quotes.count()) {
    await scrollTo(quotes)
    await cap('Each reason quotes the supplier\'s own words and where they come from: file, sheet and row', 5000)
  }
  await cap('Runs on Windows from an installer. Your key, your data, nothing changed in SAP. Numbers come from the program, not the AI', 4500)
} finally {
  await stopped(child)
  await ctx.close()
  await browser.close()
  rmSync(appdata, { recursive: true, force: true })
}

// smaller VP9 WebM (plays in a GitHub README), blank start cut, with Playwright's own ffmpeg
const rec = readdirSync(videoDir).find(f => f.endsWith('.webm'))
const pwDir = join(process.env.LOCALAPPDATA || join(homedir(), '.cache'), 'ms-playwright')
const ffDir = readdirSync(pwDir).filter(d => d.startsWith('ffmpeg-')).sort().at(-1)
const ffmpeg = join(pwDir, ffDir, process.platform === 'win32' ? 'ffmpeg-win64.exe' : 'ffmpeg-linux')
execFileSync(ffmpeg, ['-y', '-loglevel', 'error', '-ss', Math.max(0, firstCap - 0.2).toFixed(2), '-i', join(videoDir, rec), '-r', '15', '-c:v', 'libvpx-vp9', '-crf', '38', '-b:v', '0', '-deadline', 'good', '-cpu-used', '4', '-row-mt', '1', '-an', outFile + '.tmp.webm'])
renameSync(outFile + '.tmp.webm', outFile)
rmSync(videoDir, { recursive: true, force: true })
console.log(outFile)
