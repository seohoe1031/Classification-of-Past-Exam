#!/usr/bin/env python3
"""저장소 자료를 구글 드라이브에 「학기 / 과목 / 종류」 폴더로 정리해 복사하고, 앱이 읽는 폴더 링크 목록(_자동관리/app/downloads.json)을 쓴다.
앱 「전체 내려받기」 창이 이 목록으로 학기·과목·종류별 드라이브 폴더를 연다 (드라이브에서 폴더째 내려받기).

  python3 _자동관리/tools/drive_sync.py sync [--dry] [--only 인체감염학]      # .github/workflows/drive-sync.yml 이 돌린다

드라이브 모양 (맨 위 폴더 이름은 DRIVE_ROOT, 기본 「본과 1학년 자료」):
  2학기/03. 인체감염학/기출 문제지 · 정답·해설지 · 학습자료 · 필기본 · 전사본 · 정리본
  1학기/01. 생리학/기출 · 수업 자료·필기·정리 · 교과서 · 과제·실습        (`1학기/목록.json` 의 종류대로, 「지워도 될 것」은 뺌)

- rclone 을 쓴다. 리모트 이름은 `gdrive` (저장소 Secret `RCLONE_CONFIG` 에 rclone.conf 내용).
- 바뀐 묶음만 복사한다: 파일 목록(경로·sha) 지문이 같으면 건너뜀. 복사는 `rclone sync --checksum` 이라 그 안에서도 바뀐 파일만 올라간다.
- sparse + blob:none 으로 받은 저장소에서 돈다. 과목 하나씩 받고, 복사하고, 비운다. `git ls-tree -l` 은 쓰지 않는다(blob 을 전부 받아 옴).
- 드라이브에서 사람이 손으로 넣은 파일은 이 폴더들 안에서는 다음 복사 때 지워진다(저장소와 똑같이 맞춤). 따로 둘 자료는 맨 위 폴더 밖에.
"""
import argparse, datetime as dt, json, os, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import subjects as SJ  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
STATE = '_자동관리/app/downloads.json'
LIST1 = '1학기/목록.json'
REMOTE = os.environ.get('DRIVE_REMOTE', 'gdrive')
DROOT = os.environ.get('DRIVE_ROOT', '본과 1학년 자료')
# 종류: (id, 드라이브 폴더 이름)
TYPES2 = [('q', '기출 문제지'), ('a', '정답·해설지'), ('s', '학습자료'), ('n', '필기본'), ('t', '전사본'), ('j', '정리본')]
TYPES1 = [('기출', '기출'), ('수업', '수업 자료·필기·정리'), ('교과서', '교과서'), ('과제', '과제·실습')]
KST = dt.timezone(dt.timedelta(hours=9))


def run(*a, check=True, cwd=ROOT):
    r = subprocess.run(a, cwd=cwd, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise SystemExit(f'실패: {" ".join(a)}\n{r.stderr[-2000:]}')
    return r.stdout


def fnv(text):
    h = 0x811c9dc5
    for b in text.encode('utf-8'):
        h = ((h ^ b) * 0x01000193) & 0xffffffff
    return f'{h:08x}'


def tree():
    """{경로: sha} — 크기는 묻지 않는다"""
    out = {}
    for line in run('git', '-c', 'core.quotepath=false', 'ls-tree', '-r', '-z', 'HEAD').split('\0'):
        if not line: continue
        meta, path = line.split('\t', 1)
        _, typ, sha = meta.split()
        if typ == 'blob': out[path] = sha
    return out


def plan2(tr, no, show):
    """2학기 과목 하나 → {종류: [(저장소 경로, 드라이브 폴더 안 경로)]}, 받을 sparse 패턴"""
    d = f'2학기/{no:02d}. {show}'
    got = {t[0]: [] for t in TYPES2}
    for p in tr:
        name = p.rsplit('/', 1)[-1]
        if name in ('README.md', '.gitkeep'): continue
        if p.startswith(f'문제지/{d}/'): got['q'].append((p, p[len(f'문제지/{d}/'):]))
        elif p.startswith(f'해설지/{d}/'): got['a'].append((p, p[len(f'해설지/{d}/'):]))
        elif p.startswith(f'자료실/{d}/'): got['j'].append((p, p[len(f'자료실/{d}/'):]))
        elif p.startswith(f'학습자료/{d}/'):
            rel = p[len(f'학습자료/{d}/'):]
            seg = rel.split('/')
            if len(seg) == 1 and rel.lower().endswith('.pdf'): got['s'].append((p, rel))
            elif len(seg) >= 3 and seg[1] == '필기본': got['n'].append((p, f'{seg[0]}/' + '/'.join(seg[2:])))
            elif len(seg) >= 3 and seg[1] == '전사본' and not name.endswith('.json'): got['t'].append((p, f'{seg[0]}/' + '/'.join(seg[2:])))
    pats = [f'/문제지/{d}/', f'/해설지/{d}/', f'/자료실/{d}/', f'/학습자료/{d}/*.pdf', f'/학습자료/{d}/*/필기본/', f'/학습자료/{d}/*/전사본/']
    return got, pats


def plan1(tr, m, key, show):
    """1학기 과목 하나. 목록.json 의 과목 이름은 폴더 이름(띄어 쓴 이름)"""
    subs = m.get('subjects', {})
    name = show if show in subs else key
    got = {t[0]: [] for t in TYPES1}
    for it in subs.get(name, {}).get('items', []):
        p = it['path']
        if it.get('state') == 'del' or p not in tr or not p.startswith(f'1학기/{name}/'): continue
        k = it.get('kind') if it.get('kind') in got else '수업'
        rel = p[len(f'1학기/{name}/'):]
        got[k].append((p, rel))
    return got, [f'/1학기/{name}/']


def save_state(st, dry):
    st['updated'] = dt.datetime.now(KST).strftime('%Y-%m-%d %H:%M')
    st['bundles'].sort(key=lambda b: (b['sem'], b['no'], b['order']))
    text = json.dumps(st, ensure_ascii=False, indent=1) + '\n'
    (ROOT / STATE).parent.mkdir(parents=True, exist_ok=True)     # sparse 로 받으면 파일이 아직 없을 때 폴더도 없다
    (ROOT / STATE).write_text(text, 'utf-8')
    if dry: return
    run('git', 'add', '--sparse', STATE)
    if not run('git', 'status', '--porcelain', '--', STATE).strip(): return
    run('git', 'commit', '-q', '-m', '전체 내려받기(드라이브) 폴더 목록')
    for _ in range(4):
        if subprocess.run(['git', 'push', '-q', 'origin', 'HEAD:main'], cwd=ROOT, capture_output=True).returncode == 0:
            return
        run('git', 'fetch', '-q', '--depth=1', 'origin', 'main')       # 다른 커밋이 먼저 들어옴 → 그 위에 다시
        run('git', 'reset', '-q', '--hard', 'origin/main')
        (ROOT / STATE).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / STATE).write_text(text, 'utf-8')
        run('git', 'add', '--sparse', STATE); run('git', 'commit', '-q', '-m', '전체 내려받기(드라이브) 폴더 목록')
    raise SystemExit('목록을 푸시하지 못함')


def folder_ids():
    """드라이브 폴더 경로 → 주소. 맨 위 폴더는 「링크가 있는 모든 사용자 보기」로 공유한다(아래 폴더는 물려받음)."""
    url = lambda i: f'https://drive.google.com/drive/folders/{i}'
    ids = {}
    for e in json.loads(run('rclone', 'lsjson', '--dirs-only', '-R', '--max-depth', '3', f'{REMOTE}:{DROOT}') or '[]'):
        if e.get('ID'): ids[e['Path']] = url(e['ID'])
    root = run('rclone', 'link', f'{REMOTE}:{DROOT}').strip().split('?')[0]
    return root, ids


def sync(dry, only=None):
    tr = tree()
    m1 = json.loads((ROOT / LIST1).read_text('utf-8')) if (ROOT / LIST1).exists() else {}
    st = json.loads((ROOT / STATE).read_text('utf-8')) if (ROOT / STATE).exists() else {}
    old = {(b['sem'], b['no'], b['type']): b for b in st.get('bundles', []) if b.get('dir')}
    base = [l for l in run('git', 'sparse-checkout', 'list', check=False).splitlines() if l.strip()]
    stage = ROOT / 'work' / 'drive'
    fresh, gone = [], dict(old)

    for sem in (1, 2):
        types = TYPES1 if sem == 1 else TYPES2
        for no, (key, show) in enumerate(SJ.ORDER[sem], 1):
            got, pats = plan1(tr, m1, key, show) if sem == 1 else plan2(tr, no, show)
            skip = bool(only) and only not in (key, show)
            todo = []
            for order, (tid, tname) in enumerate(types):
                files = sorted(got[tid])
                if not files: continue
                fp = fnv('\n'.join(f'{p} {tr[p]}' for p, _ in files))
                prev = gone.pop((sem, no, tid), None)
                b = {'sem': sem, 'no': no, 'subject': show, 'type': tid, 'label': tname, 'order': order, 'count': len(files), 'fp': fp,
                     'dir': f'{sem}학기/{no:02d}. {show}/{tname}'}
                if skip or (prev and prev.get('fp') == fp and prev.get('dir') == b['dir']):
                    if prev: fresh.append(dict(b, fp=prev['fp'], count=prev['count'], url=prev.get('url', '')))
                    continue
                todo.append((b, files))
            if not todo: continue
            print(f'{sem}학기 {no:02d}. {show}: ' + ', '.join(f'{b["label"]} {len(f)}개' for b, f in todo)); sys.stdout.flush()
            if base:
                run('git', 'sparse-checkout', 'set', '--no-cone', *base, *pats)
            for b, files in todo:
                shutil.rmtree(stage, ignore_errors=True)
                for src, rel in files:
                    f = ROOT / src
                    if not f.exists(): raise SystemExit(f'파일을 받지 못함: {src}')
                    dst = stage / rel; dst.parent.mkdir(parents=True, exist_ok=True)
                    try: os.link(f, dst)
                    except OSError: shutil.copy2(f, dst)
                if not dry:
                    run('rclone', 'sync', str(stage), f'{REMOTE}:{DROOT}/{b["dir"]}', '--checksum', '--transfers', '8', '--retries', '5', '--low-level-retries', '10')
                shutil.rmtree(stage, ignore_errors=True)
                fresh.append(b)
            if base:
                run('git', 'sparse-checkout', 'set', '--no-cone', *base)   # 디스크 비우기
            # 과목마다 적어 둔다 (중간에 멈춰도 다음에 이어서). 아직 안 본 과목은 예전 기록 그대로
            st_now = {'bundles': fresh + [dict(b) for b in gone.values() if (b['sem'], b['no']) > (sem, no)]}
            _write(st, st_now, dry, partial=True)

    if not dry:
        for b in gone.values():                                           # 저장소에서 없어진 묶음은 드라이브에서도 지움
            run('rclone', 'purge', f'{REMOTE}:{DROOT}/{b["dir"]}', check=False)
    _write(st, {'bundles': fresh}, dry, partial=False)
    print(f'끝: 폴더 {len(fresh)}개')


def _write(st, now, dry, partial):
    out = {'kind': 'drive', 'root': st.get('root', ''), 'sems': st.get('sems', {}), 'subjects': st.get('subjects', []), 'bundles': now['bundles']}
    if not dry and not partial:
        root, ids = folder_ids()
        out['root'] = root
        out['sems'] = {str(s): ids.get(f'{s}학기', '') for s in (1, 2) if ids.get(f'{s}학기')}
        subs = {}
        for b in out['bundles']:
            b['url'] = ids.get(b['dir'], b.get('url', ''))
            subs[(b['sem'], b['no'])] = {'sem': b['sem'], 'no': b['no'], 'subject': b['subject'], 'url': ids.get(b['dir'].rsplit('/', 1)[0], '')}
        out['subjects'] = [subs[k] for k in sorted(subs)]
    save_state(out, dry)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('sync'); b.add_argument('--dry', action='store_true', help='드라이브에 올리지 않고 목록만')
    b.add_argument('--only', help='이 과목만 (시험용)')
    o = ap.parse_args()
    sync(o.dry, o.only)
