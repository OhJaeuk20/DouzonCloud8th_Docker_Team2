// 백엔드 report/notebooks/*.ipynb 의 실제 셀(코드 + 실행 결과 표/그래프)을 그대로 렌더링
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { useApi, State } from '../components/ui'
import { INSIGHT_TABS } from '../insights'

const TABS = INSIGHT_TABS

const KW = /^(def|for|in|if|elif|else|return|import|from|as|lambda|with|not|and|or|try|except|None|True|False|while|is|class|pass|break|continue)$/
function Py({ code }) {
  const out = []
  const re = /(#[^\n]*)|([rf]?"""[\s\S]*?"""|[rf]?'[^'\n]*'|[rf]?"[^"\n]*")|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)/g
  let last = 0, m, k = 0
  while ((m = re.exec(code))) {
    if (m.index > last) out.push(code.slice(last, m.index))
    const [t] = m
    if (m[1]) out.push(<span key={k++} className="py-c">{t}</span>)
    else if (m[2]) out.push(<span key={k++} className="py-s">{t}</span>)
    else if (m[3]) out.push(<span key={k++} className="py-n">{t}</span>)
    else if (KW.test(t)) out.push(<span key={k++} className="py-k">{t}</span>)
    else if (code[re.lastIndex] === '(') out.push(<span key={k++} className="py-f">{t}</span>)
    else out.push(t)
    last = re.lastIndex
  }
  out.push(code.slice(last))
  return <code>{out}</code>
}

function MarkdownBlock({ text }) {
  return (
    <div className="nb-md-text">
      {text.split('\n').map((line, i) => {
        if (line.startsWith('### ')) return <h4 key={i}>{line.slice(4)}</h4>
        if (line.startsWith('## ')) return <h3 key={i}>{line.slice(3)}</h3>
        if (line.startsWith('# ')) return <h2 key={i}>{line.slice(2)}</h2>
        if (line.startsWith('- ') || line.startsWith('* ')) return <li key={i}>{line.slice(2)}</li>
        if (!line.trim()) return <br key={i} />
        return <p key={i}>{line}</p>
      })}
    </div>
  )
}

function NotebookOutputs({ outputs }) {
  if (!outputs?.length) return null
  return (
    <div className="nb-outputs">
      {outputs.map((o, idx) => {
        if (o.type === 'image') {
          return (
            <figure key={idx} className="nb-fig">
              <img src={o.data} alt={`출력 그래프 ${idx + 1}`} loading="lazy" />
            </figure>
          )
        }
        if (o.type === 'html') {
          return <div key={idx} className="nb-html-table" style={{ overflowX: 'auto' }} dangerouslySetInnerHTML={{ __html: o.html }} />
        }
        if (o.type === 'error') {
          return <pre key={idx} className="nb-err" style={{ color: '#c62828', whiteSpace: 'pre-wrap' }}>{o.text}</pre>
        }
        return <pre key={idx} className="nb-stdout" style={{ whiteSpace: 'pre-wrap' }}>{o.text}</pre>
      })}
    </div>
  )
}

function Cell({ n, cell }) {
  const lines = cell.source.split('\n')
  const [open, setOpen] = useState(lines.length <= 25)

  if (cell.type === 'markdown') {
    return (
      <div className="nb-cell nb-md">
        <div className="nb-prompt" />
        <div className="nb-body"><MarkdownBlock text={cell.source} /></div>
      </div>
    )
  }

  const promptNum = cell.execution_count ?? n
  const hasOut = cell.outputs?.length > 0

  return (
    <div className="nb-cell">
      <div className="nb-in">
        <div className="nb-prompt in">In [{promptNum}]:</div>
        <div className="nb-body">
          <pre className={`nb-code ${open ? '' : 'short'}`}>
            <Py code={open ? cell.source : lines.slice(0, 12).join('\n')} />
          </pre>
          {lines.length > 12 && (
            <button type="button" className="nb-more" onClick={() => setOpen(!open)}>
              {open ? '코드 접기 ▲' : `코드 ${lines.length}줄 모두 보기 ▼`}
            </button>
          )}
        </div>
      </div>
      {hasOut && (
        <div className="nb-out">
          <div className="nb-prompt out">Out[{promptNum}]:</div>
          <div className="nb-body"><NotebookOutputs outputs={cell.outputs} /></div>
        </div>
      )}
    </div>
  )
}

function Figures({ files, fn, report }) {
  if (!report || !report.charts?.length) return null
  const no = String(fn || '').replace('chart', '')
  const byNo = report.charts.filter(c => no && String(c.no).split('-')[0] === no)
  const list = byNo.length ? byNo : report.charts.filter(c => files.includes(c.file))
  if (!list.length) return null
  return list.map(c => {
    const svg = api.reportUrl(c.svg || c.file.replace(/\.png$/, '.svg'), report.generatedAt)
    const png = api.reportUrl(c.file, report.generatedAt)
    return (
      <figure key={c.file} className="nb-fig">
        <img src={c.svg ? svg : png} alt={c.title} loading="lazy" onError={e => { if (e.currentTarget.src !== png) e.currentTarget.src = png }} />
        <figcaption>
          <span>{c.title} · {c.note}</span>
          <span className="nb-links">
            <a href={png} download={c.file}>PNG 저장</a>
            <a href={c.svg ? svg : png} target="_blank" rel="noreferrer">크게 보기</a>
            {c.file === '7_네트워크.png' && <a href={api.reportUrl('7_네트워크.html', report.generatedAt)} target="_blank" rel="noreferrer">마우스로 보는 네트워크</a>}
          </span>
        </figcaption>
      </figure>
    )
  })
}

export default function Analysis() {
  const [sp, setSp] = useSearchParams()
  const type = TABS.some(t => t[0] === sp.get('t')) ? sp.get('t') : 'clusters'
  const [run, setRun] = useState(0)
  const tab = TABS.find(t => t[0] === type)

  const nb = useApi(() => api.reportNotebook(tab[3]), [tab[3], run])
  const src = useApi(() => api.reportSource(tab[3]).catch(() => null), [tab[3], run])
  const report = useApi(() => api.report().catch(() => null), [run])

  const cells = nb.data?.cells || []
  let codeIdx = 1

  return (
    <div className="nb">
      <div className="nb-top">
        <div className="nb-file">{nb.data?.notebook || src.data?.file || ''}</div>
        <button type="button" className="nb-run" onClick={() => setRun(x => x + 1)}>▶ 새로고침</button>
      </div>
      <div className="nb-tabs" role="tablist">
        {TABS.map(([k, l]) => (
          <button key={k} role="tab" aria-selected={k === type} className={k === type ? 'on' : ''} onClick={() => setSp({ ...Object.fromEntries(sp), t: k })}>
            {l}
          </button>
        ))}
      </div>
      <div className="nb-sheet">
        <div className="nb-cell nb-md">
          <div className="nb-prompt" />
          <div className="nb-body">
            <h2>{tab[1]}</h2>
            <p>{tab[2]}</p>
          </div>
        </div>

        <State loading={nb.loading} error={nb.error}>
          {cells.map((cell, i) => (
            <Cell key={i} n={cell.type === 'code' ? codeIdx++ : i} cell={cell} />
          ))}

          {/* 노트북 파일이 비어 있거나 아직 실행 전일 경우 analyses/*.py 실제 소스 fallback */}
          {!nb.loading && cells.length === 0 && src.data?.code && (
            <Cell n={1} cell={{ type: 'code', execution_count: 1, source: `# ${src.data.file}\n${src.data.code}`, outputs: [] }} />
          )}
        </State>

        {/* 매일 18:30 자동 갱신되는 고해상도 SVG/PNG 보고서 차트 */}
        {report.data?.charts?.length > 0 && (
          <div className="nb-cell">
            <div className="nb-in">
              <div className="nb-prompt in">In [★]:</div>
              <div className="nb-body">
                <pre className="nb-code"><Py code={`# 최신 자동 갱신 차트 (${src.data?.file || tab[3]})\n${tab[3]}()`} /></pre>
              </div>
            </div>
            <div className="nb-out">
              <div className="nb-prompt out">Out[★]:</div>
              <div className="nb-body">
                <Figures files={tab[4]} fn={tab[3]} report={report.data} />
              </div>
            </div>
          </div>
        )}

        {report.data?.generatedAt && <p className="nb-foot">그림 그린 시각 {report.data.generatedAt}</p>}
      </div>
    </div>
  )
}
