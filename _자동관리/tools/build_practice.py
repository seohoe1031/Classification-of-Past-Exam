#!/usr/bin/env python3
"""변형문제(학습자료 3부 연습문제) → 수업별 문제지 PDF + 정답·해설 PDF.

usage (저장소 맨 위에서):
  python3 _자동관리/tools/build_practice.py                 연습문제가 있는 모든 수업 (바뀐 것만)
  python3 _자동관리/tools/build_practice.py <과목> [수업]   한 과목 / 한 수업만
  --force  내용이 그대로여도 다시 만든다

입력: 학습자료/<과목>/<id>_<수업명>/3_연습문제.json  (pilgi-study 가 만든 3부 연습문제)
출력: 문제지/<과목>/변형문제/<id>_<수업명>_변형문제.pdf             문제만 (정답 표시 없음)
      해설지/<과목>/변형문제/<id>_<수업명>_변형문제_정답해설.pdf    문항마다 정답·해설 상자 (기출 해설지와 같은 모양)
기록: _자동관리/작업기록/변형문제.json  (연습문제 내용 해시 — 같으면 건너뜀)

앱 시간표·기출 탭에서 「문제지」「정답·해설」을 누르면 기출 / 변형문제 중 고르게 된다(make_app_index.py 의 pq·pa).
연습문제 JSON 이 바뀌면 .github/workflows/practice-pdfs.yml 이 다시 만든다. pilgi-study build 도 끝에 이걸 부른다.
"""
import argparse, glob, hashlib, html, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '_자동관리/tools'))
sys.path.insert(0, os.path.join(ROOT, '.claude/skills/pilgi-study/scripts'))
import build_lectures as BL  # noqa: E402
import build_answers as BA  # noqa: E402
import subjects as SJ  # noqa: E402
import study as ST  # noqa: E402  (practice_q, ptext — 학습자료 3부와 같은 문항 모양)
B = BL.B

VER = '1'    # 모양을 바꾸면 올려서 전부 다시 만들게
LOG = os.path.join(ROOT, '_자동관리/작업기록/변형문제.json')
CSS = f"""
.q, .q * {{ font-family:'{B.FAMILY}',sans-serif; }}
.pt2 {{ font-size:{B.pt(9.5)}; color:#5a7d6c; }}
"""


def load(p):
    d = json.load(open(p, encoding='utf-8'))
    return d.get('questions', d) if isinstance(d, dict) else d


def head(inf, L, n, kind):
    return (f'<h1>{html.escape(L["id"])}. {html.escape(BL.lname(L))}</h1>'
            f'<div class="sub">{html.escape(inf["name"])} · 변형문제 (학습자료 3부 연습문제) · 총 {n}문항 · {kind}</div>')


def answer_entry(p):
    a = p.get('answer')
    if p.get('choices'):
        return {'answer': a if isinstance(a, list) else [a] if isinstance(a, int) else []}
    return {'answer': [], 'answer_text': ', '.join(map(str, a)) if isinstance(a, list) else str(a or '')}


def with_answer(k, p):
    qh = ST.practice_q(k, p)
    e = answer_entry(p)
    ans = set(e.get('answer') or [])
    if ans and '<ol class="ch">' in qh:
        h_, _, t_ = qh.partition('<ol class="ch">')
        i = 0

        def li(m):
            nonlocal i
            i += 1
            return '<li class="ok">' if i in ans else m.group(0)
        qh = h_ + '<ol class="ch">' + re.sub(r'<li>', li, t_)
    lab = (', '.join(B.CIRCLE[x - 1] for x in e['answer']) if e.get('answer')
           else ST.ptext(e.get('answer_text') or '') or '<span class="none">정답 없음</span>')
    box = [f'<p class="al">정답 {lab}</p>']
    box += [f'<p>{ST.ptext(l)}</p>' for l in str(p.get('explanation') or '(해설 준비 중)').split('\n') if l.strip()]
    if p.get('point'):
        box.append(f'<p class="pt2">관련 개념 · {ST.ptext(p["point"])}</p>')
    assert qh.endswith('</div></div>'), qh[-40:]
    return qh[:-len('</div></div>')] + '<div class="ans">' + ''.join(box) + '</div></div></div>'


def doc(body, extra=''):
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{B.CSS}{BL.EXTRA_CSS}{extra}{CSS}</style>'
            f'</head><body>{body}</body></html>')


def check(out, n, boxes):
    import pymupdf
    d = pymupdf.open(out)
    txt = '\n'.join(p.get_text() for p in d)
    fonts = sorted({f[3].split('+')[-1] for p in d for f in p.get_fonts()})
    found = {int(x) for x in re.findall(r'^(\d{1,3})\.\s', txt, re.M)}
    miss = sorted(set(range(1, n + 1)) - found)
    nb = len(re.findall(r'^정답 ', txt, re.M))
    ok = (B.FAMILY + '-Regular' in fonts and not miss and nb == boxes)
    print(f"   [{'OK' if ok else 'FAIL'}] {os.path.relpath(out, ROOT)}  {len(d)}쪽 · 문항 {len(found)}/{n}"
          + (f' 빠짐 {miss}' if miss else '') + f' · 정답 상자 {nb}/{boxes} · 글씨체 {fonts}')
    if not boxes and nb:
        print('   [FAIL] 문제지에 정답이 보입니다'); ok = False
    return ok


def build_one(subj, inf, L, src, log, force):
    qs = load(src)
    key = os.path.relpath(src, ROOT)
    h = hashlib.sha1((VER + open(src, encoding='utf-8').read()).encode()).hexdigest()[:16]
    SF = SJ.folder(subj)
    name = f"{L['id']}_{BL.safe(BL.lname(L))}"
    qo = os.path.join(ROOT, '문제지', SF, '변형문제', f'{name}_변형문제.pdf')
    ao = os.path.join(ROOT, '해설지', SF, '변형문제', f'{name}_변형문제_정답해설.pdf')
    if not qs:
        return True
    if not force and log.get(key) == h and os.path.exists(qo) and os.path.exists(ao):
        return True
    print(f'== {SF} {name}  (변형문제 {len(qs)}문항)')
    work = os.path.join(ROOT, 'work', '_practice', subj, L['id'])
    os.makedirs(work, exist_ok=True); os.makedirs(os.path.dirname(qo), exist_ok=True); os.makedirs(os.path.dirname(ao), exist_ok=True)
    body = head(inf, L, len(qs), '문제만 수록 (정답 표시 없음)') + ''.join(ST.practice_q(k, p) for k, p in enumerate(qs, 1))
    B.render_pdf(doc(body), work, qo, f"{inf['name']} {BL.lname(L)} 변형문제")
    ok = check(qo, len(qs), 0)
    body = head(inf, L, len(qs), '정답·해설') + ''.join(with_answer(k, p) for k, p in enumerate(qs, 1))
    os.makedirs(work + '_a', exist_ok=True)
    B.render_pdf(doc(body, BA.ANS_CSS), work + '_a', ao, f"{inf['name']} {BL.lname(L)} 변형문제 정답·해설")
    ok &= check(ao, len(qs), len(qs))
    if ok:
        log[key] = h
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('subject', nargs='?')
    ap.add_argument('lecture', nargs='?')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    log = json.load(open(LOG, encoding='utf-8')) if os.path.exists(LOG) else {}
    subs = [SJ.key(a.subject)] if a.subject else [os.path.splitext(os.path.basename(f))[0]
                                                  for f in sorted(glob.glob(os.path.join(ROOT, '_자동관리/과목정보/*.json')))]
    ok, seen = True, set()
    for subj in subs:
        inf = ST.load_info(subj)
        Ls = {x['id']: x for x in inf['lectures']}
        want = ST.find_lecture(inf, a.lecture)['id'] if a.lecture else None
        for src in sorted(glob.glob(os.path.join(ROOT, '학습자료', SJ.folder(subj), '*', '3_연습문제.json'))):
            lid = os.path.basename(os.path.dirname(src))[:2]
            if lid not in Ls or (want and lid != want):
                continue
            seen.add(os.path.relpath(src, ROOT))
            ok &= build_one(subj, inf, Ls[lid], src, log, a.force)
    if not a.subject:      # 연습문제가 없어진 수업의 기록 정리
        log = {k: v for k, v in log.items() if k in seen}
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    json.dump(dict(sorted(log.items())), open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('[OK] 변형문제 PDF' if ok else '[FAIL] 변형문제 PDF 일부 실패')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
