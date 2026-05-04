export function makeRoot() {
  return {
    dataset: {},
    innerHTML: "",
    children: [],
  };
}

if (typeof globalThis.crypto === "undefined") {
  globalThis.crypto = {
    randomUUID: () => "test-" + Math.random().toString(36).slice(2),
  };
}
