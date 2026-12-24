// Playwright MCPのツールを実行する前に、入力を確認するフック（specs/02-ai-browser/design.md 4-2）。
// 禁止するものを列挙すると漏れが生じうるため、許可するものだけを決め、ほかはすべて拒否する。
// 終了コードは、0が通過、2が拒否。拒否の理由は、標準エラー出力を通じてAIに伝わる。

import { text } from "node:stream/consumers";

// 使ってよいツールの正式名と、指定してよい引数。ここにないツールは、すべて拒否する。
// 公開されるツールは、環境変数（PLAYWRIGHT_MCP_CAPS）によって増えることがあるため。
// 次の引数は、意図的に含めていない
// - filename：画面の内容をファイルに保存できる
// - doubleClick、modifiers、button：1回の許可で2回クリックしたり、別のタブで送信したりできる
const ALLOWED_ARGUMENTS = new Map([
  ["mcp__playwright__browser_navigate", ["url"]],
  ["mcp__playwright__browser_snapshot", ["target", "depth", "boxes"]],
  ["mcp__playwright__browser_find", ["text", "regex", "maxResults"]],
  ["mcp__playwright__browser_click", ["target", "element"]],
  ["mcp__playwright__browser_fill_form", ["fields"]],
  ["mcp__playwright__browser_wait_for", ["time", "text", "textGone"]],
  ["mcp__playwright__browser_close", []],
]);

// 書き方の不完全なURLは、Playwright MCPが別のURLに補完する（例：http:/localhost:8000）。
// 解釈した結果だけでは見分けられないため、渡された文字列の先頭も確かめる
const ALLOWED_URL_START = /^http:\/\/localhost:8000(?=$|[/?#])/;

function isAllowedUrl(url) {
  if (typeof url !== "string" || !ALLOWED_URL_START.test(url) || !URL.canParse(url)) {
    return false;
  }
  const { protocol, hostname, port } = new URL(url);
  return protocol === "http:" && hostname === "localhost" && port === "8000";
}

/** 拒否する理由を返す。問題がなければ null を返す。 */
function findProblem(input) {
  const toolName = input?.tool_name;
  const toolInput = input?.tool_input;

  const allowedArguments = ALLOWED_ARGUMENTS.get(toolName);
  if (!allowedArguments) {
    return `使用を認めていないツールです（${toolName}）`;
  }
  if (toolInput === null || typeof toolInput !== "object" || Array.isArray(toolInput)) {
    return "ツールの引数を読み取れません";
  }
  const unexpected = Object.keys(toolInput).filter((name) => !allowedArguments.includes(name));
  if (unexpected.length > 0) {
    const allowed = allowedArguments.length > 0
      ? `指定できるのは、${allowedArguments.join("、")} だけです`
      : "引数は指定できません";
    return `指定できない引数があります（${unexpected.join("、")}）。${allowed}`;
  }
  if (allowedArguments.includes("url") && !isAllowedUrl(toolInput.url)) {
    return "開けるのは、http://localhost:8000 で始まるURLだけです";
  }
  return null;
}

async function readProblem() {
  try {
    return findProblem(JSON.parse(await text(process.stdin)));
  } catch {
    return "フックへの入力を読み取れません";
  }
}

const problem = await readProblem();
if (problem !== null) {
  console.error(`${problem}。別の方法を試さずに停止し、人の指示を待ってください。`);
  // process.exit() を使うと、理由を出力し終える前に終了することがある
  process.exitCode = 2;
}
