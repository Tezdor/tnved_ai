export function unitTable(final) {
    const wrapper = document.createElement("section");
    const title = document.createElement("h3");
    title.textContent = "Отдельная оценка машин · " + final.classification_date;
    const note = document.createElement("p");
    note.textContent = "Показаны распознанные узлы. Для каждого проверяемого узла модели оценивают один вариант из справочника. Прочерк означает, что код не подтверждён.";
    const table = document.createElement("table");
    table.className = "unit-table";
    const labels = ["Узел", "OpenAI", "DeepSeek", "GigaChat", "Яндекс", "Итог"];
    const header = table.createTHead().insertRow();
    for (const label of labels) {
        const th = document.createElement("th");
        th.textContent = label;
        header.append(th);
    }
    const body = table.createTBody();
    for (const unit of final.components) {
        const row = body.insertRow();
        const keys = ["openai", "deepseek", "gigachat", "yandex"];
        const values = [unit.name, ...keys.map(k => unit.models[k] || "Нет запроса"), unit.code];
        values.forEach((value, i) => {
            const cell = row.insertCell();
            cell.dataset.label = labels[i];
            cell.textContent = value;
        });
        const reason = body.insertRow().insertCell();
        reason.colSpan = labels.length;
        reason.textContent = unit.reasoning;
    }
    wrapper.append(title, note, table);
    return wrapper;
}
