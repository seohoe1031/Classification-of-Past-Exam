#!/usr/bin/env python3
"""과목마다·종류마다 자료를 zip 으로 묶어 Release 「downloads」 에 올리고, 앱이 읽는 목록(_자동관리/app/downloads.json)을 쓴다.
앱 「전체 내려받기」 창이 이 목록으로 학기별·과목별·종류별 압축을 보여 준다 (로그인 없이도 받는다).

  python3 _자동관리/tools/download_zips.py build [--dry] [--only 인체감염학]     # .github/workflows/download-zips.yml 이 돌린다

- 2학기: 기출 문제지(문제지/) · 정답·해설지(해설지/) · 학습자료(완성 PDF) · 필기본 · 전사본 · 정리본(자료실/)
- 1학기: `1학기/목록.json` 의 종류(교과서·기출·수업·과제)대로, 「지워도 될 것」은 뺀다
- 바뀐 묶음만 다시 만든다: 파일 목록(경로·sha) 지문이 같으면 건너뜀
- sparse + blob:none 으로 받은 저장소에서 돈다. 과목 하나씩 받고, 묶고, 올리고, 비운다. `git ls-tree -l` 은 쓰지 않는다(blob 을 전부 받아 옴)
"""
import argparse, datetime as dt, json, os, re, subprocess, sys, zipfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import subjects as SJ  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
STATE = '_자동관리/app/downloads.json'
LIST1 = '1학기/목록.json'
TAG = 'downloads'
PART = 1900 * 1024 * 1024          # Release 파일 하나 2GB 까지
SLUG = {'생리학': 'physiology', '해부학': 'anatomy', '면역학': 'immunology', '병리학': 'pathology', '병원체학': 'microbiology',
        '약리학총론': 'pharmacology', '기초의학종합': 'basic-medicine',
        '진단의기본': 'diagnosis', '치료의기본': 'treatment', '인체감염학': 'infection', '정신건강의학': 'psychiatry',
        '신경학': 'neurology', '호흡기·알레르기병학': 'respiratory', '사례바탕의료인문1': 'humanities'}
# 종류: (id, 보이는 이름, 파일 이름에 쓰는 말)
TYPES2 = [('q', '기출 문제지', 'gichul'), ('a', '정답·해설지', 'answers'), ('s', '학습자료', 'study'),
          ('n', '필기본', 'notes'), ('t', '전사본', 'transcripts'), ('j', '정리본', 'summaries')]
TYPES1 = [('기출', '기출', 'gichul'), ('수업', '수업 자료·필기·정리', 'lecture'), ('교과서', '교과서', 'textbook'), ('과제', '과제·실습', 'homework')]
DEFLATE = {'.txt', '.md', '.csv', '.hwp', '.doc', '.xls', '.ppt', '.rtf', '.html', '.htm', '.json', '.svg', '.srt'}
KST = dt.timezone(dt.timedelta(hours=9))


def run(*a, check=True):
    r = subprocess.run(a, cwd=ROOT, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise SystemExit(f'실패: {" ".join(a)}\n{r.stderr}')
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
        mode, typ, sha = meta.split()
        if typ == 'blob': out[path] = sha
    return out


def plan2(tr, no, show):
    """2학기 과목 하나 → {종류: [(저장소 경로, zip 안 경로)]}, 받을 sparse 패턴"""
    d = f'2학기/{no:02d}. {show}'
    got = {t[0]: [] for t in TYPES2}
    for p in tr:
        name = p.rsplit('/', 1)[-1]
        if name == 'README.md' or name == '.gitkeep': continue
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
    """1학기 과목 하나 → {종류: [...]}. 목록.json 의 과목 이름은 폴더 이름(띄어 쓴 이름)"""
    sd = m.get('subjects', {}).get(show) or m.get('subjects', {}).get(key) or {}
    got = {t[0]: [] for t in TYPES1}
    name = show if show in m.get('subjects', {}) else key
    for it in sd.get('items', []):
        p = it['path']
        if it.get('state') == 'del' or p not in tr or not p.startswith(f'1학기/{name}/'): continue
        k = it.get('kind') if it.get('kind') in got else '수업'
        got[k].append((p, p[len(f'1학기/{name}/'):]))
    return got, [f'/1학기/{name}/']


def release_assets(dry):
    if dry: return set()
    if subprocess.run(['gh', 'release', 'view', TAG], cwd=ROOT, capture_output=True).returncode != 0:
        run('gh', 'release', 'create', TAG, '--title', '전체 내려받기 · 과목별·종류별 압축', '--latest=false',
            '--notes', '앱 「전체 내려받기」 창이 여기 있는 압축을 줍니다. 자동으로 다시 만들어지니 손으로 고치지 마세요.')
    return {a['name'] for a in json.loads(run('gh', 'release', 'view', TAG, '--json', 'assets'))['assets']}


def save_state(st, dry):
    st['updated'] = dt.datetime.now(KST).strftime('%Y-%m-%d %H:%M')
    st['bundles'].sort(key=lambda b: (b['sem'], b['no'], b['order'], b.get('part', 0)))
    text = json.dumps(st, ensure_ascii=False, indent=1) + '\n'
    (ROOT / STATE).parent.mkdir(parents=True, exist_ok=True)     # sparse 로 받으면 파일이 아직 없을 때 폴더도 없다
    (ROOT / STATE).write_text(text, 'utf-8')
    if dry: return
    run('git', 'add', '--sparse', STATE)
    if not run('git', 'status', '--porcelain', '--', STATE).strip(): return
    run('git', 'commit', '-q', '-m', '전체 내려받기 압축 목록')
    for _ in range(4):
        if subprocess.run(['git', 'push', '-q', 'origin', 'HEAD:main'], cwd=ROOT, capture_output=True).returncode == 0:
            return
        run('git', 'fetch', '-q', '--depth=1', 'origin', 'main')       # 다른 커밋이 먼저 들어옴 → 그 위에 다시
        run('git', 'reset', '-q', '--hard', 'origin/main')
        (ROOT / STATE).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / STATE).write_text(text, 'utf-8')
        run('git', 'add', '--sparse', STATE); run('git', 'commit', '-q', '-m', '전체 내려받기 압축 목록')
    raise SystemExit('목록을 푸시하지 못함')


def split(files):
    parts, cur, size = [], [], 0
    for f in files:
        n = (ROOT / f[0]).stat().st_size
        if cur and size + n > PART:
            parts.append(cur); cur, size = [], 0
        cur.append(f); size += n
    if cur: parts.append(cur)
    return parts


def build(dry, only=None):
    tr = tree()
    m1 = json.loads((ROOT / LIST1).read_text('utf-8')) if (ROOT / LIST1).exists() else {}
    st = json.loads((ROOT / STATE).read_text('utf-8')) if (ROOT / STATE).exists() else {}
    st = {'tag': TAG, 'bundles': st.get('bundles', [])}
    have = release_assets(dry)
    base = [l for l in run('git', 'sparse-checkout', 'list', check=False).splitlines() if l.strip()]
    out_dir = ROOT / 'work' / 'zips'; out_dir.mkdir(parents=True, exist_ok=True)
    old = {}
    for b in st['bundles']: old.setdefault((b['sem'], b['no'], b['type']), []).append(b)
    keep, fresh = set(), []

    for sem in (1, 2):
        types = TYPES1 if sem == 1 else TYPES2
        for no, (key, show) in enumerate(SJ.ORDER[sem], 1):
            got, pats = plan1(tr, m1, key, show) if sem == 1 else plan2(tr, no, show)
            skip = bool(only) and only not in (key, show)
            todo = []
            for order, (tid, tlabel, tslug) in enumerate(types):
                files = sorted(got[tid])
                prev = old.get((sem, no, tid), [])
                if not files: continue
                fp = fnv('\n'.join(f'{p} {tr[p]}' for p, _ in files))
                if skip or (prev and all(b['fp'] == fp and (dry or b['asset'] in have) for b in prev)):
                    fresh += prev; keep |= {b['asset'] for b in prev}; continue
                todo.append((order, tid, tlabel, tslug, files, fp))
            if not todo:
                continue
            print(f'{sem}학기 {no:02d}. {show}: ' + ', '.join(f'{t[2]} {len(t[4])}개' for t in todo)); sys.stdout.flush()
            if base:
                run('git', 'sparse-checkout', 'set', '--no-cone', *base, *pats)
            for order, tid, tlabel, tslug, files, fp in todo:
                top = f'{no:02d}. {show} - {tlabel}'
                groups = split(files)
                for k, grp in enumerate(groups, 1):
                    many = len(groups) > 1
                    asset = f'knu1-{sem}-{no:02d}-{SLUG.get(key, "subject")}-{tslug}' + (f'-part{k}' if many else '') + '.zip'
                    zp = out_dir / asset
                    with zipfile.ZipFile(zp, 'w', allowZip64=True) as z:
                        for src, rel in grp:
                            f = ROOT / src
                            if not f.exists(): raise SystemExit(f'파일을 받지 못함: {src}')
                            comp = zipfile.ZIP_DEFLATED if f.suffix.lower() in DEFLATE else zipfile.ZIP_STORED
                            z.write(f, f'{top}/{rel}', compress_type=comp)
                    size = zp.stat().st_size
                    if not dry:
                        run('gh', 'release', 'upload', TAG, f'{zp}#{top}' + (f' ({k}／{len(groups)})' if many else '') + '.zip', '--clobber')
                        zp.unlink()
                    b = {'sem': sem, 'no': no, 'subject': show, 'type': tid, 'label': tlabel, 'order': order, 'asset': asset,
                         'size': size, 'count': len(grp), 'fp': fp}
                    if many: b['part'] = k; b['parts'] = len(groups)
                    fresh.append(b); keep.add(asset)
            if base:
                run('git', 'sparse-checkout', 'set', '--no-cone', *base)   # 디스크 비우기
            st['bundles'] = fresh + [b for bs in old.values() for b in bs if b['asset'] not in keep and (b['sem'], b['no']) > (sem, no)]
            save_state(st, dry)                                            # 과목마다 적어 두면 중간에 멈춰도 다음에 이어서

    st['bundles'] = fresh
    if not dry:
        for a in sorted(have - keep):
            if a.startswith('knu1-'):
                run('gh', 'release', 'delete-asset', TAG, a, '--yes', check=False)
    save_state(st, dry)
    print(f'끝: 압축 {len(fresh)}개, {sum(b["size"] for b in fresh) / 1e6:.0f}MB')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('--dry', action='store_true', help='올리지 않고 work/zips 에 만들기만')
    b.add_argument('--only', help='이 과목만 (시험용)')
    o = ap.parse_args()
    build(o.dry, o.only)
