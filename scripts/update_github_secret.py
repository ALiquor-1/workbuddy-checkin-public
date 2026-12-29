#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 run_growth_ci.py 轮换出的新长效令牌回写到 GitHub Secret（仅 Actions 使用）。

长效令牌（WB_REFRESH_TOKEN）每次刷新都会轮换出新值（有效期约 30 天）。
本脚本读取 WB_ROTATE_OUT 指向的 0600 临时文件，用仓库公钥（libsodium SealedBox）
加密后通过 REST API 更新 Secret，随后销毁临时文件。

环境变量：
  GH_TOKEN            有该仓库 Secrets 写权限的令牌（Secret: WB_GH_TOKEN）
  GITHUB_REPOSITORY   owner/repo（Actions 自动注入）
  WB_ROTATE_OUT       轮换文件路径（由工作流注入，与 run_growth_ci.py 一致）

全程不打印令牌内容，只报告是否回写成功。没有轮换文件时静默跳过（返回 0）。
"""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request


def _api(method, url, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw else None)


def main():
    ap = argparse.ArgumentParser(description="回写轮换后的 WorkBuddy 长效令牌到 GitHub Secret")
    ap.add_argument("--file", default=os.environ.get("WB_ROTATE_OUT", ""))
    ap.add_argument("--secret-name", default="WB_REFRESH_TOKEN")
    args = ap.parse_args()

    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    token = (os.environ.get("GH_TOKEN") or "").strip()
    path = (args.file or "").strip()

    if not repo or not token:
        print("SKIP: 未配置 WB_GH_TOKEN 或非 Actions 环境，跳过回写")
        return 0
    if not path or not os.path.isfile(path):
        print("SKIP: 本次没有新的轮换令牌，无需回写")
        return 0

    try:
        with open(path, "r", encoding="utf-8") as f:
            new_rt = (json.load(f).get("refresh_token") or "").strip()
    except Exception as e:
        print("FAIL: 读取轮换文件失败：%s" % str(e)[:120])
        return 1
    finally:
        try:
            os.remove(path)
        except Exception:
            pass

    if len(new_rt) < 64 or new_rt.startswith("{"):
        print("FAIL: 轮换文件内容无效（长度不足或为信封）")
        return 1

    try:
        from nacl import public
    except Exception as e:
        print("FAIL: 缺少 pynacl 依赖，无法加密 Secret：%s" % str(e)[:80])
        return 1

    base = "https://api.github.com/repos/%s" % repo
    try:
        _st, pk = _api("GET", base + "/actions/secrets/public-key", token)
        box = public.SealedBox(public.PublicKey(base64.b64decode(pk["key"])))
        enc = base64.b64encode(box.encrypt(new_rt.encode("utf-8"))).decode("ascii")
        st, _ = _api("PUT", "%s/actions/secrets/%s" % (base, args.secret_name), token,
                     {"encrypted_value": enc, "key_id": pk["key_id"]})
    except urllib.error.HTTPError as e:
        print("FAIL: GitHub API HTTP %s（检查 WB_GH_TOKEN 是否具备 Secrets 写权限）" % e.code)
        return 1
    except Exception as e:
        print("FAIL: 回写异常：%s" % str(e)[:120])
        return 1

    if st in (200, 201, 204):
        print("OK: 已回写轮换后的 %s（HTTP %s，值不回显）" % (args.secret_name, st))
        return 0
    print("FAIL: 回写 %s 返回 HTTP %s" % (args.secret_name, st))
    return 1


if __name__ == "__main__":
    sys.exit(main())
