"""선택 기능: LLM 요약·자문 문장 다듬기. 기본값은 꺼짐(규칙 기반만 사용).

provider
  none     : 사용 안 함 (기본, 내부망 권장)
  internal : 사내 OpenAI 호환 엔드포인트 (내부망 구축 LLM) — urllib 로 호출
  claude   : Anthropic Claude API (외부망 PC + online 모드 + allow_external=true 일 때만)
             `pip install anthropic` 필요(선택 패키지). API 키는 ANTHROPIC_API_KEY 환경변수.

어떤 경우든 전송 전에 privacy.mask() 로 주민번호·연락처·계좌 등을 가린다.
성명·주소는 정규식으로 다 걸러지지 않으므로 외부 전송은 공개자료(판례 등) 위주로 쓰는 것을 권장.
"""
import json
import urllib.request

from . import config
from .privacy import mask

SYSTEM = ("당신은 공기업 계약부서의 법무 검토를 돕는 보조자입니다. 한국어로 간결하게 작성합니다. "
          "제공된 자료(요약·조문·판례)에 있는 내용만 근거로 쓰고, 자료에 없는 조문 번호·사건번호·사실은 만들지 마십시오. "
          "근거가 부족하면 '추가 확인 필요'라고 적습니다.")


class LLMError(Exception):
    pass


def status():
    s = config.settings().get("llm", {})
    p = s.get("provider", "none")
    if p == "none":
        return {"enabled": False, "provider": "none", "reason": "LLM 미사용(규칙 기반)"}
    if p == "claude":
        if not config.is_online():
            return {"enabled": False, "provider": p, "reason": "오프라인 모드에서는 외부 LLM 차단"}
        if not s.get("allow_external"):
            return {"enabled": False, "provider": p, "reason": "settings.llm.allow_external=false"}
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return {"enabled": False, "provider": p, "reason": "anthropic 패키지 미설치 (pip install anthropic)"}
    return {"enabled": True, "provider": p, "model": s.get("model") or ("claude-opus-5-5" if p == "claude" else "")}


def complete(prompt, max_tokens=4000):
    st = status()
    if not st["enabled"]:
        raise LLMError(st["reason"])
    s = config.settings()["llm"]
    prompt, _ = mask(prompt)
    if st["provider"] == "internal":
        body = json.dumps({"model": s.get("model", ""), "max_tokens": max_tokens,
                           "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
        req = urllib.request.Request(s["endpoint"], data=body.encode("utf-8"), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + s.get("api_key", "")})
        try:
            with urllib.request.urlopen(req, timeout=s.get("timeout", 120)) as r:
                data = json.loads(r.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
        except Exception as e:  # noqa
            raise LLMError("사내 LLM 호출 실패: %s" % e)

    import anthropic
    client = anthropic.Anthropic()  # ANTHROPIC_API_KEY 또는 ant auth login 프로필 사용
    try:
        resp = client.beta.messages.create(
            model=st["model"], max_tokens=max_tokens, system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": s.get("effort", "medium")},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.APIConnectionError as e:
        raise LLMError("Claude API 연결 실패: %s" % e)
    except anthropic.RateLimitError:
        raise LLMError("Claude API 사용량 한도 초과 — 잠시 후 다시 시도")
    except anthropic.APIStatusError as e:
        raise LLMError("Claude API 오류 %s: %s" % (e.status_code, e.message))
    if resp.stop_reason == "refusal":
        raise LLMError("Claude가 요청을 처리하지 않았습니다(refusal).")
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def summarize(text, category):
    return complete("다음 %s 문서를 실무 담당자용으로 5줄 이내로 요약하세요. 당사자 주장, 결론(주문), 핵심 판단 이유 순서.\n\n%s"
                    % (category, text[:60000]), max_tokens=1500)
