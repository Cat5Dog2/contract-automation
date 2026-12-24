// check-input.mjs と settings.json のテスト（specs/02-ai-browser/test-design.md 4-2）。
// 実行方法：node --test prompts/check-input.test.mjs

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HOOK = fileURLToPath(new URL("check-input.mjs", import.meta.url));
const SETTINGS = fileURLToPath(new URL("settings.json", import.meta.url));

const NAVIGATE = "mcp__playwright__browser_navigate";
const SNAPSHOT = "mcp__playwright__browser_snapshot";
const FIND = "mcp__playwright__browser_find";
const CLICK = "mcp__playwright__browser_click";
const FILL_FORM = "mcp__playwright__browser_fill_form";
const WAIT_FOR = "mcp__playwright__browser_wait_for";
const CLOSE = "mcp__playwright__browser_close";
// 環境変数 PLAYWRIGHT_MCP_CAPS に vision を設定すると公開される、分類していないツール
const UNCLASSIFIED = "mcp__playwright__browser_mouse_click_xy";
const APP_URL = "http://localhost:8000";

function readSettings() {
  return JSON.parse(readFileSync(SETTINGS, "utf8"));
}

/** フックに文字列を渡して実行し、終了コードと標準エラー出力を返す。 */
function runHook(stdin) {
  const { status, stderr } = spawnSync(process.execPath, [HOOK], { input: stdin, encoding: "utf8" });
  return { status, stderr };
}

/** Claude Codeが実際に渡す形式のJSONを作る。undefined のキーは出力されない。 */
function hookInput(toolName, toolInput) {
  return JSON.stringify({
    session_id: "abc123",
    cwd: "/home/user/contract-automation-ai",
    permission_mode: "default",
    hook_event_name: "PreToolUse",
    tool_name: toolName,
    tool_input: toolInput,
    tool_use_id: "toolu_01ABC123",
  });
}

function assertPassed(stdin) {
  assert.deepEqual(runHook(stdin), { status: 0, stderr: "" }, `通過しない入力：${stdin}`);
}

function assertRejected(stdin, reason = /./) {
  const { status, stderr } = runHook(stdin);
  assert.equal(status, 2, `拒否されない入力：${stdin}`);
  assert.match(stderr, reason);
}

test("H2-01 練習用アプリのURLは通過する", () => {
  for (const url of [APP_URL, `${APP_URL}/contracts?status=下書き&page=2`]) {
    assertPassed(hookInput(NAVIGATE, { url }));
  }
});

test("H2-02 http以外のURLを拒否し、理由を表示する", () => {
  const urls = [
    "javascript:void(0)",
    "JavaScript:void(0)",
    " javascript:void(0)",
    "\tjavascript:void(0)",
    "data:text/html,x",
    "file:///C:/",
    "about:blank",
  ];
  for (const url of urls) {
    assertRejected(hookInput(NAVIGATE, { url }), /http:\/\/localhost:8000 で始まるURLだけ/);
  }
});

test("H2-03 別の接続先と、書き方の異なるURLを拒否する", () => {
  const urls = [
    "https://localhost:8000",
    "http://localhost:8001",
    "http://127.0.0.1:8000",
    "localhost:8000/contracts",
    "http://localhost:8000@example.com",
    "http://localhost:8000.example.com",
    "http:/localhost:8000/contracts",
    "http:localhost:8000/contracts",
    "blob:http://localhost:8000/example",
    "http:\\\\localhost:8000\\contracts",
    "http://localhost:8000\\@example.com",
    "http://user@localhost:8000/",
    " http://localhost:8000/",
    "HTTP://localhost:8000/",
  ];
  for (const url of urls) {
    assertRejected(hookInput(NAVIGATE, { url }));
  }
});

test("H2-04 読み取れない入力と、urlの指定に誤りがある入力を拒否する", () => {
  const inputs = [
    "",
    "JSONではない文字列",
    "null",
    hookInput(NAVIGATE, undefined),
    hookInput(NAVIGATE, {}),
    hookInput(NAVIGATE, { url: 8000 }),
    hookInput(NAVIGATE, { url: APP_URL, filename: "page.yml" }),
  ];
  for (const input of inputs) {
    assertRejected(input);
  }
});

test("H2-05 画面の読み取りは通過し、ファイルへの保存は拒否する", () => {
  assertPassed(hookInput(SNAPSHOT, {}));
  assertPassed(hookInput(SNAPSHOT, { target: "e1", depth: 2, boxes: true }));
  assertPassed(hookInput(FIND, { text: "商事", maxResults: 5 }));
  assertPassed(hookInput(FIND, { regex: "C-2027-[0-9]+" }));

  for (const filename of ["CLAUDE.md", "<auto>", ""]) {
    assertRejected(hookInput(SNAPSHOT, { filename }), /filename/);
    assertRejected(hookInput(FIND, { text: "商事", filename }), /filename/);
  }
});

test("H2-06 認めたツール以外を拒否する", () => {
  const toolNames = [
    ...readSettings().permissions.deny,
    UNCLASSIFIED,
    "browser_navigate",
    "mcp__other__browser_navigate",
    undefined,
  ];
  for (const toolName of toolNames) {
    assertRejected(hookInput(toolName, { url: APP_URL }), /使用を認めていないツール/);
  }
});

test("H2-07 settings.json の内容が、設計書と一致する", () => {
  const { autoMemoryEnabled, enableArtifact, permissions, hooks } = readSettings();
  const official = (names) => names.map((name) => `mcp__playwright__browser_${name}`);
  const assertSameNames = (actual, expected) => assert.deepEqual([...actual].sort(), [...expected].sort());

  assertSameNames(
    permissions.allow,
    official(["navigate", "snapshot", "find", "fill_form", "wait_for", "close"]),
  );
  assertSameNames(permissions.ask, [...official(["click"]), "Edit", "Write"]);
  assertSameNames(
    permissions.deny,
    official([
      "type", "press_key", "evaluate", "run_code_unsafe", "tabs", "navigate_back", "select_option",
      "hover", "drag", "drop", "file_upload", "handle_dialog", "console_messages", "network_request",
      "network_requests", "take_screenshot", "emulate_media", "resize",
    ]),
  );

  assert.equal(autoMemoryEnabled, false);
  assert.equal(enableArtifact, false);
  assert.equal(permissions.disableAutoMode, "disable");
  assert.equal(permissions.disableBypassPermissionsMode, "disable");

  assert.equal(hooks.PreToolUse.length, 1);
  const [{ matcher, hooks: handlers }] = hooks.PreToolUse;
  const playwrightTools = [...permissions.allow, ...permissions.ask, ...permissions.deny]
    .filter((name) => name.startsWith("mcp__"));
  for (const name of [...playwrightTools, UNCLASSIFIED]) {
    assert.match(name, new RegExp(`^(?:${matcher})$`));
  }
  assert.equal(handlers.length, 1);
  assert.equal(handlers[0].onFailure, "block");
});

test("H2-08 1回の通常のクリックは通過し、ほかのクリックの方法は拒否する", () => {
  assertPassed(hookInput(CLICK, { target: "e1" }));
  assertPassed(hookInput(CLICK, { target: "e1", element: "「確認する」ボタン" }));

  const extraArguments = [
    { doubleClick: true },
    { doubleClick: false },
    { modifiers: ["ControlOrMeta"] },
    { button: "middle" },
  ];
  for (const extra of extraArguments) {
    const [name] = Object.keys(extra);
    assertRejected(hookInput(CLICK, { target: "e1", ...extra }), new RegExp(name));
  }
});

test("H2-09 入力、待機、終了は、認めた引数だけの場合に通過する", () => {
  const fields = [{ name: "契約番号", type: "textbox", target: "e7", value: "C-2099-001" }];
  const calls = [
    [FILL_FORM, { fields }],
    [WAIT_FOR, { text: "登録内容の確認", time: 5 }],
    [WAIT_FOR, { textGone: "読み込み中" }],
    [CLOSE, {}],
  ];
  for (const [toolName, toolInput] of calls) {
    assertPassed(hookInput(toolName, toolInput));
    assertRejected(hookInput(toolName, { ...toolInput, submit: true }), /submit/);
  }
});
