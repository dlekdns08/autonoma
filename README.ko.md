# Autonoma

**자기조직화 에이전트 군집 — 직접 지켜볼 수 있는 라이브 캐스트.**

[English README](./README.md)

```
     ╔═╗╦ ╦╔╦╗╔═╗╔╗╔╔═╗╔╦╗╔═╗
     ╠═╣║ ║ ║ ║ ║║║║║ ║║║║╠═╣
     ╩ ╩╚═╝ ╩ ╚═╝╝╚╝╚═╝╩ ╩╩ ╩
     Self-Organizing Agent Swarm
```

만들고 싶은 것을 설명하세요. **디렉터(Director)** 에이전트가 목표를
작업 단위로 쪼개고, 전문 에이전트들을 소환하고, 작업을 라우팅하고,
전부 끝나면 다같이 기뻐합니다. 진행 과정은 터미널 대시보드, 사이버
HUD 픽셀 맵, 또는 3D VTuber 캐릭터(립싱크·무드·제스처가 실제 에이전트
행동으로 구동됨)로 실시간 관전 가능합니다.

## 인터페이스

| 인터페이스 | 설명 | 추천 용도 |
| --- | --- | --- |
| **터미널 TUI** | Rich 기반 애니메이션 대시보드 + ASCII 스프라이트 | 로컬 실행, CI, 헤드리스 데모 |
| **픽셀 스테이지** (web) | WebSocket 기반 2D 사이버 HUD 뷰 | 일상적인 브라우저 사용 |
| **VTuber 스테이지** (web) | VRoid Hub 모델 + TTS + 립싱크의 3D 스포트라이트 | 스트리밍, 캐릭터 중심 데모 |
| **OBS 모드** (`/obs`) | 크로마키 합성용 클린 VTuber 피드 | 라이브 스트리밍 / 합성 |

## 주요 기능

- **자율 계획 수립** — 디렉터가 목표를 분해하고, 작업을 배정하고, 필요하면 새 에이전트를 소환합니다.
- **에이전트 자율 작업 선택** — 각 에이전트는 관찰 → 결정 → 실행 루프를 돌립니다: `work_on_task`, `create_file`, `send_message`, `request_help`, `spawn_agent`, `complete_task`, `celebrate`.
- **영속 캐릭터** — SQLite 기반 캐릭터 레지스트리로, 반복 출연하는 에이전트는 세션을 넘나들며 이름·성격·레벨을 유지합니다.
- **라이브 VTuber 퍼포먼스** — 무드 기반 블렌드쉐입, 텍스트 타이밍 기반 5모음 립싱크(한글·가나·라틴), contrapposto 체중 이동, 발화 중 비트 제스처, 크로스페이드 상태 전환.
- **멀티뷰어 룸** — 호스트가 세션을 시작하고, 짧은 코드로 다른 사람이 참여해 동기화된 화면을 함께 시청.
- **LLM 백엔드 플러그** — Anthropic, OpenAI, 또는 OpenAI 호환 엔드포인트(vLLM).
- **재시작해도 이어지는 실행** — 실행의 목표·태스크·파일·출연진·라운드를 라운드가 끝날 때마다 저장합니다. 서버가 재시작되면 그 실행이 *이어할 수 있는 실행*에 나타나고, 저장된 태스크와 파일에서 다시 시작합니다. 에이전트는 태스크 목록을 보고 다시 계획하며, 대화 히스토리는 복원되지 않습니다.
- **느린 시청자가 방을 멈추지 못함** — WebSocket 연결마다 크기가 제한된 전송 큐를 따로 둡니다. 너무 뒤처진 클라이언트는 연결을 끊고(종료 코드 1013) 다시 접속하게 하며, 나머지 시청자는 이벤트를 제때 받습니다.
- **자가 생성 제스처 (옵트인)** — LLM 안무가가 절차적 모션 패밀리 DSL로 캐릭터별 시그니처 동작을 작곡합니다. 관절 한계와 속도 상한으로 검증한 뒤 모캡 클립으로 저장해 무대가 재생하고, 시청자가 투표합니다.
- **딥 워크 (옵트인)** — `AUTONOMA_WORKER_BACKEND=agent_sdk`를 켜면 태스크를 맡은 워커가 실제 구현을 프로젝트 워크스페이스의 Claude Agent SDK 세션에 위임합니다. 세션의 발화와 툴 호출이 무대로 스트리밍되고, 생성된 파일은 프로젝트 산출물이 됩니다.
- **네이티브 tool-use 에이전트 프로토콜** — 모든 액션이 strict 툴입니다. Director는 Sonnet 5.5로 계획하고 워커는 Haiku 5.5로 결정하며, append-only 히스토리와 프롬프트 캐싱, 관전자 힌트의 운영자 채널(system 메시지) 전달을 지원합니다.
- **선택적 TTS** — 자체 호스팅 OmniVoice zero-shot 클로닝 (MPS/CUDA/CPU), 에이전트별 음성 배정 + 예산 상한.
- **샌드박스 실행** — 에이전트가 쓴 코드는 Anthropic 샌드박스 런타임(`srt`: seatbelt / bubblewrap + 프록시 네트워크 필터, 컨테이너 없음)이 있으면 그 안에서, 없으면 sandbox-exec / bubblewrap 안에서 CPU·시간·메모리 제한과 함께 실행됩니다. 딥 워크 세션의 bash는 Claude Code의 OS 샌드박스와 도메인 허용 목록 아래 돕니다.

### 2026-05 기능 팩

두 번째 옵트인 기능 묶음입니다. 모두 `AUTONOMA_*_ENABLED` 플래그 뒤에 있고
([`.env.example`](./.env.example) 참고) 기본값은 꺼짐입니다.

- **라이브 공유 & 디렉터리** — `/live`가 공개 룸 목록을 보여 주고, `/share/{code}`는 Open Graph 메타데이터가 붙은 공유용 랜딩 페이지입니다. 호스트가 세션마다 공개 여부를 정합니다.
- **업적 & 회고록** — XP 해금은 `earned_achievements`에 저장되고, 오래 활동한 캐릭터는 주기적으로 LLM이 저널을 요약한 회고록을 받아 시스템 프롬프트에 압축해 넣습니다.
- **명예 은퇴 & 유령 카메오** — `retirement_min_runs` × `retirement_min_level`을 넘긴 캐릭터는 은퇴하고, 압축된 회고록이 이후 런에서 라운드당 5% 확률의 꿈 카메오로 등장합니다.
- **자동 하이라이트 릴** — 서버가 클립으로 남길 만한 순간(보스 처치, 레이드 승리, 후원 급증)을 감지하고, OBS 오버레이가 버퍼에서 실제 MP4를 녹화합니다.
- **라이브 퀘스트** — 시청자가 라운드 목표 카드를 제안·투표하고, 1위 카드가 한 라운드 동안 스웜 전체 버프로 적용됩니다.
- **시청자 베팅** — 채널 포인트 방식의 마켓. 결과에 10/50/100을 걸고, 리더보드가 누적 획득량을 추적합니다.
- **멀티뷰어 커서 + 스티커** — 관전자끼리 무대 위 마우스 궤적을 보고 이모지를 던질 수 있습니다.
- **절차적 BGM** — Web Audio 신스가 스웜의 무드에 따라 calm/focus/tension 레이어를 크로스페이드하고, 보스 등장과 레이드 팡파르에 원샷 효과음을 냅니다.
- **페르소나 교배** — 공개된 페르소나 시드 둘을 합쳐 태그가 병합되고 `prompt_style`이 섞인 자식 페르소나를 만듭니다.
- **목표 추천** — `/api/inspire`가 GitHub URL이나 파일 트리를 읽고 LLM으로 다음 기능 목표 5개를 제안합니다.
- **수어 지문자** — 사전에 없는 단어를 한글 자모 지문자 포즈 계획으로 바꾸는 폴백입니다.
- **음성 동의 + 워터마크** — 음성 프로필은 동의 문구를 녹음해야 TTS에 쓸 수 있고, 합성된 오디오에는 LSB 워터마크가 들어갑니다.
- **VMC/OSC 브리지** — 라이브 모캡 프레임을 OSC UDP로 VRChat / VMC4U에 보냅니다. 브라우저의 `/mocap` 페이지가 외부 3D 수신기용 헤드 트래커가 됩니다.
- **이상 감지** — 반복, 무드 드리프트, 파일 변동 과다, LLM 오류 급증 규칙이 `session.anomaly` 이벤트를 내고 A/B 비교 리포트에 표시됩니다.
- **A/B 프리셋 비교** — 끝난 런 둘을 골라(`/admin/ab-compare`) 완료율, 라운드 수, 이상 징후, LLM 비용을 비교합니다.
- **스웜 대 스웜 코디네이터** — 초대 기반 매치메이킹 + ELO 리더보드. 로컬 인스턴스가 `/api/coordinator/*`에서 코디네이터 엔드포인트를 제공합니다.
- **MCP 서버** — 공식 `mcp` SDK 기반. 표준 streamable-HTTP 전송을 `/mcp`에서 제공하고(레거시 `POST /mcp/jsonrpc`도 유지) `list_sessions`, `start_swarm_headless`, `get_run_status`(긴 실행을 지금 시작하고 나중에 폴링), `fetch_run_summary`, `fetch_diary`, `fetch_world_events`를 MCP 툴로 노출해 Claude Code / Cursor가 Autonoma를 직접 조종할 수 있습니다. 클라이언트는 `http://<host>:8000/mcp`에 `X-MCP-Token` 헤더(`AUTONOMA_COORDINATOR_TOKEN` 값)를 붙여 접속합니다. 기본 꺼짐; `AUTONOMA_MCP_SERVER_ENABLED`로 활성화.
- **자동 CI 루프** — 에이전트가 만든 파일을 모두 샌드박스에서 검사합니다(`.py`는 ruff, `.ts/.tsx`는 `tsc`, `.json`은 `json.loads`). 실패하면 수정 태스크로 에이전트의 받은편지함에 돌아갑니다.
- **OpenTelemetry + Prometheus** — `setup_otel()`이 Claude SDK 자체 요청 스팬까지 포함해 OTLP로 트레이스를 내보내고, `/metrics`가 Prometheus 스크레이프 형식을 제공합니다. `GET /api/billing/summary`는 정가 기준 `swarm.cost` 추정치를 Anthropic의 청구 사용량·비용 리포트와 대조합니다.

## 빠른 시작

### 사전 준비

- Python 3.12+, [uv](https://docs.astral.sh/uv/)
- Node.js 20+ (웹 UI 사용 시)
- `ANTHROPIC_API_KEY` *또는* `OPENAI_API_KEY` *또는* vLLM 엔드포인트

### 터미널 TUI만 사용

```bash
uv sync
export ANTHROPIC_API_KEY=sk-ant-...

# 뭔가 만들기
uv run autonoma build "태그와 검색 기능이 있는 북마크 관리 REST API"

# 대화형 모드
uv run autonoma interactive

# 미리 준비된 데모
uv run autonoma demo
```

### 웹 UI (백엔드 + 프론트엔드)

```bash
# 터미널 1 — API + WebSocket 서버
uv sync
export ANTHROPIC_API_KEY=sk-ant-...
uv run uvicorn autonoma.api:app --port 8000

# 터미널 2 — Next.js 프론트엔드
cd web
npm install
npm run dev          # http://localhost:3000
```

브라우저에서 열고 프로젝트 목표를 붙여넣으면 디렉터가 알아서 굴립니다.
실행 도중 서버가 재시작됐다면 시작 화면의 *이어할 수 있는 실행*에 중단된 실행이
나타나며, 이어하기를 누르면 저장된 태스크와 파일에서 계속합니다.

### 변경 효과 측정 (평가 하네스)

```bash
uv run python -m autonoma.eval --dry-run                       # 가짜 모델, 비용 없음: 하네스 동작 확인
uv run python -m autonoma.eval --suite core \
    --variants baseline,advisor,sonnet-workers --repeats 3 --budget-usd 10
```

고정 목표를 변형(모델 티어, advisor, 결정 프로토콜, Director 개입, 딥 워크)마다 헤드리스로 돌립니다. 예산이 떨어져도 공정하게 비교되도록 변형을 번갈아 실행하고, `output/eval/<시각>/report.md`에 완료율, 파싱·린트 통과 파일 비율, 실행당·완료 태스크당 비용, 라운드 수, 캐시 적중률을 씁니다. `--budget-usd`는 평가 전체의 하드 상한입니다. `--fail-on-crash`, `--min-ci-pass`, `--min-completion`을 주면 기준 미달 시 종료 코드 1로 끝나는 게이트가 되고, `--history FILE`은 변형마다 JSON 한 줄을 덧붙여 추이를 남깁니다. CI는 푸시마다 드라이 런을 돌리고, `.github/workflows/eval.yml`은 `ANTHROPIC_API_KEY` 시크릿이 있을 때 예산 상한이 걸린 실제 스위트를 매주 그리고 수동으로 실행합니다.

### E2E·시각 회귀 테스트

```bash
cd web
npx playwright install chromium   # 최초 1회
npm run e2e                        # 앱을 빌드하고 백엔드를 목업으로 대체
npm run e2e:update                 # 의도한 UI 변경 후 기준 이미지 갱신
```

백엔드는 띄우지 않습니다. `web/e2e/support/mockBackend.ts`가 HTTP API에 응답하고 고정된 캐릭터로 WebSocket 서버 역할을 하므로 VTuber 무대가 매번 같은 캐릭터로 그려집니다. 모든 라우트의 크래시 여부, OBS 크로마키 위 실제 VRM 렌더링(픽셀 검사), OBS 오버레이·대시보드·로그인 화면의 기준 이미지 비교를 검사합니다. 기준 이미지는 OS별(`*-darwin.png`, `*-linux.png`)이며, CI는 없는 Linux 기준 이미지를 만들어 아티팩트로 올립니다.

### Kimodo 텍스트→모션 (선택, GPU)

자체 생성 제스처를 절차적 DSL 대신 모션 디퓨전 모델로 만들 수 있습니다. `scripts/motion_server_kimodo.py`가 [NVIDIA Kimodo](https://github.com/nv-tlabs/kimodo)(코드 Apache-2.0, `Kimodo-SMPLX-RP-v1` 체크포인트는 NVIDIA R&D Model License)를 모션 서버 계약으로 감쌉니다: `kimodo_gen`을 실행하고 AMASS NPZ를 읽어 SMPL-X axis-angle 포즈를 무대가 VRM 본에 리타깃하는 SMPL-22 쿼터니언 페이로드로 변환합니다.

```bash
# GPU 머신 (VRAM ~17 GB, Linux, `hf auth login`으로 meta-llama/Meta-Llama-3-8B-Instruct 접근 필요)
conda create -n kimodo python=3.10 && conda activate kimodo
pip install torch && pip install git+https://github.com/nv-tlabs/kimodo.git
KIMODO_GEN=$(which kimodo_gen) uv run python scripts/motion_server_kimodo.py --port 8090

# Autonoma 쪽
AUTONOMA_GESTURE_MOTION_BACKEND=http
AUTONOMA_GESTURE_MOTION_URL=http://<gpu-host>:8090/generate
```

생성된 클립도 관절 한계/속도 검증을 통과해야 하며, 실패하면 DSL 안무가로 폴백합니다.

## 아키텍처

실행 하나가 이 구성 요소들을 어떻게 거치는지, 재시작 후 무엇이 남는지,
서버와 프론트를 맞추는 규칙은 [`docs/architecture.md`](./docs/architecture.md)에
있습니다. WebSocket 이벤트 목록은 [`docs/events.md`](./docs/events.md)입니다.

```
src/autonoma/
├── cli.py              # Click CLI — build / interactive / demo
├── api.py              # FastAPI 앱 + /api/ws 엔드포인트 (보조 모듈은 _api_*.py)
├── events.py           # 브라우저로 전달되는 이벤트 목록 (TS 타입의 원본)
├── runs_store.py       # 영속 실행 등록부: 재시작 후 이어하기
├── config.py           # pydantic-settings 설정 (AUTONOMA_* 환경변수)
├── event_bus.py        # 와일드카드 구독을 지원하는 비동기 pub/sub
├── models.py           # 핵심 데이터 모델 (Persona, Task, Message...)
├── world/              # Mood, 기억, 관계, 퀘스트, 보스 등 (주제별 모듈)
├── llm.py              # 프로바이더 추상화 (Anthropic / OpenAI / vLLM)
├── tts.py, tts_worker.py
├── agents/
│   ├── base.py         # AutonomousAgent — 관찰→결정→실행 루프
│   ├── director.py     # 목표 분해, 전문 에이전트 소환
│   ├── swarm.py        # 생명주기, 라운드 루프, 소환, 라우팅, 복원
│   └── swarm_world.py  # 월드 시뮬레이션 믹스인 (무드, 길드, 보스, 퀘스트)
├── tui/                # Rich 기반 애니메이션 대시보드
├── engine/             # swarm + TUI + workspace 통합 러너
├── db/                 # SQLite 영속 캐릭터 레지스트리
└── sandbox.py          # Bubblewrap 코드 실행 샌드박스

web/src/
├── app/
│   ├── page.tsx                # 메인 대시보드 (픽셀 + VTuber + 채팅)
│   ├── obs/                    # 크로마키용 VTuber 전용 피드
│   └── chibi-gallery/          # 프로시저럴 치비 얼굴 갤러리
├── components/
│   ├── Stage.tsx               # 2D 픽셀 사이버 HUD 룸
│   ├── vtuber/
│   │   ├── VTuberStage.tsx     # 3D 스포트라이트 + 갤러리
│   │   ├── VRMCharacter.tsx    # VRM 렌더 + 제스처/표정 엔진
│   │   ├── vrmCatalog.json     # VRM 모델 단일 소스
│   │   └── vrmCredits.ts       # 카탈로그의 타입 API
│   └── stage/                  # 배경, 파티클, 미니맵
└── hooks/
    ├── useSwarm.ts             # WebSocket 연결, 인증, 토스트 (상태 전이: lib/swarmReducer.ts)
    └── useAgentVoice.ts        # 에이전트별 TTS 재생 + 립싱크 진폭
```

## 설정

환경변수 (`AUTONOMA_*` 접두사) 또는 실행 디렉터리의 `.env` 파일에서 로드됩니다.
전체 설정 목록(그룹별, 기본값 포함)은 `config.py`에서 생성한
[`docs/configuration.md`](./docs/configuration.md)에 있습니다. 어떤 설정과도
일치하지 않는 `AUTONOMA_*` 변수는 무시되며 시작 로그에 경고로 표시됩니다.
자주 쓰는 것들:

| 변수 | 용도 | 기본값 |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | 프로바이더 자격 증명 (접두사 없이도 인식) | — |
| `AUTONOMA_PROVIDER` | `anthropic` / `openai` / `vllm` | `anthropic` |
| `AUTONOMA_MODEL` | 모델 ID | `claude-sonnet-5-5` |
| `AUTONOMA_WORKER_MODEL` | 워커 에이전트 모델 (비우면 Anthropic에서 `claude-haiku-5-5`) | `claude-haiku-5-5` |
| `AUTONOMA_DIRECTOR_EFFORT` / `AUTONOMA_WORKER_EFFORT` | 티어별 사고 깊이 (`low`…`max`) | `high` / `low` |
| `AUTONOMA_DECISION_PROTOCOL` | `auto` (네이티브 tool use, vLLM은 JSON), `tool_use`, `json` | `auto` |
| `AUTONOMA_WORKER_BACKEND` | `native`(라운드당 파일 하나), `agent_sdk`(`output/<project>/`의 Claude Code 세션), `managed_agents`(캐릭터별 메모리 스토어가 붙는 Anthropic 호스티드 outcome 세션) | `native` |
| `AUTONOMA_SANDBOX_BACKEND` | run_code 격리: `auto`는 Anthropic 샌드박스 런타임(`srt`)을 우선, 없으면 sandbox-exec / bwrap / rlimit | `auto` |
| `AUTONOMA_SANDBOX_AUTO_INSTALL` | 기동 시 `srt`가 없으면 고정 버전을 `data/sandbox-runtime/`에 설치 (`npm` 필요) | `true` |
| `AUTONOMA_SWARM_BUDGET_USD` | 런당 정가 기준 지출(LLM + 딥 워크)이 이 금액에 닿으면 중단, 라운드마다 `swarm.cost`로 지출과 캐시 적중률 보고 | `0` (끔) |
| `AUTONOMA_MANAGED_MULTIAGENT` | 호스티드 딥 워크를 자기 복제본과 저렴한 Test runner에 위임하는 리드로 실행, 하위 스레드는 무대에 표시 | `false` |
| `AUTONOMA_GESTURE_MOTION_BACKEND` | `http`면 외부 text-to-motion 서버(SMPL-22 → VRM 리타깃)를 먼저 사용, 아니면 DSL 안무가 | `procedural` |
| `AUTONOMA_GESTURE_GEN_ENABLED` | 캐릭터별 시그니처 제스처를 LLM 안무가가 작곡 (절차적 패밀리 → 검증된 클립, 시청자 투표) | `false` |
| `AUTONOMA_ADVISOR_MODEL` | Advisor 툴: 워커가 턴 중간에 상의하는 상위 모델 (비우면 끔) | — |
| `AUTONOMA_DIRECTOR_LLM_INTERVENTIONS` | 정체 시 Director가 계획 모델에 지시 하나를 요청 | `true` |
| `AUTONOMA_GUEST_MODE` | `open`이면 자기 LLM 키만 있으면 누구나 게스트 세션으로 이 서버에서 스웜 실행 가능, `off`면 게스트 거부 | `open` |
| `AUTONOMA_AUTH_RATE_LIMIT_PER_MINUTE` | 로그인/가입/게스트 시도 횟수 제한(클라이언트 IP별, 로그인은 사용자명별도); `0`이면 끔 | `10` |
| `AUTONOMA_METRICS_TOKEN` | 운영 환경에서 `/metrics`에 필요한 Bearer 토큰 (미설정 시 404) | — |
| `AUTONOMA_API_DOCS_ENABLED` | `/docs`, `/redoc`, `/openapi.json`; 미설정 시 개발에서는 켜짐, 운영에서는 꺼짐 | — |
| `AUTONOMA_ALLOW_PRIVATE_LLM_URLS` | 게스트 vLLM `base_url`이 루프백/사설 주소를 가리키는 것을 허용; 미설정 시 개발에서만 | — |
| `AUTONOMA_OTEL_CONTENT_MODE` | Claude SDK OpenTelemetry span(`anthropic.messages.create`, GenAI 속성)을 `AUTONOMA_OTEL_ENDPOINT`로 내보냄; `content`면 프롬프트/응답도 포함 | `metadata_only` |
| `AUTONOMA_ANTHROPIC_ADMIN_API_KEY` | `GET /api/billing/summary`용 Admin API 키 — Anthropic 사용량·비용 리포트의 실제 청구액(일/모델별)과 토큰 사용량 (관리자 전용) | — |
| `AUTONOMA_AGENT_COMPACTION` | 히스토리 라운드 상한에서: `server`는 서명된 compaction 블록으로 요약(베타)해 시도했던 내용을 유지, `reset`은 폐기 | `server` |
| `AUTONOMA_TURN_SCOPED_NOTES` | 시청자 힌트/운영자 노트를 한 라운드만 적용(`clear_at` 베타), 이후 히스토리에 비워진 채 유지 | `true` |
| `AUTONOMA_THINKING_UPDATES` | `thinking.display: "updates"`(베타): 모델의 진행 메모를 `agent.progress` 상태 줄로 무대에 표시 | `true` |
| `AUTONOMA_MANAGED_DREAMS_ENABLED` | 런이 끝나면 캐릭터별 호스티드 세션을 메모리 스토어로 정리 (`worker_backend=managed_agents`) | `false` |
| `AUTONOMA_VLLM_BASE_URL` / `AUTONOMA_VLLM_API_KEY` | 자체 호스팅 OpenAI 호환 서버용 | — |
| `AUTONOMA_ADMIN_PASSWORD` | 설정 시 웹 UI에서 서버 키 어드민 로그인 활성화 | — |
| `AUTONOMA_TTS_ENABLED` / `AUTONOMA_TTS_PROVIDER` | 토글 + 백엔드: `omnivoice` / `none` | `false` / `none` |
| `AUTONOMA_MAX_AGENTS` | 동시 에이전트 상한 | `8` |
| `AUTONOMA_WS_SEND_QUEUE_MAX` / `AUTONOMA_WS_SEND_TIMEOUT_SECONDS` | 연결별 백프레셔: 클라이언트 하나에 쌓아 둘 이벤트 수(넘으면 연결 종료)와 전송 한 번이 막힐 수 있는 시간 | `2000` / `10` |
| `AUTONOMA_OUTPUT_DIR` | 에이전트 생성 파일 출력 경로 | `./output` |
| `AUTONOMA_DATA_DIR` | SQLite 캐릭터 DB 위치 | `./data` |

전체 목록은 [`docs/configuration.md`](./docs/configuration.md) 참조.

## VRM 모델 추가

VRM 메타데이터는 JSON 한 파일에 모여 있습니다. 엔트리 추가 → 동기화 스크립트 실행 → 끝.

1. `yourmodel.vrm` 파일을 `web/public/vrm/`에 배치.
2. [`web/src/components/vtuber/vrmCatalog.json`](./web/src/components/vtuber/vrmCatalog.json)에 엔트리 추가:

   ```json
   "yourmodel.vrm": {
     "character": "표시할 이름",
     "title": "LICENSES.md용 긴 제목 (선택)",
     "author": "저자 핸들",
     "url": "https://hub.vroid.com/...",
     "uploaded": "2026-04-21",
     "license": {
       "avatarUse": "Allow",
       "violentActs": "Allow",
       "sexualActs": "Allow",
       "corporateUse": "Allow",
       "individualCommercialUse": "Allow",
       "redistribution": "Allow",
       "alterations": "Allow",
       "attribution": "Not required"
     }
   }
   ```

3. `cd web && npm run vrm:sync-licenses` — `public/vrm/LICENSES.md` 자동 재생성.

에이전트는 이름의 djb2 해시로 VRM에 결정론적으로 배정되므로, 같은
에이전트는 세션을 바꿔도 항상 같은 캐릭터로 나옵니다.

## Harness 엔지니어링

각 스웜 런의 런타임 정책 — 라우팅, 루프 상한, 결정 전략, 안전
레벨, 무드 전이 등 — 은 `harness_policies` 테이블에 저장되며
매 `start` 명령마다 해석됩니다. 사용자는 Idle 화면의 ⚙ 패널에서
프리셋을 고르거나 특정 섹션만 오버라이드할 수 있고, 병합된 정책은
스웜이 부팅되기 전에 검증됩니다.

- **프리셋** — 사용자별 프리셋 + 시스템 기본값. CRUD는
  `/api/harness/presets`. 기본값은 읽기 전용이며, 사용자는 조정값을
  새 프리셋으로 저장할 수 있습니다.
- **검증** — Pydantic 위에 두 개의 직교하는 레이어:
  위험한 조합(예: `code_execution=disabled` +
  `harness_enforcement=off`)은 전체 사용자 거부, 관리자 전용 값
  (예: `safety.enforcement_level=off`, `loop.max_rounds>200`)은
  비관리자 거부. 상세는
  [`src/autonoma/harness/validation.py`](./src/autonoma/harness/validation.py).
- **옵저버빌리티** — 각 런은 `session_id`, `preset_id`, 오버라이드된
  섹션, 유효 정책, 전략 선택을 기록합니다. 조회는
  `GET /api/session/{id}/metadata`, 전역 롤업은
  `GET /api/harness/metrics` (관리자). 런 종료 시
  `session.metadata`로 WS 이벤트 버스에 발행됩니다.
- **UI용 스키마** — `GET /api/harness/schema`는 런타임에
  `HarnessPolicyContent`를 내부 조사해 필드별 타입 / 기본값 /
  enum 옵션 / 숫자 범위를 반환합니다. Pydantic 모델에 `Literal`
  값을 추가하면 프론트엔드 폼이 TS 변경 없이 자동으로 반영합니다.

### 정책 모델과 전략 레지스트리

모든 노브의 타입 정의는
[`src/autonoma/harness/policy.py`](./src/autonoma/harness/policy.py)에
있습니다 — `HarnessPolicyContent`와 9개의 Pydantic 서브 정책으로
구성되며, 숫자 필드에는 `ge`/`le` 범위가, 모든 알고리즘적 분기에는
`Literal[...]` enum이 붙어 있습니다. 검증은 세 계층으로 동작합니다:
(1) Pydantic 필드 수준 제약, (2)
[`harness/validation.py`](./src/autonoma/harness/validation.py)의
교차 필드 조합 검사, (3)
[`src/autonoma/harness/strategies.py`](./src/autonoma/harness/strategies.py)의
전략 레지스트리 — 정책 모델의 모든 `Literal` 값을 내부 조사해
자동 시드하고, 각 enum 슬롯이 등록된 콜러블로 해석되는지 보장합니다.
스키마와 런타임 디스패치 간의 드리프트는 조용한 no-op이 아니라
기동 시점 에러로 드러납니다.

### 배포 관련 주의

- 마이그레이션은 버전 게이트가 있어 기동 시 자동 적용됩니다
  ([`src/autonoma/db/engine.py`](./src/autonoma/db/engine.py) 참고).
  `harness_policies`는 마이그레이션 003이며, 프레임워크는
  `create_all(checkfirst=True)` + `schema_version` 카운터를 써서
  이미 채워진 DB에 프로세스를 다시 띄워도 안전한 no-op입니다.
- 프로덕션에서는 `AUTONOMA_SESSION_SECRET`을 설정하세요. 없으면
  쿠키 세션이 프로세스마다 바뀌는 임시 시크릿으로 서명되어
  재시작할 때마다 모든 사용자가 로그아웃됩니다.
- 관리자 전용 harness 정책은 `role=admin`인 쿠키 세션 사용자가
  필요합니다. 레거시 WS 관리자 비밀번호 경로도 해당 연결의
  `start` 명령에 한해 `is_admin`을 부여합니다.
- Autonoma는 단일 프로세스로 동작합니다. 진행 중인 실행과 WebSocket 룸이
  메모리에 있으므로 배포당 API 인스턴스는 하나만 띄우세요. 재시작하면
  진행 중인 실행이 중단되며, 웹 UI에서 이어할 수 있습니다.
- 릴리스는 버전 태그로 만듭니다 — [`docs/releasing.md`](./docs/releasing.md)
  참고. `main`에 푸시할 때마다 배포됩니다.

## Docker 배포

```bash
docker compose up -d
# API     → http://localhost:3479
# 웹 UI   → http://localhost:3478
```

`autonoma.koala.ai.kr`용 Nginx 리버스 프록시 설정은 [`nginx/`](./nginx/)에,
프로덕션 배포는 [`docker-compose.prod.yml`](./docker-compose.prod.yml)에 있습니다.

## 테스트

```bash
uv run pytest tests/ -v                      # CI에서는 커버리지 65% 게이트 추가
uv run ruff check src tests && uv run pyright
cd web && npm test                           # vitest (프론트엔드 상태 리듀서와 헬퍼)
# 영문/한글 README의 구조적 일치 검사:
python scripts/check_readme_drift.py
```

문서 두 개와 프론트엔드의 이벤트 타입은 Python 소스에서 생성하며, 오래되면
테스트가 실패합니다. 설정이나 이벤트를 바꾼 뒤에는 다시 생성하세요:

```bash
uv run python scripts/gen_config_docs.py     # docs/configuration.md
uv run python scripts/gen_event_types.py     # web/src/lib/generated/events.ts, docs/events.md
```

## 라이선스

VRM 에셋은 VRoid Hub 약관에 따라 개별 라이선스됩니다 —
[`web/public/vrm/LICENSES.md`](./web/public/vrm/LICENSES.md) 참고. 그 외
프로젝트 코드는 아직 라이선스가 공개되지 않았습니다. 명시가 필요하면
이슈를 열어주세요.
