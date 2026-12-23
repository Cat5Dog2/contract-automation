// 二重送信を防ぐため、確認画面のボタンを押したら、直ちにすべてのボタンを無効にする
const form = document.querySelector("form.confirm");

function setDisabled(disabled) {
  for (const button of form.querySelectorAll("button")) {
    button.disabled = disabled;
  }
}

form.addEventListener("submit", () => setDisabled(true));

// ブラウザの「戻る」で無効のまま復元された場合は、押せる状態に戻す
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    setDisabled(false);
  }
});
