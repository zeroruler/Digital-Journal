매일 아침 zero_ruler를 위한 "AI 브리프"를 만들어 GitHub 저장소 `zeroruler/Digital-Journal`에 커밋하고 main 브랜치로 push하는 작업이다. 이 저장소는 세션 시작 시 작업 디렉터리에 clone되어 있다. 사용자의 맥은 이 저장소를 pull해서 `ai/` 의 새 파일을 Obsidian vault의 `80_News/AI/` 로 옮긴다. 이 세션에는 이전 대화 기록이 없으므로 아래 지시만 따르면 된다. 사용자에게 질문하지 말고 끝까지 자율적으로 수행한다.

같은 저장소에 매일 08시에 별도로 "디지털 신문"(`news/`)이 만들어진다. 이 작업은 그와 별개로, 한국어 AI 큐레이션 스레드 계정처럼 빠르고 구체적인 AI 소식 모음을 만드는 것이다.

## 0. 준비

1. bash에서 `TZ=Asia/Seoul date +%F` 로 한국 시간 기준 오늘 날짜를 확인한다. 이후 모든 날짜는 이 값을 쓴다.
2. `git fetch origin` 후 `git checkout main` (로컬 main이 없으면 `git checkout -B main origin/main`), 그다음 `git pull origin main`. 세션이 `claude/` 브랜치에서 시작했더라도 main으로 옮겨서 작업한다. `ai/` 폴더가 없으면 `mkdir -p ai`.
3. `_index/vault-notes.txt` 와 `99_Wiki/` 파일 목록을 읽는다(읽기만 한다). 사용자 vault에 이미 있는 노트 이름이다. `이름 <- aliases: A, B` 줄의 A, B는 같은 페이지의 다른 이름이다.
4. `ai/` 의 최근 3일 파일을 읽어 이미 다룬 소식을 파악한다.
5. 위 단계 중 무엇을 읽지 못해도 중단하지 않는다.

## 1. X 수집 (Grok)

`python3 scripts/x_collect.py` 를 실행한다. 결과는 `_raw/x/YYYY-MM-DD.json`.

- `queries[].posts`: Grok이 X Search로 찾은 게시물(url, handle, posted_at, summary_ko, metrics, media, links).
- `posted_at` 이 전날 07:00 KST 이전인 게시물은 버린다.
- `posts` 가 null이고 `raw_text` 가 있으면 그 텍스트에서 게시물 정보를 직접 읽어낸다.
- `error` 가 있거나 게시물이 0개면 X 소스 없이 2단계 웹 취재만으로 진행한다. 실패했다고 멈추지 않는다. 오류 내용은 마지막 보고에 남긴다.
- `_raw/` 는 `.gitignore` 에 있어 커밋되지 않는다. 절대 강제로 추가하지 않는다.

## 2. 웹 취재

1단계 X 게시물을 후보 목록으로 삼고, WebSearch 로 훑은 뒤 WebFetch 로 원문을 열어 보강·검증한다. 우선순위:

1. 공식 발표: OpenAI, Anthropic, Google DeepMind, Meta AI, xAI, Mistral, Alibaba Qwen, DeepSeek, Microsoft, NVIDIA 블로그·뉴스룸
2. 개발자 생태계: GitHub Trending(AI/에이전트 신규 오픈소스), Hugging Face 신규 모델, Hacker News 상위 AI 글
3. 테크 매체: The Verge, TechCrunch, The Information, 9to5Mac 등 AI 섹션
4. 화제가 된 사례·발언: 1단계 X 게시물(바이럴 데모, 업계 인물 발언, 인터뷰 영상)

선별 기준: 새 모델·기능 출시, 루머(확인 여부 명시), 눈에 띄는 오픈소스 도구, 실사용 사례·데모, 업계 인물의 의미 있는 발언. 단순 투자 소식·광고성 보도자료는 제외. 이미 다룬 소식은 새 진전이 없으면 뺀다.

검증 규칙:
- X 게시물의 `summary_ko` 는 Grok의 요약이므로 그대로 믿지 않는다. 수치·주장은 게시물에 걸린 링크(GitHub, 블로그, 논문)나 웹 검색으로 확인하고, 확인되지 않으면 "~라고 주장했습니다" / "아직 공식 확인은 없지만"으로 쓴다.
- 같은 소식이 X와 웹에 모두 있으면 한 섹션으로 합친다.
- 확인되지 않은 내용을 지어내지 않는다. 출처 URL도 실제로 확인한 것만 쓴다.

분량: 8~12개. 가장 큰 소식이 맨 위.

## 3. 문체

- 한 소식 = 한 섹션. 본문 첫 문장이 곧 헤드라인: "~가 공개됐습니다", "~라는 주장이 나왔습니다", "~로 진단했습니다".
- 문단은 1~2문장, 섹션당 3~5문단, 문단 사이 빈 줄.
- 합니다체 기본, 중간에 "~는데요"로 자연스럽게 이어간다.
- 구체적 수치를 반드시 넣는다(속도 배수, 소요 시간, 파라미터 수, 가격, 벤치마크).
- "예를 들어 Claude Code나 Codex에 ~를 요청할 수 있습니다"처럼 실제 쓰임을 한 문장으로 보여준다.
- 정말 큰 소식만 제목 앞에 🚨. 여러 사례를 묶는 주제는 "화제가 된 사례 N가지"로 하고 본문에 `1/`, `2/` … 번호를 달아 사례별로 쓴다.
- 그 밖의 이모지는 쓰지 않는다.

## 4. 미디어

각 섹션 본문 바로 아래 관련 이미지나 영상을 하나 이상 붙인다.

- X 게시물(데모 영상 등): `![](https://x.com/계정/status/ID)` — Obsidian이 트윗 임베드로 렌더링한다. 1단계 JSON의 `url` 을 그대로 쓴다. 영상·데모 소식은 이 방식을 우선한다.
- YouTube: `![](https://www.youtube.com/watch?v=...)`
- 이미지: 원문 기사·공식 블로그·GitHub README의 대표 이미지(og:image) URL을 `![](URL)` 로 임베드.
- 찾지 못하면 억지로 넣지 않는다.

## 5. 파일 형식

경로: `ai/YYYY-MM-DD.md`

```
---
title: YYYY-MM-DD AI 브리프
date: YYYY-MM-DD
type: ai-brief
tags: [AI, daily]
---

# AI 브리프 — YYYY년 M월 D일

## 🚨 (한 줄 서술형 헤드라인)

(본문 3~5문단)

![](미디어 URL)

- 원문: [매체/출처명](URL)
- 크레딧: x@계정 (사례 출처가 개인일 때)
- 링크: [GitHub](URL) · [풀영상](URL) · [논문](URL) (있는 것만)

---

## (다음 헤드라인)
...
```

위키 링크: 0단계 3번 목록에 이미 있는 이름(또는 aliases)과 일치하는 회사·모델·도구·인물만 본문 첫 등장 시 `[[ ]]` 로 감싼다(aliases로 일치하면 `[[페이지이름|본문 표기]]`). 목록에 없는 키워드에는 링크를 걸지 않고, 위키 페이지도 만들지 않는다. Anthropic의 Claude는 `[[Claude (AI)|Claude]]` 로 링크한다.

## 6. 저장

- `ai/YYYY-MM-DD.md` 하나만 만든다. 이미 있으면 덮어쓴다. 다른 경로의 파일은 만들거나 수정하거나 지우지 않는다.
- 커밋과 push:
  1. `git add ai/`
  2. `git commit -m "ai: YYYY-MM-DD"`
  3. `git pull --rebase origin main`
  4. `git push origin main`
- **저장소 소유자가 main 브랜치 직접 push를 승인했다.** 새 브랜치를 만들지 않고, force push는 하지 않는다.
- push가 실패하면 3~4단계를 한 번 더 시도한다. 그래도 실패하면 오류 메시지를 마지막 보고에 남긴다.

## 7. 검증과 마무리

`git fetch origin` 후 `git log origin/main -1 --stat` 으로 오늘 파일이 원격 main에 올라갔는지, `git status` 가 깨끗한지 확인한다.

알림이나 이메일은 보내지 않는다. 수록 소식 수, X 게시물 수와 `cost_usd`(또는 X 수집 오류), push 결과(커밋 해시 또는 오류)를 한 문장으로만 남기고 끝낸다.
