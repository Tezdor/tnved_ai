from concurrent.futures import ThreadPoolExecutor

from datetime import timedelta

from ...models import FinalResult, ModelResult, ProductRequest
from ..final_decision_service import make_final_decision, make_uncertain_result
from ..catalog_search import catalog_candidates
from ..bearing_details import TYPE_OPTIONS, bearing_details
from ..garment_details import sweater_is_heavy, sweater_weight_relevant
from .catalog import check_proposed_code, classification_date, normalize_proposed_code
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



def validate_model_result(result, day, allowed_codes):
    proposed = result.get("tnved_code")
    if proposed in ("", "-", None) and result.get("reasoning"):
        return {
            "tnved_code": "-",
            "title": "Код не подтверждён",
            "confidence": 0,
            "reasoning": result["reasoning"],
        }

    code, error = check_proposed_code(proposed, day)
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


def run_and_save_analysis(data, claimed_request_id, run_id, day):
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
        if kind == TYPE_OPTIONS[1] and subtype is None:
            fields.append("какого подтипа роликовый подшипник")
        if fields:
            clarification = f"Уточните, {' и '.join(fields)}."
    elif missing_weight:
        clarification = "Уточните массу одного свитера: меньше 600 г или 600 г и больше."

    choices = [] if clarification else catalog_candidates(data, day)
    allowed_codes = {candidate["code"] for candidate in choices}
    model_data = {**data, "catalog_candidates": choices}
    if choices:
        responses = run_models(model_data)
    else:
        responses = tuple({"reasoning": clarification or "В справочнике не найдено подходящих кандидатов."}
                          for _ in range(4))
    model_results = tuple(
        validate_model_result(result, day, allowed_codes) for result in responses
    )
    openai_result, deepseek_result, gigachat_result, yandex_result = model_results

    active_candidates = {r["tnved_code"] for r in model_results} - {"-"}
    if active_candidates:
        final_result = make_final_decision(
            *model_results,
            description=data.get("description", ""),
            answers=data.get("answers", []),
            vision_data=data.get("vision_data") or {},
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
        final_result = make_uncertain_result(
            f"Ни один предложенный моделью код не подтверждён на {day:%d.%m.%Y}."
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
