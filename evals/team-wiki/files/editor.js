// Runs in the browser on the edit page. Saves two seconds after the last key press.
export async function openEditor(id, form) {
  const page = await (await fetch(`/pages/${id}`)).json();
  form.title.value = page.title;
  form.text.value = page.text;

  let timer;
  form.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(save, 2000);
  });

  async function save() {
    await fetch(`/pages/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: form.title.value, text: form.text.value, labels: page.labels }),
    });
    form.querySelector(".status").textContent = "Saved";
  }
}
