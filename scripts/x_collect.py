#!/usr/bin/env python3
"""xAI(Grok) X Search로 지정 구간의 AI 관련 화제 게시물을 수집해 JSON으로 저장한다.

사용:
  python3 x_collect.py --since 2026-10-13T09:07:00+09:00 --out x.json
  --since 생략 시 24시간 전부터. 구간 끝은 실행 시각.
인증: 클라우드 환경의 네트워크 시크릿(api.x.ai)이 있으면 프록시가 키를 붙이므로 키 없이 호출한다.
      없으면 환경 변수 XAI_API_KEY를 쓴다. XAI_MODEL (선택, 기본 grok-4.7)

실패해도 exit 0 — 브리프는 웹 취재만으로 계속 만들 수 있어야 하므로
에러는 JSON의 "error" 필드에 남긴다. 표준 라이브러리만 사용.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API_URL = "https://api.x.ai/v1/responses"
MODEL = os.environ.get("XAI_MODEL", "grok-4.7")
KST = timezone(timedelta(hours=9))
MAX_RANGE = timedelta(days=7)  # 오래 못 돌았어도 비용이 폭주하지 않게

OFFICIAL_HANDLES = [  # allowed_x_handles 최대 20개
    "OpenAI", "AnthropicAI", "claudeai", "GoogleDeepMind", "GoogleAI",
    "xai", "AIatMeta", "MistralAI", "Alibaba_Qwen", "deepseek_ai",
    "nvidia", "huggingface", "perplexity_ai", "cursor_ai", "github",
    "sama", "OfficialLoganK", "karpathy", "demishassabis", "bcherny",
]

POST_SCHEMA_HINT = """각 항목은 다음 키를 가진 JSON 객체:
{"url": "게시물 URL(https://x.com/계정/status/ID)", "handle": "@ 없는 계정명",
 "posted_at": "ISO 시각", "text": "원문 요지(영어 그대로, 300자 이내)",
 "summary_ko": "한국어 한두 문장 요약", "category": "release|rumor|open_source|demo|opinion|other",
 "metrics": {"views": 정수 또는 null, "likes": 정수 또는 null, "reposts": 정수 또는 null},
 "media": [{"type": "image|video", "url": "미디어 URL(있으면)"}],
 "links": ["게시물에 걸린 외부 링크(GitHub, 블로그, 논문, YouTube 등)"]}
응답은 ```json 코드블록 안에 {"posts": [...]} 형태로만 줘."""


def build_queries(since_iso: str, until_iso: str, n: int) -> list[dict]:
    window = f"{since_iso}부터 {until_iso}까지 올라온"
    return [
        {
            "name": "viral",
            "prompt": (
                f"{window} X 게시물 중 AI 관련으로 가장 화제가 된 것 {n}개를 찾아줘. "
                "새 모델·기능 출시, 모델 루머, 인상적인 데모(영상·3D·코딩 결과물), 새 오픈소스 도구, "
                "업계 인물의 주목받는 발언을 우선해. 단순 밈, 광고, 투자 소식, 중복 리포스트는 제외. "
                "조회수·좋아요가 높은 순으로 정렬.\n\n" + POST_SCHEMA_HINT
            ),
            "tool": {"type": "x_search", "enable_image_understanding": True},
        },
        {
            "name": "official",
            "prompt": (
                f"이 계정들이 {window} 게시물 중 발표·출시·업데이트·중요한 발언만 골라줘. "
                f"일상적인 리트윗, 홍보성 반복 게시물은 제외. 최대 {n}개.\n\n" + POST_SCHEMA_HINT
            ),
            "tool": {"type": "x_search", "allowed_x_handles": OFFICIAL_HANDLES},
        },
    ]


def _request_once(api_key, body: dict) -> dict:
    """스트리밍으로 받는다. 에이전트 검색이 몇 분 걸리는 동안 이벤트가 계속 흘러야
    중간 프록시가 유휴 연결로 보고 끊지(502) 않는다."""
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(dict(body, stream=True)).encode(),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream",
                 **({"Authorization": f"Bearer {api_key}"} if api_key else {})},
        method="POST",
    )
    final = None
    with urllib.request.urlopen(req, timeout=600) as resp:
        ctype = resp.headers.get("Content-Type", "")
        if "text/event-stream" not in ctype:  # 서버가 스트리밍을 무시하고 JSON을 준 경우
            return json.loads(resp.read())
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                ev = json.loads(data)
            except json.JSONDecodeError:
                continue
            t = ev.get("type", "")
            if t in ("response.completed", "response.incomplete"):
                final = ev.get("response") or final
            elif t in ("response.failed", "error"):
                raise RuntimeError(f"stream {t}: {json.dumps(ev, ensure_ascii=False)[:500]}")
    if final is None:
        raise RuntimeError("stream ended without response.completed")
    return final


def call_xai(api_key, prompt: str, tool: dict) -> dict:
    body = {
        "model": MODEL,
        "input": [{"role": "user", "content": prompt}],
        "tools": [tool],
        "max_turns": 3,  # 검색 라운드 제한 = 비용 상한
    }
    last = None
    for attempt in range(2):  # 502/504·연결 끊김은 한 번 재시도
        t0 = time.monotonic()
        try:
            return _request_once(api_key, body)
        except urllib.error.HTTPError as e:
            if e.code not in (502, 503, 504):
                raise
            last = e
        except (urllib.error.URLError, ConnectionError, TimeoutError, RuntimeError) as e:
            if "stream response.failed" in str(e):
                raise
            last = e
        print(f"attempt {attempt + 1} failed after {time.monotonic() - t0:.0f}s: {last}", file=sys.stderr)
        time.sleep(5)
    raise last


def extract(resp: dict) -> tuple[str, list[str]]:
    texts, citations = [], []
    for item in resp.get("output", []):
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") == "output_text":
                texts.append(part.get("text", ""))
                for ann in part.get("annotations", []) or []:
                    if ann.get("url"):
                        citations.append(ann["url"])
    for url in resp.get("citations", []) or []:
        if isinstance(url, str):
            citations.append(url)
    return "\n".join(texts), list(dict.fromkeys(citations))


def parse_posts(text: str):
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = m.group(1) if m else text
    try:
        data = json.loads(raw)
        return data.get("posts") if isinstance(data, dict) else data
    except json.JSONDecodeError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="구간 시작 ISO 8601 (시간대 포함 권장)")
    ap.add_argument("--out", default="x_collect.json")
    args = ap.parse_args()

    until = datetime.now(timezone.utc)
    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since.replace("Z", "+00:00"))
            if since.tzinfo is None:
                since = since.replace(tzinfo=KST)
        except ValueError:
            since = None
    if since is None or since >= until:
        since = until - timedelta(days=1)
    if until - since > MAX_RANGE:
        since = until - MAX_RANGE

    # x_search 날짜 필터는 UTC 일 단위(to_date 미포함)라 넉넉히 잡고, 정확한 컷은 posted_at으로 한다
    from_date = since.astimezone(timezone.utc).strftime("%Y-%m-%d")
    to_date = (until + timedelta(days=1)).strftime("%Y-%m-%d")
    since_kst = since.astimezone(KST).isoformat(timespec="minutes")
    until_kst = until.astimezone(KST).isoformat(timespec="minutes")
    n = 15 if until - since <= timedelta(days=1, hours=6) else 25

    result = {"model": MODEL, "since": since_kst, "until": until_kst, "queries": []}
    api_key = os.environ.get("XAI_API_KEY")  # 없으면 네트워크 시크릿에 맡긴다
    if True:
        ticks = 0
        for q in build_queries(since_kst, until_kst, n):
            tool = dict(q["tool"], from_date=from_date, to_date=to_date)
            entry = {"name": q["name"]}
            t0 = time.monotonic()
            try:
                resp = call_xai(api_key, q["prompt"], tool)
                text, citations = extract(resp)
                posts = parse_posts(text)
                entry["posts"] = posts
                entry["citations"] = citations
                if posts is None:
                    entry["raw_text"] = text
                usage = resp.get("usage", {})
                entry["usage"] = usage.get("server_side_tool_usage_details")
                ticks += usage.get("cost_in_usd_ticks", 0) or 0
            except urllib.error.HTTPError as e:
                if e.code in (401, 403) and not api_key:
                    entry["hint"] = "no XAI_API_KEY and no network secret for api.x.ai"
                entry["error"] = f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}"
            except Exception as e:
                entry["error"] = f"{type(e).__name__}: {e}"
            entry["elapsed_s"] = round(time.monotonic() - t0)
            result["queries"].append(entry)
        result["cost_usd"] = round(ticks / 1e10, 4)  # 1 USD = 10^10 ticks

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    count = sum(len(q.get("posts") or []) for q in result["queries"])
    errs = [q["error"] for q in result["queries"] if "error" in q] + ([result["error"]] if "error" in result else [])
    print(f"saved {args.out}: {count} posts, {since_kst} ~ {until_kst}, cost ${result.get('cost_usd', 0)}"
          + (f", errors: {errs}" if errs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
