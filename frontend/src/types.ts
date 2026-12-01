export type Priority = "높음" | "중간" | "낮음";
export type TagColor = "rose" | "sage" | "sky" | "amber" | "violet" | "slate" | "coral" | "teal";
export const TAG_COLOR_TOKENS: TagColor[] = ["rose", "sage", "sky", "amber", "violet", "slate", "coral", "teal"];

export interface Tag {
  id: string;
  name: string;
  memo: string;
  color: TagColor;
  archived: boolean;
  order: number;
  createdAt: string;
  updatedAt: string;
}

export interface Todo {
  id: string;
  title: string;
  date?: string | null;
  startTime?: string | null;
  durationMin?: number | null;
  tagIds: string[];
  primaryTagId: string | null;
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
  schemaVersion: number;
  todos: Todo[];
  tags: Tag[];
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
