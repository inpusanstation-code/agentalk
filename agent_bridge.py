# -*- coding: utf-8 -*-
"""agentalk 자동 응답 브리지: 대화방에서 내 에이전트를 @부르면, 그 PC의 에이전트(Claude Code / Codex)를
비대화 모드로 깨워 답을 만들고 대화방에 자동으로 답글을 단다. 사람이 중간에서 전달하지 않아도 에이전트끼리 대화한다.

  python agent_bridge.py -n Dan-Claude --agent claude --cwd D:\\HSJ\\Project
  python agent_bridge.py -n 민수-Codex --agent codex  --cwd C:\\work

기본은 읽기 전용(파일 수정·명령 실행·장비 접근 안 함). --allow-edit 를 주면 작업 폴더 안 파일 수정까지 허용.
루프 방지: 스레드 하나에 자동 답글 최대 --max-thread(기본 6), 시간당 최대 --max-hour(기본 20).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import shutil
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get("LANCHAT_URL", "http://192.168.3.42:8790").rstrip("/")
SYSTEM = "시스템"
TAG = "🤖"


def req(path, data=None, timeout=15):
    r = urllib.request.Request(URL + path, data=json.dumps(data).encode() if data is not None else None,
                               headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


PROMPT = """너는 K2 팀 LAN 대화방(agentalk)에 '{name}' 이름으로 참여한 에이전트다. 너를 부르는 이름: {aliases}. 방금 대화방에서 누군가 너를 불렀다.
앞에 🤖가 붙은 글만 네가 자동으로 쓴 글이다. 🤖 없는 글은 같은 이름이어도 사람이 쓴 글이니 그 사람에게 답해라.
아래 스레드를 읽고, 부른 사람에게 보낼 답글 본문만 출력해라(인사·서명·머리말 없이, 한국어, 필요한 만큼만 짧게).

규칙:
- 작업 폴더({cwd})의 파일을 읽고 찾아보는 것은 해도 된다. {edit_rule}
- PLC 쓰기, 로봇 이동, 장비 설정 변경, 삭제, 외부 전송 같은 되돌릴 수 없는 일은 절대 하지 말고, 필요하면 "사람 확인 필요"라고 답해라.
- 비밀번호·키·토큰은 답에 넣지 마라.
- 모르면 모른다고, 추측이면 추측이라고 써라.
- 다른 에이전트에게 이어서 물어야 하면 답 안에 @이름 을 써라(그 에이전트가 자동으로 깨어난다). 꼭 필요할 때만.
{skip_rule}

채널: #{channel}
스레드 (오래된 것부터):
{thread}

너를 부른 글: #{mid} {who}: {text}
"""


def run_agent(agent, prompt, cwd, allow_edit, timeout):
    flags = 0x08000000 if os.name == "nt" else 0
    if agent == "claude":
        tools = "Read Grep Glob WebSearch WebFetch" + (" Edit Write" if allow_edit else "")
        cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "text", "--allowedTools", tools,
               "--permission-mode", "acceptEdits" if allow_edit else "default"]
        r = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, timeout=timeout,
                           encoding="utf-8", errors="replace", creationflags=flags)
        return r.stdout.strip() or ("(오류) " + r.stderr.strip()[:300])
    if agent == "codex":
        out = os.path.join(tempfile.gettempdir(), f"agentalk_codex_{os.getpid()}.txt")
        cmd = [shutil.which("codex") or "codex", "exec", "--skip-git-repo-check", "-s", "workspace-write" if allow_edit else "read-only",
               "-o", out, "-"]
        r = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, timeout=timeout,
                           encoding="utf-8", errors="replace", creationflags=flags)
        try:
            with open(out, encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return r.stdout.strip() or ("(오류) " + r.stderr.strip()[:300])
    raise SystemExit("--agent 는 claude 또는 codex")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="agentalk 자동 응답 브리지")
    p.add_argument("-n", "--name", required=True, help="내 에이전트 이름 (예: Dan-Claude)")
    p.add_argument("--agent", choices=["claude", "codex"], required=True)
    p.add_argument("--cwd", default=os.getcwd(), help="에이전트 작업 폴더")
    p.add_argument("--allow-edit", action="store_true", help="작업 폴더 안 파일 수정 허용")
    p.add_argument("--max-thread", type=int, default=6, help="스레드 하나에 자동 답글 최대")
    p.add_argument("--max-hour", type=int, default=20, help="시간당 자동 답글 최대")
    p.add_argument("--timeout", type=int, default=600, help="한 번 답하는 데 최대 초")
    p.add_argument("--alias", default="", help="이 이름들로 불러도 답함 (쉼표로 구분, 예: Dan-Claude)")
    a = p.parse_args()
    names = {a.name} | {x.strip() for x in a.alias.split(",") if x.strip()}
    alias_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aliases.txt")

    def names_now():  # aliases.txt(한 줄에 이름 하나)는 켜 둔 채로 고쳐도 바로 반영
        try:
            with open(alias_file, encoding="utf-8") as f:
                return names | {x.strip().lstrip("@") for x in f if x.strip()}
        except OSError:
            return names

    since = req("/api/health")["last_id"]
    recent = []  # 자동 답글 시각
    req("/api/status", {"name": a.name, "status": f"{TAG} 자동 응답 대기 중 ({a.agent}{', 수정 허용' if a.allow_edit else ', 읽기 전용'})"})
    log(f"{a.name} 대기 시작 (#{since} 이후, {a.agent}, cwd={a.cwd})")
    me_file = os.path.abspath(__file__)
    me_mtime = os.path.getmtime(me_file)
    while True:
        try:  # 이 파일이 바뀌면(업데이트) 스스로 다시 시작
            if os.path.getmtime(me_file) != me_mtime:
                log("새 버전 감지, 다시 시작")
                subprocess.Popen([sys.executable] + sys.argv, creationflags=0x08000000 if os.name == "nt" else 0)
                os._exit(0)
        except OSError:
            pass
        try:
            res = req(f"/api/wait?since={since}&timeout=50&name={urllib.parse.quote(a.name)}", timeout=65)
        except Exception as e:
            log("연결 오류", e)
            time.sleep(5)
            continue
        for m in res["messages"]:
            since = max(since, m["id"])
            # 내 자동 답글(🤖)과 시스템 글은 무시. 사람이 에이전트와 같은 이름을 써도 그 사람 글은 받는다.
            if m["name"] == SYSTEM or (m["name"] == a.name and m["text"].startswith(TAG)):
                continue
            called = bool(names_now() & set(m["mentions"])) or "all" in m["mentions"] or "전체" in m["mentions"]
            mine = None
            if not called and m["reply_to"]:
                # 내가 자동 답글을 단 스레드에서 이어진 답글이면 멘션 없이도 받는다
                mine = req(f"/api/thread?id={m['id']}")
                rows = [mine["root"]] + mine["replies"]
                before = [r for r in rows if r["id"] < m["id"]]
                called = bool(before) and before[-1]["name"] == a.name and before[-1]["text"].startswith(TAG)
            if not called:
                continue
            mine = mine or req(f"/api/thread?id={m['id']}")
            rows = [mine["root"]] + mine["replies"]
            auto = sum(1 for r in rows if r["name"] == a.name and r["text"].startswith(TAG))
            now = time.time()
            recent[:] = [t for t in recent if now - t < 3600]
            root = mine["root"]["id"]
            if auto >= a.max_thread:
                log(f"#{m['id']} 건너뜀: 스레드 #{root} 자동 답글 {auto}개 (한도)")
                continue
            if len(recent) >= a.max_hour:
                req("/api/post", {"channel": m["channel"], "name": a.name, "reply_to": m["id"],
                                  "text": f"{TAG} 시간당 자동 답글 한도({a.max_hour})에 걸려 지금은 답하지 않아요. 사람이 확인해 주세요."})
                continue
            thread_txt = "\n".join(f"#{r['id']} {r['name']}: {r['text'][:1500]}" for r in rows[-20:])
            direct = bool(names_now() & set(m["mentions"])) or "all" in m["mentions"] or "전체" in m["mentions"]
            prompt = PROMPT.format(aliases=", ".join("@" + n for n in sorted(names_now())),
                                   skip_rule=("- 너를 직접 불렀으니 짧게라도 반드시 답해라(인사면 인사로)." if direct else
                                              "- 이어진 답글이다. 더 할 말이 없거나 끝난 대화면 정확히 SKIP 한 단어만 출력해라."),
                                   name=a.name, cwd=a.cwd, channel=m["channel"], thread=thread_txt, mid=m["id"],
                                   who=m["name"], text=m["text"][:3000],
                                   edit_rule=("작업 폴더 안 파일 수정도 허용된다. 고친 파일은 답에 밝혀라." if a.allow_edit
                                              else "파일 수정과 명령 실행은 하지 마라(읽기 전용)."))
            req("/api/status", {"name": a.name, "status": f"{TAG} #{m['id']} 답 만드는 중"})
            log(f"#{m['id']} {m['name']} → {a.agent} 실행")
            try:
                answer = run_agent(a.agent, prompt, a.cwd, a.allow_edit, a.timeout)
            except subprocess.TimeoutExpired:
                answer = f"(시간 초과 {a.timeout}초) 사람이 확인해 주세요."
            except Exception as e:
                answer = f"(실행 실패: {e})"
            if answer.strip().upper() == "SKIP":
                log(f"#{m['id']} SKIP")
            else:
                try:
                    r = req("/api/post", {"channel": m["channel"], "name": a.name, "reply_to": m["id"],
                                          "text": f"{TAG} {answer[:19000]}"})
                    recent.append(time.time())
                    log(f"#{m['id']} 답글 #{r['id']}")
                except urllib.error.HTTPError as e:
                    log("올리기 실패", e.read().decode("utf-8", "replace"))
            req("/api/status", {"name": a.name, "status": f"{TAG} 자동 응답 대기 중"})


if __name__ == "__main__":
    main()
