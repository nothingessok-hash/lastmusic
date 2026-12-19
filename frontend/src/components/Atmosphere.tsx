export function Atmosphere() {
  return (
    <div className="atmosphere" aria-hidden="true">
      <div className="atmo-sky" />
      <div className="atmo-vignette" />
      <div className="atmo-glow atmo-glow-a" />
      <div className="atmo-glow atmo-glow-b" />
      <div className="atmo-spores">
        <span />
        <span />
        <span />
        <span />
        <span />
        <span />
      </div>
      <svg className="atmo-vines atmo-vines-left" viewBox="0 0 260 900" preserveAspectRatio="none">
        <path d="M18 -20c38 96 58 172 42 270-14 87-68 136-48 228 17 83 86 112 72 202-11 72-49 108-64 220" />
        <path d="M65 92c-28-4-44 10-52 32M84 180c30-8 52 2 64 24M44 332c-26-2-42 14-48 36M48 512c30-8 48 4 58 28M122 624c-26 0-42 16-46 40M78 780c24-8 40 2 50 22" />
        <path d="M197 -10c-30 92-38 168-14 250 20 68 56 128 42 220-12 76-52 102-48 182 4 68 30 110 22 190" opacity="0.45" />
      </svg>
      <svg className="atmo-vines atmo-vines-right" viewBox="0 0 260 900" preserveAspectRatio="none">
        <path d="M242 -20c-38 96-58 172-42 270 14 87 68 136 48 228-17 83-86 112-72 202 11 72 49 108 64 220" />
        <path d="M195 92c28-4 44 10 52 32M176 180c-30-8-52 2-64 24M216 332c26-2 42 14 48 36M212 512c-30-8-48 4-58 28M138 624c26 0 42 16 46 40M182 780c-24-8-40 2-50 22" />
        <path d="M63 -10c30 92 38 168 14 250-20 68-56 128-42 220 12 76 52 102 48 182-4 68-30 110-22 190" opacity="0.45" />
      </svg>
      <div className="atmo-grain" />
      <div className="atmo-scanlines" />
    </div>
  );
}
