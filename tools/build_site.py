# -*- coding: utf-8 -*-
"""把 data.json 内联进模板，生成可直接双击打开的 docs/index.html。"""
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(ROOT, 'tools', 'template.html')
DATA = os.path.join(ROOT, 'docs', 'data.json')
OUT = os.path.join(ROOT, 'docs', 'index.html')


def main():
    payload = json.load(io.open(DATA, encoding='utf-8'))
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    tpl = io.open(TPL, encoding='utf-8').read()
    html = tpl.replace('__DATA__', raw)
    io.open(OUT, 'w', encoding='utf-8').write(html)
    print('站点：%s (%.0f KB)' % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == '__main__':
    main()
