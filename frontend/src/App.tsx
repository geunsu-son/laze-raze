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
import { RAZE_PRESETS, resolveRazePalette, type RazeColorOverrides } from "./razePalettes";
import type { PlannerState, Todo } from "./types";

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
    const root = document.documentElement;
    root.dataset.plannerTheme = data.prefs.theme;
    const palette = resolveRazePalette(data.prefs.razePreset, data.prefs.razeColors);
    const razeVariables = ["bg", "surface", "popover", "border", "border-strong", "primary", "secondary", "tertiary", "warning", "text", "muted", "disabled", "accent-bg", "on-accent"];
    if (data.prefs.theme === "raze") {
      const tokens = {
        bg: palette.bg,
        surface: palette.surface,
        popover: palette.popover,
        border: palette.border,
        "border-strong": palette.borderStrong,
        primary: palette.primary,
        secondary: palette.secondary,
        tertiary: palette.tertiary,
        warning: palette.warning,
        text: palette.text,
        muted: palette.muted,
        disabled: palette.disabled,
        "accent-bg": palette.accentBg,
        "on-accent": palette.onAccent,
      };
      Object.entries(tokens).forEach(([key, value]) => root.style.setProperty(`--raze-${key}`, value));
    } else {
      razeVariables.forEach((key) => root.style.removeProperty(`--raze-${key}`));
    }
    const themeColor = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (themeColor) themeColor.content = data.prefs.theme === "raze" ? palette.bg : "#FAF5EE";
  }, [data?.prefs.theme, data?.prefs.razePreset, data?.prefs.razeColors]);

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

  const addCategory = (name: string) => updateCategories("/api/categories", "POST", { name });
  const renameCategory = (from: string, to: string) => updateCategories("/api/categories", "PATCH", { from, to });
  const deleteCategory = (name: string) => updateCategories("/api/categories", "DELETE", { name });

  const addTodo = async (fields: Pick<Todo, "title" | "category" | "priority"> & Partial<Pick<Todo, "date" | "startTime" | "durationMin" | "memo">>) => {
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
    const optimistic = { ...changes, updatedAt: timestampKst() };
    if (typeof changes.done === "boolean") optimistic.completedAt = changes.done ? timestampKst() : null;
    setData((previous) => previous ? {
      ...previous,
      todos: previous.todos.map((todo) => todo.id === id ? { ...todo, ...optimistic } : todo),
    } : previous);
    void runRequest<Todo>(`/api/todos/${encodeURIComponent(id)}`, "PATCH", changes, (saved) => {
      setData((previous) => previous ? {
        ...previous,
        todos: previous.todos.map((todo) => {
          if (todo.id !== id) return todo;
          const merged = { ...todo, ...saved };
          if (!Object.prototype.hasOwnProperty.call(saved, "startTime") && Object.prototype.hasOwnProperty.call(changes, "startTime")) merged.startTime = changes.startTime;
          if (!Object.prototype.hasOwnProperty.call(saved, "durationMin") && Object.prototype.hasOwnProperty.call(changes, "durationMin")) merged.durationMin = changes.durationMin;
          return merged;
        }),
      } : previous);
    });
  };

  const deleteTodo = (id: string) => {
    setData((previous) => previous ? { ...previous, todos: previous.todos.filter((todo) => todo.id !== id) } : previous);
    void runRequest(`/api/todos/${encodeURIComponent(id)}`, "DELETE", {});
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
    addCategory,
    renameCategory,
    deleteCategory,
    addTodo,
    patchTodo,
    deleteTodo,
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
  const total = todayTodos.length;
  const completed = todayTodos.filter((todo) => todo.done).length;
  const completion = total ? Math.round((completed / total) * 100) : 0;
  const remaining = todayTodos.filter((todo) => !todo.done).length;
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
          <p className="stat-pill"><small>남은 할일</small><strong>{remaining}건</strong></p>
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
  "addCategory" | "renameCategory" | "deleteCategory"
>;

function TrashSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" /></svg>;
}

function SaveSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M5 3h12l4 4v14H3V3h2Zm2 0v6h10V3M7 21v-8h10v8" /></svg>;
}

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
        <input className="category-name-input" aria-label={name + " 카테고리"} value={value} onChange={(event) => setValue(event.currentTarget.value)} />
        <Button label="저장" icon={<SaveSvg />} isIconOnly size="sm" variant="secondary" onClick={() => void save()} />
        <Button label="삭제" icon={<TrashSvg />} isIconOnly size="sm" variant="ghost" onClick={() => void remove()} />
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
  const [activeTab, setActiveTab] = useState<"theme" | "categories" | "other">("theme");
  const hidePetals = data.prefs.theme === "raze";
  const presetId = data.prefs.razePreset ?? "neon-city";
  const palette = resolveRazePalette(presetId, data.prefs.razeColors);
  const colorValues = {
    bg: palette.bg,
    card: palette.surface,
    border: palette.border,
    primary: palette.primary,
    secondary: palette.secondary,
    tertiary: palette.tertiary,
    text: palette.text,
  } satisfies Record<keyof RazeColorOverrides, string>;
  const colorLabels: Record<keyof RazeColorOverrides, string> = {
    bg: "배경",
    card: "카드",
    border: "테두리",
    primary: "메인 강조",
    secondary: "보조 강조",
    tertiary: "3차 강조",
    text: "텍스트",
  };
  const tabId = "settings-tab-" + activeTab;
  const panelId = "settings-panel-" + activeTab;
  return (
    <Dialog isOpen aria-label="설정" onOpenChange={(open) => { if (!open) onClose(); }} width="min(34rem, calc(100vw - 2rem))" maxHeight="min(86vh, 760px)" padding={4} style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}>
      <section className="settings-dialog-content">
        <header className="dialog-heading"><h2>설정</h2><Button label="닫기" variant="ghost" onClick={onClose} /></header>
        <nav className="settings-tabs" role="tablist" aria-label="설정 항목">
          {([ ["theme", "테마"], ["categories", "카테고리"], ["other", "기타"] ] as const).map(([tab, label]) => (
            <button key={tab} type="button" role="tab" id={"settings-tab-" + tab} aria-controls={"settings-panel-" + tab} aria-selected={activeTab === tab} className={activeTab === tab ? "is-selected" : ""} onClick={() => setActiveTab(tab)}>{label}</button>
          ))}
        </nav>
        <section className="settings-dialog-body" role="tabpanel" id={panelId} aria-labelledby={tabId}>
          {activeTab === "theme" && <section className="settings-section">
            <h3>테마 및 효과</h3>
            <section className="settings-theme-controls" aria-label="테마">
              <Button label="🌸 Laze" variant={data.prefs.theme === "laze" ? "primary" : "secondary"} onClick={() => onPrefs({ theme: "laze" })} />
              <Button label="⚡ Raze" variant={data.prefs.theme === "raze" ? "primary" : "secondary"} onClick={() => onPrefs({ theme: "raze" })} />
            </section>
            <section className="settings-petal-row">
              <Switch label="꽃잎 효과" value={data.prefs.petals !== false} onChange={(petals) => onPrefs({ petals })} isDisabled={hidePetals} size="sm" />
              <p>꽃잎 효과는 Laze에서만 사용할 수 있습니다.</p>
            </section>
            {hidePetals && <section className="raze-color-settings">
              <section className="raze-preset-group" aria-labelledby="raze-presets-heading">
                <h3 id="raze-presets-heading">색감 프리셋</h3>
                <ul className="raze-preset-list">
                  {RAZE_PRESETS.map(({ id, name, palette: swatches }) => (
                    <li key={id}>
                      <button type="button" className="raze-preset-button" aria-pressed={presetId === id} onClick={() => onPrefs({ razePreset: id })}>
                        <span className="raze-preset-name">{name}</span>
                        <span className="raze-preset-swatches" aria-hidden="true">
                          {[swatches.bg, swatches.primary, swatches.secondary, swatches.tertiary].map((color) => <i key={color} style={{ backgroundColor: color }} />)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
              <section className="raze-custom-group" aria-labelledby="raze-custom-heading">
                <header className="raze-custom-heading">
                  <h3 id="raze-custom-heading">색 직접 선택</h3>
                  <Button label="기본값으로" variant="ghost" size="sm" onClick={() => onPrefs({ razeColors: {} })} />
                </header>
                <ul className="raze-color-list">
                  {(Object.keys(colorLabels) as (keyof RazeColorOverrides)[]).map((key) => (
                    <li key={key}>
                      <label className="raze-color-picker">
                        <span>{colorLabels[key]}</span>
                        <input
                          type="color"
                          aria-label={colorLabels[key]}
                          value={colorValues[key]}
                          onChange={(event) => onPrefs({ razeColors: { ...data.prefs.razeColors, [key]: event.currentTarget.value.toUpperCase() } })}
                        />
                        <code>{colorValues[key]}</code>
                      </label>
                    </li>
                  ))}
                </ul>
              </section>
            </section>}
          </section>}
          {activeTab === "categories" && <section className="settings-section" aria-label="카테고리">
            <CategoryManager title="카테고리" categories={data.categories} onAdd={categoryActions.addCategory} onRename={categoryActions.renameCategory} onDelete={categoryActions.deleteCategory} />
          </section>}
          {activeTab === "other" && <section className="settings-section">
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
          </section>}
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
