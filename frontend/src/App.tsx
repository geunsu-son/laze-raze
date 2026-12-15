import { useEffect, useRef, useState, type FormEvent } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Theme } from "@astryxdesign/core/theme";
import { Button } from "@astryxdesign/core/Button";
import { Dialog } from "@astryxdesign/core/Dialog";
import { Selector } from "@astryxdesign/core/Selector";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Switch } from "@astryxdesign/core/Switch";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { formatDate, monthLabel, nowKst, shiftDate, shiftMonth, timestampKst, todayKst, weekDates } from "./dates";
import { ComponentGallery } from "./ComponentGallery";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { DailyView, HealthView, MonthlyView, TodoSearch, WeeklyView } from "./PlannerViews";
import { TrashView, type TrashItemType } from "./TrashView";
import { RAZE_PRESETS, resolveRazePalette, type RazeColorOverrides } from "./razePalettes";
import { TagChip } from "./TagChip";
import { TAG_COLOR_PALETTES } from "./tagPalettes";
import { TAG_COLOR_TOKENS, type DiaryEntry, type HealthPhoto, type HealthRecord, type HealthWeek, type InBody, type Meal, type PlannerState, type Tag, type TagColor, type Todo, type Workout } from "./types";

type View = PlannerState["prefs"]["view"];
type PlannerFontFamily = NonNullable<PlannerState["prefs"]["fontFamily"]>;
type BotTokenMetadata = {
  name: string;
  scopes: string[];
  created_at: number;
  last_used_at: number | null;
  expires_at: number | null;
  revoked: boolean;
  revoked_at: number | null;
};

function formatBotTokenDate(value: number): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(value));
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value ?? "";
  return part("year") + "-" + part("month") + "-" + part("day") + " " + part("hour") + ":" + part("minute");
}

const FONT_FAMILY_OPTIONS: { value: PlannerFontFamily; label: string }[] = [
  { value: "noto-sans-kr", label: "Noto Sans KR" },
  { value: "pretendard", label: "Pretendard" },
  { value: "barlow", label: "Barlow" },
];
const FONT_FAMILY_STACKS: Record<PlannerFontFamily, string> = {
  "noto-sans-kr": "'Noto Sans KR', 'Noto Sans', sans-serif",
  pretendard: "'Pretendard Variable', Pretendard, 'Noto Sans KR', sans-serif",
  barlow: "Barlow, 'Noto Sans KR', sans-serif",
};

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

async function fetchTodos(params: URLSearchParams): Promise<Todo[]> {
  const response = await fetch(`/api/todos?${params}`, { cache: "no-store" });
  if (response.status === 404 || response.status === 405) {
    const state = await requestJson<PlannerState>("/api/state");
    const query = params.get("q")?.toLocaleLowerCase();
    const start = params.get("start");
    const end = params.get("end");
    if (params.has("recent")) return state.todos.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)).slice(0, Number(params.get("recent")));
    return state.todos.filter((todo) => query ? `${todo.title} ${todo.memo}`.toLocaleLowerCase().includes(query) : Boolean(todo.date && start && end && todo.date <= end && (todo.endDate ?? todo.date) >= start));
  }
  if (!response.ok) throw new Error(`할 일을 불러오지 못했습니다. (${response.status})`);
  return response.json() as Promise<Todo[]>;
}

export function usePlanner() {
  const [data, setData] = useState<PlannerState | null>(null);
  const [resetEnabled, setResetEnabled] = useState(false);
  const [error, setError] = useState("");
  const [saveStatus, setSaveStatus] = useState("서버에 연결 중");
  const noteTimers = useRef(new Map<string, number>());
  const mutationQueue = useRef<Promise<void>>(Promise.resolve());
  const prefsVersion = useRef<number | undefined>(undefined);
  const todoRevision = useRef(0);
  const loadedMonths = useRef(new Set<string>());
  const [loadingMonth, setLoadingMonth] = useState(false);
  const [kakaoReturn] = useState<{ date: string | null; view: View | null } | null>(() => {
    if (new URLSearchParams(window.location.search).get("kakao") !== "connected") return null;
    const view = sessionStorage.getItem("planner-view");
    return {
      date: sessionStorage.getItem("planner-date"),
      view: view === "daily" || view === "weekly" || view === "monthly" || view === "health" || view === "components" ? view : null,
    };
  });

  const queuedRequest = <T,>(path: string, init: RequestInit) => {
    if (path.startsWith("/api/todos")) todoRevision.current += 1;
    const result = mutationQueue.current.then(async () => {
      const headers = path === "/api/prefs" && prefsVersion.current ? { ...init.headers, "If-Match": `"1-v${prefsVersion.current}"` } : init.headers;
      const saved = await requestJson<T>(path, { ...init, headers });
      if (path === "/api/prefs") prefsVersion.current = (saved as PlannerState["prefs"]).version;
      return saved;
    });
    mutationQueue.current = result.then(() => undefined, () => undefined);
    return result;
  };

  const versionHeaders = (path: string): Record<string, string> => {
    if (!data) return {};
    if (path === "/api/prefs" && data.prefs.version) return { "If-Match": `"1-v${data.prefs.version}"` };
    let id: string | null = null;
    let version: number | undefined;
    const direct = path.match(/^\/api\/(todos|tags|meals|workouts|inbody)\/([^/]+)$/);
    if (direct) {
      id = decodeURIComponent(direct[2]);
      const collection = direct[1];
      const row = collection === "todos" ? data.todos.find((item) => item.id === id)
        : collection === "tags" ? data.tags.find((item) => item.id === id)
          : collection === "meals" ? data.meals.find((item) => item.id === id)
            : collection === "workouts" ? data.workouts.find((item) => item.id === id)
              : data.inbody.find((item) => item.id === id);
      version = row?.version;
    } else {
      const weeklyNote = path.match(/^\/api\/weekly-notes\/([^/]+)$/);
      const healthWeek = path.match(/^\/api\/health-weeks\/([^/]+)$/);
      if (weeklyNote) {
        id = decodeURIComponent(weeklyNote[1]);
        version = data.weeklyNotes[id]?.version;
      } else if (healthWeek) {
        id = decodeURIComponent(healthWeek[1]);
        version = data.healthWeeks[id]?.version;
      }
    }
    return id && version ? { "If-Match": `"${id}-v${version}"` } : {};
  };

  const reload = async (preserveView = false, restoreKakaoView = false) => {
    try {
      const navigation = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
      const restoredDate = navigation?.type === "reload" ? sessionStorage.getItem("planner-date") : null;
      const targetDate = data?.prefs.date ?? kakaoReturn?.date ?? restoredDate ?? todayKst();
      const start = shiftDate(`${targetDate.slice(0, 7)}-01`, -7);
      const end = shiftDate(`${shiftMonth(targetDate.slice(0, 7) + "-01", 1)}`, 6);
      const next = await requestJson<PlannerState>(`/api/state?start=${start}&end=${end}`);
      prefsVersion.current = next.prefs.version;
      loadedMonths.current = new Set([targetDate.slice(0, 7)]);
      setData((previous) => ({ ...next, todos: previous ? [...previous.todos.filter((todo) => !todo.date || todo.date > end || (todo.endDate ?? todo.date) < start), ...next.todos] : next.todos, prefs: { ...next.prefs, date: previous?.prefs.date ?? kakaoReturn?.date ?? restoredDate ?? todayKst(), view: previous?.prefs.view ?? (preserveView ? kakaoReturn?.view ?? next.prefs.view : (restoreKakaoView ? kakaoReturn?.view : null) ?? next.prefs.view) } }));
      setError("");
      setSaveStatus("저장됨");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "플래너를 불러오지 못했습니다.");
      setSaveStatus("연결 확인 필요");
    }
  };

  useEffect(() => {
    void reload(false, true);
    void requestJson<{ resetEnabled?: boolean }>("/api/health")
      .then((health) => setResetEnabled(health.resetEnabled === true))
      .catch(() => setResetEnabled(false));
    return () => noteTimers.current.forEach((timer) => window.clearTimeout(timer));
  }, []);

  useEffect(() => {
    if (!data) return;
    const current = data.prefs.date.slice(0, 7);
    let cancelled = false;
    const load = async (month: string) => {
      if (loadedMonths.current.has(month)) return;
      const first = `${month}-01`;
      const start = shiftDate(first, -7);
      const end = shiftDate(shiftMonth(first, 1), 6);
      const revision = todoRevision.current;
      const rows = await fetchTodos(new URLSearchParams({ start, end }));
      if (cancelled) return;
      if (revision !== todoRevision.current) { await mutationQueue.current; return load(month); }
      setData((previous) => previous ? { ...previous, todos: [...previous.todos.filter((todo) => !rows.some((row) => row.id === todo.id)), ...rows] } : previous);
      loadedMonths.current.add(month);
    };
    const run = async () => {
      try {
        if (!loadedMonths.current.has(current)) setLoadingMonth(true);
        await load(current);
        if (cancelled) return;
        setLoadingMonth(false);
        await Promise.all([load(shiftMonth(`${current}-01`, -1).slice(0, 7)), load(shiftMonth(`${current}-01`, 1).slice(0, 7)), load(todayKst().slice(0, 7))]);
      } catch (reason) {
        if (!cancelled) { setLoadingMonth(false); setError(reason instanceof Error ? reason.message : "할 일을 불러오지 못했습니다."); }
      }
    };
    void run();
    return () => { cancelled = true; };
  }, [data?.prefs.date.slice(0, 7)]);

  const searchTodos = async (query: string) => {
    const revision = todoRevision.current;
    const rows = await fetchTodos(new URLSearchParams(query ? { q: query } : { recent: "10" }));
    if (revision === todoRevision.current) setData((previous) => previous ? { ...previous, todos: [...previous.todos.filter((todo) => !rows.some((row) => row.id === todo.id)), ...rows] } : previous);
    return rows;
  };

  useEffect(() => {
    if (data) {
      sessionStorage.setItem("planner-date", data.prefs.date);
      sessionStorage.setItem("planner-view", data.prefs.view);
    }
  }, [data?.prefs.date, data?.prefs.view]);

  useEffect(() => {
    if (!data) return;
    const root = document.documentElement;
    root.dataset.plannerTheme = data.prefs.theme;
    const fontFamily = data.prefs.fontFamily ?? "noto-sans-kr";
    root.style.setProperty("--planner-font-family", FONT_FAMILY_STACKS[fontFamily]);
    const palette = resolveRazePalette(data.prefs.razePreset, data.prefs.razeColors);
    Object.entries(TAG_COLOR_PALETTES[data.prefs.theme]).forEach(([name, swatch]) => {
      root.style.setProperty(`--tag-${name}-bg`, swatch.bg);
      root.style.setProperty(`--tag-${name}-ink`, swatch.ink);
      root.style.setProperty(`--tag-${name}-dot`, swatch.dot);
    });
    const razeVariables = ["bg", "surface", "popover", "border", "primary", "secondary", "tertiary", "warning", "text", "muted", "disabled", "accent-bg", "on-accent"];
    if (data.prefs.theme === "raze") {
      const tokens = {
        bg: palette.bg,
        surface: palette.surface,
        popover: palette.popover,
        border: palette.border,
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
  }, [data?.prefs.theme, data?.prefs.fontFamily, data?.prefs.razePreset, data?.prefs.razeColors]);

  const runRequest = async <T,>(path: string, method: string, body: unknown, onSuccess?: (result: T) => void) => {
    setSaveStatus("저장 중");
    try {
      const result = await queuedRequest<T>(path, { method, body: JSON.stringify(body), headers: versionHeaders(path) });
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
    if (values.date && !loadedMonths.current.has(values.date.slice(0, 7))) setLoadingMonth(true);
    setData((previous) => previous ? { ...previous, prefs: { ...previous.prefs, ...values } } : previous);
    void runRequest<PlannerState["prefs"]>("/api/prefs", "PUT", values, (saved) => {
      setData((previous) => previous ? { ...previous, prefs: { ...previous.prefs, version: saved.version } } : previous);
    });
  };

  const addTag = async (fields: Pick<Tag, "name"> & Partial<Pick<Tag, "memo" | "color">>) => {
    setSaveStatus("저장 중");
    try {
      const created = await queuedRequest<Tag>("/api/tags", { method: "POST", body: JSON.stringify(fields) });
      setData((previous) => previous ? { ...previous, tags: [...previous.tags, created] } : previous);
      setError("");
      setSaveStatus("저장됨");
      return created;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "태그를 추가하지 못했습니다.");
      setSaveStatus("저장 실패");
      return null;
    }
  };

  const patchTag = (id: string, changes: Partial<Pick<Tag, "name" | "memo" | "color" | "archived" | "order">>) =>
    runRequest<Tag>(`/api/tags/${encodeURIComponent(id)}`, "PATCH", changes, (saved) => {
      setData((previous) => previous ? { ...previous, tags: previous.tags.map((tag) => tag.id === id ? saved : tag) } : previous);
    });

  const deleteTag = (id: string) => runRequest(`/api/tags/${encodeURIComponent(id)}`, "DELETE", {}, () => {
    setData((previous) => previous ? {
      ...previous,
      tags: previous.tags.filter((tag) => tag.id !== id),
      todos: previous.todos.map((todo) => {
        const tagIds = todo.tagIds.filter((tagId) => tagId !== id);
        return { ...todo, tagIds, primaryTagId: todo.primaryTagId === id ? tagIds[0] ?? null : todo.primaryTagId };
      }),
    } : previous);
  });

  const addTodo = async (fields: Pick<Todo, "title" | "important"> & Partial<Pick<Todo, "date" | "startTime" | "endDate" | "endTime" | "durationMin" | "memo" | "tagIds" | "primaryTagId">>) => {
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
    if (!window.confirm("삭제하시겠습니까?\n할일은 휴지통으로 이동합니다.")) return false;
    setData((previous) => previous ? { ...previous, todos: previous.todos.filter((todo) => todo.id !== id) } : previous);
    void runRequest(`/api/todos/${encodeURIComponent(id)}`, "DELETE", {});
    return true;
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
    if (!window.confirm("삭제하시겠습니까?")) return;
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

  const saveNote = (kind: "weekly", key: string, text: string) => {
    setData((previous) => {
      if (!previous) return previous;
      return { ...previous, weeklyNotes: { ...previous.weeklyNotes, [key]: { text, updatedAt: timestampKst() } } };
    });
    const timerKey = `${kind}:${key}`;
    const previousTimer = noteTimers.current.get(timerKey);
    if (previousTimer) window.clearTimeout(previousTimer);
    noteTimers.current.set(timerKey, window.setTimeout(() => {
      void runRequest(`/api/weekly-notes/${key}`, "PUT", { content: text }, (result: { updatedAt: string; version: number }) => {
        setData((previous) => {
          if (!previous) return previous;
          if (previous.weeklyNotes[key]?.text !== text) return previous;
          return { ...previous, weeklyNotes: { ...previous.weeklyNotes, [key]: { text, updatedAt: result.updatedAt, version: result.version } } };
        });
      });
      noteTimers.current.delete(timerKey);
    }, 350));
  };

  const saveDiary = (key: string, notes: DiaryEntry[]) => {
    setData((previous) => previous ? { ...previous, diaries: { ...previous.diaries, [key]: notes } } : previous);
    const timerKey = `diary:${key}`;
    const previousTimer = noteTimers.current.get(timerKey);
    if (previousTimer) window.clearTimeout(previousTimer);
    noteTimers.current.set(timerKey, window.setTimeout(() => {
      void runRequest(`/api/diary/${key}`, "PUT", { notes }, (result: { notes: DiaryEntry[] }) => {
        setData((previous) => {
          if (!previous) return previous;
          const current = previous.diaries[key] ?? [];
          const unchanged = current.length === notes.length && current.every((entry, index) => entry.id === notes[index]?.id && entry.text === notes[index]?.text && entry.updatedAt === notes[index]?.updatedAt);
          return unchanged ? { ...previous, diaries: { ...previous.diaries, [key]: result.notes } } : previous;
        });
      });
      noteTimers.current.delete(timerKey);
    }, 350));
  };

  const saveHealthWeek = async (week: string, fields: Pick<HealthWeek, "summary" | "comment">) => {
    try {
      const path = `/api/health-weeks/${week}`;
      const record = await queuedRequest<HealthWeek>(path, { method: "PUT", body: JSON.stringify(fields), headers: versionHeaders(path) });
      setData((previous) => previous ? { ...previous, healthWeeks: { ...previous.healthWeeks, [week]: record } } : previous);
      setError("");
      setSaveStatus("저장됨");
      return record;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "주간 건강 요약을 저장하지 못했습니다.");
      setSaveStatus("저장 실패");
      void reload();
      return null;
    }
  };

  const saveHealthRecord = async <T extends HealthRecord>(collection: "meals" | "workouts" | "inbody", id: string | null, method: "POST" | "PATCH", fields: Partial<T>) => {
    try {
      const path = id ? `/api/${collection}/${encodeURIComponent(id)}` : `/api/${collection}`;
      const record = await queuedRequest<T>(path, { method, body: JSON.stringify(fields), headers: versionHeaders(path) });
      setData((previous) => {
        if (!previous) return previous;
        const records = previous[collection] as unknown as T[];
        const exists = records.some((item) => item.id === record.id);
        return { ...previous, [collection]: exists ? records.map((item) => item.id === record.id ? record : item) : [...records, record] } as PlannerState;
      });
      setError("");
      setSaveStatus("저장됨");
      return record;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "건강 기록을 저장하지 못했습니다.");
      setSaveStatus("저장 실패");
      void reload();
      return null;
    }
  };

  const removeHealthRecord = (collection: "meals" | "workouts" | "inbody", id: string) => {
    if (!window.confirm("삭제하시겠습니까?\n기록은 휴지통으로 이동합니다.")) return;
    return runRequest(`/api/${collection}/${encodeURIComponent(id)}`, "DELETE", {}, () => {
      setData((previous) => previous ? { ...previous, [collection]: previous[collection].filter((item) => item.id !== id) } as PlannerState : previous);
    });
  };

  const restoreTrashItem = async (type: TrashItemType, id: string) => {
    const restored = await runRequest<{ ok: boolean }>(`/api/trash/${type}/${encodeURIComponent(id)}/restore`, "POST", {});
    if (restored) await reload();
    return restored;
  };

  const uploadHealthPhoto = async (file: File): Promise<HealthPhoto | null> => {
    const form = new FormData();
    form.append("file", file);
    try {
      const response = await fetch("/api/media", { method: "POST", body: form, cache: "no-store" });
      if (!response.ok) {
        const body = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(body?.detail || `요청 실패 (${response.status})`);
      }
      return await response.json() as HealthPhoto;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "사진을 업로드하지 못했습니다.");
      setSaveStatus("저장 실패");
      return null;
    }
  };

  const reset = async () => {
    noteTimers.current.forEach((timer) => window.clearTimeout(timer));
    noteTimers.current.clear();
    setSaveStatus("샘플 불러오는 중");
    try {
      const samples = await queuedRequest<PlannerState>("/api/reset", { method: "POST", body: JSON.stringify({ confirm: "RESET-ALL-DATA" }) });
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
    loadingMonth,
    resetEnabled,
    error,
    saveStatus,
    reload,
    updatePrefs,
    addTag,
    patchTag,
    deleteTag,
    addTodo,
    patchTodo,
    deleteTodo,
    addRoutine,
    toggleRoutine,
    deleteRoutine,
    saveNote,
    saveDiary,
    saveHealthWeek,
    addMeal: (fields: Partial<Meal>) => saveHealthRecord<Meal>("meals", null, "POST", fields),
    patchMeal: (id: string, fields: Partial<Meal>) => saveHealthRecord<Meal>("meals", id, "PATCH", fields),
    deleteMeal: (id: string) => removeHealthRecord("meals", id),
    addWorkout: (fields: Partial<Workout>) => saveHealthRecord<Workout>("workouts", null, "POST", fields),
    patchWorkout: (id: string, fields: Partial<Workout>) => saveHealthRecord<Workout>("workouts", id, "PATCH", fields),
    deleteWorkout: (id: string) => removeHealthRecord("workouts", id),
    addInBody: (fields: Partial<InBody>) => saveHealthRecord<InBody>("inbody", null, "POST", fields),
    patchInBody: (id: string, fields: Partial<InBody>) => saveHealthRecord<InBody>("inbody", id, "PATCH", fields),
    deleteInBody: (id: string) => removeHealthRecord("inbody", id),
    restoreTrashItem,
    searchTodos,
    uploadHealthPhoto,
    reset,
  };
}

function Header({
  data,
  resetEnabled,
  onPrefs,
  onReset,
  onOpenSettings,
  onOpenSearch,
  onCloseTrash,
  settingsOpen,
  trashOpen,
}: {
  data: PlannerState;
  resetEnabled: boolean;
  onPrefs: (values: Partial<PlannerState["prefs"]>) => void;
  onReset: () => void;
  onOpenSettings: () => void;
  onOpenSearch: () => void;
  onCloseTrash: () => void;
  settingsOpen: boolean;
  trashOpen: boolean;
}) {
  const date = data.prefs.date;
  const view = data.prefs.view;
  const today = todayKst();
  const isMonthly = view === "monthly" || view === "health";
  const isWeekView = view === "weekly";
  const periodWeek = isWeekView ? weekDates(date) : null;
  const weekEndLabel = periodWeek ? new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    month: "long",
    day: "numeric",
    ...(periodWeek[0].slice(0, 4) !== periodWeek[6].slice(0, 4) ? { year: "numeric" as const } : {}),
  }).format(new Date(`${periodWeek[6]}T00:00:00+09:00`)) : "";
  const periodLabel = isMonthly ? monthLabel(date) : periodWeek ? `${formatDate(periodWeek[0])} – ${weekEndLabel}` : formatDate(date, true);
  const compactPeriodLabel = isMonthly ? monthLabel(date) : periodWeek ? `${periodWeek[0].slice(0, 4)}년 ${periodWeek[0].slice(5).replace("-", "/")}–${periodWeek[0].slice(0, 4) !== periodWeek[6].slice(0, 4) ? `${periodWeek[6].slice(0, 4)}년 ` : ""}${periodWeek[6].slice(5).replace("-", "/")}` : formatDate(date, true);
  const jumpLabel = isMonthly ? "이번 달" : isWeekView ? "이번 주" : "오늘";
  const previousLabel = isMonthly ? "이전 달" : isWeekView ? "이전 주" : "이전 날짜";
  const nextLabel = isMonthly ? "다음 달" : isWeekView ? "다음 주" : "다음 날짜";
  const todayTodos = data.todos.filter((todo) => todo.date && todo.date <= today && (todo.endDate ?? todo.date) >= today && !(todo.startTime && todo.endDate === today && todo.endDate !== todo.date && todo.endTime === "00:00"));
  const total = todayTodos.length;
  const completed = todayTodos.filter((todo) => todo.done).length;
  const completion = total ? Math.round((completed / total) * 100) : 0;
  const remaining = todayTodos.filter((todo) => !todo.done).length;
  const prevNext = (direction: -1 | 1) => {
    if (isMonthly) onPrefs({ date: shiftMonth(date, direction) });
    else onPrefs({ date: shiftDate(date, direction * (isWeekView ? 7 : 1)) });
  };
  return (
    <header className="topbar">
      <section className="topbar-inner">
        <div className="topbar-primary">
          <a className="brand" href="#" onClick={(event) => { event.preventDefault(); onCloseTrash(); onPrefs({ view: "daily" }); }}>Laze/Raze</a>
          <nav className="date-navigation" aria-label="기간 탐색">
            <span className="date-navigation-period">
              <Button label="‹" aria-label={previousLabel} variant="secondary" size="sm" onClick={() => prevNext(-1)} />
              <label className="date-label-picker"><span className="date-label date-label-full">{periodLabel}</span><span className="date-label date-label-compact">{compactPeriodLabel}</span><input type="date" aria-label="날짜 선택" value={date} onClick={(event) => event.currentTarget.showPicker?.()} onChange={(event) => onPrefs({ date: event.currentTarget.value })} /></label>
              <Button label="›" aria-label={nextLabel} variant="secondary" size="sm" onClick={() => prevNext(1)} />
            </span>
            <Button className="date-navigation-jump" label={jumpLabel} size="sm" variant="secondary" onClick={() => onPrefs({ date: today })} />
          </nav>
        </div>
        <div className="desktop-view-tabs">
          <TabList
            value={data.prefs.view}
            onChange={(view) => { onCloseTrash(); onPrefs({ view: view as View }); }}
            size="sm"
          >
            <Tab value="daily" label="일간" />
            <Tab value="weekly" label="주간" />
            <Tab value="monthly" label="월간" />
            <Tab value="health" label="건강" />
            <Tab value="components" label="컴포넌트" />
          </TabList>
        </div>
        <nav className="mobile-view-nav" aria-label="보기 전환">
          {([ ["daily", "☀", "일간"], ["weekly", "▦", "주간"], ["monthly", "◫", "월간"], ["health", "♥", "건강"] ] as const).map(([view, icon, label]) => {
            const isSelected = data.prefs.view === view;
            return (
              <button type="button" key={view} className={!trashOpen && isSelected ? "is-selected" : ""} aria-pressed={!trashOpen && isSelected} onClick={() => { onCloseTrash(); onPrefs({ view }); }}>
                <small aria-hidden="true">{icon}</small>{label}
              </button>
            );
          })}
          <button type="button" className={settingsOpen ? "is-selected" : ""} aria-label="설정" aria-haspopup="dialog" aria-expanded={settingsOpen} aria-pressed={settingsOpen} onClick={onOpenSettings}><small aria-hidden="true">⚙</small>설정</button>
        </nav>
        <section className="header-metrics" aria-label="오늘 요약">
          <p className="stat-pill"><small>완료율</small><strong>{completion}%</strong></p>
          <p className="stat-pill"><small>남은 할일</small><strong>{remaining}건</strong></p>
        </section>
        {resetEnabled && <Button
          label="샘플 초기화"
          className="header-reset-button"
          variant="secondary"
          onClick={() => {
            if (window.confirm("샘플 데이터로 돌아갈까요? 직접 수정한 내용은 사라집니다.")) onReset();
          }}
        />}
        <Button label="검색" className="header-search-button" size="sm" variant="secondary" onClick={onOpenSearch} />
        <Button label="설정" className="header-settings-button" size="sm" variant="secondary" onClick={onOpenSettings} />
      </section>
    </header>
  );
}

type TagActions = Pick<ReturnType<typeof usePlanner>, "addTag" | "patchTag" | "deleteTag">;

function TrashSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18M8 6V4h8v2m3 0-.9 14H5.9L5 6m4 4v6m6-6v6" /></svg>;
}

function PencilSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="m16 4 4 4M4 20l4.2-.8L19 8.4a2.1 2.1 0 0 0-3-3L5.2 16.2 4 20Z" /></svg>;
}

function SaveSvg() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M5 3h12l4 4v14H3V3h2Zm2 0v6h10V3M7 21v-8h10v8" /></svg>;
}

const tagColorLabels: Record<TagColor, string> = {
  rose: "장미 · rose", sage: "세이지 · sage", sky: "하늘 · sky", amber: "호박 · amber",
  violet: "보라 · violet", slate: "슬레이트 · slate", coral: "코랄 · coral", teal: "청록 · teal",
};

function TagManager({ data, actions }: { data: PlannerState; actions: TagActions }) {
  const [newName, setNewName] = useState("");
  const [newColor, setNewColor] = useState<TagColor>(TAG_COLOR_TOKENS[data.tags.length % TAG_COLOR_TOKENS.length]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ name: string; memo: string; color: TagColor }>({ name: "", memo: "", color: "rose" });
  const sortedTags = data.tags.slice().sort((a, b) => a.order - b.order);
  const activeTags = sortedTags.filter((tag) => !tag.archived);
  const archivedTags = sortedTags.filter((tag) => tag.archived);

  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanName = newName.trim();
    if (!cleanName) return;
    const created = await actions.addTag({ name: cleanName, memo: "", color: newColor });
    if (created) {
      setNewName("");
      setNewColor(TAG_COLOR_TOKENS[(data.tags.length + 1) % TAG_COLOR_TOKENS.length]);
    }
  };

  const startEditing = (tag: Tag) => {
    setExpandedId(tag.id);
    setEditingId(tag.id);
    setDraft({ name: tag.name, memo: tag.memo, color: tag.color });
  };

  const saveEdit = async (event: FormEvent<HTMLFormElement>, tagId: string) => {
    event.preventDefault();
    if (!draft.name.trim()) return;
    if (await actions.patchTag(tagId, { ...draft, name: draft.name.trim() })) setEditingId(null);
  };

  const renderTag = (tag: Tag) => {
    const linked = data.todos.filter((todo) => todo.tagIds.includes(tag.id));
    const openTodos = linked.filter((todo) => !todo.done);
    const doneTodos = linked.filter((todo) => todo.done);
    const expanded = expandedId === tag.id;
    const editing = editingId === tag.id;
    return <li className={`tag-list-row${tag.archived ? " is-archived" : ""}`} key={tag.id}>
      <section className="tag-row-heading">
        <button className="tag-row-summary" type="button" aria-expanded={expanded} onClick={() => { setExpandedId(expanded ? null : tag.id); setEditingId(null); }}>
          <TagChip tag={tag} />
          <span className="tag-row-memo">{tag.memo || "메모 없음"}</span>
          <span className="tag-row-count">남은 {openTodos.length} / {linked.length}</span>
        </button>
        <Button label="태그 수정" icon={<PencilSvg />} isIconOnly size="sm" variant="secondary" onClick={() => startEditing(tag)} />
        <Button label={tag.archived ? "보관 취소" : "보관"} size="sm" variant="secondary" onClick={() => void actions.patchTag(tag.id, { archived: !tag.archived })} />
        <Button label="태그 삭제" icon={<TrashSvg />} isIconOnly size="sm" variant="secondary" onClick={() => {
          if (window.confirm(`「${tag.name}」 태그를 삭제할까요? 연결된 할일에서도 제거됩니다.`)) void actions.deleteTag(tag.id);
        }} />
      </section>
      {expanded && <section className="tag-row-detail">
        {editing ? <form className="tag-edit-form" onSubmit={(event) => void saveEdit(event, tag.id)}>
          <label className="tag-form-field"><span>이름</span><input className="tag-text-input" value={draft.name} maxLength={30} onChange={(event) => setDraft({ ...draft, name: event.currentTarget.value })} /></label>
          <label className="tag-form-field"><span>색</span><select className="tag-select" value={draft.color} onChange={(event) => setDraft({ ...draft, color: event.currentTarget.value as TagColor })}>{TAG_COLOR_TOKENS.map((color) => <option key={color} value={color}>{tagColorLabels[color]}</option>)}</select></label>
          <label className="tag-form-field"><span>메모</span><textarea className="tag-textarea" value={draft.memo} onChange={(event) => setDraft({ ...draft, memo: event.currentTarget.value })} rows={3} /></label>
          <footer className="tag-form-actions"><Button label="저장" icon={<SaveSvg />} size="sm" variant="primary" type="submit" /><Button label="취소" size="sm" variant="secondary" type="button" onClick={() => setEditingId(null)} /></footer>
        </form> : <>
          <section className="tag-linked-section">
            <h4>연결된 할일 · 남은 {openTodos.length}</h4>
            {openTodos.length ? <ul className="tag-linked-list">{openTodos.map((todo) => <li key={todo.id}><strong>{todo.title}</strong>{todo.date && <time>{formatDate(todo.date)}</time>}{todo.primaryTagId === tag.id && <small>대표</small>}</li>)}</ul> : <p className="tag-empty-copy">남은 할일이 없습니다.</p>}
          </section>
          {doneTodos.length > 0 && <details className="tag-completed-list"><summary>완료 {doneTodos.length}개</summary><ul className="tag-linked-list">{doneTodos.map((todo) => <li key={todo.id}><strong>{todo.title}</strong>{todo.date && <time>{formatDate(todo.date)}</time>}</li>)}</ul></details>}
        </>}
      </section>}
    </li>;
  };

  return (
    <section className="tag-manager">
      <form className="tag-create-form" onSubmit={(event) => void add(event)}>
        <label className="tag-form-field"><span>새 태그</span><input className="tag-text-input" value={newName} maxLength={30} onChange={(event) => setNewName(event.currentTarget.value)} /></label>
        <label className="tag-form-field"><span>색</span><select className="tag-select" value={newColor} onChange={(event) => setNewColor(event.currentTarget.value as TagColor)}>{TAG_COLOR_TOKENS.map((color) => <option key={color} value={color}>{tagColorLabels[color]}</option>)}</select></label>
        <Button label="추가" size="sm" variant="primary" type="submit" />
      </form>
      <ul className="tag-list">{activeTags.map(renderTag)}</ul>
      {archivedTags.length > 0 && <details className="archived-tags"><summary>보관된 태그 {archivedTags.length}</summary><ul className="tag-list">{archivedTags.map(renderTag)}</ul></details>}
    </section>
  );
}

function SettingsDialog({
  data,
  resetEnabled,
  onPrefs,
  tagActions,
  routineActions,
  onReset,
  onClose,
  onOpenTrash,
}: {
  data: PlannerState;
  resetEnabled: boolean;
  onPrefs: (values: Partial<PlannerState["prefs"]>) => void;
  tagActions: TagActions;
  routineActions: Pick<ReturnType<typeof usePlanner>, "addRoutine" | "deleteRoutine">;
  onReset: () => void;
  onClose: () => void;
  onOpenTrash: () => void;
}) {
  const [activeTab, setActiveTab] = useState<"theme" | "tags" | "routines" | "other">("theme");
  const [routineName, setRoutineName] = useState("");
  const [baselineInput, setBaselineInput] = useState(String(data.prefs.kcalBaseline ?? 2200));
  const [baselineError, setBaselineError] = useState("");
  const [botTokens, setBotTokens] = useState<BotTokenMetadata[]>([]);
  const [botTokenListState, setBotTokenListState] = useState<"loading" | "loaded" | "failed">("loading");
  useEffect(() => {
    let active = true;
    void requestJson<BotTokenMetadata[]>("/api/bot-tokens")
      .then((records) => {
        if (!active) return;
        setBotTokens(records);
        setBotTokenListState("loaded");
      })
      .catch(() => {
        if (active) setBotTokenListState("failed");
      });
    return () => { active = false; };
  }, []);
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
        <header className="dialog-heading"><h2>설정</h2><section className="settings-header-actions"><Button label="휴지통" variant="secondary" onClick={onOpenTrash} /></section></header>
        <nav className="settings-tabs" role="tablist" aria-label="설정 항목">
          {([ ["theme", "테마"], ["tags", "태그"], ["routines", "루틴"], ["other", "기타"] ] as const).map(([tab, label]) => (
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
            <Selector label="글꼴" options={FONT_FAMILY_OPTIONS} value={data.prefs.fontFamily ?? "noto-sans-kr"} onChange={(fontFamily) => { if (fontFamily) onPrefs({ fontFamily: fontFamily as PlannerFontFamily }); }} description="앱 전체에 적용됩니다." />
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
                  <Button label="기본값으로" variant="secondary" size="sm" onClick={() => onPrefs({ razeColors: {} })} />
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
          {activeTab === "tags" && <section className="settings-section" aria-label="태그">
            <TagManager data={data} actions={tagActions} />
          </section>}
          {activeTab === "routines" && <section className="settings-section" aria-label="루틴">
            <h3>루틴 관리</h3>
            {data.routines.length > 0 && <ul className="routine-list">{data.routines.map((routine) => <li className="routine-row" key={routine.id}><span>{routine.name}</span><Button label="삭제" variant="secondary" size="sm" onClick={() => routineActions.deleteRoutine(routine.id)} /></li>)}</ul>}
            <form className="quick-add routine-settings-add" onSubmit={async (event) => { event.preventDefault(); if (routineName.trim() && await routineActions.addRoutine(routineName.trim())) setRoutineName(""); }}>
              <label className="planner-date-field"><span>루틴 추가</span><input className="planner-date-control" value={routineName} onChange={(event) => setRoutineName(event.currentTarget.value)} placeholder="매일 반복할 일" /></label><Button label="추가" type="submit" variant="secondary" />
            </form>
          </section>}
          {activeTab === "other" && <section className="settings-section">
            <h3>앱</h3>
            <Selector
              label="월간 캘린더 시작 요일"
              options={[{ value: "sunday", label: "일요일" }, { value: "monday", label: "월요일" }]}
              value={data.prefs.monthWeekStartsOn ?? "sunday"}
              onChange={(value) => { if (value === "sunday" || value === "monday") onPrefs({ monthWeekStartsOn: value }); }}
              description="월간 캘린더의 첫 번째 요일을 선택합니다."
            />
            <section className="settings-theme-controls">
              <Button label="컴포넌트 미리보기" variant="secondary" onClick={() => { onPrefs({ view: "components" }); onClose(); }} />
              {resetEnabled && <Button label="샘플 초기화" variant="secondary" onClick={() => {
                if (window.confirm("샘플 데이터로 돌아갈까요? 직접 수정한 내용은 사라집니다.")) {
                  onReset();
                  onClose();
                }
              }} />}
            </section>
            <form className="settings-baseline-form" onSubmit={(event) => {
              event.preventDefault();
              const baseline = Number(baselineInput);
              if (!Number.isInteger(baseline) || baseline < 1000 || baseline > 5000) {
                setBaselineError("하루 기준은 1,000~5,000 사이의 정수여야 합니다.");
                return;
              }
              setBaselineError("");
              onPrefs({ kcalBaseline: baseline });
            }}>
              <label className="planner-date-field"><span>하루 kcal 기준</span><input className="planner-date-control" aria-label="하루 kcal 기준" type="number" min={1000} max={5000} step={1} value={baselineInput} onChange={(event) => { setBaselineInput(event.currentTarget.value); setBaselineError(""); }} /></label>
              <Button label="기준 저장" type="submit" variant="secondary" />
              {baselineError && <p className="settings-baseline-error" role="alert">{baselineError}</p>}
            </form>
            <section className="settings-section bot-token-section" aria-label="운용 중인 봇 키">
              <h3>운용 중인 봇 키</h3>
              {botTokenListState === "loading" && <p className="bot-token-message">불러오는 중…</p>}
              {botTokenListState === "failed" && <p className="bot-token-message" role="alert">봇 키 목록을 불러오지 못했어요.</p>}
              {botTokenListState === "loaded" && botTokens.length === 0 && <p className="bot-token-message">발급된 봇 키가 없어요</p>}
              {botTokenListState === "loaded" && botTokens.length > 0 && <table className="bot-token-table" aria-label="운용 중인 봇 키 목록">
                <thead>
                  <tr>
                    <th scope="col">이름</th>
                    <th scope="col">권한</th>
                    <th scope="col">발급일</th>
                    <th scope="col">마지막 사용</th>
                    <th scope="col">만료</th>
                    <th scope="col">상태</th>
                  </tr>
                </thead>
                <tbody>
                  {botTokens.map((token) => (
                    <tr key={token.name}>
                      <td data-label="이름">{token.name}</td>
                      <td data-label="권한">{token.scopes.length ? token.scopes.join(", ") : "-"}</td>
                      <td data-label="발급일"><time dateTime={new Date(token.created_at).toISOString()}>{formatBotTokenDate(token.created_at)}</time></td>
                      <td data-label="마지막 사용">{token.last_used_at === null ? "-" : <time dateTime={new Date(token.last_used_at).toISOString()}>{formatBotTokenDate(token.last_used_at)}</time>}</td>
                      <td data-label="만료">{token.expires_at === null ? "없음" : <time dateTime={new Date(token.expires_at).toISOString()}>{formatBotTokenDate(token.expires_at)}</time>}</td>
                      <td data-label="상태"><strong className={token.revoked ? "bot-token-revoked" : "bot-token-active"}>{token.revoked ? "폐기됨" : "사용 중"}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>}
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
  const [searchOpen, setSearchOpen] = useState(false);
  const [trashOpen, setTrashOpen] = useState(false);
  const [kakaoResult, setKakaoResult] = useState<{ ok: boolean; message: string } | null>(null);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get("kakao") !== "connected") return;
    const id = sessionStorage.getItem("kakao-pending-todo");
    sessionStorage.removeItem("kakao-pending-todo");
    url.searchParams.delete("kakao");
    window.history.replaceState(null, "", url);
    if (!id) return;
    void requestJson<{ updated: boolean }>(`/api/kakao/todos/${encodeURIComponent(id)}`, { method: "POST" })
      .then((result) => {
        setKakaoResult({ ok: true, message: result.updated ? "카카오 일정에 변경사항을 반영했습니다." : "카카오 캘린더에 일정을 등록했습니다." });
        if (window.opener) {
          window.opener.postMessage({ type: "kakao-sync-complete", todoId: id, ok: true, message: result.updated ? "카카오 일정에 변경사항을 반영했습니다." : "카카오 캘린더에 일정을 등록했습니다." }, window.location.origin);
          window.opener = null;
          window.location.replace("https://calendar.kakao.com/");
        } else void planner.reload(true);
      })
      .catch((error: unknown) => {
        const message = error instanceof Error ? error.message : "카카오 일정 전송에 실패했습니다.";
        setKakaoResult({ ok: false, message });
        if (window.opener) {
          window.opener.postMessage({ type: "kakao-sync-complete", todoId: id, ok: false, message }, window.location.origin);
          window.close();
        }
      });
  }, []);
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
    health: <HealthView data={data} actions={planner} />,
    components: <ComponentGallery />,
  };

  return (
    <Theme theme={neutralTheme} mode={themeMode}>
      <>
        <Header data={data} resetEnabled={planner.resetEnabled} onPrefs={planner.updatePrefs} onReset={planner.reset} onOpenSettings={() => setSettingsOpen(true)} onOpenSearch={() => setSearchOpen(true)} onCloseTrash={() => setTrashOpen(false)} settingsOpen={settingsOpen} trashOpen={trashOpen} />
        {searchOpen && <TodoSearch data={data} actions={planner} onClose={() => setSearchOpen(false)} />}
        {settingsOpen && <SettingsDialog data={data} resetEnabled={planner.resetEnabled} onPrefs={planner.updatePrefs} tagActions={planner} routineActions={planner} onReset={planner.reset} onClose={() => setSettingsOpen(false)} onOpenTrash={() => { setSettingsOpen(false); setTrashOpen(true); }} />}
        {data.prefs.theme === "laze" && data.prefs.petals !== false && <Petals />}
        <main className="app-shell">
          {planner.error && <section className="api-error"><Banner status="error" title="저장하지 못했습니다" description={planner.error} /></section>}
          {kakaoResult && <section className="api-error"><Banner status={kakaoResult.ok ? "success" : "error"} title={kakaoResult.ok ? "카카오 일정 연동 완료" : "카카오 일정 연동 실패"} description={kakaoResult.message} /></section>}
          <p className="visually-hidden" aria-live="polite">현재 시각 {nowKst()} · {monthLabel(data.prefs.date)}</p>
          {trashOpen ? <TrashView onRestore={planner.restoreTrashItem} /> : planner.loadingMonth ? <Spinner label="할 일 불러오는 중" /> : views[data.prefs.view]}
        </main>
      </>
    </Theme>
  );
}
