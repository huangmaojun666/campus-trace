import cases from '../../../../experiments/cases.csv?raw'
import template from '../../../../experiments/results-template.csv?raw'
import { defaults, type Trial, type Run, type Sample, type Metric, type Scene } from '@/api/admin/experiments'
import { scenario } from '../fixtures'

// 题库为固定的无引号、无内嵌逗号的 12 列数据。
const questions = cases.trim().split(/\r?\n/).slice(1).map(line => {
  const [case_id, scene, doc_id, title, , v1, v2, changed, expected_doc_id, expected_v, expected_answer, must_refuse] = line.split(',')
  return { case_id, scene: scene as Scene, doc_id, title, v1, v2, changed, expected_doc_id, expected_v, expected_answer, must_refuse: must_refuse === 'true' }
})

function evaluate(config: Trial) {
  const rows = []
  for (const q of questions) {
    const { scene, case_id, doc_id, title, expected_doc_id, expected_v, expected_answer, must_refuse } = q
    if (!config.scenes.includes(scene)) continue
    for (const group of config.groups) {
      const checked = group !== 'plain'
      const refused = scene === 'unknown' || (must_refuse && checked)
      const v = (scene === 'version' && checked) || (scene === 'pending' && !checked) ? 2 : 1
      const text = scene === 'chunk' ? q.changed : v === 2 ? q.v2 : q.v1
      const correct = must_refuse ? refused : String(v) === expected_v
      for (let repeat = 1; repeat <= config.repeats; repeat++) {
        const elapsed_ms = 210 + Number(case_id.slice(1)) * 8 + repeat * 5 + { plain: 0, central: 42, chain: 108 }[group]
        const sample: Sample = {
          case_id, scene, group, repeat, elapsed_ms, refused, expected: must_refuse ? '应拒答' : expected_answer,
          answer: refused ? '缺少有效依据，无法回答。' : text + ' [1]',
          citations: refused ? [] : [{ doc_id, title, v, chunk: 1, verified: checked, text, ledger: 'local', org_name: '模拟机构', score: 0.95 }],
        }
        rows.push({ ...sample, expected_doc_id, expected_v, expected_answer, must_refuse, correct,
          citation_count: sample.citations.length, invalid_citations: correct ? 0 : sample.citations.length,
          latency_ms: elapsed_ms, seed: config.seed, top_k: config.top_k, model: 'mock', ledger: 'local' })
      }
    }
  }
  return rows
}

function summarize(rows: ReturnType<typeof evaluate>, config: Trial) {
  const metrics: Metric[] = []
  for (const scene of config.scenes) for (const group of config.groups) {
    const subset = rows.filter(row => row.group === group && row.scene === scene)
    const evaluated = subset.length
    if (!evaluated) continue
    const times = subset.map(row => row.elapsed_ms).sort((a,b) => a-b)
    metrics.push({ scene, group, evaluated, correct: subset.filter(row => row.correct).length,
      refused: subset.filter(row => row.refused).length,
      invalid_citations: subset.reduce((n,row) => n + row.invalid_citations, 0),
      citation_count: subset.reduce((n,row) => n + row.citation_count, 0),
      mean_ms: times.reduce((n,t) => n+t, 0) / evaluated, p95_ms: times[Math.ceil(evaluated * .95)-1] })
  }
  return metrics
}

function csv(rows: ReturnType<typeof evaluate>) {
  const header = template.trim()
  const keys = header.split(',')
  const lines = rows.map(row => {
    const fields: Record<string, unknown> = { ...row, citations: JSON.stringify(row.citations) }
    return keys.map(key => {
      const value = String(fields[key] ?? '')
      return /[",\r\n]/.test(value) ? '"' + value.replaceAll('"', '""') + '"' : value
    }).join(',')
  })
  return new Response([header, ...lines].join('\r\n'), { headers: { 'Content-Type': 'text/csv; charset=utf-8' } })
}

function create(config: Trial, demo = false): Run {
  const total = questions.filter(q => config.scenes.includes(q.scene)).length * config.groups.length * config.repeats
  return { config, total, id: demo ? 'demo-01' : 'e' + Date.now(), created_at: new Date().toISOString(),
    completed: demo ? total : 0, status: demo ? 'succeeded' : 'queued' }
}
const runs: Run[] = scenario() === 'empty' ? [] : [create(defaults, true)]
export function experimentMock(path: string, init: RequestInit) {
  const fail = (message: string, status: number) => Response.json({ message, request_id: 'mock-experiment' }, { status })
  if (new Headers(init.headers).get('Authorization') !== 'Bearer mock-admin') return fail('仅管理员可操作', 403)
  if (scenario() === 'error') return fail('模拟实验服务不可用', 503)
  if (init.method === 'POST') {
    const run = create(JSON.parse(String(init.body)))
    runs.unshift(run)
    return Response.json(run, { status: 202 })
  }
  const [, id, action] = path.split('/')
  if (!id) return Response.json({ items: runs.slice(0,20), total: runs.length, size: 20, page: 1 })
  const run = runs.find(r => r.id === id)
  if (!run) return fail('实验记录不存在', 404)
  if (run.status === 'queued' || run.status === 'running') {
    const elapsed = Date.now() - Date.parse(run.created_at)
    run.completed = Math.floor(run.total * Math.min(1, elapsed / 4000))
    run.status = elapsed >= 4000 ? 'succeeded' : 'running'
    if (scenario() === 'unavailable' && run.config.groups.includes('chain')) {
      run.status = 'failed'
      run.error = '模拟链服务不可用，请恢复连接或取消 C 组后重新启动。'
    }
  }
  const rows = run.status === 'succeeded' ? evaluate(run.config) : []
  if (action === 'export') return run.status === 'succeeded' ? csv(rows) : fail('实验尚未成功完成', 409)
  return Response.json({ run, metrics: summarize(rows, run.config), samples: rows })
}
