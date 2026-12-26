const search = document.querySelector("#filter");
const statusFilter = document.querySelector("#status-filter");
search.value = sessionStorage.getItem("ndr-search") || "";
statusFilter.value = sessionStorage.getItem("ndr-status") || "";

function filterRows() {
  sessionStorage.setItem("ndr-search", search.value);
  sessionStorage.setItem("ndr-status", statusFilter.value);
  for (const row of document.querySelectorAll("tbody tr")) {
    row.hidden = !row.innerText.toLowerCase().includes(search.value.toLowerCase()) ||
      Boolean(statusFilter.value && row.dataset.status !== statusFilter.value);
  }
}
search.addEventListener("input", filterRows);
statusFilter.addEventListener("change", filterRows);
filterRows();
setInterval(() => {
  if (!["INPUT", "SELECT"].includes(document.activeElement.tagName)) location.reload();
}, 15000);
