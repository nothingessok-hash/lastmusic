interface EqualizerProps {
  active?: boolean;
  bars?: number;
  className?: string;
}

export function Equalizer({ active = false, bars = 4, className = "" }: EqualizerProps) {
  return (
    <span
      className={`eq${active ? " is-live" : ""} ${className}`.trim()}
      aria-hidden="true"
    >
      {Array.from({ length: bars }, (_, index) => (
        <span
          key={index}
          style={{ animationDelay: `${index * 0.13}s`, animationDuration: `${0.7 + index * 0.11}s` }}
        />
      ))}
    </span>
  );
}
