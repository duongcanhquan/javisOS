import { Audio } from "@remotion/media";
import { loadFont } from "@remotion/google-fonts/BeVietnamPro";
import React from "react";
import {
  AbsoluteFill,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { DEFAULT_THEME, FPS, Lecture, SILENT_SEC, Slide, Theme } from "./types";

const { fontFamily } = loadFont("normal", {
  weights: ["400", "600", "800"],
  subsets: ["vietnamese", "latin"],
});

// Vùng an toàn: chữ không bao giờ chạm mép khung 1920x1080.
const PAD_X = 128;
const PAD_Y = 96;

const clamp = (lines: number): React.CSSProperties => ({
  display: "-webkit-box",
  WebkitLineClamp: lines,
  WebkitBoxOrient: "vertical",
  overflow: "hidden",
});

const src = (p: string) => (/^https?:\/\//.test(p) ? p : staticFile(p));

const useEnter = (delay = 0) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - delay, fps, config: { damping: 200 } });
  return { opacity: s, transform: `translateY(${interpolate(s, [0, 1], [32, 0])}px)` };
};

const AccentBar: React.FC<{ theme: Theme }> = ({ theme }) => {
  const frame = useCurrentFrame();
  const w = interpolate(frame, [4, 24], [0, 160], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return <div style={{ width: w, height: 8, borderRadius: 4, background: theme.accent, margin: "28px 0" }} />;
};

const TitleSlide: React.FC<{ s: Slide; theme: Theme; lecture: Lecture }> = ({ s, theme, lecture }) => (
  <AbsoluteFill style={{ padding: `${PAD_Y}px ${PAD_X}px`, justifyContent: "center" }}>
    <div style={{ ...useEnter(0), fontSize: 96, fontWeight: 800, lineHeight: 1.12, ...clamp(3) }}>
      {s.title ?? lecture.title}
    </div>
    <AccentBar theme={theme} />
    {s.subtitle ? (
      <div style={{ ...useEnter(10), fontSize: 44, color: theme.muted, ...clamp(2) }}>{s.subtitle}</div>
    ) : null}
    {lecture.presenter ? (
      <div style={{ ...useEnter(18), fontSize: 34, marginTop: 40, color: theme.accent }}>{lecture.presenter}</div>
    ) : null}
  </AbsoluteFill>
);

const SectionSlide: React.FC<{ s: Slide; theme: Theme; index: number }> = ({ s, theme, index }) => (
  <AbsoluteFill style={{ padding: `${PAD_Y}px ${PAD_X}px`, justifyContent: "center" }}>
    <div style={{ ...useEnter(0), fontSize: 160, fontWeight: 800, color: theme.accent, lineHeight: 1 }}>
      {String(index + 1).padStart(2, "0")}
    </div>
    <div style={{ ...useEnter(8), fontSize: 80, fontWeight: 800, marginTop: 24, ...clamp(2) }}>{s.title}</div>
    {s.subtitle ? (
      <div style={{ ...useEnter(14), fontSize: 40, color: theme.muted, marginTop: 20, ...clamp(2) }}>{s.subtitle}</div>
    ) : null}
  </AbsoluteFill>
);

const Bullet: React.FC<{ text: string; delay: number; size: number; theme: Theme }> = ({ text, delay, size, theme }) => (
  <div style={{ ...useEnter(delay), display: "flex", gap: 28, alignItems: "flex-start" }}>
    <div
      style={{
        flex: "0 0 auto",
        width: size * 0.36,
        height: size * 0.36,
        borderRadius: "50%",
        background: theme.accent,
        marginTop: size * 0.42,
      }}
    />
    <div style={{ fontSize: size, lineHeight: 1.35, ...clamp(2) }}>{text}</div>
  </div>
);

const BulletsSlide: React.FC<{ s: Slide; theme: Theme; dur: number }> = ({ s, theme, dur }) => {
  const items = (s.bullets ?? []).slice(0, 6);
  const size = items.length <= 3 ? 50 : items.length <= 5 ? 42 : 36;
  // Rải các ý theo 60% đầu thời lượng đọc để chữ hiện ra cùng nhịp lời giảng.
  const step = items.length ? Math.min(FPS * 1.5, (dur * 0.6) / items.length) : 0;
  return (
    <AbsoluteFill style={{ padding: `${PAD_Y}px ${PAD_X}px` }}>
      <div style={{ ...useEnter(0), fontSize: 68, fontWeight: 800, ...clamp(2) }}>{s.title}</div>
      <AccentBar theme={theme} />
      <div style={{ display: "flex", flexDirection: "column", gap: size * 0.7, marginTop: 12 }}>
        {items.map((b, i) => (
          <Bullet key={i} text={b} delay={8 + Math.round(i * step)} size={size} theme={theme} />
        ))}
      </div>
    </AbsoluteFill>
  );
};

const KenBurns: React.FC<{ file: string; dur: number; fit: "cover" | "contain" }> = ({ file, dur, fit }) => {
  const frame = useCurrentFrame();
  const scale = interpolate(frame, [0, dur], [1, fit === "cover" ? 1.06 : 1.0]);
  return (
    <Img
      src={src(file)}
      style={{ width: "100%", height: "100%", objectFit: fit, transform: `scale(${scale})` }}
    />
  );
};

const ImageSlide: React.FC<{ s: Slide; theme: Theme; dur: number }> = ({ s, theme, dur }) => (
  <AbsoluteFill style={{ padding: `${PAD_Y}px ${PAD_X}px`, flexDirection: "row", gap: 72, alignItems: "center" }}>
    <div style={{ flex: "0 0 38%", display: "flex", flexDirection: "column" }}>
      <div style={{ ...useEnter(0), fontSize: 60, fontWeight: 800, lineHeight: 1.15, ...clamp(3) }}>{s.title}</div>
      <AccentBar theme={theme} />
      {s.caption ? (
        <div style={{ ...useEnter(10), fontSize: 36, color: theme.muted, lineHeight: 1.4, ...clamp(6) }}>
          {s.caption}
        </div>
      ) : null}
    </div>
    <div style={{ ...useEnter(6), flex: 1, height: "100%", borderRadius: 24, overflow: "hidden" }}>
      {s.image ? <KenBurns file={s.image} dur={dur} fit="cover" /> : null}
    </div>
  </AbsoluteFill>
);

const QuoteSlide: React.FC<{ s: Slide; theme: Theme }> = ({ s, theme }) => (
  <AbsoluteFill style={{ padding: `${PAD_Y}px ${PAD_X * 1.5}px`, justifyContent: "center" }}>
    <div style={{ ...useEnter(0), fontSize: 200, color: theme.accent, lineHeight: 0.6, fontWeight: 800 }}>“</div>
    <div style={{ ...useEnter(6), fontSize: 60, fontWeight: 600, lineHeight: 1.3, ...clamp(5) }}>{s.quote}</div>
    {s.author ? (
      <div style={{ ...useEnter(16), fontSize: 36, color: theme.muted, marginTop: 36 }}>{s.author}</div>
    ) : null}
  </AbsoluteFill>
);

const Body: React.FC<{ s: Slide; theme: Theme; dur: number; index: number; lecture: Lecture }> = (p) => {
  switch (p.s.layout) {
    case "title":
      return <TitleSlide s={p.s} theme={p.theme} lecture={p.lecture} />;
    case "section": {
      const no = p.lecture.slides.slice(0, p.index + 1).filter((x) => x.layout === "section").length;
      return <SectionSlide s={p.s} theme={p.theme} index={no - 1} />;
    }
    case "image":
      return <ImageSlide s={p.s} theme={p.theme} dur={p.dur} />;
    case "quote":
      return <QuoteSlide s={p.s} theme={p.theme} />;
    case "fullimage":
      return p.s.image ? <KenBurns file={p.s.image} dur={p.dur} fit="contain" /> : null;
    default:
      return <BulletsSlide s={p.s} theme={p.theme} dur={p.dur} />;
  }
};

const SlideFrame: React.FC<{
  s: Slide;
  theme: Theme;
  dur: number;
  index: number;
  total: number;
  lecture: Lecture;
}> = ({ s, theme, dur, index, total, lecture }) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 10, dur - 10, dur], [0, 1, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const progress = interpolate(frame, [0, dur], [index / total, (index + 1) / total]);
  const bare = s.layout === "fullimage";
  return (
    <AbsoluteFill style={{ opacity }}>
      <Body s={s} theme={theme} dur={dur} index={index} lecture={lecture} />
      {bare ? null : (
        <div
          style={{
            position: "absolute",
            left: PAD_X,
            right: PAD_X,
            bottom: 40,
            display: "flex",
            justifyContent: "space-between",
            fontSize: 24,
            color: theme.muted,
          }}
        >
          <span>{lecture.course ?? lecture.title}</span>
          <span>
            {index + 1} / {total}
          </span>
        </div>
      )}
      <div style={{ position: "absolute", left: 0, bottom: 0, height: 6, width: `${progress * 100}%`, background: theme.accent }} />
    </AbsoluteFill>
  );
};

export const LectureVideo: React.FC<Lecture> = (lecture) => {
  const theme: Theme = { ...DEFAULT_THEME, ...lecture.theme };
  const frames = lecture.frames ?? lecture.slides.map(() => SILENT_SEC * FPS);
  const starts = frames.map((_, i) => frames.slice(0, i).reduce((a, b) => a + b, 0));
  return (
    <AbsoluteFill style={{ background: theme.bg, color: theme.fg, fontFamily }}>
      {lecture.slides.map((s, i) => (
        <Sequence key={s.id} from={starts[i]} durationInFrames={frames[i]} name={s.id}>
          <SlideFrame s={s} theme={theme} dur={frames[i]} index={i} total={lecture.slides.length} lecture={lecture} />
          {s.audio ? <Audio src={src(s.audio)} /> : null}
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
