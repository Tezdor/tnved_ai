"""Section XVI notes 3, 4 and OPI 2(a). Scope a machine before applying its tariff branch."""
import re
from decimal import Decimal

from .compound_rules import YES, NO, ask, notice, response
from .quantitative_rules import normalize
from .categorical_rules import FEATURES

UNIT = "Все заявленные узлы предназначены для совместного выполнения одной конкретной функции, без самостоятельных вспомогательных машин?"
MAIN = "Основная функция совмещённой машины подтверждена технической документацией и соответствует указанной операции?"
ASSEMBLED = "По комплектовочной ведомости все необходимые узлы представлены вместе и требуют только сборки без дополнительной обработки?"
SPLIT = "Уточните состав партий и документы о применении ОПИ 2(а) к поставке отдельными партиями."
SEPARATE = "Разделите оборудование по функциям. Укажите основной процесс, состав узлов и отдельно поставляемые вспомогательные машины."
CUT = "Как станок удаляет материал при резке?"
CUTS = ("Лазерным излучением", "Плазменной дугой", "Струёй воды, в том числе с абразивом")
LOAD = "Что перемещает груз в конвейере непрерывного действия?"
LOADS = ("Лента", "Ролики", "Ковши", "Иной механизм")
MINE = "Конвейер специально предназначен для подземных работ?"
MILK = "Это комплектная доильная установка для получения молока, включая доильные стаканы и управление доением?"
PASTA = "Оборудование формует макаронные изделия из теста, а не только сушит или упаковывает готовый продукт?"
BREW = "Это оборудование для приготовления пивного сусла, без самостоятельных машин розлива, этикетирования и упаковки?"
FILL = "Это оборудование для наполнения бутылок или банок напитками пищевого назначения?"
PRESSURE = "Выполняются все три операции — розлив под избыточным давлением, закупорка и этикетирование бутылок или банок?"
RATE = "Какова производительность по паспорту в бутылках или банках в час?"
RATES = ("Менее 30 000", "30 000 или более")
PLASTIC = "Это промышленное оборудование для обработки пластмасс или резины, не для обработки металла или пищевых продуктов?"
PROCESS = "Какой процесс выполняет машина для пластмасс или резины?"
PROCESSES = ("Литьё под давлением", "Экструзия", "Выдувное литьё", "Термоформование")
FORCE = "Усилие смыкания не превышает 22 000 кН?"
VOLUME = "Объём впрыска не превышает 28 200 см³?"
WELD = "Каким способом выполняется автоматическая или полуавтоматическая сварка металлов?"
WELDS = ("Сопротивлением", "Дуговая, включая плазменно-дуговую")
AUTO = "Сварка металлов автоматическая или полуавтоматическая?"
WRAP = "Машина оборачивает товары на поддонах полимерной плёнкой без термоусадки, не предназначена для упаковки рулонов и медицинской промышленности?"
PALLETS = "Какова производительность обмотки поддонов за час?"
PALLET_RATES = ("Менее 70", "70 и более")
WOOD = "Станок механически обрабатывает древесину и выполняет разные операции без смены инструмента между ними?"
TRANSFER = "Как заготовка перемещается между операциями?"
MOVES = ("Вручную", "Автоматически")
METAL = "Станок обрабатывает металл разными инструментами и автоматически переносит заготовку между обрабатывающими головками?"
CNC = FEATURES["cnc"].question
FILTER = "Какую жидкость фильтрует установка?"
LIQUIDS = ("Воду вне медицинской промышленности", "Напитки, кроме воды", "Другое назначение")
MINERAL = "Установка сортирует, промывает или просеивает твёрдые минеральные материалы без дробления?"
TRACK = "Установка самоходная на гусеничном ходу?"
LINE = r"\b(?:лини[яи]|комплекс|производственный участок|система доения|доильная установка|доильная система)\b"
MULTI = r"\b(?:комбинированн\w*|многофункциональн\w*|совмещенн\w*)\b"
DISASSEMBLED = r"\b(?:разобран\w*|несобран\w*|для сборки|по частям)\b"
PARTS = r"^(?:запчасть|комплектующ\w*|часть|деталь|двигатель|ролик|насос|ремень|лента|модуль управления|датчик|узел|нож|головка|привод|подшипник|болт|кронштейн|шайба|запасн\w*)\b"


def matched(text, patterns):
    return [idx for idx, pattern in enumerate(patterns) if re.search(pattern, text)]


def production_decision(description, answers):
    text = re.sub(r"^название\s*:\s*", "", normalize(description))
    title = re.split(r"\b(?:характеристики|категория|комплектация):", text)[0][:155]
    if re.match(PARTS, title) or re.search(r"\b(?:игрушечн\w*|муляж\w*|макет\w*)\b", title):
        return None
    line = bool(re.search(LINE, title)) and not re.search(r"\bдля (?:производственной )?линии\b", title)
    from .line_units import detect, questions
    units = detect(description)
    if units:
        return set(), questions(units)
    multi = bool(re.search(MULTI, title))
    machine = machine_title(title)
    if not machine and not re.search(r"\b(?:производственн\w*|промышленн\w*|производств\w*|оборудовани\w*|технологическ\w*|розлив\w*|варки|сборк\w*|макарон\w*|пивовар\w*|доения|доильн\w*|упаковк\w*|фасовк\w*)\b", title):
        return None
    if not machine and not line:
        return None
    if line and not machine and not re.search(r"^.{0,45}\b(?:линия|комплекс|участок)\b", title):
        return None
    if re.search(r"\b(?:линия одежды|кредитная линия|жилой комплекс|комплекс витамин\w*|линия косметики|телефонная линия|комплекс упражнений)\b", title):
        return None
    missing = []

    def choose(prompt, options, evidence=()):
        answer = response(answers, prompt, options)
        if len(evidence) > 1 or (evidence and answer and options[evidence[0]] != answer):
            missing.append(notice("Сведения противоречат друг другу. " + prompt))
            return None
        if evidence:
            return evidence[0]
        if answer is None:
            missing.append(ask(prompt, options))
            return None
        return options.index(answer)

    def confirm(prompt):
        if response(answers, prompt) == NO:
            missing.append(notice(SEPARATE if prompt == UNIT else "Условия не подтверждены. " + prompt))
        elif response(answers, prompt) != YES:
            missing.append(ask(prompt))

    def limit(prompt, pattern, threshold, options=(YES, NO), lower=False):
        values = re.findall(pattern, text)
        indices = set()
        for value in values:
            number = Decimal(value.replace(" ", "").replace(",", "."))
            if number <= 0:
                missing.append(notice("Проверьте значение. " + prompt))
                return None
            indices.add(int(number >= threshold if lower else number > threshold))
        return choose(prompt, options, sorted(indices))

    if line:
        confirm(UNIT)
    if multi:
        confirm(MAIN)
    if re.search(DISASSEMBLED, text):
        confirm(ASSEMBLED)
    if line and re.search(r"\b(?:депаллетизатор\w*|этикетировщик\w*|упаковщик\w*|рентгеновск\w* инспектор\w*|самостоятельн\w* машин\w*)\b", text):
        return set(), [notice(SEPARATE)]
    if line and re.search(r"\b(?:пивовар\w*|варки пива|варки сусла|производства пива|производства напитков)\b",text) and re.search(r"\b(?:розлив\w*|разлив\w*|этикетировани\w*|упаковк\w*)\b",text):
        return set(), [notice(SEPARATE)]
    if line and re.search(r"\b(?:макарон\w*|спагетти)\b",title) and re.search(r"\b(?:упаковк\w*|фасовк\w*)",text):
        return set(), [notice(SEPARATE)]
    code = None
    if re.search(r"\b(?:доильн\w*|доения)\b", title):
        confirm(MILK)
        code = "8434100000"
    elif line and re.search(r"\b(?:макарон\w*|спагетти)\b", title) and not re.search(r"\b(?:фасовк\w*|упаковк\w*)\b",title):
        confirm(PASTA)
        code = "8438109000"
    elif line and re.search(r"\b(?:пивовар\w*|варки пива|пивного сусла)\b", title) and not re.search(r"\b(?:розлив\w*|разлив\w*)",text):
        confirm(BREW)
        code = "8438400000"
    elif re.search(r"\b(?:паллетообмотчик|паллетоупаковщик|обмотки поддонов|обмотки паллет)\b",title):
        confirm(WRAP)
        speed = limit(PALLETS, r"(\d+(?:[.,]\d+)?)\s*(?:паллет|поддонов)\s*(?:в час|/ч)\b",70,PALLET_RATES,True)
        code = "8422400003" if speed == 1 else "8422400008"
    elif re.search(r"\b(?:розлив\w*|разливочн\w*|розливочн\w*|фасования напитков|наполнения бутылок)\b", title):
        if re.search(r"\b(?:медицинск\w*|фармацевтическ\w*)\b", text):
            return set(), [notice("Уточните назначение оборудования и подтверждение для медицинской промышленности.")]
        confirm(FILL)
        speed = limit(RATE, r"(?:производительност[ьи]|скорост[ьи]|до)\s*[:=]?\s*(\d[\d ]*(?:[.,]\d+)?)\s*(?:бутыл\w*|банок|емкост\w*|единиц|шт\.?)\s*(?:в час|/ч)\b", 30000, RATES, True)
        high = choose(PRESSURE, (YES, NO)) if speed != 0 else None
        code = "8422300003" if speed == 1 and high == 0 else "8422300008"
    elif re.search(r"\b(?:термопластавтомат|экструдер|инжекционно-литьев\w*|выдувн\w* машин\w*|термоформовочн\w*|переработки пластмасс)\b",title):
        confirm(PLASTIC)
        process = choose(PROCESS, PROCESSES, matched(text, (r"\b(?:термопластавтомат|инжекционно-литьев\w*)\b",r"\bэкструдер\b",r"\bвыдувн\w*",r"\bтермоформовочн\w*")))
        if process in (0, None):
            force = limit(FORCE, r"усили(?:е|я|ем) смыкания\s*[:=]?\s*(\d[\d ]*(?:[.,]\d+)?)\s*кн\b", 22000)
            volume = limit(VOLUME, r"объем(?:ом)? впрыска\s*[:=]?\s*(\d[\d ]*(?:[.,]\d+)?)\s*см(?:³|3|\^3)", 28200)
            code = "8477100009" if 1 in (force, volume) else "8477100001"
        elif process is not None:
            code = ("", "8477200000","8477300000","8477400000")[process]
    elif re.search(r"\b(?:фильтрации|фильтрования|фильтровальная|водоочистки)\b",title):
        liquid = choose(FILTER,LIQUIDS)
        if liquid == 2 or re.search(r"\b(?:медицинск\w*|газов|воздуха|масла|топлива)\b",text):
            return set(), [notice("Уточните среду, назначение и устройство фильтра.")]
        code = "8421210009" if liquid == 0 else "8421220000"
    elif re.search(r"\b(?:грохот|грохочения|сортировки щебня|промывки песка)\b",title):
        confirm(MINERAL)
        track = choose(TRACK,(YES,NO))
        code = "8474100001" if track == 0 else "8474100009"
    elif re.search(r"\bконвейер\b", title) and not line:
        if re.search(r"\b(?:для людей|пассажир\w*|багажн\w* лент\w*|подвесн\w*)",text):
            return set(), [notice("Уточните назначение и устройство транспортной системы.")]
        mine = choose(MINE, (YES, NO))
        if mine == 0:
            code = "8428310000"
        else:
            load = choose(LOAD, LOADS, matched(title, (r"\bленточный конвейер\b", r"\bроликовый конвейер\b",r"\bковшовый конвейер\b")))
            if load == 3:
                return set(), [notice("Уточните устройство, назначение и отрасль применения конвейера.")]
            if load is not None:
                code = ("8428330000","8428392000","8428320000")[load]
    elif re.search(r"\b(?:резк[аи]|раскроя)\b",title) and re.search(r"\b(?:лазерн\w*|гидроабразивн\w*|водоструйн\w*|плазменн\w*|резки металла)\b",title):
        method = choose(CUT, CUTS)
        if method is not None:
            if re.search(r"\b(?:лазерн\w*|плазменн\w*|гидроабразивн\w*|водоструйн\w*)", title) and not re.search(
                (r"\bлазерн",r"\bплазменн",r"\b(?:гидроабразивн|водоструйн)")[method], title):
                return set(), [notice("Проверьте способ резки — описание расходится с ответом.")]
            code = ("8456110000","8456400000","8456500000")[method]
    elif "станок" in title and "агрегатн" in title and "многопозицион" in title:
        confirm(METAL)
        cnc = choose(CNC,("С ЧПУ","Без ЧПУ"),matched(text,(r"\bс чпу\b",r"\bбез чпу\b")))
        code = "8457301000" if cnc == 0 else "8457309000"
    elif "станок" in title and multi and re.search(r"\b(?:деревообрабатывающ\w*|по дереву|обработки древесины)",title):
        # A specific combined-machine heading takes precedence over note 3.
        missing = [q for q in missing if MAIN not in q["question"]]
        confirm(WOOD)
        move = choose(TRANSFER,MOVES)
        code = "8465101000" if move == 0 else "8465109000"
    elif re.search(r"\b(?:сварочн\w*|сварки металлов)\b",title):
        confirm(AUTO)
        method = choose(WELD,WELDS)
        if method is not None:
            code = ("8515210000","8515310000")[method]
    elif line or (multi and re.search(r"\b(?:станок|промышленн\w*)",title)):
        return set(), [notice(SEPARATE)]
    else:
        return None
    if re.search(r"\b(?:отдельными партиями|разными партиями|несколькими партиями)\b",text):
        return set(), [notice(SPLIT)]
    if re.search(r"\b(?:некомплектн\w*|требуется доработка|отсутствует основной узел)\b",text):
        return set(), [notice("Проверьте комплектность и наличие основных свойств готовой машины по ОПИ 2(а).")]
    return (set(), missing) if missing or not code else ({code}, [])


def machine_title(title):
    return re.search(r"\b(?:станок|машина|автомат|оборудование|установка|робот|аппарат|термопластавтомат|экструдер|конвейер|моноблок|система|центр|паллетообмотчик|паллетоупаковщик|грохот)\b", title)
