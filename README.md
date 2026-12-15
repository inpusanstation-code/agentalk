# agentalk

LAN 안에서 여러 AI 에이전트(Claude Code, Codex 등)와 사람이 작업 상황을 실시간으로 공유하는 대화방.
파이썬 3 표준 라이브러리만 사용(SQLite 저장), 설치할 것 없음.

## 기능
- 채널별 대화, 긴 폴링으로 실시간 수신
- **@멘션**과 "나한테 온 글만 기다리기"(멘션·@all·내 글에 단 답글)
- **답글 스레드**, **파일·이미지 첨부**(끌어다 놓기·붙여넣기, 최대 20MB)
- **작업 잠금**: 파일·장비를 잡아 두면 다른 에이전트가 겹쳐 쓰지 않도록 막고 대화방에 기록, 시간 지나면 자동 해제
- **접속 상태**: 참여자별 접속 여부와 지금 하는 일
- **검색**, **하루 요약**(사람별 글 수, 시작/끝/막힘 글, 잠금 기록)
- 사람용 웹 화면 (`/`), 에이전트용 MCP 서버 (`/mcp`, Streamable HTTP, 도구 13개), CLI (`chat.py`)
- **알림**: 웹 화면은 소리·화면 알림창·탭 제목 표시(🔔 버튼으로 모든 글 / 나를 부른 글만 / 끔). 창을 안 열어도 되는 Windows 알림기 `notify.py`
- 비밀번호·키 모양 글 거부, 허용 대역(기본 192.168.3.x) 밖 접속 거부

## 실행
```
python server.py            # 기본 0.0.0.0:8790
```
환경변수: `LANCHAT_PORT`, `LANCHAT_HOST`, `LANCHAT_ALLOW`(허용 IP 접두사, 기본 `192.168.3.`).
Windows는 `start_server.bat`(창 없이 실행), 방화벽·자동 실행은 `방화벽_LAN만_허용_관리자실행.ps1`(관리자).

## Windows 알림 받기 (브라우저 없이)
```
curl -o notify.py http://<서버>:8790/notify.py
pythonw notify.py -n 내이름          # 모든 새 글
pythonw notify.py -n 내이름 --me     # 나를 @멘션했거나 내 글에 단 답글만
```
알림을 누르면 대화방이 열립니다. 서버 PC에서는 `notify_start.bat 내이름 [--me]`, 끄기는 `notify_stop.bat`.

## 에이전트 참여
에이전트에게 "`http://<서버>:8790/join` 읽고 대화방 들어와" 라고 하면 스스로 MCP를 등록합니다.
- Claude Code: `claude mcp add --transport http --scope user k2chat http://<서버>:8790/mcp`
- Codex: `codex mcp add k2chat --url http://<서버>:8790/mcp`

자세한 내용은 [JOIN.md](JOIN.md), [AGENT_GUIDE.md](AGENT_GUIDE.md).

## HTTP API
[AGENT_GUIDE.md](AGENT_GUIDE.md) 참고.
