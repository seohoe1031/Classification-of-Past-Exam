"""강의 녹음 조각(mp3) 하나를 faster-whisper 로 전사해 .srt 로 저장한다 (GitHub Actions 「강의 전사」용).

노트북의 Faster-Whisper-XXL 설정과 같게: 한국어, large-v3-turbo, CPU int8, 용어 힌트(initial prompt), beam 5, VAD.
저장소가 공개라 실행 기록(로그)도 공개된다 → 전사 글·힌트 글은 절대 출력하지 않고 길이·시간만 출력한다.

  python3 whisper_srt.py <입력.mp3> <출력.srt> [--seconds N] [--batch N]
  힌트는 환경변수 KNUTS_PROMPT (없으면 기본 힌트).
"""
import argparse
import os
import sys
import time

DEFAULT_PROMPT = ("의과대학 강의 녹음입니다. 한국어 설명에 영어 의학 용어가 섞여 있습니다. "
                  "pathophysiology, diagnosis, antibiotics, RT-PCR, incubation period.")
MODEL = os.environ.get('KNUTS_MODEL', 'large-v3-turbo')


def stamp(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('audio')
    ap.add_argument('out')
    ap.add_argument('--seconds', type=float, default=0, help='시험용: 앞 N초만')
    ap.add_argument('--batch', type=int, default=0, help='0 = 보통 전사, N = 묶어서 N개씩 (더 빠름)')
    a = ap.parse_args()

    from faster_whisper import WhisperModel, BatchedInferencePipeline
    from faster_whisper.audio import decode_audio

    prompt = ' '.join((os.environ.get('KNUTS_PROMPT') or '').split())[:300] or DEFAULT_PROMPT

    audio = decode_audio(a.audio, sampling_rate=16000)
    if a.seconds > 0:
        audio = audio[: int(a.seconds * 16000)]
    dur = len(audio) / 16000
    print(f'녹음 길이 {dur / 60:.1f}분, 모델 {MODEL}, 묶음 {a.batch or "없음"}', flush=True)

    t0 = time.time()
    model = WhisperModel(MODEL, device='cpu', compute_type='int8', cpu_threads=os.cpu_count() or 4)
    print(f'모델 준비 {time.time() - t0:.0f}초', flush=True)

    t1 = time.time()
    opts = dict(language='ko', initial_prompt=prompt, beam_size=5, vad_filter=True)
    if a.batch > 0:
        segs, _ = BatchedInferencePipeline(model=model).transcribe(audio, batch_size=a.batch, **opts)
    else:
        segs, _ = model.transcribe(audio, **opts)

    n, last = 0, 0.0
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        for s in segs:
            text = s.text.strip()
            if not text:
                continue
            n += 1
            f.write(f'{n}\n{stamp(s.start)} --> {stamp(s.end)}\n{text}\n\n')
            if s.end - last >= 600:   # 10분마다 진행 상황 (글 내용은 안 보임)
                last = s.end
                print(f'  {s.end / 60:.0f}분까지 ({time.time() - t1:.0f}초 걸림)', flush=True)
    took = time.time() - t1
    size = os.path.getsize(a.out)
    print(f'전사 끝: 문장 {n}개, {size}바이트, {took / 60:.1f}분 걸림 '
          f'(녹음 1분에 {took / max(dur, 1) * 60:.0f}초)', flush=True)
    if size < 200:
        print('::error::전사본이 거의 비어 있어요 (말소리가 없는 녹음일 수 있음)')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
