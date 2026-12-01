import { expect, test, type Page } from "@playwright/test";

/**
 * Richiede un'istanza avviata con almeno un brano analizzato, senza modello Whisper e con
 * LRCLIB disattivato: per esempio il brano sintetico di `tests/synth.py` (progressione C-G-Am-F
 * in Do maggiore, 120 BPM).
 */

async function openFirstSong(page: Page): Promise<void> {
  await page.goto("/");
  await expect(page.locator("[data-app-ready]")).toBeVisible();
  await page.getByRole("navigation", { name: "Brani" }).getByRole("button").first().click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Tonalità", { exact: true }).first()).toBeVisible({ timeout: 20_000 });
}

test("intestazione, stato del sistema e accessibilità di base", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Elaborazione")).toBeVisible();
  await expect(page.getByText("attiva")).toBeVisible();
  await expect(page.getByRole("link", { name: "Vai al contenuto" })).toBeAttached();
  await expect(page.getByRole("search")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Vai al contenuto" })).toBeFocused();
});

test("scheda del brano: analisi, accordi, mixer, testi, trasporto", async ({ page }) => {
  await openFirstSong(page);
  const chords = page.getByRole("region", { name: /Accordi/ }).or(page.locator("section[aria-labelledby='chords-title']"));
  for (const name of ["C", "G", "Am", "F"]) {
    await expect(chords.getByRole("button", { name, exact: true }).first()).toBeVisible();
  }
  await expect(page.getByRole("heading", { name: "Mixer" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Mute Mix completo" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Testo" })).toBeVisible();
  await expect(page.getByText(/serve il modello Whisper small/)).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Sezioni del brano" })).toBeVisible();

  // play con la barra spaziatrice: il pulsante passa a "Pausa" e il tempo avanza
  const play = page.getByRole("region", { name: "Trasporto" }).getByRole("button", { name: /Play|Pausa/ });
  await expect(play).toHaveText(/Play/, { timeout: 20_000 });
  // il focus resta sul brano cliccato: su un pulsante lo Spazio lo attiva (scelta voluta)
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press("Space");
  await expect(play).toHaveText(/Pausa/);
  await page.waitForTimeout(1200);
  await page.keyboard.press("Space");
  await expect(play).toHaveText(/Play/);
  await expect(page.getByRole("region", { name: "Trasporto" })).not.toContainText("0:00.0 /");
});

test("trasposizione, notazione italiana e capo aggiornano gli accordi", async ({ page }) => {
  await openFirstSong(page);
  const controls = page.getByRole("region", { name: "Trasposizione e visualizzazione" });
  const sheet = page.locator("section[aria-labelledby='chords-title']");

  await controls.getByRole("button", { name: "Un semitono sopra" }).click();
  await expect(controls.getByText("C → Db")).toBeVisible();
  await expect(sheet.getByRole("button", { name: "Db", exact: false }).first()).toBeVisible();

  await controls.getByLabel("Notazione").selectOption("italian");
  await expect(sheet.getByText("Reb").first()).toBeVisible();

  await controls.getByLabel("Notazione").selectOption("american");
  await controls.getByRole("button", { name: "Originale" }).click();
  await controls.getByLabel("Capo").selectOption("2");
  await expect(sheet.getByText("Bb").first()).toBeVisible(); // C con capo 2 → forma di Bb
  await controls.getByLabel("Capo").selectOption("0");
});

test("diagrammi per chitarra, ukulele e pianoforte", async ({ page }) => {
  await openFirstSong(page);
  const diagrams = page.getByRole("list", { name: "Diagrammi degli accordi" });
  await expect(diagrams.getByRole("img").first()).toBeVisible();
  const controls = page.getByRole("region", { name: "Trasposizione e visualizzazione" });
  await controls.getByLabel("Strumento").selectOption("piano");
  await expect(diagrams.getByRole("img", { name: /note 3/ }).first()).toBeVisible();
  await controls.getByLabel("Strumento").selectOption("guitar");
});

test("export TXT e PDF scaricati dal browser", async ({ page }) => {
  await openFirstSong(page);
  const panel = page.locator("section[aria-labelledby='export-title']");
  for (const [button, ext] of [["TXT", ".txt"], ["PDF", ".pdf"]] as const) {
    const download = page.waitForEvent("download");
    await panel.getByRole("button", { name: button, exact: true }).click();
    expect((await download).suggestedFilename()).toMatch(new RegExp(`\\${ext}$`));
  }
});

test("tema chiaro e pagina impostazioni", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("combobox", { name: /^Tema/ }).selectOption("light");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.getByRole("combobox", { name: /^Tema/ }).selectOption("dark");
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("combobox", { name: /^Tema/ }).selectOption("cyber");
  await expect(page.locator("html")).toHaveClass(/cyber/);
  await expect(page.locator("html")).toHaveClass(/dark/); // il Cyber resta un tema scuro
  await page.getByRole("button", { name: "Impostazioni" }).first().click();
  // il tema si sceglie anche dalle Impostazioni
  await page.getByRole("radio", { name: /Chiaro/ }).check();
  await expect(page.locator("html")).not.toHaveClass(/dark|cyber/);
  await page.getByRole("radio", { name: /Scuro/ }).check();
  await expect(page.getByRole("heading", { name: "Elaborazione e hardware" })).toBeVisible();
  await expect(page.getByText("Leggero", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Modelli di separazione" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Spazio su disco" })).toBeVisible();
});

test("modello di separazione: automatico spiegato e scelta manuale salvata", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Impostazioni" }).first().click();
  const group = page.getByRole("group", { name: "Modello di separazione" });
  const auto = group.getByRole("radio", { name: /Automatico/ });
  await expect(auto).toBeVisible();
  await expect(group.getByText(/^Verrà usato: .+ su (GPU|CPU)/)).toBeVisible();
  // HT-Demucs 6 stem è utilizzabile su qualunque PC: la scelta manuale viene salvata
  const demucs = group.getByRole("radio", { name: /HT-Demucs 6 stem/ });
  await demucs.check();
  await expect(page.getByRole("status").filter({ hasText: "Salvato." })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Impostazioni" }).first().click();
  await expect(
    page.getByRole("group", { name: "Modello di separazione" }).getByRole("radio", { name: /HT-Demucs 6 stem/ }),
  ).toBeChecked();
  // BS-RoFormer SW mostra sempre l'avviso di licenza non commerciale
  await expect(group.getByText("non commerciale").first()).toBeVisible();
  await page.getByRole("group", { name: "Modello di separazione" }).getByRole("radio", { name: /Automatico/ }).check();
  await expect(page.getByRole("status").filter({ hasText: "Salvato." })).toBeVisible();
});

test("finestra del testo: dimensione e altezza regolabili e salvate", async ({ page }) => {
  await openFirstSong(page);
  const list = page.getByRole("list", { name: "Testo sincronizzato" });
  // Serve un brano con il testo (karaoke): il brano sintetico di default non ne ha.
  test.skip((await list.count()) === 0, "nessun brano con testo sincronizzato nell'istanza");

  const slider = page.getByRole("slider", { name: "Dimensione del testo" });
  const handle = page.getByRole("separator", { name: "Altezza della finestra del testo" });
  // Torna ai predefiniti, se un'esecuzione precedente li ha cambiati
  const reset = page.getByRole("button", { name: "Predefinite" });
  if (await reset.isEnabled()) await reset.click();
  await expect(slider).toHaveValue("16");
  await expect(handle).toHaveAttribute("aria-valuenow", "448");

  // font: tastiera sul cursore, anteprima immediata, limiti
  await slider.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveValue("18");
  await expect(list).toHaveCSS("font-size", "18px");
  await page.keyboard.press("End");
  await expect(slider).toHaveValue("32");
  await expect(page.getByRole("button", { name: "Ingrandisci il testo" })).toBeDisabled();

  // altezza: frecce e Home/Fine sulla maniglia
  await handle.focus();
  await page.keyboard.press("ArrowDown");
  await expect(handle).toHaveAttribute("aria-valuenow", "464");
  await expect(list).toHaveCSS("max-height", "464px");
  await page.keyboard.press("Home");
  await expect(handle).toHaveAttribute("aria-valuenow", "192");

  // clic su una parola: resta cliccabile anche a dimensione massima
  const word = list.getByRole("button").first();
  await expect(word).toBeVisible();

  // persistenza tra le sessioni
  await page.waitForTimeout(700); // salvataggio con ritardo di 400 ms
  await openFirstSong(page);
  await expect(page.getByRole("slider", { name: "Dimensione del testo" })).toHaveValue("32");
  await expect(
    page.getByRole("separator", { name: "Altezza della finestra del testo" }),
  ).toHaveAttribute("aria-valuenow", "192");
  await page.getByRole("button", { name: "Predefinite" }).click();
  await page.waitForTimeout(700);
});
