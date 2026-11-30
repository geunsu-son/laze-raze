import { createSampleData } from "./sample-data.js";

const STORAGE_KEY = "laze-raze-v1";
const listeners = new Set();
const saveListeners = new Set();
let saveTimer;
let data = loadData();

function loadData() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (saved && Array.isArray(saved.todos) && saved.prefs) {
      const defaults = createSampleData();
      const prefs = { ...defaults.prefs, ...saved.prefs };
      delete prefs.prototype;
      delete prefs.petals;
      prefs.view = ["daily", "weekly", "monthly", "components"].includes(prefs.view) ? prefs.view : "daily";
      prefs.todoView = prefs.todoView === "board" ? "board" : "list";
      return {
        ...defaults,
        ...saved,
        todos: saved.todos.map((todo) => ({
          ...todo,
          status: todo.status === "핀" ? "시작 전" : todo.status,
          notes: todo.notes || "",
        })),
        events: (Array.isArray(saved.events) ? saved.events : defaults.events).map((event) => ({
          ...event,
          done: Boolean(event.done),
          notes: event.notes || "",
        })),
        routines: Array.isArray(saved.routines) ? saved.routines : defaults.routines,
        routineLogs: saved.routineLogs && typeof saved.routineLogs === "object" ? saved.routineLogs : defaults.routineLogs,
        diaries: saved.diaries && typeof saved.diaries === "object" ? saved.diaries : defaults.diaries,
        weeklyNotes: saved.weeklyNotes && typeof saved.weeklyNotes === "object" ? saved.weeklyNotes : defaults.weeklyNotes,
        prefs,
      };
    }
  } catch (error) {
    console.warn("Could not read planner data; using the sample set.", error);
  }
  return createSampleData();
}

function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      saveListeners.forEach((listener) => listener());
    } catch (error) {
      console.warn("Could not save planner data.", error);
    }
  }, 200);
}

export function getState() { return data; }

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function onSaved(listener) {
  saveListeners.add(listener);
  return () => saveListeners.delete(listener);
}

export function update(mutator, { render = true } = {}) {
  const next = structuredClone(data);
  mutator(next);
  data = next;
  scheduleSave();
  if (render) listeners.forEach((listener) => listener(data));
}

export function replaceWithSamples() {
  data = createSampleData();
  scheduleSave();
  listeners.forEach((listener) => listener(data));
}
