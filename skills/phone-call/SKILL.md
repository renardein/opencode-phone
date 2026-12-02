---
name: phone-call
description: Call the user on the phone to ask a question with answer options and get a spoken reply, or to briefly report a result. Use it when you need the user's decision and they are away from the screen, or when a long task is done. Позвонить пользователю на телефон, чтобы задать вопрос с вариантами или сообщить о результате.
---

# Calling the user / Звонок пользователю

`phone_call.py` lies next to this file. It sends a request to the voice bridge, which calls the user's phone. / Команда `phone_call.py` лежит рядом с этим файлом; она отправляет запрос в голосовой мост, тот звонит на телефон.

## Question and wait for the answer / Вопрос с ожиданием ответа

```
python phone_call.py ask "Deploy to prod?" --options "Yes" "No" --wait 300
```

- At most six options, each short. The user picks by digit or says an option, and may give their own answer. / Не больше шести коротких вариантов; пользователь выбирает цифрой или называет вариант, может сказать свой ответ.
- Without `--options` the user answers freely by voice. / Без `--options` ответ свободной речью.
- The result is printed as JSON: the answer is in `answer`, the status is `answered`. / Результат в JSON: `answer`, статус `answered`.
- If there is no answer within `--wait` seconds, the question stays in the user's voicemail (number 500). Check later with `python phone_call.py get <id>`. Silence is not consent. / Если ответа нет, вопрос остаётся в голосовой почте (500); молчание не согласие.
- Ask in the user's voice language, one short sentence, no markup or code: it is read aloud. The language is the bridge `lang` setting (Russian or English). / Спрашивай на языке голоса пользователя (настройка `lang` моста), одним коротким предложением, без разметки и кода.

## Announcement without an answer / Объявление без ответа

```
python phone_call.py notify "The build is done and the tests passed"
```

## When to call / Когда звонить

- A decision is needed that you cannot make yourself and the user explicitly allowed calls. / Нужно решение, и пользователь разрешил звонить.
- A long task is done and the user asked to be told. / Долгая задача закончена и пользователь просил сообщить.
- Do not call for trivia: items pile up in voicemail, limit 20. / Не звони по пустякам: лимит 20 в почте.

## Setup / Настройка

The panel address and password come from `PHONE_PANEL_URL` and `PHONE_PANEL_PASSWORD`, or from `~/.config/opencode-voip/phone.json`: `{"url": "http://server:8090", "password": "..."}`.
