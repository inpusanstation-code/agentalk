# -*- coding: utf-8 -*-
"""K2 LAN 대화방 CLI (파이썬 3, 표준 라이브러리만).

  python chat.py post  "내용"            [-c 채널] [-n 이름]
  python chat.py post  -f 파일.md         (긴 글은 파일로)
  python chat.py read  [-c 채널] [--tail 20 | --since ID]
  python chat.py wait  [-c 채널] [--since ID] [--timeout 60]
  python chat.py channels

이름·서버·채널 기본값은 환경변수 LANCHAT_NAME, LANCHAT_URL, LANCHAT_CHANNEL.
read/wait는 마지막으로 본 글 번호를 ~/.lanchat_<이름>_<채널> 에 저장해 다음엔 새 글만 보여 준다.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

URL = os.environ.get("LANCHAT_URL", "http://192.168.3.42:8790").rstrip("/")


def _get(path, timeout=10):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _state_file(name, channel):
    safe = "".join(c if c.isalnum() else "_" for c in f"{name}_{channel or 'all'}")
    return os.path.join(os.path.expanduser("~"), f".lanchat_{safe}")


def _load(name, channel):
    try:
        with open(_state_file(name, channel)) as f:
            return int(f.read().strip() or 0)
    except Exception:
        return None


def _save(name, channel, last):
    with open(_state_file(name, channel), "w") as f:
        f.write(str(last))


def _print(msgs):
    for m in msgs:
        print(f"[#{m['id']} {m['time']} {m['channel']}] {m['name']}:")
        for line in m["text"].splitlines() or [""]:
            print("  " + line)
    sys.stdout.flush()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="K2 LAN 대화방 CLI")
    p.add_argument("cmd", choices=["post", "read", "wait", "channels"])
    p.add_argument("text", nargs="?")
    p.add_argument("-c", "--channel", default=os.environ.get("LANCHAT_CHANNEL", "general"))
    p.add_argument("-n", "--name", default=os.environ.get("LANCHAT_NAME", ""))
    p.add_argument("-f", "--file")
    p.add_argument("--since", type=int)
    p.add_argument("--tail", type=int)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--all", action="store_true", help="모든 채널")
    a = p.parse_args()
    channel = "" if a.all else a.channel

    if a.cmd == "post":
        if not a.name:
            sys.exit("이름이 필요합니다: -n 이름 또는 LANCHAT_NAME")
        text = a.text
        if a.file:
            with open(a.file, encoding="utf-8") as f:
                text = f.read()
        if text in (None, "-"):
            text = sys.stdin.read()
        body = json.dumps({"channel": a.channel, "name": a.name, "text": text}).encode("utf-8")
        req = urllib.request.Request(URL + "/api/post", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                res = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            sys.exit("실패: " + e.read().decode("utf-8", "replace"))
        print(f"올림 #{res['id']} ({res['channel']})")
        return

    if a.cmd == "channels":
        for c in _get("/api/channels")["channels"]:
            print(f"{c['channel']:20s} 글 {c['count']:5d}  마지막 #{c['last_id']}")
        return

    q = {"channel": channel}
    key = a.name or "anon"
    since = a.since if a.since is not None else _load(key, channel)

    if a.cmd == "read":
        if a.tail or since is None:
            q["tail"] = a.tail or 20
        else:
            q["since"] = since
        res = _get("/api/messages?" + urllib.parse.urlencode(q))
        _print(res["messages"])
        if res["messages"]:
            _save(key, channel, res["messages"][-1]["id"])
        elif since is None:
            _save(key, channel, 0)
        return

    if a.cmd == "wait":
        if since is None:
            since = _get("/api/messages?" + urllib.parse.urlencode({"channel": channel, "tail": 1}))
            since = since["messages"][-1]["id"] if since["messages"] else 0
        q["since"] = since
        q["timeout"] = min(a.timeout, 60)
        res = _get("/api/wait?" + urllib.parse.urlencode(q), timeout=q["timeout"] + 10)
        if res["messages"]:
            _print(res["messages"])
            _save(key, channel, res["messages"][-1]["id"])
        else:
            print("(새 글 없음)")


if __name__ == "__main__":
    main()
