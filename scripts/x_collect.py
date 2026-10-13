#!/usr/bin/env python3
"""xAI(Grok) X Search로 지난 24시간 AI 관련 화제 게시물을 수집해 JSON으로 저장한다.

사용: python3 scripts/x_collect.py            → _raw/x/YYYY-MM-DD.json (KST 기준 오늘)
환경 변수: XAI_API_KEY (필수), XAI_MODEL (선택, 기본 grok-4.7)

실패해도 exit 0 — 루틴은 웹 취재만으로 계속 진행할 수 있어야 하므로,
에러는 JSON의 "error" 필드에 남긴다. 표준 라이브러리만 사용.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API_URL = "https://api.x.ai/v1/responses"
MODEL = os.environ.get("XAI_MODEL", "grok-4.7")
KST = timezone(timedelta(hours=9))

# 공식 계정 위주 쿼리 (allowed_x_handles 최대 20개)
OFFICIAL_HANDLES = [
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
 "links": ["게시물에 걸린 외부 링크(GitHub, 블로그, 논문, YouTube 등)"]}"""

QUERIES = [
    {
        "name": "viral",
        "prompt": (
            "지난 24시간 동안 X에서 AI 관련으로 가장 화제가 된 게시물 15개를 찾아줘. "
            "새 모델·기능 출시, 모델 루머, 인상적인 데모(영상·3D·코딩 결과물), 새 오픈소스 도구, "
            "업계 인물의 주목받는 발언을 우선해. 단순 밈, 광고, 투자 소식, 중복 리포스트는 제외. "
            "조회수·좋아요가 높은 순으로 정렬.\n\n"
            + POST_SCHEMA_HINT
            + "\n\n응답은 ```json 코드블록 안에 {\"posts\": [...]} 형태로만 줘."
        ),
        "tool": {"type": "x_search", "enable_image_understanding": True},
    },
    {
        "name": "official",
        "prompt": (
            "이 계정들이 지난 24시간 동안 올린 게시물 중 발표·출시·업데이트·중요한 발언만 골라줘. "
            "일상적인 리트윗, 홍보성 반복 게시물은 제외. 최대 15개.\n\n"
            + POST_SCHEMA_HINT
            + "\n\n응답은 ```json 코드블록 안에 {\"posts\": [...]} 형태로만 줘."
        ),
        "tool": {"type": "x_search", "allowed_x_handles": OFFICIAL_HANDLES},
    },
]


def call_xai(api_key: str, prompt: str, tool: dict) -> dict:
    body = {
        "model": MODEL,
        "input": [{"role": "user", "content": prompt}],
        "tools": [tool],
        "max_turns": 3,  # 검색 라운드 제한 = 비용 상한
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())


def extract(resp: dict) -> tuple[str, list[str]]:
    """응답에서 최종 텍스트와 인용 URL 목록을 뽑는다."""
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
    for url in resp.get("citations", []) or []:  # 일부 응답 형식은 최상위에 둠
        if isinstance(url, str):
            citations.append(url)
    return "\n".join(texts), list(dict.fromkeys(citations))


def parse_posts(text: str) -> list | None:
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    raw = m.group(1) if m else text
    try:
        data = json.loads(raw)
        return data.get("posts") if isinstance(data, dict) else data
    except json.JSONDecodeError:
        return None


def main() -> int:
    now_kst = datetime.now(KST)
    today = now_kst.strftime("%Y-%m-%d")
    now_utc = datetime.now(timezone.utc)
    # to_date는 미포함 경계라 내일(UTC)로, from_date는 어제(UTC) — 24시간 필터링은 Claude가 posted_at으로 한다
    from_date = (now_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    to_date = (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_raw", "x")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.normpath(os.path.join(out_dir, f"{today}.json"))

    result = {"date": today, "model": MODEL, "window_utc": [from_date, to_date], "queries": []}
    api_key = os.environ.get("XAI_API_KEY")
    if not api_key:
        result["error"] = "XAI_API_KEY not set"
    else:
        total_cost_ticks = 0
        for q in QUERIES:
            tool = dict(q["tool"], from_date=from_date, to_date=to_date)
            entry = {"name": q["name"]}
            try:
                resp = call_xai(api_key, q["prompt"], tool)
                text, citations = extract(resp)
                posts = parse_posts(text)
                entry["posts"] = posts
                entry["citations"] = citations
                if posts is None:
                    entry["raw_text"] = text  # 파싱 실패 시 원문 보존
                usage = resp.get("usage", {})
                entry["usage"] = usage.get("server_side_tool_usage_details")
                total_cost_ticks += usage.get("cost_in_usd_ticks", 0) or 0
            except urllib.error.HTTPError as e:
                entry["error"] = f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}"
            except Exception as e:  # 네트워크 차단 등
                entry["error"] = f"{type(e).__name__}: {e}"
            result["queries"].append(entry)
        # 1 USD = 10^10 ticks
        result["cost_usd"] = round(total_cost_ticks / 1e10, 4)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    n = sum(len(q.get("posts") or []) for q in result["queries"])
    errs = [q["error"] for q in result["queries"] if "error" in q] + ([result["error"]] if "error" in result else [])
    print(f"saved {out_path}: {n} posts, cost ${result.get('cost_usd', 0)}" + (f", errors: {errs}" if errs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
