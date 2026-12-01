import { useId } from "react";

import type { SeparationPlan } from "@/lib/api";
import { AUTO_MODEL, candidateView, describeChoice, sortCandidates } from "@/lib/separation";

interface SeparationModelPickerProps {
  /** "auto" o l'id di un modello. */
  value: string;
  onChange: (value: string) => void;
  /** Piano con la scelta automatica (model=auto): candidati e «Verrà usato». */
  autoPlan: SeparationPlan | null;
  /** Nome del gruppo di radio (unico nella pagina). */
  name: string;
  legend: string;
  compact?: boolean;
}

/**
 * Selettore del modello di separazione: «Automatico» (spiegato) più ogni modello del
 * catalogo con compromessi, avvisi di licenza e motivo se non utilizzabile qui.
 * Radio nativi: frecce per spostarsi, spazio per selezionare.
 */
export function SeparationModelPicker({
  value,
  onChange,
  autoPlan,
  name,
  legend,
  compact = false,
}: SeparationModelPickerProps) {
  const autoDescId = useId();
  const candidates = autoPlan ? sortCandidates(autoPlan.candidates) : [];
  const box = (checked: boolean, disabled: boolean): string =>
    `flex flex-col rounded-md border px-3 ${compact ? "py-1.5" : "py-2"} ${
      checked ? "border-brand bg-brand/10" : "border-line"
    } ${disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer"}`;

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-ink-muted">{legend}</legend>
      <label className={box(value === AUTO_MODEL, false)}>
        <span className="flex items-center gap-2">
          <input
            type="radio"
            name={name}
            value={AUTO_MODEL}
            checked={value === AUTO_MODEL}
            onChange={() => onChange(AUTO_MODEL)}
            aria-describedby={autoDescId}
            className="accent-[var(--brand)]"
          />
          Automatico (consigliato)
        </span>
        <span id={autoDescId} className="pl-6 text-xs text-ink-muted">
          {autoPlan ? describeChoice(autoPlan) : "Rilevamento dell'hardware…"}
        </span>
      </label>
      {candidates.map((c) => {
        const v = candidateView(c);
        const checked = value === c.id;
        const descId = `${autoDescId}-${c.id}`;
        return (
          <label key={c.id} className={box(checked, v.disabled)}>
            <span className="flex flex-wrap items-center gap-x-2">
              <input
                type="radio"
                name={name}
                value={c.id}
                checked={checked}
                disabled={v.disabled}
                onChange={() => onChange(c.id)}
                aria-describedby={descId}
                className="accent-[var(--brand)]"
              />
              <span className="font-medium">{v.label}</span>
              <span className="text-xs text-ink-muted">{v.status}</span>
              {!c.commercial_use && (
                <span className="rounded bg-warn/15 px-1.5 text-xs text-warn">non commerciale</span>
              )}
            </span>
            <span id={descId} className="flex flex-col pl-6 text-xs text-ink-muted">
              {!compact && <span>{v.tradeoffs}</span>}
              {checked &&
                v.warnings.map((w) => (
                  <span key={w} className="text-warn">
                    {w}
                  </span>
                ))}
            </span>
          </label>
        );
      })}
    </fieldset>
  );
}
