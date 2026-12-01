import type { CSSProperties, DragEventHandler, MouseEventHandler, PointerEventHandler } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { timeMinutes } from "./dates";
import { TagChip } from "./TagChip";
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
  showPriority?: boolean;
  showDate?: boolean;
  className?: string;
  style?: CSSProperties;
  ariaHidden?: boolean;
  draggable?: boolean;
  onToggleDone?: (done: boolean) => void;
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

export function timeRange(todo: Todo) {
  const start = todo.startTime ?? "09:00";
  return start + "–" + minutesToTime(timeMinutes(start) + (todo.durationMin ?? 30));
}

function PencilSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="m16 4 4 4M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" /></svg>;
}

function TrashSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" /></svg>;
}

export function TimedTodoRow({
  todo,
  primaryTag,
  density = "comfortable",
  variant = "gallery",
  showTime = Boolean(todo.startTime),
  timeLabel,
  showPriority = false,
  showDate = false,
  className = "",
  style,
  ariaHidden = false,
  draggable = false,
  onToggleDone,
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

  return <article className={classes} style={style} data-primary-tag-id={primaryTag?.id} aria-hidden={ariaHidden || undefined} draggable={draggable} onClick={onClick} onDragStart={onDragStart} onDragEnd={onDragEnd}>
    <section className="timed-todo-main">
      {showTime && <time className="timed-todo-time">{timeLabel ?? (todo.startTime ? timeRange(todo) : "")}</time>}
      <strong className="timed-todo-title" title={todo.title}>{todo.title}</strong>
      {primaryTag && <TagChip tag={primaryTag} className="timed-todo-tag" />}
      {showPriority && <span className="timed-todo-priority"><Badge label={todo.priority} variant={todo.priority === "높음" ? "warning" : "neutral"} /></span>}
      {showDate && todo.date && <time className="timed-todo-date" dateTime={todo.date}>{todo.date}</time>}
    </section>
    <section className="timed-todo-controls" onClick={(event) => event.stopPropagation()}>
      <nav className="timed-todo-actions" aria-label={todo.title + " 작업"}>
        <Button label="수정" icon={<PencilSvg />} isIconOnly variant="ghost" size="sm" onClick={(event) => { event.stopPropagation(); onEdit?.(); }} />
        <Button label="삭제" icon={<TrashSvg />} isIconOnly variant="ghost" size="sm" onClick={(event) => { event.stopPropagation(); onDelete?.(); }} />
      </nav>
      <CheckboxInput label={todo.title + " 완료"} isLabelHidden className="timed-todo-checkbox" size="sm" value={todo.done} onChange={(done) => onToggleDone?.(done)} />
    </section>
    {onResizePointerDown && <button className="timed-todo-resize" type="button" aria-label={todo.title + " 소요 시간 조절"} onPointerDown={onResizePointerDown} onMouseDown={(event) => { event.preventDefault(); event.stopPropagation(); }} onClick={(event) => event.stopPropagation()} />}
  </article>;
}
