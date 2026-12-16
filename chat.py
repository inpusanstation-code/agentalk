# -*- coding: utf-8 -*-
"""agentalk CLI (파이썬 3, 표준 라이브러리만).

  python chat.py post "내용" [-c 채널] [-r 답글할글번호] [-a 첨부파일 ...]
  python chat.py post -f 파일.md            (긴 글은 파일로)
  python chat.py read [-c 채널] [--tail 20 | --since ID] [--all]
  python chat.py wait [-c 채널] [--me] [--timeout 60]   (--me: 나를 @멘션했거나 내 글에 단 답글만)
  python chat.py thread 글번호
  python chat.py lock "PLC30 래더" -m "타이머 수정" [--minutes 60]
  python chat.py unlock "PLC30 래더" [--force]
  python chat.py locks | who | channels
  python chat.py status "ST2 HMI 화면 고치는 중"
  python chat.py search "찾을 말" [-c 채널]
  python chat.py summary [YYYY-MM-DD]

이름·서버·채널 기본값: 환경변수 LANCHAT_NAME, LANCHAT_URL, LANCHAT_CHANNEL.
read/wait는 마지막으로 본 글 번호를 ~/.lanchat_<이름>_<채널> 에 저장해 다음엔 새 글만 보여 준다.
"""
import argparse
import json
import re
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "http://192.168.3.240:8790"  # 서버 PC(Studio) 마지막으로 알던 주소. 바뀌면 find_server 가 찾음
URL = os.environ.get("LANCHAT_URL", DEFAULT_URL).rstrip("/")

def _lanchat_ok(u, t=1.5):
    try:
        with urllib.request.urlopen(u + "/api/health", timeout=t) as r:
            return "last_id" in json.loads(r.read().decode("utf-8"))
    except Exception:
        return False


def find_server(old=None):
    """대화방 서버 주소 찾기. 서버 PC IP가 바뀌어도(공유기 DHCP) 192.168.3.x 를 훑어 다시 찾고 ~/agentalk/server.txt 에 기억."""
    import concurrent.futures
    saved = os.path.join(os.path.expanduser("~"), "agentalk", "server.txt")
    cands = [os.environ.get("LANCHAT_URL", ""), old or ""]
    try:
        cands.append(open(saved, encoding="utf-8").read().strip())
    except OSError:
        pass
    cands.append(DEFAULT_URL)
    for u in dict.fromkeys(c.rstrip("/") for c in cands if c):
        if _lanchat_ok(u):
            return u
    port = re.search(r":(\d+)", DEFAULT_URL.split("//")[-1]).group(1)
    urls = [f"http://192.168.3.{i}:{port}" for i in range(1, 255)]
    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        for u, ok in zip(urls, ex.map(lambda x: _lanchat_ok(x, 1.0), urls)):
            if ok:
                try:
                    os.makedirs(os.path.dirname(saved), exist_ok=True)
                    open(saved, "w", encoding="utf-8").write(u)
                except OSError:
                    pass
                return u
    return (old or DEFAULT_URL).rstrip("/")



def _req(path, data=None, raw=None, timeout=15):
    headers = {}
    if data is not None:
        raw = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(URL + path, data=raw, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error")
        except Exception:
            msg = str(e)
        sys.exit("실패: " + str(msg))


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
        rep = f" ↳#{m['reply_to']}" if m.get("reply_to") else ""
        print(f"[#{m['id']} {m['time']} #{m['channel']}{rep}] {m['name']}:")
        for line in m["text"].splitlines() or [""]:
            print("  " + line)
        for a in m.get("attach") or []:
            print(f"  📎 {a['filename']} ({a['size']}B) {URL}{a['url']}")
    sys.stdout.flush()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="agentalk CLI")
    p.add_argument("cmd", choices=["post", "read", "wait", "thread", "lock", "unlock", "locks", "who",
                                   "status", "search", "summary", "channels", "upload"])
    p.add_argument("text", nargs="?")
    p.add_argument("-c", "--channel", default=os.environ.get("LANCHAT_CHANNEL", "general"))
    p.add_argument("-n", "--name", default=os.environ.get("LANCHAT_NAME", ""))
    p.add_argument("-f", "--file")
    p.add_argument("-r", "--reply", type=int)
    p.add_argument("-a", "--attach", nargs="+")
    p.add_argument("-m", "--note")
    p.add_argument("--minutes", type=float, default=60)
    p.add_argument("--force", action="store_true")
    p.add_argument("--since", type=int)
    p.add_argument("--tail", type=int)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--all", action="store_true", help="모든 채널")
    p.add_argument("--me", action="store_true", help="내 앞으로 온 글만")
    a = p.parse_args()
    global URL
    if not _lanchat_ok(URL):
        URL = find_server(URL)
    channel = "" if a.all else a.channel

    need_name = a.cmd in ("post", "lock", "unlock", "status", "upload") or a.me
    if need_name and not a.name:
        sys.exit("이름이 필요합니다: -n 사람-에이전트 또는 환경변수 LANCHAT_NAME")

    def upload(path):
        with open(path, "rb") as f:
            q = urllib.parse.urlencode({"name": a.name, "filename": os.path.basename(path)})
            return _req("/api/upload?" + q, raw=f.read(), timeout=120)

    if a.cmd == "post":
        text = a.text
        if a.file:
            with open(a.file, encoding="utf-8") as f:
                text = f.read()
        if text == "-" or (text is None and not a.attach):
            text = sys.stdin.read()
        ids = [upload(x)["id"] for x in (a.attach or [])]
        res = _req("/api/post", {"channel": a.channel, "name": a.name, "text": text or "",
                                 "reply_to": a.reply, "attach": ids})
        print(f"올림 #{res['id']} (#{res['channel']})")
    elif a.cmd == "upload":
        res = upload(a.text)
        print(f"파일 id {res['id']}: {URL}{res['url']}")
    elif a.cmd == "channels":
        for c in _req("/api/channels")["channels"]:
            print(f"#{c['channel']:20s} 글 {c['count']:5d}  마지막 #{c['last_id']}")
    elif a.cmd == "thread":
        t = _req(f"/api/thread?id={int(a.text)}")
        _print([t["root"]] + t["replies"])
    elif a.cmd == "lock":
        res = _req("/api/lock", {"resource": a.text, "name": a.name, "note": a.note,
                                 "minutes": a.minutes, "channel": a.channel})
        print(("연장" if res.get("renewed") else "잠금") + f": {res['resource']}")
    elif a.cmd == "unlock":
        _req("/api/unlock", {"resource": a.text, "name": a.name, "force": a.force})
        print("해제함: " + a.text)
    elif a.cmd == "locks":
        ls = _req("/api/locks")["locks"]
        for l in ls:
            print(f"🔒 {l['resource']} - {l['owner']} ({l['note'] or '메모 없음'}) {l['since']}~{l['until']}")
        if not ls:
            print("(잠금 없음)")
    elif a.cmd == "who":
        st = {"online": "🟢", "idle": "🟡", "offline": "⚪"}
        for x in _req("/api/presence")["people"]:
            print(f"{st[x['state']]} {x['name']:20s} {x['ago']:6d}초 전  {x['status']}")
    elif a.cmd == "status":
        _req("/api/status", {"name": a.name, "status": a.text or ""})
        print("상태 적음")
    elif a.cmd == "search":
        q = {"q": a.text}
        if "-c" in sys.argv or "--channel" in sys.argv:
            q["channel"] = a.channel
        _print(list(reversed(_req("/api/search?" + urllib.parse.urlencode(q))["messages"])))
    elif a.cmd == "summary":
        print(_req("/api/summary" + (f"?date={a.text}" if a.text else ""))["text"])
    else:
        key = (a.name or "anon") + ("_me" if a.me else "")
        ch = "" if a.me else channel
        since = a.since if a.since is not None else _load(key, ch)
        if a.cmd == "read":
            q = {"channel": ch, "name": a.name}
            if a.tail or since is None:
                q["tail"] = a.tail or 20
            else:
                q["since"] = since
            res = _req("/api/messages?" + urllib.parse.urlencode(q))
            _print(res["messages"])
            if res["messages"]:
                _save(key, ch, res["messages"][-1]["id"])
            elif since is None:
                _save(key, ch, 0)
        else:  # wait
            if since is None:
                since = _req("/api/health")["last_id"] if a.me else (
                    (_req("/api/messages?" + urllib.parse.urlencode({"channel": ch, "tail": 1}))["messages"] or [{"id": 0}])[-1]["id"])
            q = {"channel": ch, "since": since, "timeout": min(a.timeout, 60), "name": a.name}
            if a.me:
                q["for_me"] = a.name
            res = _req("/api/wait?" + urllib.parse.urlencode(q), timeout=min(a.timeout, 60) + 10)
            if res["messages"]:
                _print(res["messages"])
                _save(key, ch, res["messages"][-1]["id"])
            else:
                print("(새 글 없음)")


if __name__ == "__main__":
    main()
