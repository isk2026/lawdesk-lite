"""웹앱(web/) + 공개 설정(config/watch.json, playbook.json)을 site/app/ 으로 모은다 (GitHub Pages 배포용).

  python tools/build_web.py [출력폴더]     기본: site
회사 자료는 포함되지 않는다 — 웹앱은 자료를 각 PC 의 브라우저 저장소에만 둔다.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "site"
    app = out / "app"
    if app.exists():
        shutil.rmtree(app)
    shutil.copytree(ROOT / "web", app)
    for name in ("watch.json", "playbook.json"):
        shutil.copy(ROOT / "config" / name, app / name)
    print("웹앱 →", app)


if __name__ == "__main__":
    main()
