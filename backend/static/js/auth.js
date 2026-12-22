const reveal = document.getElementById("reveal");
if (reveal) {
  const password = document.getElementById("password");
  reveal.addEventListener("click", () => {
    password.type = password.type === "password" ? "text" : "password";
    reveal.setAttribute("aria-pressed", password.type === "text");
  });
  password.form.addEventListener("submit", () => {
    password.type = "password";
    const button = password.form.querySelector("[data-loading]");
    button.disabled = true;
    button.textContent = "Connexion en cours…";
  });
}
