/* 商保直赔智能质检与理算平台 —— 前端逻辑 */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

const COLORS = {
  '全额赔付': '#16a34a',
  '部分赔付': '#2563eb',
  '拒赔': '#dc2626',
  '待授权': '#f59e0b',
  '待补资料': '#d97706',
  '转人工复核': '#64748b',
};

const fmt = n => (Number(n) || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 });
const pct = n => (Number(n) * 100).toFixed(2) + '%';

/* ---------- 标签切换 ---------- */
$$('.tab').forEach(t => t.addEventListener('click', () => {
  $$('.tab').forEach(x => x.classList.remove('active'));
  $$('.panel').forEach(x => x.classList.remove('active'));
  t.classList.add('active');
  $('#tab-' + t.dataset.tab).classList.add('active');
}));

/* ---------- 渲染 ---------- */
function renderKPIs(kpis, el = '#kpi-grid') {
  const items = [
    ['有效数据率', pct(kpis.valid_rate), 'blue'],
    ['字段完整率', pct(kpis.completeness), 'teal'],
    ['标注准确率', pct(kpis.annotation_accuracy), 'green'],
    ['理赔规则', kpis.rules_count + ' 条', 'amber'],
  ];
  $(el).innerHTML = items.map(([l, n, c]) =>
    `<div class="kpi ${c}"><div class="num">${n}</div><div class="lbl">${l}</div></div>`).join('');
}

function renderPipeline(meta) {
  const steps = [
    ['📄', '原始数据', fmt(meta.records_total) + ' 条'],
    ['🧹', '清洗', '隔离重复 ' + fmt(meta.records_isolated) + ' 条'],
    ['🏷️', '标注', '质检标记 + 异常识别'],
    ['⚙️', '模型运算', '22 条规则自动理算'],
    ['📊', '输出结果', '6 类结论 + 赔付金额'],
  ];
  $('#pipeline').innerHTML = steps.map((s, i) =>
    `<div class="step ${i < steps.length - 1 ? 'arrow' : ''}">
       <div class="icon">${s[0]}</div><div class="t">${s[1]}</div><div class="d">${s[2]}</div>
     </div>`).join('');
}

function renderProducts(products) {
  $('#product-grid').innerHTML = products.map(p =>
    `<div class="product">
       <div class="p-co">${p.company} · ${p.code}</div>
       <div class="p-name">${p.name}</div>
       <div class="p-hi">${p.highlights}</div>
     </div>`).join('');
}

function renderQuality(tables) {
  const tbody = $('#quality-table tbody');
  tbody.innerHTML = tables.map(t => `
    <tr>
      <td><b>${t.name}</b></td><td>${fmt(t.total)}</td><td>${fmt(t.isolated)}</td>
      <td>${fmt(t.stored)}</td><td>${fmt(t.invalid)}</td><td>${fmt(t.valid)}</td>
      <td><span class="rate-bar"><i style="width:${t.rate * 100}%"></i></span>${pct(t.rate)}</td>
      <td style="white-space:normal;color:var(--muted)">${t.issue || '—'}</td>
    </tr>`).join('');

  const max = Math.max(...tables.map(t => t.total));
  $('#chart-quality').innerHTML = tables.map(t => `
    <div class="bar-row">
      <span class="bl">${t.name}</span>
      <div class="track"><div class="fill" style="width:${(t.total / max * 100).toFixed(1)}%"></div></div>
      <span class="val">${fmt(t.total)}</span>
    </div>`).join('');
}

function renderAnomalies(anomalies) {
  const cls = a => a.conclusion.includes('拒赔') ? '' : (a.conclusion.includes('转人工') || a.conclusion.includes('待') ? 'warn' : 'info');
  $('#anomaly-grid').innerHTML = anomalies.map(a => `
    <div class="anomaly ${cls(a)}">
      <div class="a-type">${a.type}</div>
      <div class="a-count">${fmt(a.count)}</div>
      <div class="a-meta">规则 ${a.rule} · ${a.conclusion}</div>
    </div>`).join('');

  const max = Math.max(...anomalies.map(a => a.count));
  $('#chart-anomaly').innerHTML = anomalies.map(a => `
    <div class="bar-row">
      <span class="bl">${a.type}</span>
      <div class="track"><div class="fill" style="width:${(a.count / max * 100).toFixed(1)}%;background:linear-gradient(90deg,#dc2626,#f59e0b)"></div></div>
      <span class="val">${fmt(a.count)}</span>
    </div>`).join('');
}

function renderConclusion(dist) {
  const total = dist.reduce((s, d) => s + d.value, 0) || 1;
  let acc = 0, segs = [];
  dist.forEach(d => {
    const from = acc / total * 360;
    acc += d.value;
    const to = acc / total * 360;
    segs.push(`${COLORS[d.name] || '#999'} ${from.toFixed(2)}deg ${to.toFixed(2)}deg`);
  });
  $('#chart-conclusion').style.background = `conic-gradient(${segs.join(',')})`;
  $('#chart-conclusion').innerHTML =
    `<div class="center"><b>${total}</b><span>案例</span></div>`;
  $('#conclusion-legend').innerHTML = dist.map(d =>
    `<li><span class="dot" style="background:${COLORS[d.name]}"></span>
       <span class="n">${d.name}</span><span class="v">${d.value}</span></li>`).join('');
}

function renderAmount(dist) {
  const max = Math.max(...dist.map(d => d.value), 1);
  $('#chart-amount').innerHTML = dist.map(d => `
    <div class="bar-row">
      <span class="bl">${d.name}</span>
      <div class="track"><div class="fill" style="width:${(d.value / max * 100).toFixed(1)}%;background:linear-gradient(90deg,#0d9488,#0ea5e9)"></div></div>
      <span class="val">${fmt(d.value)}</span>
    </div>`).join('');
}

function renderCases(cases) {
  $('#case-table tbody').innerHTML = cases.map(c => `
    <tr>
      <td>${c.case_id}</td><td>${c.insurance_code}</td>
      <td>${fmt(c.medical_amount)}</td><td>${fmt(c.mi_amount)}</td>
      <td><span class="badge ${c.conclusion}">${c.conclusion}</span></td>
      <td><b>${fmt(c.payout)}</b></td><td>${c.rule}</td>
    </tr>`).join('');
}

/* ---------- 理赔试算 ---------- */
const f = {
  code: $('#f-code'), amount: $('#f-amount'), mi: $('#f-mi'), social: $('#f-social'),
  physio: $('#f-physio'), plan: $('#f-plan'), noclaim: $('#f-noclaim'), limit: $('#f-limit'),
};

function toggleDynamic() {
  const code = f.code.value;
  $('#plan-field').classList.toggle('hidden', code !== '10003');
  $('#noclaim-field').classList.toggle('hidden', code !== '10002');
  const physioOn = $$('.scenario-group input[value="physio"]')[0].checked;
  $('#physio-field').classList.toggle('hidden', !physioOn);
}
f.code.addEventListener('change', toggleDynamic);
$$('.scenario-group input').forEach(i => i.addEventListener('change', toggleDynamic));

$('#claim-form').addEventListener('submit', async e => {
  e.preventDefault();
  const scenario = $$('.scenario-group input:checked').map(i => i.value);
  const payload = {
    insurance_code: f.code.value,
    medical_amount: f.amount.value,
    mi_amount: f.mi.value || 0,
    social: f.social.value,
    scenario,
    physio_amount: f.physio.value,
    plan_tier: f.plan.value,
    no_claim_years: f.noclaim.value,
    annual_limit: f.limit.value,
  };
  const res = await fetch('/api/adjudicate', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!data.ok) { alert('出错：' + data.error); return; }
  renderResult(data.result);
});

function renderResult(r) {
  $('#result-empty').classList.add('hidden');
  const box = $('#result-box');
  box.classList.remove('hidden');
  const badge = $('#r-conclusion');
  badge.textContent = r.conclusion;
  badge.className = 'badge ' + r.conclusion;
  $('#r-payout').textContent = fmt(r.payout);
  $('#r-rule').textContent = r.rule;
  $('#r-reason').textContent = r.reason;
  $('#r-trace').innerHTML = r.trace.split(' -> ').map(s => `<li>${s}</li>`).join('');
}

/* ---------- 批量试算 ---------- */
$('#batch-run').addEventListener('click', async () => {
  const file = $('#batch-file').files[0];
  if (!file) { alert('请先选择 CSV 文件'); return; }
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch('/api/batch', { method: 'POST', body: fd });
  const data = await res.json();
  if (!data.ok) { alert('出错：' + data.error); return; }
  $('#batch-result').classList.remove('hidden');
  $('#batch-stats').innerHTML = Object.entries(data.stats).map(([k, v]) =>
    `<span class="chip">${k}：${v}</span>`).join('');
  $('#batch-tbody').innerHTML = data.rows.map(r => {
    if (r.error) return `<tr><td>第${r.line}行</td><td colspan="5" style="color:var(--danger)">${r.error}</td></tr>`;
    return `<tr><td>${r.case_id}</td><td>${r.code}</td><td>${fmt(r.amount)}</td>
      <td><span class="badge ${r.conclusion}">${r.conclusion}</span></td>
      <td><b>${fmt(r.payout)}</b></td><td>${r.rule}</td></tr>`;
  }).join('');
});

/* ---------- 初始化 ---------- */
async function init() {
  const s = await (await fetch('/api/summary')).json();
  $('#meta-title').textContent = s.meta.title;
  $('#meta-subtitle').textContent = s.meta.subtitle + ' · ' + s.meta.track;
  renderKPIs(s.kpis);
  renderPipeline(s.meta);
  renderProducts(s.products);
  renderQuality(s.tables);
  renderAnomalies(s.anomalies);
  renderConclusion(s.conclusion_dist);
  renderAmount(s.amount_dist);

  const tc = await (await fetch('/api/testcases')).json();
  renderCases(tc.rows);

  // 报表页 KPI（复用一个更简的指标组）
  const rk = [
    ['有效数据率', pct(s.kpis.valid_rate), 'blue'],
    ['字段完整率', pct(s.kpis.completeness), 'teal'],
    ['标注准确率', pct(s.kpis.annotation_accuracy), 'green'],
    ['测试案例通过', s.kpis.test_pass + '/' + s.kpis.test_cases, 'amber'],
  ];
  $('#report-kpi').innerHTML = rk.map(([l, n, c]) =>
    `<div class="kpi ${c}"><div class="num">${n}</div><div class="lbl">${l}</div></div>`).join('');

  toggleDynamic();
}

init();
