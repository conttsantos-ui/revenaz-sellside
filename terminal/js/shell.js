// Moldura: painel lateral, filtros guardados e carga de anos anteriores.
import { S, h, clear } from "./core.js";

export const ui = { view: null, panel: null, work: null };

/** Abre a ficha no painel direito. `key` ({t, id}) permite reabrir depois de uma nova versão da página. */
export function openPanel(content, key) {
  clear(ui.panel).append(content);
  ui.panel.hidden = false;
  ui.work.classList.add("with-panel");
  ui.panel.scrollTop = 0;
  S.sel = key || null;
}
export function closePanel() {
  if (ui.panel.hidden) return false;
  ui.panel.hidden = true;
  clear(ui.panel);
  ui.work.classList.remove("with-panel");
  S.sel = null;
  for (const x of ui.view.querySelectorAll('[aria-selected="true"]')) x.removeAttribute("aria-selected");
  return true;
}
export const closeBtn = () => h("button.btn.ghost.x", { type: "button", onclick: closePanel }, "Fechar");

/** Filtros da tela `name`, com valores padrão; o que a pessoa escolheu fica em S.f. */
export function filters(name, defaults) {
  return (S.f[name] = Object.assign({}, defaults, S.f[name]));
}

export const PERIODS = [["30", "30 dias"], ["90", "90 dias"], ["365", "12 meses"], ["all", "Desde 2024"]];
