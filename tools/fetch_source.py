# -*- coding: utf-8 -*-
"""把上游 HowToCook 仓库克隆/更新到 .cache/HowToCook。"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(ROOT, '.cache', 'HowToCook')
REPO = 'https://github.com/Anduin2017/HowToCook.git'


def run(*args, **kw):
    return subprocess.run(args, check=kw.pop('check', True), **kw)


def main():
    if os.path.isdir(os.path.join(DEST, '.git')):
        print('更新已有缓存 …')
        run('git', '-C', DEST, 'fetch', '--depth', '1', 'origin', check=False)
        run('git', '-C', DEST, 'reset', '--hard', 'origin/HEAD', check=False)
    else:
        os.makedirs(os.path.dirname(DEST), exist_ok=True)
        print('克隆上游仓库 …')
        run('git', 'clone', '--depth', '1', REPO, DEST)
    print('commit:', subprocess.check_output(
        ['git', '-C', DEST, 'rev-parse', '--short', 'HEAD']).decode().strip())
    return 0


if __name__ == '__main__':
    sys.exit(main())
