import { makeRoot } from "./fake-dom.mjs";
import { TranscriptUI } from "../ui.js";

let failed = 0;

function ok(condition, label) {
  if (!condition) {
    console.error("FAIL:", label);
    failed += 1;
    return;
  }
  console.log("ok:", label);
}

const root = makeRoot();
const ui = new TranscriptUI(root);
ok(typeof root.innerHTML === "string", "renders innerHTML on init");
ok(root.innerHTML.includes("Meeting Translator"), "shows brand text");

const root2 = makeRoot();
const ui2 = new TranscriptUI(root2);
ui2.applyUtteranceStarted({ utterance_id: "u_1", started_at_ms: 1700000000000 });
ui2.applyTranscript({ utterance_id: "u_1", revision: 1, text: "リリース前に" });
ui2.applyTranscript({ utterance_id: "u_1", revision: 2, text: "リリース前にAPI仕様を" });

ok(ui2.segments.length === 1, "single segment for one utterance_id");
ok(ui2.segments[0].id === "u_1", "segment id is utterance_id");
ok(ui2.segments[0].original === "リリース前にAPI仕様を", "latest revision wins");
ok(ui2.segments[0].revision === 2, "revision tracked");

const expected = new Date(1700000000000).toLocaleTimeString([], {
  hour: "2-digit",
  minute: "2-digit",
});
ok(ui2.segments[0].time === expected, "time uses started_at_ms");

ui2.applyTranscript({ utterance_id: "u_1", revision: 1, text: "stale" });
ok(ui2.segments[0].original === "リリース前にAPI仕様を", "stale revision ignored");

if (failed) {
  process.exit(1);
}

console.log("\nAll smoke JS tests passed.");
