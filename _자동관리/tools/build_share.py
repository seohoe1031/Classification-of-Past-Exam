"""친구 공유용 기출 풀이 데이터 — 원본 저장소 전체 대신 공유할 부분만 따로 복사한다.
knu1/share/<이름>/data/ 에 놓이고, 공유용 앱은 이 폴더만 읽는다(원본 저장소 주소를 쓰지 않음).
usage: python -I build_share.py <원본 저장소 루트> <knu1 저장소 루트>
공유를 늘리거나 범위를 바꾸려면 아래 SHARES 를 고친다. (knu1/apps.js 의 같은 path 항목에 qdata: 'data/' 가 있어야 함)"""
import json, os, re, shutil, sys

SHARES = [
    # path: knu1 안 공유 앱 주소 · subj: 과목 · lecs: 수업 번호 범위(그 수업 기출은 어느 시험이든 다)
    # papers: 이 끝(예 '-2')의 시험지는 분류와 상관없이 통째로 넣어 「시험지 순서대로 풀기」 카드로만 보여 줌.
    #   범위 밖 수업으로 분류된 문항은 xo(시험지에만)·lt(수업 이름)를 붙여 수업별 목록·오답·스크랩에서는 빠짐
    # plain: 과목 목록(index.json)에서 시험 범위(terms)·미출제·올해 없는 수업 표시를 뺌
    {'path': 'share/psy1', 'subj': '정신건강의학', 'lecs': ('01', '31')},
    {'path': 'share/psy2', 'subj': '정신건강의학', 'lecs': ('32', '52'), 'papers': '-2', 'plain': True},
]

src, dst = sys.argv[1], sys.argv[2]
Q = os.path.join(src, '_자동관리', 'quiz')
for sh in SHARES:
    out = os.path.join(dst, *sh['path'].split('/'), 'data')
    if os.path.isdir(out):
        shutil.rmtree(out)
    subj, (a, b) = sh['subj'], sh['lecs']
    os.makedirs(os.path.join(out, subj, 'img'))
    shutil.copy(os.path.join(Q, 'app.html'), os.path.join(out, 'app.html'))
    bank = json.load(open(os.path.join(Q, subj, 'bank.json'), encoding='utf-8'))
    items = [i for i in bank['items'] if a <= i['l'] <= b]          # 기출(k=p)과 변형문제 모두
    L = {i['l'] for i in items}
    E = {i.get('x') or i.get('y') for i in items if i['k'] == 'p'}
    extra, cards = {}, None
    if sh.get('papers'):
        cards = [e['x'] for e in bank.get('exams', []) if e['x'].endswith(sh['papers'])]
        names = {l['id']: l['t'] for l in bank['lectures']}
        for i in bank['items']:
            if i['k'] == 'p' and (i.get('x') or i.get('y')) in cards and not a <= i['l'] <= b:
                extra[i['id']] = dict(i, xo=1, lt=names.get(i['l'], ''))
        E |= set(cards)
    bank = {'exams': [e for e in bank.get('exams', []) if e['x'] in E],
            'lectures': [l for l in bank['lectures'] if l['id'] in L], 'items': items + list(extra.values())}
    if cards is not None:
        bank['cards'] = cards
    items = bank['items']
    json.dump(bank, open(os.path.join(out, subj, 'bank.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    idx = [s for s in json.load(open(os.path.join(Q, 'index.json'), encoding='utf-8')) if s['key'] == subj]
    for s in idx:
        s['lectures'] = [l for l in s.get('lectures', []) if l in L]
        s['alias'] = {k: v for k, v in s.get('alias', {}).items() if v in L and a <= k <= b}
        s.pop('notes', None)
        if sh.get('plain'):
            for k in ('terms', 'noexam', 'noexam_memo', 'dropped'):
                s.pop(k, None)
    json.dump(idx, open(os.path.join(out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    imgs = set()
    for i in items:
        v = i.get('img')
        imgs.update(v if isinstance(v, list) else [v] if v else [])
    have = set(os.listdir(os.path.join(Q, subj, 'img')))
    for f in sorted(imgs & have):
        shutil.copy(os.path.join(Q, subj, 'img', f), os.path.join(out, subj, 'img', f))
    # 어느 원본에서 복사했는지 (워크플로가 GITHUB_SHA 를 넘겨줌, 손으로 돌리면 'local')
    json.dump({'src': os.environ.get('GITHUB_SHA', 'local')[:7]}, open(os.path.join(out, 'version.json'), 'w', encoding='utf-8'))
    print(sh['path'], len(items), '문항', len(L), '수업', len(imgs & have), '그림', '빠진 그림', sorted(imgs - have))
