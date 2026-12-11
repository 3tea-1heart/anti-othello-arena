import { useMemo, useState } from 'react'
import { Note, Panel, Pill, SectionHead } from '../components/Widgets'
import { useUi } from '../state'

const TEMPLATE = `{
  "id": "my-bot",
  "name": "My Bot",
  "author": "your-github-handle",
  "version": "1.0.0",
  "language": "python",
  "entry": "bot.py",
  "class": "BotImpl",
  "protocol": 1,
  "official": false,
  "ranked": true,
  "training_allowed": true,
  "source_license": "MIT",
  "strategy": "custom-heuristic",
  "strategy_family": "heuristic",
  "sizes": [8],
  "modes": ["anti"],
  "summary": "One line about what it does.",
  "description": "A longer explanation of the mechanism.",
  "strengths": ["..."],
  "weaknesses": ["..."]
}`

const BOT_PY = `"""Minimal Anti-Othello bot — copy this and make it better."""

import sys
from pathlib import Path

# when running from the repository, make arena/engine importable
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from arena.botapi import BotBase, BotState


class BotImpl(BotBase):
    def begin(self, ctx):
        self.my_colour = ctx.you

    def choose(self, state: BotState) -> int:
        # state.legal holds flat board indices, never empty.
        # A simple, honest starting point: take the move that flips the fewest
        # discs, because in Anti-Othello your own discs are the liability.
        best, best_key = state.legal[0], None
        for mv in state.legal:
            nxt, flipped = state.position.play(mv)
            own = nxt.cells.count(state.you)
            key = (own, -len(nxt.legal_moves()))
            if best_key is None or key < best_key:
                best, best_key = mv, key
        return best
`

const CPP = `// Minimal Anti-Othello bot in C++11 — JSON Lines over stdin/stdout.
// Build: g++ -O2 -std=c++11 -o bot main.cpp
// Run:   ./bot        (the referee starts it, one process per game)

#include <iostream>
#include <string>
#include <vector>

// A full implementation lives in sdk/cpp/. This sketch shows the protocol:
// read one JSON object per line, answer {"type":"move","row":R,"col":C}.

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.find("\\"hello\\"") != std::string::npos) {
            std::cout << "{\\"type\\":\\"hello\\",\\"protocol\\":1,"
                         "\\"name\\":\\"cpp-minimal\\",\\"version\\":\\"1.0\\"}" << std::endl;
        } else if (line.find("\\"init\\"") != std::string::npos) {
            std::cout << "{\\"type\\":\\"ready\\"}" << std::endl;
        } else if (line.find("\\"move\\"") != std::string::npos) {
            // parse "legal_moves":[[r,c],...] and pick the first one
            std::cout << "{\\"type\\":\\"move\\",\\"row\\":2,\\"col\\":3}" << std::endl;
        } else if (line.find("\\"end\\"") != std::string::npos) {
            std::cout << "{\\"type\\":\\"bye\\"}" << std::endl;
            break;
        }
    }
    return 0;
}
`

const STEPS = [
  ['submit.step1', 'Read RULES.md and BOT_PROTOCOL.md in the repository.'],
  ['submit.step2', 'Copy sdk/python/minimal_bot.py or sdk/cpp/ and build from there.'],
  ['submit.step3', 'Run `arena validate --bot ./my-bot` — it checks metadata and performs a live handshake.'],
  ['submit.step4', 'Fork the repository, add bots/community/<you>/<bot>/v1/, open a pull request.'],
  ['submit.step5', 'A human reviews the code. Nothing runs automatically: CI never executes pull-request code.'],
  ['submit.step6', 'Once approved, an operator schedules matches and the bot appears on the ladder.'],
] as const

export default function Submit() {
  const { t, lang } = useUi()
  const [id, setId] = useState('my-bot')
  const [name, setName] = useState('My Bot')
  const [author, setAuthor] = useState('your-handle')
  const [language, setLanguage] = useState('python')
  const [family, setFamily] = useState('heuristic')
  const [summary, setSummary] = useState('A short description of the strategy.')
  const [copied, setCopied] = useState<string | null>(null)

  const meta = useMemo(() => {
    try {
      const parsed = JSON.parse(TEMPLATE)
      return JSON.stringify(
        {
          ...parsed,
          id: id.replace(/[^a-z0-9-]/gi, '-').toLowerCase(),
          name,
          author: author.replace(/[^a-zA-Z0-9-_]/g, ''),
          language,
          entry: language === 'python' ? 'bot.py' : language === 'cpp' ? 'main.cpp' : 'bot',
          class: language === 'python' ? 'BotImpl' : undefined,
          strategy_family: family,
          summary,
        },
        null,
        2,
      )
    } catch {
      return TEMPLATE
    }
  }, [id, name, author, language, family, summary])

  const copy = async (text: string, which: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(which)
      window.setTimeout(() => setCopied(null), 1500)
    } catch {
      setCopied(null)
    }
  }

  const download = (text: string, filename: string) => {
    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <>
      <SectionHead eyebrow="CONTRIBUTE" title={t('submit.title')} lede={t('submit.lede')} />

      <div className="grid two">
        <Panel title={lang === 'zh' ? '投稿流程' : 'Submission flow'}>
          <ol style={{ paddingLeft: 20, margin: 0, fontSize: '0.9rem' }}>
            {STEPS.map(([key, detail], i) => (
              <li key={key} style={{ marginBottom: 10 }}>
                <strong>{t(key)}</strong>
                <div style={{ color: 'var(--muted)', fontSize: '0.84rem' }}>{detail}</div>
              </li>
            ))}
          </ol>
          <Note warn>
            {lang === 'zh'
              ? '这个页面不会上传任何文件，也不会假装上传成功。静态站点无法接收程序，正式投稿只通过 GitHub Pull Request。'
              : 'This page does not upload anything and does not pretend to. A static site cannot receive programs; formal submissions only go through a GitHub pull request.'}
          </Note>
          <div className="row">
            <a className="btn" href="https://github.com/3tea-1heart/anti-othello-arena" target="_blank" rel="noreferrer">
              GitHub ↗
            </a>
            <a className="btn" href="https://github.com/3tea-1heart/anti-othello-arena/blob/main/docs/BOT_PROTOCOL.md" target="_blank" rel="noreferrer">
              BOT_PROTOCOL.md ↗
            </a>
          </div>
        </Panel>

        <Panel title={t('submit.scaffold')}>
          <div className="grid" style={{ gap: 10 }}>
            <label className="field">{t('submit.botId')}<input type="text" value={id} onChange={(e) => setId(e.target.value)} /></label>
            <label className="field">{t('submit.botName')}<input type="text" value={name} onChange={(e) => setName(e.target.value)} /></label>
            <label className="field">{t('submit.author')}<input type="text" value={author} onChange={(e) => setAuthor(e.target.value)} /></label>
            <div className="row" style={{ gap: 12 }}>
              <label className="field" style={{ flex: 1 }}>
                {t('submit.language')}
                <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="python">Python</option>
                  <option value="cpp">C++</option>
                </select>
              </label>
              <label className="field" style={{ flex: 1 }}>
                {t('submit.strategy')}
                <select value={family} onChange={(e) => setFamily(e.target.value)}>
                  {['baseline', 'greedy', 'heuristic', 'search', 'solver', 'evolution', 'other'].map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </select>
              </label>
            </div>
            <label className="field">{t('submit.summary')}<input type="text" value={summary} onChange={(e) => setSummary(e.target.value)} /></label>
          </div>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn primary" onClick={() => download(meta, 'bot.json')}>bot.json ↓</button>
            <button className="btn" onClick={() => copy(meta, 'meta')}>
              {copied === 'meta' ? t('common.copied') : t('common.copy')}
            </button>
            <button className="btn" onClick={() => download(BOT_PY, 'bot.py')}>bot.py ↓</button>
          </div>
          <div className="tag" style={{ marginTop: 8 }}>{t('submit.scaffoldNote')}</div>
        </Panel>
      </div>

      <Panel style={{ marginTop: 18 }} title="bot.json">
        <pre style={{ margin: 0 }}>{meta}</pre>
      </Panel>

      <div className="grid two" style={{ marginTop: 18 }}>
        <Panel title={lang === 'zh' ? 'Python 最小示例' : 'Minimal Python bot'}>
          <pre style={{ margin: 0, maxHeight: 360, overflow: 'auto' }}>{BOT_PY}</pre>
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn small" onClick={() => copy(BOT_PY, 'py')}>
              {copied === 'py' ? t('common.copied') : t('common.copy')}
            </button>
            <button className="btn small" onClick={() => download(BOT_PY, 'bot.py')}>bot.py ↓</button>
          </div>
        </Panel>
        <Panel title={lang === 'zh' ? 'C++ 协议骨架' : 'C++ protocol skeleton'}>
          <pre style={{ margin: 0, maxHeight: 360, overflow: 'auto' }}>{CPP}</pre>
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn small" onClick={() => copy(CPP, 'cpp')}>
              {copied === 'cpp' ? t('common.copied') : t('common.copy')}
            </button>
            <button className="btn small" onClick={() => download(CPP, 'main.cpp')}>main.cpp ↓</button>
          </div>
        </Panel>
      </div>

      <Panel style={{ marginTop: 18 }} title={lang === 'zh' ? '审核与安全' : 'Review and safety'}>
        <p style={{ fontSize: '0.9rem' }}>
          {lang === 'zh'
            ? '所有社区程序都被视为不可信代码。编译与执行都在隔离环境中进行，限制网络、文件系统、CPU、内存、进程数与输出大小。未经人工审核的提交不会自动执行，CI 也绝不执行 PR 中的代码。'
            : 'Every community program is treated as untrusted. Compilation and execution happen in a constrained environment with limits on network, filesystem, CPU, memory, process count and output size. Unreviewed submissions are never executed automatically, and CI never executes pull-request code.'}
        </p>
        <div className="row tight">
          <Pill tone="warn">no auto-execution</Pill>
          <Pill>--allow-untrusted required</Pill>
          <Pill>docker backend optional</Pill>
        </div>
      </Panel>
    </>
  )
}
