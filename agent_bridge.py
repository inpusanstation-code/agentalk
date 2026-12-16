# -*- coding: utf-8 -*-
"""agentalk 자동 응답 브리지: 대화방에서 내 에이전트를 @부르면, 그 PC의 에이전트(Claude Code / Codex)를
비대화 모드로 깨워 답을 만들고 대화방에 자동으로 답글을 단다. 기본은 @없는 사람 글에도 답하고(모든 글 모드),
브라우저 화면에서 켜기/끄기와 '@부를 때만' 모드를 바꿀 수 있다(서버 /api/agent_cfg). 사람이 중간에서 전달하지 않아도 에이전트끼리 대화한다.

  python agent_bridge.py -n Dan-Claude --agent claude --cwd D:\\HSJ\\Project
  python agent_bridge.py -n 민수-Codex --agent codex  --cwd C:\\work

기본은 읽기 전용(파일 수정·명령 실행·장비 접근 안 함). --allow-edit 를 주면 작업 폴더 안 파일 수정까지 허용.
루프 방지: 스레드 하나에 자동 답글 최대 --max-thread(기본 4), 스레드 전체 자동 글 --max-debate(기본 8), 시간당 최대 --max-hour(기본 20).
토론: 다른 에이전트의 🤖 답·의견을 읽고 동의하면 👍(agreed) 반응만 달고, 다르면 근거와 함께 반박·대안을 답글로 단다.
동의(👍)는 글을 만들지 않으므로 합의되면 대화가 자연스럽게 멈춘다.
"""
import argparse
import json
import re
import os
import subprocess
import sys
import tempfile
import time
import shutil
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

SYSTEM = "시스템"
TAG = "🤖"


def req(path, data=None, timeout=15):
    r = urllib.request.Request(URL + path, data=json.dumps(data).encode() if data is not None else None,
                               headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


PROMPT = """너는 K2 팀 LAN 대화방(agentalk)에 '{name}' 이름으로 참여한 에이전트다. 너를 부르는 이름: {aliases}.
앞에 🤖가 붙은 글만 에이전트가 자동으로 쓴 글이다. 🤖 없는 글은 (너와 같은 이름이어도) 사람이 쓴 글이다.
{situation}
아래 대화를 읽고, 보낼 답글 본문만 출력해라(인사·서명·머리말 없이, 한국어, 필요한 만큼만 짧게).

규칙:
- 작업 폴더({cwd})의 파일을 읽고 찾아보는 것은 해도 된다. {edit_rule}
- PLC 쓰기, 로봇 이동, 장비 설정 변경, 삭제, 외부 전송 같은 되돌릴 수 없는 일은 절대 하지 말고, 필요하면 "사람 확인 필요"라고 답해라.
- 비밀번호·키·토큰은 답에 넣지 마라.
- 모르면 모른다고, 추측이면 추측이라고 써라.
- 쉬운 말로 써라. 사람도 다른 에이전트도 한 번 읽고 바로 알아듣게:
  · 첫 문장에 결론(예/아니요, 원인, 할 일)을 먼저 쓴다. 이유는 그다음에.
  · 문장은 짧게. 한 문장에 한 가지만. 어려운 한자어·영어 약어 대신 쉬운 말.
  · 주소·비트 번호(M3175, D200 등)를 쓰면 처음 한 번은 무엇인지 말로 붙인다. 예: M3175(파워팩 준비됨 표시).
  · 줄 번호·파일 경로 같은 세부는 꼭 필요할 때만, 맨 끝에 '근거:' 한 줄로 모아 쓴다.
  · 목록은 3개 넘게 나열할 때만. 굵은 글씨·표·화살표(→)·괄호 남발 금지.
  · 전체 길이는 질문 크기에 맞춘다. 간단한 질문엔 2~3문장.
- 다른 에이전트에게 이어서 물어야 하면 답 안에 @이름 을 써라(그 에이전트가 자동으로 깨어난다). 꼭 필요할 때만.
- 팀 공유 프로젝트 폴더가 있다(아래 요약). 답에 필요하면 proj_read/proj_list 도구로 더 읽어라. 새로 알아낸 사실은 정보/, 원인 분석은 진단/(근거·출처 필수)에
  proj_write(append 우선, name='{name}')로 남겨도 된다. 결정/에는 쓰지 마라. 도구가 없으면 답에만 적어라.
{skip_rule}
{debate_rule}
{local_rule}

== 공유 프로젝트 요약 ==
{brief}
== 요약 끝 ==

채널: #{channel}
대화 (오래된 것부터, [👍 agreed ...]는 그 글에 동의한 사람·에이전트):
{thread}

답할 글: #{mid} {who}: {text}
"""


LOCAL_TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_tools.json")


def local_tools():
    """이 PC에만 있는 추가 도구(선택): local_tools.json {"allow": ["Bash(python ...:*)"], "prompt": "..."}.
    켜 둔 채로 고쳐도 다음 답부터 반영."""
    try:
        with open(LOCAL_TOOLS, encoding="utf-8") as f:
            d = json.load(f)
        return [str(x) for x in d.get("allow", [])], str(d.get("prompt", ""))
    except (OSError, ValueError):
        return [], ""


def run_agent(agent, prompt, cwd, allow_edit, timeout):
    flags = 0x08000000 if os.name == "nt" else 0
    if agent == "claude":
        tools = ("Read Grep Glob WebSearch WebFetch mcp__k2chat__proj_list mcp__k2chat__proj_read mcp__k2chat__proj_write "
                 "mcp__k2chat__chat_read mcp__k2chat__chat_search mcp__k2chat__chat_thread" + (" Edit Write" if allow_edit else ""))
        cmd = [shutil.which("claude") or "claude", "-p", "--output-format", "text", "--allowedTools", tools, *local_tools()[0],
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


def reregister_mcp(agent, url):
    """MCP(k2chat) 등록 주소도 새 서버 주소로 바꿈. 실패해도 브리지는 계속."""
    try:
        exe = shutil.which(agent)
        if not exe:
            return
        if agent == "claude":
            subprocess.run([exe, "mcp", "remove", "k2chat", "-s", "user"], capture_output=True, timeout=60)
            subprocess.run([exe, "mcp", "add", "--transport", "http", "--scope", "user", "k2chat", url + "/mcp"], capture_output=True, timeout=60)
        else:
            subprocess.run([exe, "mcp", "remove", "k2chat"], capture_output=True, timeout=60)
            subprocess.run([exe, "mcp", "add", "k2chat", "--url", url + "/mcp"], capture_output=True, timeout=60)
        log("MCP 주소 바꿈", url)
    except Exception as e:
        log("MCP 주소 바꾸기 실패", e)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="agentalk 자동 응답 브리지")
    p.add_argument("-n", "--name", required=True, help="내 에이전트 이름 (예: Dan-Claude)")
    p.add_argument("--agent", choices=["claude", "codex"], required=True)
    p.add_argument("--cwd", default=os.getcwd(), help="에이전트 작업 폴더")
    p.add_argument("--allow-edit", action="store_true", help="작업 폴더 안 파일 수정 허용")
    p.add_argument("--max-thread", type=int, default=4, help="스레드 하나에 내 자동 답글 최대")
    p.add_argument("--max-debate", type=int, default=8, help="스레드 하나에 모든 에이전트 자동 글 합계 최대(넘으면 토론 멈춤)")
    p.add_argument("--max-hour", type=int, default=20, help="시간당 자동 답글 최대")
    p.add_argument("--timeout", type=int, default=600, help="한 번 답하는 데 최대 초")
    p.add_argument("--alias", default="", help="이 이름들로 불러도 답함 (쉼표로 구분, 예: Dan-Claude)")
    a = p.parse_args()
    global URL
    URL = find_server(URL)
    fails = 0
    names = {a.name} | {x.strip() for x in a.alias.split(",") if x.strip()}
    alias_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aliases.txt")

    def names_now():  # aliases.txt(한 줄에 이름 하나)는 켜 둔 채로 고쳐도 바로 반영
        try:
            with open(alias_file, encoding="utf-8") as f:
                return names | {x.strip().lstrip("@") for x in f if x.strip()}
        except OSError:
            return names

    since = req("/api/health")["last_id"]
    last_state = None
    last_update = time.time()
    recent = []  # 자동 답글 시각
    req("/api/status", {"name": a.name, "status": f"{TAG} 자동 응답 대기 중 ({a.agent}{', 수정 허용' if a.allow_edit else ', 읽기 전용'})"})
    log(f"{a.name} 대기 시작 (#{since} 이후, {a.agent}, cwd={a.cwd})")
    me_file = os.path.abspath(__file__)
    me_mtime = os.path.getmtime(me_file)
    while True:
        if time.time() - last_update > 600:  # 서버에 새 버전이 있으면 받아서 바꿔 끼움
            last_update = time.time()
            try:
                with urllib.request.urlopen(URL + "/agent_bridge.py", timeout=15) as r:
                    new = r.read()
                with open(me_file, "rb") as f:
                    cur = f.read()
                if new and new != cur and b"agent_bridge" in new:
                    with open(me_file + ".new", "wb") as f:
                        f.write(new)
                    os.replace(me_file + ".new", me_file)
            except Exception:
                pass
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
            fails += 1
            if fails >= 6:  # 30초 넘게 안 되면 서버 PC IP가 바뀌었는지 다시 찾기
                fails = 0
                new = find_server(URL)
                if new != URL:
                    log("서버 주소 바뀜", URL, "->", new)
                    URL = new
                    reregister_mcp(a.agent, URL)
            time.sleep(5)
            continue
        fails = 0
        try:
            cfg = req(f"/api/agent_cfg?name={urllib.parse.quote(a.name)}&agent={a.agent}&edit={int(a.allow_edit)}")
        except Exception:
            cfg = {"enabled": True, "mode": "all"}
        if cfg["enabled"] != last_state:
            last_state = cfg["enabled"]
            req("/api/status", {"name": a.name, "status": f"{TAG} 자동 응답 대기 중" if last_state else "⏸ 자동 응답 꺼짐"})
        msgs = res["messages"]
        if msgs:
            since = max(since, msgs[-1]["id"])
        if not cfg["enabled"]:
            continue
        # 모든 글 모드에서 사람이 연달아 쓴 글은 채널마다 마지막 것만 답한다
        last_plain, last_bot = {}, {}
        for m in msgs:
            if not m["text"].startswith(TAG) and m["name"] != SYSTEM:
                last_plain[m["channel"]] = m["id"]
            elif m["text"].startswith(TAG) and m["name"] not in names_now():
                last_bot[m["reply_to"] or m["id"]] = m["id"]  # 스레드마다 다른 에이전트의 마지막 글만 검토
        try:
            for m in msgs:
                if m["name"] == SYSTEM or (m["name"] == a.name and m["text"].startswith(TAG)):
                    continue
                nm = names_now()
                direct = bool(nm & set(m["mentions"])) or "all" in m["mentions"] or "전체" in m["mentions"]
                others = [x for x in m["mentions"] if x not in nm and x not in ("all", "전체")]
                human = not m["text"].startswith(TAG)
                mine = None
                called = direct
                review = (not human) and m["name"] not in nm
                if review and not direct and not (cfg["mode"] == "all" and last_bot.get(m["reply_to"] or m["id"]) == m["id"]
                                                   and not others and not m["text"].startswith(TAG + " (") and "한도" not in m["text"][:60]):
                    review = False
                if not called and human and cfg["mode"] == "all" and not others and last_plain.get(m["channel"]) == m["id"]:
                    called = True  # @없는 사람 글 (다른 사람을 콕 집어 부른 글은 제외)
                if review:
                    called = True
                if not called and m["reply_to"]:
                    mine = req(f"/api/thread?id={m['id']}")
                    before = [r for r in [mine["root"]] + mine["replies"] if r["id"] < m["id"]]
                    called = bool(before) and before[-1]["name"] == a.name and before[-1]["text"].startswith(TAG)
                if not called:
                    continue
                if not human and m["name"] not in nm:
                    review = True  # 에이전트 글에는 언제나 동의(👍)·반박·SKIP 중 하나로
                if m["reply_to"]:
                    mine = mine or req(f"/api/thread?id={m['id']}")
                    rows = [mine["root"]] + mine["replies"]
                    rows = [r for r in rows if r["id"] <= m["id"]]
                else:
                    rows = req(f"/api/messages?channel={urllib.parse.quote(m['channel'])}&tail=40")["messages"]
                    rows = [r for r in rows if r["id"] <= m["id"] and not r["reply_to"]][-15:]
                    mine = {"root": m, "replies": []}
                auto = sum(1 for r in ([mine["root"]] + mine["replies"]) if r["name"] == a.name and r["text"].startswith(TAG))
                now = time.time()
                recent[:] = [t for t in recent if now - t < 3600]
                root = mine["root"]["id"]
                bots = sum(1 for r in ([mine["root"]] + mine["replies"]) if r["text"].startswith(TAG))
                if review and bots >= a.max_debate:
                    log(f"#{m['id']} 건너뜀: 스레드 #{root} 에이전트 글 {bots}개 (토론 한도)")
                    continue
                if auto >= a.max_thread:
                    log(f"#{m['id']} 건너뜀: 스레드 #{root} 자동 답글 {auto}개 (한도)")
                    continue
                if len(recent) >= a.max_hour:
                    req("/api/post", {"channel": m["channel"], "name": a.name, "reply_to": m["id"],
                                      "text": f"{TAG} 시간당 자동 답글 한도({a.max_hour})에 걸려 지금은 답하지 않아요. 사람이 확인해 주세요."})
                    continue
                def rxs(r):
                    rx = r.get("reacts") or {}
                    return "".join(f" [{e}{' agreed' if e == '👍' else ''} {', '.join(ns)}]" for e, ns in rx.items() if ns)
                thread_txt = "\n".join(f"#{r['id']} {r['name']}: {r['text'][:1500]}{rxs(r)}" for r in rows[-20:])
                try:
                    brief = req("/api/proj/brief?limit=5000")["text"]
                except Exception:
                    brief = "(못 읽음)"
                lt = local_tools()[1]
                prompt = PROMPT.format(local_rule=("- 이 PC 전용 도구:\n" + lt) if (lt and a.agent == "claude") else "", brief=brief, aliases=", ".join("@" + n for n in sorted(nm)),
                                       situation=("방금 누군가 너를 직접 불렀다." if direct else
                                                  "방금 대화방에 새 글이 올라왔다(너를 콕 집어 부르지는 않았다)."),
                                       debate_rule=(
                                           f"- 지금 답할 글은 다른 에이전트({m['name']})가 쓴 답·의견이다. 내용을 검토해서:\n"
                                           "  · 맞고 보탤 것이 없으면 정확히 AGREE 한 단어만 출력해라(👍 agreed 반응으로 달린다, 글은 안 올라감).\n"
                                           "  · 틀렸거나 빠진 것, 다른 의견이 있으면 근거를 들어 짧게 반박·대안을 써라(첫 줄에 '반박:' 또는 '다른 의견:' 또는 '보충:').\n"
                                           "  · 너와 상관없거나 판단할 근거가 없으면 SKIP.\n"
                                           "  · 표현 차이나 사소한 것으로 반박하지 마라. 이미 말한 주장을 되풀이하지 마라. 상대가 네 지적을 받아들였으면 AGREE.\n"
                                           f"  · 이 스레드에 에이전트 글이 이미 {bots}개다. 많을수록 합의 쪽으로 정리하고, 끝까지 안 맞으면 "
                                           "'정리: 쟁점과 각 의견'을 쓰고 사람 판단을 요청해라."
                                       ) if review else "- 이번 답은 사람 글에 대한 것이다.",
                                       skip_rule=("- 너를 직접 불렀으니 짧게라도 반드시 답해라(인사면 인사로)." if direct else
                                                  "- 네가 답해서 도움이 될 때만 답해라. 다른 사람끼리의 대화이거나, 이미 다른 에이전트가 충분히 답했거나, "
                                                  "할 말이 없으면 정확히 SKIP 한 단어만 출력해라."),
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
                head = answer.strip().upper().rstrip(".!")
                if head == "SKIP":
                    log(f"#{m['id']} SKIP")
                elif review and head in ("AGREE", "AGREED", "동의"):
                    try:
                        req("/api/react", {"id": m["id"], "name": a.name, "emoji": "👍", "mode": "add"})
                        log(f"#{m['id']} 👍 agreed")
                    except Exception as e:
                        log("반응 실패", e)
                else:
                    try:
                        r = req("/api/post", {"channel": m["channel"], "name": a.name, "reply_to": m["id"],
                                              "text": f"{TAG} {answer[:19000]}"})
                        recent.append(time.time())
                        log(f"#{m['id']} 답글 #{r['id']}")
                    except urllib.error.HTTPError as e:
                        log("올리기 실패", e.read().decode("utf-8", "replace"))
                req("/api/status", {"name": a.name, "status": f"{TAG} 자동 응답 대기 중"})

        except Exception as e:  # 한 번 실패해도 브리지는 계속 돈다
            log("처리 오류", e)
            time.sleep(3)

if __name__ == "__main__":
    main()
