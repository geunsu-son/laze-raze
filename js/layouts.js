import { cardHeading, diaryCard, eventCard, eventForm, routineChecklist, routineForm, todoCard, todoForm, todayDate } from "./components.js";

const HOUR_HEIGHT = 72;
const TRACK_START = 7 * 60;
const TRACK_END = 24 * 60;
const priorityOrder = { 높음: 0, 보통: 1, 낮음: 2 };

function timeMinutes(value) {
  const [hours, minutes] = String(value || "0:00").split(":").map(Number);
  return hours * 60 + minutes;
}

function phaseFor(event, date) {
  if (event.done) return "done";
  const now = new Date();
  const today = todayDate();
  if (date < today) return "passed";
  if (date > today) return "upcoming";
  const minute = now.getHours() * 60 + now.getMinutes();
  if (timeMinutes(event.end) <= minute) return "passed";
  return timeMinutes(event.start) <= minute ? "active" : "upcoming";
}

function timeblockTrack(events, date) {
  const ordered = [...events].sort((a, b) => timeMinutes(a.start) - timeMinutes(b.start));
  const visible = ordered.filter((event) => timeMinutes(event.end) > TRACK_START && timeMinutes(event.start) < TRACK_END);
  const outside = ordered.filter((event) => timeMinutes(event.end) <= TRACK_START || timeMinutes(event.start) >= TRACK_END);
  const hours = Array.from({ length: 18 }, (_, index) => {
    const hour = index + 7;
    return `<div class="time-hour ${index === 17 ? "time-end" : ""}" style="top:${index * HOUR_HEIGHT}px"><span>${String(hour).padStart(2, "0")}:00</span></div>`;
  }).join("");
  const blocks = visible.map((event) => {
    const start = Math.max(TRACK_START, timeMinutes(event.start));
    const end = Math.min(TRACK_END, timeMinutes(event.end));
    const top = (start - TRACK_START) * HOUR_HEIGHT / 60;
    const height = Math.max(40, (end - start) * HOUR_HEIGHT / 60);
    return `<div class="timeline-event" style="top:${top}px;height:${height}px">${eventCard(event, phaseFor(event, date))}</div>`;
  }).join("");
  const today = new Date();
  const todayValue = todayDate();
  const nowMinute = today.getHours() * 60 + today.getMinutes();
  const nowTop = Math.max(0, Math.min(HOUR_HEIGHT * 17, (nowMinute - TRACK_START) * HOUR_HEIGHT / 60));
  const clock = `${String(today.getHours()).padStart(2, "0")}:${String(today.getMinutes()).padStart(2, "0")}`;
  const marker = date === todayValue
    ? `<div class="current-time-line" style="top:${nowTop}px"><span class="current-time-badge">현재 시각 ${clock}</span></div>`
    : "";
  const offHours = outside.length
    ? `<section class="off-hours"><h3 class="type-h4">시간표 바깥 일정</h3><div class="off-hours-list">${outside.map((event) => eventCard(event, phaseFor(event, date), true)).join("")}</div></section>`
    : "";
  return `<div class="timeline-scroll"><div class="time-grid" aria-label="07시부터 24시까지 시간표">${hours}${blocks}${marker}</div></div>${offHours}`;
}

function todoListView(todos) {
  const active = todos.filter((todo) => todo.status !== "취소")
    .sort((a, b) => (priorityOrder[a.priority] ?? 3) - (priorityOrder[b.priority] ?? 3) || a.title.localeCompare(b.title));
  if (!active.length) return '<p class="empty-state">아직 할 일이 없어요. 아래에서 추가해 보세요.</p>';
  return `<div class="todo-priority-groups">${["높음", "보통", "낮음"].map((priority) => {
    const group = active.filter((todo) => todo.priority === priority);
    return group.length ? `<section class="priority-group"><h3 class="type-h5">${priority} 우선순위 <span class="badge">${group.length}</span></h3><div class="task-list">${group.map((todo) => todoCard(todo)).join("")}</div></section>` : "";
  }).join("")}${active.filter((todo) => !priorityOrder.hasOwnProperty(todo.priority)).map((todo) => todoCard(todo)).join("")}</div>`;
}

function todoBoardView(todos) {
  const active = todos.filter((todo) => todo.status !== "취소");
  return `<div class="task-board">${[
    ["시작 전", active.filter((todo) => !["완료", "진행 중"].includes(todo.status))],
    ["진행 중", active.filter((todo) => todo.status === "진행 중")],
    ["완료", active.filter((todo) => todo.status === "완료")],
  ].map(([status, items]) => `<section class="task-lane"><h3 class="type-h4">${status}<span class="badge">${items.length}</span></h3><div class="task-list">${items.length ? items.map((todo) => todoCard(todo, true)).join("") : '<p class="empty-state">할 일이 없습니다.</p>'}</div></section>`).join("")}</div>`;
}

function todoSection(state, date, todos) {
  const board = state.prefs.todoView === "board";
  return `<section class="card daily-todos">
    <div class="card-heading todo-heading"><div class="todo-title-count"><h2 class="type-h3">할일</h2><span class="badge">${todos.filter((todo) => todo.status !== "취소").length}건</span></div>
      <div class="segmented-control" role="group" aria-label="할 일 보기">
        <button class="${!board ? "is-selected" : ""}" type="button" data-action="todo-view" data-value="list" aria-pressed="${!board}">리스트</button>
        <button class="${board ? "is-selected" : ""}" type="button" data-action="todo-view" data-value="board" aria-pressed="${board}">보드</button>
      </div>
    </div>
    ${board ? todoBoardView(todos) : todoListView(todos)}
    ${todoForm(date)}
  </section>`;
}

export function renderDaily(state) {
  const date = state.prefs.date;
  const todos = state.todos.filter((todo) => todo.date === date);
  const events = state.events.filter((event) => event.date === date);
  return `<div class="daily-grid">
    <section class="card daily-schedule">
      ${cardHeading("오늘 일정", `${events.filter((event) => !event.done).length}건`)}
      ${timeblockTrack(events, date)}
      ${eventForm(date)}
    </section>
    ${todoSection(state, date, todos)}
    <div class="daily-side">
      <section class="card">
        ${cardHeading("오늘 루틴", `${state.routines.filter((routine) => state.routineLogs[date]?.[routine.id]).length}/${state.routines.length}`)}
        ${routineChecklist(state, date)}
        ${routineForm()}
      </section>
      <section class="card daily-journal">${diaryCard(state, date)}</section>
    </div>
  </div>`;
}
