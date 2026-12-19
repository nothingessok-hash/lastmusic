import { Equalizer } from "./Equalizer";

export function LoadingState({ label = "Reading archive..." }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <Equalizer active bars={5} />
      <span className="mono">{label}</span>
    </div>
  );
}
