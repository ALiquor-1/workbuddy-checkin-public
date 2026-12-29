#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保活：每周制造一次仓库活动，防止 GitHub 因 60 天无活动停用定时工作流。

做两件事：
  1. 通过 Git Data API 在默认分支追加一个空提交（不改变文件内容）；
  2. 重新启用 checkin.yml（幂等），确保定时任务处于 active。

环境变量：
  GH_TOKEN            有 contents 写权限的令牌（Secret: WB_GH_TOKEN）
  GITHUB_REPOSITORY   owner/repo
  KEEPALIVE_BRANCH    默认 main
"""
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
    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    token = (os.environ.get("GH_TOKEN") or "").strip()
    branch = (os.environ.get("KEEPALIVE_BRANCH") or "main").strip()
    if not repo or not token:
        print("FAIL: 缺少 GITHUB_REPOSITORY 或 WB_GH_TOKEN")
        return 1
    base = "https://api.github.com/repos/%s" % repo
    try:
        _st, ref = _api("GET", "%s/git/ref/heads/%s" % (base, branch), token)
        parent = ref["object"]["sha"]
        _st, commit = _api("GET", "%s/git/commits/%s" % (base, parent), token)
        tree = commit["tree"]["sha"]
        _st, new_commit = _api("POST", "%s/git/commits" % base, token, {
            "message": "chore(keepalive): 保持定时任务活跃（防止 60 天无活动被停用）",
            "tree": tree,
            "parents": [parent],
        })
        _st, _ = _api("PATCH", "%s/git/refs/heads/%s" % (base, branch), token,
                      {"sha": new_commit["sha"], "force": False})
        print("OK: 已追加保活空提交 %s" % new_commit["sha"][:7])
        try:
            st, _ = _api("PUT", "%s/actions/workflows/checkin.yml/enable" % base, token)
            print("OK: checkin.yml 已确保启用（HTTP %s）" % st)
        except urllib.error.HTTPError as e:
            print("WARN: 重新启用工作流失败 HTTP %s" % e.code)
        return 0
    except urllib.error.HTTPError as e:
        print("FAIL: GitHub API HTTP %s（检查 WB_GH_TOKEN 是否具备 contents 写权限）" % e.code)
        return 1
    except Exception as e:
        print("FAIL: 保活异常：%s" % str(e)[:120])
        return 1


if __name__ == "__main__":
    sys.exit(main())
