import {
    createRequestState,
    setVisionData,
    setGeneratedQuestions,
    setImageFromUrl,
    getImageFromUrl,
    getRequestState,
    setDescription,
    setProductRequestId
} from "./state.js";

import {
    clearPendingQuestions,
    savePendingQuestions,
    takePendingQuestionsForResume,
} from "./pending-questions.js";

import { sendToAI } from "./ai.js";
import { escapeHtml } from "./escape-html.js";
import { showGuestLimitNotice } from "./guest-limit.js";
import { clearParsedMarketplace, getParsedMarketplace } from "./marketplaces.js";

function getCsrfToken() {
    const cookie = document.cookie
        .split("; ")
        .find(item => item.startsWith("csrftoken="));

    return cookie
        ? decodeURIComponent(cookie.substring("csrftoken=".length))
        : "";
}

let activeRequestId = null;
let displayedRequestId = null;

export function initYandexImport() {
    const dialog = document.getElementById("yandexImportDialog");
    if (!dialog) return;

    const field = document.getElementById("yandexImportText");
    const description = document.getElementById("description");
    document.getElementById("openYandexImport").addEventListener("click", () => dialog.showModal());
    document.getElementById("cancelYandexImport").addEventListener("click", () => dialog.close());
    document.getElementById("yandexImportForm").addEventListener("submit", event => {
        event.preventDefault();
        const text = field.value.trim();
        if (!text) {
            field.value = "";
            field.reportValidity();
            return;
        }
        description.value = text;
        description.dataset.marketplaceTextImport = "yandex_market";
        const url = document.getElementById("imageUrl");
        url.value = "";
        url.dispatchEvent(new Event("input"));
        field.value = "";
        dialog.close();
    });
    document.getElementById("imageUrl").addEventListener("input", () => {
        if (getInputUrl()) delete description.dataset.marketplaceTextImport;
    });
}

export function getActiveRequestId() {
    return activeRequestId;
}


export function getDisplayedRequestId() {
    return displayedRequestId;
}


function getDescription() {

    const element =
        document.getElementById("description");

    if (!element)
        return "";

    return element.value.trim();

}

function getImageFiles() {

    const inputs = [
        document.getElementById("productImage"),
        document.getElementById("productFiles")
    ];


    const files = [];
    const seen = new Set();


    inputs.forEach(input => {

        if (
            !input ||
            !input.files ||
            !input.files.length
        ) {

            return;

        }


        Array.from(input.files).forEach(file => {

            if (
                !file ||
                !file.type ||
                !file.type.startsWith("image/")
            ) {

                return;

            }


            const key =
                `${file.name}_${file.size}_${file.lastModified}`;


            if (seen.has(key)) {

                return;

            }


            seen.add(key);

            files.push(file);

        });

    });


    console.log(
        "TOTAL IMAGE FILES:",
        files.length
    );


    return files;

}


function getInputUrl() {

    const element =
        document.getElementById("imageUrl");

    if (!element) {

        return "";

    }


    return normalizeInputUrl(
        element.value
    );

}


function normalizeInputUrl(url) {

    if (!url) {

        return "";

    }


    url =
        String(url).trim();


    const markdownMatch =
        url.match(
            /^\[.*?\]\((https?:\/\/.+?)\)$/
        );


    if (markdownMatch) {

        url =
            markdownMatch[1];

    }


    url =
        url
            .replace(/^<|>$/g, "")
            .trim();


    return url;

}


function isImageUrl(url) {

    if (!url) {

        return false;

    }


    url =
        normalizeInputUrl(url);


    if (
        url.includes(
            "/api/wb-image-proxy/"
        )
    ) {

        return true;

    }


    const cleanUrl =
        url
            .split("?")[0]
            .toLowerCase();


    return (
        /\.(jpg|jpeg|png|gif|webp|bmp|avif)$/i
            .test(cleanUrl)
    );

}


function isWildberriesUrl(url) {

    if (!url)
        return false;


    return (
        url.includes("wildberries.ru/catalog/") ||
        url.includes("www.wildberries.ru/catalog/") ||
        url.includes("wb.ru/catalog/")
    );

}


function isYandexMarketUrl(url) {

    if (!url) {

        return false;

    }


    return (
        url.includes("market.yandex.ru/") ||
        url.includes("market.yandex.com/")
    );

}


function showImagePreview(imageUrl) {

    if (!imageUrl)
        return;


    const container =
        document.getElementById(
            "previewImages"
        );


    const previewContainer =
        document.getElementById(
            "previewContainer"
        );


    if (!container) {

        console.warn(
            "previewImages не найден"
        );

        return;

    }


    if (previewContainer) {

        previewContainer.style.display =
            "block";

    }


    const img =
        document.createElement(
            "img"
        );

    let previewUrl =
        imageUrl;


    if (
        !imageUrl.includes(
            "/api/wb-image-proxy/"
        )
    ) {

        previewUrl =
            "/api/wb-image-proxy/?url=" +
            encodeURIComponent(
                imageUrl
            );

    }


    img.src =
        previewUrl;

    img.className =
        "preview-image";

    img.alt =
        "Изображение товара";


    img.onload =
        function () {

            console.log(
                "PREVIEW IMAGE LOADED:",
                previewUrl
            );

        };


    img.onerror =
        function () {

            console.error(
                "PREVIEW IMAGE LOAD ERROR:",
                previewUrl
            );

        };


    container.appendChild(
        img
    );


    console.log(
        "IMAGE PREVIEW ADDED:",
        previewUrl
    );

}


async function loadMarketplaceProduct(
    url,
    requestId
) {

    console.trace(
        "🔥 LOAD MARKETPLACE PRODUCT CALLED:",
        url
    );


    console.log(
        "MARKETPLACE URL:",
        url
    );


    console.log(
        "MARKETPLACE REQUEST ID:",
        requestId
    );


    try {

        console.trace(
            "🚨 QUESTIONS.JS → POST /api/parse_product/"
        );


        const response =
            await fetch(
                "/api/parse_product/",
                {
                    method: "POST",

                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": getCsrfToken()
                    },

                    body: JSON.stringify({
                        url: url,
                        image_url: url
                    })
                }
            );


        const data =
            await response.json();


        console.log(
            "MARKETPLACE RESPONSE:",
            data
        );


        if (!response.ok) {

            throw new Error(
                data.error ||
                `HTTP ${response.status}`
            );

        }


        if (data.error) {

            throw new Error(
                data.error
            );

        }


        if (data.image_url) {

            setImageFromUrl(
                requestId,
                data.image_url
            );


            console.log(
                "RESOLVED IMAGE URL FOR REQUEST:",
                requestId,
                data.image_url
            );


            showImagePreview(
                data.image_url
            );

        }


        const descriptionElement =
            document.getElementById(
                "description"
            );


        if (descriptionElement) {

            const marketplaceDescription =
                formatMarketplaceData(data);


            if (marketplaceDescription) {

                descriptionElement.value =
                    marketplaceDescription;


                setDescription(
                    requestId,
                    marketplaceDescription
                );


                console.log(
                    "DESCRIPTION UPDATED:",
                    marketplaceDescription
                );


                console.log(
                    "DESCRIPTION SAVED FOR REQUEST:",
                    requestId
                );

            }

        }


        return data;

    }

    catch (error) {

        console.error(
            "MARKETPLACE LOAD ERROR:",
            error
        );


        throw error;

    }

}


function formatMarketplaceData(data) {

    let text = "";


    if (data.title) {

        text +=
            `Название: ${data.title}\n\n`;

    }


    if (
        data.specifications &&
        typeof data.specifications === "object"
    ) {

        text +=
            "Характеристики:\n";


        Object.entries(
            data.specifications
        ).forEach(
            ([key, value]) => {

                if (
                    key &&
                    value !== undefined &&
                    value !== null &&
                    String(value).trim()
                ) {

                    text +=
                        `${key}: ${value}\n`;

                }

            }
        );

    }


    if (data.imt_name) {

        text +=
            `Название: ${data.imt_name}\n\n`;

    }


    if (data.subj_root_name) {

        text +=
            `Категория: ${data.subj_root_name}\n\n`;

    }


    if (data.subj_name) {

        text +=
            `Подкатегория: ${data.subj_name}\n\n`;

    }


    if (data.vendor_code) {

        text +=
            `Артикул продавца: ${data.vendor_code}\n\n`;

    }


    if (
        data.options &&
        Array.isArray(data.options) &&
        data.options.length
    ) {

        text +=
            "Характеристики:\n";


        data.options.forEach(
            item => {

                if (
                    item.name &&
                    item.value
                ) {

                    text +=
                        `${item.name}: ${item.value}\n`;

                }

            }
        );

    }


    if (
        data.compositions &&
        Array.isArray(data.compositions) &&
        data.compositions.length
    ) {

        text +=
            "\nСостав:\n";


        data.compositions.forEach(
            item => {

                if (item.name) {

                    text +=
                        `${item.name.trim()}\n`;

                }

            }
        );

    }


    return text.trim();

}


async function resolveImageSource(
    requestId
) {

    console.log(
        "RESOLVE IMAGE SOURCE FOR REQUEST:",
        requestId
    );

    const imageFiles =
        getImageFiles();


    if (imageFiles.length) {

        console.log(
            "IMAGE SOURCE: FILES"
        );


        console.log(
            "NUMBER OF FILES:",
            imageFiles.length
        );


        imageFiles.forEach(
            (file, index) => {

                console.log(
                    `IMAGE FILE ${index + 1}:`,
                    file.name,
                    file.size,
                    file.type
                );

            }
        );


        return {

            type: "files",

            files: imageFiles

        };

    }

    const savedImageUrl =
        getImageFromUrl(
            requestId
        );


    if (savedImageUrl) {

        const url =
            normalizeInputUrl(
                savedImageUrl
            );


        if (url) {

            console.log(
                "IMAGE SOURCE: SAVED REQUEST URL"
            );


            console.log(
                "SAVED IMAGE:",
                url
            );


            return {

                type: "url",

                url: url

            };

        }

    }

    const inputUrl =
        getInputUrl();


    if (!inputUrl) {

        return null;

    }


    console.log(
        "INPUT URL:",
        inputUrl
    );

    if (isImageUrl(inputUrl)) {

        console.log(
            "IMAGE SOURCE: DIRECT IMAGE URL"
        );


        setImageFromUrl(
            requestId,
            inputUrl
        );


        showImagePreview(
            inputUrl
        );


        return {

            type: "url",

            url: inputUrl

        };

    }

    if (
        isWildberriesUrl(inputUrl) ||
        isYandexMarketUrl(inputUrl)
    ) {

        console.log(
            "IMAGE SOURCE: MARKETPLACE FALLBACK"
        );


        const data =
            await loadMarketplaceProduct(
                inputUrl,
                requestId
            );

        getRequestState(requestId).marketplaceTnved = data.marketplace_tnved;

        if (
            data &&
            data.image_url
        ) {

            setImageFromUrl(
                requestId,
                data.image_url
            );


            console.log(
                "MARKETPLACE IMAGE SAVED FOR REQUEST:",
                requestId,
                data.image_url
            );


            return {

                type: "url",

                url: data.image_url

            };

        }


        if (getDescription()) {
            return null;
        }

        throw new Error("Маркетплейс не вернул фото или описание товара.");

    }


    console.warn(
        "Не удалось определить источник изображения:",
        inputUrl
    );


    return null;

}


export async function generateQuestions(draft = null) {
    const savedEntries = Array.isArray(draft?.entries)
        ? draft.entries
        : null;

    const parsedMarketplace = getParsedMarketplace(getInputUrl());
    const existingImageUrl = parsedMarketplace?.imageUrl || null;


    const requestId =
        createRequestState();


    if (existingImageUrl) {

        setImageFromUrl(
            requestId,
            existingImageUrl
        );


        console.log(
            "EXISTING MARKETPLACE IMAGE SAVED FOR REQUEST:",
            requestId,
            existingImageUrl
        );

    }


    console.log(
        "================================"
    );


    console.log(
        "=== GENERATE QUESTIONS ==="
    );


    console.log(
        "REQUEST ID:",
        requestId
    );


    activeRequestId =
        requestId;


    let description = getDescription();
    let imageSource = null;
    let marketplaceTextImport = document.getElementById("description")?.dataset.marketplaceTextImport;
    let classificationDate = document.getElementById("classificationDate")?.value;

    if (savedEntries) {
        const saved = new FormData();

        for (const [name, value] of savedEntries) {
            saved.append(name, value);
        }

        description = String(saved.get("description") || "");
        marketplaceTextImport = saved.get("marketplace_text_import");
        classificationDate = saved.get("classification_date");
        getRequestState(requestId).marketplaceTnved = {
            source: saved.get("marketplace_source"),
            code: saved.get("marketplace_code"),
        };
        const files = saved.getAll("image");
        const url = saved.get("image_url");

        if (files.length) {
            imageSource = {type: "files", files};
        } else if (url) {
            imageSource = {type: "url", url};
        }
    } else {
        getRequestState(requestId).marketplaceTnved = parsedMarketplace?.tnved;
        try {
            imageSource = await resolveImageSource(requestId);
        } catch (error) {
            console.error("IMAGE SOURCE ERROR:", error);
            alert(
                "Не удалось получить изображение товара:\n" + error.message
            );
            return;
        }

        description = getDescription();
    }

    setDescription(
        requestId,
        description
    );


    console.log(
        "FINAL DESCRIPTION:",
        description
    );


    console.log(
        "FINAL IMAGE SOURCE:",
        imageSource
    );


    if (
        !description &&
        !imageSource
    ) {

        alert(
            "Необходимо указать описание или изображение"
        );


        return;

    }

    if (
        imageSource &&
        imageSource.type === "url"
    ) {

        setImageFromUrl(
            requestId,
            imageSource.url
        );

    }


    const formData =
        new FormData();


    formData.append(
        "description",
        description
    );

    if (classificationDate) {
        formData.append("classification_date", classificationDate);
    }

    const marketplaceTnved = getRequestState(requestId).marketplaceTnved;
    if (marketplaceTextImport) {
        formData.append("marketplace_text_import", marketplaceTextImport);
    } else if (marketplaceTnved?.code) {
        formData.append("marketplace_source", marketplaceTnved.source);
        formData.append("marketplace_code", marketplaceTnved.code);
    }

    if (
        imageSource &&
        imageSource.type === "files"
    ) {

        console.log(
            "SENDING IMAGE FILES:",
            imageSource.files
        );


        imageSource.files.forEach(
            (file, index) => {

                console.log(
                    `SENDING IMAGE ${index + 1}:`,
                    file.name
                );


                formData.append(
                    "image",
                    file
                );

            }
        );

    }

    else if (
        imageSource &&
        imageSource.type === "url"
    ) {

        console.log(
            "SENDING IMAGE URL:",
            imageSource.url
        );


        formData.append(
            "image_url",
            imageSource.url
        );

    }


    const loader =
        document.getElementById(
            "loader"
        );


    if (loader) {

        loader.style.display =
            "block";

    }


    try {

        const response =
            await fetch(
                "/api/generate-questions/",
                {
                    method: "POST",
                    headers: {
                        "X-CSRFToken": getCsrfToken()
                    },
                    body: formData
                }
            );


        const data =
            await response.json();


        console.log(
            "GENERATE QUESTIONS RESPONSE:",
            data
        );

        if (
            response.status === 403 &&
            data.code === "GUEST_LIMIT_REACHED"
        ) {
            try {
                await savePendingQuestions(formData);
            } catch (error) {
                console.error("Не удалось сохранить черновик:", error);
                alert(
                    "Браузер не сохранил запрос. После входа может "
                    + "потребоваться снова выбрать товар."
                );
            }

            showGuestLimitNotice();
            return;
        }

        if (!response.ok) {

            alert(
                "Ошибка сервера: " +
                (
                    data.error ||
                    response.status
                )
            );


            return;

        }


        if (data.error) {

            alert(
                "Ошибка: " +
                data.error
            );


            return;

        }

        if (marketplaceTextImport && typeof data.description === "string") {
            description = data.description;
            setDescription(requestId, description);
        }
        setProductRequestId(requestId, data.request_id);
        getRequestState(requestId).classificationDate = data.classification_date;
        if (savedEntries) {
            clearPendingQuestions(draft.id).catch(error => {
                console.error("Не удалось удалить черновик:", error);
            });
        }
        if (data.image_warning) {
            alert(data.image_warning);
        }
        const visionData =
            data && data.detected_product
                ? data
                : null;


        if (visionData) {

            setVisionData(
                requestId,
                visionData
            );


            const detectedBlock =
                document.getElementById(
                    "detectedProductBlock"
                );


            if (detectedBlock) {

                detectedBlock.style.display =
                    "block";

            }


            const detectedText =
                document.getElementById(
                    "detectedProductText"
                );


            if (detectedText) {

                detectedText.innerText =
                    data.detected_product;

            }

        }

        const questions =
            Array.isArray(data.questions)
                ? data.questions
                : [];


        setGeneratedQuestions(
            requestId,
            questions
        );


        console.log(
            "QUESTIONS SAVED FOR REQUEST:",
            requestId
        );

        if (questions.length === 0) {

            console.log(
                "NO ADDITIONAL QUESTIONS FOR REQUEST:",
                requestId
            );


            displayedRequestId =
                requestId;


            sendToAI(
                [],
                description,
                visionData,
                requestId
            );


            resetProductForm();


            return;

        }

        renderQuestions(
            questions,
            requestId
        );

    }

    catch (error) {

        console.error(
            "GENERATE QUESTIONS ERROR:",
            error
        );


        alert(
            "Ошибка при получении вопросов: " +
            error.message
        );

    }

    finally {

        if (loader) {

            loader.style.display =
                "none";
        }
    }
}

export async function resumePendingQuestions() {
    if (
        document.body.dataset.authenticated !== "true"
        || !document.getElementById("generateBtn")
    ) {
        return;
    }

    try {
        const draft = await takePendingQuestionsForResume();

        if (draft) {
            await generateQuestions(draft);
        }
    } catch (error) {
        console.error("Не удалось восстановить черновик:", error);
        alert("Не удалось восстановить запрос. Попробуйте выбрать товар снова.");
    }
}

export function renderQuestions(
    questions,
    requestId
) {

    displayedRequestId =
        requestId;


    console.log(
        "DISPLAYING QUESTIONS FOR REQUEST:",
        requestId
    );


    const container =
        document.getElementById(
            "questionsContainer"
        );


    if (!container) {

        console.error(
            "questionsContainer не найден"
        );


        return;

    }


    container.innerHTML =
        "";


    questions.forEach(
        (q, index) => {

            let html =
                `
                <div class="mb-4">

                    <h5>
                        ${escapeHtml(q.question)}
                    </h5>
                `;


            if (q.input_type === "number") {
                html += `<input type="text" inputmode="decimal"
                    name="measurement_${index}" aria-label="${escapeHtml(q.question)}"
                    placeholder="${escapeHtml(q.unit || "")}" autocomplete="off">`;
            } else if (
                q.options &&
                q.options.length
            ) {

                q.options.forEach(
                    option => {

                        html +=
                            `
                            <div class="form-check">

                                <input
                                    class="form-check-input"
                                    type="radio"
                                    name="question_${index}"
                                    value="${escapeHtml(option)}"
                                >

                                <label
                                    class="form-check-label"
                                >
                                    ${escapeHtml(option)}
                                </label>

                            </div>
                            `;

                    }
                );

            }


            html +=
                `
                </div>
                `;


            container.innerHTML +=
                html;

        }
    );

    // Parents precede their dependents. Recalculate descendants when
    // a selection is cleared by hiding its parent.
    const conditional = [];
    for (const [index, question] of questions.entries()) {
        const conditions = [question.show_if, question.also_if].filter(Boolean);
        if (!conditions.length) continue;
        const options = container.querySelectorAll(`input[name="question_${index}"]`);
        const wrapper = options[0]?.closest(".mb-4");
        if (!wrapper) continue;
        const parents = conditions.map(condition => ({
            index: questions.findIndex(item => item.question === condition.question),
            value: condition.answer,
        }));
        conditional.push(() => {
            wrapper.hidden = !parents.every(parent =>
                container.querySelector(`input[name="question_${parent.index}"]:checked`)?.value === parent.value
            );
            options.forEach(option => {
                option.disabled = wrapper.hidden;
                if (wrapper.hidden) option.checked = false;
            });
        });
    }
    const updateVisibility = () => conditional.forEach(update => update());
    container.querySelectorAll('input[type="radio"]').forEach(option =>
        option.addEventListener("change", updateVisibility)
    );
    updateVisibility();

    const modal =
        document.getElementById(
            "questionsModal"
        );


    if (modal) {

        modal.showModal();

    }

}


export function resetProductForm() {

    console.log(
        "RESET PRODUCT FORM"
    );

    const description =
        document.getElementById(
            "description"
        );


    if (description) {

        description.value = "";
        delete description.dataset.marketplaceTextImport;

    }

    const classificationDateInput = document.getElementById("classificationDate");
    if (classificationDateInput) classificationDateInput.value = "";

    const imageUrl =
        document.getElementById(
            "imageUrl"
        );


    if (imageUrl) {

        imageUrl.value = "";

    }

    const productImage =
        document.getElementById(
            "productImage"
        );


    if (productImage) {

        productImage.value = "";

    }

    const productFiles =
        document.getElementById(
            "productFiles"
        );


    if (productFiles) {

        productFiles.value = "";

    }

    window.imageFromUrl =
        null;
    clearParsedMarketplace();

    const previewImages =
        document.getElementById(
            "previewImages"
        );


    if (previewImages) {

        previewImages.innerHTML =
            "";

    }


    const previewContainer =
        document.getElementById(
            "previewContainer"
        );


    if (previewContainer) {

        previewContainer.style.display =
            "none";

    }

    const detectedProductBlock =
        document.getElementById(
            "detectedProductBlock"
        );


    if (detectedProductBlock) {

        detectedProductBlock.style.display =
            "none";

    }


    const detectedProductText =
        document.getElementById(
            "detectedProductText"
        );


    if (detectedProductText) {

        detectedProductText.innerText =
            "";

    }

    const questionsContainer =
        document.getElementById(
            "questionsContainer"
        );


    if (questionsContainer) {

        questionsContainer.innerHTML =
            "";

    }

    const modal =
        document.getElementById(
            "questionsModal"
        );


    if (modal) {

        modal.close();

    }


    console.log(
        "PRODUCT FORM RESET COMPLETE"
    );

}

