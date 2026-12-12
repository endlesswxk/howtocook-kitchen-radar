# -*- coding: utf-8 -*-
"""把 HowToCook 的 Markdown 菜谱解析成「调料 / 厨具」统计数据集。

用法：
    python tools/fetch_source.py          # 先把上游仓库拉到 .cache/HowToCook
    python tools/build_data.py            # 生成 docs/data.json + data/report.md
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lexicon  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.environ.get('HTC_SOURCE', os.path.join(ROOT, '.cache', 'HowToCook'))
OUT_JSON = os.path.join(ROOT, 'docs', 'data.json')
OUT_REPORT = os.path.join(ROOT, 'data', 'report.md')

CATEGORY_CN = {
    'aquatic': '水产',
    'breakfast': '早餐',
    'condiment': '调料',
    'dessert': '甜品',
    'drink': '饮品',
    'meat_dish': '荤菜',
    'semi-finished': '半成品',
    'soup': '汤羹',
    'staple': '主食',
    'vegetable_dish': '素菜',
}

# 量词 / 数量：出现在词条后面时切掉
QTY = re.compile(
    r'[0-9０-９]+(?:\.[0-9]+)?\s*(?:g|kg|ml|l|克|千克|公斤|毫升|升|斤|两|个|只|根|片|瓣|颗|粒|'
    r'勺|汤匙|茶匙|小勺|大勺|杯|碗|把|小把|大把|块|条|段|张|袋|包|盒|瓶|罐|滴|撮|寸|cm|CM|厘米)?'
)
NOISE = re.compile(r'[*`>#~\[\]【】]|\s{2,}')


# --------------------------------------------------------------------------
# 匹配器
# --------------------------------------------------------------------------
class Matcher(object):
    def __init__(self, entries):
        self.entries = entries
        self.by_alias = {}
        self.excludes = []           # [(text, entry_id)]
        for e in entries:
            for a in sorted(set(e['aliases'] + [e['name']]), key=len, reverse=True):
                a = a.strip()
                if a:
                    self.by_alias.setdefault(a, e['id'])
            for x in e.get('exclude', []) or []:
                self.excludes.append((x, e['id']))
        # 长别名优先，保证「酱油」不被「油」抢走
        aliases = sorted(self.by_alias.keys(), key=len, reverse=True)
        self.regex = re.compile('|'.join(re.escape(a) for a in aliases))
        self.exclude_regex = (
            re.compile('|'.join(re.escape(x) for x, _ in sorted(self.excludes, key=lambda t: -len(t[0]))))
            if self.excludes else None
        )

    def find(self, text):
        """返回 {item_id: [命中的原词]}"""
        if not text:
            return {}
        s = text
        if self.exclude_regex is not None:
            # 用等长占位符屏蔽掉「油麦菜」这类含关键词但无关的词
            s = self.exclude_regex.sub(lambda m: '□' * len(m.group(0)), s)
        hits = defaultdict(list)
        for m in self.regex.finditer(s):
            hits[self.by_alias[m.group(0)]].append(m.group(0))
        return dict(hits)


def clean_line(line):
    s = NOISE.sub(' ', line)
    s = re.sub(r'[（(][^）)]*[）)]', ' ', s)      # 去掉括号补充说明
    s = QTY.sub(' ', s)
    s = re.sub(r'适量|若干|少许|适量即可|按需|可选|备用|若干克', ' ', s)
    return s


SECTION = re.compile(r'^##\s+(.+?)\s*$(.*?)(?=^##\s|\Z)', re.M | re.S)


def parse_dish(path):
    raw = io.open(path, encoding='utf-8').read()
    title = ''
    m = re.search(r'^#\s+(.+)$', raw, re.M)
    if m:
        title = m.group(1).strip()
    title = re.sub(r'的做法$', '', title).strip()

    sections = {}
    for name, body in SECTION.findall(raw):
        sections[name.strip()] = body

    declared = sections.get('必备原料和工具', '')
    calc = sections.get('计算', '')
    steps = ' '.join(v for k, v in sections.items() if k not in ('必备原料和工具', '计算'))

    difficulty = raw.count('★')
    cal = re.search(r'预估卡路里[:：]\s*([0-9]+)', raw)

    bullets = [l.strip()[2:] for l in declared.splitlines() if l.strip().startswith(('- ', '* '))]
    return dict(
        title=title,
        declared='\n'.join(bullets),
        calc=calc,
        steps=steps,
        difficulty=difficulty,
        calories=int(cal.group(1)) if cal else None,
        raw=raw,
    )


def main():
    seasonings = [dict(e, kind='seasoning') for e in lexicon.SEASONINGS]
    tools = [dict(e, kind='tool') for e in lexicon.TOOLS]
    sm = Matcher(seasonings)
    tm = Matcher(tools)

    files = []
    for dirpath, _dirs, names in os.walk(os.path.join(SOURCE, 'dishes')):
        if os.sep + 'template' in dirpath:
            continue
        for n in sorted(names):
            if n.endswith('.md'):
                files.append(os.path.join(dirpath, n))

    dishes = []
    hit_dishes = defaultdict(list)        # item_id -> [dish index]
    mentions = Counter()                  # item_id -> 全文提及次数
    unmatched = Counter()
    inferred_count = 0

    for path in sorted(files):
        d = parse_dish(path)
        rel = os.path.relpath(path, SOURCE).replace('\\', '/')
        parts = rel.split('/')
        cat = CATEGORY_CN.get(parts[1] if len(parts) > 2 else '', '其他')

        s_hits = sm.find(clean_line(d['declared']))
        t_hits = tm.find(clean_line(d['declared']))
        inferred = False
        if not s_hits:
            # 「必备原料」里一个调料都没写，才退回计算/步骤里找
            s_hits = sm.find(clean_line(d['calc'] + '\n' + d['steps']))
            inferred = bool(s_hits)
            inferred_count += 1 if inferred else 0
        if not t_hits:
            t_hits = tm.find(clean_line(d['calc'] + '\n' + d['steps']))

        idx = len(dishes)
        dishes.append(dict(
            name=d['title'], path=rel, category=cat, difficulty=d['difficulty'],
            calories=d['calories'],
            seasonings=sorted(s_hits), tools=sorted(t_hits),
            inferred=inferred,
        ))
        for i in s_hits:
            hit_dishes[i].append(idx)
            mentions[i] += len(s_hits[i])
        for i in t_hits:
            hit_dishes[i].append(idx)
            mentions[i] += len(t_hits[i])

        for line in d['declared'].splitlines():
            if len(clean_line(line).strip()) > 1 and not sm.find(clean_line(line)) and not tm.find(clean_line(line)):
                unmatched[line.strip()] += 1

    def items_payload(entries):
        out = []
        for e in entries:
            ids = hit_dishes.get(e['id'], [])
            out.append(dict(
                id=e['id'], name=e['name'], category=e['category'],
                baseline=bool(e.get('baseline')), pantry=bool(e.get('pantry')),
                count=len(ids), mentions=mentions.get(e['id'], 0), dishes=ids,
            ))
        out.sort(key=lambda x: -x['count'])
        return out

    season_payload = items_payload(seasonings)
    tool_payload = items_payload(tools)

    n = len(dishes)
    per_dish_season = [len(d['seasonings']) for d in dishes]
    per_dish_tool = [len(d['tools']) for d in dishes]

    # ---- 覆盖率：贪心选「调料 / 厨具」，看买多少样能解锁多少道菜 ----
    def coverage_curve(kind_key, entries_payload, extra_sets=None):
        """可做 = 该菜谱在 kind_key 里要求的全部条目都已购买（基础装备视为已具备）。"""
        need = []
        for d in dishes:
            req = set(i for i in d[kind_key]
                      if not _is_baseline(i, kind_key))
            need.append(req)
        bought = set()
        curve = []
        done = [False] * n
        total_done = sum(1 for r in need if not r)
        curve.append(dict(step=0, item=None, covered=total_done))
        for _ in range(len(entries_payload)):
            best, gain = None, 0
            for e in entries_payload:
                if e['id'] in bought:
                    continue
                g = 0
                for i, req in enumerate(need):
                    if done[i] or not req or e['id'] not in req:
                        continue
                    if req - bought - {e['id']}:
                        continue
                    g += 1
                if g > gain:
                    best, gain = e, g
            if not best or gain == 0:
                break
            bought.add(best['id'])
            for i, req in enumerate(need):
                if not done[i] and not (req - bought):
                    done[i] = True
            total_done = sum(1 for x in done if x)
            curve.append(dict(step=len(curve), item=best['id'], name=best['name'],
                              gain=gain, covered=total_done))
        return curve

    baseline_ids = {'seasoning': {e['id'] for e in seasonings if e.get('baseline')},
                    'tool': {e['id'] for e in tools if e.get('baseline')}}

    def _is_baseline(item_id, kind_key):
        return item_id in baseline_ids['seasoning' if kind_key == 'seasonings' else 'tool']

    stats = dict(
        dishCount=n,
        seasoningKinds=sum(1 for e in season_payload if e['count']),
        toolKinds=sum(1 for e in tool_payload if e['count']),
        avgSeasonings=round(sum(per_dish_season) / n, 2) if n else 0,
        medianSeasonings=sorted(per_dish_season)[n // 2] if n else 0,
        avgTools=round(sum(per_dish_tool) / n, 2) if n else 0,
        inferredDishes=inferred_count,
        perCategory=category_stats(dishes),
        seasoningCoverage=coverage_curve('seasonings', season_payload),
        toolCoverage=coverage_curve('tools', tool_payload),
        toolHeavy=sorted((dict(name=d['name'], path=d['path'], n=len(d['tools']),
                               tools=d['tools'], category=d['category']) for d in dishes),
                         key=lambda x: -x['n'])[:15],
        toolLight=sorted((dict(name=d['name'], path=d['path'], n=len(d['tools']),
                               category=d['category']) for d in dishes if len(d['tools']) > 0),
                         key=lambda x: x['n'])[:12],
        noToolDishes=sum(1 for d in dishes if not d['tools']),
        noSeasoningDishes=sum(1 for d in dishes if not d['seasonings']),
        unmatchedTop=[[k, v] for k, v in unmatched.most_common(40)],
    )

    payload = dict(
        meta=dict(
            generated=datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M'),
            source='https://github.com/Anduin2017/HowToCook',
            sourceCommit=git_commit(SOURCE),
            dishCount=n,
        ),
        dishes=dishes,
        seasonings=season_payload,
        tools=tool_payload,
        stats=stats,
    )

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    io.open(OUT_JSON, 'w', encoding='utf-8').write(
        json.dumps(payload, ensure_ascii=False, separators=(',', ':')))
    os.makedirs(os.path.dirname(OUT_REPORT), exist_ok=True)
    io.open(OUT_REPORT, 'w', encoding='utf-8').write(render_report(payload))

    print('菜谱 %d 篇；调料 %d 种；厨具 %d 种；未识别条目 %d 条'
          % (n, stats['seasoningKinds'], stats['toolKinds'], len(unmatched)))
    print('产出：%s (%d KB)' % (OUT_JSON, os.path.getsize(OUT_JSON) // 1024))
    print('Top 15 调料：' + '、'.join('%s(%d)' % (e['name'], e['count'])
                                   for e in season_payload[:15]))
    print('Top 12 厨具：' + '、'.join('%s(%d)' % (e['name'], e['count'])
                                   for e in tool_payload[:12]))


def git_commit(path):
    import subprocess
    try:
        return subprocess.check_output(['git', '-C', path, 'rev-parse', '--short', 'HEAD'],
                                       stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return ''


def category_stats(dishes):
    agg = defaultdict(lambda: dict(n=0, season=0, tool=0))
    for d in dishes:
        a = agg[d['category']]
        a['n'] += 1
        a['season'] += len(d['seasonings'])
        a['tool'] += len(d['tools'])
    out = []
    for k, v in agg.items():
        out.append(dict(category=k, n=v['n'],
                        avgSeasonings=round(v['season'] / v['n'], 2),
                        avgTools=round(v['tool'] / v['n'], 2)))
    out.sort(key=lambda x: -x['n'])
    return out


def render_report(p):
    s = p['stats']
    lines = []
    lines.append('# HowToCook 调料 · 厨具使用频次报告\n')
    lines.append('数据源：%s（commit `%s`），生成于 %s，共 %d 篇菜谱。\n'
                 % (p['meta']['source'], p['meta']['sourceCommit'], p['meta']['generated'], s['dishCount']))
    lines.append('## 调料 Top 30\n')
    lines.append('| # | 调料 | 分类 | 菜谱数 | 覆盖率 |')
    lines.append('|---|------|------|--------|--------|')
    for i, e in enumerate(p['seasonings'][:30], 1):
        lines.append('| %d | %s | %s | %d | %.1f%% |'
                     % (i, e['name'], e['category'], e['count'], 100.0 * e['count'] / s['dishCount']))
    lines.append('\n## 厨具 Top 20\n')
    lines.append('| # | 厨具 | 分类 | 菜谱数 | 覆盖率 |')
    lines.append('|---|------|------|--------|--------|')
    for i, e in enumerate(p['tools'][:20], 1):
        lines.append('| %d | %s | %s | %d | %.1f%% |'
                     % (i, e['name'], e['category'], e['count'], 100.0 * e['count'] / s['dishCount']))
    lines.append('\n## 买齐前 N 样调料，能做的菜\n')
    lines.append('| 买到第 N 样 | 新增 | 可做菜谱 | 占比 |')
    lines.append('|---|---|---|---|')
    for row in s['seasoningCoverage'][:21]:
        if row['step'] == 0:
            continue
        lines.append('| %d | %s | %d | %.1f%% |'
                     % (row['step'], row.get('name', ''), row['covered'],
                        100.0 * row['covered'] / s['dishCount']))
    lines.append('\n## 分品类\n')
    lines.append('| 分类 | 菜谱数 | 平均调料 | 平均厨具 |')
    lines.append('|---|---|---|---|')
    for c in s['perCategory']:
        lines.append('| %s | %d | %.2f | %.2f |' % (c['category'], c['n'], c['avgSeasonings'], c['avgTools']))
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    main()
