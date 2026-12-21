// Used by the price list page.
export async function savePrice(form, version) {
  const body = { product: form.product, amount: form.amount, version };
  const res = await fetch(`/prices/${form.id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (res.status === 409) {
    // someone else saved first: take the newest version number and try again
    const { current } = await res.json();
    return savePrice(form, current.version);
  }
  return res.json();
}
