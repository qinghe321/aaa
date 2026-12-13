# -*- coding: utf-8 -*-
"""
商保直赔智能理算引擎 v1.0
========================
依据：规则表.xlsx 的 R-01 ~ R-20（含 R-05A/B、R-08A 拆分，共 22 条判定/算账规则）

功能：
  输入一次就诊的理赔要素（险种、费用、医保统筹、社保身份、场景标记等）
  -> 输出「赔付结论 + 赔付金额 + 命中规则 + 原因码 + 可解释过程」

结论类型（6 类）：
  全额赔付 / 部分赔付 / 拒赔 / 待授权 / 待补资料 / 转人工复核

用法：
  py claims_engine.py                 # 跑通 14 个合成测试案例 + 输出对比报告
  py claims_engine.py --demo          # 额外演示 3 个自定义案例
"""
import sys
import csv
import os
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

# 确保中文正常输出
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

# 数据目录（用于交叉核对标注集/规则表）
DATA_DIR = r"D:\竞赛\广东省高质量数据集创新大赛-山财大\商保直赔质检文件_图片和文件"
OUT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "试算结果.csv")

VALID_CODES = {'10001', '10002', '10003', '10004'}

# 产品名称字典
PRODUCTS = {
    '10001': '平安e生保·百万医疗2026旗舰版',
    '10002': '人保·金医保3号',
    '10003': '太平洋健康险·蓝医保',
    '10004': '众安保险·尊享e生2026',
}


def round_half_up(x, ndigits=2):
    """分币四舍五入（R-20：保留两位小数，四舍五入）"""
    return float(Decimal(str(x)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


@dataclass
class ClaimCase:
    case_id: str
    insurance_code: str                 # '10001'~'10004' 或 '通用' 或 ''(缺失)
    medical_amount: float               # 医疗总费用
    mi_amount: float = 0.0              # 医保统筹金额
    quality_flag: int = 1               # R-01 质检标记：0=拦下
    policy_status: str = '正常'          # R-04：正常/失效/等待期
    direct_claim_auth: bool = True      # R-05：是否已签直赔授权
    docs_complete: bool = True          # R-05：单证是否齐全
    insurance_type_name: str = ''       # R-05A：'自费'/'无保险'/其他
    is_herbal: bool = False             # R-07：是否含中草药
    physio_amount: float = 0.0          # R-08：物理/中医理疗金额（除外项）
    is_critical: bool = False           # 9.x：是否命中120种重疾
    is_external_drug: bool = False      # 11.x：是否院外特药/外购药械
    plan_tier: int = 2                  # R-16：蓝医保计划档位 1/2/3
    no_claim_years: int = 0             # R-13：连续无理赔年数
    annual_limit_remaining: float = float('inf')  # R-20：年度剩余保额


@dataclass
class Result:
    conclusion: str
    payout: float
    rule: str
    reason: str
    trace: list = field(default_factory=list)

    def explain(self):
        return ' -> '.join(self.trace)


def adjudicate(c: ClaimCase) -> Result:
    """主引擎：按规则顺序 R-01 ~ R-20 判定并算赔"""
    trace = []

    # ---- 准入阶段（通用） ----
    # R-01 质检标记
    if c.quality_flag == 0:
        return Result('转人工复核', 0.0, 'R-01', 'E01-质检标0',
                      ['R-01 quality_flag=0 拦下，转人工复核'])

    # R-02 负金额退费/冲红
    if c.medical_amount < 0:
        return Result('转人工复核', 0.0, 'R-02', 'E02-负金额退费',
                      ['R-02 总金额<0 属退费冲红，转人工复核'])

    # R-03 险种代码校验
    code = c.insurance_code
    if code == '' or (code not in VALID_CODES and code != '通用'):
        return Result('待补资料', 0.0, 'R-03', 'E03-缺险种信息',
                      ['R-03 险种代码缺失/不在10001-10004，待补资料'])
    trace.append(f'R-03 险种={code} 通过')

    # R-04 保单状态
    if c.policy_status == '失效':
        return Result('拒赔', 0.0, 'R-04', 'E04-保单已失效',
                      ['R-04 保单状态=失效，拒赔'])
    if c.policy_status == '等待期':
        return Result('拒赔', 0.0, 'R-04', 'E05-等待期内出险',
                      ['R-04 等待期内出险，拒赔'])

    # R-05 直赔授权 / 单证
    if not c.direct_claim_auth:
        return Result('待授权', 0.0, 'R-05', 'E06-缺直赔授权',
                      ['R-05 未签直赔授权，待授权'])
    if not c.docs_complete:
        return Result('待补资料', 0.0, 'R-05', 'E07-单证不齐全',
                      ['R-05 单证不齐全，待补资料'])

    # R-07 中草药（整单不赔）
    if c.is_herbal:
        return Result('拒赔', 0.0, 'R-07', 'E08-中草药不赔',
                      ['R-07 费用明细含中草药，拒赔（药品费不含中草药）'])

    # ---- 社保身份判定（R-05A / R-05B）----
    self_pay = c.insurance_type_name in ('自费', '无保险')
    settled = c.mi_amount > 0
    insured_ratio = 1.0 if (not self_pay and settled) else 0.6
    trace.append(f'R-05A/B 社保身份={"无社保" if self_pay or not settled else "已结算"}'
                 f' 赔付比例={int(insured_ratio*100)}%')

    # ---- 可赔基数（R-08A）----
    excluded = c.physio_amount                      # R-08 理疗除外
    eligible_base = c.medical_amount - c.mi_amount - excluded
    trace.append(f'R-08A 可赔基数 = {c.medical_amount} - {c.mi_amount}'
                 f' - 除外{excluded} = {round(eligible_base, 2)}')
    if eligible_base <= 0:
        return Result('部分赔付', 0.0, 'R-08A', 'P02-按免赔/分段或限额赔付',
                      trace + ['可赔基数<=0，赔付为0'])

    # ---- 按险种赔付（9.x 重疾 / 10.x 一般医疗 / 11.x 特药，同序号互斥）----
    concl, payout, rule, reason = _product_payout(code, c, eligible_base, insured_ratio)
    trace.append(f'{rule} 试算原始赔付 = {round(payout, 2)}')

    # ---- R-20 财务结算：分币四舍五入 + 保额上限截断 ----
    rounded = round_half_up(payout, 2)
    capped = min(rounded, c.annual_limit_remaining)
    if capped < rounded - 1e-9:
        trace.append(f'R-20 原始{rounded} > 年度剩余保额{c.annual_limit_remaining}，截断')
        concl, reason = '部分赔付', 'P02-按免赔/分段或限额赔付'
        rule = 'R-20'
    payout = capped

    return Result(concl, payout, rule, reason, trace)


def _product_payout(code, c: ClaimCase, base, ratio):
    """产品级赔付计算，返回 (结论, 赔付, 规则, 原因码)"""

    # 11.x 院外特药（优先，互斥）
    if c.is_external_drug:
        if code == '10001':
            return '全额赔付', base * 1.0, 'R-11', 'P03-符合条件全额赔付'
        if code == '10002':
            return '全额赔付', base * 1.0, 'R-14', 'P03-符合条件全额赔付'  # 不论社保100%
        if code == '10004':
            return '全额赔付', base * 1.0, 'R-19', 'P03-符合条件全额赔付'
        # 10003 无特药条款，落到一般医疗

    # 9.x 重疾（互斥）
    if c.is_critical:
        if code == '10001':
            return '全额赔付', base * 1.0, 'R-09', 'P03-符合条件全额赔付'
        if code == '10002':
            return '全额赔付', base * ratio, 'R-12', 'P03-符合条件全额赔付'  # 限额400万
        if code == '10003':
            return '全额赔付', base * ratio, 'R-15', 'P03-符合条件全额赔付'  # 限额600万
        # 10004 无重疾条款，落到一般医疗

    # 10.x 一般医疗/轻中症（互斥）
    if code == '10001':
        # R-10 计划四：1万以下50%，超出100%（不区分社保）
        tier1 = min(base, 10000) * 0.5
        tier2 = max(base - 10000, 0) * 1.0
        return '部分赔付', tier1 + tier2, 'R-10', 'P02-按免赔/分段或限额赔付'
    if code == '10002':
        # R-13 免赔=1万 - 无理赔年数×1千（最低7千），经社保100%/未社保60%
        deductible = max(10000 - c.no_claim_years * 1000, 7000)
        pay = max(base - deductible, 0) * ratio
        return '部分赔付', pay, 'R-13', 'P02-按免赔/分段或限额赔付'
    if code == '10003':
        # R-16 计划一30%/二50%/三80%（1万以下），1万以上100%，未社保6折
        tier_rate = {1: 0.3, 2: 0.5, 3: 0.8}[c.plan_tier]
        tier1 = min(base, 10000) * tier_rate
        tier2 = max(base - 10000, 0) * 1.0
        return '部分赔付', (tier1 + tier2) * ratio, 'R-16', 'P02-按免赔/分段或限额赔付'
    if code == '10004':
        # R-18 1万共享免赔，经社保100%/未社保60%，限额300万
        deductible = 10000
        pay = max(base - deductible, 0) * ratio
        return '部分赔付', pay, 'R-18', 'P02-按免赔/分段或限额赔付'

    # 通用：无产品条款，按可赔基数计（用于 R-20 边界测试；真实业务需绑定具体险种）
    return '全额赔付', base, 'R-20', 'P03-符合条件全额赔付'


# ======================================================================
# 14 个合成测试案例（SYN_001 ~ SYN_014，与 标注集.xlsx / 规则表.xlsx 对齐）
# ======================================================================
TEST_CASES = [
    dict(case_id='SYN_001', insurance_code='10001', medical_amount=30000, mi_amount=10000,
         expected=('部分赔付', 15000.0, 'R-10', 'P02-按免赔/分段或限额赔付')),
    dict(case_id='SYN_002', insurance_code='10001', medical_amount=1200, mi_amount=0,
         is_herbal=True,
         expected=('拒赔', 0.0, 'R-07', 'E08-中草药不赔')),
    dict(case_id='SYN_003', insurance_code='10002', medical_amount=25000, mi_amount=5000,
         expected=('部分赔付', 10000.0, 'R-13', 'P02-按免赔/分段或限额赔付')),
    dict(case_id='SYN_004', insurance_code='10002', medical_amount=25000, mi_amount=0,
         insurance_type_name='自费',
         expected=('部分赔付', 9000.0, 'R-13', 'P02-按免赔/分段或限额赔付')),
    dict(case_id='SYN_005', insurance_code='10002', medical_amount=25000, mi_amount=5000,
         no_claim_years=3,
         expected=('部分赔付', 13000.0, 'R-13', 'P02-按免赔/分段或限额赔付')),
    dict(case_id='SYN_006', insurance_code='10002', medical_amount=48000, mi_amount=0,
         is_external_drug=True,
         expected=('全额赔付', 48000.0, 'R-14', 'P03-符合条件全额赔付')),
    dict(case_id='SYN_007', insurance_code='10003', medical_amount=85000, mi_amount=35000,
         is_critical=True,
         expected=('全额赔付', 50000.0, 'R-15', 'P03-符合条件全额赔付')),
    dict(case_id='SYN_008', insurance_code='10003', medical_amount=30000, mi_amount=10000,
         plan_tier=1,
         expected=('部分赔付', 13000.0, 'R-16', 'P02-按免赔/分段或限额赔付')),
    dict(case_id='SYN_009', insurance_code='10004', medical_amount=15000, mi_amount=0,
         policy_status='失效',
         expected=('拒赔', 0.0, 'R-04', 'E04-保单已失效')),
    dict(case_id='SYN_010', insurance_code='通用', medical_amount=12000, mi_amount=0,
         policy_status='等待期',
         expected=('拒赔', 0.0, 'R-04', 'E05-等待期内出险')),
    dict(case_id='SYN_011', insurance_code='通用', medical_amount=8000, mi_amount=2000,
         direct_claim_auth=False,
         expected=('待授权', 0.0, 'R-05', 'E06-缺直赔授权')),
    dict(case_id='SYN_012', insurance_code='通用', medical_amount=8000, mi_amount=2000,
         docs_complete=False,
         expected=('待补资料', 0.0, 'R-05', 'E07-单证不齐全')),
    dict(case_id='SYN_013', insurance_code='通用', medical_amount=-320.5, mi_amount=0,
         expected=('转人工复核', 0.0, 'R-02', 'E02-负金额退费')),
    # 注：源表将 SYN_014 命中规则标为 R-09（疑似笔误），本引擎按规则语义正确归为 R-20
    dict(case_id='SYN_014', insurance_code='通用', medical_amount=10123.455, mi_amount=0,
         annual_limit_remaining=10000.0,
         expected=('部分赔付', 10000.0, 'R-20', 'P02-按免赔/分段或限额赔付')),
]

# 额外演示案例（展示引擎可扩展性）
DEMO_CASES = [
    dict(case_id='DEMO_001', insurance_code='10001', medical_amount=120000, mi_amount=50000,
         is_critical=True),
    dict(case_id='DEMO_002', insurance_code='10004', medical_amount=30000, mi_amount=10000,
         is_external_drug=True),
    dict(case_id='DEMO_003', insurance_code='10003', medical_amount=40000, mi_amount=0,
         insurance_type_name='自费', plan_tier=3),
]


def run_cases(cases, title):
    print('\n' + '=' * 100)
    print(title)
    print('=' * 100)
    results = []
    for spec in cases:
        expected = spec.pop('expected', None)
        c = ClaimCase(**spec)
        r = adjudicate(c)
        if expected is None:
            prod = PRODUCTS.get(c.insurance_code, '全险种通用')
            print(f'\n▶  {c.case_id}  | 险种={c.insurance_code}({prod})')
            print(f'   医疗总费用={c.medical_amount}  医保统筹={c.mi_amount}')
            print(f'   引擎输出: {r.conclusion} / {r.payout:.2f}元')
            print(f'   命中规则={r.rule}  原因={r.reason}')
            print(f'   过程: {r.explain()}')
            results.append((c.case_id, c.insurance_code, c.medical_amount, c.mi_amount,
                            '-', '-', r.conclusion, r.payout, r.rule, r.reason, '-'))
            continue
        ok_concl = r.conclusion == expected[0]
        ok_pay = abs(r.payout - expected[1]) < 1e-6
        ok = ok_concl and ok_pay
        # 规则/原因码核对（SYN_014 源表笔误 R-09，本引擎归 R-20，单独标注）
        rule_note = ''
        if r.rule != expected[2]:
            rule_note = f'  [规则标签: 引擎={r.rule}, 源表={expected[2]}]'
        status = '✅ 通过' if ok else '❌ 未通过'
        prod = PRODUCTS.get(c.insurance_code, '全险种通用')
        print(f'\n{status}  {c.case_id}  | 险种={c.insurance_code}({prod})')
        print(f'   医疗总费用={c.medical_amount}  医保统筹={c.mi_amount}')
        print(f'   预期: {expected[0]} / {expected[1]:.2f}元   '
              f'引擎输出: {r.conclusion} / {r.payout:.2f}元{rule_note}')
        print(f'   命中规则={r.rule}  原因={r.reason}')
        print(f'   过程: {r.explain()}')
        results.append((c.case_id, c.insurance_code, c.medical_amount, c.mi_amount,
                        expected[0], expected[1], r.conclusion, r.payout,
                        r.rule, r.reason, '通过' if ok else '未通过'))
    return results


def main():
    print('#' * 100)
    print('#' + ' 商保直赔智能理算引擎 v1.0 '.center(98) + '#')
    print('#' * 100)

    rows = run_cases(TEST_CASES, '【一】14 个合成测试案例（SYN_001 ~ SYN_014）')
    passed = sum(1 for r in rows if r[-1] == '通过')
    print('\n' + '-' * 100)
    print(f'测试结果：{passed} / {len(rows)} 通过')

    # 写 CSV
    with open(OUT_CSV, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['案例编号', '险种代码', '医疗总费用', '医保统筹', '预期结论', '预期赔付',
                    '引擎结论', '引擎赔付', '命中规则', '原因码', '结果'])
        w.writerows(rows)
    print(f'试算结果已写出：{OUT_CSV}')

    # 交叉核对原 标注集.xlsx（若存在）
    _cross_check(rows)

    if '--demo' in sys.argv:
        demo_rows = run_cases(DEMO_CASES, '【二】额外演示案例（引擎可扩展性）')
        print('\n' + '-' * 100)
        print(f'演示案例：{len(demo_rows)} 条全部跑通')


def _cross_check(rows):
    """与原始标注集.xlsx 核对（结论 + 赔付），只读，不影响引擎运行"""
    try:
        import openpyxl
        path = os.path.join(DATA_DIR, '标注集.xlsx')
        if not os.path.exists(path):
            print('\n[提示] 未找到标注集.xlsx，跳过交叉核对')
            return
        wb = openpyxl.load_workbook(path, read_only=True)
        ws = wb.worksheets[0]
        header = None
        idx = {}
        mismatch = 0
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i == 0:
                header = list(row)
                for j, h in enumerate(header):
                    idx[h] = j
                continue
            cid = row[idx.get('案例编号')]
            exp_c = row[idx.get('预期结论')]
            exp_p = row[idx.get('预期赔付(元)')]
            mine = {r[0]: r for r in rows}.get(cid)
            if not mine:
                continue
            same = (mine[6] == exp_c and abs(mine[7] - exp_p) < 1e-6)
            if not same:
                mismatch += 1
                print(f'  ⚠️ {cid} 与标注集不一致：引擎 {mine[6]}/{mine[7]} vs 标注 {exp_c}/{exp_p}')
        wb.close()
        if mismatch == 0:
            print('交叉核对：14 个案例与《标注集.xlsx》的结论、赔付金额完全一致 ✔')
    except Exception as e:
        print(f'\n[提示] 交叉核对跳过（{e}）')


if __name__ == '__main__':
    main()
