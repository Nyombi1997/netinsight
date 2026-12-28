(() => {
  const panel = document.getElementById("capacity-panel");
  const status = document.getElementById("capacity-status");
  let busy = false;
  NI.every("capacities", async () => {
    if (busy || document.hidden || document.querySelector("#rapport:focus-within")) return;
    busy = true;
    try {
      const response = await NI.poll(panel.dataset.url + location.search);
      status.textContent = "";
      if (!response) return;
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const spec = JSON.parse(doc.getElementById("spec-capacity").textContent);
      const position = [scrollX, scrollY];
      for (const selector of ["[data-capacity-summary]", "#rapport"]) {
        NI.patch(panel.querySelector(selector), doc.querySelector(selector));
      }
      if (JSON.stringify(panel.querySelector("canvas")?._spec) !== JSON.stringify(spec)) NI.renderChart("capacity", spec);
      window.scrollTo(...position);
      status.textContent = "";
    } catch {
      status.textContent = "Actualisation impossible. Vérifiez votre session.";
    } finally { busy = false; }
  });
})();
