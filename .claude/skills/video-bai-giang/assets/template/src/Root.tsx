import { ALL_FORMATS, Input, UrlSource } from "mediabunny";
import { CalculateMetadataFunction, Composition, staticFile } from "remotion";
import { LectureVideo } from "./Lecture";
import { FPS, HEIGHT, Lecture, PAD_SEC, SILENT_SEC, WIDTH } from "./types";

const audioSeconds = async (src: string): Promise<number | null> => {
  try {
    const input = new Input({
      formats: ALL_FORMATS,
      source: new UrlSource(staticFile(src), { getRetryDelay: () => null }),
    });
    return await input.computeDuration();
  } catch {
    return null;
  }
};

// Thời lượng mỗi slide lấy từ CHÍNH file audio lúc render, nên thay giọng đọc
// không cần sửa tay durationSec. Không có audio thì dùng durationSec hoặc SILENT_SEC.
const calculateMetadata: CalculateMetadataFunction<Lecture> = async ({ props }) => {
  const frames = await Promise.all(
    props.slides.map(async (s) => {
      const thuc = s.audio ? await audioSeconds(s.audio) : null;
      const giay = thuc !== null ? thuc + PAD_SEC : (s.durationSec ?? SILENT_SEC);
      return Math.max(FPS, Math.ceil(giay * FPS));
    }),
  );
  return {
    durationInFrames: frames.reduce((a, b) => a + b, 0),
    props: { ...props, frames },
  };
};

const DEMO: Lecture = {
  title: "Bài giảng mẫu",
  course: "Javis OS",
  slides: [
    { id: "s01", layout: "title", title: "Bài giảng mẫu", subtitle: "Dựng bằng Remotion" },
    {
      id: "s02",
      layout: "bullets",
      title: "Ý chính",
      bullets: ["Mỗi slide một ý", "Thời lượng khớp giọng đọc", "Khung 1920x1080 cố định"],
    },
  ],
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="BaiGiang"
    component={LectureVideo}
    durationInFrames={FPS * 10}
    fps={FPS}
    width={WIDTH}
    height={HEIGHT}
    defaultProps={DEMO}
    calculateMetadata={calculateMetadata}
  />
);
