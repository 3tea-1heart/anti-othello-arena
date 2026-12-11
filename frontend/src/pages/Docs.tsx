import { Panel, SectionHead } from '../components/Widgets'
import { useUi } from '../state'

const REPO = 'https://github.com/3tea-1heart/anti-othello-arena'

export default function Docs() {
  const { t, lang } = useUi()
  const zh = lang === 'zh'

  return (
    <>
      <SectionHead eyebrow="DOCUMENTATION" title={t('docs.title')} lede={t('docs.lede')} />

      <div className="doc">
        <Panel title={zh ? '项目动机' : 'Motivation'}>
          <p>
            {zh
              ? '黑白棋的策略体系建立在“多占”之上：角落稳定、边缘稳固、棋子越多越好。反黑白棋把胜负判据整个翻转，于是同一套机制产生了相反的结论——角落是不可挽回的负债，稳定子是无法甩掉的分，行动力不是资源而是义务。'
              : 'Othello strategy is built on accumulation: corners are stable, edges are solid, more discs is better. Anti-Othello inverts the win condition, and the same mechanics produce opposite conclusions — a corner is an unrecoverable liability, a stable disc is a point you can never shed, and mobility is not a resource but an obligation.'}
          </p>
          <p style={{ marginBottom: 0 }}>
            {zh
              ? '这个项目想回答的不是“怎样输棋”，而是：当一个对手并不想赢时，你如何通过强制性的策略交互，让他不得不赢。这是一个关于约束、义务和反目标的博弈论问题，也是一个很好的算法工程练习。'
              : 'The question here is not "how do you lose", but: when an opponent does not want to win, how do you force the interaction so that they must? It is a game-theoretic question about constraint, obligation and inverted objectives — and a good piece of algorithm engineering.'}
          </p>
        </Panel>

        <h2>{zh ? '规则' : 'Rules'}</h2>
        <p>
          {zh
            ? '标准 8×8，四子开局，黑先。只能在能翻转至少一枚对方棋子的位置落子，八个方向全部翻转。无合法行动自动跳过；双方皆无行动即终局，即使还有空格。终局棋子更少者获胜，相等为平局。'
            : 'Standard 8×8, four-disc opening, black first. You may only play where you flip at least one opponent disc, in all eight directions. No legal move means you pass; when neither side can move the game ends, even with empty squares left. Fewest discs at the end wins; equal counts draw.'}
        </p>
        <p>
          {zh
            ? '关键区别：超时、崩溃、非法落子、协议错误一律判负，与棋盘上的棋子数无关。这条规则让“故意失败换积分”在结构上不可能成立。'
            : 'The crucial difference: timeout, crash, illegal move or protocol error is an immediate loss, regardless of the disc count. This rule makes "farming rating by failing on purpose" structurally impossible.'}
        </p>

        <h2>{zh ? '模式与排名' : 'Modes and ladders'}</h2>
        <table className="data">
          <thead>
            <tr>
              <th className="nosort">{zh ? '模式' : 'Mode'}</th>
              <th className="nosort">{zh ? '胜负判据' : 'Win condition'}</th>
              <th className="nosort">{zh ? '是否入榜' : 'Ranked'}</th>
            </tr>
          </thead>
          <tbody>
            <tr><td>anti-8 / 6 / 4 / 10 / 12</td><td>{zh ? '棋子更少者胜' : 'fewest discs wins'}</td><td>{zh ? '是，各自独立' : 'yes, separate'}</td></tr>
            <tr><td>standard-8</td><td>{zh ? '棋子更多者胜（对照实验）' : 'most discs wins (control)'}</td><td>{zh ? '是' : 'yes'}</td></tr>
            <tr><td>anti-switch-8</td><td>{zh ? '第 30 手后转标准，第 44 手后转反目标' : 'standard until ply 30, anti after ply 44'}</td><td>{zh ? '是' : 'yes'}</td></tr>
            <tr><td>anti-exact-8</td><td>{zh ? '最接近指定棋子数者胜' : 'closest to a target disc count'}</td><td>{zh ? '否' : 'no'}</td></tr>
            <tr><td>anti-hidden-8</td><td>{zh ? '各自私有目标' : 'private per-player objectives'}</td><td>{zh ? '否（非零和）' : 'no (not zero-sum)'}</td></tr>
          </tbody>
        </table>
        <p>
          {zh
            ? '不同棋盘尺寸、规则版本与时间预算从不混合排名。切换目标模式的切换点写在规则里，裁判不能临时修改。'
            : 'Board sizes, ruleset versions and time budgets are never mixed. Switch points are part of the published ruleset; the referee cannot change them mid-game.'}
        </p>

        <h2>{zh ? '写一个机器人' : 'Writing a bot'}</h2>
        <p>
          {zh
            ? '机器人是一个目录：bot.json 加入口文件。协议是 JSON Lines，标准输入输出，一行一个 JSON 对象。stdout 只用于通信，调试信息请写到 stderr。'
            : 'A bot is a directory: bot.json plus an entry file. The protocol is JSON Lines over stdin/stdout, one JSON object per line. stdout carries protocol traffic only; debug output goes to stderr.'}
        </p>
        <pre>{`→ {"type":"hello","protocol":1,"name":"my-bot","version":"1.0"}
← {"type":"hello","protocol":1,"name":"my-bot","version":"1.0"}
→ {"type":"init","you":1,"rules":{"id":"anti-8"},"size":8,"budget":{"move_ms":200}}
← {"type":"ready"}
→ {"type":"move","legal_moves":[[2,3],[3,2]],"board":{"rows":["........",...]},"you":1}
← {"type":"move","row":2,"col":3}
→ {"type":"end","result":{"winner":1,"black":14,"white":50}}
← {"type":"bye"}`}</pre>
        <p>
          {zh
            ? '没有合法行动时不要伪造动作——裁判会自动跳过。裁判从不相信机器人报告的棋盘、胜负或耗时，一切独立计算。'
            : 'Do not invent a move when you have none — the referee passes automatically. The referee never trusts a bot’s report of the board, the result or the clock; everything is computed independently.'}
        </p>

        <h2>{zh ? '官方机器人' : 'Official bots'}</h2>
        <p>
          {zh
            ? '十个机器人各自实现了不同的机制，而不是同一个搜索换了深度：'
            : 'Ten bots, each a different mechanism rather than one search with a different depth:'}
        </p>
        <ul>
          <li><strong>V0 Random</strong> — {zh ? '均匀随机，可复现的基准底线' : 'uniform random, a reproducible floor'}</li>
          <li><strong>V1 Greedy Loser</strong> — {zh ? '单步最小化自己的棋子数' : 'one-ply minimisation of own discs'}</li>
          <li><strong>V2 Greedy Winner</strong> — {zh ? '单步最大化自己的棋子数（错误目标的对照组）' : 'one-ply maximisation (the wrong-objective control)'}</li>
          <li><strong>V3 Corner Poison</strong> — {zh ? '诱导对手吃角，因为角是永久负债' : 'bait the opponent into corners, which are permanent debts'}</li>
          <li><strong>V4 Mobility Controller</strong> — {zh ? '控制谁被迫行动' : 'controls who is forced to move'}</li>
          <li><strong>V5 Positional</strong> — {zh ? '十四特征、三阶段、两层前瞻' : 'fourteen features, three phases, two plies'}</li>
          <li><strong>V6 Minimax</strong> — {zh ? 'negamax + αβ + 迭代加深 + 置换表' : 'negamax + alpha-beta + iterative deepening + TT'}</li>
          <li><strong>V7 MCTS</strong> — {zh ? 'UCT，收益归属于“走进该节点的一方”' : 'UCT with reward attached to the player who moved in'}</li>
          <li><strong>V8 Endgame Solver</strong> — {zh ? '残局精确求解，其余阶段刻意拖延' : 'exact endgame solving, deliberate delay elsewhere'}</li>
          <li><strong>V9 Hybrid</strong> — {zh ? '阶段权重 + 渴望窗口 + 精确残局' : 'phase weights + aspiration windows + exact endgame'}</li>
          <li><strong>VX Evolution</strong> — {zh ? '由遗传算法训练的可解释权重' : 'interpretable weights evolved by a genetic algorithm'}</li>
        </ul>

        <h2>{zh ? '排名方法' : 'Rating method'}</h2>
        <p>
          {zh
            ? 'Elo 起步 1500，K 值随对局数从 40 降到 20。平局 0.5 分。Glicko-2 作为分析工具并列展示，不替代标准排名。排行榜从原始对局重算，不读取保存的最终值。'
            : 'Elo starts at 1500; K falls from 40 to 20 as games accumulate. A draw is 0.5. Glicko-2 is reported as an analysis tool, not a replacement. The ladder is recomputed from raw game records, never read from a stored value.'}
        </p>
        <p>
          {zh
            ? '每个开局双方交换颜色各下一次；相同开局与随机种子对确定性机器人只跑一次，避免把重复结果当成独立样本。'
            : 'Every opening is played twice with colours swapped. A deterministic bot is not re-run hundreds of times on the same opening and seed, which would manufacture fake independent samples.'}
        </p>

        <h2>{zh ? '进化实验室' : 'Evolution Lab'}</h2>
        <p>
          {zh
            ? '基因是十四个评估权重加三个搜索参数。适应度在训练池上计算，但晋升必须通过留出对手与留出开局的验证，最后在从不参与选择的测试池上报告。退化时不晋升，旧冠军保留。'
            : 'A genome is fourteen evaluation weights plus three search parameters. Fitness is measured on the training pool, but promotion requires beating the incumbent on held-out opponents and held-out openings, and is finally reported on a test pool never used for selection. A regression keeps the incumbent.'}
        </p>
        <pre>{`arena train --generations 24 --population 16 --games 3 --workers 10
arena evaluate --bot data/runs/evolution/candidates/G0024/genome.json
arena promote  --bot data/runs/evolution/candidates/G0024/genome.json`}</pre>

        <h2>{zh ? '架构' : 'Architecture'}</h2>
        <p>
          {zh
            ? 'engine 是独立于界面的裁判：reference 引擎可读、可验证，bitboard 引擎快，两者用随机局面与完整对局交叉验证。arena 负责协议、沙箱、赛制、评分、数据库与导出。bots 是可插拔目录。evolution 是训练器。frontend 是纯静态站点。backend 是可选的 FastAPI 服务。'
            : 'engine is the referee, independent of any UI: a readable reference engine and a fast bitboard engine, cross-validated on random positions and complete games. arena holds the protocol, sandbox, tournament, rating, database and export. bots is a pluggable directory. evolution is the trainer. frontend is a pure static site. backend is an optional FastAPI service.'}
        </p>
        <pre>{`engine/      reference + bitboard + rules + features
arena/       protocol, sandbox, runner, tournament, rating, db, export, cli
bots/        official/ and community/ (bot.json + entry)
evolution/   genome, trainer, evaluation
frontend/    React + Vite static site
backend/     optional FastAPI service
sdk/         python + cpp bot SDKs
tests/       engine, protocol, sandbox, tournament, rating, evolution`}</pre>

        <h2>{zh ? '数据许可' : 'Data licence'}</h2>
        <p>
          {zh
            ? '平台代码 MIT。社区机器人版权归作者，投稿即授权本项目执行、评测、归档并发布其比赛结果。公开对局记录、评分与派生统计以 CC BY 4.0 发布。'
            : 'Platform code is MIT. Community bots remain the property of their authors; submitting grants the project the right to execute, evaluate, archive and publish match results. Published game records, ratings and derived statistics are CC BY 4.0.'}
        </p>

        <h2>{zh ? '安全策略' : 'Security policy'}</h2>
        <p>
          {zh
            ? '所有玩家程序都是不可信代码。它们不在持有 GitHub 写入权限、API 密钥或数据库凭据的进程中运行。执行时限制网络、文件系统、CPU、内存、进程数与输出大小，使用非特权用户与临时工作目录。未经人工审核的提交不会自动执行。'
            : 'All player programs are untrusted. They never run in a process holding GitHub write access, API keys or database credentials. Execution limits network, filesystem, CPU, memory, process count and output size, using an unprivileged user and a temporary working directory. Unreviewed submissions are never executed automatically.'}
          </p>
        <p>
          {zh
            ? '诚实的边界：Windows Job Object 或 POSIX rlimit 不是对抗坚定攻击者的安全边界，也不是网络命名空间。真正运行不可信代码需要 Docker 后端（--network none、--read-only、非 root）。本仓库默认只自动执行官方机器人。'
            : 'An honest boundary: a Windows Job Object or a POSIX rlimit is not a security boundary against a determined attacker, and it is not a network namespace. Running genuinely untrusted code requires the Docker backend (--network none, --read-only, non-root). By default this repository only auto-executes official bots.'}
        </p>

        <h2>{zh ? '已知局限' : 'Known limitations'}</h2>
        <ul>
          <li>
            {zh
              ? 'GitHub Pages 是静态托管：不能在服务器上运行 Python 或 C++ 机器人，因此网页对战使用浏览器内实现。'
              : 'GitHub Pages is static hosting: it cannot run server-side Python or C++ bots, so browser play uses in-page implementations.'}
          </li>
          <li>
            {zh
              ? '浏览器机器人对 8×8 精确移植；其他尺寸退化为简化启发式，棋力更弱。'
              : 'Browser bots are exact ports for 8×8; other sizes fall back to a simplified heuristic and are weaker.'}
          </li>
          <li>
            {zh
              ? '纯 Python 搜索限制了 8×8 的深度，这也是 Minimax 在短时限下强于 MCTS 的原因之一。'
              : 'Pure-Python search limits 8×8 depth, which is part of why Minimax outperforms MCTS under a short clock.'}
          </li>
          <li>
            {zh
              ? '真实在线对战、自动投稿队列与沙箱评测需要独立后端；本地版本已实现，公共部署未启用。'
              : 'Live online play, an automatic submission queue and sandboxed evaluation need the standalone backend. The local version works; no public deployment is enabled.'}
          </li>
        </ul>

        <h2>{zh ? '参与' : 'Contributing'}</h2>
        <p>
          {zh ? '仓库、议题与投稿入口：' : 'Repository, issues and submissions:'}{' '}
          <a href={REPO} target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
            github.com/3tea-1heart/anti-othello-arena
          </a>
        </p>
        <pre>{`git clone https://github.com/3tea-1heart/anti-othello-arena
cd anti-othello-arena
pip install -e .[dev]
python -m pytest
python -m arena.cli selftest`}</pre>
      </div>
    </>
  )
}
