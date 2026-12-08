import { useState, type CSSProperties, type DragEventHandler, type MouseEventHandler, type PointerEventHandler } from "react";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Dialog } from "@astryxdesign/core/Dialog";
import { TextArea } from "@astryxdesign/core/TextArea";
import { timeMinutes } from "./dates";
import { MarkdownPreview } from "./MarkdownPreview";
import { TagChip } from "./TagChip";
import { memoPreview } from "./memoPreview";
import type { Tag, Todo } from "./types";

type Density = "comfortable" | "compact";
type Variant = "gallery" | "list" | "weekly" | "timeline";

type TimedTodoRowProps = {
  todo: Todo;
  primaryTag?: Tag | null;
  density?: Density;
  variant?: Variant;
  showTime?: boolean;
  timeLabel?: string;
  showDate?: boolean;
  className?: string;
  style?: CSSProperties;
  ariaHidden?: boolean;
  draggable?: boolean;
  onToggleDone?: (done: boolean) => void;
  onMemoSave?: (memo: string) => void;
  onView?: () => void;
  onEdit?: () => void;
  onDelete?: () => void;
  onClick?: MouseEventHandler<HTMLElement>;
  onDragStart?: DragEventHandler<HTMLElement>;
  onDragEnd?: DragEventHandler<HTMLElement>;
  onResizePointerDown?: PointerEventHandler<HTMLButtonElement>;
};

function minutesToTime(total: number) {
  if (total === 1440) return "24:00";
  const value = ((total % 1440) + 1440) % 1440;
  return String(Math.floor(value / 60)).padStart(2, "0") + ":" + String(value % 60).padStart(2, "0");
}

function positionMemoTooltip(row: HTMLElement) {
  const rect = row.getBoundingClientRect();
  const margin = 8;
  const bound = row.closest(".planner-panel, .week-day-cell, .calendar-cell, dialog")?.getBoundingClientRect();
  const maxRight = Math.min(window.innerWidth - margin, bound ? bound.right : window.innerWidth - margin);
  const left = Math.max(margin, Math.min(rect.left, maxRight - 176));
  const width = Math.max(176, Math.min(352, maxRight - left));
  const below = window.innerHeight - rect.bottom;
  const flip = below < 140 && rect.top > below;
  row.style.setProperty("--todo-memo-left", left - rect.left + "px");
  row.style.setProperty("--todo-memo-width", width + "px");
  row.style.setProperty("--todo-memo-top", (flip ? -6 : rect.height + 6) + "px");
  row.style.setProperty("--todo-memo-shift", flip ? "-100%" : "0");
}

export function timeRange(todo: Todo) {
  const start = todo.startTime ?? "09:00";
  return start + "–" + (todo.endTime ?? minutesToTime(timeMinutes(start) + (todo.durationMin ?? 30)));
}

function PencilSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="m16 4 4 4M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" /></svg>;
}

function TrashSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" /></svg>;
}

function MemoSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M5 3.5h9l5 5v12H5z" /><path d="M14 3.5v5h5M8 13h8M8 17h8" /></svg>;
}

export function TodoImportantIcon() {
  return <i className="todo-important-icon" role="img" aria-label="중요">
    <small className="todo-important-star" aria-hidden="true">★</small>
    <svg className="todo-important-flame" viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M9.2 1.2c.4 2.1-.4 3.2-1.6 4.5-.8.9-1.5 1.8-1.5 3.2a2.3 2.3 0 0 0 4.6 0c0-.9-.4-1.7-1.1-2.5 2.6 1 4.1 3 4.1 5.1a5.7 5.7 0 0 1-11.4 0c0-2.2 1.2-4 3.3-6.2.9-1 1.6-2 1.8-3.7 0-.2 1.3-.4 1.8-.4Z" /></svg>
  </i>;
}

export function TimedTodoRow({
  todo,
  primaryTag,
  density = "comfortable",
  variant = "gallery",
  showTime = Boolean(todo.startTime),
  timeLabel,
  showDate = false,
  className = "",
  style,
  ariaHidden = false,
  draggable = false,
  onToggleDone,
  onMemoSave,
  onView,
  onEdit,
  onDelete,
  onClick,
  onDragStart,
  onDragEnd,
  onResizePointerDown,
}: TimedTodoRowProps) {
  const classes = [
    "timed-todo-row",
    `is-${density}`,
    `is-${variant}`,
    todo.done ? "is-done" : "",
    className,
  ].filter(Boolean).join(" ");
  const memo = todo.memo.trim();
  const memoTooltipId = memo ? `todo-memo-${todo.id}` : undefined;
  const [memoDialogOpen, setMemoDialogOpen] = useState(false);
  const [memoMode, setMemoMode] = useState<"preview" | "edit">("preview");
  const [memoDraft, setMemoDraft] = useState(todo.memo);

  return <article className={classes} style={style} data-primary-tag-id={primaryTag?.id} aria-describedby={memoTooltipId} aria-hidden={ariaHidden || undefined} draggable={draggable} onClick={onClick ?? (onView ? () => onView() : undefined)} onDragStart={onDragStart} onDragEnd={onDragEnd} onMouseEnter={memo ? (event) => positionMemoTooltip(event.currentTarget) : undefined} onFocusCapture={memo ? (event) => positionMemoTooltip(event.currentTarget) : undefined}>
    <section className="timed-todo-main" role={onView ? "button" : undefined} tabIndex={onView && !ariaHidden ? 0 : undefined} aria-label={onView ? todo.title + " 상세 보기" : undefined} onKeyDown={onView ? (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onView(); } } : undefined}>
      <section className="timed-todo-copy">
        {showTime && <time className="timed-todo-time">{timeLabel ?? (todo.startTime ? timeRange(todo) : "")}</time>}
        <span className="timed-todo-title-line"><strong className="timed-todo-title">{todo.important && <TodoImportantIcon />}{todo.title}</strong>{Object.keys(todo.kakaoCalendarEvents ?? {}).length > 0 && <span className="kakao-linked-mark" aria-label="카카오 연동 기록 있음" title="카카오 연동 기록 있음">k</span>}</span>
      </section>
      {primaryTag && <TagChip tag={primaryTag} className="timed-todo-tag" />}
      {showDate && todo.date && <time className="timed-todo-date" dateTime={todo.date}>{todo.date}</time>}
    </section>
    <section className="timed-todo-controls" onClick={(event) => event.stopPropagation()}>
      {!onView && <nav className="timed-todo-actions" aria-label={todo.title + " 작업"}>
        {variant !== "timeline" && <Button label="메모 보기" icon={<MemoSvg />} isIconOnly variant="secondary" size="sm" onClick={(event) => { event.stopPropagation(); setMemoDraft(todo.memo); setMemoMode("preview"); setMemoDialogOpen(true); }} />}
        <Button label="수정" icon={<PencilSvg />} isIconOnly variant="secondary" size="sm" onClick={(event) => { event.stopPropagation(); onEdit?.(); }} />
        <Button label="삭제" icon={<TrashSvg />} isIconOnly variant="secondary" size="sm" onClick={(event) => { event.stopPropagation(); onDelete?.(); }} />
      </nav>}
      <CheckboxInput label={todo.title + " 완료"} isLabelHidden className="timed-todo-checkbox" size="sm" value={todo.done} onChange={(done) => onToggleDone?.(done)} />
    </section>
    {memo && <small id={memoTooltipId} className="todo-memo-tooltip" role="tooltip">{memoPreview(memo)}</small>}
    {onResizePointerDown && <button className="timed-todo-resize" type="button" aria-label={todo.title + " 소요 시간 조절"} onPointerDown={onResizePointerDown} onMouseDown={(event) => { event.preventDefault(); event.stopPropagation(); }} onClick={(event) => event.stopPropagation()} />}
    {memoDialogOpen && <Dialog isOpen aria-label="할일 메모" onOpenChange={(open) => { if (!open) setMemoDialogOpen(false); }} width="min(42rem, calc(100vw - 2rem))" maxHeight="min(92dvh, 900px)" padding={4}>
      <section className="editor-dialog-content todo-memo-dialog-content">
        <header className="dialog-heading"><h2>메모</h2><Button label="닫기" variant="secondary" onClick={() => setMemoDialogOpen(false)} /></header>
        <strong className="todo-memo-dialog-title">{todo.title}</strong>
        <div className="todo-memo-mode" role="group" aria-label="메모 모드">
          <button type="button" className={memoMode === "preview" ? "is-selected" : ""} aria-pressed={memoMode === "preview"} onClick={() => setMemoMode("preview")}>미리보기</button>
          <button type="button" className={memoMode === "edit" ? "is-selected" : ""} aria-pressed={memoMode === "edit"} onClick={() => setMemoMode("edit")}>편집</button>
        </div>
        {memoMode === "preview" ? <MarkdownPreview value={memoDraft} /> : <TextArea label="메모" isLabelHidden value={memoDraft} onChange={setMemoDraft} rows={14} />}
        {memoMode === "edit" && <footer className="dialog-actions"><Button label="저장" variant="primary" onClick={() => { onMemoSave?.(memoDraft); setMemoDialogOpen(false); }} /></footer>}
      </section>
    </Dialog>}
  </article>;
}
