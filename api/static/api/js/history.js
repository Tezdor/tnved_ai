import { downloadPDF } from "./pdf.js";
import { escapeHtml } from "./escape-html.js";
import { unitTable } from "./line-units.js";
import { createMarketplaceCodePicker } from "./marketplace-code.js";

document.addEventListener('DOMContentLoaded', loadHistory);

async function loadHistory() {

    const container = document.getElementById('historyContainer');

    try {
        const response = await fetch('/api/history/');
        const data = await response.json();

        container.innerHTML = '';

        data.forEach((item, index) => {

            const card = document.createElement('article');

            card.innerHTML = `
                <header>
                    <strong>Запрос №${data.length - index}</strong>
                    <small>${escapeHtml(new Date(item.created_at).toLocaleString())}</small>
                </header>

                <p><strong>Описание:</strong> <span class="result-plain-text">${escapeHtml(item.description || '-')}</span></p>

                <details>
                    <summary>🔎 Результаты моделей</summary>

                    ${item.results.map(r => `
                        <div style="margin-top:10px;">
                            <strong>${escapeHtml(r.model)}</strong><br>
                            Код: ${escapeHtml(r.tnved_code)}<br>
                            Уверенность: ${escapeHtml(r.confidence)}<br>
                            <span class="result-plain-text">${escapeHtml(r.reasoning || '-')}</span>
                        </div>
                        <hr>
                    `).join('')}
                </details>

                ${
                    item.final?.recommended_code === ""
                    ? '<footer><strong>Итог</strong><p class="history-final-message"></p></footer>'
                    : item.final
                    ? `
                    <footer>
                        <strong> Итог:</strong><br>
                        ${item.final.classification_date ? `Дата классификации: ${escapeHtml(item.final.classification_date)}<br>` : ""}
                        Код: ${escapeHtml(item.final.recommended_code)}<br>
                        Уверенность: ${escapeHtml(item.final.confidence)}<br>
                        Поддержка: ${escapeHtml(item.final.supported_by.join(', '))}
                    </footer>
                    `
                    : ''
                }
            `;

            const finalMessage = card.querySelector(".history-final-message");
            const marketplacePicker = createMarketplaceCodePicker(
                item.marketplace_tnved,
                item.results.map(result => ({name: result.model, code: result.tnved_code})),
            );
            if (marketplacePicker) {
                card.querySelector("details").after(marketplacePicker);
            }
            if (item.final?.components?.length) {
                card.querySelector("details").replaceWith(unitTable(item.final));
                if (!finalMessage) card.querySelector("footer").remove();
            }
            if (finalMessage) {
                finalMessage.textContent = item.final.reasoning;
            }

            if (item.can_retry) {
                const retryButton = document.createElement("button");
                retryButton.type = "button";
                retryButton.textContent = "Повторить анализ";
                const retryStatus = document.createElement("p");
                retryStatus.setAttribute("role", "status");
                retryButton.addEventListener("click", async () => {
                    retryButton.disabled = true;
                    retryStatus.textContent = "Анализ выполняется…";
                    try {
                        const response = await fetch("/api/analyze-product/", {
                            method: "POST",
                            headers: {
                                "Content-Type": "application/json",
                                "X-CSRFToken": document.querySelector("#historyCsrf input").value,
                            },
                            body: JSON.stringify({request_id: item.id, retry: true}),
                        });
                        const result = await response.json();
                        if (!response.ok) {
                            retryStatus.textContent = result.error || "Не удалось повторить анализ.";
                            return;
                        }
                        await loadHistory();
                    } catch {
                        retryStatus.textContent = "Не удалось повторить анализ. Попробуйте позже.";
                    } finally {
                        retryButton.disabled = false;
                    }
                });
                card.append(retryButton, retryStatus);
            }

            const pdfButton = document.createElement("button");

            pdfButton.type = "button";
            pdfButton.className = "secondary outline download-pdf-btn";
            pdfButton.textContent = "Скачать PDF";

            pdfButton.addEventListener("click", () => {
                const results = {
                    final: item.final
                };

                for (const modelResult of item.results) {
                    results[modelResult.model] = {
                        tnved_code: modelResult.tnved_code,
                        title: modelResult.title,
                        confidence: modelResult.confidence,
                        reasoning: modelResult.reasoning
                    };
                }

                downloadPDF(results, pdfButton);
            });

            card.appendChild(pdfButton);
            container.appendChild(card);
        });

    } catch (err) {
        container.textContent = 'Ошибка загрузки истории: ' + err;
    }
}
