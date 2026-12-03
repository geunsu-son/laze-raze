import type { Tag } from "./types";

export function TagChip({ tag, className = "" }: { tag: Tag; className?: string }) {
  return (
    <span className={`tag-chip is-${tag.color}${tag.archived ? " is-archived" : ""} ${className}`.trim()} data-tag-id={tag.id}>
      <i className="tag-chip-dot" aria-hidden="true" />
      <span className="tag-chip-name">{tag.name}</span>
    </span>
  );
}
