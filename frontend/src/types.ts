export type Priority = "높음" | "중간" | "낮음";
export type TodoCategory = string;

export interface Todo {
  id: string;
  title: string;
  date?: string | null;
  startTime?: string | null;
  durationMin?: number | null;
  category: TodoCategory;
  priority: Priority;
  memo: string;
  done: boolean;
  completedAt?: string | null;
  createdAt: string;
  updatedAt: string;
  legacyScheduleId?: string;
}

export interface Routine {
  id: string;
  name: string;
  createdAt: string;
}

export interface Note {
  text: string;
  updatedAt: string;
}

export interface PlannerState {
  todos: Todo[];
  categories: string[];
  routines: Routine[];
  routineLogs: Record<string, Record<string, boolean>>;
  diaries: Record<string, Note>;
  weeklyNotes: Record<string, Note>;
  prefs: {
    theme: "laze" | "raze";
    view: "daily" | "weekly" | "monthly" | "components";
    todoView: "list" | "board";
    date: string;
    petals?: boolean;
    razePreset?: "neon-city" | "teal-night" | "amber-navy";
    razeColors?: {
      bg?: string;
      card?: string;
      border?: string;
      primary?: string;
      secondary?: string;
      tertiary?: string;
      text?: string;
    };
  };
}
