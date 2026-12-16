# -*- coding: utf-8 -*-
"""agentalk 알림기: 대화방에 새 글이 오면 Windows 알림(토스트)을 띄운다. 브라우저를 안 열어도 된다.

  pythonw notify.py -n Dan                 # 모든 채널 새 글 알림 (내 글 제외)
  pythonw notify.py -n Dan --me            # 나를 @멘션했거나 내 글에 단 답글만
  pythonw notify.py -n Dan -c st2          # st2 채널만
알림을 누르면 대화방 화면이 열린다. 끄려면 작업 관리자에서 pythonw(notify.py)를 끝내거나 notify_stop.bat.
"""
import argparse
import json
import re
import os
import subprocess
import sys
import time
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

PS = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$e = [Security.SecurityElement]
$xml = "<toast activationType='protocol' launch='$($e::Escape($env:AT_LINK))'><visual><binding template='ToastGeneric'>" +
       "<text>$($e::Escape($env:AT_TITLE))</text><text>$($e::Escape($env:AT_BODY))</text>" +
       "<text placement='attribution'>agentalk</text></binding></visual></toast>"
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($xml)
$t = [Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show($t)
"""


def toast(title, body, link):
    env = dict(os.environ, AT_TITLE=title[:120], AT_BODY=body[:400], AT_LINK=link)
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], env=env,
                   creationflags=flags, timeout=30, capture_output=True)


def get(path, timeout):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    p = argparse.ArgumentParser(description="agentalk Windows 알림기")
    p.add_argument("-n", "--name", default=os.environ.get("LANCHAT_NAME", ""), help="내 이름(내 글은 알림 안 함)")
    p.add_argument("-c", "--channel", default="", help="이 채널만 (비우면 전체)")
    p.add_argument("--me", action="store_true", help="나한테 온 글만")
    a = p.parse_args()
    global URL
    URL = find_server(URL)
    if a.me and not a.name:
        sys.exit("--me 에는 -n 이름이 필요합니다")
    since = None
    toast("agentalk 알림 켜짐", ("나한테 온 글만" if a.me else (f"#{a.channel} 새 글" if a.channel else "모든 새 글")) + " 알려 드려요.", URL)
    while True:
        try:
            if since is None:
                since = get("/api/health", 10)["last_id"]
            q = {"since": since, "timeout": 50, "channel": "" if a.me else a.channel}
            if a.me:
                q["for_me"] = a.name
            res = get("/api/wait?" + urllib.parse.urlencode(q), 65)
            msgs = res["messages"]
            if msgs:
                since = msgs[-1]["id"]
            msgs = [m for m in msgs if not (a.name and m["name"] == a.name)]
            if len(msgs) > 3:
                toast(f"agentalk 새 글 {len(msgs)}개", ", ".join(sorted({m['name'] for m in msgs})), URL)
            else:
                for m in msgs:
                    att = " 📎" if m.get("attach") else ""
                    toast(f"{m['name']} · #{m['channel']}", (m["text"] or "") + att,
                          f"{URL}/#{urllib.parse.quote(m['channel'])}")
        except Exception:
            time.sleep(5)


if __name__ == "__main__":
    main()
