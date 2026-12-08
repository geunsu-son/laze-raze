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
  version?: number;
}

export interface Todo {
  id: string;
  title: string;
  date?: string | null;
  startTime?: string | null;
  endDate?: string | null;
  endTime?: string | null;
  durationMin?: number | null;
  tagIds: string[];
  primaryTagId: string | null;
  important: boolean;
  memo: string;
  done: boolean;
  completedAt?: string | null;
  createdAt: string;
  updatedAt: string;
  version?: number;
  legacyScheduleId?: string;
  kakaoCalendarEvents?: Record<string, string>;
}

export interface Routine {
  id: string;
  name: string;
  createdAt: string;
  version?: number;
}

export interface Note {
  text: string;
  updatedAt: string;
  version?: number;
}

export interface DiaryEntry extends Note {
  id: string;
  createdAt: string;
  version?: number;
}

export interface HealthPhoto {
  id: string;
  url: string;
  name: string;
}

export interface HealthRecord {
  id: string;
  date: string;
  time: string | null;
  title: string;
  content: string;
  comment: string;
  photos: HealthPhoto[];
  externalId: string | null;
  source: string;
  createdAt: string;
  updatedAt: string;
  version?: number;
}

export interface Meal extends HealthRecord {
  mealType: "아침" | "점심" | "저녁" | "간식";
  kcal: number | null;
  items: MealItem[];
}

export interface MealItem {
  id: string;
  name: string | null;
  kcal: number | null;
  kind: "food" | "adjustment";
}

export interface Workout extends HealthRecord {
  status: "예정" | "완료" | "스킵";
  workoutKind: "와드" | "농구" | "기타";
}

export interface InBody extends HealthRecord {
  metrics: { weightKg?: number; muscleKg?: number; fatPct?: number } | null;
}

export interface HealthWeek {
  week: string;
  summary: string;
  comment: string;
  createdAt: string | null;
  updatedAt: string | null;
  version?: number;
}

export interface HealthOverview {
  week: string;
  baseline: number;
  days: { date: string; kcal: number; meals: number }[];
  meals: Meal[];
  workouts: Workout[];
  inbody: InBody[];
  healthWeek: HealthWeek;
}

export interface PlannerState {
  schemaVersion: number;
  todos: Todo[];
  tags: Tag[];
  meals: Meal[];
  workouts: Workout[];
  inbody: InBody[];
  healthWeeks: Record<string, HealthWeek>;
  routines: Routine[];
  routineLogs: Record<string, Record<string, boolean>>;
  diaries: Record<string, DiaryEntry[]>;
  weeklyNotes: Record<string, Note>;
  prefs: {
    theme: "laze" | "raze";
    fontFamily?: "noto-sans-kr" | "pretendard" | "barlow";
    view: "daily" | "weekly" | "monthly" | "health" | "components";
    todoView: "list" | "board";
    date: string;
    kcalBaseline: number;
    petals?: boolean;
    monthWeekStartsOn?: "monday" | "sunday";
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
    version?: number;
  };
}
