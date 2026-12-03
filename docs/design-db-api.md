# Laze/Raze DB·봇 API 설계 요약

> 상태: DB/API 구현 및 Notion 2026 활성 데이터 SQLite 적재·검증 완료 · 8789 운영 프로세스 전환은 미실시 · 2026-12-03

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

{"date":"2026-12-03","time":"08:10","mealType":"아침","title":"오트밀","kcal":380,"externalId":"coach:breakfast:2026-12-03"}
```

```json
{
  "id":"meal_…","date":"2026-12-03","time":"08:10","mealType":"아침",
  "title":"오트밀","kcal":380,"source":"health-coach","externalId":"coach:breakfast:2026-12-03",
  "version":1,"createdAt":"2026-12-03T08:10:00+09:00","updatedAt":"2026-12-03T08:10:00+09:00"
}
```

## 명확히 정할 질문

1. Grok Bot이 Tailscale 밖에서 호출해야 하나요? 필요하다면 Cloudflare 계정과 도메인을 이용한 Access 제한이 가능한가요?
2. 첫 bot 권한은 브리핑 `read:summary`와 건강 코치 `write:meals`, `write:workouts`로 시작하고, 할 일 쓰기는 별도 승인할까요?
3. 동일 `externalId`에 다른 내용이 오면 위 제안처럼 `409` 후 명시적 `PATCH`를 요구하면 될까요?
4. 감사 로그에는 변경 필드와 민감하지 않은 요약만 남기고 메모·일기·식사 내용과 건강 수치 원문은 복제하지 않는 것으로 충분할까요?
5. 보관/삭제는 일반 기록을 소프트 삭제하고 태그·루틴은 보관 상태로 되돌릴 수 있게 하는 정책이 맞나요?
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
- 원본 `planner.json`은 수정하지 않았다. SQLite 파일은 생성했지만 8789를 재시작하지 않아 현재 운영 프로세스는 이전 상태를 계속 제공한다. DB 코드로 운영 전환 및 실제 UI/bot 요청 확인은 별도 단계다.

## 공식 근거

- [SQLite WAL과 동시성](https://www.sqlite.org/wal.html) · [SQLite 격리와 쓰기 직렬화](https://www.sqlite.org/isolation.html) · [busy timeout](https://www.sqlite.org/pragma.html#pragma_busy_timeout)
- [SQLAlchemy SQLite dialect](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html) · [SQLAlchemy version counter](https://docs.sqlalchemy.org/en/20/orm/versioning.html) · [Alembic SQLite batch migration](https://alembic.sqlalchemy.org/en/latest/batch.html)
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) · [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/get-started/) · [Cloudflare Access service token](https://developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/) · [Access self-hosted app](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

상세 ERD, 컬럼, 검증 예시, 이관·프론트엔드 단계는 [`design-db-api.html`](design-db-api.html)을 참고한다.
