#!/usr/bin/env python3
"""GitHub(med1-data)에서 만든 문제지·해설지·학습자료·전사본을 구글 드라이브 「01. KNU MED」에 골라서 올린다.

노트북(구글 드라이브 데스크톱이 켜져 있는 컴퓨터)에서 돌린다. 드라이브 폴더에 복사하면 구글 드라이브가 알아서 올린다.
- 처음 실행하면 이미 드라이브에 같은 파일이 있는 것은 「올림」으로 표시만 하고, 새로 생기거나 바뀐 파일만 고르게 보여 준다.
- 바뀐 파일을 올리면 드라이브의 예전 파일은 같은 폴더의 「이전판/」 으로 옮긴다(지우지 않음).
- 올린 기록: 드라이브 「01. KNU MED/_github 올린 기록.json」

사용
  python drive_upload.py                      고르는 화면 (번호를 골라 Enter, 마지막에 y 로 승인)
  python drive_upload.py --list               무엇이 새로 생겼는지 보기만
  python drive_upload.py --subject 정신건강의학 [--lectures 32-46] [--kind 문제지,해설지] [--yes]
                                              Claude 가 「정신건강의학 2차 범위 올려줘」를 받았을 때 쓰는 방식
  --drive "G:/내 드라이브/01. KNU MED"           드라이브 위치가 다르면
"""
import argparse, json, os, re, shutil, sys, unicodedata, urllib.parse, urllib.request

REPO = 'seohoe1031/med1-data'
DEFAULT_DRIVES = ['G:/내 드라이브/01. KNU MED', 'G:/My Drive/01. KNU MED']
SEM = {'1학기': '01. 본1-1 (26-1)', '2학기': '02. 본1-2 (26-2)'}
STATE = '_github 올린 기록.json'
nfc = lambda s: unicodedata.normalize('NFC', s)

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def target(path):
    """GitHub 경로 → (종류, 학기, 과목, 수업번호, 드라이브 안 상대 경로) 또는 None(올리지 않는 파일)"""
    a = path.split('/')
    if len(a) < 4 or a[1] not in SEM:
        return None
    top, sem, subj, rest = a[0], a[1], a[2], a[3:]
    name = rest[-1]
    lec = (re.match(r'^(\d\d)_', name) or re.match(r'^(\d\d)_', rest[0]) or [None, None])[1]
    base = f'{SEM[sem]}/{subj}'
    if top in ('문제지', '해설지'):
        folder = '02. 기출 문제지' if top == '문제지' else '03. 기출 정답·해설'
        if not name.lower().endswith('.pdf'):
            return None
        if len(rest) == 1:
            sub = '수업별' if top == '문제지' else ''
            kind = top
        elif rest[0] in ('시험별', '변형문제') and len(rest) == 2:
            sub, kind = rest[0], (top if rest[0] == '시험별' else '변형문제')
        else:
            return None
        return kind, sem, subj, lec, '/'.join(x for x in (base, folder, sub, name) if x)
    if top == '학습자료':
        if len(rest) == 1 and name.lower().endswith('.pdf'):
            return '학습자료', sem, subj, lec, f'{base}/09. 학습자료/{name}'
        if len(rest) == 3 and rest[1] == '전사본':
            return '전사본', sem, subj, lec, f'{base}/10. 전사본/{rest[0]}/{name}'
        return None          # 필기본(=필야 사본)·그림·md·json 은 올리지 않음
    if top == '자료실' and len(rest) == 1 and name.lower().endswith('.pdf'):
        return '학습자료', sem, subj, lec, f'{base}/09. 학습자료/{name}'
    return None


def get(url, raw=False):
    req = urllib.request.Request(url, headers={'User-Agent': 'med1-drive-upload', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read() if raw else json.load(r)


def subj_dir(drive, rel):
    """과목 폴더 이름이 드라이브와 조금 다르면(번호만 같으면) 드라이브 쪽 이름을 쓴다"""
    a = rel.split('/')
    semdir = os.path.join(drive, a[0])
    if os.path.isdir(semdir) and not os.path.isdir(os.path.join(semdir, a[1])):
        num = a[1].split('.')[0] + '.'
        for d in os.listdir(semdir):
            if d.startswith(num):
                a[1] = d
                break
    return os.path.join(drive, *a)


def parse_lecs(s):
    if not s:
        return None
    out = set()
    for part in s.split(','):
        if '-' in part:
            x, y = part.split('-'); out |= {f'{i:02d}' for i in range(int(x), int(y) + 1)}
        elif part.strip():
            out.add(f'{int(part):02d}')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--drive'); ap.add_argument('--list', action='store_true')
    ap.add_argument('--subject'); ap.add_argument('--lectures'); ap.add_argument('--kind')
    ap.add_argument('--yes', action='store_true')
    o = ap.parse_args()
    drive = o.drive or next((d for d in DEFAULT_DRIVES if os.path.isdir(d)), None)
    if not drive or not os.path.isdir(drive):
        sys.exit('구글 드라이브 「01. KNU MED」 폴더를 찾지 못했습니다. 구글 드라이브 데스크톱이 켜져 있는지 확인하거나 --drive 로 위치를 알려 주세요.')
    st_path = os.path.join(drive, STATE)
    state = json.load(open(st_path, encoding='utf-8')) if os.path.exists(st_path) else {}

    print('GitHub 에서 목록을 받는 중…')
    tree = get(f'https://api.github.com/repos/{REPO}/git/trees/main?recursive=1')
    items = []
    for b in tree['tree']:
        if b['type'] != 'blob':
            continue
        p = nfc(b['path']); t = target(p)
        if not t:
            continue
        kind, sem, subj, lec, rel = t
        if state.get(p) == b['sha']:
            continue
        dst = subj_dir(drive, rel)
        if p not in state and os.path.exists(dst) and os.path.getsize(dst) == b['size']:
            state[p] = b['sha']; continue          # 처음: 이미 드라이브에 같은 파일 → 기록만
        items.append(dict(path=p, sha=b['sha'], size=b['size'], kind=kind, sem=sem, subj=subj, lec=lec,
                          dst=dst, new=not os.path.exists(dst)))
    json.dump(state, open(st_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

    if o.subject or o.lectures or o.kind:
        lecs, kinds = parse_lecs(o.lectures), set((o.kind or '').split(',')) - {''}
        items = [i for i in items if (not o.subject or o.subject.replace(' ', '') in i['subj'].replace(' ', ''))
                 and (lecs is None or i['lec'] in lecs or i['lec'] is None) and (not kinds or i['kind'] in kinds)]
    if not items:
        print('새로 올릴 파일이 없습니다. (드라이브가 GitHub 와 같습니다)'); return

    groups = {}
    for i in items:
        groups.setdefault((i['sem'], i['subj'], i['kind']), []).append(i)
    keys = sorted(groups)
    print(f'\n새로 생기거나 바뀐 파일 {len(items)}개\n')
    for n, k in enumerate(keys, 1):
        g = groups[k]; nn = sum(1 for i in g if i['new'])
        lecs = sorted({i['lec'] for i in g if i['lec']})
        rng = f" · 수업 {lecs[0]}~{lecs[-1]}" if lecs else ''
        print(f'  {n:2d}) {k[0]} {k[1]} — {k[2]} {len(g)}개 (새 파일 {nn}, 바뀐 파일 {len(g) - nn}){rng}')
    if o.list:
        return
    if o.subject or o.lectures or o.kind:
        chosen = keys
    else:
        s = input('\n올릴 번호를 적어 주세요 (예: 1,3  /  전부는 a  /  그만은 Enter): ').strip().lower()
        if not s:
            print('아무것도 올리지 않았습니다.'); return
        chosen = keys if s == 'a' else [keys[int(x) - 1] for x in re.split(r'[,\s]+', s) if x.isdigit() and 0 < int(x) <= len(keys)]
    todo = [i for k in chosen for i in groups[k]]
    print(f'\n올릴 파일 {len(todo)}개:')
    for i in todo:
        print(f"   {'새' if i['new'] else '바뀜'}  {os.path.relpath(i['dst'], drive)}")
    if not o.yes and input('\n드라이브에 올릴까요? (y/n): ').strip().lower() != 'y':
        print('취소했습니다. 아무것도 올리지 않았습니다.'); return

    done = 0
    for i in todo:
        data = get(f"https://raw.githubusercontent.com/{REPO}/main/{urllib.parse.quote(i['path'])}", raw=True)
        os.makedirs(os.path.dirname(i['dst']), exist_ok=True)
        if os.path.exists(i['dst']):
            old = os.path.join(os.path.dirname(i['dst']), '이전판'); os.makedirs(old, exist_ok=True)
            stem, ext = os.path.splitext(os.path.basename(i['dst'])); k = 1
            to = os.path.join(old, stem + ext)
            while os.path.exists(to):
                k += 1; to = os.path.join(old, f'{stem} ({k}){ext}')
            shutil.move(i['dst'], to)
        with open(i['dst'], 'wb') as f:
            f.write(data)
        state[i['path']] = i['sha']; done += 1
        json.dump(state, open(st_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(f'\n{done}개를 드라이브 폴더에 넣었습니다. 구글 드라이브가 몇 분 안에 올립니다.')


if __name__ == '__main__':
    main()
