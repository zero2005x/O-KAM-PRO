#!/usr/bin/env python3
"""
okam_creds.py — 專案共用的憑證／裝置識別碼載入器

用途：讓所有工具與臨時探測腳本都不必在原始碼裡寫死帳密。任何腳本只要

    from okam_creds import credentials
    _c = credentials()
    USER, PWD, DID = _c["user"], _c["password"], _c["did"]

即可取得憑證，程式碼本身不含機密。

優先序（高 → 低）：
  1. 呼叫端明確傳入的值（例如 CLI 的 --user）
  2. 環境變數 OKAM_USER / OKAM_PASSWORD / OKAM_DID / OKAM_UID /
     OKAM_CLIENT_UUID / OKAM_TOKENS（多個 token 用逗號分隔）
  3. 設定檔：預設 research/private/okam_cloud_photos.conf
     （可用 OKAM_CONFIG 或參數指定其他路徑）
  4. 舊路徑 tools/okam_cloud_photos.conf（相容；不建議繼續使用）

設定檔格式（JSON）：

    {
      "user": "your_email@example.com",
      "password": "your_password",
      "did": "AAC1-XXXX-XXXX",
      "uid": "<ACCOUNT_UID>",             // 選用，帳號數字 id
      "client_uuid": "xxxxxxxx-....",  // 選用，手機端 client_uuid
      "tokens": ["...", "..."]         // 選用，僅 _test_events2.py 這類探測用
    }

憑證檔請放在已被 .gitignore 忽略的 research/private/，權限建議 600。
"""
from __future__ import annotations

import json
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(REPO_ROOT, "research", "private",
                              "okam_cloud_photos.conf")
LEGACY_CONFIG = os.path.join(REPO_ROOT, "tools", "okam_cloud_photos.conf")

# config 鍵名 -> 環境變數名
ENV_MAP = {
    "user": "OKAM_USER",
    "password": "OKAM_PASSWORD",
    "did": "OKAM_DID",
    "uid": "OKAM_UID",
    "client_uuid": "OKAM_CLIENT_UUID",
}

REQUIRED = ("user", "password")


def config_path(explicit: str | None = None) -> str:
    """決定要讀哪個設定檔（不保證存在）。"""
    if explicit:
        return explicit
    if os.environ.get("OKAM_CONFIG"):
        return os.environ["OKAM_CONFIG"]
    if os.path.isfile(DEFAULT_CONFIG):
        return DEFAULT_CONFIG
    return LEGACY_CONFIG


def load_config(path: str | None = None) -> dict:
    """讀取 JSON 設定檔；不存在或格式錯誤則回空 dict。"""
    p = config_path(path)
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise SystemExit(f"設定檔無法讀取：{p}（{e}）")
    return data if isinstance(data, dict) else {}


def get(key: str, explicit=None, config: dict | None = None,
        default=None):
    """取單一設定值，依 ENV_MAP 的優先序解析。"""
    if explicit:
        return explicit
    env = ENV_MAP.get(key)
    if env and os.environ.get(env):
        return os.environ[env]
    cfg = load_config() if config is None else config
    value = cfg.get(key)
    return value if value else default


def credentials(explicit: dict | None = None, config: dict | None = None,
                require: bool = True) -> dict:
    """回傳 {user, password, did, uid, client_uuid}；缺必要欄位時給明確指示。"""
    explicit = explicit or {}
    cfg = load_config() if config is None else config
    out = {k: get(k, explicit.get(k), cfg) for k in ENV_MAP}
    if require:
        missing = [k for k in REQUIRED if not out.get(k)]
        if missing:
            envs = "、".join(ENV_MAP[k] for k in missing)
            raise SystemExit(
                f"缺少 {', '.join(missing)}。請在 {config_path()} 設定，"
                f"或設環境變數 {envs}（見 tools/okam_cloud_photos.conf.example）")
    return out


def tokens(explicit=None, config: dict | None = None) -> list[str]:
    """回傳候選 token 清單（給 _test_events2.py 這類探測腳本用）。"""
    if explicit:
        return list(explicit)
    env = os.environ.get("OKAM_TOKENS")
    if env:
        return [t.strip() for t in env.split(",") if t.strip()]
    cfg = load_config() if config is None else config
    value = cfg.get("tokens") or []
    if isinstance(value, str):
        value = [t.strip() for t in value.split(",") if t.strip()]
    return list(value)


def mask(value: str | None) -> str:
    """把機密變成可安全印出的形式。"""
    if not value:
        return "(未設定)"
    if "@" in value:                      # 帳號
        local, _, domain = value.partition("@")
        return f"{local[:2]}{'*' * max(1, len(local) - 2)}@{domain}"
    if len(value) <= 4:
        return "*" * len(value)
    return f"{value[:2]}{'*' * (len(value) - 4)}{value[-2:]}"


if __name__ == "__main__":
    c = credentials(require=False)
    print(f"設定檔：{config_path()}")
    for k in ("user", "password", "did", "uid", "client_uuid"):
        print(f"  {k:12s} = {mask(c.get(k))}")
    print(f"  tokens       = {len(tokens())} 組")
