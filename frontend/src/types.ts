export type TodoStatus = "시작 전" | "진행 중" | "완료";
export type Priority = "높음" | "중간" | "낮음";
export type TodoCategory = string;

export interface Todo {
  id: string;
  title: string;
  date: string;
  category: TodoCategory;
  status: TodoStatus;
  priority: Priority;
  notes: string;
  createdAt: string;
  updatedAt: string;
}

export interface ScheduleItem {
  id: string;
  title: string;
  date: string;
  start: string;
  end: string;
  tag: string;
  notes: string;
  done: boolean;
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
  events: ScheduleItem[];
  todoCategories: string[];
  scheduleCategories: string[];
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
  };
}
