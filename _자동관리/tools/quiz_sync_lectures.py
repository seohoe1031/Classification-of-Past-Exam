"""기출 분류 → 기출 풀이 앱 수업 맞추기.

`_자동관리/분류/<과목>/<시험id>.json` 에서 문항의 수업을 바꾸면(classify.py set),
`_자동관리/quiz/<과목키>/bank.json` 의 같은 기출 문항(k='p') 수업 번호(l)도 따라 바꾼다.
- 문항 찾기: bank 의 exams[].t 날짜("2023 1차 (10/26)") → 시험id 앞 6자리(231026), 번호 n.
  exams 가 없는 bank 는 그해(y) 분류 시험이 하나뿐일 때만 그 시험으로 본다.
- 수업 번호: 과목정보 merged_into → quiz/index.json 의 alias 순서로 앱 번호로 바꾼다.
  앱에 없는 수업(dropped 등)이거나 시험·문항을 못 찾으면 건드리지 않고 알린다.
- 문항 수업 번호는 quiz/index.json 에서 "sync_lectures": true 인 과목만 바꾼다(앱 문제 은행을 따로 손본 과목을 덮어쓰지 않도록).
  --dry 로 돌리면 모든 과목의 차이를 보여 주기만 한다.
- 과목정보에서 "exam": false 인 강의·CP 수업(실습 제외)은 앱 번호로 바꿔 index.json 의 "noexam" 에 적는다
  → 앱 수업 목록에 「미출제」 표시(문항은 그대로 풀 수 있음). 과목정보 memo 가 noexam_memo 로 따라간다.
- 문항 내용·정답·해설·변형문제는 건드리지 않는다. 바뀐 게 없으면 파일을 다시 쓰지 않는다.
앱 현황 갱신 워크플로(app-index.yml)가 main 에 올라올 때마다 돌린다.

    python3 _자동관리/tools/quiz_sync_lectures.py [저장소 루트] [--dry]
"""
import glob, json, os, re, sys

args = [a for a in sys.argv[1:] if not a.startswith('--')]
DRY = '--dry' in sys.argv
ROOT = args[0] if args else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
A = os.path.join(ROOT, '_자동관리')


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def exam_files(subj):
    """시험id 앞 6자리(yymmdd) → 분류 파일. 같은 날짜가 둘이면 None(모호)."""
    out = {}
    for p in sorted(glob.glob(os.path.join(A, '분류', subj, '*.json'))):
        m = re.match(r'(\d{6})', os.path.basename(p))
        if m:
            out[m.group(1)] = None if m.group(1) in out else p
    return out


def main():
    index = load(os.path.join(A, 'quiz', 'index.json'))
    total = 0
    global index_changed
    index_changed = False
    for ent in index:
        key = ent['key']
        bp = os.path.join(A, 'quiz', key, 'bank.json')
        if not os.path.exists(bp):
            continue
        bank = load(bp)
        merged = {}
        info = []
        ip = os.path.join(A, '과목정보', key + '.json')
        if os.path.exists(ip):
            info = load(ip).get('lectures', [])
            merged = {l['id']: l['merged_into'] for l in info if l.get('merged_into')}
        alias = ent.get('alias', {})
        have = {l['id'] for l in bank.get('lectures', [])}

        # 미출제 수업 → index.json 의 noexam (실습 kind 는 원래 시험이 없으니 뺌)
        noexam, nomemo = [], {}
        for l in info:
            if l.get('exam', True) or l.get('kind') not in ('lec', 'cp'):
                continue
            a = alias.get(merged.get(l['id'], l['id']), merged.get(l['id'], l['id']))
            if a in have and a not in noexam:
                noexam.append(a)
                if l.get('memo'):
                    nomemo[a] = l['memo']
        noexam.sort()
        if noexam != ent.get('noexam', []) or nomemo != ent.get('noexam_memo', {}):
            print('[%s] 미출제 수업: %s' % (key, ', '.join(noexam) or '없음'))
            for k, v in (('noexam', noexam), ('noexam_memo', nomemo)):
                if v:
                    ent[k] = v
                else:
                    ent.pop(k, None)
            index_changed = True
        if not DRY and not ent.get('sync_lectures'):
            continue   # 문항 수업 번호는 sync_lectures 과목만 맞춘다

        files = exam_files(key)
        # bank 시험 → 날짜
        x2d = {}
        for e in bank.get('exams', []):
            m = re.search(r'(\d{4}).*\((\d{1,2})/(\d{1,2})\)', e.get('t', ''))
            if m:
                x2d[e['x']] = '%s%02d%02d' % (m.group(1)[2:], int(m.group(2)), int(m.group(3)))
        by_year = {}
        for d, p in files.items():
            by_year.setdefault(d[:2], []).append(p)

        cache, changes, skipped = {}, [], []
        for it in bank.get('items', []):
            if it.get('k') != 'p':
                continue
            if it.get('x') in x2d:
                path = files.get(x2d[it['x']])
            elif not bank.get('exams') and str(it.get('y', ''))[2:] in by_year and len(by_year[str(it['y'])[2:]]) == 1:
                path = by_year[str(it['y'])[2:]][0]
            else:
                path = None
            if not path:
                skipped.append('%s(시험 못 찾음)' % it['id'])
                continue
            if path not in cache:
                cache[path] = load(path).get('questions', {})
            q = cache[path].get(str(it.get('n')))
            if not q or not q.get('lecture'):
                skipped.append('%s(문항 없음)' % it['id'])
                continue
            lec = q['lecture']
            lec = merged.get(lec, lec)
            lec = alias.get(lec, lec)
            if lec not in have:
                skipped.append('%s(앱에 없는 수업 %s)' % (it['id'], lec))
                continue
            if it.get('l') != lec:
                changes.append((it['id'], it.get('l'), lec))
                it['l'] = lec
        for c in changes:
            print('[%s] %s: %s → %s' % (key, *c))
        if skipped:
            print('[%s] 건너뜀 %d개: %s' % (key, len(skipped), ', '.join(skipped[:10]) + (' …' if len(skipped) > 10 else '')))
        if changes and not DRY:
            with open(bp, 'w', encoding='utf-8') as f:
                json.dump(bank, f, ensure_ascii=False, indent=0)  # quiz_practice.py 와 같은 모양
        total += len(changes)
    if index_changed and not DRY:
        with open(os.path.join(A, 'quiz', 'index.json'), 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
            f.write('\n')
    print('바꾼 문항 %d개%s' % (total, ' (미리보기)' if DRY else ''))


if __name__ == '__main__':
    main()
