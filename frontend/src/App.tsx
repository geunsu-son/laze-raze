import { useEffect, useRef, useState, type FormEvent } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Theme } from "@astryxdesign/core/theme";
import { Button } from "@astryxdesign/core/Button";
import { Dialog } from "@astryxdesign/core/Dialog";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Switch } from "@astryxdesign/core/Switch";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { TextInput } from "@astryxdesign/core/TextInput";
import { formatDate, monthLabel, nowKst, shiftDate, shiftMonth, timestampKst, todayKst } from "./dates";
import { ComponentGallery } from "./ComponentGallery";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { DailyView, MonthlyView, WeeklyView } from "./PlannerViews";
import type { PlannerState, ScheduleItem, Todo } from "./types";

type View = PlannerState["prefs"]["view"];

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    cache: "no-store",
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null;
    throw new Error(body?.detail || `요청 실패 (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function usePlanner() {
  const [data, setData] = useState<PlannerState | null>(null);
  const [error, setError] = useState("");
  const [saveStatus, setSaveStatus] = useState("서버에 연결 중");
  const noteTimers = useRef(new Map<string, number>());
  const mutationQueue = useRef<Promise<void>>(Promise.resolve());

  const queuedRequest = <T,>(path: string, init: RequestInit) => {
    const result = mutationQueue.current.then(() => requestJson<T>(path, init));
    mutationQueue.current = result.then(() => undefined, () => undefined);
    return result;
  };

  const reload = async () => {
    try {
      const next = await requestJson<PlannerState>("/api/state");
      setData(next);
      setError("");
      setSaveStatus("저장됨");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "플래너를 불러오지 못했습니다.");
      setSaveStatus("연결 확인 필요");
    }
  };

  useEffect(() => {
    void reload();
    return () => noteTimers.current.forEach((timer) => window.clearTimeout(timer));
  }, []);

  useEffect(() => {
    if (!data) return;
    document.documentElement.dataset.plannerTheme = data.prefs.theme;
    const themeColor = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (themeColor) themeColor.content = data.prefs.theme === "raze" ? "#0D1017" : "#FAF5EE";
  }, [data?.prefs.theme]);

  const runRequest = async <T,>(path: string, method: string, body: unknown, onSuccess?: (result: T) => void) => {
    setSaveStatus("저장 중");
    try {
      const result = await queuedRequest<T>(path, { method, body: JSON.stringify(body) });
      onSuccess?.(result);
      setError("");
      setSaveStatus("저장됨");
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "저장하지 못했습니다.");
      setSaveStatus("저장 실패");
      void reload();
      return false;
    }
  };

  const updatePrefs = (values: Partial<PlannerState["prefs"]>) => {
    setData((previous) => previous ? { ...previous, prefs: { ...previous.prefs, ...values } } : previous);
    void runRequest("/api/prefs", "PUT", values);
  };

  const updateCategories = async (path: string, method: string, payload: unknown) => {
    setSaveStatus("저장 중");
    try {
      const next = await queuedRequest<PlannerState>(path, { method, body: JSON.stringify(payload) });
      setData(next);
      setError("");
      setSaveStatus("저장됨");
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "카테고리를 저장하지 못했습니다.");
      setSaveStatus("저장 실패");
      void reload();
      return false;
    }
  };

  const addTodoCategory = (name: string) => updateCategories("/api/todo-categories", "POST", { name });
  const renameTodoCategory = (from: string, to: string) => updateCategories("/api/todo-categories", "PATCH", { from, to });
  const deleteTodoCategory = (name: string) => updateCategories("/api/todo-categories", "DELETE", { name });
  const addScheduleCategory = (name: string) => updateCategories("/api/schedule-categories", "POST", { name });
  const renameScheduleCategory = (from: string, to: string) => updateCategories("/api/schedule-categories", "PATCH", { from, to });
  const deleteScheduleCategory = (name: string) => updateCategories("/api/schedule-categories", "DELETE", { name });

  const addTodo = async (fields: Pick<Todo, "title" | "date" | "category" | "priority"> & Partial<Pick<Todo, "notes">>) => {
    const created = await queuedRequest<Todo>("/api/todos", { method: "POST", body: JSON.stringify(fields) }).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "할 일을 추가하지 못했습니다.");
      setSaveStatus("저장 실패");
      return null;
    });
    if (!created) return false;
    setData((previous) => previous ? { ...previous, todos: [...previous.todos, created] } : previous);
    setError("");
    setSaveStatus("저장됨");
    return true;
  };

  const patchTodo = (id: string, changes: Partial<Todo>) => {
    setData((previous) => previous ? {
      ...previous,
      todos: previous.todos.map((todo) => todo.id === id ? { ...todo, ...changes } : todo),
    } : previous);
    void runRequest(`/api/todos/${encodeURIComponent(id)}`, "PATCH", changes);
  };

  const deleteTodo = (id: string) => {
    setData((previous) => previous ? { ...previous, todos: previous.todos.filter((todo) => todo.id !== id) } : previous);
    void runRequest(`/api/todos/${encodeURIComponent(id)}`, "DELETE", {});
  };

  const addEvent = async (fields: Pick<ScheduleItem, "title" | "date" | "start" | "end" | "tag"> & Partial<Pick<ScheduleItem, "notes">>) => {
    const created = await queuedRequest<ScheduleItem>("/api/schedule", { method: "POST", body: JSON.stringify(fields) }).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "일정을 추가하지 못했습니다.");
      setSaveStatus("저장 실패");
      return null;
    });
    if (!created) return false;
    setData((previous) => previous ? { ...previous, events: [...previous.events, created] } : previous);
    setError("");
    setSaveStatus("저장됨");
    return true;
  };

  const patchEvent = (id: string, changes: Partial<ScheduleItem>) => {
    setData((previous) => previous ? {
      ...previous,
      events: previous.events.map((event) => event.id === id ? { ...event, ...changes } : event),
    } : previous);
    void runRequest(`/api/schedule/${encodeURIComponent(id)}`, "PATCH", changes);
  };

  const deleteEvent = (id: string) => {
    setData((previous) => previous ? { ...previous, events: previous.events.filter((event) => event.id !== id) } : previous);
    void runRequest(`/api/schedule/${encodeURIComponent(id)}`, "DELETE", {});
  };

  const addRoutine = async (name: string) => {
    const created = await queuedRequest<PlannerState["routines"][number]>("/api/routines", {
      method: "POST", body: JSON.stringify({ name }),
    }).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "루틴을 추가하지 못했습니다.");
      setSaveStatus("저장 실패");
      return null;
    });
    if (!created) return false;
    setData((previous) => previous ? { ...previous, routines: [...previous.routines, created] } : previous);
    setError("");
    setSaveStatus("저장됨");
    return true;
  };

  const toggleRoutine = (routineId: string, date: string) => {
    setData((previous) => {
      if (!previous) return previous;
      const current = Boolean(previous.routineLogs[date]?.[routineId]);
      return {
        ...previous,
        routineLogs: { ...previous.routineLogs, [date]: { ...previous.routineLogs[date], [routineId]: !current } },
      };
    });
    void runRequest(`/api/routines/${encodeURIComponent(routineId)}/toggle`, "POST", { date });
  };

  const deleteRoutine = (id: string) => {
    setData((previous) => {
      if (!previous) return previous;
      const routineLogs = Object.fromEntries(Object.entries(previous.routineLogs).map(([date, logs]) => {
        const next = { ...logs };
        delete next[id];
        return [date, next];
      }));
      return { ...previous, routines: previous.routines.filter((routine) => routine.id !== id), routineLogs };
    });
    void runRequest(`/api/routines/${encodeURIComponent(id)}`, "DELETE", {});
  };

  const saveNote = (kind: "diary" | "weekly", key: string, text: string) => {
    setData((previous) => {
      if (!previous) return previous;
      const notes = kind === "diary" ? previous.diaries : previous.weeklyNotes;
      const next = { ...notes, [key]: { text, updatedAt: timestampKst() } };
      return kind === "diary" ? { ...previous, diaries: next } : { ...previous, weeklyNotes: next };
    });
    const timerKey = `${kind}:${key}`;
    const previousTimer = noteTimers.current.get(timerKey);
    if (previousTimer) window.clearTimeout(previousTimer);
    noteTimers.current.set(timerKey, window.setTimeout(() => {
      const endpoint = kind === "diary" ? `/api/diary/${key}` : `/api/weekly-notes/${key}`;
      void runRequest(endpoint, "PUT", { content: text }, (result: { updatedAt: string }) => {
        setData((previous) => {
          if (!previous) return previous;
          const notes = kind === "diary" ? previous.diaries : previous.weeklyNotes;
          if (notes[key]?.text !== text) return previous;
          const next = { ...notes, [key]: { text, updatedAt: result.updatedAt } };
          return kind === "diary" ? { ...previous, diaries: next } : { ...previous, weeklyNotes: next };
        });
      });
      noteTimers.current.delete(timerKey);
    }, 350));
  };

  const reset = async () => {
    noteTimers.current.forEach((timer) => window.clearTimeout(timer));
    noteTimers.current.clear();
    setSaveStatus("샘플 불러오는 중");
    try {
      const samples = await queuedRequest<PlannerState>("/api/reset", { method: "POST" });
      setData(samples);
      setError("");
      setSaveStatus("샘플 데이터로 초기화됨");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "샘플을 불러오지 못했습니다.");
      setSaveStatus("저장 실패");
    }
  };

  return {
    data,
    error,
    saveStatus,
    reload,
    updatePrefs,
    addTodoCategory,
    renameTodoCategory,
    deleteTodoCategory,
    addScheduleCategory,
    renameScheduleCategory,
    deleteScheduleCategory,
    addTodo,
    patchTodo,
    deleteTodo,
    addEvent,
    patchEvent,
    deleteEvent,
    addRoutine,
    toggleRoutine,
    deleteRoutine,
    saveNote,
    reset,
  };
}

function Header({
  data,
  onPrefs,
  onReset,
  onOpenSettings,
  settingsOpen,
}: {
  data: PlannerState;
  onPrefs: (values: Partial<PlannerState["prefs"]>) => void;
  onReset: () => void;
  onOpenSettings: () => void;
  settingsOpen: boolean;
}) {
  const date = data.prefs.date;
  const today = todayKst();
  const todayTodos = data.todos.filter((todo) => todo.date === today);
  const todayEvents = data.events.filter((event) => event.date === today);
  const total = todayTodos.length + todayEvents.length;
  const completed = todayTodos.filter((todo) => todo.status === "완료").length + todayEvents.filter((event) => event.done).length;
  const completion = total ? Math.round((completed / total) * 100) : 0;
  const remaining = todayEvents.filter((event) => !event.done).length;
  const hidePetals = data.prefs.theme === "raze";
  const prevNext = (direction: -1 | 1) => {
    if (data.prefs.view === "monthly") onPrefs({ date: shiftMonth(date, direction) });
    else onPrefs({ date: shiftDate(date, direction * (data.prefs.view === "weekly" ? 7 : 1)) });
  };

  return (
    <header className="topbar">
      <section className="topbar-inner">
        <div className="topbar-primary">
          <a className="brand" href="#" onClick={(event) => { event.preventDefault(); onPrefs({ view: "daily" }); }}>Laze/Raze</a>
          <nav className="date-navigation" aria-label="날짜 탐색">
            <Button label="‹" aria-label="이전 날짜" variant="ghost" size="sm" onClick={() => prevNext(-1)} />
            <label className="date-label-picker"><time className="date-label" dateTime={date}>{formatDate(date, true)}</time><input type="date" aria-label="날짜 선택" value={date} onChange={(event) => onPrefs({ date: event.currentTarget.value })} /></label>
            <Button label="›" aria-label="다음 날짜" variant="ghost" size="sm" onClick={() => prevNext(1)} />
            <Button label="오늘" size="sm" onClick={() => onPrefs({ date: today })} />
          </nav>
        </div>
        <div className="desktop-view-tabs">
          <TabList
            value={data.prefs.view}
            onChange={(view) => onPrefs({ view: view as View })}
            size="sm"
          >
            <Tab value="daily" label="일간" />
            <Tab value="weekly" label="주간" />
            <Tab value="monthly" label="월간" />
            <Tab value="components" label="컴포넌트" />
          </TabList>
        </div>
        <nav className="mobile-view-nav" aria-label="보기 전환">
          {(["daily", "weekly", "monthly"] as const).map((view) => {
            const label = view === "daily" ? "일간" : view === "weekly" ? "주간" : "월간";
            const isSelected = data.prefs.view === view;
            return (
              <button type="button" key={view} className={isSelected ? "is-selected" : ""} aria-pressed={isSelected} onClick={() => onPrefs({ view })}>
                {label}
              </button>
            );
          })}
          <button type="button" className={settingsOpen ? "is-selected" : ""} aria-label="설정" aria-haspopup="dialog" aria-expanded={settingsOpen} aria-pressed={settingsOpen} onClick={onOpenSettings}>설정</button>
        </nav>
        <section className="header-metrics" aria-label="오늘 요약">
          <p className="stat-pill"><small>완료율</small><strong>{completion}%</strong></p>
          <p className="stat-pill"><small>남은 일정</small><strong>{remaining}건</strong></p>
        </section>
        <Button
          label={data.prefs.theme === "laze" ? "🌸 Laze" : "⚡ Raze"}
          className="theme-toggle"
          variant="secondary"
          onClick={() => onPrefs({ theme: data.prefs.theme === "laze" ? "raze" : "laze" })}
        />
        <Button label="설정" className="header-settings-button" size="sm" variant="secondary" onClick={onOpenSettings} />
        <section
          className={hidePetals ? "petal-toggle-slot is-hidden" : "petal-toggle-slot"}
          aria-hidden={hidePetals}
        >
          <Switch
            label="꽃잎"
            value={data.prefs.petals !== false}
            onChange={(petals) => onPrefs({ petals })}
            isDisabled={hidePetals}
            size="sm"
          />
        </section>
        <Button
          label="샘플 초기화"
          className="header-reset-button"
          variant="ghost"
          onClick={() => {
            if (window.confirm("샘플 데이터로 돌아갈까요? 직접 수정한 내용은 사라집니다.")) onReset();
          }}
        />
      </section>
    </header>
  );
}

type CategoryActions = Pick<ReturnType<typeof usePlanner>,
  "addTodoCategory" | "renameTodoCategory" | "deleteTodoCategory" |
  "addScheduleCategory" | "renameScheduleCategory" | "deleteScheduleCategory"
>;

function CategoryRow({
  name,
  categories,
  onRename,
  onDelete,
}: {
  name: string;
  categories: string[];
  onRename: (from: string, to: string) => Promise<boolean>;
  onDelete: (name: string) => Promise<boolean>;
}) {
  const [value, setValue] = useState(name);
  const [error, setError] = useState("");

  const save = async () => {
    const cleanName = value.trim();
    if (!cleanName) {
      setError("카테고리 이름은 비워 둘 수 없습니다.");
      return;
    }
    if (cleanName !== name && categories.includes(cleanName)) {
      setError("이미 존재하는 카테고리입니다.");
      return;
    }
    if (cleanName !== name && !await onRename(name, cleanName)) {
      setError("카테고리를 저장하지 못했습니다.");
      return;
    }
    setError("");
  };

  const remove = async () => {
    if (categories.length === 1) {
      setError("카테고리는 하나 이상 유지해야 합니다.");
      return;
    }
    if (!await onDelete(name)) setError("카테고리를 삭제하지 못했습니다.");
  };

  return (
    <li>
      <section className="category-row">
        <TextInput label={name} value={value} onChange={setValue} />
        <Button label="저장" size="sm" variant="secondary" onClick={() => void save()} />
        <Button label="삭제" size="sm" variant="ghost" onClick={() => void remove()} />
      </section>
      {error && <p className="category-error" role="alert">{error}</p>}
    </li>
  );
}

function CategoryManager({
  title,
  categories,
  onAdd,
  onRename,
  onDelete,
}: {
  title: string;
  categories: string[];
  onAdd: (name: string) => Promise<boolean>;
  onRename: (from: string, to: string) => Promise<boolean>;
  onDelete: (name: string) => Promise<boolean>;
}) {
  const [newName, setNewName] = useState("");
  const [error, setError] = useState("");

  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanName = newName.trim();
    if (!cleanName) {
      setError("카테고리 이름은 비워 둘 수 없습니다.");
      return;
    }
    if (categories.includes(cleanName)) {
      setError("이미 존재하는 카테고리입니다.");
      return;
    }
    if (await onAdd(cleanName)) {
      setNewName("");
      setError("");
    } else {
      setError("카테고리를 추가하지 못했습니다.");
    }
  };

  return (
    <section className="category-manager">
      <h3>{title}</h3>
      <ul className="category-list">
        {categories.map((name) => <CategoryRow key={name} name={name} categories={categories} onRename={onRename} onDelete={onDelete} />)}
      </ul>
      {error && <p className="category-error" role="alert">{error}</p>}
      <form className="category-add-row" onSubmit={(event) => void add(event)}>
        <TextInput label="새 카테고리" value={newName} onChange={setNewName} />
        <Button label="추가" size="sm" variant="primary" type="submit" />
      </form>
    </section>
  );
}

function SettingsDialog({
  data,
  onPrefs,
  categoryActions,
  onReset,
  onClose,
}: {
  data: PlannerState;
  onPrefs: (values: Partial<PlannerState["prefs"]>) => void;
  categoryActions: CategoryActions;
  onReset: () => void;
  onClose: () => void;
}) {
  const hidePetals = data.prefs.theme === "raze";
  return (
    <Dialog isOpen aria-label="설정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4} style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
      <section className="settings-dialog-content">
        <header className="dialog-heading"><h2>설정</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <section className="settings-dialog-body">
          <section className="settings-section">
            <h3>테마 및 효과</h3>
            <section className="settings-theme-controls" aria-label="테마">
              <Button label="🌸 Laze" variant={data.prefs.theme === "laze" ? "primary" : "secondary"} onClick={() => onPrefs({ theme: "laze" })} />
              <Button label="⚡ Raze" variant={data.prefs.theme === "raze" ? "primary" : "secondary"} onClick={() => onPrefs({ theme: "raze" })} />
            </section>
            <section className="settings-petal-row">
              <Switch label="꽃잎 효과" value={data.prefs.petals !== false} onChange={(petals) => onPrefs({ petals })} isDisabled={hidePetals} size="sm" />
              <p>꽃잎 효과는 Laze에서만 사용할 수 있습니다.</p>
            </section>
          </section>
          <section className="settings-section" aria-label="카테고리">
            <CategoryManager title="할일 카테고리" categories={data.todoCategories?.length ? data.todoCategories : ["공부", "부동산", "업무", "개인", "기타"]} onAdd={categoryActions.addTodoCategory} onRename={categoryActions.renameTodoCategory} onDelete={categoryActions.deleteTodoCategory} />
            <CategoryManager title="일정 카테고리" categories={data.scheduleCategories?.length ? data.scheduleCategories : ["업무", "개인", "건강", "기타"]} onAdd={categoryActions.addScheduleCategory} onRename={categoryActions.renameScheduleCategory} onDelete={categoryActions.deleteScheduleCategory} />
          </section>
          <section className="settings-section">
            <h3>앱</h3>
            <section className="settings-theme-controls">
              <Button label="컴포넌트 미리보기" variant="secondary" onClick={() => { onPrefs({ view: "components" }); onClose(); }} />
              <Button label="샘플 초기화" variant="ghost" onClick={() => {
                if (window.confirm("샘플 데이터로 돌아갈까요? 직접 수정한 내용은 사라집니다.")) {
                  onReset();
                  onClose();
                }
              }} />
            </section>
          </section>
        </section>
      </section>
    </Dialog>
  );
}

function Petals() {
  return (
    <ul className="petal-layer" aria-hidden="true">
      {Array.from({ length: 14 }, (_, index) => <li className={`petal petal-${index % 7}`} key={index}>✿</li>)}
    </ul>
  );
}

export default function App() {
  const planner = usePlanner();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const data = planner.data;
  const themeMode = data?.prefs.theme === "raze" ? "dark" : "light";

  if (!data) {
    return (
      <Theme theme={neutralTheme} mode={themeMode}>
        <main className="loading-state">
          {planner.error ? <Banner status="error" title="연결할 수 없습니다" description={planner.error} /> : <Spinner label="플래너 불러오는 중" />}
        </main>
      </Theme>
    );
  }

  const views = {
    daily: <DailyView data={data} actions={planner} />,
    weekly: <WeeklyView data={data} actions={planner} />,
    monthly: <MonthlyView data={data} actions={planner} />,
    components: <ComponentGallery />,
  };

  return (
    <Theme theme={neutralTheme} mode={themeMode}>
      <>
        <Header data={data} onPrefs={planner.updatePrefs} onReset={planner.reset} onOpenSettings={() => setSettingsOpen(true)} settingsOpen={settingsOpen} />
        {settingsOpen && <SettingsDialog data={data} onPrefs={planner.updatePrefs} categoryActions={planner} onReset={planner.reset} onClose={() => setSettingsOpen(false)} />}
        {data.prefs.theme === "laze" && data.prefs.petals !== false && <Petals />}
        <main className="app-shell">
          {planner.error && <section className="api-error"><Banner status="error" title="저장하지 못했습니다" description={planner.error} /></section>}
          <p className="visually-hidden" aria-live="polite">현재 시각 {nowKst()} · {monthLabel(data.prefs.date)}</p>
          {views[data.prefs.view]}
        </main>
      </>
    </Theme>
  );
}
