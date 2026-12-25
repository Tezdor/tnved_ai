from concurrent.futures import ThreadPoolExecutor

from datetime import timedelta

from ...models import FinalResult, ModelResult, ProductRequest
from ..final_decision_service import make_final_decision, make_uncertain_result
from ..catalog_search import catalog_candidates
from ..apple_details import apple_questions
from ..bearing_details import HOUSING_OPTIONS, TYPE_OPTIONS, bearing_details
from ..garment_details import sweater_is_heavy, sweater_weight_relevant
from .catalog import check_proposed_code, classification_date, normalize_proposed_code
from .quantitative_rules import (
    product_facts, missing_bounds, incompatible_bounds, residual_conflict, shared_missing_features, FEATURES,
)
from .product_constraints import rule_selection
from .coffee_details import questions as coffee_questions
from .categorical_rules import categorical_facts, categorical_status, categorical_questions, FEATURES as CATEGORY_FEATURES
from .legal_requirements import document_answers, documentary_status, document_question
from .complex_product_rules import decision as complex_decision, confirmed_material
from ..deepseek_service import ask_deepseek
from ..gigachat_service import ask_gigachat
from ..openai_service import analyze_tnved
from ..utils import normalize_confidence
from ..yandex_service import ask_yandex_gpt

from django.db import transaction
from django.utils import timezone


def safe_call(future):
    try:
        result = future.result()
        result["confidence"] = normalize_confidence(
            result.get("confidence")
        )
        return result
    except Exception as error:
        return {
            "tnved_code": "-",
            "title": "Ошибка",
            "confidence": 0,
            "reasoning": str(error),
            "_unavailable": True,
        }


def run_models(data):
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = (
            executor.submit(analyze_tnved, data),
            executor.submit(ask_deepseek, data),
            executor.submit(ask_gigachat, data),
            executor.submit(ask_yandex_gpt, data),
        )
        return tuple(safe_call(future) for future in futures)

class AnalysisConflict(Exception):
    pass

class AnalysisNotFound(Exception):
    pass

def claim_analysis(available_requests, request_id, run_id, data):
    with transaction.atomic():
        product_request = (
            available_requests.select_for_update()
            .filter(id=request_id)
            .first()
        )

        if product_request is None:
            raise AnalysisNotFound("Запрос не найден или недоступен.")

        final = FinalResult.objects.filter(request=product_request).first()
        retry = data.get("retry") is True
        if final is not None and (not retry or final.recommended_code != ""):
            raise AnalysisConflict(
                "Этот запрос уже проанализирован. Создайте новый запрос."
            )
        if retry and final is None:
            raise AnalysisConflict("У этого запроса пока нет результата для повторного анализа.")
        if retry and product_request.analysis_retry_data is not None:
            data = {**product_request.analysis_retry_data, "retry": True}
        elif retry and "description" not in data:
            raise AnalysisConflict("Данные для повтора этого запроса не сохранились.")

        day = classification_date(data.get("classification_date"))

        now = timezone.now()

        if product_request.analysis_in_progress:
            started_at = product_request.analysis_started_at

            if started_at is None:
                raise AnalysisConflict(
                    "У запроса старая блокировка без времени начала. "
                    "Необходимо восстановление администратором."
                )

            if started_at > now - timedelta(minutes=15):
                raise AnalysisConflict(
                    "Анализ этого запроса уже выполняется."
                )

        product_request.analysis_in_progress = True
        product_request.analysis_started_at = now
        product_request.analysis_run_id = run_id
        product_request.description = data.get("description", "")
        product_request.save(
            update_fields=[
                "analysis_in_progress",
                "analysis_started_at",
                "analysis_run_id",
                "description",
            ]
        )

    return product_request.id, data, day


def release_analysis(request_id, run_id):
    ProductRequest.objects.filter(
        id=request_id,
        analysis_run_id=run_id
    ).update(
        analysis_in_progress=False,
        analysis_started_at=None,
        analysis_run_id=None
    )



def validate_model_result(result, day, allowed_codes, facts=None, categories=None, documents=None):
    proposed = result.get("tnved_code")
    if proposed in ("", "-", None) and result.get("reasoning"):
        return {
            "tnved_code": "-",
            "title": "Код не подтверждён",
            "confidence": 0,
            "reasoning": result["reasoning"],
        }

    code, error = check_proposed_code(proposed, day)
    if not error and facts is not None:
        rejected = incompatible_bounds(code, facts)
        residual_rejected, residual_missing = residual_conflict(code, facts, day)
        missing = missing_bounds(code, facts) + residual_missing
        if residual_rejected:
            error = f"Код {code} относится к прочим товарам, но подтверждённая характеристика соответствует специальной соседней позиции."
        elif rejected:
            error = f"Код {code} противоречит характеристикам товара: " + ", ".join(b.display() for b in rejected)
        elif missing:
            error = f"Для кода {code} уточните: " + ", ".join(dict.fromkeys(FEATURES[b.feature].title for b in missing)) + "."
    if not error and categories is not None:
        incompatible, missing_category = categorical_status(code, categories, day)
        if incompatible:
            error = f"Код {code} противоречит характеристикам товара. {incompatible}"
        elif missing_category:
            error = f"Для кода {code} уточните: {CATEGORY_FEATURES[missing_category].question}"
    if not error and documents is not None:
        rejected_note, missing_note = documentary_status(code, documents)
        if rejected_note:
            error = f"Для кода {code} отсутствует обязательное подтверждение по примечанию {rejected_note}."
        elif missing_note:
            error = f"Для кода {code} уточните: {document_question(missing_note, code)}"
    if not error and code not in allowed_codes:
        error = f"Код {code} отсутствует в списке кандидатов для этого товара."
    if error:
        return {
            "tnved_code": "-",
            "title": "Код не подтверждён",
            "confidence": 0,
            "reasoning": error,
        }
    return {**result, "tnved_code": code}


def _single(data, day):
    description = data.get("description")
    answers = data.get("answers")
    answers = answers if isinstance(answers, list) else []
    missing_weight = (sweater_weight_relevant(description, answers)
                      and sweater_is_heavy(description, answers) is None)
    bearing = bearing_details(description, answers, data.get("vision_data"))
    clarification = ""
    if bearing is not None:
        kind, housing, subtype = bearing
        fields = [label for value, label in zip(
            (kind, housing), ("какого типа подшипник", "поставляется ли он в сборе с корпусом")
        ) if value is None]
        if kind == TYPE_OPTIONS[1] and housing != HOUSING_OPTIONS[0] and subtype is None:
            fields.append("какого подтипа роликовый подшипник")
        if fields:
            clarification = f"Уточните, {' и '.join(fields)}."
    elif missing_weight:
        clarification = "Уточните массу одного свитера: меньше 600 г или 600 г и больше."

    missing_apple = apple_questions(description, answers, day, data.get("vision_data"))
    if missing_apple:
        clarification = "Уточните необходимые характеристики яблок. " + " ".join(
            question["question"] for question in missing_apple
        )

    missing_coffee = coffee_questions(description, answers)
    if missing_coffee:
        clarification = "Уточните необходимые характеристики кофе. " + " ".join(
            question["question"] for question in missing_coffee
        )
    complex_codes, required_complex = complex_decision(description, answers, day)
    if required_complex:
        clarification = "Уточните необходимые характеристики. " + " ".join(
            question["question"] for question in required_complex
        )
    categories = categorical_facts(description, answers)
    categories.update(confirmed_material(description, answers, day, complex_codes))
    documents = document_answers(answers)
    facts = product_facts(description, answers)
    _, required = rule_selection(description, facts)
    if required:
        clarification = "Уточните необходимые характеристики: " + ", ".join(
            FEATURES[key].title for key in required
        ) + "."

    choices = [] if clarification else catalog_candidates(data, day)
    # A missing explicit threshold across the plausible branch must not
    # be silently resolved through model voting.
    if choices and not clarification:
        missing = shared_missing_features(choices, facts)
        if missing:
            clarification = "Уточните необходимые характеристики: " + ", ".join(
                FEATURES[key].title for key in missing
            ) + "."
            choices = []
    if choices and not clarification:
        missing_categories = categorical_questions(choices, categories, day)
        if missing_categories:
            clarification = "Уточните необходимые характеристики. " + " ".join(
                question["question"] for question in missing_categories
            )
            choices = []
    allowed_codes = {candidate["code"] for candidate in choices}
    model_data = {**data, "catalog_candidates": choices, "classification_date": day.isoformat(),
                  "verified_measurements": {FEATURES[key].title: f"{value:f} {FEATURES[key].unit}"
                                            for key, value in facts.items()},
                  "verified_categories": {CATEGORY_FEATURES[key].question: value for key, value in categories.items()},
                  "documentary_answers": documents}
    if choices:
        responses = run_models(model_data)
    else:
        responses = tuple({"reasoning": clarification or "В справочнике не найдено подходящих кандидатов."}
                          for _ in range(4))
    model_results = tuple(
        validate_model_result(result, day, allowed_codes, facts, categories, documents) for result in responses
    )
    openai_result, deepseek_result, gigachat_result, yandex_result = model_results

    active_candidates = {r["tnved_code"] for r in model_results} - {"-"}
    if active_candidates:
        final_result = make_final_decision(
            *model_results,
            description=data.get("description", ""),
            answers=data.get("answers", []),
            vision_data=data.get("vision_data") or {},
            day=day,
            catalog_choices=[row for row in choices if row["code"] in active_candidates],
        )
        recommendation = final_result.get("recommended_code")
        if recommendation != "Уточнить":
            code = normalize_proposed_code(recommendation)
            if code in active_candidates:
                final_result["recommended_code"] = code
            else:
                final_result = make_uncertain_result(
                    f"Итоговый код не входит в список кандидатов, действующих на {day:%d.%m.%Y}."
                )
    elif clarification:
        final_result = make_uncertain_result(clarification)
    elif all(response.get("_unavailable") for response in responses):
        final_result = make_uncertain_result("Модели временно недоступны. Попробуйте позже")
        final_result["recommended_code"] = ""
    else:
        details = list(dict.fromkeys(
            result["reasoning"] for result in model_results
            if result.get("reasoning", "").startswith("Для кода ")
        ))
        final_result = make_uncertain_result(
            f"Ни один предложенный моделью код не подтверждён на {day:%d.%m.%Y}."
            + (" " + " ".join(details) if details else "")
        )
    final_result["classification_date"] = day.isoformat()
    final_result["catalog_candidates"] = choices

    final_result["confidence"] = (
        normalize_confidence(
            final_result.get(
                "confidence"
            )
        )
    )

    return (*model_results, final_result)


def run_and_save_analysis(data, claimed_request_id, run_id, day):
    from . import line_units
    description = data.get("description")
    answers = data.get("answers") if isinstance(data.get("answers"), list) else []
    units = line_units.detect(description)
    if units and line_units.response(answers, line_units.confirmation(units)) == line_units.YES:
        result = line_units.analyze(units, answers, day, run_models, validate_model_result)
    else:
        result = _single(data, day)
    openai_result, deepseek_result, gigachat_result, yandex_result, final_result = result

    with transaction.atomic():
        saved_request = (
            ProductRequest.objects
            .select_for_update()
            .get(id=claimed_request_id)
        )

        if (
            not saved_request.analysis_in_progress
            or saved_request.analysis_run_id != run_id
        ):
            raise AnalysisConflict("Эта попытка анализа больше не активна.")

        final = FinalResult.objects.filter(request=saved_request).first()
        if final is not None and (data.get("retry") is not True or final.recommended_code != ""):
            raise AnalysisConflict("Результат этого запроса уже сохранён.")

        # Убираем частичные ответы от прежних неудачных попыток.
        ModelResult.objects.filter(
            request=saved_request
        ).delete()

        for model_name, result in [
            ("openai", openai_result),
            ("deepseek", deepseek_result),
            ("gigachat", gigachat_result),
            ("yandex", yandex_result),
        ]:
            ModelResult.objects.create(
                request=saved_request,
                model_name=model_name,
                tnved_code=result.get("tnved_code", ""),
                title=result.get("title", ""),
                confidence=result.get("confidence", 0),
                reasoning=result.get("reasoning", "")
            )

        final_fields = {
            "components": final_result.get("components", []),
            "classification_date": day,
            "recommended_code": final_result["recommended_code"],
            "confidence": final_result["confidence"],
            "supported_by": final_result.get("supported_by", []),
            "reasoning": final_result.get("reasoning", ""),
        }
        if final is None:
            FinalResult.objects.create(request=saved_request, **final_fields)
        else:
            for field, value in final_fields.items():
                setattr(final, field, value)
            final.save(update_fields=final_fields.keys())

        saved_request.analysis_retry_data = (
            {
                "description": description,
                "answers": answers,
                "vision_data": data.get("vision_data"),
                "classification_date": day.isoformat(),
            }
            if final_fields["recommended_code"] == "" else None
        )
        saved_request.save(update_fields=["analysis_retry_data"])

    return (
        openai_result,
        deepseek_result,
        gigachat_result,
        yandex_result,
        final_result,
    )
