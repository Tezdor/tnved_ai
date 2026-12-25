const sourceNames = {
    wildberries: "Wildberries",
    yandex_market: "Яндекс Маркет",
};

export function createMarketplaceCodePicker(marketplace, models) {
    if (!marketplace || !Object.hasOwn(sourceNames, marketplace.source) || !/^\d{10}$/.test(marketplace.code)) {
        return null;
    }

    const field = document.createElement("label");
    field.textContent = "Выбрать вариант кода ТН ВЭД";
    const select = document.createElement("select");
    select.add(new Option("Выберите код", ""));
    const source = sourceNames[marketplace.source];
    const cardCode = document.createElement("p");
    cardCode.textContent = `${source} (из карточки) — ${marketplace.code}`;
    const addCode = (name, code) => {
        const option = new Option(`${name} — ${code}`);
        option.dataset.code = code;
        select.add(option);
    };
    addCode(`${source} (из карточки)`, marketplace.code);
    for (const {name, code} of models) {
        if (/^\d{10}$/.test(code)) {
            addCode(name, code);
        }
    }

    const selectedCode = document.createElement("output");
    select.addEventListener("change", () => {
        const code = select.selectedOptions[0]?.dataset.code;
        selectedCode.textContent = code ? `Выбранный код: ${code}` : "";
    });
    field.append(select, selectedCode);
    const picker = document.createElement("div");
    cardCode.className = "card-code";
    picker.append(cardCode, field);
    return picker;
}
