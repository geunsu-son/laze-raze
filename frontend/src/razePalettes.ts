export type RazePresetId = "neon-city" | "teal-night" | "amber-navy";

export type RazeColorOverrides = Partial<{
  bg: string;
  card: string;
  border: string;
  primary: string;
  secondary: string;
  tertiary: string;
  text: string;
}>;

export type RazePalette = {
  bg: string;
  surface: string;
  popover: string;
  border: string;
  borderStrong: string;
  primary: string;
  secondary: string;
  tertiary: string;
  warning: string;
  text: string;
  muted: string;
  disabled: string;
  accentBg: string;
  onAccent: string;
};

export const RAZE_PRESETS: { id: RazePresetId; name: string; palette: RazePalette }[] = [
  {
    id: "neon-city",
    name: "네온 시티",
    palette: {
      bg: "#0B0A1F", surface: "#16143A", popover: "#1E1A4A", border: "#2E2A66", borderStrong: "#514C93",
      primary: "#FF2E9C", secondary: "#22E4FF", tertiary: "#9B5CFF", warning: "#FFD166", text: "#E9E6FF",
      muted: "#A9A3D6", disabled: "#625F85", accentBg: "#34153B", onAccent: "#0B0A1F",
    },
  },
  {
    id: "teal-night",
    name: "틸 나이트",
    palette: {
      bg: "#05161C", surface: "#0C2430", popover: "#113240", border: "#1A4D5C", borderStrong: "#2C7386",
      primary: "#1EE8D0", secondary: "#3EC8FF", tertiary: "#8B7CFF", warning: "#FFD166", text: "#E3F4F6",
      muted: "#8AB8C0", disabled: "#55747C", accentBg: "#0A3A3C", onAccent: "#05161C",
    },
  },
  {
    id: "amber-navy",
    name: "앰버 네이비",
    palette: {
      bg: "#0B1224", surface: "#141C34", popover: "#1A2444", border: "#2A365C", borderStrong: "#3E4E7A",
      primary: "#FF8A2B", secondary: "#FFD166", tertiary: "#C8F542", warning: "#FFD166", text: "#F3EDE3",
      muted: "#B0A898", disabled: "#6A655C", accentBg: "#3A2410", onAccent: "#0B1224",
    },
  },
];

export function resolveRazePalette(presetId?: RazePresetId, overrides: RazeColorOverrides = {}): RazePalette {
  const base = RAZE_PRESETS.find((preset) => preset.id === presetId)?.palette ?? RAZE_PRESETS[0].palette;
  return {
    ...base,
    bg: overrides.bg ?? base.bg,
    surface: overrides.card ?? base.surface,
    border: overrides.border ?? base.border,
    primary: overrides.primary ?? base.primary,
    secondary: overrides.secondary ?? base.secondary,
    tertiary: overrides.tertiary ?? base.tertiary,
    text: overrides.text ?? base.text,
  };
}

