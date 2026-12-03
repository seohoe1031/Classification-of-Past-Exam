"""학습자료 연습문제 → 기출 풀이 앱 변형문제.

수업 후 정리본(pilgi-study)이 만든 `학습자료/<학기>/<과목>/<NN>_<수업>/3_연습문제.json` 을 모아
`_자동관리/quiz/<과목키>/bank.json` 의 변형문제(k='v', px=1)로 넣는다. 정답·해설은 연습문제 JSON 그대로.
- 다시 돌리면 연습문제에서 온 문항(px=1)만 통째로 새로 만든다(손으로 넣은 변형문제·기출은 그대로).
- 수업 번호는 폴더 앞 번호. index.json 의 alias(예: 11→03) 를 따른다. bank 에 없는 수업이면 수업을 더한다.
- bank.json 이 없는 과목은 연습문제만으로 새로 만든다(기출 없이 변형 탭만).
앱 현황 갱신 워크플로(app-index.yml)가 main 에 올라올 때마다 돌린다.

    python3 _자동관리/tools/quiz_practice.py [저장소 루트]
"""
import glob, html, json, os, re, sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, '_자동관리', 'tools'))
import subjects  # noqa: E402

Q = os.path.join(ROOT, '_자동관리', 'quiz')
SUP = str.maketrans('0123456789+-−=()n', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿ')
SUB = str.maketrans('0123456789+-=()', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎')


def clean(t):
    """연습문제 JSON 의 <b>·<sup>·<sub> → 앱은 글자 그대로 보여 주므로 유니코드 첨자로 바꾸고 나머지 태그는 뺀다."""
    t = str(t)
    t = re.sub(r'<sup>(.*?)</sup>', lambda m: m.group(1).translate(SUP), t, flags=re.S)
    t = re.sub(r'<sub>(.*?)</sub>', lambda m: m.group(1).translate(SUB), t, flags=re.S)
    t = re.sub(r'<br\s*/?>', '\n', t)
    t = re.sub(r'<[^>]+>', '', t)
    return html.unescape(t).strip()


def item(q, lec, iid):
    stem = clean(q.get('stem', ''))
    box = q.get('box')
    if isinstance(box, list) and box:
        stem += '\n\n〈보기〉\n' + '\n'.join(clean(b) for b in box)
    elif isinstance(box, str) and box.strip():
        stem += '\n\n' + clean(box)
    it = {'id': iid, 'k': 'v', 'px': 1, 'l': lec, 'q': stem, 'e': clean(q.get('explanation', ''))}
    ch, ans = q.get('choices'), q.get('answer')
    if ch:
        it['o'] = [clean(c) for c in ch]
        it['a'] = [int(a) for a in (ans if isinstance(ans, list) else [ans])]
        if not it['a'] or any(not 1 <= a <= len(it['o']) for a in it['a']):
            return None
    else:
        sa = ', '.join(map(str, ans)) if isinstance(ans, list) else str(ans or '')
        if not sa.strip():
            return None
        it['o'], it['a'], it['sa'] = [], [], clean(sa)
    if q.get('point'):
        it['pt'] = clean(q['point'])
    return it


def main():
    idx_path = os.path.join(Q, 'index.json')
    index = json.load(open(idx_path, encoding='utf-8'))
    found = {}                                  # 과목키 → [(폴더번호, 수업명, 문항들)]
    for f in sorted(glob.glob(os.path.join(ROOT, '학습자료', '*', '*', '*', '3_연습문제.json'))):
        lecdir, subjdir = os.path.basename(os.path.dirname(f)), os.path.basename(os.path.dirname(os.path.dirname(f)))
        m = re.match(r'(\d+)_(.+)', lecdir)
        if not m:
            continue
        try:
            qs = json.load(open(f, encoding='utf-8'))
        except Exception as e:
            print('건너뜀(읽기 실패):', f, e)
            continue
        found.setdefault(subjects.key(subjdir), []).append((m.group(1).zfill(2), m.group(2).strip(), qs))

    changed = []
    for key, lecs in found.items():
        ent = next((s for s in index if s['key'] == key), None)
        if ent is None:
            sem = subjects.semester(key)
            name = subjects.folder(key).split('. ', 1)[-1]
            ent = {'key': key, 'name': name, 'sem': sem}
            index.append(ent)
        bp = os.path.join(Q, key, 'bank.json')
        bank = json.load(open(bp, encoding='utf-8')) if os.path.exists(bp) else {'lectures': [], 'items': []}
        alias = ent.get('alias', {})
        L = {l['id']: l for l in bank['lectures']}
        items = [i for i in bank['items'] if not i.get('px')]
        n = 0
        for no, title, qs in lecs:
            lec = alias.get(no, no)
            if lec not in L:
                L[lec] = {'id': lec, 't': title, 'key': '', 'pr': ''}
            for j, q in enumerate(qs if isinstance(qs, list) else [], 1):
                it = item(q, lec, f'x{no}-{j:02d}')
                if it:
                    items.append(it)
                    n += 1
        new = {**bank, 'lectures': sorted(L.values(), key=lambda l: l['id']), 'items': items}
        if new != bank:
            os.makedirs(os.path.dirname(bp), exist_ok=True)
            json.dump(new, open(bp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
            changed.append(key)
        ids = sorted(set(ent.get('lectures', [])) | set(L))
        if ids != ent.get('lectures'):
            ent['lectures'] = ids
            changed.append(key + '(목록)')
        print(f'{key}: 연습문제 {n}문항 · 수업 {len(lecs)}개')
    json.dump(index, open(idx_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('바뀜:', ', '.join(changed) if changed else '없음')


if __name__ == '__main__':
    main()
