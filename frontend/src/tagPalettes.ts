import type { TagColor } from "./types";

type TagSwatch = { bg: string; ink: string; dot: string };

export const TAG_COLOR_PALETTES: Record<"laze" | "raze", Record<TagColor, TagSwatch>> = {
  laze: {
    rose: { bg: "#F6E2E8", ink: "#9B3B5A", dot: "#D66B8A" },
    sage: { bg: "#E7EFE8", ink: "#3F6148", dot: "#668B70" },
    sky: { bg: "#E3EDF6", ink: "#335D80", dot: "#5E8FBF" },
    amber: { bg: "#F8EBD9", ink: "#8E5837", dot: "#C98A3B" },
    violet: { bg: "#ECE6F4", ink: "#5D4789", dot: "#8C73C2" },
    slate: { bg: "#ECE8E5", ink: "#5A504B", dot: "#8A7B73" },
    coral: { bg: "#FBE4DC", ink: "#9A4A33", dot: "#E07A5F" },
    teal: { bg: "#DDF0EE", ink: "#2F6B66", dot: "#4A9D96" },
  },
  raze: {
    rose: { bg: "#3A2033", ink: "#FF9CC2", dot: "#FF6FA8" },
    sage: { bg: "#26331F", ink: "#C8F542", dot: "#C8F542" },
    sky: { bg: "#1B2E4A", ink: "#8FC8FF", dot: "#5AB0FF" },
    amber: { bg: "#3A2A1C", ink: "#FFB06B", dot: "#FF8A2B" },
    violet: { bg: "#2B2347", ink: "#C3B0FF", dot: "#A08BFF" },
    slate: { bg: "#232B42", ink: "#B7C0D8", dot: "#8994B3" },
    coral: { bg: "#3A2420", ink: "#FF9E85", dot: "#FF7A5C" },
    teal: { bg: "#163334", ink: "#7FE3D8", dot: "#3CCFC0" },
  },
};
