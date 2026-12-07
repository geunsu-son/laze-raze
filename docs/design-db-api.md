# Laze/Raze DB·봇 API 설계 요약

> 상태: DB/API 구현 및 Notion 2026 활성 데이터 SQLite 적재·검증 완료 · 8789 운영 서버는 data/planner.sqlite3 사용 중 · Bot API v1 확장 작업 · 2026-12-04

## 권고안

- **저장소:** `data/planner.sqlite3` 단일 파일 SQLite + SQLAlchemy 2.x + Alembic. FastAPI/Pydantic 요청 검증은 유지하고 SQLModel은 추가하지 않는다. 한 PC·한 사용자·낮은 쓰기량에 별도 DB 서버 운영이 필요 없다. WAL과 짧은 트랜잭션으로 UI 읽기와 봇 쓰기를 처리하되 동시 쓰기는 한 번에 하나이므로 `busy_timeout`을 둔다. DB를 네트워크 공유 폴더에 두지 않는다.
- **테이블:** `todos`, `tags`, `todo_tags`, `routines`, `routine_logs`, `diaries`, `weekly_notes`, `meals`, `workouts`, `inbody_records`, `health_weeks`, `prefs`, `app_metadata`, `bot_tokens`, `idempotency_keys`, `audit_log`. `app_metadata`는 검증된 JSON 이관 표시와 source hash를 보존해 비어 있는 DB로 기존 JSON 데이터를 가리는 실수를 막는다. 날짜·시간은 KST 달력값으로 저장하고, 시각은 UTC epoch milliseconds로 저장한 뒤 API에서 `+09:00`으로 직렬화한다.
- **동시 수정:** 각 행에 `version`, `updated_at`을 둔다. 응답 `ETag`와 요청 `If-Match`로 변경 전 버전을 맞추고, 오래된 버전이면 `412 Precondition Failed`로 갱신을 거부한다. `PATCH`는 보낸 필드만 변경한다.
- **봇 경로:** `/api/bot/v1/*`만 봇 토큰으로 인증하고 읽기·쓰기 권한을 리소스별로 제한한다. `/api/state` 전체 상태 쓰기를 봇 API에서 제공하지 않는다. `externalId`는 봇별 중복 생성 방지, `Idempotency-Key`는 재전송 응답 재사용에 사용한다.
- **외부 연결:** 기본은 Tailscale 내부 접근. tailnet 밖의 Grok Bot이 필요할 때만 Cloudflare Tunnel + Cloudflare Access service token + `/api/bot/*` 경로 제한을 둔다. 봇 토큰 검증도 앱에서 별도로 유지하고 UI·전체 상태·파일·초기화 경로는 터널에서 차단한다.
- **이관:** 원본 `planner.json`, 미디어, 활성 Notion 페이지 스냅샷을 백업하고 staging DB 검증 후 적재한다. Notion은 `active` 뷰에서만 읽어 archived/trash 페이지를 제외한다. 이번 범위는 Notion 날짜 속성이 KST 기준 2026년인 활성 페이지다. `생각/메모`와 `할일/메모`는 todo가 아니라 다이어리로, 루틴 페이지 체크박스는 `routine_logs`로 옮긴다. 동일한 `externalId`/ID가 이미 있으면 기존 UI 레코드를 보존하고 새 항목만 추가한다.

## 봇 API 골격

| Method | 경로 | 목적 |
|---|---|---|
| `GET` | `/api/bot/v1/day?date=2026-12-03` | 오늘 요약(할 일·루틴·식사·운동) |
| `GET` | `/api/bot/v1/week?week=2026-W49` | 주간 요약 |
| `GET` | `/api/bot/v1/todos?from=…&to=…&done=false` | 기간 할 일 조회 |
| `GET` | `/api/bot/v1/todos/{id}` | ETag가 포함된 할 일 한 건 조회 |
| `GET` | `/api/bot/v1/tags` | 활성 태그 목록 |
| `POST` | `/api/bot/v1/todos` | 할 일 생성 |
| `PATCH` | `/api/bot/v1/todos/{id}` | 일부 필드 수정 |
| `POST` | `/api/bot/v1/todos/{id}/complete` | 멱등 완료 처리 |
| `GET` | `/api/bot/v1/meals?date=…` · `/api/bot/v1/meals/{id}` | 기간 조회와 ETag 포함 단건 조회 |
| `POST`, `PATCH` | `/api/bot/v1/meals[/{id}]` | 식사 추가·일부 수정 |
| `GET` | `/api/bot/v1/workouts?date=…` · `/api/bot/v1/workouts/{id}` | 기간 조회와 ETag 포함 단건 조회 |
| `POST`, `PATCH` | `/api/bot/v1/workouts[/{id}]` | 운동 추가·일부 수정 |

모든 봇 요청은 `X-Laze-Token`을 요구한다. `POST`에는 `Idempotency-Key`를 권장하고, 영구적인 중복 방지에는 `externalId`를 함께 보낸다. 같은 봇·리소스의 `externalId`가 이미 있으면 기존 레코드를 반환한다. 기존 레코드와 다른 내용을 다시 `POST`로 보내면 덮어쓰지 않고 `409 EXTERNAL_ID_CONFLICT`; 변경은 응답의 `id`와 `ETag`를 사용해 `PATCH`한다.

FastAPI는 현재 앱 설정에서 기본 OpenAPI 문서를 자동 생성하므로 서버가 켜진 뒤 `/docs`, `/redoc`, `/openapi.json`에서 실제 등록 경로와 Pydantic 요청 검증 계약을 볼 수 있다. UI는 `/api/state`를 호환 읽기 경로로 계속 사용하고, 전체 상태 교체는 막는다. 기존 UI의 행 수정도 `If-Match` 버전을 보내며, DB 트랜잭션 안에서 한 번 더 비교한다.

```http
POST /api/bot/v1/meals HTTP/1.1
X-Laze-Token: <secret>
Idempotency-Key: coach-2026-12-03-breakfast-01
Content-Type: application/json

{"date":"2026-12-03","time":"18:30","mealType":"저녁","title":"한우리 세트","kcal":950,"items":[{"name":"불고기","kcal":600,"kind":"food"},{"name":"밥","kcal":250,"kind":"food"},{"name":null,"kcal":100,"kind":"adjustment"}]}
```

```json
{
  "id":"meal_…","date":"2026-12-03","time":"18:30","mealType":"저녁",
  "title":"불고기, 밥","kcal":950,"source":"health-coach","externalId":null,
  "items":[{"id":"mealitem_…","name":"불고기","kcal":600,"kind":"food"},{"id":"mealitem_…","name":"밥","kcal":250,"kind":"food"},{"id":"mealitem_…","name":null,"kcal":100,"kind":"adjustment"}],
  "version":1,"createdAt":"2026-12-03T08:10:00+09:00","updatedAt":"2026-12-03T08:10:00+09:00"
}
```

```http
PATCH /api/bot/v1/meals/{id} HTTP/1.1
If-Match: <현재 ETag>
Content-Type: application/json

{"items":[{"name":"불고기","kcal":600,"kind":"food"},{"name":"밥","kcal":250,"kind":"food"},{"name":null,"kcal":100,"kind":"adjustment"}]}
```

`items`의 `id`는 생략 가능하다. 음식의 `name`은 비어 있지 않은 문자열, `kcal`은 0~5000 정수 또는 null이다. 보정 항목은 `kind: "adjustment"`, `name: null`, 정수 `kcal`을 사용한다. 일반 식사 API와 같이 알려진 항목 kcal의 합이 식사 kcal가 되며 음식 이름을 합쳐 title을 만든다. 합계와 음식별 수치의 차이는 자동 계산하지 않으므로 위 예처럼 adjustment로 명시한다. 생성 시 items를 생략하면 기존 봇 동작을 유지한다. PATCH에서 items를 생략하면 기존 항목을 보존하고, 배열을 보내면 전체 교체하며, `[]`는 항목을 비운다(기존 kcal와 title은 별도 수정하지 않는 한 유지). 목록·단건 조회와 삭제된 항목 조회에도 items가 포함된다.

## 명확히 정할 질문

1. Grok Bot이 Tailscale 밖에서 호출해야 하나요? 필요하다면 Cloudflare 계정과 도메인을 이용한 Access 제한이 가능한가요?
2. 첫 bot 권한은 브리핑 `read:summary`와 건강 코치 `write:meals`, `write:workouts`로 시작하고, 할 일 쓰기는 별도 승인할까요?
3. 동일 `externalId`에 다른 내용이 오면 위 제안처럼 `409` 후 명시적 `PATCH`를 요구하면 될까요?
4. 감사 로그에는 변경 필드와 민감하지 않은 요약만 남기고 메모·일기·식사 내용과 건강 수치 원문은 복제하지 않는 것으로 충분할까요?
5. 삭제 정책은 일반 기록을 휴지통으로 이동·복원하고 봇 API에는 영구 삭제를 제공하지 않습니다. 태그·루틴은 기존 별도 상태를 유지합니다.
6. 봇에서 사진 업로드도 필요한가요? 초기 버전은 사진 URL/미디어 관리 권한을 주지 않는 안을 권합니다.
7. Notion 가져오기 메타데이터(`source`, `externalId`, 기존 notion 필드)는 추적용으로 보존할까요? 설계는 `sourceMetadata`에 보존하는 안입니다.
8. 이번 이관은 Notion 날짜 속성(기간/건강 날짜)이 KST 기준 2026년인 페이지로 한정했다. Notion 생성일이 2026년인 페이지도 날짜 속성과 무관하게 추가로 포함해야 하나요?

## 구현/전환 상태

- SQLAlchemy 모델, Alembic 초기 revision, JSON 백업·이관 검증 도구, DB 기반 UI 호환 저장소, 범위 제한 봇 API, 토큰 관리 명령을 추가했다.
- `scripts/migrate_planner_json.py --notion-snapshot <파일>`은 기존 JSON과 Notion 스냅샷을 합쳐 staging DB를 검증한 뒤 생성한다. 보고서에는 원본·스냅샷 해시, 컬렉션별 행 수와 백업 경로가 남는다.
- Notion 활성 뷰에서 TODO 1,308건, 건강 392건, 다이어리 27건, 프로젝트 31건을 읽었다. 활성 URL 목록으로 archived/trash를 제외하고, 날짜 속성 KST 2026년인 TODO 303건·건강 292건을 반영했다. DB_다이어리에는 해당 기준의 페이지가 없었다.
- 기존 planner 레코드와 합쳐 `data/planner.sqlite3`에 적재했다. 최종 행 수는 todos 218, tags 31, todo_tags 89, routines 3, routine_logs 216, diaries 13, meals 228, workouts 53, inbody_records 2, health_weeks 9, prefs 1이다. Notion에서 새로 추가한 항목은 todos 188, routine_logs 126, meals 145, workouts 31, inbody 2, healthWeeks 9이며 기존 항목은 유지했다.
- TODO의 `생각/메모` 13건은 모두 JSON에 같은 Notion ID의 다이어리 항목이 이미 있어 중복 생성 없이 일기에서 보존됐다. `할일/메모`도 같은 다이어리 변환 규칙을 적용한다. 이번 스냅샷에서는 `할일/메모` 라벨은 발견되지 않았다.
- 마이그레이션 보고서 `status=verified`, `PRAGMA integrity_check=ok`, 외래 키 오류 0건이다. 원본 JSON SHA-256은 `f7bc63d7…f11676`, Notion 스냅샷 백업 SHA-256은 `5ed10206…64d1f`이며 양쪽 모두 보고서와 일치한다. 상세 보고서는 `data/backups/planner-pre-sqlite-20261203-191813-483041/migration-report.json`이다.
- 원본 planner.json은 수정하지 않았다. 8789 운영 서버는 이제 data/planner.sqlite3를 사용한다. 이 문서는 이번 봇 API 확장 범위를 추가로 기록한다.

## Bot API v1 확장

모든 /api/bot/v1 경로는 X-Laze-Token을 요구한다. 토큰이 없거나 유효하지 않으면 401, 필요한 scope가 없으면 403이다. 외부에 미디어를 올리는 경로와 write:media scope는 제공하지 않는다.

| Method | 경로 | Scope | 요청·응답 |
|---|---|---|---|
| GET | /api/bot/v1/routines | read:routines | 보관되지 않은 루틴을 id, name, 0부터 시작하는 order, createdAt, updatedAt, version, source와 함께 반환한다. 순서는 UI와 동일하게 created_at, id 기준이다. |
| GET | /api/bot/v1/routine-logs?from=YYYY-MM-DD&to=YYYY-MM-DD | read:routines | 포함 범위 내 각 날짜와 활성 루틴의 done 상태를 반환한다. 기간은 최대 93일이다. 항목의 etag와 version으로 기존 로그를 갱신한다. |
| PUT | /api/bot/v1/routines/{routine_id}/logs/{date} | write:routines | {"done": true} 또는 {"done": false}. 이미 로그가 있으면 If-Match가 필요하다. |
| GET | /api/bot/v1/inbody?from=YYYY-MM-DD&to=YYYY-MM-DD | read:inbody | 인바디 목록을 반환한다. from과 to는 선택 사항이다. |
| GET | /api/bot/v1/inbody/{id} | read:inbody | 인바디 한 건과 ETag를 반환한다. |
| POST | /api/bot/v1/inbody | write:inbody | date 필수, time/title/content/comment 선택, metrics 객체(weightKg, muscleKg, fatPct)와 externalId 선택. |
| PATCH | /api/bot/v1/inbody/{id} | write:inbody | 보낸 필드만 바꾸며 현재 ETag를 If-Match로 보낸다. |
| GET | /api/bot/v1/health-weeks?from=YYYY-Www&to=YYYY-Www | read:health | ISO 주 키 범위로 주간 summary와 comment를 반환한다. |
| GET | /api/bot/v1/health-weeks/{week} | read:health | ISO 주 한 건을 반환한다. 없으면 빈 summary/comment, version 0을 반환한다. |
| PUT | /api/bot/v1/health-weeks/{week} | write:health_weeks | {"summary": "...", "comment": "..."}로 새 주를 만들거나 교체한다. 기존 주는 If-Match가 필요하다. |
| GET | /api/bot/v1/weekly-notes/{week} | read:summary | 주간 메모 content를 반환한다. /api/bot/v1/week?week=YYYY-Www 응답에도 weeklyNote가 포함된다. |
| PUT | /api/bot/v1/weekly-notes/{week} | write:weekly_notes | {"content": "..."}로 주간 메모를 upsert한다. 기존 메모는 If-Match가 필요하다. |
| GET | /api/bot/v1/diary?from=YYYY-MM-DD&to=YYYY-MM-DD | read:diary | 날짜 범위의 다이어리 항목을 반환한다. 범위는 선택 사항이다. |
| GET | /api/bot/v1/diary/{date} | read:diary | 해당 날짜의 entries 배열을 반환한다. |
| PUT | /api/bot/v1/diary/{date} | write:diary | {"content": "Markdown"}으로 이 봇의 날짜별 항목을 만들거나 교체한다. 기존 항목에서 If-Match를 보내면 버전을 확인한다. |
| PATCH | /api/bot/v1/diary/{date} | write:diary | {"content": "Markdown"}으로 이 봇의 날짜별 항목을 일부 수정한다. 현재 If-Match가 필요하다. |
| GET | /api/bot/v1/day?date=YYYY-MM-DD | read:summary | 기존 routines.done/total 필드는 유지하고 routines.items([{id, name, done}])를 추가한다. |

요청 예시:

```http
POST /api/bot/v1/inbody HTTP/1.1
X-Laze-Token: <token>
Idempotency-Key: health-coach-inbody-2026-12-03
Content-Type: application/json

{"date":"2026-12-03","title":"checkup","metrics":{"weightKg":70.4,"fatPct":21.2},"externalId":"health-coach:inbody:2026-12-03"}

PUT /api/bot/v1/health-weeks/2026-W49 HTTP/1.1
X-Laze-Token: <token>
Idempotency-Key: health-week-2026-W49
Content-Type: application/json

{"summary":"Walked regularly","comment":"Rested well"}

PUT /api/bot/v1/weekly-notes/2026-W49 HTTP/1.1
X-Laze-Token: <token>
Idempotency-Key: weekly-note-2026-W49
Content-Type: application/json

{"content":"Plan next week"}

PUT /api/bot/v1/diary/2026-12-03 HTTP/1.1
X-Laze-Token: <token>
Idempotency-Key: diary-2026-12-03
Content-Type: application/json

{"content":"## Daily note\nMarkdown is preserved."}
```

주간 키는 ISO 8601 주차 형식 YYYY-Www를 사용한다(예: 2026-W49). weekly-notes와 health-weeks 테이블의 iso_week 키도 이 형식이다. health-weeks 범위의 from/to는 이 주 키를 사용한다.

새로운 모든 쓰기 요청은 Idempotency-Key 재전송을 지원한다. 기존 레코드 수정은 ETag와 If-Match로 낙관적 동시성을 검사한다. PATCH와 routine log, health week, weekly note의 기존 레코드 PUT은 If-Match 누락 시 428, 오래된 값이면 412다. Diary PUT은 기존 봇 항목에 If-Match를 보낸 경우 검사하고, PATCH는 If-Match를 요구한다. InBody externalId는 토큰의 source 안에서 유일하며 다른 내용으로 재사용하면 409다. 감사 로그에는 actor=토큰 이름과 바뀐 필드명만 기록한다. 봇 삭제는 휴지통 이동만 제공하며 영구 삭제 경로는 없다.

### 삭제와 복원, 일정 구분

| Method | 경로 | Scope | 동작 |
|---|---|---|---|
| DELETE | `/api/bot/v1/todos/{id}` | `write:todos` | 할 일을 휴지통으로 이동하고 갱신된 항목과 `deletedAt`을 반환 |
| POST | `/api/bot/v1/todos/{id}/restore` | `write:todos` | 할 일을 복원하고 `deletedAt`을 비운 항목을 반환 |
| DELETE / POST | `/api/bot/v1/meals/{id}` · `/api/bot/v1/meals/{id}/restore` | `write:meals` | 식단 삭제·복원 |
| DELETE / POST | `/api/bot/v1/workouts/{id}` · `/api/bot/v1/workouts/{id}/restore` | `write:workouts` | 운동 삭제·복원 |
| DELETE / POST | `/api/bot/v1/inbody/{id}` · `/api/bot/v1/inbody/{id}/restore` | `write:inbody` | 인바디 삭제·복원 |
| DELETE / POST | `/api/bot/v1/diary/{id}` · `/api/bot/v1/diary/{id}/restore` | `write:diary` | 다이어리 삭제·복원 |

삭제·복원 요청은 해당 리소스의 기존 쓰기 scope를 사용하며 새 scope는 없다. 두 동작 모두 현재 ETag의 `If-Match`와 `Idempotency-Key`를 지원한다. If-Match 누락은 428, 오래된 ETag는 412다. 이미 휴지통에 있는 항목을 다시 삭제하거나 활성 항목을 복원하면 200으로 현재 항목을 반환하고 버전·감사 로그는 변경하지 않는다. 실제 상태 변경은 `version`, `updatedAt`을 갱신하고 봇 actor의 `delete` 또는 `restore` 감사 로그를 남긴다.

목록·단건 조회는 기본적으로 휴지통 항목을 제외한다. `?includeDeleted=true`를 지정하면 `deletedAt`과 함께 포함하고, 휴지통 항목을 기본 단건 경로로 읽으면 404다. 날짜·주간 요약에서도 휴지통 항목은 제외한다. UI는 `GET /api/trash`와 `POST /api/trash/{todo|meal|workout|inbody|diary}/{id}/restore`를 사용한다. UI 삭제는 소프트 삭제이며 `actor_type=ui` 감사 로그를 남긴다.

할 일은 별도의 일정/할일 분류값을 저장하지 않는다. 날짜에 연결하고 시작 시간을 입력하면 시간표에 표시하며, 시작 시간이 없으면 날짜별 할일 목록에 표시한다. Notion의 원본 `구분`값은 일정 여부를 결정하는 데 사용하지 않는다.

다이어리는 날짜마다 여러 UI 항목을 저장할 수 있다. 봇 PUT/PATCH는 토큰별 날짜 항목 하나를 다루므로 같은 날의 UI나 다른 봇 항목을 덮어쓰지 않는다. 모든 라우트는 동일한 SQLAlchemy 테이블을 사용하므로 봇 수정은 UI 상태에도 반영된다.

기타 탭의 운용 중인 봇 키 목록은 GET /api/bot-tokens를 사용한다. 이 UI 읽기 경로는 이름, scope, 발급/사용/만료/폐기 시각과 폐기 상태만 반환하며 토큰 원문, hash, prefix, ID는 반환하지 않는다.

## 공식 근거

- [SQLite WAL과 동시성](https://www.sqlite.org/wal.html) · [SQLite 격리와 쓰기 직렬화](https://www.sqlite.org/isolation.html) · [busy timeout](https://www.sqlite.org/pragma.html#pragma_busy_timeout)
- [SQLAlchemy SQLite dialect](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html) · [SQLAlchemy version counter](https://docs.sqlalchemy.org/en/20/orm/versioning.html) · [Alembic SQLite batch migration](https://alembic.sqlalchemy.org/en/latest/batch.html)
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) · [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/get-started/) · [Cloudflare Access service token](https://developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/) · [Access self-hosted app](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

상세 ERD, 컬럼, 검증 예시, 이관·프론트엔드 단계는 [`design-db-api.html`](design-db-api.html)을 참고한다.
