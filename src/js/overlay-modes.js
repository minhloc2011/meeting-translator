export class OverlayModes {
  constructor(root) {
    this.root = root;
  }

  setMode(mode) {
    this.root.dataset.mode = mode;
  }

  bind(onChange) {
    this.root.addEventListener("click", (event) => {
      const action = event.target.closest("[data-action]")?.dataset.action;
      if (action === "compact") {
        this.setMode("compact");
        onChange("compact");
      }
      if (action === "restore") {
        this.setMode("full");
        onChange("full");
      }
    });
  }
}
