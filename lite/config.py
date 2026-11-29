"""경로·설정. config/settings.json(PC별, git 제외) > settings.example.json > 환경변수 순으로 병합."""
import json
import os
import socket
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = Path(os.environ.get("LITE_DATA_DIR") or (ROOT / "data"))
DB_PATH = DATA_DIR / "lite.sqlite3"
FILES_DIR = DATA_DIR / "files"        # 업로드 원본 (건별 폴더)
EXPORT_DIR = DATA_DIR / "exports"     # 자문서·회신안 내보내기
BACKUP_DIR = DATA_DIR / "backup"      # DB 백업
TRANSFER_DIR = DATA_DIR / "transfer"  # 망연계 반입·반출 파일
STATIC_DIR = Path(__file__).resolve().parent / "static"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
MODES = ("offline", "online", "auto")


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _merge(base, over):
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def settings():
    s = load_json(CONFIG_DIR / "settings.example.json", {}) or {}
    _merge(s, load_json(SETTINGS_FILE, {}) or {})
    if os.environ.get("LAW_OC"):
        s["law_oc"] = os.environ["LAW_OC"]
    if os.environ.get("LITE_MODE") in MODES:
        s["mode"] = os.environ["LITE_MODE"]
    if s.get("mode") not in MODES:
        s["mode"] = "offline"
    return s


def save_settings(updates):
    cur = load_json(SETTINGS_FILE, None)
    if cur is None:
        cur = {k: v for k, v in (load_json(CONFIG_DIR / "settings.example.json", {}) or {}).items()
               if not k.startswith("_")}
    _merge(cur, updates)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)
    return cur


_PROBE = {"at": 0.0, "ok": False}


def _probe(timeout=2.5):
    if time.time() - _PROBE["at"] < 600:
        return _PROBE["ok"]
    try:
        with socket.create_connection(("www.law.go.kr", 443), timeout=timeout):
            ok = True
    except OSError:
        ok = False
    _PROBE.update(at=time.time(), ok=ok)
    return ok


def is_online(s=None):
    """외부 호출 허용 여부. offline 이면 어떤 외부 접속도 시도하지 않는다."""
    m = (s or settings())["mode"]
    return m == "online" or (m == "auto" and _probe())


def watch():
    return load_json(CONFIG_DIR / "watch.json", {}) or {}


def issues():
    return watch().get("issues", {})


def aliases():
    return watch().get("law_aliases", {})


def ensure_dirs():
    for d in (DATA_DIR, FILES_DIR, EXPORT_DIR, BACKUP_DIR, TRANSFER_DIR):
        d.mkdir(parents=True, exist_ok=True)
