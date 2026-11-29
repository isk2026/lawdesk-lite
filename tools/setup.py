"""PC별 1회 설정: python tools/setup.py offline | online [--oc 인증ID] [--feed https://계정.github.io/저장소]

  offline : 내부망(업무망) PC — 외부 접속 일절 없음. 피드·법령은 파일 반입.
  online  : 외부망(인터넷) PC — GitHub Pages 피드 받기, 법제처 실시간 조회.
설정은 config/settings.json 에 저장되며 git 에 올라가지 않는다.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lite import config, db  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=config.MODES)
    ap.add_argument("--oc", default=None, help="법제처 Open API 인증ID (open.law.go.kr 가입 이메일 @ 앞부분)")
    ap.add_argument("--feed", default=None, help="GitHub Pages 주소")
    ap.add_argument("--org", default=None)
    a = ap.parse_args()
    upd = {"mode": a.mode}
    if a.oc is not None:
        upd["law_oc"] = a.oc
    if a.feed is not None:
        upd["feed_base_url"] = a.feed.rstrip("/")
    if a.org:
        upd["org_name"] = a.org
    config.save_settings(upd)
    config.ensure_dirs()
    db.conn()
    s = config.settings()
    print("설정 저장:", config.SETTINGS_FILE)
    print("  모드 =", s["mode"], "/ OC =", "설정됨" if s.get("law_oc") else "없음", "/ 피드 =", s.get("feed_base_url") or "없음")
    print("  DB   =", config.DB_PATH)
    print("실행: run.bat (또는 python -m lite.server)")


if __name__ == "__main__":
    main()
