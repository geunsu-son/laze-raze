import { Fragment, useEffect, useMemo, useRef, useState, type CSSProperties, type Dispatch, type ReactNode, type DragEvent, type MouseEvent as ReactMouseEvent, type PointerEvent, type SetStateAction } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Collapsible } from "@astryxdesign/core/Collapsible";
import { Dialog } from "@astryxdesign/core/Dialog";
import { Selector } from "@astryxdesign/core/Selector";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { formatDate, isoWeekKey, monthDates, monthLabel, nowKst, timeMinutes, todayKst, weekDates } from "./dates";
import type { usePlanner } from "./App";
import type { PlannerState, Priority, Todo } from "./types";

type Actions = Pick<ReturnType<typeof usePlanner>,
  "updatePrefs" | "addTodo" | "patchTodo" | "deleteTodo" |
  "addRoutine" | "toggleRoutine" | "deleteRoutine" | "saveNote"
>;

let draggingTodoId: string | null = null;
type DragDraft = { id: string; startMin: number; durationMin: number };

function setTransparentDragImage(dataTransfer: DataTransfer) {
  const canvas = document.createElement("canvas");
  canvas.width = 1;
  canvas.height = 1;
  dataTransfer.setDragImage(canvas, 0, 0);
}

const DEFAULT_CATEGORIES = ["공부", "부동산", "업무", "개인", "기타", "건강", "이동", "약속"];
const priorities: Priority[] = ["높음", "중간", "낮음"];
const priorityRank: Record<Priority, number> = { 높음: 0, 중간: 1, 낮음: 2 };
const durationOptions = [15, 30, 45, 60, 90, 120, 180];
const weekdays = ["월", "화", "수", "목", "금", "토", "일"];

function categoryOptions(data: PlannerState) {
  return data.categories?.length ? data.categories : DEFAULT_CATEGORIES;
}

function PlannerDateField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <label className="planner-date-field"><span>날짜</span><input className="planner-date-control" type="date" value={value} onChange={(event) => onChange(event.currentTarget.value)} /></label>;
}

function sortTodos(todos: Todo[]) {
  return todos.slice().sort((a, b) => {
    const aTimed = Boolean(a.startTime);
    const bTimed = Boolean(b.startTime);
    if (aTimed !== bTimed) return aTimed ? -1 : 1;
    if (aTimed && bTimed) return (a.startTime ?? "").localeCompare(b.startTime ?? "");
    return priorityRank[a.priority] - priorityRank[b.priority];
  });
}

function minutesToTime(total: number) {
  if (total === 1440) return "24:00";
  const value = ((total % 1440) + 1440) % 1440;
  return String(Math.floor(value / 60)).padStart(2, "0") + ":" + String(value % 60).padStart(2, "0");
}

function timeRange(todo: Todo) {
  const start = todo.startTime ?? "09:00";
  return start + "–" + minutesToTime(timeMinutes(start) + (todo.durationMin ?? 30));
}

function Panel({ title, eyebrow, children, className = "", id, onAdd, onDragEnter, onDragOver, onDragLeave, onDrop }: { title: string; eyebrow?: string; children: ReactNode; className?: string; id?: string; onAdd?: () => void; onDragEnter?: (event: DragEvent<HTMLElement>) => void; onDragOver?: (event: DragEvent<HTMLElement>) => void; onDragLeave?: (event: DragEvent<HTMLElement>) => void; onDrop?: (event: DragEvent<HTMLElement>) => void }) {
  return <Card><section id={id} className={"planner-panel " + className} onDragEnter={onDragEnter} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
    <header className="panel-heading"><section className="panel-heading-copy">{eyebrow && <p className="eyebrow">{eyebrow}</p>}<h2>{title}</h2></section>{onAdd && <Button label="+ 추가" size="sm" variant="secondary" onClick={onAdd} />}</header>
    {children}
  </section></Card>;
}

function TodoEditor({ todo, categories, onSave, onClose }: { todo: Todo; categories: string[]; onSave: (changes: Partial<Todo>) => void; onClose: () => void }) {
  const [title, setTitle] = useState(todo.title);
  const [category, setCategory] = useState(todo.category);
  const [priority, setPriority] = useState<Priority>(todo.priority);
  const [date, setDate] = useState(todo.date ?? "");
  const [startTime, setStartTime] = useState(todo.startTime ?? "");
  const [durationMin, setDurationMin] = useState(todo.durationMin ?? 30);
  const [memo, setMemo] = useState(todo.memo);

  const save = (releaseTime = false) => {
    onSave({
      title: title.trim() || todo.title,
      category,
      priority,
      date: date || null,
      startTime: releaseTime || !startTime ? null : startTime,
      durationMin: releaseTime || !startTime ? null : durationMin,
      memo,
    });
    onClose();
  };

  return <Dialog isOpen aria-label="할일 수정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content">
      <header className="dialog-heading"><h2>할일 수정</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
      <form className="editor-form" onSubmit={(event) => { event.preventDefault(); save(); }}>
        <TextInput label="제목" value={title} onChange={setTitle} />
        <Selector label="분류" value={category} options={categories} onChange={(value) => value && setCategory(value)} />
        <Selector label="중요도" value={priority} options={priorities} onChange={(value) => value && setPriority(value as Priority)} />
        <PlannerDateField value={date} onChange={setDate} />
        <label className="planner-date-field"><span>시작 시간</span><input className="planner-date-control" type="time" value={startTime} onChange={(event) => setStartTime(event.currentTarget.value)} /></label>
        <label className="planner-date-field"><span>소요 시간</span><select className="planner-date-control" value={durationMin} onChange={(event) => setDurationMin(Number(event.currentTarget.value))}>
          {!durationOptions.includes(durationMin) && <option value={durationMin}>{durationMin}분 · 기존</option>}
          {durationOptions.map((duration) => <option key={duration} value={duration}>{duration}분</option>)}
        </select></label>
        <TextArea label="메모" value={memo} onChange={setMemo} rows={4} />
        <footer className="dialog-actions">{todo.startTime && <Button label="시간 해제" type="button" variant="ghost" onClick={() => save(true)} />}<Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="저장" type="submit" variant="primary" /></footer>
      </form>
    </section>
  </Dialog>;
}

function TodoComposer({ date, startTime = "", durationMin = 30, actions, categories, onClose }: { date: string; startTime?: string; durationMin?: number; actions: Actions; categories: string[]; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState(categories.includes("개인") ? "개인" : categories[0] ?? "기타");
  const [priority, setPriority] = useState<Priority>("중간");
  const [todoDate, setTodoDate] = useState(date);
  const [time, setTime] = useState(startTime);
  const [duration, setDuration] = useState(durationMin);
  const [memo, setMemo] = useState("");
  const [busy, setBusy] = useState(false);

  return <Dialog isOpen aria-label="할일 추가" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content">
      <header className="dialog-heading"><h2>할일 추가</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
      <form className="editor-form" onSubmit={async (event) => {
        event.preventDefault();
        const cleanTitle = title.trim();
        if (!cleanTitle || busy) return;
        setBusy(true);
        const added = await actions.addTodo({ title: cleanTitle, date: todoDate || null, category, priority, startTime: time || null, durationMin: time ? duration : null, memo });
        setBusy(false);
        if (added) onClose();
      }}>
        <TextInput label="제목" value={title} onChange={setTitle} placeholder="할 일을 입력하세요" />
        <Selector label="분류" value={category} options={categories} onChange={(value) => value && setCategory(value)} />
        <Selector label="중요도" value={priority} options={priorities} onChange={(value) => value && setPriority(value as Priority)} />
        <PlannerDateField value={todoDate} onChange={setTodoDate} />
        <label className="planner-date-field"><span>시작 시간</span><input className="planner-date-control" type="time" value={time} onChange={(event) => setTime(event.currentTarget.value)} /></label>
        <label className="planner-date-field"><span>소요 시간</span><select className="planner-date-control" value={duration} onChange={(event) => setDuration(Number(event.currentTarget.value))}>{durationOptions.map((value) => <option key={value} value={value}>{value}분</option>)}</select></label>
        <TextArea label="메모" value={memo} onChange={setMemo} rows={4} />
        <footer className="dialog-actions"><Button label="취소" type="button" variant="ghost" onClick={onClose} /><Button label="추가" type="submit" variant="primary" isLoading={busy} isDisabled={!title.trim() || busy} /></footer>
      </form>
    </section>
  </Dialog>;
}

function PencilSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="m16 4 4 4M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" /></svg>;
}

function TrashSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" /></svg>;
}

function TodoCard({ todo, actions, categories, allowDrag = false, showDate = false, onTodoDragEnd }: { todo: Todo; actions: Actions; categories: string[]; allowDrag?: boolean; showDate?: boolean; onTodoDragEnd?: (id: string) => void }) {
  const [editing, setEditing] = useState(false);
  const canDrag = allowDrag && !todo.startTime && window.matchMedia("(min-width: 801px)").matches;
  const onDragStart = (event: DragEvent<HTMLElement>) => {
    if (!canDrag) {
      event.preventDefault();
      return;
    }
    draggingTodoId = todo.id;
    event.dataTransfer.setData("text/plain", todo.id);
    setTransparentDragImage(event.dataTransfer);
    event.dataTransfer.effectAllowed = "move";
  };
  const onDragEnd = () => {
    if (draggingTodoId === todo.id) draggingTodoId = null;
    onTodoDragEnd?.(todo.id);
  };

  return <article className={"todo-card " + (todo.done ? "is-done" : "")} draggable={canDrag} onDragStart={onDragStart} onDragEnd={onDragEnd}>
    <section className="todo-copy">
      {todo.startTime && <time className="todo-time">{timeRange(todo)}</time>}
      <strong className="todo-title">{todo.title}</strong>
      <section className="todo-meta" aria-label="할일 정보"><small className="todo-category">{todo.category}</small><Badge label={todo.priority} variant={todo.priority === "높음" ? "warning" : "neutral"} />{showDate && todo.date && <time dateTime={todo.date}>{todo.date}</time>}</section>
    </section>
    <CheckboxInput label={todo.title + " 완료"} isLabelHidden value={todo.done} onChange={(done) => actions.patchTodo(todo.id, { done })} />
    <nav className="row-actions" aria-label={todo.title + " 작업"}>
      <Button label="수정" icon={<PencilSvg />} isIconOnly variant="ghost" size="sm" onClick={() => setEditing(true)} />
      <Button label="삭제" icon={<TrashSvg />} isIconOnly variant="ghost" size="sm" onClick={() => actions.deleteTodo(todo.id)} />
    </nav>
    {editing && <TodoEditor todo={todo} categories={categories} onSave={(changes) => actions.patchTodo(todo.id, changes)} onClose={() => setEditing(false)} />}
  </article>;
}

function TodoSection({ data, actions, date, includeTimed = false, onTodoDragEnd }: { data: PlannerState; actions: Actions; date: string; includeTimed?: boolean; onTodoDragEnd?: (id: string) => void }) {
  const [adding, setAdding] = useState(false);
  const [dropTarget, setDropTarget] = useState(false);
  const all = sortTodos(data.todos.filter((todo) => todo.date === date));
  const timed = all.filter((todo) => Boolean(todo.startTime));
  const untimed = all.filter((todo) => !todo.startTime);
  const visible = includeTimed ? all : untimed;
  const categories = categoryOptions(data);
  const handleDragOver = (event: DragEvent<HTMLElement>) => {
    if (includeTimed || !window.matchMedia("(min-width: 801px)").matches || !draggingTodoId) return;
    const overTimeline = document.elementFromPoint(event.clientX, event.clientY)?.closest(".timeline-grid");
    if (overTimeline) return;
    const dragged = data.todos.find((todo) => todo.id === draggingTodoId);
    if (!dragged?.startTime || dragged.date !== date) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    setDropTarget(true);
  };
  const handleDragLeave = (event: DragEvent<HTMLElement>) => {
    if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
    setDropTarget(false);
  };
  const handleDrop = (event: DragEvent<HTMLElement>) => {
    if (includeTimed || !window.matchMedia("(min-width: 801px)").matches || !draggingTodoId) return;
    event.preventDefault();
    setDropTarget(false);
    if (document.elementFromPoint(event.clientX, event.clientY)?.closest(".timeline-grid")) return;
    const dragged = data.todos.find((todo) => todo.id === draggingTodoId);
    const id = draggingTodoId;
    draggingTodoId = null;
    if (dragged?.startTime && dragged.date === date) {
      actions.patchTodo(id, { startTime: null, durationMin: null });
      onTodoDragEnd?.(id);
    }
  };

  return <Panel title="할일" eyebrow={all.length + "개 · 선택한 날짜"} className={"daily-todos " + (includeTimed ? "is-mobile-all " : "") + (dropTarget ? "is-drop-target" : "")} id="daily-todos" onAdd={() => setAdding(true)} onDragEnter={handleDragOver} onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
    <section className="todo-list">{visible.length ? visible.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} categories={categories} allowDrag={!todo.startTime} onTodoDragEnd={onTodoDragEnd} />) : <p className="empty-copy">{all.length ? "시간 지정 할일은 시간표 또는 접힌 목록에 있습니다." : "할 일이 없습니다."}</p>}</section>
    {!includeTimed && timed.length > 0 && <details className="timed-todos"><summary>시간 지정됨 <span>{timed.length}</span></summary><section className="todo-list">{timed.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} categories={categories} onTodoDragEnd={onTodoDragEnd} />)}</section></details>}
    {adding && <TodoComposer date={date} actions={actions} categories={categories} onClose={() => setAdding(false)} />}
  </Panel>;
}

const HOUR_HEIGHT = 58;
const MOBILE_HOUR_HEIGHT = 42;
const DAY_START_MINUTES = 7 * 60;
const DAY_END_MINUTES = 24 * 60;
const MIN_TIMEBLOCK_HEIGHT = 56;

function snapQuarter(value: number) {
  return Math.round(value / 15) * 15;
}

function Timeline({ data, actions, date, dragDraft, setDragDraft }: { data: PlannerState; actions: Actions; date: string; dragDraft: DragDraft | null; setDragDraft: Dispatch<SetStateAction<DragDraft | null>> }) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [addingAt, setAddingAt] = useState<string | null>(null);
  const [isMobileTimeline, setIsMobileTimeline] = useState(() => window.matchMedia("(max-width: 800px)").matches);
  const [resizeDraft, setResizeDraft] = useState<{ id: string; durationMin: number } | null>(null);
  const trackRef = useRef<HTMLElement>(null);
  const dragOffset = useRef(0);
  const suppressTrackClick = useRef(false);
  const resizeRef = useRef<{ id: string; startY: number; durationMin: number; previewMin: number } | null>(null);
  const hourHeight = isMobileTimeline ? MOBILE_HOUR_HEIGHT : HOUR_HEIGHT;
  const categories = categoryOptions(data);

  useEffect(() => {
    const media = window.matchMedia("(max-width: 800px)");
    const sync = () => setIsMobileTimeline(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  const todos = useMemo(() => data.todos.filter((todo) => todo.date === date && todo.startTime).sort((a, b) => (a.startTime ?? "").localeCompare(b.startTime ?? "")), [data.todos, date]);
  const current = date === todayKst() ? nowKst() : null;
  const positioned = useMemo(() => {
    const sorted = todos.map((todo) => {
      const start = timeMinutes(todo.startTime ?? "09:00");
      const end = start + (todo.durationMin ?? 30);
      return { todo, start: Math.max(DAY_START_MINUTES, start), end: Math.min(DAY_END_MINUTES, end) };
    }).filter((item) => item.start < DAY_END_MINUTES && item.end > DAY_START_MINUTES && item.end > item.start).sort((a, b) => a.start - b.start || b.end - a.end);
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
        if (column < 0) {
          column = columnEnds.length;
          columnEnds.push(item.end);
        } else columnEnds[column] = item.end;
        return { ...item, column };
      });
      const columnCount = columnEnds.length;
      return assigned.map(({ todo, start, end, column }) => {
        const top = ((start - DAY_START_MINUTES) / 60) * hourHeight;
        const height = Math.min(hourHeight * 17 - top, Math.max(MIN_TIMEBLOCK_HEIGHT, ((end - start) / 60) * hourHeight));
        return { todo, style: { top: top + "px", height: height + "px", minHeight: MIN_TIMEBLOCK_HEIGHT + "px", left: "calc(" + ((column * 100) / columnCount) + "% + 2px)", width: "calc(" + (100 / columnCount) + "% - 4px)" } as CSSProperties };
      });
    });
  }, [todos, hourHeight]);

  const currentMinute = current ? timeMinutes(current) : DAY_START_MINUTES;
  const currentTop = ((Math.max(DAY_START_MINUTES, Math.min(DAY_END_MINUTES, currentMinute)) - DAY_START_MINUTES) / 60) * hourHeight;
  const editing = todos.find((todo) => todo.id === editingId) ?? null;
  const offHours = todos.filter((todo) => timeMinutes(todo.startTime ?? "09:00") < DAY_START_MINUTES || timeMinutes(todo.startTime ?? "09:00") >= DAY_END_MINUTES || timeMinutes(todo.startTime ?? "09:00") + (todo.durationMin ?? 30) > DAY_END_MINUTES);
  const dragPreviewTodo = dragDraft ? data.todos.find((todo) => todo.id === dragDraft.id && todo.date === date && !todo.startTime) ?? null : null;
  const dragPreviewTop = dragDraft ? ((dragDraft.startMin - DAY_START_MINUTES) / 60) * hourHeight : 0;
  const dragPreviewHeight = dragDraft ? Math.min(hourHeight * 17 - dragPreviewTop, Math.max(MIN_TIMEBLOCK_HEIGHT, (dragDraft.durationMin / 60) * hourHeight)) : 0;
  const dragPreviewStyle: CSSProperties = {
    top: dragPreviewTop + "px",
    height: dragPreviewHeight + "px",
    minHeight: MIN_TIMEBLOCK_HEIGHT + "px",
    left: "calc(0% + 2px)",
    width: "calc(100% - 4px)",
  };

  const minuteAt = (clientY: number, offset = 0) => {
    const rect = trackRef.current?.getBoundingClientRect();
    if (!rect) return DAY_START_MINUTES;
    return Math.max(DAY_START_MINUTES, Math.min(DAY_END_MINUTES, snapQuarter(DAY_START_MINUTES + ((clientY - rect.top - offset) / hourHeight) * 60)));
  };

  const handleTimelineDragOver = (event: DragEvent<HTMLElement>) => {
    if (!window.matchMedia("(min-width: 801px)").matches || !draggingTodoId) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const id = draggingTodoId;
    const todo = data.todos.find((item) => item.id === id);
    if (!todo || todo.date !== date || !trackRef.current) return;
    const durationMin = todo.startTime ? todo.durationMin ?? 30 : 30;
    const offset = todo.startTime ? dragOffset.current : 0;
    const maxStart = Math.max(DAY_START_MINUTES, DAY_END_MINUTES - durationMin);
    const startMin = Math.max(DAY_START_MINUTES, Math.min(maxStart, minuteAt(event.clientY, offset)));
    setDragDraft((currentDraft) => currentDraft?.id === id && currentDraft.startMin === startMin && currentDraft.durationMin === durationMin
      ? currentDraft
      : { id, startMin, durationMin });
  };

  const dropTodo = (event: DragEvent<HTMLElement>) => {
    if (!window.matchMedia("(min-width: 801px)").matches) return;
    event.preventDefault();
    const id = draggingTodoId;
    if (!id || document.elementFromPoint(event.clientX, event.clientY)?.closest(".daily-todos")) return;
    const todo = data.todos.find((item) => item.id === id);
    if (!todo || todo.date !== date || !trackRef.current) return;
    const duration = todo.startTime ? todo.durationMin ?? 30 : 30;
    const offset = todo.startTime ? dragOffset.current : 0;
    const maxStart = Math.max(DAY_START_MINUTES, DAY_END_MINUTES - duration);
    const minute = Math.max(DAY_START_MINUTES, Math.min(maxStart, minuteAt(event.clientY, offset)));
    draggingTodoId = null;
    suppressTrackClick.current = true;
    window.setTimeout(() => { suppressTrackClick.current = false; }, 500);
    actions.patchTodo(id, { startTime: minutesToTime(minute), durationMin: duration });
    setDragDraft((currentDraft) => currentDraft?.id === id ? null : currentDraft);
  };

  const openAtClick = (event: ReactMouseEvent<HTMLElement>) => {
    if (suppressTrackClick.current) {
      suppressTrackClick.current = false;
      event.preventDefault();
      return;
    }
    if (event.target instanceof Element && event.target.closest(".timeblock")) return;
    if (!(event.target instanceof Element) || !event.target.closest(".timeline-track")) return;
    if (!trackRef.current) return;
    const minute = Math.max(DAY_START_MINUTES, Math.min(DAY_END_MINUTES - 15, minuteAt(event.clientY)));
    setAddingAt(minutesToTime(minute));
  };

  const finishResize = () => {
    const currentResize = resizeRef.current;
    if (currentResize) actions.patchTodo(currentResize.id, { durationMin: currentResize.previewMin });
    resizeRef.current = null;
    setResizeDraft(null);
  };

  const moveResize = (event: { clientY: number }) => {
    const currentResize = resizeRef.current;
    if (!currentResize) return;
    const delta = snapQuarter(((event.clientY - currentResize.startY) / hourHeight) * 60);
    const start = timeMinutes(data.todos.find((todo) => todo.id === currentResize.id)?.startTime ?? "09:00");
    const durationMin = Math.max(15, Math.min(Math.max(15, DAY_END_MINUTES - start), currentResize.durationMin + delta));
    currentResize.previewMin = durationMin;
    setResizeDraft({ id: currentResize.id, durationMin });
  };

  const beginResize = (event: PointerEvent<HTMLButtonElement>, todo: Todo) => {
    if (!window.matchMedia("(min-width: 801px)").matches) return;
    event.preventDefault();
    event.stopPropagation();
    const durationMin = todo.durationMin ?? 30;
    resizeRef.current = { id: todo.id, startY: event.clientY, durationMin, previewMin: durationMin };
    setResizeDraft({ id: todo.id, durationMin });
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch {}
    const onMove = (ev: globalThis.PointerEvent) => moveResize(ev);
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      finishResize();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  return <Panel title="시간표" eyebrow={formatDate(date, true)} className="timeline-panel" id="daily-schedule">
    <section className="timeline-grid" aria-label="07:00부터 24:00까지 시간표" style={{ "--hour-height": hourHeight + "px" } as CSSProperties} onClick={openAtClick} onDragOver={handleTimelineDragOver} onDrop={dropTodo}>
      <section className="timeline-background" aria-hidden="true">{Array.from({ length: 17 }, (_, index) => {
        const hour = index + 7;
        return <section className="timeline-hour" key={hour}><time>{String(hour).padStart(2, "0")}:00</time></section>;
      })}</section>
      <time className="timeline-end">24:00</time>
      <section className="timeline-track" aria-label="시간 블록" ref={trackRef}>
        {positioned.map(({ todo, style }) => {
          const isDragging = dragDraft?.id === todo.id;
          const durationMin = resizeDraft?.id === todo.id ? resizeDraft.durationMin : todo.durationMin ?? 30;
          const naturalHeight = Math.max(MIN_TIMEBLOCK_HEIGHT, (durationMin / 60) * hourHeight);
          const blockStyle = { ...style, height: naturalHeight + "px" };
          const previewStart = isDragging ? dragDraft.startMin : null;
          const previewDuration = isDragging ? dragDraft.durationMin : durationMin;
          const previewTop = previewStart == null ? 0 : ((previewStart - DAY_START_MINUTES) / 60) * hourHeight;
          const previewStyle = {
            top: previewTop + "px",
            height: Math.min(hourHeight * 17 - previewTop, Math.max(MIN_TIMEBLOCK_HEIGHT, (previewDuration / 60) * hourHeight)) + "px",
            minHeight: MIN_TIMEBLOCK_HEIGHT + "px",
            left: style.left,
            width: style.width,
          } as CSSProperties;
          return <Fragment key={todo.id}>
            <article
            className={"timeblock " + (todo.done ? "is-done " : "") + (isDragging ? "is-drag-origin " : "") + (resizeDraft?.id === todo.id ? "is-resizing" : "")}
            style={blockStyle}
            draggable={!isMobileTimeline}
            onDragStart={(event) => { if (event.target instanceof Element && event.target.closest(".timeblock-resize")) { event.preventDefault(); return; } draggingTodoId = todo.id; event.dataTransfer.setData("text/plain", todo.id); setTransparentDragImage(event.dataTransfer); event.dataTransfer.effectAllowed = "move"; dragOffset.current = event.clientY - event.currentTarget.getBoundingClientRect().top; }}
            onDragEnd={() => { if (draggingTodoId === todo.id) draggingTodoId = null; setDragDraft((currentDraft) => currentDraft?.id === todo.id ? null : currentDraft); }}
            onClick={() => { if (isMobileTimeline) setEditingId(todo.id); }}
          >
            <section className="timeblock-topline">
              <section className="timeblock-time"><CheckboxInput label={todo.title + " 완료"} isLabelHidden className="timeblock-checkbox" size="sm" value={todo.done} onChange={(done) => actions.patchTodo(todo.id, { done })} /><time>{timeRange(todo)}</time></section>
              <section className="timeblock-actions">
                <Button label="수정" icon={<PencilSvg />} isIconOnly size="sm" variant="ghost" onClick={(event) => { event.stopPropagation(); setEditingId(todo.id); }} />
                <Button label="삭제" icon={<TrashSvg />} isIconOnly size="sm" variant="ghost" onClick={(event) => { event.stopPropagation(); actions.deleteTodo(todo.id); }} />
              </section>
            </section>
            <section className="timeblock-title"><strong>{todo.title}</strong><Badge label={todo.category} variant="cyan" /></section>
            {!isMobileTimeline && <button className="timeblock-resize" type="button" aria-label={todo.title + " 소요 시간 조절"} onPointerDown={(event) => beginResize(event, todo)} onMouseDown={(event) => { event.preventDefault(); event.stopPropagation(); }} onClick={(event) => event.stopPropagation()} />}
            </article>
            {isDragging && previewStart != null && <article className="timeblock is-dragging is-drag-preview" style={previewStyle} aria-hidden="true">
              <section className="timeblock-topline"><section className="timeblock-time"><time>{minutesToTime(previewStart)}–{minutesToTime(previewStart + previewDuration)}</time></section></section>
              <section className="timeblock-title"><strong>{todo.title}</strong><Badge label={todo.category} variant="cyan" /></section>
            </article>}
          </Fragment>;
        })}
        {dragPreviewTodo && dragDraft && <article className="timeblock is-drag-preview" style={dragPreviewStyle} aria-hidden="true">
          <section className="timeblock-topline"><section className="timeblock-time"><time>{minutesToTime(dragDraft.startMin)}–{minutesToTime(dragDraft.startMin + dragDraft.durationMin)}</time></section></section>
          <section className="timeblock-title"><strong>{dragPreviewTodo.title}</strong><Badge label={dragPreviewTodo.category} variant="cyan" /></section>
        </article>}
      </section>
      {current && <p className="current-time-line" style={{ top: currentTop + "px" }} aria-hidden="true"><span className="current-time-badge">{current}</span><span className="current-time-rule" /></p>}
    </section>
    {editing && <TodoEditor todo={editing} categories={categories} onSave={(changes) => actions.patchTodo(editing.id, changes)} onClose={() => setEditingId(null)} />}
    {offHours.length > 0 && <section className="off-hours"><h3>시간표 바깥 할일</h3>{offHours.map((todo) => <p key={todo.id}>{timeRange(todo)} · {todo.title}</p>)}</section>}
    {addingAt && <TodoComposer date={date} startTime={addingAt} durationMin={30} actions={actions} categories={categories} onClose={() => setAddingAt(null)} />}
  </Panel>;
}

function RoutineChecklist({ data, actions, date, title = "오늘 루틴" }: { data: PlannerState; actions: Actions; date: string; title?: string }) {
  const [name, setName] = useState("");
  return <Panel title={title} eyebrow={formatDate(date)} className="routine-panel" id="daily-routines">
    {data.routines.length ? <ul className="routine-list">{data.routines.map((routine) => <li className="routine-row" key={routine.id}>
      <CheckboxInput label={routine.name} value={Boolean(data.routineLogs[date]?.[routine.id])} onChange={() => actions.toggleRoutine(routine.id, date)} />
      <Button label="삭제" variant="ghost" size="sm" onClick={() => actions.deleteRoutine(routine.id)} />
    </li>)}</ul> : <p className="empty-copy">등록된 루틴이 없습니다.</p>}
    <form className="quick-add" onSubmit={async (event) => { event.preventDefault(); if (name.trim() && await actions.addRoutine(name.trim())) setName(""); }}>
      <TextInput label="루틴 추가" value={name} onChange={setName} placeholder="매일 반복할 일" /><Button label="추가" type="submit" variant="secondary" />
    </form>
  </Panel>;
}

function Diary({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  return <Panel title="자유일기" eyebrow="날짜별로 자동 저장" id="daily-diary">
    <TextArea label="오늘의 기록" value={data.diaries[date]?.text ?? ""} onChange={(text) => actions.saveNote("diary", date, text)} rows={8} placeholder="오늘의 생각을 적어보세요." />
  </Panel>;
}

export function DailyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const date = data.prefs.date;
  const [dragDraft, setDragDraft] = useState<DragDraft | null>(null);
  const [mobileMode, setMobileMode] = useState<"list" | "timeline">("list");
  const [isMobile, setIsMobile] = useState(() => window.matchMedia("(max-width: 800px)").matches);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 800px)");
    const sync = () => setIsMobile(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  const jumpTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  const clearDragDraft = (id: string) => setDragDraft((currentDraft) => currentDraft?.id === id ? null : currentDraft);
  return <section className="view-page daily-view">
    <header className="view-title"><section><p className="eyebrow">{formatDate(date, true)}</p><h1>오늘을 차분하게 정리해요</h1></section></header>
    <nav className="mobile-daily-toggle" aria-label="일간 보기">
      <button type="button" className={mobileMode === "list" ? "is-selected" : ""} aria-pressed={mobileMode === "list"} onClick={() => setMobileMode("list")}>목록</button>
      <button type="button" className={mobileMode === "timeline" ? "is-selected" : ""} aria-pressed={mobileMode === "timeline"} onClick={() => setMobileMode("timeline")}>시간표</button>
    </nav>
    <nav className="daily-jump-bar" aria-label="할일 · 루틴 · 일기">
      <button type="button" aria-controls="daily-todos" onClick={() => jumpTo("daily-todos")}>할일</button>
      <button type="button" aria-controls="daily-routines" onClick={() => jumpTo("daily-routines")}>루틴</button>
      <button type="button" aria-controls="daily-diary" onClick={() => jumpTo("daily-diary")}>일기</button>
    </nav>
    <section className={"daily-grid daily-mobile-" + mobileMode}>
      <Timeline data={data} actions={actions} date={date} dragDraft={dragDraft} setDragDraft={setDragDraft} />
      <section className="daily-side">
        <TodoSection data={data} actions={actions} date={date} includeTimed={isMobile && mobileMode === "list"} onTodoDragEnd={clearDragDraft} />
        <RoutineChecklist data={data} actions={actions} date={date} />
        <Diary data={data} actions={actions} date={date} />
      </section>
    </section>
  </section>;
}

function dayTodos(data: PlannerState, date: string) {
  return sortTodos(data.todos.filter((todo) => todo.date === date));
}

function RoutineGrid({ data, actions, dates, title }: { data: PlannerState; actions: Actions; dates: string[]; title: string }) {
  return <Panel title={title} eyebrow={dates.length + "일 기록"} className="routine-grid-panel">
    {data.routines.length ? <section className="routine-grid-scroll"><table className="routine-grid">
      <thead><tr><th scope="col">루틴</th>{dates.map((date) => <th scope="col" key={date}>{date.slice(8)}</th>)}</tr></thead>
      <tbody>{data.routines.map((routine) => <tr key={routine.id}>
        <th scope="row" title={routine.name}>{routine.name}</th>
        {dates.map((date) => {
          const checked = Boolean(data.routineLogs[date]?.[routine.id]);
          return <td key={date}><button type="button" className={"routine-grid-cell " + (checked ? "checked" : "")} aria-label={routine.name + " " + date + " " + (checked ? "완료" : "미완료")} aria-pressed={checked} onClick={() => actions.toggleRoutine(routine.id, date)}>{checked ? "✓" : "·"}</button></td>;
        })}
      </tr>)}</tbody>
    </table></section> : <p className="empty-copy">등록된 루틴이 없습니다.</p>}
  </Panel>;
}

export function WeeklyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const dates = useMemo(() => weekDates(data.prefs.date), [data.prefs.date]);
  const key = isoWeekKey(data.prefs.date);
  return <section className="view-page weekly-view">
    <header className="view-title"><section><p className="eyebrow">{formatDate(dates[0])} — {formatDate(dates[6])}</p><h1>주간</h1></section></header>
    <section className="week-grid" aria-label="월요일부터 일요일까지 주간 달력">
      {dates.map((date, index) => {
        const todos = dayTodos(data, date);
        const timed = todos.filter((todo) => Boolean(todo.startTime));
        const untimed = todos.filter((todo) => !todo.startTime);
        return <section className={"week-day-cell " + (date === todayKst() ? "is-today " : "") + (date === data.prefs.date ? "is-selected" : "")} key={date}>
          <button type="button" className="week-day-header" onClick={() => actions.updatePrefs({ date, view: "daily" })}><strong>{weekdays[index]} · {Number(date.slice(8))}</strong></button>
          <section className="week-day-content">
            {todos.length ? <>
              {timed.length > 0 && <section className="week-timed-group" aria-label="시간 지정됨">{timed.map((todo) => <article className={"timeblock is-week-card " + (todo.done ? "is-done" : "")} key={todo.id}>
                <section className="timeblock-topline"><section className="timeblock-time"><CheckboxInput label={todo.title + " 완료"} isLabelHidden className="timeblock-checkbox" size="sm" value={todo.done} onChange={(done) => actions.patchTodo(todo.id, { done })} /><time>{timeRange(todo)}</time></section></section>
                <section className="timeblock-title"><strong>{todo.title}</strong><Badge label={todo.category} variant="cyan" /></section>
              </article>)}</section>}
              {untimed.length > 0 && <section className="week-untimed-group" aria-label="시간 미지정">{untimed.map((todo) => <article className={"week-todo is-untimed " + (todo.done ? "is-done" : "")} key={todo.id}>
                <section className="week-todo-copy"><strong>{todo.title}</strong><small>{todo.category} · {todo.priority}</small></section>
                <CheckboxInput label={todo.title + " 완료"} isLabelHidden value={todo.done} onChange={(done) => actions.patchTodo(todo.id, { done })} />
              </article>)}</section>}
            </> : <button type="button" className="week-empty-open" onClick={() => actions.updatePrefs({ date, view: "daily" })}>할일 없음</button>}
          </section>
        </section>;
      })}
      <section className="weekly-routine-cell"><RoutineGrid data={data} actions={actions} dates={dates} title="주간 루틴" /></section>
    </section>
    <Panel title="주간 리뷰" eyebrow={key} className="weekly-review">
      <TextArea label="이번 주 리뷰 메모" value={data.weeklyNotes[key]?.text ?? ""} onChange={(text) => actions.saveNote("weekly", key, text)} rows={6} placeholder="이번 주에 기억하고 싶은 점과 다음 주 계획을 적어보세요." />
    </Panel>
  </section>;
}

function MonthDayDialog({ data, actions, date, onClose }: { data: PlannerState; actions: Actions; date: string | null; onClose: () => void }) {
  const todos = date ? dayTodos(data, date) : [];
  const categories = categoryOptions(data);
  return <Dialog isOpen={Boolean(date)} aria-label="하루 상세" className="month-day-dialog" onOpenChange={(open) => { if (!open) onClose(); }} width="min(52rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4} style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
    {date && <section className="month-dialog-content">
      <header className="dialog-heading"><section><p className="eyebrow">하루 상세</p><h2>{formatDate(date, true)}</h2></section><Button label="닫기" variant="ghost" onClick={onClose} /></header>
      <section className="month-dialog-body">
        <section className="dialog-section"><h3>할일</h3>{todos.length ? todos.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} categories={categories} />) : <p className="empty-copy">할 일이 없습니다.</p>}</section>
        <section className="dialog-section"><h3>루틴</h3>{data.routines.length ? data.routines.map((routine) => <CheckboxInput key={routine.id} label={routine.name} value={Boolean(data.routineLogs[date]?.[routine.id])} onChange={() => actions.toggleRoutine(routine.id, date)} />) : <p className="empty-copy">등록된 루틴이 없습니다.</p>}</section>
        <TextArea label="자유일기" value={data.diaries[date]?.text ?? ""} onChange={(text) => actions.saveNote("diary", date, text)} rows={5} />
      </section>
    </section>}
  </Dialog>;
}

export function MonthlyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const dates = useMemo(() => monthDates(data.prefs.date), [data.prefs.date]);
  const currentMonth = data.prefs.date.slice(0, 7);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const routineDates = dates.filter((date) => date.slice(0, 7) === currentMonth);
  return <section className="view-page monthly-view">
    <header className="view-title"><section><p className="eyebrow">월간 달력</p><h1>{monthLabel(data.prefs.date)}</h1></section></header>
    <Card><section className="month-calendar">
      <nav className="weekday-heading" aria-label="요일">{weekdays.map((day) => <strong key={day}>{day}</strong>)}</nav>
      <section className="month-grid">{dates.map((date) => {
        const inside = date.slice(0, 7) === currentMonth;
        const todos = dayTodos(data, date);
        return <button className={"calendar-cell " + (inside ? "" : "outside-month ") + (date === todayKst() ? "is-today " : "") + (date === data.prefs.date ? "is-selected" : "")} type="button" key={date} onClick={() => setSelectedDay(date)} aria-label={formatDate(date) + " 상세 보기" + (todos.length ? ", 할일 " + todos.length + "개" : "")}>
          <strong>{Number(date.slice(8))}</strong>
          {todos.length > 0 && <span className="calendar-indicators" aria-hidden="true"><span className="calendar-indicator is-todo" /></span>}
          {todos.length > 0 && <small>{todos.length} 할일</small>}
          {todos.slice(0, 2).map((todo) => <small className="calendar-item" key={todo.id}>{todo.startTime ? timeRange(todo) + " " : ""}{todo.title}</small>)}
        </button>;
      })}</section>
    </section></Card>
    <Collapsible trigger={<strong>월간 루틴 그리드</strong>} defaultIsOpen={false}><RoutineGrid data={data} actions={actions} dates={routineDates} title="월간 루틴 달성" /></Collapsible>
    <MonthDayDialog data={data} actions={actions} date={selectedDay} onClose={() => setSelectedDay(null)} />
  </section>;
}
