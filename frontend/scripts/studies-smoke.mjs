import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { extname, join, resolve, sep } from 'node:path'
import { tmpdir } from 'node:os'

// Run against the production build at the GitHub Pages base path.
async function exercise() {
  const frame = document.querySelector('iframe')
  const doc = frame.contentDocument
  const one = selector => doc.querySelector(selector)
  const check = (ok, reason) => { if (!ok) throw Error(reason) }
  async function until(fn, reason) {
    for (let n = 0; n < 300; n++) {
      if (fn()) return
      await new Promise(r => setTimeout(r, 25))
    }
    throw Error(reason)
  }
  const fits = () => doc.documentElement.scrollWidth <= frame.clientWidth + 1
  await until(() => one('.study-notes'), 'load study')
  check(fits(), '320px overflow')
  check(!one('.study-lines') && !one('.study-tip'), 'no answer before playing')
  one('.study-board [aria-label="e7"]').click()
  await until(() => one('.study-lines'), 'play archived move')
  check(one('.study-tip').textContent.includes('C8'), 'reply explanation')
  check(one('.study-lines [aria-pressed=true]').textContent.includes('14'), 'loss by 14')
  one('.study-lines button').click()
  await until(() => one('.study-lines button').getAttribute('aria-pressed') === 'true', 'compare')
  one('.study-step button:last-child').click()
  await until(() => one('.study-step .mono').textContent === '2 / 2', 'step to end')
  check(fits(), 'review overflow')
  one('.study-notes .row button').click()
  await until(() => !one('.study-lines'), 'retry')
  one('.study-head nav a:nth-child(3)').click()
  await until(() => one('.study-board [aria-label="h8"].playable'), 'third puzzle')
  one('.study-board [aria-label="h8"]').click()
  await until(() => one('.study-step'), 'best move')
  one('.study-step button:nth-of-type(2)').click()
  await until(() => /passes|停一手/.test(one('.study-step').textContent), 'forced pass')
  one('.topbar-actions button').click()
  await until(() => doc.documentElement.lang === 'zh-CN', 'language')
  check(one('.study-step').textContent.includes('停一手'), 'pass translated: '+one('.study-step').textContent)
  frame.width = '1024'
  await until(() => frame.clientWidth === 1024 && fits(), 'desktop layout')
  one('.study-source').click()
  await until(() => one('input[type=range]')?.value === '57', 'replay link')
}

test('endgame study on narrow screen and desktop', {timeout: 60000}, async () => {
  const root = resolve('dist')
  const profile = await mkdtemp(join(tmpdir(), 'endgame-'))
  let finish
  const result = new Promise(r => { finish = r })
  const types = {'.js':'text/javascript', '.css':'text/css', '.html':'text/html', '.json':'application/json'}
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost')
    if (url.pathname === '/done') {
      res.end()
      finish(url.searchParams.get('value'))
      return
    }
    if (url.pathname === '/') {
      res.setHeader('Content-Type', 'text/html; charset=utf-8')
      res.end('<!doctype html><script>localStorage.setItem("aoa.lang","en")</script>' +
        '<iframe width="320" height="800" src="/anti-othello-arena/index.html#/studies/2"></iframe>' +
        '<script>const report=x=>fetch("/done?value="+encodeURIComponent(x));window.onload=()=>(' +
        exercise.toString() + ')().then(()=>report("pass"),e=>report(String(e)))</script>')
      return
    }
    try {
      const path = resolve(root, url.pathname.replace(/^\/anti-othello-arena\//, ''))
      if (!path.startsWith(root + sep)) throw Error()
      const bytes = await readFile(path)
      res.setHeader('Content-Type', types[extname(path)] || 'application/octet-stream')
      res.end(bytes)
    } catch { res.writeHead(404).end() }
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const chrome = spawn(process.env.CHROME_BIN || 'google-chrome', ['--headless','--disable-gpu',
    '--no-first-run','--disable-background-networking','--user-data-dir='+profile,
    'http://127.0.0.1:'+server.address().port+'/'], {stdio:'ignore'})
  const exit = once(chrome, 'exit')
  const timer = setTimeout(() => finish('timed out'), 45000)
  try {
    assert.equal(await Promise.race([result, exit.then(() => 'browser exited')]), 'pass')
  } finally {
    clearTimeout(timer)
    chrome.kill()
    server.close()
    server.closeAllConnections()
    await exit.catch(() => {})
    await rm(profile, {recursive:true, force:true, maxRetries:5})
  }
})
