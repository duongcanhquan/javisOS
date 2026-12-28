export type Layout = "title" | "section" | "bullets" | "image" | "quote" | "fullimage";

export type Slide = {
  id: string;
  layout: Layout;
  title?: string;
  subtitle?: string;
  bullets?: string[];
  image?: string;
  caption?: string;
  quote?: string;
  author?: string;
  narration?: string;
  audio?: string;
  durationSec?: number;
};

export type Theme = {
  bg: string;
  fg: string;
  muted: string;
  accent: string;
};

export type Lecture = {
  title: string;
  course?: string;
  presenter?: string;
  theme?: Partial<Theme>;
  slides: Slide[];
  frames?: number[];
};

export const FPS = 30;
export const WIDTH = 1920;
export const HEIGHT = 1080;
// Khoảng thở sau mỗi câu đọc để chuyển slide không cụt lời.
export const PAD_SEC = 0.7;
export const SILENT_SEC = 5;

export const DEFAULT_THEME: Theme = {
  bg: "#0f172a",
  fg: "#f8fafc",
  muted: "#94a3b8",
  accent: "#38bdf8",
};
