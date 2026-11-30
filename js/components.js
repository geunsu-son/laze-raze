export const CATEGORIES = ["할일", "일정", "공부", "백로그", "생각/메모"];
export const PRIORITIES = ["높음", "보통", "낮음"];
export const TASK_STATUSES = ["시작 전", "진행 중", "완료", "취소"];
export const WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"];

export function esc(value = "") {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

export function shiftDay(value, amount) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + amount)).toISOString().slice(0, 10);
}

export function todayDate() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

export function weekdayIndex(value) {
  const [year, month, day] = value.split("-").map(Number);
  return (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
}

export function dateLabel(value) {
  const [year, month, day] = value.split("-").map(Number);
  return `${year}년 ${month}월 ${day}일 ${WEEKDAYS[weekdayIndex(value)]}요일`;
}

export function isoWeekKey(date) {
  const [year, month, day] = date.split("-").map(Number);
  const value = new Date(Date.UTC(year, month - 1, day));
  value.setUTCDate(value.getUTCDate() + 4 - (value.getUTCDay() || 7));
  const yearStart = new Date(Date.UTC(value.getUTCFullYear(), 0, 1));
  const week = Math.ceil((((value - yearStart) / 86400000) + 1) / 7);
  return `${value.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
}

export function savedText(value) {
  if (!value) return "자동 저장";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "자동 저장" : `저장됨 ${new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hour12: false }).format(date)}`;
}

export function metricPill(label, value) {
  return `<span class="stat-pill"><span>${esc(label)}</span><strong>${esc(value)}</strong></span>`;
}

export function cardHeading(title, detail = "") {
  return `<div class="card-heading"><h2 class="type-h3">${esc(title)}</h2>${detail ? `<span class="badge">${esc(detail)}</span>` : ""}</div>`;
}

export function todoForm(date) {
  return `<form class="quick-add" data-form="todo" data-date="${esc(date)}">
    <input class="text-input" name="title" required maxlength="100" aria-label="새 할 일" placeholder="할 일을 적어 주세요">
    <select class="text-input" name="category" aria-label="할 일 구분">${CATEGORIES.map((item) => `<option>${esc(item)}</option>`).join("")}</select>
    <button class="button button-primary button-md" type="submit">추가</button>
  </form>`;
}

export function eventForm(date) {
  return `<form class="quick-add schedule-add" data-form="event" data-date="${esc(date)}">
    <input class="text-input" name="title" required maxlength="100" aria-label="새 일정 제목" placeholder="일정 이름">
    <label class="field-label">시작 <input class="text-input time-input" name="start" value="14:00" required pattern="[0-9]{1,2}:[0-5][0-9]" aria-label="시작 시간"></label>
    <label class="field-label">종료 <input class="text-input time-input" name="end" value="14:45" required pattern="[0-9]{1,2}:[0-5][0-9]" aria-label="종료 시간"></label>
    <input class="text-input memo-input" name="notes" maxlength="240" aria-label="일정 메모" placeholder="메모 (선택)">
    <button class="button button-primary button-md" type="submit">일정 추가</button>
  </form>`;
}

export function routineForm() {
  return `<form class="quick-add routine-add" data-form="routine">
    <input class="text-input" name="name" required maxlength="50" aria-label="새 루틴" placeholder="새 루틴 이름">
    <button class="button button-secondary button-md" type="submit">루틴 추가</button>
  </form>`;
}

export function todoCard(todo, compact = false, demo = false) {
  const done = todo.status === "완료";
  const statuses = TASK_STATUSES.map((status) => `<option value="${esc(status)}" ${todo.status === status ? "selected" : ""}>${esc(status)}</option>`).join("");
  return `<article class="task-card ${done ? "is-done" : ""} ${compact ? "compact" : ""}" data-todo-id="${esc(todo.id)}" data-demo="${demo}">
    <label class="check-label"><input class="checkbox" type="checkbox" data-action="${demo ? "gallery-task-check" : "toggle-todo"}" aria-label="${done ? "완료 해제" : "완료"}" ${done ? "checked" : ""}><span class="sr-only">완료</span></label>
    <div class="task-content">
      <input class="task-title text-input" aria-label="할 일 제목" data-field="todo-title" value="${esc(todo.title)}">
      <div class="task-meta">
        <select class="text-input" aria-label="할 일 구분" data-field="todo-category">${CATEGORIES.map((item) => `<option value="${esc(item)}" ${todo.category === item ? "selected" : ""}>${esc(item)}</option>`).join("")}</select>
        <select class="text-input" aria-label="할 일 상태" data-field="todo-status">${statuses}</select>
        <select class="text-input priority-select" aria-label="우선순위" data-field="todo-priority">${PRIORITIES.map((item) => `<option value="${esc(item)}" ${todo.priority === item ? "selected" : ""}>${esc(item)}</option>`).join("")}</select>
      </div>
      <textarea class="task-note text-input" rows="1" maxlength="500" aria-label="할 일 메모" data-field="todo-notes" placeholder="메모">${esc(todo.notes || "")}</textarea>
    </div>
    <button class="button button-quiet icon-button" type="button" aria-label="할 일 삭제" data-action="${demo ? "gallery-task-delete" : "delete-todo"}">×</button>
  </article>`;
}

export function eventCard(event, phase = "upcoming", compact = false, demo = false) {
  return `<article class="timeblock-card phase-${phase} ${event.done ? "is-done" : ""} ${compact ? "compact" : ""}" data-event-id="${esc(event.id)}" data-phase="${phase}" data-demo="${demo}">
    <label class="check-label event-check"><input class="checkbox" type="checkbox" data-action="${demo ? "gallery-complete" : "toggle-event"}" aria-label="${event.done ? "일정 완료 해제" : "일정 완료"}" ${event.done ? "checked" : ""}><span class="sr-only">완료</span></label>
    <div class="timeblock-content">
      <div class="timeblock-fields">
        <input class="time-input" type="text" inputmode="numeric" maxlength="5" pattern="[0-9]{1,2}:[0-5][0-9]" aria-label="시작 시간" data-field="event-start" value="${esc(event.start)}">
        <span aria-hidden="true">–</span>
        <input class="time-input" type="text" inputmode="numeric" maxlength="5" pattern="[0-9]{1,2}:[0-5][0-9]" aria-label="종료 시간" data-field="event-end" value="${esc(event.end)}">
      </div>
      <input class="timeblock-title" aria-label="일정 제목" data-field="event-title" value="${esc(event.title)}">
      <input class="timeblock-memo" aria-label="일정 메모" data-field="event-notes" maxlength="240" placeholder="메모 추가" value="${esc(event.notes || "")}">
    </div>
    <button class="button button-quiet icon-button event-delete" type="button" aria-label="일정 삭제" data-action="delete-event">×</button>
  </article>`;
}

export function routineChecklist(state, date) {
  if (!state.routines.length) return '<p class="empty-state">루틴을 추가해 오늘의 리듬을 만들어 보세요.</p>';
  return `<div class="routine-list">${state.routines.map((routine) => {
    const checked = Boolean(state.routineLogs[date]?.[routine.id]);
    return `<label class="routine-row ${checked ? "is-checked" : ""}">
      <input class="checkbox" type="checkbox" data-action="toggle-routine" data-routine-id="${esc(routine.id)}" data-date="${esc(date)}" ${checked ? "checked" : ""}>
      <span class="routine-name">${esc(routine.name)}</span>
    </label>`;
  }).join("")}</div>`;
}

export function routineGrid(state, dates, showWeekdays = false) {
  if (!state.routines.length) return '<p class="empty-state">루틴을 추가해 달성 기록을 시작해 보세요.</p>';
  const rows = state.routines.map((routine) => `<tr>
    <th scope="row">${esc(routine.name)}</th>
    ${dates.map((date) => {
      const checked = Boolean(state.routineLogs[date]?.[routine.id]);
      const missed = !checked && date < todayDate();
      const stateName = checked ? "checked" : missed ? "missed" : "empty";
      return `<td><button class="routine-grid-cell ${stateName}" type="button" aria-label="${esc(routine.name)} ${esc(date)} ${checked ? "완료" : missed ? "미완료" : "기록 없음"}" aria-pressed="${checked}" data-action="toggle-routine" data-routine-id="${esc(routine.id)}" data-date="${esc(date)}"><span class="sr-only">${checked ? "완료" : missed ? "미완료" : "기록 없음"}</span></button></td>`;
    }).join("")}
  </tr>`).join("");
  return `<div class="routine-grid-scroll"><table class="routine-grid"><thead><tr><th scope="col">루틴</th>${dates.map((date) => `<th scope="col" title="${esc(date)}">${showWeekdays ? WEEKDAYS[weekdayIndex(date)] : ""}${date.slice(8, 10)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

export function diaryCard(state, date) {
  const record = state.diaries[date];
  return `<label class="diary-card"><span class="diary-heading"><span class="type-h3">자유일기</span><span class="saved-label" data-saved-label="diary:${esc(date)}">${savedText(record?.updatedAt)}</span></span>
    <textarea class="diary-area text-input" data-diary="${esc(date)}" rows="8" maxlength="5000" aria-label="${esc(date)} 자유일기" placeholder="오늘 기억하고 싶은 장면이나 생각을 적어 보세요.">${esc(record?.text || "")}</textarea>
  </label>`;
}
