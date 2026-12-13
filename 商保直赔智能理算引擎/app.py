# -*- coding: utf-8 -*-
"""
商保直赔智能质检与理算平台 —— Flask 后端
运行：py app.py  然后浏览器打开 http://127.0.0.1:5000
"""
import os
import io
import csv
import json
from collections import defaultdict

from flask import Flask, request, jsonify, render_template

from claims_engine import adjudicate, ClaimCase, TEST_CASES

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'),
            static_folder=os.path.join(BASE_DIR, 'static'))

# 载入预计算汇总数据
with open(os.path.join(BASE_DIR, 'data_summary.json'), encoding='utf-8') as f:
    SUMMARY = json.load(f)

SCENARIO_ALIASES = {
    # 英文键 -> 规范键
    'critical': 'critical', 'external_drug': 'external_drug', 'herbal': 'herbal',
    'physio': 'physio', 'invalid': 'invalid', 'waiting': 'waiting',
    'no_auth': 'no_auth', 'no_docs': 'no_docs',
    # 中文名 -> 规范键（批量 CSV 常用中文）
    '重疾': 'critical', '特药': 'external_drug', '院外特药': 'external_drug',
    '中草药': 'herbal', '理疗': 'physio', '物理理疗': 'physio', '中医理疗': 'physio',
    '保单失效': 'invalid', '失效': 'invalid', '等待期': 'waiting',
    '缺授权': 'no_auth', '缺直赔授权': 'no_auth',
    '单证不齐': 'no_docs', '单证不齐全': 'no_docs',
}


def _build_case(data):
    """把前端表单 JSON 映射为 ClaimCase"""
    scenario = [SCENARIO_ALIASES.get(s.strip(), s.strip()) for s in (data.get('scenario') or [])]
    physio_amount = 0.0
    if 'physio' in scenario:
        try:
            physio_amount = float(data.get('physio_amount') or 0)
        except ValueError:
            physio_amount = 0.0

    policy_status = '正常'
    if 'invalid' in scenario:
        policy_status = '失效'
    elif 'waiting' in scenario:
        policy_status = '等待期'

    insurance_type_name = ''
    if data.get('social') == 'self_pay':
        insurance_type_name = '自费'

    annual_limit = data.get('annual_limit')
    try:
        annual_limit = float(annual_limit) if annual_limit not in (None, '') else float('inf')
    except ValueError:
        annual_limit = float('inf')

    return ClaimCase(
        case_id=data.get('case_id') or 'WEB_001',
        insurance_code=str(data.get('insurance_code') or ''),
        medical_amount=float(data.get('medical_amount') or 0),
        mi_amount=float(data.get('mi_amount') or 0),
        policy_status=policy_status,
        direct_claim_auth=('no_auth' not in scenario),
        docs_complete=('no_docs' not in scenario),
        insurance_type_name=insurance_type_name,
        is_herbal=('herbal' in scenario),
        physio_amount=physio_amount,
        is_critical=('critical' in scenario),
        is_external_drug=('external_drug' in scenario),
        plan_tier=int(data.get('plan_tier') or 2),
        no_claim_years=int(data.get('no_claim_years') or 0),
        annual_limit_remaining=annual_limit,
    )


def _result_dict(c: ClaimCase):
    r = adjudicate(c)
    return {
        'case_id': c.case_id,
        'conclusion': r.conclusion,
        'payout': r.payout,
        'rule': r.rule,
        'reason': r.reason,
        'trace': r.explain(),
    }


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/summary')
def api_summary():
    return jsonify(SUMMARY)


@app.route('/api/adjudicate', methods=['POST'])
def api_adjudicate():
    data = request.get_json(force=True) or {}
    try:
        c = _build_case(data)
        r = _result_dict(c)
        return jsonify({'ok': True, 'result': r})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 400


@app.route('/api/testcases')
def api_testcases():
    rows = []
    for spec in TEST_CASES:
        kwargs = {k: v for k, v in spec.items() if k != 'expected'}
        c = ClaimCase(**kwargs)
        r = adjudicate(c)
        rows.append({
            'case_id': c.case_id,
            'insurance_code': c.insurance_code,
            'medical_amount': c.medical_amount,
            'mi_amount': c.mi_amount,
            'conclusion': r.conclusion,
            'payout': r.payout,
            'rule': r.rule,
            'reason': r.reason,
        })
    return jsonify({'ok': True, 'rows': rows})


@app.route('/api/batch', methods=['POST'])
def api_batch():
    """上传 CSV 批量试算 + 异常识别（列：险种代码,医疗总费用,医保统筹[,社保身份,场景,计划档位,无理赔年数]）"""
    if 'file' not in request.files:
        return jsonify({'ok': False, 'error': '未收到文件'}), 400
    file = request.files['file']
    raw = file.read().decode('utf-8-sig', errors='ignore')
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        return jsonify({'ok': False, 'error': 'CSV 为空或无表头'}), 400

    rows, stats = [], defaultdict(int)
    anomalies = defaultdict(int)
    for i, row in enumerate(reader, start=2):
        try:
            medical = float((row.get('医疗总费用') or '').strip() or 0)
            mi = float((row.get('医保统筹') or '').strip() or 0)
        except ValueError:
            rows.append({'line': i, 'error': '金额字段无法解析'})
            stats['error'] += 1
            continue

        code = (row.get('险种代码') or '').strip()
        scenario = [s.strip() for s in (row.get('场景') or '').replace('，', ',').split(',') if s.strip()]
        c = _build_case({
            'case_id': row.get('就诊号') or f'ROW_{i}',
            'insurance_code': code,
            'medical_amount': medical,
            'mi_amount': mi,
            'social': 'self_pay' if (row.get('社保身份') or '').strip() in ('自费', '无保险') else '',
            'scenario': scenario,
            'physio_amount': row.get('理疗金额'),
            'plan_tier': row.get('计划档位'),
            'no_claim_years': row.get('无理赔年数'),
        })
        r = adjudicate(c)
        rows.append({'line': i, 'case_id': c.case_id, 'code': code,
                     'amount': medical, 'mi': mi, 'conclusion': r.conclusion,
                     'payout': r.payout, 'rule': r.rule, 'reason': r.reason})
        stats[r.conclusion] += 1
        if r.conclusion in ('转人工复核', '拒赔', '待授权', '待补资料'):
            anomalies[r.reason] += 1

    return jsonify({'ok': True, 'rows': rows, 'stats': dict(stats), 'anomalies': dict(anomalies)})


@app.route('/api/sample_csv')
def api_sample_csv():
    content = (
        "就诊号,险种代码,医疗总费用,医保统筹,社保身份,场景,计划档位,无理赔年数,理疗金额\n"
        "A001,10001,30000,10000,,,,\n"
        "A002,10001,1200,0,,中草药,,\n"
        "A003,10002,25000,0,自费,,,\n"
        "A004,10002,48000,0,,特药,,\n"
        "A005,10003,85000,35000,,重疾,,\n"
        "A006,10004,15000,0,,保单失效,,\n"
        "A007,10002,-320.5,0,,,,\n"
    )
    return app.response_class(content, mimetype='text/csv',
                              headers={'Content-Disposition': 'attachment; filename=样例_批量试算.csv'})


if __name__ == '__main__':
    print('=' * 60)
    print('商保直赔智能质检与理算平台 已启动')
    print('请在浏览器打开： http://127.0.0.1:5000')
    print('=' * 60)
    app.run(host='127.0.0.1', port=5000, debug=False)
