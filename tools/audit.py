# -*- coding: utf-8 -*-
"""质检：输出每个条目命中的上下文片段，写 UTF-8 文件避免控制台乱码。"""
import io, os, sys, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_data as B
import lexicon

seasonings = [dict(e, kind='seasoning') for e in lexicon.SEASONINGS]
tools = [dict(e, kind='tool') for e in lexicon.TOOLS]
sm, tm = B.Matcher(seasonings), B.Matcher(tools)

want = sys.argv[1:] or ['sugar']
files = []
for dirpath, _d, names in os.walk(os.path.join(B.SOURCE, 'dishes')):
    if os.sep + 'template' in dirpath:
        continue
    files += [os.path.join(dirpath, n) for n in names if n.endswith('.md')]

out = []
for w in want:
    rows = []
    for path in sorted(files):
        d = B.parse_dish(path)
        text = B.clean_line(d['declared'])
        hits = sm.find(text)
        if w not in hits:
            continue
        ctx = []
        for word in set(hits[w]):
            for m in re.finditer(re.escape(word), text):
                a, b = max(0, m.start() - 12), min(len(text), m.end() + 12)
                ctx.append(text[a:b].replace('\n', ' '))
                break
        rows.append((d['title'], ctx))
    out.append('\n===== %s  命中 %d 篇 =====\n' % (w, len(rows)))
    for t, c in rows:
        out.append('  %-22s | %s\n' % (t[:22], ' ∥ '.join(c[:3])))

io.open('data/audit.txt', 'w', encoding='utf-8').write(''.join(out))
print('written', len(want), 'items')
