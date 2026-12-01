import { describe, expect, it } from "vitest";

import type { ModelCandidate } from "@/lib/api";
import { candidateView, describeChoice, sortCandidates } from "@/lib/separation";

const base: ModelCandidate = {
  id: "htdemucs_6s",
  label: "HT-Demucs 6 stem",
  installed: true,
  usable: true,
  device: "cpu",
  reason: null,
  commercial_use: true,
  license: "MIT",
  tradeoffs: "Veloce",
  quality_rank: 10,
};

describe("separation model choice", () => {
  it("spiega la scelta automatica", () => {
    expect(
      describeChoice({ model_label: "BS-RoFormer SW", device: "cuda", reason: "è il migliore" }),
    ).toBe("Verrà usato: BS-RoFormer SW su GPU perché è il migliore.");
    expect(describeChoice({ model_label: "HT-Demucs 6 stem", device: "cpu", reason: "" })).toBe(
      "Verrà usato: HT-Demucs 6 stem su CPU.",
    );
  });

  it("disattiva i modelli non utilizzabili con il motivo", () => {
    const v = candidateView({
      ...base,
      id: "bs_roformer_sw",
      usable: false,
      device: null,
      reason: "Servono almeno 8 GB di VRAM",
      commercial_use: false,
    });
    expect(v.disabled).toBe(true);
    expect(v.status).toContain("8 GB di VRAM");
    expect(v.warnings).toEqual([]);
  });

  it("avvisa per licenza non commerciale, lentezza e download", () => {
    const slow = candidateView({
      ...base,
      reason: "Su CPU è molto lento",
      commercial_use: false,
      license: "CC-BY-NC-SA-4.0",
    });
    expect(slow.disabled).toBe(false);
    expect(slow.warnings).toEqual([
      "Licenza CC-BY-NC-SA-4.0: solo uso non commerciale.",
      "Su CPU è molto lento.",
    ]);
    const missing = candidateView({ ...base, installed: false, reason: "Non installato" });
    expect(missing.status).toBe("da scaricare · CPU");
    expect(missing.warnings[0]).toContain("scaricarlo");
  });

  it("ordina dal modello migliore", () => {
    const sorted = sortCandidates([base, { ...base, id: "best", quality_rank: 20 }]);
    expect(sorted.map((c) => c.id)).toEqual(["best", "htdemucs_6s"]);
  });
});
