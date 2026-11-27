// Rendering/state smoke checks in a deliberately small DOM harness, not a browser.
// No network access and no claim about layout or real browser events.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname, "..");
const html = fs.readFileSync(path.join(root, "preview.html"), "utf8");
const payload = JSON.parse(html.match(/window\.INVOICE_PREVIEW=(.*?);<\/script>/s)[1]);
const elements = new Map();
function element(selector) {
  if (!elements.has(selector))
    elements.set(selector, {
      value: selector === "#filter" ? "open" : "",
      innerHTML: "",
      textContent: "",
      hidden: false,
      handlers: {},
      classList: { toggle() {} },
      setAttribute() {},
      removeAttribute() {},
      addEventListener(event, handler) {
        this.handlers[event] = handler;
      },
      focus() {},
      showModal() {},
      close() {},
    });
  return elements.get(selector);
}
let networkCalls = 0;
const context = vm.createContext({
  window: { INVOICE_PREVIEW: payload },
  console,
  Intl,
  URL,
  Blob,
  fetch: async () => {
    networkCalls++;
    throw new Error("Unexpected network access");
  },
  document: {
    querySelector: element,
    querySelectorAll: () => [],
    getElementById: (id) => element(`#${id}`),
  },
});
vm.runInContext(fs.readFileSync(path.join(root, "web/app.js"), "utf8"), context);
async function check() {
  await vm.runInContext("refresh()", context);
  assert.match(element("#case-detail").innerHTML, /\$400\.00/);
  assert.match(element("#case-detail").innerHTML, /data-action="APPROVE" disabled/);
  assert.match(element("#queue-list").innerHTML, /Northline Packaging/);
  element("#search").value = "no-such-invoice";
  vm.runInContext("renderQueue()", context);
  assert.match(element("#queue-list").innerHTML, /No invoices match/);
  element("#search").value = "";
  element("#filter").value = "ready";
  vm.runInContext("renderQueue()", context);
  assert.equal((element("#queue-list").innerHTML.match(/class="case-row/g) || []).length, 2);
  await vm.runInContext('selectCase("demo-partial_valid")', context);
  assert.doesNotMatch(element("#case-detail").innerHTML, /data-action="APPROVE" disabled/);
  await vm.runInContext('selectCase("demo-prior_overbill")', context);
  vm.runInContext('state.tab="history"; renderDetail()', context);
  assert.match(element("#case-detail").innerHTML, /Demo reviewer/);
  assert.equal(
    vm.runInContext('esc("<script>bad()</script>")', context),
    "&lt;script&gt;bad()&lt;/script&gt;",
  );
  await vm.runInContext("resultsView()", context);
  assert.match(element("#results-view").innerHTML, /How the cases are checked/);
  assert.match(element("#results-view").innerHTML, /<progress/);
  await assert.rejects(vm.runInContext('api("/api/cases", {})', context), /read-only/);
  assert.equal(networkCalls, 0);
  console.log(
    "Frontend smoke checks passed: queue, filters, matching, history, escaping, results, and read-only preview. Layout not browser-tested.",
  );
}
check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
