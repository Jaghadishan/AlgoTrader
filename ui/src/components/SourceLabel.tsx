import { formatAge, formatIst } from "../format";

/** Data-source label and age: shown on every market-data view. */
export function SourceLabel(props: {
  source: string;
  lastBarTs: number | null;
  ageSeconds: number | null;
}) {
  return (
    <p className="source-label" data-testid="source-label">
      Data source: <strong>{props.source}</strong> · last bar {formatIst(props.lastBarTs)} IST · data age{" "}
      <strong>{formatAge(props.ageSeconds)}</strong>
    </p>
  );
}
