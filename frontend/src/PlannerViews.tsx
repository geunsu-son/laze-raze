import { Fragment, useEffect, useMemo, useRef, useState, type ChangeEvent, type CSSProperties, type Dispatch, type ReactNode, type DragEvent, type FormEvent, type MouseEvent as ReactMouseEvent, type PointerEvent, type SetStateAction } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Dialog } from "@astryxdesign/core/Dialog";
import { MultiSelector } from "@astryxdesign/core/MultiSelector";
import { Selector } from "@astryxdesign/core/Selector";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { MarkdownPreview } from "./MarkdownPreview";
import { formatDate, isoWeekKey, monthDates, monthLabel, nowKst, timeMinutes, timestampKst, todayKst, weekDates } from "./dates";
import { TagChip } from "./TagChip";
import { TimedTodoRow, TodoImportantIcon, timeRange } from "./TimedTodoRow";
import type { usePlanner } from "./App";
import { type DiaryEntry, type HealthOverview, type HealthPhoto, type HealthRecord, type InBody, type Meal, type MealItem, type PlannerState, type Tag, type Todo, type Workout } from "./types";

type Actions = Pick<ReturnType<typeof usePlanner>,
  "reload" | "updatePrefs" | "addTodo" | "patchTodo" | "deleteTodo" | "searchTodos" |
  "addRoutine" | "toggleRoutine" | "deleteRoutine" | "saveNote" | "saveDiary" |
  "saveHealthWeek" |
  "addMeal" | "patchMeal" | "deleteMeal" | "addWorkout" | "patchWorkout" | "deleteWorkout" |
  "addInBody" | "patchInBody" | "deleteInBody" | "uploadHealthPhoto"
>;

let draggingTodoId: string | null = null;
type DragDraft = { id: string; startMin: number; durationMin: number };

function setTransparentDragImage(dataTransfer: DataTransfer) {
  const canvas = document.createElement("canvas");
  canvas.width = 1;
  canvas.height = 1;
  dataTransfer.setDragImage(canvas, 0, 0);
}

const weekdays = ["월", "화", "수", "목", "금", "토", "일"];
const newMealItemId = () => `mealitem_${Date.now().toString(36)}_${Math.random().toString(36).slice(2)}`;
function primaryTagFor(todo: Todo, tags: Tag[]) {
  return tags.find((tag) => tag.id === todo.primaryTagId) ?? null;
}

function sortTodos(todos: Todo[]) {
  return todos.slice().sort((a, b) => {
    const aTimed = Boolean(a.startTime);
    const bTimed = Boolean(b.startTime);
    if (aTimed !== bTimed) return aTimed ? -1 : 1;
    if (aTimed && bTimed) return (a.startTime ?? "").localeCompare(b.startTime ?? "");
    return Number(b.important) - Number(a.important);
  });
}

function minutesToTime(total: number) {
  if (total === 1440) return "24:00";
  const value = ((total % 1440) + 1440) % 1440;
  return String(Math.floor(value / 60)).padStart(2, "0") + ":" + String(value % 60).padStart(2, "0");
}

function Panel({ title, eyebrow, children, className = "", id, onAdd, addLabel = "+ 추가", onDragEnter, onDragOver, onDragLeave, onDrop }: { title: string; eyebrow?: string; children: ReactNode; className?: string; id?: string; onAdd?: () => void; addLabel?: string; onDragEnter?: (event: DragEvent<HTMLElement>) => void; onDragOver?: (event: DragEvent<HTMLElement>) => void; onDragLeave?: (event: DragEvent<HTMLElement>) => void; onDrop?: (event: DragEvent<HTMLElement>) => void }) {
  return <Card><section id={id} className={"planner-panel " + className} onDragEnter={onDragEnter} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
    <header className="panel-heading"><section className="panel-heading-copy">{eyebrow && <p className="eyebrow">{eyebrow}</p>}<h2>{title}</h2></section>{onAdd && <Button label={addLabel} size="sm" variant="secondary" onClick={onAdd} />}</header>
    {children}
  </section></Card>;
}

function TodoTagPicker({ tags, tagIds, primaryTagId, onChange }: { tags: Tag[]; tagIds: string[]; primaryTagId: string | null; onChange: (tagIds: string[], primaryTagId: string | null) => void }) {
  const activeTags = tags.filter((tag) => !tag.archived);
  const selectedArchived = tags.filter((tag) => tag.archived && tagIds.includes(tag.id));
  const availableTags = [...activeTags, ...selectedArchived];
  const noPrimaryValue = "__none__";
  const primaryOptions = [
    { value: noPrimaryValue, label: "없음" },
    ...availableTags.map((tag) => ({ value: tag.id, label: tag.name, disabled: !tagIds.includes(tag.id) && tagIds.length >= 5 })),
  ];
  const supplementalOptions = availableTags
    .filter((tag) => tag.id !== primaryTagId)
    .map((tag) => ({ value: tag.id, label: tag.name, disabled: !tagIds.includes(tag.id) && tagIds.length >= 5 }));

  const setPrimary = (tagId: string | null) => {
    if (tagId && !tagIds.includes(tagId) && tagIds.length >= 5) return;
    if (!tagId) {
      onChange(tagIds, null);
      return;
    }
    const next = tagIds.includes(tagId) ? tagIds : [...tagIds, tagId];
    onChange(next, tagId);
  };

  return <section className="todo-tag-field">
    <section className="todo-tag-columns">
      <Selector
        label="대표 태그"
        options={primaryOptions}
        value={primaryTagId ?? noPrimaryValue}
        onChange={(value) => setPrimary(value === noPrimaryValue ? null : value)}
        hasSearch
        searchPlaceholder="태그 검색"
        placeholder="대표 태그 선택"
        presentation="adaptive"
        renderOption={(option) => {
          const tag = availableTags.find((item) => item.id === option.value);
          return tag ? <TagChip tag={tag} /> : option.label;
        }}
        renderValue={(option) => {
          const tag = availableTags.find((item) => item.id === option.value);
          return tag ? <TagChip tag={tag} /> : option.label;
        }}
      />
      <MultiSelector
        label="보조 태그"
        options={supplementalOptions}
        value={tagIds.filter((tagId) => tagId !== primaryTagId)}
        onChange={(supplementalIds) => onChange([...new Set([...(primaryTagId ? [primaryTagId] : []), ...supplementalIds])], primaryTagId)}
        hasSearch
        searchPlaceholder="태그 검색"
        placeholder="보조 태그 선택"
        triggerDisplay="badges"
        maxBadges={3}
        hasClear
        presentation="adaptive"
        renderOption={(option) => {
          const tag = availableTags.find((item) => item.id === option.value);
          return tag ? <TagChip tag={tag} /> : option.label;
        }}
      />
    </section>
    {tagIds.length >= 5 && <small className="todo-tag-limit">태그는 최대 5개까지 선택할 수 있습니다.</small>}
  </section>;
}

function TodoDetail({ todo, tags, actions, onClose, onEdit, onDelete, onToggleDone }: { todo: Todo; tags: Tag[]; actions: Actions; onClose: () => void; onEdit: () => void; onDelete: () => boolean | void; onToggleDone: (done: boolean) => void }) {
  const [duplicating, setDuplicating] = useState(false);
  const [kakaoStatus, setKakaoStatus] = useState("");
  const [kakaoBusy, setKakaoBusy] = useState(false);
  const linked = Object.keys(todo.kakaoCalendarEvents ?? {}).length > 0;
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== "kakao-sync-complete" || event.data.todoId !== todo.id) return;
      setKakaoStatus(event.data.message);
      if (event.data.ok) void actions.reload(true);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [todo.id, actions]);
  if (duplicating) return <TodoComposer date={todo.date ?? ""} actions={actions} tags={tags} initialTodo={todo} onClose={onClose} />;
  return <Dialog isOpen aria-label="일정 상세" onOpenChange={(open) => { if (!open) onClose(); }} width="min(42rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content todo-memo-dialog-content">
      <header className="dialog-heading health-detail-heading todo-detail-heading"><section className="todo-detail-title"><h2>{todo.important && <TodoImportantIcon />}<span className="todo-detail-title-text">{todo.title}</span>{linked && <span className="kakao-linked-mark" aria-label="카카오 연동 기록 있음" title="카카오 연동 기록 있음">k</span>}</h2><p className="todo-detail-schedule">{[todo.date ? formatDate(todo.date) + (todo.endDate && todo.endDate !== todo.date ? ` ~ ${formatDate(todo.endDate)}` : "") : "날짜 없음", todo.startTime ? timeRange(todo) : "시간 미지정"].join(" · ")}</p></section><section className="health-detail-actions todo-detail-actions"><CheckboxInput label="완료" isLabelHidden value={todo.done} onChange={onToggleDone} /><Button label="복제" size="sm" variant="secondary" onClick={() => setDuplicating(true)} /><Button label="수정" size="sm" variant="secondary" onClick={onEdit} /><Button label="삭제" size="sm" variant="secondary" onClick={() => { if (onDelete() !== false) onClose(); }} /></section></header>
      {todo.tagIds.length > 0 && <section className="todo-detail-tags">{todo.tagIds.map((id) => { const tag = tags.find((item) => item.id === id); return tag ? <TagChip key={id} tag={tag} /> : null; })}</section>}
      {todo.memo.trim() && <MarkdownPreview value={todo.memo} />}
        <section>
          <div className="kakao-connect-row">
          <button type="button" className="kakao-sync-button" disabled={kakaoBusy} onClick={async () => {
            sessionStorage.setItem("kakao-pending-todo", todo.id);
            const calendarTab = window.open("", "_blank");
            sessionStorage.removeItem("kakao-pending-todo");
            if (!calendarTab) {
              setKakaoStatus("새 탭을 열 수 없습니다. 팝업 차단을 해제한 뒤 다시 시도해 주세요.");
              return;
            }
            setKakaoBusy(true);
            try {
              const response = await fetch(`/api/kakao/todos/${encodeURIComponent(todo.id)}`, { method: "POST" });
              if (response.status === 401) {
                calendarTab.location.assign("/api/kakao/connect");
                setKakaoStatus("새 탭에서 카카오 로그인을 완료해 주세요.");
                return;
              }
              const result = await response.json() as { detail?: string; updated?: boolean };
              if (!response.ok) throw new Error(result.detail || "카카오 일정 전송에 실패했습니다.");
              calendarTab.opener = null;
              calendarTab.location.replace("https://calendar.kakao.com/");
              void actions.reload(true);
              setKakaoStatus(result.updated ? "카카오 일정에 변경사항을 반영했습니다." : "카카오 캘린더에 일정을 등록했습니다.");
            } catch (error) {
              calendarTab.close();
              setKakaoStatus(error instanceof Error ? error.message : "카카오 일정 전송에 실패했습니다.");
            } finally { setKakaoBusy(false); }
          }}>카카오 캘린더 연동</button>
          </div>
          {kakaoStatus && <p role="status">{kakaoStatus}</p>}
        </section>
    </section>
  </Dialog>;
}

export function TodoSearch({ data, actions, onClose }: { data: PlannerState; actions: Actions; onClose: () => void }) {
  const [query, setQuery] = useState("");
  const [viewingId, setViewingId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [results, setResults] = useState<Todo[]>([]);
  const [recentTodos, setRecentTodos] = useState<Todo[]>([]);
  const [submitted, setSubmitted] = useState("");
  const [healthPreview, setHealthPreview] = useState<{ kind: "meal"; id: string } | { kind: "workout"; id: string } | null>(null);
  const [healthEditor, setHealthEditor] = useState<{ kind: "meal" | "workout"; record: Meal | Workout; duplicate?: boolean } | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const selected = data.todos.find((todo) => todo.id === (viewingId ?? editingId));
  useEffect(() => {
    let active = true;
    void actions.searchTodos("").then((rows) => { if (active) setRecentTodos(rows); }).catch(() => { if (active) setSearchError("최근 기록을 불러오지 못했습니다."); });
    return () => { active = false; };
  }, []);
  const search = async (event: FormEvent) => {
    event.preventDefault();
    const keyword = query.trim();
    if (!keyword || searching) return;
    setSearching(true);
    setSearchError("");
    try { setResults(await actions.searchTodos(keyword)); setSubmitted(keyword); }
    catch { setSearchError("검색하지 못했습니다. 다시 시도해 주세요."); }
    finally { setSearching(false); }
  };
  const keyword = submitted.toLocaleLowerCase();
  const meals = submitted ? data.meals.filter((meal) => [meal.title, meal.content, meal.comment, meal.mealType, ...meal.items.map((item) => item.name ?? "")].some((value) => value.toLocaleLowerCase().includes(keyword))) : data.meals;
  const workouts = submitted ? data.workouts.filter((workout) => [workout.title, workout.content, workout.comment, workout.workoutKind, workout.status].some((value) => value.toLocaleLowerCase().includes(keyword))) : data.workouts;
  const todos = (submitted ? results : recentTodos).map((todo) => data.todos.find((item) => item.id === todo.id)).filter((todo): todo is Todo => Boolean(todo));
  const orderedResults = [
    ...todos.map((item) => ({ kind: "todo" as const, item })),
    ...meals.map((item) => ({ kind: "meal" as const, item })),
    ...workouts.map((item) => ({ kind: "workout" as const, item })),
  ].sort((a, b) => submitted ? (b.item.date ?? "").localeCompare(a.item.date ?? "") : b.item.updatedAt.localeCompare(a.item.updatedAt));
  if (!submitted) orderedResults.splice(10);
  const meal = healthPreview?.kind === "meal" ? data.meals.find((item) => item.id === healthPreview.id) : undefined;
  const workout = healthPreview?.kind === "workout" ? data.workouts.find((item) => item.id === healthPreview.id) : undefined;

  if (viewingId && selected) return <TodoDetail todo={selected} tags={data.tags} actions={actions} onClose={() => setViewingId(null)} onEdit={() => { setEditingId(viewingId); setViewingId(null); }} onDelete={() => actions.deleteTodo(selected.id)} onToggleDone={(done) => actions.patchTodo(selected.id, { done })} />;
  if (editingId && selected) return <TodoEditor todo={selected} tags={data.tags} onSave={(changes) => actions.patchTodo(selected.id, changes)} onClose={() => setEditingId(null)} onDelete={() => actions.deleteTodo(selected.id)} />;
  if (healthEditor) return <HealthRecordEditor date={healthEditor.record.date} initialKind={healthEditor.kind} record={healthEditor.record} duplicate={healthEditor.duplicate} actions={actions} onClose={() => setHealthEditor(null)} />;
  if (meal) return <HealthDetail kind="meal" record={meal} actions={actions} onClose={() => setHealthPreview(null)} onEdit={(duplicate) => { setHealthEditor({ kind: "meal", record: meal, duplicate }); setHealthPreview(null); }} />;
  if (workout) return <HealthDetail kind="workout" record={workout} actions={actions} onClose={() => setHealthPreview(null)} onEdit={(duplicate) => { setHealthEditor({ kind: "workout", record: workout, duplicate }); setHealthPreview(null); }} />;
  return <Dialog isOpen aria-label="검색" onOpenChange={(open) => { if (!open) onClose(); }} width="min(42rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content">
      <form className="search-form" onSubmit={search}><TextInput label="검색어" isLabelHidden type="search" value={query} onChange={setQuery} placeholder="할일, 식단, 운동 검색" hasAutoFocus hasClear /><Button label="검색" type="submit" variant="primary" isLoading={searching} /></form>
      {(searching || searchError) && <p aria-live="polite">{searching ? "검색 중..." : searchError}</p>}
      {!searching && !searchError && <ul className="todo-search-results">
        {orderedResults.map((result) => result.kind === "todo" ? <li key={`todo-${result.item.id}`}><button type="button" onClick={() => setViewingId(result.item.id)}><span className="search-result-title"><span className="search-result-badge is-todo">할일</span><strong>{result.item.title}</strong></span><span className="search-result-meta"><small>{result.item.date ? formatDate(result.item.date) : "날짜 없음"}</small><span className="search-result-badge">{result.item.done ? "완료" : "미완료"}</span>{result.item.tagIds.map((id) => { const tag = data.tags.find((item) => item.id === id); return tag ? <TagChip key={id} tag={tag} /> : null; })}</span></button></li> : result.kind === "meal" ? <li key={`meal-${result.item.id}`}><button type="button" onClick={() => setHealthPreview({ kind: "meal", id: result.item.id })}><span className="search-result-title"><span className="search-result-badge is-meal">식단</span><strong>{result.item.items.filter((food) => food.kind === "food" && food.name).map((food) => food.name).join(", ") || result.item.title || "메뉴 미입력"}</strong></span><span className="search-result-meta"><small>{formatDate(result.item.date)}</small><span className="search-result-badge">{result.item.mealType}</span></span></button></li> : <li key={`workout-${result.item.id}`}><button type="button" onClick={() => setHealthPreview({ kind: "workout", id: result.item.id })}><span className="search-result-title"><span className="search-result-badge is-workout">운동</span><strong>{result.item.title}</strong></span><span className="search-result-meta"><small>{formatDate(result.item.date)}</small><span className="search-result-badge">{result.item.status}</span></span></button></li>)}
      </ul>}
      {!searching && !searchError && submitted && !todos.length && !meals.length && !workouts.length && <p>검색 결과가 없습니다.</p>}
    </section>
  </Dialog>;
}

function TodoImportantToggle({ value, onChange }: { value: boolean; onChange: (value: boolean) => void }) {
  return <button type="button" className={"todo-important-toggle" + (value ? " is-on" : "")} aria-pressed={value} aria-label="중요" title="중요" onClick={() => onChange(!value)}>
    <TodoImportantIcon decorative />
  </button>;
}

function TodoEditor({ todo, tags, onSave, onClose, onDelete }: { todo: Todo; tags: Tag[]; onSave: (changes: Partial<Todo>) => void; onClose: () => void; onDelete?: () => boolean | void }) {
  const [title, setTitle] = useState(todo.title);
  const [tagIds, setTagIds] = useState(todo.tagIds);
  const [primaryTagId, setPrimaryTagId] = useState(todo.primaryTagId);
  const [important, setImportant] = useState(todo.important);
  const [date, setDate] = useState(todo.date ?? "");
  const [startTime, setStartTime] = useState(todo.startTime ?? "");
  const legacyEnd = todo.date && todo.startTime ? new Date(new Date(`${todo.date}T${todo.startTime}:00Z`).getTime() + (todo.durationMin ?? 30) * 60000).toISOString() : "";
  const initialEndDate = todo.endDate ?? (legacyEnd ? legacyEnd.slice(0, 10) : todo.date ?? "");
  const initialEndTime = todo.endTime ?? (legacyEnd ? legacyEnd.slice(11, 16) : "");
  const [endDate, setEndDate] = useState(initialEndDate);
  const [endTime, setEndTime] = useState(initialEndTime);
  const [dateError, setDateError] = useState("");
  const [memo, setMemo] = useState(todo.memo);
  const [memoMode, setMemoMode] = useState<"edit" | "preview">("edit");
  const save = (releaseTime = false) => {
    if (!releaseTime && ((endDate && (!date || endDate < date)) || Boolean(startTime) !== Boolean(endTime) || (startTime && (!date || ((endDate || date) === date && endTime <= startTime))))) {
      setDateError("종료일은 시작일 이후여야 하며, 시간은 시작과 종료를 모두 올바르게 입력해 주세요.");
      return;
    }
    onSave({
      title: title.trim() || todo.title,
      tagIds,
      primaryTagId,
      important,
      date: date || null,
      startTime: releaseTime || !startTime ? null : startTime,
      endDate: endDate || date || null,
      endTime: releaseTime || !endTime ? null : endTime,
      memo,
    });
    onClose();
  };

  return <Dialog isOpen aria-label="할일 수정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(94dvh, 920px)" padding={4}>
    <section className="editor-dialog-content">
      <header className="dialog-heading"><h2>할일 수정</h2></header>
      <form className="editor-form" onSubmit={(event) => { event.preventDefault(); save(); }}>
        <section className="todo-title-important-row"><TextInput label="제목" value={title} onChange={setTitle} /><TodoImportantToggle value={important} onChange={setImportant} /></section>
        <TodoTagPicker tags={tags} tagIds={tagIds} primaryTagId={primaryTagId} onChange={(ids, primary) => { setTagIds(ids); setPrimaryTagId(primary); }} />
        <section className="todo-date-time-row"><label className="planner-date-field"><span>시작일</span><input className="planner-date-control" type="date" value={date} onChange={(event) => { const value = event.currentTarget.value; if (!endDate || endDate === date) setEndDate(value); setDate(value); }} /></label><label className="planner-date-field"><span>시작 시간</span><input className="planner-date-control" type="time" value={startTime} onChange={(event) => setStartTime(event.currentTarget.value)} /></label></section>
        <section className="todo-date-time-row"><label className="planner-date-field"><span>종료일</span><input className="planner-date-control" type="date" value={endDate} onChange={(event) => setEndDate(event.currentTarget.value)} /></label><label className="planner-date-field"><span>종료 시간</span><input className="planner-date-control" type="time" value={endTime} onChange={(event) => setEndTime(event.currentTarget.value)} /></label></section>
        {dateError && <p role="alert">{dateError}</p>}
        <section className="todo-memo-editor"><header><strong>메모</strong><div className="todo-memo-mode" role="group" aria-label="메모 모드">
          <button type="button" className={memoMode === "edit" ? "is-selected" : ""} aria-pressed={memoMode === "edit"} onClick={() => setMemoMode("edit")}>편집</button>
          <button type="button" className={memoMode === "preview" ? "is-selected" : ""} aria-pressed={memoMode === "preview"} onClick={() => setMemoMode("preview")}>미리보기</button>
        </div></header>
          {memoMode === "edit" ? <TextArea label="메모" isLabelHidden value={memo} onChange={setMemo} rows={4} /> : <MarkdownPreview value={memo} />}
        </section>
        <footer className="dialog-actions">{onDelete && <Button label="삭제" type="button" variant="secondary" className="dialog-delete-action" onClick={() => { if (onDelete() !== false) onClose(); }} />}{todo.startTime && <Button label="시간 해제" type="button" variant="secondary" onClick={() => save(true)} />}<Button label="취소" type="button" variant="secondary" onClick={onClose} /><Button label="저장" type="submit" variant="primary" /></footer>
      </form>
    </section>
  </Dialog>;
}

function TodoComposer({ date, startTime = "", durationMin = 30, actions, tags, initialTodo, onClose }: { date: string; startTime?: string; durationMin?: number; actions: Actions; tags: Tag[]; initialTodo?: Todo; onClose: () => void }) {
  const [title, setTitle] = useState(initialTodo?.title ?? "");
  const [tagIds, setTagIds] = useState<string[]>(initialTodo?.tagIds ?? []);
  const [primaryTagId, setPrimaryTagId] = useState<string | null>(initialTodo?.primaryTagId ?? null);
  const [important, setImportant] = useState(initialTodo?.important ?? false);
  const [todoDate, setTodoDate] = useState(date);
  const [time, setTime] = useState(initialTodo?.startTime ?? startTime);
  const initialStartTime = initialTodo?.startTime ?? startTime;
  const initialEnd = date && initialStartTime ? new Date(new Date(`${date}T${initialStartTime}:00Z`).getTime() + (initialTodo?.durationMin ?? durationMin) * 60000).toISOString() : "";
  const [endDate, setEndDate] = useState(initialTodo?.endDate ?? (initialEnd ? initialEnd.slice(0, 10) : date));
  const [endTime, setEndTime] = useState(initialTodo?.endTime ?? (initialEnd ? initialEnd.slice(11, 16) : ""));
  const [dateError, setDateError] = useState("");
  const [memo, setMemo] = useState(initialTodo?.memo ?? "");
  const [busy, setBusy] = useState(false);

  return <Dialog isOpen aria-label={initialTodo ? "할일 복제" : "할일 추가"} onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(94dvh, 920px)" padding={4}>
    <section className="editor-dialog-content">
      <header className="dialog-heading"><h2>{initialTodo ? "할일 복제" : "할일 추가"}</h2></header>
      <form className="editor-form" onSubmit={async (event) => {
        event.preventDefault();
        const cleanTitle = title.trim();
        if (!cleanTitle || busy) return;
        if ((endDate && (!todoDate || endDate < todoDate)) || Boolean(time) !== Boolean(endTime) || (time && (!todoDate || ((endDate || todoDate) === todoDate && endTime <= time)))) {
          setDateError("종료일은 시작일 이후여야 하며, 시간은 시작과 종료를 모두 올바르게 입력해 주세요.");
          return;
        }
        setBusy(true);
        const added = await actions.addTodo({ title: cleanTitle, important, date: todoDate || null, endDate: endDate || todoDate || null, tagIds, primaryTagId, startTime: time || null, endTime: endTime || null, memo });
        setBusy(false);
        if (added) onClose();
      }}>
        <section className="todo-title-important-row"><TextInput label="제목" value={title} onChange={setTitle} placeholder="할 일을 입력하세요" /><CheckboxInput label="중요" value={important} onChange={setImportant} /></section>
        <TodoTagPicker tags={tags} tagIds={tagIds} primaryTagId={primaryTagId} onChange={(ids, primary) => { setTagIds(ids); setPrimaryTagId(primary); }} />
        <section className="todo-date-time-row"><label className="planner-date-field"><span>시작일</span><input className="planner-date-control" type="date" value={todoDate} onChange={(event) => { const value = event.currentTarget.value; if (!endDate || endDate === todoDate) setEndDate(value); setTodoDate(value); }} /></label><label className="planner-date-field"><span>시작 시간</span><input className="planner-date-control" type="time" value={time} onChange={(event) => setTime(event.currentTarget.value)} /></label></section>
        <section className="todo-date-time-row"><label className="planner-date-field"><span>종료일</span><input className="planner-date-control" type="date" value={endDate} onChange={(event) => setEndDate(event.currentTarget.value)} /></label><label className="planner-date-field"><span>종료 시간</span><input className="planner-date-control" type="time" value={endTime} onChange={(event) => setEndTime(event.currentTarget.value)} /></label></section>
        {dateError && <p role="alert">{dateError}</p>}
        <TextArea label="메모" value={memo} onChange={setMemo} rows={4} />
        <footer className="dialog-actions"><Button label="취소" type="button" variant="secondary" onClick={onClose} /><Button label="추가" type="submit" variant="primary" isLoading={busy} isDisabled={!title.trim() || busy} /></footer>
      </form>
    </section>
  </Dialog>;
}

function TodoCard({ todo, actions, tags, allowDrag = false, showDate = false, showTime = Boolean(todo.startTime), density = "comfortable", variant = "list", className = "", onTodoDragEnd }: { todo: Todo; actions: Actions; tags: Tag[]; allowDrag?: boolean; showDate?: boolean; showTime?: boolean; density?: "comfortable" | "compact"; variant?: "list" | "weekly"; className?: string; onTodoDragEnd?: (id: string) => void }) {
  const [editing, setEditing] = useState(false);
  const [viewing, setViewing] = useState(false);
  const canDrag = allowDrag && (!todo.endDate || todo.endDate === todo.date) && (variant === "weekly" || !todo.startTime) && window.matchMedia("(min-width: 801px)").matches;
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

  return <>
    <TimedTodoRow todo={todo} primaryTag={primaryTagFor(todo, tags)} density={density} variant={variant} showTime={showTime} showDate={showDate} className={(canDrag ? "is-list-draggable " : "") + className} draggable={canDrag} onToggleDone={(done) => actions.patchTodo(todo.id, { done })} onView={() => setViewing(true)} onDelete={() => actions.deleteTodo(todo.id)} onDragStart={onDragStart} onDragEnd={onDragEnd} />
    {viewing && <TodoDetail todo={todo} tags={tags} actions={actions} onClose={() => setViewing(false)} onEdit={() => { setViewing(false); setEditing(true); }} onDelete={() => actions.deleteTodo(todo.id)} onToggleDone={(done) => actions.patchTodo(todo.id, { done })} />}
    {editing && <TodoEditor todo={todo} tags={tags} onSave={(changes) => actions.patchTodo(todo.id, changes)} onClose={() => setEditing(false)} />}
  </>;
}

function TodoSection({ data, actions, date, includeTimed = false, onTodoDragEnd }: { data: PlannerState; actions: Actions; date: string; includeTimed?: boolean; onTodoDragEnd?: (id: string) => void }) {
  const [adding, setAdding] = useState(false);
  const [dropTarget, setDropTarget] = useState(false);
  const all = dayTodos(data, date);
  const untimed = all.filter((todo) => !todo.startTime || Boolean(todo.endDate && todo.endDate !== todo.date));
  const visible = includeTimed ? all : untimed;
  const tags = data.tags;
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

  return <Panel title="할일" className={"daily-todos " + (includeTimed ? "is-mobile-all " : "") + (dropTarget ? "is-drop-target" : "")} id="daily-todos" onAdd={() => setAdding(true)} onDragEnter={handleDragOver} onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
    <section className="todo-list">{visible.length ? visible.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} tags={tags} allowDrag={!todo.startTime} onTodoDragEnd={onTodoDragEnd} />) : all.length ? <p className="empty-copy">시간 지정 할일은 시간표에 표시됩니다.</p> : <button type="button" className="health-empty-slot" onClick={() => setAdding(true)}>+ 할일 추가</button>}</section>
    {adding && <TodoComposer date={date} actions={actions} tags={tags} onClose={() => setAdding(false)} />}
  </Panel>;
}

const HOUR_HEIGHT = 58;
const MOBILE_HOUR_HEIGHT = 42;
const DAY_START_MINUTES = 7 * 60;
const DAY_END_MINUTES = 24 * 60;
const MIN_TIMEBLOCK_HEIGHT = 56;
const LANE_MIN_HEIGHT = 28;

function snapQuarter(value: number) {
  return Math.round(value / 15) * 15;
}

function Timeline({ data, actions, date, dragDraft, setDragDraft }: { data: PlannerState; actions: Actions; date: string; dragDraft: DragDraft | null; setDragDraft: Dispatch<SetStateAction<DragDraft | null>> }) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [viewingId, setViewingId] = useState<string | null>(null);
  const [addingAt, setAddingAt] = useState<string | null>(null);
  const [isMobileTimeline, setIsMobileTimeline] = useState(() => window.matchMedia("(max-width: 800px)").matches);
  const [resizeDraft, setResizeDraft] = useState<{ id: string; durationMin: number } | null>(null);
  const trackRef = useRef<HTMLElement>(null);
  const dragOffset = useRef(0);
  const suppressTrackClick = useRef(false);
  const resizeRef = useRef<{ id: string; startY: number; durationMin: number; previewMin: number } | null>(null);
  const hourHeight = isMobileTimeline ? MOBILE_HOUR_HEIGHT : HOUR_HEIGHT;
  const tags = data.tags;

  useEffect(() => {
    const media = window.matchMedia("(max-width: 800px)");
    const sync = () => setIsMobileTimeline(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  const todos = useMemo(() => data.todos.filter((todo) => todo.date === date && todo.startTime && (!todo.endDate || todo.endDate === todo.date)).sort((a, b) => (a.startTime ?? "").localeCompare(b.startTime ?? "")), [data.todos, date]);
  const current = date === todayKst() ? nowKst() : null;
  const positioned = useMemo(() => {
    const sorted = todos.map((todo) => {
      const start = timeMinutes(todo.startTime ?? "09:00");
      const end = start + (todo.durationMin ?? 30);
      const clampedStart = Math.max(DAY_START_MINUTES, start);
      const clampedEnd = Math.min(DAY_END_MINUTES, end);
      const laneEnd = Math.min(DAY_END_MINUTES, Math.max(clampedEnd, clampedStart + Math.ceil((LANE_MIN_HEIGHT * 60) / hourHeight)));
      return { todo, start: clampedStart, end: clampedEnd, laneEnd };
    }).filter((item) => item.start < DAY_END_MINUTES && item.end > DAY_START_MINUTES && item.end > item.start).sort((a, b) => a.start - b.start || b.laneEnd - a.laneEnd);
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
      groupEnd = Math.max(groupEnd, item.laneEnd);
    }
    if (group.length) groups.push(group);
    return groups.flatMap((overlapGroup) => {
      const columnEnds: number[] = [];
      const assigned = overlapGroup.map((item) => {
        let column = columnEnds.findIndex((end) => end <= item.start);
        if (column < 0) {
          column = columnEnds.length;
          columnEnds.push(item.laneEnd);
        } else columnEnds[column] = item.laneEnd;
        return { ...item, column };
      });
      const columnCount = columnEnds.length;
      return assigned.map(({ todo, start, end, column }) => {
        const top = ((start - DAY_START_MINUTES) / 60) * hourHeight;
        const remainingHeight = hourHeight * 17 - top;
        const durationHeight = ((end - start) / 60) * hourHeight;
        const endsAtDayEnd = end === DAY_END_MINUTES;
        const height = Math.min(remainingHeight, endsAtDayEnd ? durationHeight : Math.max(MIN_TIMEBLOCK_HEIGHT, durationHeight));
        return { todo, style: { top: top + "px", height: height + "px", minHeight: (endsAtDayEnd ? height : MIN_TIMEBLOCK_HEIGHT) + "px", left: "calc(" + ((column * 100) / columnCount) + "% + 2px)", width: "calc(" + (100 / columnCount) + "% - 4px)" } as CSSProperties };
      });
    });
  }, [todos, hourHeight]);

  const currentMinute = current ? timeMinutes(current) : DAY_START_MINUTES;
  const currentTop = ((Math.max(DAY_START_MINUTES, Math.min(DAY_END_MINUTES, currentMinute)) - DAY_START_MINUTES) / 60) * hourHeight;
  const editing = todos.find((todo) => todo.id === editingId) ?? null;
  const offHours = todos.filter((todo) => timeMinutes(todo.startTime ?? "09:00") < DAY_START_MINUTES || timeMinutes(todo.startTime ?? "09:00") >= DAY_END_MINUTES || timeMinutes(todo.startTime ?? "09:00") + (todo.durationMin ?? 30) > DAY_END_MINUTES);
  const dragPreviewTodo = dragDraft ? data.todos.find((todo) => todo.id === dragDraft.id && todo.date === date && !todo.startTime) ?? null : null;
  const dragPreviewTop = dragDraft ? ((dragDraft.startMin - DAY_START_MINUTES) / 60) * hourHeight : 0;
  const dragPreviewEndsAtDayEnd = Boolean(dragDraft && dragDraft.startMin + dragDraft.durationMin >= DAY_END_MINUTES);
  const dragPreviewDurationHeight = dragDraft ? (Math.min(DAY_END_MINUTES, dragDraft.startMin + dragDraft.durationMin) - Math.max(DAY_START_MINUTES, dragDraft.startMin)) / 60 * hourHeight : 0;
  const dragPreviewHeight = dragDraft ? Math.min(hourHeight * 17 - dragPreviewTop, dragPreviewEndsAtDayEnd ? dragPreviewDurationHeight : Math.max(MIN_TIMEBLOCK_HEIGHT, dragPreviewDurationHeight)) : 0;
  const dragPreviewStyle: CSSProperties = {
    top: dragPreviewTop + "px",
    height: dragPreviewHeight + "px",
    minHeight: (dragPreviewEndsAtDayEnd ? dragPreviewHeight : MIN_TIMEBLOCK_HEIGHT) + "px",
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
    if (event.target instanceof Element && event.target.closest(".timed-todo-row.is-timeline")) return;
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

  return <Panel title="시간표" className="timeline-panel" id="daily-schedule">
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
          const startMinute = timeMinutes(todo.startTime ?? "09:00");
          const top = ((Math.max(DAY_START_MINUTES, startMinute) - DAY_START_MINUTES) / 60) * hourHeight;
          const remainingHeight = Math.max(0, hourHeight * 17 - top);
          const visibleDurationHeight = (Math.min(DAY_END_MINUTES, startMinute + durationMin) - Math.max(DAY_START_MINUTES, startMinute)) / 60 * hourHeight;
          const endsAtDayEnd = startMinute + durationMin >= DAY_END_MINUTES;
          const naturalHeight = Math.min(remainingHeight, endsAtDayEnd ? visibleDurationHeight : Math.max(MIN_TIMEBLOCK_HEIGHT, visibleDurationHeight));
          const blockStyle = { ...style, height: naturalHeight + "px", minHeight: (endsAtDayEnd ? naturalHeight : MIN_TIMEBLOCK_HEIGHT) + "px" };
          const previewStart = isDragging ? dragDraft.startMin : null;
          const previewDuration = isDragging ? dragDraft.durationMin : durationMin;
          const previewTop = previewStart == null ? 0 : ((previewStart - DAY_START_MINUTES) / 60) * hourHeight;
          const previewEndsAtDayEnd = previewStart != null && previewStart + previewDuration >= DAY_END_MINUTES;
          const previewDurationHeight = previewStart == null ? 0 : (Math.min(DAY_END_MINUTES, previewStart + previewDuration) - Math.max(DAY_START_MINUTES, previewStart)) / 60 * hourHeight;
          const previewStyle = {
            top: previewTop + "px",
            height: Math.min(hourHeight * 17 - previewTop, previewEndsAtDayEnd ? previewDurationHeight : Math.max(MIN_TIMEBLOCK_HEIGHT, previewDurationHeight)) + "px",
            minHeight: (previewEndsAtDayEnd ? Math.min(hourHeight * 17 - previewTop, previewDurationHeight) : MIN_TIMEBLOCK_HEIGHT) + "px",
            left: style.left,
            width: style.width,
          } as CSSProperties;
          return <Fragment key={todo.id}>
            <TimedTodoRow
              todo={todo}
              primaryTag={primaryTagFor(todo, tags)}
              density="compact"
              variant="timeline"
              showTime
              timeLabel={timeRange(todo)}
              className={(isDragging ? "is-drag-origin " : "") + (resizeDraft?.id === todo.id ? "is-resizing" : "")}
              style={blockStyle}
              ariaHidden={isDragging}
              draggable={!isMobileTimeline}
              onDragStart={(event) => { if (event.target instanceof Element && event.target.closest(".timed-todo-resize")) { event.preventDefault(); return; } draggingTodoId = todo.id; event.dataTransfer.setData("text/plain", todo.id); setTransparentDragImage(event.dataTransfer); event.dataTransfer.effectAllowed = "move"; dragOffset.current = event.clientY - event.currentTarget.getBoundingClientRect().top; }}
              onDragEnd={() => { if (draggingTodoId === todo.id) draggingTodoId = null; setDragDraft((currentDraft) => currentDraft?.id === todo.id ? null : currentDraft); }}
              onClick={() => { if (!dragDraft && !suppressTrackClick.current) setViewingId(todo.id); }}
              onToggleDone={(done) => actions.patchTodo(todo.id, { done })}
              onView={() => setViewingId(todo.id)}
              onDelete={() => actions.deleteTodo(todo.id)}
              onResizePointerDown={!isMobileTimeline ? (event) => beginResize(event, todo) : undefined}
            />
            {isDragging && previewStart != null && <TimedTodoRow todo={todo} primaryTag={primaryTagFor(todo, tags)} density="compact" variant="timeline" showTime timeLabel={minutesToTime(previewStart) + "–" + minutesToTime(previewStart + previewDuration)} className="is-dragging is-drag-preview" style={previewStyle} ariaHidden />}
          </Fragment>;
        })}
        {dragPreviewTodo && dragDraft && <TimedTodoRow todo={dragPreviewTodo} primaryTag={primaryTagFor(dragPreviewTodo, tags)} density="compact" variant="timeline" showTime timeLabel={minutesToTime(dragDraft.startMin) + "–" + minutesToTime(dragDraft.startMin + dragDraft.durationMin)} className="is-drag-preview" style={dragPreviewStyle} ariaHidden />}
      </section>
      {current && <p className="current-time-line" style={{ top: currentTop + "px" }} aria-hidden="true"><span className="current-time-badge">{current}</span><span className="current-time-rule" /></p>}
    </section>
    {viewingId && data.todos.find((todo) => todo.id === viewingId) && <TodoDetail todo={data.todos.find((todo) => todo.id === viewingId)!} tags={tags} actions={actions} onClose={() => setViewingId(null)} onEdit={() => { setEditingId(viewingId); setViewingId(null); }} onDelete={() => actions.deleteTodo(viewingId)} onToggleDone={(done) => actions.patchTodo(viewingId, { done })} />}
    {editing && <TodoEditor todo={editing} tags={tags} onSave={(changes) => actions.patchTodo(editing.id, changes)} onClose={() => setEditingId(null)} onDelete={() => actions.deleteTodo(editing.id)} />}
    {offHours.length > 0 && <section className="off-hours"><h3>시간표 바깥 할일</h3><section className="todo-list">{offHours.map((todo) => <TimedTodoRow key={todo.id} todo={todo} primaryTag={primaryTagFor(todo, tags)} variant="list" showTime onToggleDone={(done) => actions.patchTodo(todo.id, { done })} onView={() => setViewingId(todo.id)} onDelete={() => actions.deleteTodo(todo.id)} />)}</section></section>}
    {addingAt && <TodoComposer date={date} startTime={addingAt} durationMin={30} actions={actions} tags={tags} onClose={() => setAddingAt(null)} />}
  </Panel>;
}

type HealthKind = "meal" | "workout" | "inbody";
const mealTypes: Meal["mealType"][] = ["아침", "점심", "저녁", "간식"];
const workoutStatuses: Workout["status"][] = ["예정", "완료", "스킵"];

function HealthRecordEditor({ date, initialKind, record, duplicate = false, actions, onClose }: { date: string; initialKind: HealthKind; record?: HealthRecord; duplicate?: boolean; actions: Actions; onClose: () => void }) {
  const kind = initialKind;
  const [recordDate, setRecordDate] = useState(record?.date ?? date);
  const [time, setTime] = useState(record?.time ?? "");
  const [title, setTitle] = useState(record?.title ?? "");
  const [content, setContent] = useState(record?.content ?? "");
  const [comment, setComment] = useState(record?.comment ?? "");
  const [photos, setPhotos] = useState<HealthPhoto[]>(record?.photos ?? []);
  const mealRecord = record as Meal | undefined;
  const [mealType, setMealType] = useState<Meal["mealType"]>(mealRecord?.mealType ?? "아침");
  const [mealItems, setMealItems] = useState<MealItem[]>(() => mealRecord?.items?.filter((item) => item.kind === "food").map((item) => duplicate ? { ...item, id: newMealItemId() } : item) ?? [{ id: record && !duplicate ? `${record.id}:food:1` : newMealItemId(), name: record?.title ?? "", kcal: mealRecord?.kcal ?? null, kind: "food" }]);
  const adjustment = mealRecord?.items?.find((item) => item.kind === "adjustment");
  const [otherKcal, setOtherKcal] = useState(adjustment?.kcal == null ? "" : String(adjustment.kcal));
  const [otherKcalId] = useState(!duplicate && adjustment ? adjustment.id : newMealItemId());
  const [status, setStatus] = useState<Workout["status"]>((record as Workout | undefined)?.status ?? "예정");
  const [workoutKind, setWorkoutKind] = useState<Workout["workoutKind"]>((record as Workout | undefined)?.workoutKind ?? "와드");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);

  const uploadPhotos = async (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (!files.length) return;
    setUploading(true);
    const uploaded = await Promise.all(files.map((file) => actions.uploadHealthPhoto(file)));
    setPhotos((current) => [...current, ...uploaded.filter((photo): photo is HealthPhoto => Boolean(photo))]);
    setUploading(false);
  };

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    const parsedOtherKcal = otherKcal.trim() ? Number(otherKcal) : null;
    const foodItems = mealItems.map((item) => ({ ...item, name: item.name?.trim() ?? "" }));
    if (kind === "meal" && (!foodItems.length || foodItems.some((item) => !item.name || (item.kcal !== null && (!Number.isInteger(item.kcal) || item.kcal < 0 || item.kcal > 5000))) || (parsedOtherKcal !== null && (!Number.isInteger(parsedOtherKcal) || parsedOtherKcal < 0 || parsedOtherKcal > 5000)))) return;
    setBusy(true);
    const common = {
      date: recordDate,
      time: time || null,
      title: kind === "meal" ? foodItems.map((item) => item.name).join(", ") || "식단" : title.trim(),
      content,
      comment,
      photos,
      externalId: duplicate ? null : record?.externalId ?? null,
      source: duplicate ? "ui" : record?.source ?? "ui",
    };
    let saved: HealthRecord | null;
    if (kind === "meal") {
      const items = [...foodItems, ...(parsedOtherKcal === null ? [] : [{ id: otherKcalId, name: null, kcal: parsedOtherKcal, kind: "adjustment" as const }])];
      const knownKcal = items.flatMap((item) => item.kcal === null ? [] : [item.kcal]);
      const fields: Partial<Meal> = { ...common, mealType, items, kcal: knownKcal.length ? knownKcal.reduce((sum, value) => sum + value, 0) : null };
      saved = record && !duplicate ? await actions.patchMeal(record.id, fields) : await actions.addMeal(fields);
    } else if (kind === "workout") {
      const fields: Partial<Workout> = { ...common, status, workoutKind };
      saved = record && !duplicate ? await actions.patchWorkout(record.id, fields) : await actions.addWorkout(fields);
    } else {
      const fields: Partial<InBody> = { ...common, metrics: (record as InBody | undefined)?.metrics ?? null };
      saved = record ? await actions.patchInBody(record.id, fields) : await actions.addInBody(fields);
    }
    setBusy(false);
    if (saved) onClose();
  };

  return <Dialog isOpen aria-label="건강 기록 편집" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content">
      <header className="dialog-heading"><h2>{duplicate ? "건강 기록 복제" : record ? "건강 기록 수정" : "건강 기록 추가"}</h2></header>
      <form className="editor-form health-editor-form" onSubmit={(event) => void save(event)}>
        <section className="health-editor-grid">
          <section className="health-date-time-field"><section><label htmlFor="health-record-date">날짜</label><Button label="오늘" size="sm" variant="secondary" type="button" onClick={() => setRecordDate(todayKst())} /></section><input id="health-record-date" className="planner-date-control" type="date" value={recordDate} required onChange={(event) => setRecordDate(event.currentTarget.value)} /></section>
          <section className="health-date-time-field"><section><label htmlFor="health-record-time">시간</label><Button label="지금" size="sm" variant="secondary" type="button" onClick={() => setTime(nowKst())} /></section><input id="health-record-time" className="planner-date-control" type="time" value={time} onChange={(event) => setTime(event.currentTarget.value)} /></section>
        </section>
        {kind === "meal" && <>
          <label className="planner-date-field">구분<select className="planner-date-control" value={mealType} onChange={(event) => setMealType(event.currentTarget.value as Meal["mealType"])}>{mealTypes.map((value) => <option key={value}>{value}</option>)}</select></label>
          <section className="meal-item-editor"><header><strong>메뉴</strong><Button label="+ 메뉴" size="sm" variant="secondary" type="button" onClick={() => setMealItems((items) => [...items, { id: newMealItemId(), name: "", kcal: null, kind: "food" }])} /></header>
            <ul>{mealItems.map((item, index) => <li key={item.id}>
              <label className="planner-date-field"><span>음식 {index + 1}</span><input className="planner-date-control" value={item.name ?? ""} onChange={(event) => { const name = event.currentTarget.value; setMealItems((items) => items.map((entry) => entry.id === item.id ? { ...entry, name } : entry)); }} placeholder="예: 삶은 달걀" /></label>
              <label className="planner-date-field"><span>kcal</span><input className="planner-date-control" type="number" min={0} max={5000} step={1} value={item.kcal ?? ""} onChange={(event) => { const value = event.currentTarget.value; setMealItems((items) => items.map((entry) => entry.id === item.id ? { ...entry, kcal: value === "" ? null : Number(value) } : entry)); }} placeholder="모르면 비워두기" /></label>
              {mealItems.length > 1 && <Button label={`음식 ${index + 1} 삭제`} size="sm" variant="secondary" type="button" onClick={() => { if (window.confirm("삭제하시겠습니까?")) setMealItems((items) => items.filter((entry) => entry.id !== item.id)); }} />}
            </li>)}</ul>
            <label className="planner-date-field"><span>기타 kcal · 합계 보정</span><input className="planner-date-control" type="number" min={0} max={5000} step={1} value={otherKcal} onChange={(event) => setOtherKcal(event.currentTarget.value)} placeholder="메뉴로 표시하지 않을 kcal" /></label>
          </section>
        </>}
        {kind === "workout" && <section className="health-editor-grid">
          <label className="planner-date-field">상태<select className="planner-date-control" value={status} onChange={(event) => setStatus(event.currentTarget.value as Workout["status"])}>{workoutStatuses.map((value) => <option key={value}>{value}</option>)}</select></label>
          <label className="planner-date-field">운동 종류<select className="planner-date-control" value={workoutKind} onChange={(event) => setWorkoutKind(event.currentTarget.value as Workout["workoutKind"])}><option>와드</option><option>농구</option><option>기타</option></select></label>
        </section>}
        {kind !== "meal" && <><TextInput label={kind === "workout" ? "운동명" : "제목"} value={title} onChange={setTitle} isRequired /><TextArea label={kind === "workout" ? "운동 내용" : "내용"} value={content} onChange={setContent} rows={kind === "workout" ? 4 : 3} /><TextArea label="코멘트" value={comment} onChange={setComment} rows={kind === "workout" ? 4 : 2} /></>}
        <section className="health-photo-field">
          <label className="health-upload-control">사진 추가<input aria-label="사진 업로드" type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={(event) => void uploadPhotos(event)} /></label>
          {uploading && <small>사진 업로드 중</small>}
          {photos.length > 0 && <ul className="health-photo-list">{photos.map((photo) => <li key={photo.id}><img src={photo.url} alt={photo.name} /><small>{photo.name}</small></li>)}</ul>}
        </section>
        <footer className="dialog-actions"><Button label="취소" type="button" variant="secondary" onClick={onClose} /><Button label="저장" type="submit" variant="primary" isDisabled={busy || uploading || (kind === "meal" ? !mealItems.length || mealItems.some((item) => !item.name?.trim()) : !title.trim())} /></footer>
      </form>
    </section>
  </Dialog>;
}

function HealthIconButton({ label, kind, onClick }: { label: string; kind: "edit" | "delete"; onClick: () => void }) {
  return <button type="button" className="health-icon-button" aria-label={label} onClick={onClick}>
    {kind === "edit" ? <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.8 4.3 4.3-.8L20 7.5 16.5 4 4 16.5Z" /><path d="m14.8 5.7 3.5 3.5" /></svg> : <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3m3 0-.8 13H6.8L6 7m4 4v5m4-5v5" /></svg>}
  </button>;
}

function HealthDetail({ kind, record, actions, onClose, onEdit }: ({ kind: "meal"; record: Meal } | { kind: "workout"; record: Workout }) & { actions: Actions; onClose: () => void; onEdit: (duplicate?: boolean) => void }) {
  if (kind === "meal") return <Dialog isOpen aria-label="식사 상세" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content health-meal-detail">
      <header className="dialog-heading health-detail-heading"><h2>식사 상세</h2><section className="health-detail-actions"><Button label="복제" variant="secondary" onClick={() => onEdit(true)} /><Button label="수정" variant="secondary" onClick={() => onEdit()} /><Button label="삭제" variant="secondary" onClick={async () => { if (await actions.deleteMeal(record.id)) onClose(); }} /></section></header>
      <p>{[formatDate(record.date), record.time, record.mealType].filter(Boolean).join(" · ")}</p>
      <ul>{record.items.map((item) => <li key={item.id}><span>{item.kind === "adjustment" ? "기타 kcal · 합계 보정" : item.name || "메뉴 미입력"}</span><span>{item.kcal == null ? "열량 미확인" : `${item.kcal.toLocaleString("ko-KR")} kcal`}</span></li>)}</ul>
      <strong>합계 {record.kcal == null ? "—" : `${record.kcal.toLocaleString("ko-KR")} kcal`}</strong>
      {record.content && <p>{record.content}</p>}{record.comment && <p>{record.comment}</p>}
      {record.photos.length > 0 && <ul className="health-photo-list">{record.photos.map((photo) => <li key={photo.id}><img src={photo.url} alt={photo.name} /><small>{photo.name}</small></li>)}</ul>}
    </section>
  </Dialog>;
  return <Dialog isOpen aria-label="운동 내용 미리보기" onOpenChange={(open) => { if (!open) onClose(); }} width="min(42rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4}>
    <section className="editor-dialog-content todo-memo-dialog-content">
      <header className="dialog-heading health-detail-heading"><h2>{record.title}</h2><section className="health-detail-actions"><Button label="복제" variant="secondary" onClick={() => onEdit(true)} /><Button label="수정" variant="secondary" onClick={() => onEdit()} /><Button label="삭제" variant="secondary" onClick={async () => { if (await actions.deleteWorkout(record.id)) onClose(); }} /></section></header>
      <p>{[formatDate(record.date), record.time, record.workoutKind, record.status].filter(Boolean).join(" · ")}</p>
      {record.content ? <p className="health-workout-preview-content">{record.content}</p> : <p className="empty-copy">운동 내용이 없습니다.</p>}
      {record.comment && <p className="health-workout-preview-content">{record.comment}</p>}
      {record.photos.length > 0 && <ul className="health-photo-list">{record.photos.map((photo) => <li key={photo.id}><img src={photo.url} alt={photo.name} /><small>{photo.name}</small></li>)}</ul>}
    </section>
  </Dialog>;
}

function HealthSection({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  const [editor, setEditor] = useState<{ kind: HealthKind; record?: HealthRecord; duplicate?: boolean } | null>(null);
  const [previewMeal, setPreviewMeal] = useState<Meal | null>(null);
  const [previewWorkout, setPreviewWorkout] = useState<Workout | null>(null);
  const [choosingRecordKind, setChoosingRecordKind] = useState(false);
  const meals = data.meals.filter((meal) => meal.date === date);
  const workouts = data.workouts.filter((workout) => workout.date === date).sort((a, b) => (a.time ?? "").localeCompare(b.time ?? ""));
  const inbody = data.inbody.filter((record) => record.date === date);
  const totalKcal = meals.reduce((sum, meal) => sum + (meal.kcal ?? 0), 0);
  const baseline = data.prefs.kcalBaseline ?? 2200;
  const scaleMax = Math.max(totalKcal, baseline * 1.25);
  const intakePosition = Math.min(100, (totalKcal / scaleMax) * 100);
  const targetPosition = Math.min(100, (baseline / scaleMax) * 100);

  return <>
    <Panel title="오늘 건강" className="health-panel" id="daily-health" addLabel="+ 기록" onAdd={() => setChoosingRecordKind(true)}>
      <section className="health-kcal-summary"><strong>{totalKcal.toLocaleString("ko-KR")}</strong><small>/ {baseline.toLocaleString("ko-KR")} kcal</small><small className={totalKcal > baseline ? "health-kcal-over" : "health-kcal-remaining"}>{totalKcal > baseline ? `+${(totalKcal - baseline).toLocaleString("ko-KR")} 초과` : `남은 ${(baseline - totalKcal).toLocaleString("ko-KR")}`}</small></section>
      <section className={`health-progress${totalKcal > baseline ? " is-over" : ""}`} role="meter" aria-label="오늘 섭취 kcal" aria-valuemin={0} aria-valuemax={scaleMax} aria-valuenow={totalKcal} aria-valuetext={`${totalKcal} kcal, 목표 ${baseline} kcal`}><section className="health-progress-fill" style={{ width: `${intakePosition}%` }} /><span className="health-kcal-target" style={{ left: `${targetPosition}%` }} aria-hidden="true">🔥</span></section>
      <ul className="health-meal-grid">{mealTypes.map((mealType) => {
        const entries = meals.filter((meal) => meal.mealType === mealType).sort((a, b) => (a.time ?? "").localeCompare(b.time ?? ""));
        return <li className="health-meal-slot" key={mealType}>
          <header className="health-meal-heading"><h3>{mealType}{entries.length > 1 ? ` ×${entries.length}` : ""}</h3></header>
          {entries.length ? <ul className="health-entry-list">{entries.map((meal) => <li key={meal.id}>
            <button type="button" className="health-meal-card health-entry-copy" onClick={() => setPreviewMeal(meal)}>{meal.time && <small>{meal.time}</small>}<strong>{meal.items.filter((item) => item.kind === "food" && item.name).map((item) => item.name).join(", ") || "메뉴 미입력"}</strong><small className="health-entry-kcal">{meal.kcal == null ? "—" : `${meal.kcal.toLocaleString("ko-KR")} kcal`}</small></button>
          </li>)}</ul> : <button type="button" className="health-empty-slot" onClick={() => setEditor({ kind: "meal" })}>+ 기록</button>}
        </li>;
      })}
        <li className="health-meal-slot health-workout-slot">
          <header className="health-meal-heading"><h3>운동{workouts.length > 1 ? ` ×${workouts.length}` : ""}</h3></header>
          {workouts.length > 0 && <ul className="health-workout-list">{workouts.map((workout) => <li className={`health-workout-row${workout.status === "스킵" ? " is-skipped" : ""}`} key={workout.id}>
          <button type="button" className="health-meal-card health-workout-copy health-workout-card" onClick={() => setPreviewWorkout(workout)}><strong>{workout.title}</strong><small>{[workout.time, workout.workoutKind].filter(Boolean).join(" · ")}</small>{workout.content && <small className="health-workout-detail">{workout.content}</small>}</button>
          <section className="health-status-control" aria-label={`${workout.title} 상태`}>
            {workoutStatuses.map((status) => <button type="button" key={status} aria-pressed={workout.status === status} className={workout.status === status ? "is-selected" : ""} onClick={() => void actions.patchWorkout(workout.id, { status })}>{status}</button>)}
          </section>
          </li>)}</ul>}
          <button type="button" className="health-empty-slot" onClick={() => setEditor({ kind: "workout" })}>+ 기록</button>
        </li>
      </ul>
      {inbody.length > 0 && <section className="health-inbody-section">
        <header className="health-subheading"><h3>인바디</h3></header>
        <ul className="health-entry-list">{inbody.map((record) => <li className="health-entry-row" key={record.id}>
          <section className="health-entry-copy"><strong>{record.title}</strong>{record.content && <small>{record.content}</small>}</section>
          <section className="health-entry-actions"><HealthIconButton label={`${record.title} 수정`} kind="edit" onClick={() => setEditor({ kind: "inbody", record })} /><HealthIconButton label={`${record.title} 삭제`} kind="delete" onClick={() => void actions.deleteInBody(record.id)} /></section>
        </li>)}</ul>
      </section>}
    </Panel>
    {choosingRecordKind && <Dialog isOpen aria-label="건강 기록 종류 선택" onOpenChange={(open) => { if (!open) setChoosingRecordKind(false); }} width="min(24rem, calc(100vw - 2rem))" padding={4}>
      <section className="editor-dialog-content health-record-kind-dialog">
        <header className="dialog-heading"><h2>기록 추가</h2></header>
        <section className="health-record-kind-options"><Button label="식단 기록" variant="secondary" onClick={() => { setChoosingRecordKind(false); setEditor({ kind: "meal" }); }} /><Button label="운동 기록" variant="secondary" onClick={() => { setChoosingRecordKind(false); setEditor({ kind: "workout" }); }} /></section>
        <footer className="dialog-actions"><Button label="취소" variant="secondary" onClick={() => setChoosingRecordKind(false)} /></footer>
      </section>
    </Dialog>}
    {previewMeal && <HealthDetail kind="meal" record={previewMeal} actions={actions} onClose={() => setPreviewMeal(null)} onEdit={(duplicate) => { setEditor({ kind: "meal", record: previewMeal, duplicate }); setPreviewMeal(null); }} />}
    {previewWorkout && <HealthDetail kind="workout" record={previewWorkout} actions={actions} onClose={() => setPreviewWorkout(null)} onEdit={(duplicate) => { setEditor({ kind: "workout", record: previewWorkout, duplicate }); setPreviewWorkout(null); }} />}
    {editor && <HealthRecordEditor date={date} initialKind={editor.kind} record={editor.record} duplicate={editor.duplicate} actions={actions} onClose={() => setEditor(null)} />}
  </>;
}

function HealthMarkers({ data, date }: { data: PlannerState; date: string }) {
  const meals = data.meals.filter((meal) => meal.date === date);
  const kcal = meals.reduce((sum, meal) => sum + (meal.kcal ?? 0), 0);
  const workouts = data.workouts.filter((workout) => workout.date === date);
  const done = workouts.filter((workout) => workout.status === "완료").length;
  const planned = workouts.filter((workout) => workout.status === "예정").length;
  const hasInBody = data.inbody.some((record) => record.date === date);
  const labels = [
    meals.length ? `식단 ${meals.length}건, ${kcal.toLocaleString("ko-KR")} kcal` : "",
    done ? `운동 완료 ${done}건` : "",
    planned ? `운동 예정 ${planned}건` : "",
    hasInBody ? "인바디 기록" : "",
  ].filter(Boolean);
  if (!labels.length) return null;
  return <i className="health-day-markers" aria-label={labels.join(", ")}>
    {meals.length > 0 && <i className={`health-marker is-meal${kcal > (data.prefs.kcalBaseline ?? 2200) ? " is-over" : ""}`} aria-hidden="true" title={`식단 ${kcal.toLocaleString("ko-KR")} kcal`} />}
    {done > 0 && <i className="health-marker is-workout-done" aria-hidden="true" title="운동 완료" />}
    {planned > 0 && <i className="health-marker is-workout-planned" aria-hidden="true" title="운동 예정" />}
    {hasInBody && <i className="health-marker is-inbody" aria-hidden="true" title="인바디" />}
  </i>;
}

function RoutineChecklist({ data, actions, date, title = "오늘 루틴" }: { data: PlannerState; actions: Actions; date: string; title?: string }) {
  return <Panel title={title} className="routine-panel" id="daily-routines">
    {data.routines.length ? <ul className="routine-list">{data.routines.map((routine) => <li className={`timed-todo-row is-comfortable${data.routineLogs[date]?.[routine.id] ? " is-done" : ""}`} key={routine.id}>
      <strong className="timed-todo-main timed-todo-title">{routine.name}</strong>
      <CheckboxInput label={routine.name + " 완료"} isLabelHidden className="timed-todo-checkbox" size="sm" value={Boolean(data.routineLogs[date]?.[routine.id])} onChange={() => actions.toggleRoutine(routine.id, date)} />
    </li>)}</ul> : <p className="empty-copy">등록된 루틴이 없습니다.</p>}
  </Panel>;
}

function DiaryNotes({ entries, date, actions }: { entries: DiaryEntry[]; date: string; actions: Actions }) {
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");
  const saveEntries = (next: DiaryEntry[]) => actions.saveDiary(date, next);
  const addEntry = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = draft.trim();
    if (!text) return;
    const stamp = timestampKst();
    saveEntries([...entries, { id: `diary_${date.replaceAll("-", "")}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`, text, createdAt: stamp, updatedAt: stamp }]);
    setDraft("");
    setAdding(false);
  };
  const saveEdit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = editingText.trim();
    if (!editingId || !text) return;
    const updatedAt = timestampKst();
    saveEntries(entries.map((entry) => entry.id === editingId ? { ...entry, text, updatedAt } : entry));
    setEditingId(null);
    setEditingText("");
  };

  return <section className="diary-notes">
    {entries.length ? <ul className="diary-note-list">{entries.map((entry) => <li className="diary-note" key={entry.id}>
      {editingId === entry.id ? <form className="diary-note-form" onSubmit={saveEdit}>
        <TextArea label="메모 수정" value={editingText} onChange={setEditingText} rows={3} />
        <section className="diary-note-actions"><Button label="취소" type="button" variant="secondary" onClick={() => setEditingId(null)} /><Button label="저장" type="submit" variant="primary" isDisabled={!editingText.trim()} /></section>
      </form> : <>
        <MarkdownPreview value={entry.text} />
        <section className="diary-note-actions"><Button label="수정" size="sm" variant="secondary" onClick={() => { setEditingId(entry.id); setEditingText(entry.text); }} /><Button label="삭제" size="sm" variant="secondary" onClick={() => { if (window.confirm("삭제하시겠습니까?")) saveEntries(entries.filter((item) => item.id !== entry.id)); }} /></section>
      </>}
    </li>)}</ul> : <p className="empty-copy">아직 메모가 없습니다.</p>}
    {adding ? <form className="diary-note-form" onSubmit={addEntry}>
      <TextArea label="새 메모" value={draft} onChange={setDraft} rows={3} placeholder="이날의 생각을 남겨보세요." />
      <section className="diary-note-actions"><Button label="취소" type="button" variant="secondary" onClick={() => { setAdding(false); setDraft(""); }} /><Button label="추가" type="submit" variant="primary" isDisabled={!draft.trim()} /></section>
    </form> : <Button label="+ 메모 추가" variant="secondary" onClick={() => setAdding(true)} />}
  </section>;
}

function Diary({ data, actions, date }: { data: PlannerState; actions: Actions; date: string }) {
  return <Panel title="자유일기" id="daily-diary">
    <DiaryNotes key={date} entries={data.diaries[date] ?? []} date={date} actions={actions} />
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
    <h1 className="visually-hidden">일간 · {formatDate(date, true)}</h1>
    <nav className="mobile-daily-toggle" aria-label="일간 보기">
      <button type="button" className={mobileMode === "list" ? "is-selected" : ""} aria-pressed={mobileMode === "list"} onClick={() => setMobileMode("list")}>목록</button>
      <button type="button" className={mobileMode === "timeline" ? "is-selected" : ""} aria-pressed={mobileMode === "timeline"} onClick={() => setMobileMode("timeline")}>시간표</button>
    </nav>
    <nav className="daily-jump-bar" aria-label="할일 · 건강 · 루틴 · 일기">
      <button type="button" aria-controls="daily-todos" onClick={() => jumpTo("daily-todos")}>할일</button>
      <button type="button" aria-controls="daily-health" onClick={() => jumpTo("daily-health")}>건강</button>
      <button type="button" aria-controls="daily-routines" onClick={() => jumpTo("daily-routines")}>루틴</button>
      <button type="button" aria-controls="daily-diary" onClick={() => jumpTo("daily-diary")}>일기</button>
    </nav>
    <section className={"daily-grid daily-mobile-" + mobileMode}>
      <Timeline data={data} actions={actions} date={date} dragDraft={dragDraft} setDragDraft={setDragDraft} />
      <section className="daily-side">
        <section className="daily-middle">
          <TodoSection data={data} actions={actions} date={date} includeTimed={isMobile && mobileMode === "list"} onTodoDragEnd={clearDragDraft} />
          <RoutineChecklist data={data} actions={actions} date={date} />
        </section>
        <section className="daily-right">
          <HealthSection data={data} actions={actions} date={date} />
          <Diary data={data} actions={actions} date={date} />
        </section>
      </section>
    </section>
  </section>;
}

function dayTodos(data: PlannerState, date: string) {
  return sortTodos(data.todos.filter((todo) => Boolean(todo.date && todo.date <= date && (todo.endDate ?? todo.date) >= date && !(todo.startTime && todo.endDate === date && todo.endDate !== todo.date && todo.endTime === "00:00"))));
}

function RoutineGrid({ data, actions, dates, title, eyebrow = dates.length + "일 기록" }: { data: PlannerState; actions: Actions; dates: string[]; title: string; eyebrow?: string }) {
  return <Panel title={title} eyebrow={eyebrow} className="routine-grid-panel">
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
  const tags = data.tags;
  const [dropTarget, setDropTarget] = useState<string | null>(null);
  const [composerDate, setComposerDate] = useState<string | null>(null);
  return <section className="view-page weekly-view">
    <h1 className="visually-hidden">주간 · {formatDate(dates[0])} — {formatDate(dates[6])}</h1>
    <section className="week-grid" aria-label="월요일부터 일요일까지 주간 달력">
      {dates.map((date, index) => {
        const todos = dayTodos(data, date);
        const completedTodos = todos.filter((todo) => todo.done).length;
        const completionRate = todos.length ? Math.round((completedTodos / todos.length) * 100) : 0;
        const timed = todos.filter((todo) => Boolean(todo.startTime));
        const untimed = todos.filter((todo) => !todo.startTime);
        const handleDragOver = (event: DragEvent<HTMLElement>) => {
          if (!window.matchMedia("(min-width: 801px)").matches || !draggingTodoId) return;
          const dragged = data.todos.find((todo) => todo.id === draggingTodoId);
          if (!dragged || dragged.date === date) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          setDropTarget(date);
        };
        const handleDragLeave = (event: DragEvent<HTMLElement>) => {
          if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
          setDropTarget(null);
        };
        const handleDrop = (event: DragEvent<HTMLElement>) => {
          if (!window.matchMedia("(min-width: 801px)").matches || !draggingTodoId) return;
          event.preventDefault();
          setDropTarget(null);
          const id = draggingTodoId;
          const dragged = data.todos.find((todo) => todo.id === id);
          draggingTodoId = null;
          if (dragged && dragged.date !== date) actions.patchTodo(id, { date });
        };
        return <section className={"week-day-cell " + (date === todayKst() ? "is-today " : "") + (date === data.prefs.date ? "is-selected " : "") + (dropTarget === date ? "is-drop-target" : "")} key={date} onDragEnter={handleDragOver} onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop}>
          <button type="button" className="week-day-header" onClick={() => actions.updatePrefs({ date, view: "daily" })}>
            <strong>{weekdays[index]} · {Number(date.slice(8))}</strong>
            <HealthMarkers data={data} date={date} />
            {todos.length > 0 && <small className="week-day-summary" aria-label={`완료 ${completedTodos} / 전체 ${todos.length} (${completionRate}%)`}>{completedTodos} / {todos.length} ({completionRate}%)</small>}
          </button>
          <section className="week-day-content">
            {todos.length ? <>
              {timed.length > 0 && <section className="week-timed-group" aria-label="시간 지정됨">{timed.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} tags={tags} allowDrag density="compact" variant="weekly" showTime className="is-timed" />)}</section>}
              {untimed.length > 0 && <section className="week-untimed-group" aria-label="시간 미지정">{untimed.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} tags={tags} allowDrag density="compact" variant="weekly" showTime={false} className="is-untimed" />)}</section>}
            </> : <button type="button" className="week-empty-open" onClick={() => setComposerDate(date)}>+ 할일 추가</button>}
          </section>
        </section>;
      })}
      <section className="weekly-routine-cell"><RoutineGrid data={data} actions={actions} dates={dates} title="주간 루틴" eyebrow="" /></section>
      <Panel title="주간 리뷰" className="weekly-review">
        <TextArea label="이번 주 리뷰 메모" isLabelHidden value={data.weeklyNotes[key]?.text ?? ""} onChange={(text) => actions.saveNote("weekly", key, text)} rows={6} placeholder="이번 주에 기억하고 싶은 점과 다음 주 계획을 적어보세요." />
      </Panel>
    </section>
    {composerDate && <TodoComposer date={composerDate} actions={actions} tags={tags} onClose={() => setComposerDate(null)} />}
  </section>;
}

function MonthDayDialog({ data, actions, date, onClose }: { data: PlannerState; actions: Actions; date: string | null; onClose: () => void }) {
  const todos = date ? dayTodos(data, date) : [];
  const tags = data.tags;
  return <Dialog isOpen={Boolean(date)} aria-label="하루 상세" className="month-day-dialog" onOpenChange={(open) => { if (!open) onClose(); }} width="min(52rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4} style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
    {date && <section className="month-dialog-content">
      <header className="dialog-heading"><section><p className="eyebrow">하루 상세</p><h2>{formatDate(date, true)}</h2></section></header>
      <section className="month-dialog-body">
        <section className="dialog-section"><h3>할일</h3>{todos.length ? todos.map((todo) => <TodoCard key={todo.id} todo={todo} actions={actions} tags={tags} />) : <p className="empty-copy">할 일이 없습니다.</p>}</section>
        <section className="dialog-section"><h3>루틴</h3>{data.routines.length ? data.routines.map((routine) => <CheckboxInput key={routine.id} label={routine.name} value={Boolean(data.routineLogs[date]?.[routine.id])} onChange={() => actions.toggleRoutine(routine.id, date)} />) : <p className="empty-copy">등록된 루틴이 없습니다.</p>}</section>
        <HealthSection data={data} actions={actions} date={date} />
        <DiaryNotes key={date} entries={data.diaries[date] ?? []} date={date} actions={actions} />
      </section>
    </section>}
  </Dialog>;
}

export function MonthlyView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const weekStartsOn = data.prefs.monthWeekStartsOn ?? "sunday";
  const dates = useMemo(() => monthDates(data.prefs.date, weekStartsOn), [data.prefs.date, weekStartsOn]);
  const currentMonth = data.prefs.date.slice(0, 7);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [selectedTodo, setSelectedTodo] = useState<Todo | null>(null);
  const [editingTodoId, setEditingTodoId] = useState<string | null>(null);
  const routineDates = dates.filter((date) => date.slice(0, 7) === currentMonth);
  const monthWeekdays = weekStartsOn === "sunday" ? [weekdays[6], ...weekdays.slice(0, 6)] : weekdays;
  return <section className="view-page monthly-view">
    <h1 className="visually-hidden">{monthLabel(data.prefs.date)} 월간 달력</h1>
    <Card><section className="month-calendar">
      <nav className="weekday-heading" aria-label="요일">{monthWeekdays.map((day) => <strong key={day}>{day}</strong>)}</nav>
      <section className="month-grid">{dates.map((date) => {
        const inside = date.slice(0, 7) === currentMonth;
        const todos = dayTodos(data, date);
        const completedTodos = todos.filter((todo) => todo.done).length;
        const completionRate = todos.length ? Math.round((completedTodos / todos.length) * 100) : 0;
        return <section className={"calendar-cell " + (inside ? "" : "outside-month ") + (date === todayKst() ? "is-today " : "") + (date === data.prefs.date ? "is-selected" : "")} key={date}>
          <button className="calendar-cell-heading" type="button" onClick={() => setSelectedDay(date)} aria-label={formatDate(date) + " 상세 보기" + (todos.length ? `, 완료 ${completedTodos} / ${todos.length} (${completionRate}%)` : "")}>
            <strong>{Number(date.slice(8))}</strong>
            {todos.length > 0 && <small className="calendar-todo-summary" aria-label={`완료 ${completedTodos} / 전체 ${todos.length} (${completionRate}%)`}>
              <span className="calendar-todo-summary-full">{completedTodos} / {todos.length} ({completionRate}%)</span>
              <span className="calendar-todo-summary-compact">{completedTodos}/{todos.length} {completionRate}%</span>
            </small>}
          </button>
          <section className="calendar-item-list" aria-label={`${formatDate(date)} 할일`}>
            {todos.slice(0, 3).map((todo) => <button className={`calendar-item${todo.done ? " is-done" : ""}`} type="button" key={todo.id} onClick={() => setSelectedTodo(todo)} aria-label={`${todo.startTime ? timeRange(todo) + " " : ""}${todo.title} 상세 보기`}>
              {todo.startTime && <time>{timeRange(todo)}</time>}
              <span className="calendar-item-title-line"><span className="calendar-item-label">{todo.important && <TodoImportantIcon />}{todo.title}</span>{Object.keys(todo.kakaoCalendarEvents ?? {}).length > 0 && <span className="kakao-linked-mark" aria-label="카카오 연동 기록 있음" title="카카오 연동 기록 있음">k</span>}</span>
            </button>)}
            {todos.length > 3 && <small className="calendar-item-more">… +{todos.length - 3}</small>}
          </section>
        </section>;
      })}</section>
    </section></Card>
    <RoutineGrid data={data} actions={actions} dates={routineDates} title="월간 루틴 달성" />
    <MonthDayDialog data={data} actions={actions} date={selectedDay} onClose={() => setSelectedDay(null)} />
    {selectedTodo && <TodoDetail todo={data.todos.find((todo) => todo.id === selectedTodo.id) ?? selectedTodo} tags={data.tags} actions={actions} onClose={() => setSelectedTodo(null)} onEdit={() => { setEditingTodoId(selectedTodo.id); setSelectedTodo(null); }} onDelete={() => actions.deleteTodo(selectedTodo.id)} onToggleDone={(done) => actions.patchTodo(selectedTodo.id, { done })} />}
    {editingTodoId && data.todos.find((todo) => todo.id === editingTodoId) && <TodoEditor todo={data.todos.find((todo) => todo.id === editingTodoId)!} tags={data.tags} onSave={(changes) => actions.patchTodo(editingTodoId, changes)} onClose={() => setEditingTodoId(null)} />}
  </section>;
}

function HealthOverviewChart({ overview, data, expandedDay, onToggleDay, onAddMeal, onEditMeal, onDeleteMeal }: {
  overview: HealthOverview;
  data: PlannerState;
  expandedDay: string | null;
  onToggleDay: (date: string) => void;
  onAddMeal: (date: string) => void;
  onEditMeal: (meal: Meal) => void;
  onDeleteMeal: (id: string) => void;
}) {
  const baseline = overview.baseline;
  const maxKcal = Math.max(baseline, ...overview.days.map((day) => day.kcal));
  const chartMax = maxKcal * 1.18;
  const baselinePosition = `${(baseline / chartMax) * 100}%`;
  return <>
    {overview.days.every((day) => day.meals === 0) && <p className="health-empty-message">이번 주 식단 기록이 없습니다.</p>}
    <section className="health-kcal-chart" aria-label={`요일별 kcal, 기준선 ${baseline} kcal`}>
      <section className="health-chart-values" aria-hidden="true">{overview.days.map((day) => <strong className={day.kcal > baseline ? "is-over" : ""} key={day.date}>{day.kcal.toLocaleString("ko-KR")}</strong>)}</section>
      <section className="health-chart-plot" style={{ "--health-baseline-position": baselinePosition } as CSSProperties}>
        <i className="health-chart-baseline" aria-hidden="true" />
        <section className="health-chart-bars">{overview.days.map((day, index) => {
          const height = Math.max(day.kcal > 0 ? 3 : 0, (day.kcal / chartMax) * 100);
          return <button type="button" key={day.date} className={`health-chart-day${day.kcal > baseline ? " is-over" : ""}${expandedDay === day.date ? " is-selected" : ""}`} aria-label={`${weekdays[index]}요일 ${day.kcal.toLocaleString("ko-KR")} kcal, 식단 ${day.meals}건`} aria-expanded={expandedDay === day.date} onClick={() => onToggleDay(day.date)}>
            <i className="health-chart-bar" style={{ height: `${height}%` }} />
          </button>;
        })}</section>
      </section>
      <section className="health-chart-weekdays" aria-hidden="true">{weekdays.map((day) => <small key={day}>{day}</small>)}</section>
      <p className="health-chart-baseline-label">기준선 {baseline.toLocaleString("ko-KR")} kcal</p>
    </section>
    {expandedDay && <section className="health-expanded-meals">
      <header className="health-subheading"><h3>{formatDate(expandedDay, true)} 식단</h3><Button label="+ 식단" size="sm" variant="secondary" onClick={() => onAddMeal(expandedDay)} /></header>
      {data.meals.filter((meal) => meal.date === expandedDay).length ? <ul className="health-entry-list">{data.meals.filter((meal) => meal.date === expandedDay).sort((a, b) => (a.time ?? "").localeCompare(b.time ?? "")).map((meal) => <li className="health-entry-row" key={meal.id}>
        <section className="health-entry-copy"><strong>{meal.items.filter((item) => item.kind === "food" && item.name).map((item) => item.name).join(", ") || "메뉴 미입력"}</strong><small>{[meal.time, meal.mealType].filter(Boolean).join(" · ")}</small>{meal.items.some((item) => item.kind === "food" && item.kcal == null) && <small>열량 미확인 {meal.items.filter((item) => item.kind === "food" && item.kcal == null).length}개</small>}</section>
        <small className="health-entry-kcal">{meal.kcal == null ? "—" : `${meal.kcal.toLocaleString("ko-KR")} kcal`}</small>
        <section className="health-entry-actions"><HealthIconButton label={`${meal.title} 수정`} kind="edit" onClick={() => onEditMeal(meal)} /><HealthIconButton label={`${meal.title} 삭제`} kind="delete" onClick={() => onDeleteMeal(meal.id)} /></section>
      </li>)}</ul> : <p className="health-empty-message">이 날짜의 식단 기록이 없습니다.</p>}
    </section>}
  </>;
}

export function HealthView({ data, actions }: { data: PlannerState; actions: Actions }) {
  const week = isoWeekKey(data.prefs.date);
  const dates = useMemo(() => weekDates(data.prefs.date), [data.prefs.date]);
  const [overview, setOverview] = useState<HealthOverview | null>(null);
  const [overviewError, setOverviewError] = useState("");
  const [expandedDay, setExpandedDay] = useState<string | null>(null);
  const [editor, setEditor] = useState<{ kind: HealthKind; date: string; record?: HealthRecord } | null>(null);
  const [summaryDraft, setSummaryDraft] = useState<{ week: string; summary: string; comment: string }>({ week: "", summary: "", comment: "" });
  const [savingWeek, setSavingWeek] = useState(false);

  useEffect(() => {
    let active = true;
    setOverview(null);
    setOverviewError("");
    setExpandedDay(null);
    void fetch(`/api/health-overview?week=${encodeURIComponent(week)}`, { cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error("주간 건강 정보를 불러오지 못했습니다.");
      return response.json() as Promise<HealthOverview>;
    }).then((result) => { if (active) setOverview(result); }).catch((reason: unknown) => {
      if (active) setOverviewError(reason instanceof Error ? reason.message : "주간 건강 정보를 불러오지 못했습니다.");
    });
    return () => { active = false; };
  }, [week, data.prefs.kcalBaseline, data.meals, data.workouts, data.inbody]);

  useEffect(() => {
    if (!overview || overview.week !== week) return;
    setSummaryDraft({ week, summary: overview.healthWeek.summary, comment: overview.healthWeek.comment });
  }, [overview, week]);

  const workouts = data.workouts.filter((workout) => workout.date >= dates[0] && workout.date <= dates[6]).sort((a, b) => a.date.localeCompare(b.date) || (a.time ?? "").localeCompare(b.time ?? ""));
  const inbody = data.inbody.slice().sort((a, b) => b.date.localeCompare(a.date) || (b.time ?? "").localeCompare(a.time ?? ""));
  const saveWeek = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSavingWeek(true);
    const saved = await actions.saveHealthWeek(week, { summary: summaryDraft.summary, comment: summaryDraft.comment });
    setSavingWeek(false);
    if (saved) setSummaryDraft({ week, summary: saved.summary, comment: saved.comment });
  };

  return <section className="view-page health-view">
    <h1 className="visually-hidden">건강 · {week} · {formatDate(dates[0])} – {formatDate(dates[6])}</h1>
    <section className="health-page-grid">
      <section className="health-page-main">
        <Panel title="주간 식단 kcal" eyebrow="식단 기록" className="health-weekly-kcal" onAdd={() => setEditor({ kind: "meal", date: expandedDay ?? dates[0] })} addLabel="+ 식단">
          {overviewError && <p className="health-empty-message" role="alert">{overviewError}</p>}
          {!overview && !overviewError && <p className="health-empty-message">불러오는 중…</p>}
          {overview && <HealthOverviewChart overview={overview} data={data} expandedDay={expandedDay} onToggleDay={(date) => setExpandedDay((current) => current === date ? null : date)} onAddMeal={(date) => setEditor({ kind: "meal", date })} onEditMeal={(record) => setEditor({ kind: "meal", date: record.date, record })} onDeleteMeal={(id) => void actions.deleteMeal(id)} />}
          {overview && <small className="health-chart-legend"><i className="health-legend-swatch" />기준 이하 <i className="health-legend-swatch is-over" />기준 초과</small>}
        </Panel>
        <Panel title="이번 주 운동" eyebrow={week} className="health-weekly-workouts" onAdd={() => setEditor({ kind: "workout", date: dates[0] })} addLabel="+ 운동">
          {workouts.length ? <section className="health-workout-days">{dates.filter((date) => workouts.some((workout) => workout.date === date)).map((date) => <section className="health-workout-day" key={date}>
            <header className="health-subheading"><h3>{weekdays[dates.indexOf(date)]} · {Number(date.slice(8))}일</h3><HealthMarkers data={data} date={date} /></header>
            <ul className="health-workout-list">{workouts.filter((workout) => workout.date === date).map((workout) => <li className={`health-workout-row${workout.status === "스킵" ? " is-skipped" : ""}`} key={workout.id}>
              <section className="health-workout-copy"><section className="health-workout-heading"><strong>{workout.title}</strong><section className="health-status-control" aria-label={`${workout.title} 상태`}>{workoutStatuses.map((status) => <button type="button" key={status} aria-pressed={workout.status === status} className={workout.status === status ? "is-selected" : ""} onClick={() => void actions.patchWorkout(workout.id, { status })}>{status}</button>)}</section></section><small>{[workout.time, workout.workoutKind].filter(Boolean).join(" · ")}</small>{workout.content && <small className="health-workout-detail">{workout.content}</small>}</section>
              <section className="health-entry-actions"><HealthIconButton label={`${workout.title} 수정`} kind="edit" onClick={() => setEditor({ kind: "workout", date, record: workout })} /><HealthIconButton label={`${workout.title} 삭제`} kind="delete" onClick={() => void actions.deleteWorkout(workout.id)} /></section>
            </li>)}</ul>
          </section>)}</section> : <p className="health-empty-message">이번 주 운동 기록이 없습니다.</p>}
        </Panel>
      </section>
      <section className="health-page-aside">
        <Panel title="주간요약" eyebrow={week} className="health-week-summary">
          <form className="health-summary-form" onSubmit={(event) => void saveWeek(event)}>
            <TextArea label="이번 주 요약" value={summaryDraft.week === week ? summaryDraft.summary : ""} onChange={(summary) => setSummaryDraft((current) => ({ ...current, week, summary }))} rows={5} placeholder="이번 주의 흐름과 기억할 점을 적어보세요." />
            <TextArea label="코멘트" value={summaryDraft.week === week ? summaryDraft.comment : ""} onChange={(comment) => setSummaryDraft((current) => ({ ...current, week, comment }))} rows={3} placeholder="추가 메모" />
            <Button label="요약 저장" type="submit" variant="secondary" isDisabled={savingWeek || summaryDraft.week !== week} />
          </form>
        </Panel>
        <Panel title="인바디" eyebrow="최근 기록" className="health-week-inbody" onAdd={() => setEditor({ kind: "inbody", date: data.prefs.date })} addLabel="+ 인바디">
          {inbody.length ? <ul className="health-inbody-timeline">{inbody.map((record, index) => {
            const metrics = record.metrics ? [record.metrics.weightKg != null && `체중 ${record.metrics.weightKg} kg`, record.metrics.muscleKg != null && `골격근량 ${record.metrics.muscleKg} kg`, record.metrics.fatPct != null && `체지방률 ${record.metrics.fatPct}%`].filter(Boolean).join(" · ") : "";
            return <li className={`health-inbody-entry${index === 0 ? " is-latest" : ""}`} key={record.id}>
              <header className="health-inbody-entry-heading"><section><small>{formatDate(record.date)}{record.time ? ` · ${record.time}` : ""}</small>{index === 0 && <small className="health-latest-label">최신</small>}</section><section className="health-entry-actions"><HealthIconButton label={`${record.title} 수정`} kind="edit" onClick={() => setEditor({ kind: "inbody", date: record.date, record })} /><HealthIconButton label={`${record.title} 삭제`} kind="delete" onClick={() => void actions.deleteInBody(record.id)} /></section></header>
              <strong>{record.title}</strong>{record.content && <p>{record.content}</p>}{metrics && <small>{metrics}</small>}
            </li>;
          })}</ul> : <p className="health-empty-message">인바디 기록이 없습니다.</p>}
        </Panel>
      </section>
    </section>
    {editor && <HealthRecordEditor date={editor.date} initialKind={editor.kind} record={editor.record} actions={actions} onClose={() => setEditor(null)} />}
  </section>;
}
