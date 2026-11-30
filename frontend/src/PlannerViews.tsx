import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Collapsible } from "@astryxdesign/core/Collapsible";
import { Dialog } from "@astryxdesign/core/Dialog";
import { Selector } from "@astryxdesign/core/Selector";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TimeInput } from "@astryxdesign/core/TimeInput";
import { formatDate, isoWeekKey, monthDates, monthLabel, nowKst, timeMinutes, todayKst, weekDates } from "./dates";
import type { usePlanner } from "./App";
import type { PlannerState, Priority, ScheduleItem, Todo, TodoCategory } from "./types";

type Actions = Pick<ReturnType<typeof usePlanner>,
  "updatePrefs" | "addTodo" | "patchTodo" | "deleteTodo" | "addEvent" | "patchEvent" | "deleteEvent" |
  "addRoutine" | "toggleRoutine" | "deleteRoutine" | "saveNote"
>;

const DEFAULT_TODO_CATEGORIES: TodoCategory[] = ["공부", "부동산", "업무", "개인", "기타"];
const DEFAULT_SCHEDULE_CATEGORIES = ["업무", "개인", "건강", "기타"];
const priorities: Priority[] = ["높음", "중간", "낮음"];
const weekdays = ["월", "화", "수", "목", "금", "토", "일"];

function todoCategoryOptions(data: PlannerState): string[] {
  return data.todoCategories?.length ? data.todoCategories : DEFAULT_TODO_CATEGORIES;
}

function scheduleCategoryOptions(data: PlannerState): string[] {
  return data.scheduleCategories?.length ? data.scheduleCategories : DEFAULT_SCHEDULE_CATEGORIES;
}

function PlannerDateField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="planner-date-field">
      <span>날짜</span>
      <input className="planner-date-control" type="date" value={value} onChange={(event) => onChange(event.currentTarget.value)} />
    </label>
  );
}

function defaultScheduleCategory(categories: string[]): string {
  return categories.includes("개인") ? "개인" : categories[0] ?? "기타";
}

// Keep hour rows, event positions, and the current-time line on one responsive scale.
const HOUR_HEIGHT = 58;
const MOBILE_HOUR_HEIGHT = 42;
const DAY_START_MINUTES = 7 * 60;
const DAY_END_MINUTES = 24 * 60;
const MIN_TIMEBLOCK_HEIGHT = 56;

function Panel({ title, eyebrow, children, className = "", id, onAdd }: { title: string; eyebrow?: string; children: ReactNode; className?: string; id?: string; onAdd?: () => void }) {
  return (
    <Card>
      <section id={id} className={`planner-panel ${className}`}>
        <header className="panel-heading">
          <section className="panel-heading-copy">
            {eyebrow && <p className="eyebrow">{eyebrow}</p>}
            <h2>{title}</h2>
          </section>
          {onAdd && <Button label="+ 추가" size="sm" variant="secondary" onClick={onAdd} />}
        </header>
        {children}
      </section>
    </Card>
  );
}

function TodoCard({ todo, actions, categories }: { todo: Todo; actions: Actions; categories: string[] }) {
  const [editing, setEditing] = useState(false);

  return (
    <article className={`todo-card ${todo.status === "완료" ? "is-done" : ""}`}>
      <CheckboxInput
        label={`${todo.title} 완료`}
        isLabelHidden
        value={todo.status === "완료"}
        onChange={(checked) => actions.patchTodo(todo.id, { status: checked ? "완료" : "시작 전" })}
      />
      <section className="todo-copy">
        <strong className="todo-title">{todo.title}</strong>
        <section className="todo-meta" aria-label="할일 정보">
          <small className="todo-category">{todo.category}</small>
          <Badge label={todo.priority} variant={todo.priority === "높음" ? "warning" : "neutral"} />
          <time dateTime={todo.date}>{todo.date}</time>
        </section>
      </section>
      <nav className="row-actions" aria-label={`${todo.title} 작업`}>
        <Button label="수정" icon={<PencilSvg />} isIconOnly variant="ghost" size="sm" onClick={() => setEditing(true)} />
        <Button label="삭제" icon={<TrashSvg />} isIconOnly variant="ghost" size="sm" onClick={() => actions.deleteTodo(todo.id)} />
      </nav>
      {editing && <TodoEditor todo={todo} categories={categories} onSave={(changes) => actions.patchTodo(todo.id, changes)} onClose={() => setEditing(false)} />}
    </article>
  );
}

function TodoEditor({ todo, categories, onSave, onClose }: { todo: Todo; categories: string[]; onSave: (changes: Partial<Todo>) => void; onClose: () => void }) {
  const [title, setTitle] = useState(todo.title);
  const [category, setCategory] = useState<TodoCategory>(todo.category);
  const [priority, setPriority] = useState<Priority>(todo.priority);
  const [date, setDate] = useState(todo.date);
  const [notes, setNotes] = useState(todo.notes);

  return (
    <Dialog isOpen aria-label="할일 수정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
      <section className="editor-dialog-content">
        <header className="dialog-heading"><h2>할일 수정</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <form className="editor-form" onSubmit={(event) => {
          event.preventDefault();
          onSave({ title: title.trim() || todo.title, category, priority, date, notes });
          onClose();
        }}>
          <TextInput label="제목" value={title} onChange={setTitle} />
          <Selector label="분류" value={category} options={categories} onChange={(value) => value && setCategory(value)} />
          <Selector label="중요도" value={priority} options={priorities} onChange={(value) => value && setPriority(value as Priority)} />
          <PlannerDateField value={date} onChange={setDate} />
          <TextArea label="메모" value={notes} onChange={setNotes} rows={4} />
          <footer className="dialog-actions"><Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="저장" type="submit" variant="primary" /></footer>
        </form>
      </section>
    </Dialog>
  );
}

function TodoComposer({ date, actions, categories, onClose }: { date: string; actions: Actions; categories: string[]; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<TodoCategory>(categories.includes("개인") ? "개인" : categories[0] ?? "기타");
  const [priority, setPriority] = useState<Priority>("중간");
  const [todoDate, setTodoDate] = useState(date);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  return (
    <Dialog isOpen aria-label="할일 추가" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
      <section className="editor-dialog-content">
        <header className="dialog-heading"><h2>할일 추가</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <form className="editor-form" onSubmit={async (event) => {
          event.preventDefault();
          const cleanTitle = title.trim();
          if (!cleanTitle || busy) return;
          setBusy(true);
          const added = await actions.addTodo({ title: cleanTitle, date: todoDate, category, priority, notes });
          setBusy(false);
          if (added) onClose();
        }}>
          <TextInput label="제목" value={title} onChange={setTitle} placeholder="할 일을 입력하세요" />
          <Selector label="분류" value={category} options={categories} onChange={(value) => value && setCategory(value)} />
          <Selector label="중요도" value={priority} options={priorities} onChange={(value) => value && setPriority(value as Priority)} />
          <PlannerDateField value={todoDate} onChange={setTodoDate} />
          <TextArea label="메모" value={notes} onChange={setNotes} rows={4} />
          <footer className="dialog-actions"><Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="추가" type="submit" variant="primary" isLoading={busy} isDisabled={!title.trim() || busy} /></footer>
        </form>
      </section>
    </Dialog>
  );
}

function TodoSection({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  const [adding, setAdding] = useState(false);
  const todos = data.todos.filter((todo) => todo.date === date);
  const categories = todoCategoryOptions(data);
  return (
    <Panel title="할일" eyebrow={`${todos.length}개 · 선택한 날짜`} className="daily-todos" id="daily-todos" onAdd={() => setAdding(true)}>
      <section className="todo-list">
        {todos.length ? todos.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} categories={categories} />) : <p className="empty-copy">할 일이 없습니다.</p>}
      </section>
      {adding && <TodoComposer date={date} actions={actions} categories={categories} onClose={() => setAdding(false)} />}
    </Panel>
  );
}

function EventEditor({ event, categories, onSave, onClose }: { event: ScheduleItem; categories: string[]; onSave: (changes: Partial<ScheduleItem>) => void; onClose: () => void }) {
  const [title, setTitle] = useState(event.title);
  const [date, setDate] = useState(event.date);
  const [start, setStart] = useState(event.start);
  const [end, setEnd] = useState(event.end);
  const [tag, setTag] = useState(categories.includes(event.tag) ? event.tag : defaultScheduleCategory(categories));
  const [notes, setNotes] = useState(event.notes);
  const [done, setDone] = useState(event.done);

  return (
    <Dialog isOpen aria-label="일정 수정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
      <section className="editor-dialog-content">
        <header className="dialog-heading"><h2>일정 수정</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <form className="editor-form" onSubmit={(formEvent) => {
          formEvent.preventDefault();
          onSave({ title: title.trim() || event.title, date, start, end, tag, notes, done });
          onClose();
        }}>
          <TextInput label="제목" value={title} onChange={setTitle} />
          <PlannerDateField value={date} onChange={setDate} />
          <TimeInput label="시작" value={start as never} onChange={(value) => value && setStart(value)} hourFormat="24h" />
          <TimeInput label="종료" value={end as never} onChange={(value) => value && setEnd(value)} hourFormat="24h" />
          <Selector label="분류" value={tag} options={categories} onChange={(value) => value && setTag(value)} />
          <TextArea label="메모" value={notes} onChange={setNotes} rows={4} />
          <CheckboxInput label="완료" value={done} onChange={setDone} />
          <footer className="dialog-actions"><Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="저장" type="submit" variant="primary" /></footer>
        </form>
      </section>
    </Dialog>
  );
}

function ScheduleComposer({ date, actions, categories, onClose }: { date: string; actions: Actions; categories: string[]; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("09:30");
  const [tag, setTag] = useState(defaultScheduleCategory(categories));
  const [eventDate, setEventDate] = useState(date);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  return (
    <Dialog isOpen aria-label="일정 추가" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
      <section className="editor-dialog-content">
        <header className="dialog-heading"><h2>일정 추가</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <form className="editor-form" onSubmit={async (event) => {
          event.preventDefault();
          const cleanTitle = title.trim();
          if (!cleanTitle || busy) return;
          setBusy(true);
          const added = await actions.addEvent({ title: cleanTitle, date: eventDate, start, end, tag, notes });
          setBusy(false);
          if (added) onClose();
        }}>
          <TextInput label="제목" value={title} onChange={setTitle} placeholder="일정 이름" />
          <PlannerDateField value={eventDate} onChange={setEventDate} />
          <TimeInput label="시작 시간" value={start as never} onChange={(value) => value && setStart(value)} hourFormat="24h" />
          <TimeInput label="종료 시간" value={end as never} onChange={(value) => value && setEnd(value)} hourFormat="24h" />
          <Selector label="분류" value={tag} options={categories} onChange={(value) => value && setTag(value)} />
          <TextArea label="메모" value={notes} onChange={setNotes} rows={4} />
          <footer className="dialog-actions"><Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="추가" type="submit" variant="primary" isLoading={busy} isDisabled={!title.trim() || busy} /></footer>
        </form>
      </section>
    </Dialog>
  );
}

function PencilSvg() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="m16 4 4 4M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" />
    </svg>
  );
}

function TrashSvg() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" />
    </svg>
  );
}
function Timeline({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [isMobileTimeline, setIsMobileTimeline] = useState(() => window.matchMedia("(max-width: 800px)").matches);
  const hourHeight = isMobileTimeline ? MOBILE_HOUR_HEIGHT : HOUR_HEIGHT;
  const categories = scheduleCategoryOptions(data);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 800px)");
    const syncHourHeight = () => setIsMobileTimeline(media.matches);
    syncHourHeight();
    media.addEventListener("change", syncHourHeight);
    return () => media.removeEventListener("change", syncHourHeight);
  }, []);
  const events = useMemo(() => data.events.filter((event) => event.date === date).sort((a, b) => a.start.localeCompare(b.start)), [data.events, date]);
  const current = date === todayKst() ? nowKst() : null;
  const positionedEvents = useMemo(() => {
    const sorted = events
      .map((event) => ({
        event,
        start: Math.max(DAY_START_MINUTES, timeMinutes(event.start)),
        end: Math.min(DAY_END_MINUTES, timeMinutes(event.end)),
      }))
      .filter((item) => item.start < DAY_END_MINUTES && item.end > DAY_START_MINUTES && item.end > item.start)
      .sort((a, b) => a.start - b.start || b.end - a.end);
    const groups: typeof sorted[] = [];
    let group: typeof sorted = [];
    let groupEnd = Number.NEGATIVE_INFINITY;

    for (const item of sorted) {
      if (group.length && item.start >= groupEnd) {
        groups.push(group);
        group = [];
        groupEnd = Number.NEGATIVE_INFINITY;
      }
      group.push(item);
      groupEnd = Math.max(groupEnd, item.end);
    }
    if (group.length) groups.push(group);

    return groups.flatMap((overlapGroup) => {
      const columnEnds: number[] = [];
      const assigned = overlapGroup.map((item) => {
        let column = columnEnds.findIndex((end) => end <= item.start);
        if (column === -1) {
          column = columnEnds.length;
          columnEnds.push(item.end);
        } else {
          columnEnds[column] = item.end;
        }
        return { ...item, column };
      });
      const columnCount = columnEnds.length;

      return assigned.map(({ event, start, end, column }) => {
        const top = ((start - DAY_START_MINUTES) / 60) * hourHeight;
        // For e2 (08:00–10:30), this is top=1×hourHeight and height=2.5×hourHeight.
        const height = Math.min(hourHeight * 17 - top, Math.max(MIN_TIMEBLOCK_HEIGHT, ((end - start) / 60) * hourHeight));
        return {
          event,
          style: {
            top: `${top}px`,
            minHeight: `${height}px`,
            left: `calc(${(column * 100) / columnCount}% + 2px)`,
            width: `calc(${100 / columnCount}% - 4px)`,
          },
        };
      });
    });
  }, [events, hourHeight]);
  const currentMinute = current ? timeMinutes(current) : DAY_START_MINUTES;
  const clampedCurrentMinute = Math.max(DAY_START_MINUTES, Math.min(DAY_END_MINUTES, currentMinute));
  const currentTop = ((clampedCurrentMinute - DAY_START_MINUTES) / 60) * hourHeight;
  const editingEvent = events.find((event) => event.id === editingId) ?? null;
  const offHours = events.filter((event) => timeMinutes(event.start) < DAY_START_MINUTES || timeMinutes(event.start) >= DAY_END_MINUTES || timeMinutes(event.end) > DAY_END_MINUTES);

  return (
    <Panel title="오늘 일정" eyebrow={formatDate(date, true)} className="timeline-panel" id="daily-schedule" onAdd={() => setAdding(true)}>
      <section className="timeline-grid" aria-label="07:00부터 24:00까지 시간표" style={{ "--hour-height": `${hourHeight}px` } as CSSProperties}>
          <section className="timeline-background" aria-hidden="true">
            {Array.from({ length: 17 }, (_, index) => {
              const hour = index + 7;
              return <section className="timeline-hour" key={hour}><time>{String(hour).padStart(2, "0")}:00</time></section>;
            })}
          </section>
          <time className="timeline-end">24:00</time>
          <section className="timeline-track" aria-label="일정 시간 블록">
            {positionedEvents.map(({ event, style }) => (
              <article className={`timeblock ${event.done ? "is-done" : ""}`} key={event.id} style={style}>
                <section className="timeblock-topline">
                  <section className="timeblock-time">
                    <CheckboxInput
                      label={`${event.title} 완료`}
                      isLabelHidden
                      className="timeblock-checkbox"
                      size="sm"
                      value={event.done}
                      onChange={(done) => actions.patchEvent(event.id, { done })}
                    />
                    <time>{event.start}–{event.end}</time>
                  </section>
                  <section className="timeblock-actions">
                    <Button label="수정" icon={<PencilSvg />} isIconOnly size="sm" variant="ghost" onClick={() => setEditingId(event.id)} />
                    <Button label="삭제" icon={<TrashSvg />} isIconOnly size="sm" variant="ghost" onClick={() => actions.deleteEvent(event.id)} />
                  </section>
                </section>
                <section className="timeblock-title">
                  <strong>{event.title}</strong>
                  <Badge label={event.tag || "개인"} variant="cyan" />
                </section>
              </article>
            ))}
          </section>
          {current && <p className="current-time-line" style={{ top: `${currentTop}px` }} aria-hidden="true"><span className="current-time-badge">{current}</span><span className="current-time-rule" /></p>}
      </section>
      {editingEvent && <EventEditor event={editingEvent} categories={categories} onSave={(changes) => actions.patchEvent(editingEvent.id, changes)} onClose={() => setEditingId(null)} />}
      {offHours.length > 0 && (
        <section className="off-hours">
          <h3>시간표 바깥 일정</h3>
          {offHours.map((event) => <p key={event.id}>{event.start}–{event.end} · {event.title}</p>)}
        </section>
      )}
      {adding && <ScheduleComposer date={date} actions={actions} categories={categories} onClose={() => setAdding(false)} />}
    </Panel>
  );
}

function RoutineChecklist({ data, actions, date, title = "오늘 루틴" }: { data: PlannerState; actions: Actions; date: string; title?: string }) {
  const [name, setName] = useState("");
  return (
    <Panel title={title} eyebrow={formatDate(date)} className="routine-panel" id="daily-routines">
      {data.routines.length ? (
        <ul className="routine-list">
          {data.routines.map((routine) => (
            <li className="routine-row" key={routine.id}>
              <CheckboxInput
                label={routine.name}
                value={Boolean(data.routineLogs[date]?.[routine.id])}
                onChange={() => actions.toggleRoutine(routine.id, date)}
              />
              <Button label="삭제" variant="ghost" size="sm" onClick={() => actions.deleteRoutine(routine.id)} />
            </li>
          ))}
        </ul>
      ) : <p className="empty-copy">등록된 루틴이 없습니다.</p>}
      <form className="quick-add" onSubmit={async (event) => {
        event.preventDefault();
        if (name.trim() && await actions.addRoutine(name.trim())) setName("");
      }}>
        <TextInput label="루틴 추가" value={name} onChange={setName} placeholder="매일 반복할 일" />
        <Button label="추가" type="submit" variant="secondary" />
      </form>
    </Panel>
  );
}

function Diary({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  return (
    <Panel title="자유일기" eyebrow="날짜별로 자동 저장" id="daily-diary">
      <TextArea
        label="오늘의 기록"
        value={data.diaries[date]?.text ?? ""}
        onChange={(text) => actions.saveNote("diary", date, text)}
        rows={8}
        placeholder="오늘의 생각을 적어보세요."
      />
    </Panel>
  );
}

export function DailyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const date = data.prefs.date;
  const jumpTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <section className="view-page daily-view">
      <header className="view-title"><section><p className="eyebrow">{formatDate(date, true)}</p><h1>오늘을 차분하게 정리해요</h1></section></header>
      <nav className="daily-jump-bar" aria-label="오늘 화면 바로 이동">
        <button type="button" aria-controls="daily-schedule" onClick={() => jumpTo("daily-schedule")}>일정</button>
        <button type="button" aria-controls="daily-todos" onClick={() => jumpTo("daily-todos")}>할일</button>
        <button type="button" aria-controls="daily-routines daily-diary" onClick={() => jumpTo("daily-routines")}>루틴·일기</button>
      </nav>
      <section className="daily-grid">
        <Timeline data={data} actions={actions} date={date} />
        <section className="daily-side">
          <TodoSection data={data} actions={actions} date={date} />
          <RoutineChecklist data={data} actions={actions} date={date} />
          <Diary data={data} actions={actions} date={date} />
        </section>
      </section>
    </section>
  );
}

function daySummary(data: PlannerState, date: string) {
  const events = data.events.filter((event) => event.date === date);
  const todos = data.todos.filter((todo) => todo.date === date);
  return { events, todos };
}

function RoutineGrid({ data, actions, dates, title }: { data: PlannerState; actions: Actions; dates: string[]; title: string }) {
  return (
    <Panel title={title} eyebrow={`${dates.length}일 기록`} className="routine-grid-panel">
      {data.routines.length ? (
        <section className="routine-grid-scroll">
          <table className="routine-grid">
            <thead><tr><th scope="col">루틴</th>{dates.map((date) => <th scope="col" key={date}>{date.slice(8)}</th>)}</tr></thead>
            <tbody>
              {data.routines.map((routine) => (
                <tr key={routine.id}>
                  <th scope="row">{routine.name}</th>
                  {dates.map((date) => {
                    const checked = Boolean(data.routineLogs[date]?.[routine.id]);
                    return <td key={date}><button type="button" className={`routine-grid-cell ${checked ? "checked" : ""}`} aria-label={`${routine.name} ${date} ${checked ? "완료" : "미완료"}`} aria-pressed={checked} onClick={() => actions.toggleRoutine(routine.id, date)}>{checked ? "✓" : "·"}</button></td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : <p className="empty-copy">등록된 루틴이 없습니다.</p>}
    </Panel>
  );
}

export function WeeklyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const dates = useMemo(() => weekDates(data.prefs.date), [data.prefs.date]);
  const key = isoWeekKey(data.prefs.date);
  return (
    <section className="view-page weekly-view">
      <header className="view-title"><section><p className="eyebrow">{formatDate(dates[0])} — {formatDate(dates[6])}</p><h1>주간</h1></section></header>
      <section className="week-grid" aria-label="월요일부터 일요일까지 주간 달력">
        {dates.map((date, index) => {
          const items = daySummary(data, date);
          return (
            <section className={`week-day-cell ${date === todayKst() ? "is-today" : ""} ${date === data.prefs.date ? "is-selected" : ""}`} key={date}>
              <button type="button" className="week-day-header" onClick={() => actions.updatePrefs({ date, view: "daily" })}>
                <strong>{weekdays[index]} · {Number(date.slice(8))}</strong>
              </button>
              <section className="week-day-content">
                {items.events.length > 0 && <section className="week-subsection">
                  <h3>일정</h3>
                  {items.events.slice().sort((a, b) => a.start.localeCompare(b.start)).map((event) => <p className={`week-item schedule-item ${event.done ? "is-done" : ""}`} key={event.id}><time>{event.start}–{event.end}</time><strong>{event.title}</strong></p>)}
                </section>}
                {items.todos.length > 0 && <section className="week-subsection">
                  <h3>할일</h3>
                  {items.todos.map((todo) => <section className={`week-todo ${todo.status === "완료" ? "is-done" : ""}`} key={todo.id}>
                    <CheckboxInput label={`${todo.title} 완료`} isLabelHidden value={todo.status === "완료"} onChange={(checked) => actions.patchTodo(todo.id, { status: checked ? "완료" : "시작 전" })} />
                    <strong>{todo.title}</strong>
                  </section>)}
                </section>}
                {!items.events.length && !items.todos.length && <button type="button" className="week-empty-open" onClick={() => actions.updatePrefs({ date, view: "daily" })}>일정 없음</button>}
              </section>
            </section>
          );
        })}
      </section>
      <RoutineGrid data={data} actions={actions} dates={dates} title="주간 루틴 달성 그리드" />
      <Panel title="주간 리뷰" eyebrow={key} className="weekly-review">
        <TextArea
          label="이번 주 리뷰 메모"
          value={data.weeklyNotes[key]?.text ?? ""}
          onChange={(text) => actions.saveNote("weekly", key, text)}
          rows={6}
          placeholder="이번 주에 기억하고 싶은 점과 다음 주 계획을 적어보세요."
        />
      </Panel>
    </section>
  );
}

function MonthDayDialog({ data, actions, date, onClose }: { data: PlannerState; actions: Actions; date: string | null; onClose: () => void }) {
  const [editingEventId, setEditingEventId] = useState<string | null>(null);
  if (!date) return null;
  const items = daySummary(data, date);
  const todoCategories = todoCategoryOptions(data);
  const scheduleCategories = scheduleCategoryOptions(data);
  return (
    <Dialog isOpen aria-label="하루 상세" className="month-day-dialog" onOpenChange={(open) => { if (!open) onClose(); }} width="min(52rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4} style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
      <section className="month-dialog-content">
        <header className="dialog-heading"><section><p className="eyebrow">하루 상세</p><h2>{formatDate(date, true)}</h2></section><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <section className="month-dialog-body">
          <section className="dialog-section">
            <h3>일정</h3>
            {items.events.length ? items.events.map((event) => (
              <article className="month-dialog-item" key={event.id}>
                <p className="dialog-line"><time>{event.start}–{event.end}</time> {event.title} {event.done && <Badge label="완료" variant="success" />}</p>
                <section className="row-actions">
                  <CheckboxInput label={`${event.title} 완료`} isLabelHidden value={event.done} onChange={(done) => actions.patchEvent(event.id, { done })} />
                  <Button label={editingEventId === event.id ? "닫기" : "수정"} size="sm" variant="ghost" onClick={() => setEditingEventId(editingEventId === event.id ? null : event.id)} />
                  <Button label="삭제" size="sm" variant="ghost" onClick={() => actions.deleteEvent(event.id)} />
                </section>
              </article>
            )) : <p className="empty-copy">일정이 없습니다.</p>}
          </section>
          <section className="dialog-section">
            <h3>할일</h3>
            {items.todos.length ? items.todos.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} categories={todoCategories} />) : <p className="empty-copy">할 일이 없습니다.</p>}
          </section>
          <section className="dialog-section"><h3>루틴</h3>{data.routines.length ? data.routines.map((routine) => <CheckboxInput key={routine.id} label={routine.name} value={Boolean(data.routineLogs[date]?.[routine.id])} onChange={() => actions.toggleRoutine(routine.id, date)} />) : <p className="empty-copy">등록된 루틴이 없습니다.</p>}</section>
          <TextArea label="자유일기" value={data.diaries[date]?.text ?? ""} onChange={(text) => actions.saveNote("diary", date, text)} rows={5} />
        </section>
      </section>
      {editingEventId && (() => {
        const event = items.events.find((item) => item.id === editingEventId);
        return event ? <EventEditor event={event} categories={scheduleCategories} onSave={(changes) => actions.patchEvent(event.id, changes)} onClose={() => setEditingEventId(null)} /> : null;
      })()}
    </Dialog>
  );
}

export function MonthlyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const dates = useMemo(() => monthDates(data.prefs.date), [data.prefs.date]);
  const currentMonth = data.prefs.date.slice(0, 7);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const routineDates = dates.filter((date) => date.slice(0, 7) === currentMonth);
  return (
    <section className="view-page monthly-view">
      <header className="view-title"><section><p className="eyebrow">월간 달력</p><h1>{monthLabel(data.prefs.date)}</h1></section></header>
      <Card>
        <section className="month-calendar">
          <nav className="weekday-heading" aria-label="요일">{weekdays.map((day) => <strong key={day}>{day}</strong>)}</nav>
          <section className="month-grid">
            {dates.map((date) => {
              const inside = date.slice(0, 7) === currentMonth;
              const items = daySummary(data, date);
              const total = items.events.length + items.todos.length;
              return (
                <button
                  className={`calendar-cell ${inside ? "" : "outside-month"} ${date === todayKst() ? "is-today" : ""} ${date === data.prefs.date ? "is-selected" : ""}`}
                  type="button"
                  key={date}
                  onClick={() => setSelectedDay(date)}
                  aria-label={`${formatDate(date)} 상세 보기${total ? `, 항목 ${total}개` : ""}`}
                >
                  <strong>{Number(date.slice(8))}</strong>
                  {total > 0 && <span className="calendar-indicators" aria-hidden="true">
                    {items.events.length > 0 && <span className="calendar-indicator is-event" />}
                    {items.todos.length > 0 && <span className="calendar-indicator is-todo" />}
                  </span>}
                  {total > 0 && <small>{items.events.length} 일정 · {items.todos.length} 할일</small>}
                  {items.events.slice(0, 2).map((event) => <small className="calendar-item" key={event.id}>{event.start} {event.title}</small>)}
                </button>
              );
            })}
          </section>
        </section>
      </Card>
      <Collapsible trigger={<strong>월간 루틴 그리드</strong>} defaultIsOpen={false}>
        <RoutineGrid data={data} actions={actions} dates={routineDates} title="월간 루틴 달성" />
      </Collapsible>
      <MonthDayDialog data={data} actions={actions} date={selectedDay} onClose={() => setSelectedDay(null)} />
    </section>
  );
}
