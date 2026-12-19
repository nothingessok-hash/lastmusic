import type { ReactNode } from "react";

interface IconProps {
  size?: number;
  className?: string;
}

function Svg({
  size = 18,
  className = "",
  children,
  fill = "none",
}: IconProps & { children: ReactNode; fill?: string }) {
  return (
    <svg
      className={`icon ${className}`.trim()}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={fill}
      stroke={fill === "none" ? "currentColor" : "none"}
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export function IconLogo({ size = 22, className = "" }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <circle cx="12" cy="12" r="9.2" opacity="0.55" />
      <path d="M6.4 14.7c1.6-6 3.2-6 4.8 0s3.2 6 4.8 0" />
      <path d="M8.2 8.3c2.2 1.8 5.4 1.8 7.6 0" />
      <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />
    </Svg>
  );
}

export function IconHome({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M4 10.7 12 4l8 6.7V20a1 1 0 0 1-1 1h-4.6v-6.2H9.6V21H5a1 1 0 0 1-1-1Z" />
    </Svg>
  );
}

export function IconLibrary({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <rect x="4" y="4" width="6.4" height="6.4" rx="1" />
      <rect x="13.6" y="4" width="6.4" height="6.4" rx="1" />
      <rect x="4" y="13.6" width="6.4" height="6.4" rx="1" />
      <rect x="13.6" y="13.6" width="6.4" height="6.4" rx="1" />
    </Svg>
  );
}

export function IconPlaylist({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M4 6.5h11M4 12h9M4 17.5h6.5" />
      <circle cx="18.5" cy="15.5" r="2.2" />
      <path d="M20.7 15.5V7l-3.4 1" />
    </Svg>
  );
}

export function IconImport({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M12 3v10.2" />
      <path d="m8.2 9.6 3.8 3.8 3.8-3.8" />
      <path d="M4 14.5v4A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-4" />
    </Svg>
  );
}

export function IconPlay({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className} fill="currentColor">
      <path d="M8 5.4v13.2L19 12Z" />
    </Svg>
  );
}

export function IconPause({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className} fill="currentColor">
      <rect x="7" y="5.5" width="3.4" height="13" rx="0.8" />
      <rect x="13.6" y="5.5" width="3.4" height="13" rx="0.8" />
    </Svg>
  );
}

export function IconStop({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className} fill="currentColor">
      <rect x="6.5" y="6.5" width="11" height="11" rx="1.4" />
    </Svg>
  );
}

export function IconPrev({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className} fill="currentColor">
      <path d="M6 5h2.2v14H6z" />
      <path d="M18 5.8v12.4L8.8 12Z" />
    </Svg>
  );
}

export function IconNext({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className} fill="currentColor">
      <path d="M15.8 5H18v14h-2.2z" />
      <path d="M6 5.8v12.4L15.2 12Z" />
    </Svg>
  );
}

export function IconVolume({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M4 9.5h3.2L12 5.7v12.6L7.2 14.5H4Z" />
      <path d="M15.4 9a4.2 4.2 0 0 1 0 6" />
      <path d="M17.8 6.6a7.5 7.5 0 0 1 0 10.8" />
    </Svg>
  );
}

export function IconMute({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M4 9.5h3.2L12 5.7v12.6L7.2 14.5H4Z" />
      <path d="m16 9.4 4.6 5.2M20.6 9.4 16 14.6" />
    </Svg>
  );
}

export function IconTrash({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M5 7h14M9.2 7V4.8h5.6V7M7.2 7l.9 12.1h7.8L16.8 7" />
      <path d="M10.3 10.4v5.5M13.7 10.4v5.5" />
    </Svg>
  );
}

export function IconUpload({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M12 16V5.8" />
      <path d="m8.2 9.6 3.8-3.8 3.8 3.8" />
      <path d="M4 14.5v4A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5v-4" />
    </Svg>
  );
}

export function IconExternal({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M13.5 4.5H20V11" />
      <path d="m10.5 13.5 9-9" />
      <path d="M19 13.5v5A1.5 1.5 0 0 1 17.5 20h-12A1.5 1.5 0 0 1 4 18.5v-12A1.5 1.5 0 0 1 5.5 5h5" />
    </Svg>
  );
}

export function IconPlus({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M12 4.8v14.4M4.8 12h14.4" />
    </Svg>
  );
}

export function IconArrowUp({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="m6 14.5 6-6 6 6" />
    </Svg>
  );
}

export function IconArrowDown({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="m6 9.5 6 6 6-6" />
    </Svg>
  );
}

export function IconArrowUpRight({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M7 17 17 7M9 7h8v8" />
    </Svg>
  );
}

export function IconWave({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M3.5 12c1.7-5.4 3.4-5.4 5.1 0s3.4 5.4 5.1 0 3.4-5.4 5.1 0" />
      <path d="M3.5 17c1.7-2.8 3.4-2.8 5.1 0s3.4 2.8 5.1 0 3.4-2.8 5.1 0" opacity="0.45" />
    </Svg>
  );
}

export function IconSignalMark({ size, className }: IconProps) {
  return (
    <Svg size={size} className={className}>
      <path d="M12 20.5c-4.2-2.3-6.2-5.2-6.2-8.7A4.6 4.6 0 0 1 12 7.4a4.6 4.6 0 0 1 6.2 4.4c0 3.5-2 6.4-6.2 8.7Z" />
      <path d="M9.3 12.2c1.8-1.6 3.6-1.6 5.4 0" />
    </Svg>
  );
}
