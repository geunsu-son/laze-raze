import { useCallback, useEffect, useState } from "react";
import { Button } from "@astryxdesign/core/Button";

export type TrashItemType = "todo" | "meal" | "workout" | "inbody" | "diary";

type TrashEntry = {
  id: string;
  type: TrashItemType;
  version: number;
  title: string;
  summary: string;
  date: string | null;
  deletedAt: string;
};

const filters: { value: TrashItemType | "all"; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "todo", label: "할일" },
  { value: "meal", label: "식단" },
  { value: "workout", label: "운동" },
  { value: "inbody", label: "인바디" },
  { value: "diary", label: "다이어리" },
];

const typeLabels: Record<TrashItemType, string> = {
  todo: "할일",
  meal: "식단",
  workout: "운동",
  inbody: "인바디",
  diary: "다이어리",
};

function formatDeletedAt(value: string) {
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(value)) + " 삭제";
}

function formatOriginalDate(value: string) {
  return new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "short" })
    .format(new Date(`${value}T12:00:00+09:00`));
}

export function TrashView({ onRestore }: { onRestore: (type: TrashItemType, id: string) => Promise<boolean> }) {
  const [entries, setEntries] = useState<TrashEntry[]>([]);
  const [filter, setFilter] = useState<TrashItemType | "all">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [restoring, setRestoring] = useState<string | null>(null);

  const loadTrash = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch("/api/trash", { cache: "no-store" });
      if (!response.ok) throw new Error("휴지통을 불러오지 못했습니다.");
      setEntries(await response.json() as TrashEntry[]);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "휴지통을 불러오지 못했습니다.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadTrash(); }, [loadTrash]);

  const visible = entries.filter((entry) => filter === "all" || entry.type === filter);
  const restore = async (entry: TrashEntry) => {
    setRestoring(entry.id);
    if (await onRestore(entry.type, entry.id)) await loadTrash();
    else setError("항목을 복원하지 못했어요.");
    setRestoring(null);
  };

  const purge = async (entry: TrashEntry) => {
    if (!window.confirm(`「${entry.title}」 항목을 완전삭제하시겠습니까?\n삭제하면 복원할 수 없습니다.`)) return;
    setRestoring(entry.id);
    try {
      const response = await fetch(`/api/trash/${entry.type}/${encodeURIComponent(entry.id)}`, {
        method: "DELETE",
        headers: { "If-Match": `"${entry.id}-v${entry.version}"` },
      });
      if (!response.ok) throw new Error("완전삭제하지 못했습니다. 항목을 다시 확인해 주세요.");
      await loadTrash();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "완전삭제하지 못했습니다.");
    } finally {
      setRestoring(null);
    }
  };

  return <section className="view-page trash-view">
    <h1>휴지통</h1>
    <section className="trash-panel">
      <nav className="trash-filters" aria-label="휴지통 종류">
        {filters.map((item) => <button type="button" key={item.value} className={filter === item.value ? "is-selected" : ""} aria-pressed={filter === item.value} onClick={() => setFilter(item.value)}>{item.label}</button>)}
      </nav>
      {error && <p className="trash-error" role="alert">{error}</p>}
      {loading ? <p className="trash-empty">불러오는 중…</p> : entries.length === 0 ? <p className="trash-empty">휴지통이 비어 있어요</p> : visible.length === 0 ? <p className="trash-empty">이 종류의 항목이 없습니다.</p> : <ul className="trash-list">
        {visible.map((entry) => <li className="trash-row" key={`${entry.type}:${entry.id}`}>
          <section className="trash-item-copy">
            <header className="trash-item-heading"><small className="trash-item-type">{typeLabels[entry.type]}</small><h2>{entry.title}</h2></header>
            {entry.summary && <p className="trash-item-summary">{entry.summary}</p>}
            <section className="trash-item-dates">
              {entry.date && <time dateTime={`${entry.date}T00:00:00+09:00`}>기록 날짜 · {formatOriginalDate(entry.date)}</time>}
              <time dateTime={entry.deletedAt}>{formatDeletedAt(entry.deletedAt)}</time>
            </section>
          </section>
          <section className="trash-actions">
            <Button label="복원" className="trash-restore-button" variant="secondary" isDisabled={restoring !== null} onClick={() => void restore(entry)} />
            <Button label="완전삭제" variant="secondary" isDisabled={restoring !== null} onClick={() => void purge(entry)} />
          </section>
        </li>)}
      </ul>}
    </section>
  </section>;
}
