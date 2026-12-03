# Laze/Raze DB·봇 API 설계 요약

> 상태: 설계 제안 · 코드와 데이터는 아직 변경하지 않음 · 2026-12-03

## 권고안

- **저장소:** `data/planner.sqlite3` 단일 파일 SQLite + SQLAlchemy 2.x + Alembic. FastAPI/Pydantic 요청 검증은 유지하고 SQLModel은 추가하지 않는다. 한 PC·한 사용자·낮은 쓰기량에 별도 DB 서버 운영이 필요 없다. WAL과 짧은 트랜잭션으로 UI 읽기와 봇 쓰기를 처리하되 동시 쓰기는 한 번에 하나이므로 `busy_timeout`을 둔다. DB를 네트워크 공유 폴더에 두지 않는다.
- **테이블:** `todos`, `tags`, `todo_tags`, `routines`, `routine_logs`, `diaries`, `weekly_notes`, `meals`, `workouts`, `inbody_records`, `health_weeks`, `prefs`, `bot_tokens`, `idempotency_keys`, `audit_log`. 날짜·시간은 KST 달력값으로 저장하고, 시각은 UTC epoch milliseconds로 저장한 뒤 API에서 `+09:00`으로 직렬화한다.
- **동시 수정:** 각 행에 `version`, `updated_at`을 둔다. 응답 `ETag`와 요청 `If-Match`로 변경 전 버전을 맞추고, 오래된 버전이면 `412 Precondition Failed`로 갱신을 거부한다. `PATCH`는 보낸 필드만 변경한다.
- **봇 경로:** `/api/bot/v1/*`만 봇 토큰으로 인증하고 읽기·쓰기 권한을 리소스별로 제한한다. `/api/state` 전체 상태 쓰기를 봇 API에서 제공하지 않는다. `externalId`는 봇별 중복 생성 방지, `Idempotency-Key`는 재전송 응답 재사용에 사용한다.
- **외부 연결:** 기본은 Tailscale 내부 접근. tailnet 밖의 Grok Bot이 필요할 때만 Cloudflare Tunnel + Cloudflare Access service token + `/api/bot/*` 경로 제한을 둔다. 봇 토큰 검증도 앱에서 별도로 유지하고 UI·전체 상태·파일·초기화 경로는 터널에서 차단한다.
- **이관:** 원본 `planner.json`과 미디어를 백업하고, 별도 파일로 한 번만 가져온다. 레코드 수, 참조 무결성, SQLite `integrity_check`, 대표 레코드 비교를 통과하기 전에는 원본을 보존하고 전환하지 않는다.

## 봇 API 골격

| Method | 경로 | 목적 |
|---|---|---|
| `GET` | `/api/bot/v1/day?date=2026-12-03` | 오늘 요약(할 일·루틴·식사·운동) |
| `GET` | `/api/bot/v1/week?week=2026-W49` | 주간 요약 |
| `GET` | `/api/bot/v1/tags` | 활성 태그 목록 |
| `POST` | `/api/bot/v1/todos` | 할 일 생성 |
| `PATCH` | `/api/bot/v1/todos/{id}` | 일부 필드 수정 |
| `POST` | `/api/bot/v1/todos/{id}/complete` | 멱등 완료 처리 |
| `POST`, `PATCH` | `/api/bot/v1/meals[/{id}]` | 식사 추가·일부 수정 |
| `POST`, `PATCH` | `/api/bot/v1/workouts[/{id}]` | 운동 추가·일부 수정 |

모든 봇 요청은 `X-Laze-Token`을 요구한다. `POST`에는 `Idempotency-Key`를 권장하고, 영구적인 중복 방지에는 `externalId`를 함께 보낸다. 같은 봇·리소스의 `externalId`가 이미 있으면 기존 레코드를 반환한다. 기존 레코드와 다른 내용을 다시 `POST`로 보내면 덮어쓰지 않고 `409 EXTERNAL_ID_CONFLICT`; 변경은 응답의 `id`와 `ETag`를 사용해 `PATCH`한다.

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

## 공식 근거

- [SQLite WAL과 동시성](https://www.sqlite.org/wal.html) · [SQLite 격리와 쓰기 직렬화](https://www.sqlite.org/isolation.html) · [busy timeout](https://www.sqlite.org/pragma.html#pragma_busy_timeout)
- [SQLAlchemy SQLite dialect](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html) · [SQLAlchemy version counter](https://docs.sqlalchemy.org/en/20/orm/versioning.html) · [Alembic SQLite batch migration](https://alembic.sqlalchemy.org/en/latest/batch.html)
- [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) · [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/get-started/) · [Cloudflare Access service token](https://developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/) · [Access self-hosted app](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

상세 ERD, 컬럼, 검증 예시, 이관·프론트엔드 단계는 [`design-db-api.html`](design-db-api.html)을 참고한다.
