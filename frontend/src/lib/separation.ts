import type { ModelCandidate, SeparationPlan } from "@/lib/api";

export const AUTO_MODEL = "auto";

export function deviceLabel(device: "cpu" | "cuda" | null): string {
  return device === "cuda" ? "GPU" : "CPU";
}

/** «Verrà usato: BS-RoFormer SW su GPU perché …». */
export function describeChoice(plan: Pick<SeparationPlan, "model_label" | "device" | "reason">): string {
  const reason = plan.reason ? ` perché ${plan.reason}` : "";
  return `Verrà usato: ${plan.model_label} su ${deviceLabel(plan.device)}${reason}.`;
}

export interface CandidateView {
  id: string;
  label: string;
  /** Non selezionabile su questo hardware. */
  disabled: boolean;
  /** Testo breve accanto al nome nel selettore. */
  status: string;
  /** Avvisi da mostrare quando il modello è selezionato (licenza, lentezza, download). */
  warnings: string[];
  tradeoffs: string;
}

/** Stato di un modello per il selettore manuale. */
export function candidateView(c: ModelCandidate): CandidateView {
  const warnings: string[] = [];
  if (!c.commercial_use) warnings.push(`Licenza ${c.license}: solo uso non commerciale.`);
  if (c.usable && c.reason && c.installed) warnings.push(`${c.reason}.`);
  if (c.usable && !c.installed) warnings.push("Non installato: verrà chiesto di scaricarlo prima di separare.");
  let status: string;
  if (!c.usable) status = `non utilizzabile: ${c.reason ?? "hardware non adatto"}`;
  else if (!c.installed) status = `da scaricare · ${deviceLabel(c.device)}`;
  else status = deviceLabel(c.device);
  return {
    id: c.id,
    label: c.label,
    disabled: !c.usable,
    status,
    warnings: c.usable ? warnings : [],
    tradeoffs: c.tradeoffs,
  };
}

/** Candidati ordinati dal migliore (quality_rank decrescente). */
export function sortCandidates(candidates: readonly ModelCandidate[]): ModelCandidate[] {
  return [...candidates].sort((a, b) => b.quality_rank - a.quality_rank);
}
