import { getState, onSaved, replaceWithSamples, subscribe, update } from "./state.js";
import { dateLabel, esc, metricPill, savedText, shiftDay, todayDate } from "./components.js";
import { renderDaily } from "./layouts.js";
import { renderComponentGallery, renderMonthly, renderWeekly } from "./views.js";

let toastTimer;
let modalDate = null;

function id(prefix) {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function stamp() {
  return new Date().toISOString();
}

function shiftMonth(value, amount) {
  const [year, month, day] = value.split("-").map(Number);
  const moved = new Date(Date.UTC(year, month - 1 + amount, 1));
  const lastDay = new Date(Date.UTC(moved.getUTCFullYear(), moved.getUTCMonth() + 1, 0)).getUTCDate();
  return `${moved.getUTCFullYear()}-${String(moved.getUTCMonth() + 1).padStart(2, "0")}-${String(Math.min(day, lastDay)).padStart(2, "0")}`;
}

function dayMetrics(state) {
  const date = state.prefs.date;
  const todos = state.todos.filter((todo) => todo.date === date && todo.status !== "취소");
  const events = state.events.filter((event) => event.date === date);
  const routineDone = state.routines.filter((routine) => state.routineLogs[date]?.[routine.id]).length;
  const done = todos.filter((todo) => todo.status === "완료").length + events.filter((event) => event.done).length + routineDone;
  const total = todos.length + events.length + state.routines.length;
  return {
    completion: total ? `${Math.round(done / total * 100)}%` : "0%",
    remaining: `${events.filter((event) => !event.done).length}건`,
  };
}

function renderHeader(state) {
  const date = state.prefs.date;
  const metrics = dayMetrics(state);
  const tabs = [
    ["daily", "일간"], ["weekly", "주간"], ["monthly", "월간"], ["components", "컴포넌트"],
  ].map(([value, label]) => `<button class="view-tab ${state.prefs.view === value ? "is-selected" : ""}" type="button" data-action="view" data-value="${value}" aria-pressed="${state.prefs.view === value}">${label}</button>`).join("");
  return `<div class="topbar-inner">
    <a class="brand" href="#" aria-label="Laze/Raze 홈" data-action="home">Laze/Raze</a>
    <div class="date-navigation" aria-label="날짜 탐색">
      <button class="button button-quiet icon-button" type="button" aria-label="이전 날짜" data-action="date-prev">‹</button>
      <span class="date-label">${esc(dateLabel(date))}</span>
      <button class="button button-quiet icon-button" type="button" aria-label="다음 날짜" data-action="date-next">›</button>
      <button class="button button-secondary button-sm" type="button" data-action="today">오늘</button>
    </div>
    <nav class="view-tabs" aria-label="보기 선택">${tabs}</nav>
    <div class="header-metrics">${metricPill("완료율", metrics.completion)}${metricPill("남은 일정", metrics.remaining)}</div>
    <button class="button button-secondary theme-toggle" type="button" data-action="theme" aria-label="테마 전환">${state.prefs.theme === "laze" ? "🌸 Laze" : "⚡ Raze"}</button>
    <button class="reset-link" type="button" data-action="reset">샘플 초기화</button>
  </div>`;
}

function render() {
  const state = getState();
  document.documentElement.dataset.theme = state.prefs.theme;
  document.querySelector("#topbar").innerHTML = renderHeader(state);
  const app = document.querySelector("#app");
  if (state.prefs.view === "daily") app.innerHTML = renderDaily(state);
  else if (state.prefs.view === "weekly") app.innerHTML = renderWeekly(state);
  else if (state.prefs.view === "monthly") app.innerHTML = renderMonthly(state, modalDate);
  else app.innerHTML = renderComponentGallery(state);

  if (state.prefs.view === "monthly" && modalDate) {
    const dialog = document.querySelector("#day-dialog");
    if (dialog && !dialog.open) dialog.showModal();
  }
}

function notify(message) {
  const toast = document.querySelector("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2200);
}

function setPrefs(values) {
  update((data) => Object.assign(data.prefs, values));
}

function timeMinutes(value) {
  const [hours, minutes] = String(value || "").split(":").map(Number);
  return hours * 60 + minutes;
}

function validTime(value) {
  return /^[0-9]{1,2}:[0-5][0-9]$/.test(value);
}

function addTodo(title, date, category = "할일") {
  if (!title) return;
  update((data) => data.todos.push({
    id: id("todo"), title, date, category, status: "시작 전", priority: "보통", notes: "", createdAt: stamp(), updatedAt: stamp(),
  }));
}

function addEvent(title, date, start, end, notes = "") {
  if (!title) return;
  update((data) => data.events.push({ id: id("event"), title, date, start, end, notes, done: false }));
}

function toggleRoutine(date, routineId) {
  update((data) => {
    data.routineLogs[date] ||= {};
    if (data.routineLogs[date][routineId]) delete data.routineLogs[date][routineId];
    else data.routineLogs[date][routineId] = true;
  });
}

function runAction(button) {
  const state = getState();
  const action = button.dataset.action;
  const date = button.dataset.date || state.prefs.date;
  const eventId = button.closest("[data-event-id]")?.dataset.eventId;
  const todoId = button.closest("[data-todo-id]")?.dataset.todoId;

  if (action === "theme") setPrefs({ theme: state.prefs.theme === "laze" ? "raze" : "laze" });
  else if (action === "view") {
    modalDate = null;
    setPrefs({ view: button.dataset.value });
  } else if (action === "home") {
    button.blur();
    setPrefs({ view: "daily" });
  } else if (action === "todo-view") setPrefs({ todoView: button.dataset.value });
  else if (action === "date-prev" || action === "date-next") {
    const direction = action === "date-prev" ? -1 : 1;
    const amount = state.prefs.view === "weekly" ? direction * 7 : direction;
    const value = state.prefs.view === "monthly" ? shiftMonth(state.prefs.date, direction) : shiftDay(state.prefs.date, amount);
    modalDate = null;
    setPrefs({ date: value });
  } else if (action === "today") {
    modalDate = null;
    setPrefs({ date: todayDate() });
  } else if (action === "reset") {
    if (window.confirm("샘플 데이터로 되돌릴까요? 직접 수정한 내용이 사라집니다.")) {
      modalDate = null;
      replaceWithSamples();
      notify("샘플 데이터로 돌아왔어요.");
    }
  } else if (action === "open-day") {
    modalDate = date;
    render();
  } else if (action === "view-day") {
    modalDate = null;
    setPrefs({ date, view: "daily" });
  } else if (action === "close-dialog") {
    modalDate = null;
    render();
  } else if (action === "toggle-routine") {
    toggleRoutine(date, button.dataset.routineId);
  } else if (action === "delete-event" && eventId) {
    update((data) => { data.events = data.events.filter((event) => event.id !== eventId); });
  } else if (action === "delete-todo" && todoId) {
    update((data) => { data.todos = data.todos.filter((todo) => todo.id !== todoId); });
  } else if (action === "open-gallery-dialog") {
    document.querySelector("#gallery-dialog")?.showModal();
  } else if (action === "close-gallery-dialog") {
    document.querySelector("#gallery-dialog")?.close();
  } else if (action === "gallery-toggle") {
    const pressed = button.getAttribute("aria-pressed") === "true";
    button.setAttribute("aria-pressed", String(!pressed));
    button.textContent = `집중 모드 ${pressed ? "끔" : "켬"}`;
  } else if (action === "gallery-tab") {
    const group = button.closest(".segmented-control");
    group.querySelectorAll("button").forEach((tab) => {
      const selected = tab === button;
      tab.classList.toggle("is-selected", selected);
      tab.setAttribute("aria-pressed", String(selected));
    });
  } else if (action === "gallery-calendar") {
    const selected = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", String(selected));
    button.classList.toggle("is-selected", selected);
  } else if (action === "gallery-routine-cell") {
    const states = ["checked", "missed", "empty"];
    const current = states.findIndex((value) => button.classList.contains(value));
    const next = states[(current + 1) % states.length];
    button.classList.remove(...states);
    button.classList.add(next);
    button.setAttribute("aria-pressed", String(next === "checked"));
    button.setAttribute("aria-label", next === "checked" ? "완료 예시" : next === "missed" ? "미완료 예시" : "기록 없음 예시");
    button.textContent = next === "checked" ? "✓" : next === "missed" ? "·" : "";
  } else if (action === "gallery-task-delete") {
    button.closest(".task-card")?.remove();
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action], a[data-action]");
  if (button) {
    if (button.dataset.action === "home") event.preventDefault();
    runAction(button);
  }
});

document.addEventListener("change", (event) => {
  const target = event.target;
  const action = target.dataset.action;
  if (action === "gallery-task-check") {
    const card = target.closest(".task-card");
    card?.classList.toggle("is-done", target.checked);
    const status = card?.querySelector('[data-field="todo-status"]');
    if (status) status.value = target.checked ? "완료" : "시작 전";
    return;
  }
  if (action === "gallery-complete") {
    const card = target.closest(".timeblock-card");
    if (card) {
      const phase = target.checked ? "done" : card.dataset.phase;
      card.classList.toggle("is-done", target.checked);
      card.classList.remove("phase-done", "phase-passed", "phase-active", "phase-upcoming");
      card.classList.add(`phase-${phase}`);
    }
    return;
  }
  if (action === "toggle-todo") {
    const todoId = target.closest("[data-todo-id]")?.dataset.todoId;
    update((data) => {
      const todo = data.todos.find((item) => item.id === todoId);
      if (!todo) return;
      if (target.checked) {
        todo.statusBeforeDone = todo.status === "진행 중" ? "진행 중" : "시작 전";
        todo.status = "완료";
      } else {
        todo.status = ["시작 전", "진행 중"].includes(todo.statusBeforeDone) ? todo.statusBeforeDone : "시작 전";
        delete todo.statusBeforeDone;
      }
      todo.updatedAt = stamp();
    });
    return;
  }
  if (action === "toggle-event") {
    const eventId = target.closest("[data-event-id]")?.dataset.eventId;
    update((data) => {
      const item = data.events.find((entry) => entry.id === eventId);
      if (item) item.done = target.checked;
    });
    return;
  }
  if (action === "toggle-routine") {
    toggleRoutine(target.dataset.date, target.dataset.routineId);
    return;
  }

  const field = target.dataset.field;
  if (!field) return;
  if (target.closest('[data-demo="true"]')) return;
  const todoId = target.closest("[data-todo-id]")?.dataset.todoId;
  const eventId = target.closest("[data-event-id]")?.dataset.eventId;
  if (field.startsWith("todo-") && todoId) {
    const property = field.slice(5);
    update((data) => {
      const item = data.todos.find((todo) => todo.id === todoId);
      if (item) {
        item[property] = target.value;
        item.updatedAt = stamp();
      }
    });
  } else if (field.startsWith("event-") && eventId) {
    const property = field.slice(6);
    if ((property === "start" || property === "end") && !validTime(target.value)) {
      notify("시간은 시:분 형식으로 입력해 주세요.");
      return;
    }
    const current = getState().events.find((item) => item.id === eventId);
    const start = property === "start" ? target.value : current?.start;
    const end = property === "end" ? target.value : current?.end;
    if ((property === "start" || property === "end") && timeMinutes(end) <= timeMinutes(start)) {
      notify("종료 시간은 시작 시간보다 뒤로 입력해 주세요.");
      return;
    }
    update((data) => {
      const item = data.events.find((entry) => entry.id === eventId);
      if (item) item[property] = target.value;
    });
  }
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest("form[data-form]");
  if (!form) return;
  event.preventDefault();
  const values = new FormData(form);
  if (form.dataset.form === "todo") {
    addTodo(String(values.get("title") || "").trim(), form.dataset.date, String(values.get("category") || "할일"));
  } else if (form.dataset.form === "event") {
    const title = String(values.get("title") || "").trim();
    const start = String(values.get("start") || "14:00");
    const end = String(values.get("end") || "14:45");
    if (!validTime(start) || !validTime(end) || timeMinutes(end) <= timeMinutes(start)) {
      notify("시작과 종료 시간을 확인해 주세요.");
      return;
    }
    addEvent(title, form.dataset.date, start, end, String(values.get("notes") || "").trim());
  } else if (form.dataset.form === "routine") {
    const name = String(values.get("name") || "").trim();
    if (name) update((data) => data.routines.push({ id: id("routine"), name, createdAt: todayDate() }));
  }
});

document.addEventListener("input", (event) => {
  const target = event.target;
  const diaryDate = target.dataset.diary;
  const weekKey = target.dataset.weekNote;
  if (!diaryDate && !weekKey) return;
  const timestamp = stamp();
  update((data) => {
    if (diaryDate) data.diaries[diaryDate] = { text: target.value, updatedAt: timestamp };
    if (weekKey) data.weeklyNotes[weekKey] = { text: target.value, updatedAt: timestamp };
  }, { render: false });
  const key = diaryDate ? `diary:${diaryDate}` : `week:${weekKey}`;
  const label = document.querySelector(`[data-saved-label="${key}"]`);
  if (label) label.textContent = "저장 중…";
});

document.addEventListener("close", (event) => {
  if (event.target.id === "day-dialog") modalDate = null;
}, true);

onSaved(() => {
  document.querySelectorAll("[data-saved-label]").forEach((label) => {
    const [type, key] = label.dataset.savedLabel.split(":");
    const record = type === "diary" ? getState().diaries[key] : getState().weeklyNotes[key];
    label.textContent = savedText(record?.updatedAt);
  });
});

function updateCurrentTime() {
  const state = getState();
  const today = todayDate();
  const date = state.prefs.date;
  const now = new Date();
  const line = document.querySelector(".current-time-line");
  if (!line || date !== today) return;
  const minute = now.getHours() * 60 + now.getMinutes();
  const top = Math.max(0, Math.min(72 * 17, (minute - 7 * 60) * 1.2));
  line.style.top = `${top}px`;
  const badge = line.querySelector(".current-time-badge");
  if (badge) badge.textContent = `현재 시각 ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
  state.events.filter((item) => item.date === date).forEach((item) => {
    const card = document.querySelector(`[data-event-id="${CSS.escape(item.id)}"].timeblock-card`);
    if (!card) return;
    const phase = item.done ? "done" : timeMinutes(item.end) <= minute ? "passed" : timeMinutes(item.start) <= minute ? "active" : "upcoming";
    card.classList.remove("phase-done", "phase-passed", "phase-active", "phase-upcoming");
    card.classList.add(`phase-${phase}`);
  });
}

subscribe(render);
render();
setInterval(updateCurrentTime, 30000);
