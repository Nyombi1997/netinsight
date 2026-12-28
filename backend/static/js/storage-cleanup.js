// Anciennes préférences du portail et de l’administration Django.
try {
  localStorage.removeItem("ni-theme");
  if (["auto", "light", "dark"].includes(localStorage.getItem("theme"))) {
    localStorage.removeItem("theme");
  }
} catch {
  // Le rendu reste indépendant du stockage du navigateur.
}
