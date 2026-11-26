"use strict";

for (const widget of document.querySelectorAll("[data-photo-input]")) {
  const input = widget.querySelector("input[type=file]");
  const preview = widget.querySelector(".photo-preview");
  const image = preview.querySelector("img");
  const text = preview.querySelector("span");
  let objectUrl;
  input.addEventListener("change", () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    input.setCustomValidity("");
    const file = input.files[0];
    preview.hidden = !file;
    if (!file) return;
    if (file.size > 3 * 1024 * 1024) {
      input.setCustomValidity("Choose a photo under 3 MB.");
      input.reportValidity();
      image.hidden = true;
      text.textContent = "Choose a photo under 3 MB.";
      return;
    }
    objectUrl = URL.createObjectURL(file);
    image.hidden = false;
    image.src = objectUrl;
    text.textContent = file.name;
  });
}

for (const form of document.querySelectorAll("[data-repair-review]")) {
  const decision = form.elements.namedItem("decision");
  const note = form.elements.namedItem("review_note");
  const update = () => { note.required = decision.value === "returned"; };
  decision.addEventListener("change", update);
  update();
}
