"""설정 읽기. 경로는 모두 controller/ 폴더 기준 상대경로로 적고, 여기서 절대경로로 바꾼다."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent          # medication/controller
DEFAULT_CONFIG = ROOT / "config/devices.yaml"


def path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def load_yaml(p, default=None):
    p = path(p)
    if not p.is_file():
        if default is not None:
            return default
        raise FileNotFoundError(f"설정 파일 없음: {p}")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def save_yaml(p, data):
    p = path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tmp.replace(p)


def load_config(p=None):
    cfg = load_yaml(p or DEFAULT_CONFIG)
    cfg.setdefault("adapter", "mock")
    cfg.setdefault("adapters", {})
    cfg.setdefault("robot_wait_timeout_s", 120)
    cfg.setdefault("controller_id", "med-01")
    cfg.setdefault("heartbeat_s", 2.0)
    return cfg


def adapter_kind(cfg, device):
    """장비별 mock/real. adapters: {soarm: mock}처럼 장비마다 바꿀 수 있고, 없으면 adapter 값."""
    return (cfg.get("adapters") or {}).get(device) or cfg["adapter"]


def set_nested(d, dotted, value):
    keys = dotted.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def get_nested(d, dotted, default=None):
    for k in dotted.split("."):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d
