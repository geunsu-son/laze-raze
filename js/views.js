import { cardHeading, dateLabel, diaryCard, esc, eventCard, eventForm, isoWeekKey, metricPill, routineGrid, routineChecklist, shiftDay, todoCard, todoForm, todayDate, weekdayIndex, WEEKDAYS } from "./components.js";

function weekDates(date) {
  const start = shiftDay(date, -weekdayIndex(date));
  return Array.from({ length: 7 }, (_, index) => shiftDay(start, index));
}

function dayItems(state, date) {
  const events = state.events.filter((event) => event.date === date).sort((a, b) => a.start.localeCompare(b.start));
  const todos = state.todos.filter((todo) => todo.date === date && todo.status !== "취소");
  return { events, todos };
}

function weeklyCell(state, date, index) {
  const { events, todos } = dayItems(state, date);
  const isToday = date === todayDate();
  const items = [
    ...events.map((event) => `<div class="week-item schedule-item ${event.done ? "is-done" : ""}"><time>${esc(event.start)}</time><span>${esc(event.title)}</span></div>`),
    ...todos.map((todo) => `<div class="week-item todo-item ${todo.status === "완료" ? "is-done" : ""}"><span aria-hidden="true">${todo.status === "완료" ? "✓" : "□"}</span><span>${esc(todo.title)}</span></div>`),
  ];
  return `<button class="week-day-cell ${isToday ? "is-today" : ""}" type="button" data-action="view-day" data-date="${esc(date)}">
    <span class="week-day-name">${WEEKDAYS[index]}</span><span class="week-day-number">${Number(date.slice(8, 10))}</span>
    <span class="week-day-content">${items.length ? items.slice(0, 6).join("") : '<span class="empty-day">일정 없음</span>'}${items.length > 6 ? `<span class="more-items">+${items.length - 6}건</span>` : ""}</span>
  </button>`;
}

export function renderWeekly(state) {
  const dates = weekDates(state.prefs.date);
  const weekKey = isoWeekKey(state.prefs.date);
  const note = state.weeklyNotes[weekKey] || {};
  return `<div class="view-page weekly-view">
    <div class="view-title"><div><p class="eyebrow">한 주의 흐름</p><h1 class="type-h1">${esc(dateLabel(dates[0]))} – ${esc(dateLabel(dates[6]))}</h1></div><span class="badge">${weekKey}</span></div>
    <section class="card weekly-calendar">
      <div class="weekday-heading">${WEEKDAYS.map((day) => `<span>${day}</span>`).join("")}</div>
      <div class="week-grid">${dates.map((date, index) => weeklyCell(state, date, index)).join("")}</div>
    </section>
    <section class="card weekly-routines">
      ${cardHeading("주간 루틴 달성 그리드", "월–일")}
      ${routineGrid(state, dates, true)}
    </section>
    <section class="card weekly-review">
      <label class="review-label" for="weekly-review">주간 리뷰</label>
      <textarea id="weekly-review" class="text-input review-area" rows="5" maxlength="5000" data-week-note="${esc(weekKey)}" placeholder="이번 주에 잘한 점과 다음 주에 이어갈 일을 적어 보세요.">${esc(note.text || "")}</textarea>
      <span class="saved-label" data-saved-label="week:${esc(weekKey)}">${note.updatedAt ? "저장됨" : "자동 저장"}</span>
    </section>
  </div>`;
}

function monthDates(date) {
  const [year, month] = date.split("-").map(Number);
  const first = `${year}-${String(month).padStart(2, "0")}-01`;
  const count = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const leading = weekdayIndex(first);
  const cells = Math.ceil((leading + count) / 7) * 7;
  return Array.from({ length: cells }, (_, index) => shiftDay(first, index - leading));
}

function monthCell(state, date, visibleMonth) {
  const { events, todos } = dayItems(state, date);
  const inside = date.slice(0, 7) === visibleMonth;
  const today = date === todayDate();
  const items = [
    ...events.map((event) => `<span class="calendar-item schedule-item ${event.done ? "is-done" : ""}"><time>${esc(event.start)}</time> ${esc(event.title)}</span>`),
    ...todos.map((todo) => `<span class="calendar-item todo-item ${todo.status === "완료" ? "is-done" : ""}">${todo.status === "완료" ? "✓" : "□"} ${esc(todo.title)}</span>`),
  ];
  return `<button class="calendar-cell ${inside ? "" : "outside-month"} ${today ? "is-today" : ""}" type="button" data-action="open-day" data-date="${esc(date)}">
    <span class="calendar-cell-top"><span class="calendar-day-number">${Number(date.slice(8, 10))}</span>${today ? '<span class="badge">오늘</span>' : ""}</span>
    <span class="calendar-cell-items">${items.length ? items.slice(0, 3).join("") : ""}${items.length > 3 ? `<span class="more-items">+${items.length - 3}건</span>` : ""}</span>
  </button>`;
}

function monthlyDialog(state, date) {
  const { events, todos } = dayItems(state, date);
  return `<dialog class="day-dialog" id="day-dialog" aria-labelledby="day-dialog-title">
    <div class="dialog-header"><div><p class="eyebrow">하루 상세</p><h2 class="type-h2" id="day-dialog-title">${esc(dateLabel(date))}</h2></div><button class="button button-quiet icon-button" type="button" aria-label="닫기" data-action="close-dialog">×</button></div>
    <div class="dialog-body">
      <section class="dialog-section">${cardHeading("일정", `${events.length}건`)}
        <div class="dialog-items">${events.length ? events.map((event) => eventCard(event, event.done ? "done" : "upcoming", true)).join("") : '<p class="empty-state">등록된 일정이 없어요.</p>'}</div>
        ${eventForm(date)}
      </section>
      <section class="dialog-section">${cardHeading("할일", `${todos.length}건`)}
        <div class="task-list">${todos.length ? todos.map((todo) => todoCard(todo, true)).join("") : '<p class="empty-state">등록된 할 일이 없어요.</p>'}</div>
        ${todoForm(date)}
      </section>
      <section class="dialog-section">${cardHeading("오늘 루틴")}${routineChecklist(state, date)}</section>
      ${diaryCard(state, date)}
    </div>
  </dialog>`;
}

export function renderMonthly(state, modalDate = null) {
  const [year, month] = state.prefs.date.split("-").map(Number);
  const monthValue = `${year}-${String(month).padStart(2, "0")}`;
  const dates = monthDates(state.prefs.date);
  const gridDates = dates.filter((date) => date.slice(0, 7) === monthValue);
  return `<div class="view-page monthly-view">
    <div class="view-title"><div><p class="eyebrow">한 달을 한눈에</p><h1 class="type-h1">${year}년 ${month}월</h1></div></div>
    <section class="card month-calendar">
      <div class="weekday-heading">${WEEKDAYS.map((day) => `<span>${day}</span>`).join("")}</div>
      <div class="month-grid">${dates.map((date) => monthCell(state, date, monthValue)).join("")}</div>
    </section>
    <details class="card monthly-routine-grid">
      <summary class="type-h3">월간 루틴 그리드</summary>
      ${routineGrid(state, gridDates)}
    </details>
    ${modalDate ? monthlyDialog(state, modalDate) : ""}
  </div>`;
}

function componentLabel(code, label, description, body) {
  return `<section class="card gallery-section">
    <div class="component-heading"><code>${esc(code)}</code><h3 class="type-h3">${esc(label)}</h3><p>${esc(description)}</p></div>
    <div class="component-example">${body}</div>
  </section>`;
}

const sampleTodo = (id, title, status, priority) => ({
  id, title, date: "2026-11-30", category: "공부", status, priority, notes: "",
});

function galleryTaskExamples() {
  const list = `<div class="task-list">${todoCard(sampleTodo("gallery-list", "계획 초안 정리", "시작 전", "높음"), true, true)}</div>`;
  const board = `<div class="task-board gallery-board">${[
    ["시작 전", sampleTodo("gallery-start", "자료 모으기", "시작 전", "보통")],
    ["진행 중", sampleTodo("gallery-progress", "첫 문단 작성", "진행 중", "높음")],
    ["완료", sampleTodo("gallery-done", "주제 고르기", "완료", "낮음")],
  ].map(([status, todo]) => `<section class="task-lane"><h4 class="type-h4">${status}</h4>${todoCard(todo, true, true)}</section>`).join("")}</div>`;
  return `<div class="gallery-examples">${list}${board}</div>`;
}

export function renderComponentGallery(state) {
  const demoEvent = (id, title, start, end, phase) => eventCard({ id, title, start, end, notes: "", done: phase === "done" }, phase, false, true);
  const dates = ["2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01"];
  const modal = `<dialog class="day-dialog gallery-dialog" id="gallery-dialog"><div class="dialog-header"><h2 class="type-h2">알림 예시</h2><button class="button button-quiet icon-button" type="button" data-action="close-gallery-dialog" aria-label="닫기">×</button></div><p>변경 사항이 저장되었습니다.</p><div class="dialog-actions"><button class="button button-primary button-md" type="button" data-action="close-gallery-dialog">확인</button></div></dialog>`;
  return `<div class="view-page component-gallery">
    <div class="view-title"><div><p class="eyebrow">재사용 UI 모음</p><h1 class="type-h1">컴포넌트</h1><p class="muted">헤더의 테마 전환이 갤러리 전체를 실시간으로 바꿉니다.</p></div></div>
    <div class="gallery-grid">
      ${componentLabel("Button", "버튼", "주요 동작과 크기별 버튼 상태", `<div class="example-stack"><div class="example-row"><button class="button button-primary button-sm">주요 · 작게</button><button class="button button-primary button-md">주요 · 보통</button><button class="button button-primary button-lg">주요 · 크게</button></div><div class="example-row"><button class="button button-secondary button-md">보조</button><button class="button button-quiet button-md">조용히</button><button class="button button-danger button-md">삭제</button><button class="button button-secondary button-md" disabled>사용 안 함</button></div></div>`)}
      ${componentLabel("BadgeTag", "배지·태그", "상태와 개수를 간결하게 표시", `<div class="example-row"><span class="badge">기본</span><span class="badge badge-info">정보</span><span class="badge badge-success">완료</span><span class="badge badge-warning">주의</span><span class="badge badge-error">오류</span></div>`)}
      ${componentLabel("Card", "카드", "내용을 여백과 테두리로 묶는 기본 패널", `<div class="card example-card"><h4 class="type-h4">카드 제목</h4><p class="muted">본문을 편안하게 읽을 수 있는 표면입니다.</p><span class="badge">기본 카드</span></div>`)}
      ${componentLabel("SwitchToggle", "스위치·토글", "켜짐과 꺼짐을 명확하게 구분", `<div class="example-row"><label class="switch-control"><input type="checkbox" checked><span class="switch-track"></span><span>알림 사용</span></label><button class="toggle-control" type="button" data-action="gallery-toggle" aria-pressed="false">집중 모드 끔</button><button class="toggle-control" type="button" disabled>사용 안 함</button></div>`)}
      ${componentLabel("SegmentedControlTabList", "세그먼트·탭", "한 그룹에서 보기 방식을 선택", `<div class="segmented-control" role="group" aria-label="갤러리 탭"><button type="button" class="is-selected" aria-pressed="true" data-action="gallery-tab">리스트</button><button type="button" aria-pressed="false" data-action="gallery-tab">보드</button><button type="button" aria-pressed="false" data-action="gallery-tab">달력</button></div>`)}
      ${componentLabel("TextInputTextarea", "입력·텍스트영역", "기본값, 비활성, 직접 입력 상태", `<div class="example-stack"><input class="text-input" aria-label="이름 입력 예시" value="오늘의 계획"><input class="text-input" aria-label="비활성 입력 예시" placeholder="비활성" disabled><textarea class="text-input" rows="3" aria-label="메모 입력 예시" placeholder="메모를 적어 주세요."></textarea></div>`)}
      ${componentLabel("CheckboxRoutineRow", "체크박스·루틴 행", "체크 가능한 루틴 목록 항목", `<div class="routine-list"><label class="routine-row is-checked"><input class="checkbox" type="checkbox" checked><span class="routine-name">물 한 잔 마시기</span></label><label class="routine-row"><input class="checkbox" type="checkbox"><span class="routine-name">가볍게 스트레칭</span></label><label class="routine-row"><input class="checkbox" type="checkbox" disabled><span class="routine-name">비활성 루틴</span></label></div>`)}
      ${componentLabel("StatPill", "통계 필", "헤더에 사용하는 요약 지표", `<div class="example-row">${metricPill("완료율", "67%")}${metricPill("남은 일정", "3건")}</div>`)}
      ${componentLabel("TimeblockCard", "타임블록 카드", "완료 토글과 경과·진행·예정 상태", `<div class="gallery-timeblocks"><div class="gallery-current-time" hidden><span>현재 시각 14:35</span></div>${demoEvent("gallery-passed", "아침 산책", "08:00", "08:30", "passed")}${demoEvent("gallery-active", "집중 작업", "14:00", "15:00", "active")}${demoEvent("gallery-upcoming", "저녁 운동", "19:00", "20:00", "upcoming")}</div>`)}
      ${componentLabel("TaskCardListTaskCardBoard", "할일 리스트·보드 카드", "리스트와 상태별 보드에서 공통 사용하는 카드", galleryTaskExamples())}
      ${componentLabel("CalendarCell", "캘린더 셀", "날짜와 일정 미리보기", `<button class="calendar-cell example-calendar-cell" type="button" aria-label="11월 30일 날짜 예시" aria-pressed="false" data-action="gallery-calendar"><span class="calendar-cell-top"><span class="calendar-day-number">30</span><span class="badge">오늘</span></span><span class="calendar-cell-items"><span class="calendar-item schedule-item">10:00 산책</span><span class="calendar-item todo-item">□ 계획 정리</span></span></button>`)}
      ${componentLabel("RoutineGridCell", "루틴 그리드 셀", "완료·미완료·기록 전 상태", `<div class="example-row routine-cell-examples"><button class="routine-grid-cell checked" type="button" aria-label="완료 예시" data-action="gallery-routine-cell">✓</button><button class="routine-grid-cell missed" type="button" aria-label="미완료 예시" data-action="gallery-routine-cell">·</button><button class="routine-grid-cell empty" type="button" aria-label="기록 없음 예시" data-action="gallery-routine-cell"></button></div>`)}
      ${componentLabel("ModalAlert", "모달·알림", "확인과 취소가 있는 대화상자", `<div class="example-row"><button class="button button-secondary button-md" type="button" data-action="open-gallery-dialog">알림 열기</button><span class="muted">화면을 가리고 중요한 내용을 확인합니다.</span></div>`)}
    </div>
    ${modal}
  </div>`;
}
