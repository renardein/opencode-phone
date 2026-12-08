"""Тексты интерфейса, голоса и ошибок на русском и английском.

Язык голоса и телефона задаёт настройка `lang` (ru/en). Для ответов панели язык берётся из заголовка
X-UI-Lang запроса (см. webui.panel_auth), иначе из настройки `lang`.
"""
import contextvars

LANGS = ("ru", "en")
CTX = contextvars.ContextVar("ui_lang", default=None)

# ключ: (русский, английский)
M = {
    # --- короткие фразы меню (озвучиваются заранее) ---
    "st.ack": ("Принято. Позвоню, когда будет готово.", "Got it. I will call you back when it is ready."),
    "st.ack_live": ("Принято. Подождите, работаю.", "Got it. Please hold, I am working on it."),
    "st.working": ("Работаю.", "Working."),
    "st.later": ("Задача долгая. Перезвоню, когда будет готово.", "This is taking long. I will call you back when it is ready."),
    "st.empty": ("Я ничего не расслышал. Позвоните ещё раз.", "I did not hear anything. Please call again."),
    "st.failed": ("Не удалось отправить запрос агенту.", "Could not send the request to the agent."),
    "st.noproj": ("Не найдено ни одного проекта.", "No projects found."),
    "st.nocode": ("Такого кода нет.", "There is no such code."),
    "st.listen": ("Слушаю дальнейшие инструкции.", "Listening for further instructions."),
    "st.okay": ("Хорошо.", "Okay."),
    "st.nomsg": ("Ответов пока нет.", "No answers yet."),
    "st.novm": ("Сообщений от агента нет.", "No messages from the agent."),
    "st.unavail": ("Компьютер с опенкод сейчас недоступен. Пожалуйста, перезвоните позже.", "The computer running opencode is unavailable right now. Please call back later."),
    "st.retry": ("Я вас не расслышал. Повторите, пожалуйста.", "I did not catch that. Please repeat."),
    "st.giveup": ("Не удаётся вас расслышать. Пожалуйста, перезвоните позже.", "I cannot hear you. Please call back later."),
    # --- очистка текста для озвучки ---
    "speech.code": (" код опущен ", " code omitted "),
    "speech.link": ("ссылка", "link"),
    # --- меню и диктовка ---
    "pick_project": ("Выберите проект. ", "Choose a project. "),
    "pick_session": ("Выберите сессию. ", "Choose a session. "),
    "new_session_opt": ("0. Новая сессия", "0. New session"),
    "new_session": ("новая сессия", "new session"),
    "talk.intro": ("Проект {project}. {title}. Говорите после сигнала. Для длинной диктовки нажмите звёздочку.", "Project {project}. {title}. Speak after the beep. For long dictation press star."),
    "talk.confirm": ("Вы сказали: {text}. Отправить — один. Записать заново — два.", "You said: {text}. To send press one. To record again press two."),
    "ask_code": ("Код сессии? Или подождите.", "Session code? Or just wait."),
    "continue_prompt": ("Продолжить: проект {project}, сессия {title}. Нажмите один. Другой проект: два. Новая сессия в этом проекте: три.", "Continue: project {project}, session {title}. Press one. Another project: two. New session in this project: three."),
    "job.voice_title": ("Голос: {text}", "Voice: {text}"),
    "job.timeout": ("Задача выполняется слишком долго.", "The task is taking too long."),
    "job.no_text": ("Готово, но текстового ответа нет.", "Done, but there is no text answer."),
    "job.speech": ("Проект {project}. Сессия {title}. ", "Project {project}. Session {title}. "),
    "state.sending": ("отправка", "sending"),
    "state.working": ("агент работает", "agent is working"),
    "state.perm": ("ждёт вашего разрешения", "waiting for your permission"),
    "state.forms": ("ждёт ответов на вопросы", "waiting for your answers"),
    "state.speaking": ("озвучивание", "speaking"),
    "perm.text": (
        "Проект {project}, сессия {title}. Агент просит разрешение: {action}. {res}. Нажмите один, чтобы разрешить. Два, чтобы отклонить. Три, чтобы разрешать всегда.",
        "Project {project}, session {title}. The agent asks permission: {action}. {res}. Press one to allow. Two to reject. Three to always allow.",
    ),
    # --- формы ---
    "form.question": ("Вопрос", "Question"),
    "form.qn": ("Вопрос {n} из {total}. ", "Question {n} of {total}. "),
    "form.yes": ("да", "yes"),
    "form.no": ("нет", "no"),
    "form.hint_multi": (" Можно выбрать несколько: номера подряд, затем решётка, или назовите варианты.", " You can choose several: press the numbers, then pound, or say the options."),
    "form.hint_single": (" Нажмите номер варианта или назовите его.", " Press the option number or say it."),
    "form.bad_number": ("Такого номера нет. ", "There is no such number. "),
    "form.say_option": ("Говорите вариант после сигнала.", "Say the option after the beep."),
    "form.not_understood": ("Не понял вариант. ", "I did not understand the option. "),
    "form.say_number": ("{prefix}{title}. Назовите число после сигнала.", "{prefix}{title}. Say a number after the beep."),
    "form.no_number": ("Не расслышал число. Повторите.", "I did not catch the number. Please repeat."),
    "form.speak": ("{prefix}{title}. Говорите после сигнала.", "{prefix}{title}. Speak after the beep."),
    "form.intro_many": ("Агент задаёт вопросов: {n}.", "The agent asks {n} questions."),
    "form.intro_one": ("Агент задаёт вопрос.", "The agent asks a question."),
    "form.skipped": ("Вопрос пропущен, агент продолжит без вашего ответа.", "Question skipped, the agent will continue without your answer."),
    "form.fail": ("Не удалось передать ответ агенту.", "Could not pass the answer to the agent."),
    "form.sent": ("Ответы переданы агенту.", "Answers sent to the agent."),
    "form.noted": ("Записано.", "Noted."),
    # --- вопросы агента и голосовая почта ---
    "agent.label_project": ("Агент проекта {project} спрашивает. ", "The agent of project {project} asks. "),
    "agent.label": ("Агент спрашивает. ", "The agent asks. "),
    "agent.no_text": ("Без текста", "No text"),
    "agent.answer_voice": (" Ответьте голосом после сигнала.", " Answer by voice after the beep."),
    "agent.notify": ("Сообщение от агента. ", "Message from the agent. "),
    "agent.no_answer": ("Ответ не получен. Вопрос сохранён в голосовой почте, номер пятьсот.", "No answer received. The question is saved in voicemail, number five hundred."),
    "agent.answer_sent": ("Ответ передан агенту.", "Answer sent to the agent."),
    "vm.count": ("Сообщений от агента: {n}.", "Messages from the agent: {n}."),
    # --- статус, не беспокоить, оператор ---
    "status.none": ("Задач сейчас нет.", "No tasks right now."),
    "status.running": ("Выполняется {n} {word}.", "{n} {word} running."),
    "status.unheard": ("Непрослушанных ответов: {n}.", "Unheard answers: {n}."),
    "status.no_unheard": ("Непрослушанных ответов нет.", "No unheard answers."),
    "status.mail": ("Сообщений от агента: {n}.", "Messages from the agent: {n}."),
    "status.dnd": ("Режим «не беспокоить» включён.", "Do not disturb is on."),
    "dnd.on": ("Режим «не беспокоить» включён. Звонки агента сохраняются в голосовой почте.", "Do not disturb is on. Agent calls are saved to voicemail."),
    "dnd.off": ("Режим «не беспокоить» выключен.", "Do not disturb is off."),
    "op.project": ("Оператор. Назовите проект после сигнала.", "Operator. Say the project name after the beep."),
    "op.project_is": ("Проект {project}.", "Project {project}."),
    "op.session": ("Назовите сессию, или скажите «новая».", "Say the session name, or say \"new\"."),
    "op.new_re": (r"нов", r"\bnew"),
    "dismiss": (
        "отбой|всё|все|спасибо|пока|хватит|достаточно|до свидания",
        "bye|goodbye|thanks|thank you|that is all|thats all|enough|stop|done|no thanks",
    ),
    "test_call": ("Проверка связи. Панель управления работает.", "Connection test. The control panel works."),
    "hint.projects": ("Проекты: ", "Projects: "),
    "sample": (
        "Проект opencode, сессия JitBit. Исправил ошибку в pull request, тесты прошли. Что делаем дальше?",
        "Project opencode, session JitBit. I fixed the bug in the pull request and the tests pass. What do we do next?",
    ),
    "voice_hint": (
        "Это голосовой запрос с телефона, его распознали автоматически, возможны неточности. "
        "Когда закончишь, ответь по-русски очень коротко, 1-3 предложения простым текстом, "
        "без markdown, кода и списков: результат будет озвучен по телефону.\n\nЗапрос: ",
        "This is a voice request from a phone, transcribed automatically, so it may contain mistakes. "
        "When you finish, answer in English, very briefly, 1-3 sentences of plain text, "
        "without markdown, code or lists: the result will be read aloud over the phone.\n\nRequest: ",
    ),
    # --- экраны телефона (XML) ---
    "xml.exit": ("Выход", "Exit"),
    "xml.choose_item": ("Выберите пункт", "Choose an item"),
    "xml.status": ("Статус", "Status"),
    "xml.answers": ("Ответы", "Answers"),
    "xml.codes": ("Коды сессий", "Session codes"),
    "xml.agent_menu": ("Меню агента / продолжить", "Agent menu / continue"),
    "xml.last_answer": ("Последний ответ", "Last answer"),
    "xml.sessions_title": ("Сессии opencode", "opencode sessions"),
    "xml.choose_call": ("Выберите и нажмите Вызов", "Select and press Dial"),
    "xml.jobs": ("Задач в работе: {n}", "Tasks running: {n}"),
    "xml.queue": ("В очереди ответов: {n}", "Answers queued: {n}"),
    "xml.unheard": ("Непрослушанных: {n}", "Unheard: {n}"),
    "xml.bridge": ("Мост: ", "Bridge: "),
    "xml.bridge_ok": ("на связи", "online"),
    "xml.bridge_bad": ("нет связи с АТС", "no link to PBX"),
    "xml.no_answers": ("Пока нет ответов.", "No answers yet."),
    "xml.agent_answers": ("Ответы агента", "Agent answers"),
    "xml.unheard_mark": ("* — непрослушанный", "* - unheard"),
    "xml.answer": ("Ответ", "Answer"),
    "xml.not_found": ("Запись не найдена.", "Entry not found."),
    "xml.request": ("Запрос: ", "Request: "),
    "xml.no_text": ("(нет текста)", "(no text)"),
    # --- ответы панели ---
    "api.code3": ("Код должен быть трёхзначным: 300-399", "The code must be three digits: 300-399"),
    "api.choose_project": ("Выберите проект", "Choose a project"),
    "api.new_session": ("новая сессия", "new session"),
    "api.tts_down": ("Сервер озвучки недоступен: ", "The speech server is unavailable: "),
    "api.no_dir": ("Рабочая папка не существует: ", "The working folder does not exist: "),
    "api.bad_ari_auth": ("неверный логин или пароль ARI", "wrong ARI login or password"),
    "api.not_found404": ("не найдено (404)", "not found (404)"),
    "api.no_conn": ("нет соединения: ", "no connection: "),
    "api.over_net": ("по сети ", "over the network "),
    "api.local": ("локально", "locally"),
    "api.oc_info": ("opencode ({where}) версии {version} на {host}", "opencode ({where}) version {version} on {host}"),
    "api.phone_off": ("телефон {ep} не в сети (состояние: {state})", "phone {ep} is offline (state: {state})"),
    "api.phone_on": ("телефон {ep} в сети", "phone {ep} is online"),
    "api.unknown_check": ("неизвестная проверка", "unknown check"),
    "api.unavailable": ("недоступно", "unavailable"),
    "api.login_required": ("Требуется вход в панель", "Panel login required"),
    "api.bad_password": ("Неверный пароль", "Wrong password"),
    "api.bad_request": ("Неверный запрос", "Bad request"),
    "api.not_found": ("Не найдено", "Not found"),
    "login.title": ("Вход — opencode voice", "Sign in - opencode voice"),
    "login.password": ("Пароль панели", "Panel password"),
    "login.submit": ("Войти", "Sign in"),
    # --- проверка настроек ---
    "val.web_host": ("web_host: нужен IPv4-адрес (127.0.0.1 или 0.0.0.0 либо адрес сервера)", "web_host: an IPv4 address is required (127.0.0.1, 0.0.0.0 or the server address)"),
    "val.web_password": ("Пароль панели: минимум 8 символов, без пробелов", "Panel password: at least 8 characters, no spaces"),
    "val.ipv4": ("{k}: нужен IPv4-адрес", "{k}: an IPv4 address is required"),
    "val.number": ("{k}: нужно число", "{k}: a number is required"),
    "val.range": ("{k}: допустимо от {lo} до {hi}", "{k}: allowed range is {lo} to {hi}"),
    "val.provider": ("{k}: local или yandex", "{k}: local or yandex"),
    "val.chars": ("{k}: допустимы буквы, цифры, дефис", "{k}: letters, digits and hyphen only"),
    "val.folder": ("yandex_folder: некорректный идентификатор каталога", "yandex_folder: invalid folder id"),
    "val.api_key": ("API-ключ не должен содержать пробелов", "The API key must not contain spaces"),
    "val.output": ("output: phone, pc или both", "output: phone, pc or both"),
    "val.lang": ("lang: ru или en", "lang: ru or en"),
    "val.ntfy": ("ntfy_url: адрес вида https://ntfy.sh/ваша-тема", "ntfy_url: an address like https://ntfy.sh/your-topic"),
    "val.oc_url": ("Адрес opencode должен быть вида http://192.168.1.10:28894 (или пусто для локального CLI)", "The opencode address must look like http://192.168.1.10:28894 (or be empty for the local CLI)"),
    "val.ari_url": ("Адрес ARI должен быть вида http://127.0.0.1:8088", "The ARI address must look like http://127.0.0.1:8088"),
    "val.endpoint": ("Номер телефона должен быть вида PJSIP/1001", "The phone endpoint must look like PJSIP/1001"),
    "val.wsl": ("Некорректное имя дистрибутива WSL", "Invalid WSL distribution name"),
    "val.empty": ("{k}: не может быть пустым", "{k}: must not be empty"),
    # --- opencode ---
    "oc.denied": ("opencode отклонил пароль (HTTP {code})", "opencode rejected the password (HTTP {code})"),
    "oc.temp": ("opencode временно недоступен (HTTP {code})", "opencode is temporarily unavailable (HTTP {code})"),
    "oc.no_conn": ("нет соединения с opencode ({reason})", "no connection to opencode ({reason})"),
    "oc.no_cli": ("не найден opencode-cli", "opencode-cli not found"),
    "oc.timeout": ("opencode-cli не ответил вовремя", "opencode-cli did not answer in time"),
    "oc.launch": ("ошибка запуска", "launch error"),
    # --- голосовые вызовы агента ---
    "ac.kind": ("kind: ask или notify", "kind: ask or notify"),
    "ac.text": ("Текст должен быть от 1 до 800 символов", "The text must be 1 to 800 characters"),
    "ac.many": ("Слишком много неотвеченных вопросов, сначала разберите голосовую почту (номер 500)", "Too many unanswered questions, please clear voicemail first (number 500)"),
    "val.ring_template": ("ring_alert_template: до 80 символов, без переводов строки", "ring_alert_template: up to 80 characters, no line breaks"),
    "scr.inbox": ("Ждут ответа", "Needs your answer"),
    "scr.inbox_n": ("Ждут ответа: {n}", "Needs your answer: {n}"),
    "scr.nothing": ("Ничего не ждёт ответа.", "Nothing needs your answer."),
    "scr.phone_only": ("Остальное: по телефону 500", "Others: by phone 500"),
    "scr.tasks": ("Задачи", "Tasks"),
    "scr.no_tasks": ("Нет задач в работе.", "No tasks running."),
    "scr.pick_stop": ("Выберите задачу", "Choose a task"),
    "scr.pick_option": ("Выберите вариант", "Choose an option"),
    "scr.stop": ("Остановить задачу", "Stop the task"),
    "scr.keep": ("Не останавливать", "Keep running"),
    "scr.allow_once": ("Разрешить", "Allow once"),
    "scr.reject": ("Отклонить", "Reject"),
    "scr.always": ("Всегда разрешать", "Always allow"),
    "scr.skip": ("Пропустить", "Skip"),
    "scr.sent": ("Ответ отправлен.", "Answer sent."),
    "scr.gone": ("Вопрос уже закрыт.", "That question is already closed."),
    "scr.failed": ("Не удалось отправить.", "Could not send it."),
    "scr.perm_title": ("Разрешение: {text}", "Permission: {text}"),
    "scr.q_title": ("Вопрос: {text}", "Question: {text}"),
    "scr.form_title": ("Форма: {text}", "Form: {text}"),
    "scr.step": ("{n} из {total}", "{n} of {total}"),
    "scr.quick": ("Быстрый набор", "Quick dial"),
    "idle.dnd": ("Не беспокоить: включено", "Do not disturb: on"),
    "idle.mail": ("Сообщений агента: {n}", "Agent messages: {n}"),
    "api.stats_off": ("Телефон не отвечает по HTTP: {err}", "The phone does not answer over HTTP: {err}"),
    "sub.label": ("сабагент «{name}»", "subagent \"{name}\""),
    "val.aliases": ("Псевдонимы: строки вида «папка = как произносить», до 80 символов с каждой стороны", "Aliases: lines like \"folder = how to say it\", up to 80 characters each side"),
    "val.cell_allowed": ("Разрешённые номера: до 20 номеров из цифр (можно с плюсом), через запятую или по строке", "Allowed numbers: up to 20 numbers made of digits (a leading plus is fine), separated by commas or one per line"),
    "val.call_via": ("Куда звонить: phone или cell", "Where to call: phone or cell"),
    "val.cell_number": ("Сотовый номер: от 3 до 20 цифр, можно с плюсом", "Cell number: 3 to 20 digits, a leading plus is fine"),
    "val.cell_trunk": ("Имя транка: буквы, цифры, точка, дефис, подчёркивание", "Trunk name: letters, digits, dot, dash, underscore"),
    "val.cell_pin": ("PIN: от 4 до 8 цифр", "PIN: 4 to 8 digits"),
    "val.cell_need_number": ("Чтобы звонить на сотовый, укажите сотовый номер", "To call the cell phone, enter the cell number"),
    "dial.off": ("Исходящие звонки выключены в панели управления.", "Outgoing calls are switched off in the control panel."),
    "dial.bad": ("Неверный номер.", "That number is not valid."),
    "gw.pin_prompt": ("Введите PIN-код и нажмите решётку.", "Enter your PIN and press pound."),
    "gw.pin_bad": ("Неверный PIN-код. До свидания.", "Wrong PIN. Goodbye."),
    "val.quick": ("Быстрый набор: от 1 до 10 номеров из цифр, через запятую", "Quick dial: 1 to 10 numbers made of digits, separated by commas"),
    "val.whisper": ("Модель Whisper: tiny, base, small или medium", "Whisper model: tiny, base, small or medium"),
    "val.gateway": ("phone_gateway: нужен IPv4-адрес шлюза или пусто", "phone_gateway: an IPv4 gateway address or empty"),
    "api.restart_busy": ("Идёт звонок, перезапуск отменён. Повторите после звонка.", "A call is in progress, restart cancelled. Try again after the call."),
    "unk.number": ("Номера {n} нет. Наберите 200 для вызова агента или 0 для оператора.", "There is no number {n}. Dial 200 to call the agent or 0 for the operator."),
    "pb.title": ("Телефонная книга", "Phone book"),
    "pb.240.name": ("Отмена задачи", "Stop a task"),
    "pb.240.detail": ("Остановить текущую задачу агента, с подтверждением", "Stop the agent's current task, with confirmation"),
    "cancel.none": ("Сейчас нет задач, которые можно остановить.", "No running tasks to stop."),
    "cancel.pick": ("Выберите задачу. ", "Choose a task. "),
    "cancel.confirm": ("Остановить задачу: {project}, сессия {session}? Нажмите один, чтобы остановить. Два, чтобы продолжить.", "Stop the task: {project}, session {session}? Press one to stop. Press two to keep it running."),
    "cancel.done": ("Задача остановлена.", "Task stopped."),
    "cancel.kept": ("Хорошо, задача продолжается.", "Okay, the task keeps running."),
    "cancel.fail": ("Не удалось остановить задачу.", "Could not stop the task."),
    "pb.200.name": ("Вызов агента", "Call the agent"),
    "pb.200.detail": ("Меню: проект, сессия, диктовка запроса", "Menu: project, session, dictated request"),
    "pb.210.name": ("Последние ответы", "Latest answers"),
    "pb.210.detail": ("Непрослушанные ответы и голосовая почта агента", "Unheard answers and agent voicemail"),
    "pb.220.name": ("Голосовой статус", "Spoken status"),
    "pb.220.detail": ("Задачи, непрослушанные ответы, сообщения агента", "Tasks, unheard answers, agent messages"),
    "pb.230.name": ("Не беспокоить", "Do not disturb"),
    "pb.230.detail": ("Переключатель: звонки агента уходят в голосовую почту", "Toggle: agent calls go to voicemail"),
    "pb.0.name": ("Оператор", "Operator"),
    "pb.0.detail": ("Назвать проект и сессию голосом", "Name the project and session by voice"),
    "pb.500.name": ("Голосовая почта агента", "Agent voicemail"),
    "pb.500.detail": ("Неотвеченные вопросы и сообщения агента", "Unanswered agent questions and messages"),
    "pb.line.name": ("Линия телефона", "Phone line"),
}


def lang():
    v = CTX.get()
    if v in LANGS:
        return v
    import settings

    v = settings.get("lang")
    return v if v in LANGS else "en"


def voice_lang():
    import settings

    v = settings.get("lang")
    return v if v in LANGS else "en"


def t(key, _lang=None, **kw):
    pair = M[key]
    text = pair[0 if (_lang or lang()) == "ru" else 1]
    return text.format(**kw) if kw else text


def tv(key, **kw):
    """Фраза на языке голоса (а не языка панели)."""
    return t(key, _lang=voice_lang(), **kw)


def agent_hint():
    """Подсказка, добавляемая к голосовому запросу: своя из настроек либо стандартная на языке голоса."""
    import settings

    h = settings.get("voice_hint")
    if not h.strip() or h in M["voice_hint"]:
        return tv("voice_hint")
    return h


def plural(n, ru_forms, en_forms):
    if voice_lang() == "en":
        return en_forms[0] if n == 1 else en_forms[1]
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return ru_forms[0]
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return ru_forms[1]
    return ru_forms[2]
