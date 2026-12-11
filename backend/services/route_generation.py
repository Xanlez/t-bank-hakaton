from ..schemas.routes import GenerationResult, Goal, Route, RoutePreferences, RouteSource, RouteStep


def generate_routes(answers: RoutePreferences) -> GenerationResult:
    """Replace this provider with a model adapter returning the same route contract."""
    limits = answers.restrictions
    formats = ["очно в своём городе"]
    formats.extend(label for allowed, label in ((limits.online, "онлайн"), (limits.relocation, "с переездом")) if allowed)
    cost = f"До {limits.budget:,} ₽/мес.".replace(",", " ") if limits.budget else "Бесплатная подготовка"
    search = f"При подборе начни с города «{answers.city}». {cost}."
    is_student = answers.education.startswith("spo_")
    early_school = answers.education in {"school_5", "school_6", "school_7", "school_8", "school_9"}
    admission_title = "Поступление после СПО" if is_student else (
        "Поступление после 9 класса" if early_school else "Поступление через ЕГЭ"
    )
    admission_url = (
        "https://siriusuniversity.ru/admission/collegesirius/" if early_school
        else "https://siriusuniversity.ru/admission/informatsiya-po-priemu/"
    )
    admission_action = (
        "Сверь правила приёма после СПО и проверь, какие испытания доступны по твоему профилю."
        if is_student else "Сравни требования к аттестату, индивидуальным достижениям и испытаниям."
        if early_school else "Сравни, какие ЕГЭ и дополнительные испытания нужны по двум направлениям."
    )
    entry_point = {
        "start": "Начни с вводной задачи.",
        "basics": "Начни с пробной задачи и отметь пробелы.",
        "experience": "Возьми одну прошлую работу или задачу и разберись, что можно улучшить.",
    }.get(answers.preparation, "Начни с одной пробной задачи.")
    deadline = answers.direction.deadline if isinstance(answers.direction, Goal) else None
    next_date = f"Распредели следующие шаги до {deadline:%d.%m.%Y}." if deadline else "Наметь следующий шаг на эту неделю."

    templates = {
        "admission": (admission_title, "Сравни требования и собери график поступления.", 3, 5,
                      "Понадобится регулярная подготовка к испытаниям.",
                      "Университет «Сириус» — поступление", admission_url,
                      ("Сравни две программы", admission_action), ("Выбери формат подготовки", search),
                      ("Проверь свой уровень", "Реши пробный вариант или посмотри образец вступительного испытания. Отметь темы, которые нужно повторить.")),
        "competition": ("Олимпиадная стратегия", "Попробуй задачи и оцени, подходит ли тебе темп подготовки.", 4, 6,
                        "Нужно проверить допуск, сроки и условия льгот.",
                        "Олимпиады Т-Образования", "https://education.tbank.ru/school/olympiads/",
                        ("Разбери задания прошлых лет", entry_point), ("Сверь условия участия", f"Проверь класс, правила отбора и дедлайны. {search}"),
                        ("Выбери две темы", "Начни с тем, на которых чаще всего теряешь баллы в разобранных заданиях."),
                        ("Подбери тренировку", "Найди подборку задач или открытое занятие по выбранным темам."),
                        ("Реши пробный тур", "Ограничь время и пройди тур в условиях, похожих на олимпиаду."),
                        ("Разбери ошибки", "Отдели ошибки в идее решения от ошибок в реализации или вычислениях."),
                        ("Проверь регистрацию", "Открой сайт организатора и уточни, какие документы и шаги нужны для участия.")),
        "portfolio": ("Проектное портфолио", "Собери небольшой проект, которым можно подтвердить навыки.", 2, 4,
                      "Нужно время на первую версию и обратную связь.",
                      "«Большие вызовы» Образовательного центра «Сириус»", "https://konkurs.sochisirius.ru/",
                      ("Выбери задачу для проекта", entry_point),
                      ("Определи результат", "Опиши, кому пригодится проект и как поймёшь, что задача решена."),
                      ("Подбери инструменты", search),
                      ("Собери первую версию", "Сделай один рабочий сценарий, который можно показать другому человеку."),
                      ("Проверь на примере", "Попроси одного человека воспользоваться результатом и запиши его замечания."),
                      ("Оформи портфолио", "Добавь описание задачи, демонстрацию результата и короткий список того, что сделал сам.")),
        "practice": ("Подготовка к стажировке", "Сравни роли и попробуй типовую задачу отбора.", 3, 5,
                     "Доступность зависит от условий набора и возраста.",
                     "Т-Старт", "https://education.tbank.ru/start/",
                     ("Разберись с требованиями стажировок", "Сравни две роли и выпиши общие навыки."),
                     ("Выбери навыки для подготовки", "Отметь два-три требования, которых пока не хватает, и расставь их по важности."),
                     ("Реши пробную задачу", f"{entry_point} {search}"),
                     ("Разбери решение", "Проверь, где возникли затруднения, и повтори нужную тему на похожем задании."),
                     ("Подготовься к отклику", "Собери короткое описание своего опыта и проверь актуальные условия набора.")),
        "job": ("Выход на первую работу", "Найди стартовые роли и подготовь примеры своих навыков.", 3, 6,
                 "Нужно сверить возрастные условия и график работы.",
                 "Вакансии Т-Банка", "https://www.tbank.ru/career/",
                 ("Сравни стартовые вакансии", "Выпиши повторяющиеся требования и проверь доступность по возрасту и графику."),
                 ("Выбери навыки для прокачки", "Сопоставь требования с тем, что уже умеешь, и выбери один пробел для начала."),
                 ("Сделай практическое задание", f"{entry_point} {search}"),
                 ("Оформи пример работы", "Опиши задачу, свой вклад и результат так, чтобы их было легко показать работодателю."),
                 ("Подготовь отклик", "Составь короткое сопроводительное сообщение и проверь требования к отклику на выбранную позицию.")),
    }
    audience = ["admission", "practice", "job", "portfolio", "competition"] if is_student else [
        "admission", "competition", "portfolio", "practice", "job"
    ]
    preferred = []
    if isinstance(answers.direction, Goal):
        preferred = answers.direction.targets
    else:
        picks = set(answers.direction.interests.values())
        if "algorithms" in picks:
            preferred.append("competition")
        if picks & {"code", "design", "team"}:
            preferred.append("portfolio")
        if "data" in picks:
            preferred.append("practice")

    routes = []
    for key in list(dict.fromkeys([*preferred, *audience]))[:4]:
        title, summary, minimum, maximum, tradeoff, source_title, source_url, *steps = templates[key]
        available = {"1-2": 2, "3-5": 5, "6+": 6}.get(limits.weekly_time)
        workload = f"Ориентир {minimum}–{maximum} ч/нед."
        if available is not None and available < minimum:
            workload += " Разбей подготовку на несколько недель."
        routes.append(Route(
            id=key, title=title, summary=summary, format=", ".join(formats).capitalize(), workload=workload,
            cost=cost, tradeoff=tradeoff, sources=[RouteSource(title=source_title, url=source_url)],
            steps=[RouteStep(title=name, description=text) for name, text in [
                *steps, ("Спланируй продолжение", next_date)
            ]],
        ))
    return GenerationResult(routes=routes)
