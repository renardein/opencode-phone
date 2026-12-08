# opencode voice

**English** | [Русский](README.ru.md)

Control [opencode](https://opencode.ai) sessions by phone. You call from a Cisco 7911 IP phone (SIP), dictate a request, the agent runs it in the chosen project and session, and the result is read back to you with a callback.

```mermaid
flowchart LR
  phone["SIP phone<br/>(Cisco 7911 or other)"] -- "SIP / RTP" --> ast["Asterisk<br/>PBX + ARI"]
  ast -- "ARI events and audio" --> bridge["Bridge (Python)<br/>menu, dictation, voicemail, panel"]
  bridge -- "opencode HTTP API" --> oc["opencode<br/>on your PC or server"]
  bridge -- "speech recognition" --> stt["Whisper (CPU)"]
  bridge -- "speech synthesis" --> tts["Silero TTS server<br/>(optional RVC)"]
  bridge -- "push (optional)" --> ntfy["ntfy"]
  bridge -- "XML pages (Cisco)" --> phone
  tftp["TFTP<br/>phone config"] -. "config (Cisco)" .-> phone
```

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Requirements](#requirements)
- [Installation](#installation)
- [Running](#running)
- [Separate server (opencode on another PC)](#separate-server-opencode-on-another-pc)
- [Running in Docker](#running-in-docker)
- [Session numbers and the phone book](#session-numbers-and-the-phone-book)
- [Phone features (Cisco 7911)](#phone-features-cisco-7911)
- [Subagents](#subagents)
- [Usage and cost](#usage-and-cost)
- [Phone screens](#phone-screens)
- [Languages](#languages)
- [Agent calls](#agent-calls)
- [Cell phone gateway](#cell-phone-gateway)
- [Security](#security)
- [Limitations](#limitations)
- [Acknowledgments](#acknowledgments)

## Features

- Voice menu: choose a project and session with digits, dictate a request, long dictation with confirmation (`*`).
- Agent answers by a call to the phone (auto-answer), to the PC speakers, or both. After an answer you can dictate a follow-up.
- Voice confirmation of agent permissions (allow / reject / always).
- Short numbers: **200** call the agent, **210** latest answers (the "Messages" button) and agent voicemail, **220** spoken status (tasks, unheard answers, voicemail), **230** do-not-disturb toggle, **240** stop a running task (asks to confirm), **0** operator (name the project and session by voice), **300-399** bound sessions, **500** agent voicemail.
- A number that does not exist is announced ("There is no number 7...") with the numbers to dial instead, and the call ends. Dialing on the phone is described under "Limitations".
- On the phone screen: answer permissions, agent questions and simple forms, stop a task, an idle summary, quick dial (see "Phone features").
- Token usage and cost of voice requests, per period and per project, in the panel.
- Almost every setting is in the panel: phone network and gateway, auto-answer, message lamp, screen push, ring template, quick dial numbers, agent question limits, the "working" interval, the Whisper model, how project names are spoken, and the cell gateway (default channel, allowed numbers, PIN, outgoing calls); a restart button applies the settings that need it.
- Session numbers: give any session its own number 300–399 from the **Session codes** tab (one click, the number is assigned automatically), with its own mode, model and effort. The **Phone book** tab lists every number you can dial.
- Agent questions by phone: opencode forms (several questions with options, multi-select, custom option, yes/no) and questions sent with `phone_call.py`. Options are chosen by digit or by voice, and any digit interrupts playback.
- Staying on the line: after dictation the bridge stays on the line and reads the answer in the same call (it says "working" every 10 seconds); permissions and agent questions are asked there too. If the task takes longer than `stay_on_line_sec` (default 30, panel tab "Agent calls"; 0 means always call back) or you press `#`, the bridge says it will call back and calls later. If you hang up yourself, the answer also arrives as a call.
- The agent can call you by itself (the `phone-call` skill); unanswered items go to voicemail and the phone message lamp lights.
- Do not disturb and push notifications through [ntfy](https://ntfy.sh) for missed answers and questions.
- Recognition hint: Whisper receives the project names, so it makes fewer mistakes with names.
- Message lamp on the phone, answer text and status on the phone screen (Cisco XML services).
- Choice of mode (Plan/Build), model and effort; voice choice, pronunciation dictionary, answer history, speech cache.
- Web control panel: `http://127.0.0.1:8090` (tabs: overview, phone book, session codes, phone, agent and model, agent calls, voice, pronunciation, integrations, history, log).
- Two languages: Russian and English. The voice/phone language (menu, phrases, recognition, synthesis) and the panel language are chosen independently (see "Languages").
- Optional cell phone gateway: an Android phone with android-voice-sip-agent lets you call the agent from your cell phone (the bridge calls back the same number), protected by an allowed-numbers list and a PIN, and lets the SIP phone dial any number by `9` + number (see "Cell phone gateway").
- Works without a GPU (Silero on CPU, RVC switches off automatically).

## Screenshots

<table>
<tr>
<td align="center"><img src="docs/screenshots/overview.png" width="480" alt="Overview"><br><sub>Overview</sub></td>
<td align="center"><img src="docs/screenshots/session-codes.png" width="480" alt="Session codes"><br><sub>Session codes</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone-book.png" width="480" alt="Phone book"><br><sub>Phone book</sub></td>
<td align="center"><img src="docs/screenshots/agent-calls.png" width="480" alt="Agent calls"><br><sub>Agent calls</sub></td>
</tr>
</table>

## Requirements

- Windows 10/11 with WSL1 (WSL2 with NAT does not work: the phone cannot reach UDP SIP/RTP).
- Ubuntu in WSL with Asterisk 18+ and ffmpeg (`scripts/install-asterisk.sh`).
- Python 3.12, opencode (desktop or CLI).
- Cisco 7911G with SIP firmware on the same network, or any SIP phone with G.711 and RFC 4733 DTMF (see [docs/sip-phones.md](docs/sip-phones.md)).
- An NVIDIA GPU is optional and only needed for RVC.

## Installation

1. Create the environments and install dependencies:
   ```powershell
   py -3.12 -m venv bridge\.venv
   bridge\.venv\Scripts\pip install -r requirements-bridge.txt
   py -3.12 -m venv bridge\.tts-venv
   bridge\.tts-venv\Scripts\pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
   bridge\.tts-venv\Scripts\pip install -r requirements-tts.txt
   ```
2. Download the models (RVC is optional; the English Silero voice is downloaded too):
   ```powershell
   bridge\.venv\Scripts\python scripts\download_models.py --rvc
   ```
3. Create configs with random passwords (phone MAC without separators):
   ```powershell
   python scripts\init_config.py --mac AABBCCDDEEFF --pc-ip 192.168.1.10 --phone-ip 192.168.1.50
   ```
   The script also generates a random **panel password** (14 characters), prints it once and stores it in `settings.json` (`web_password`). Log in with any username; change it on the "Integrations" tab. Add `--panel-lan` to let the panel listen on the whole network (`web_host` 0.0.0.0); without it the panel stays on `127.0.0.1`. An existing password is never overwritten.
4. Install Asterisk in WSL: `wsl -d Ubuntu -u root bash scripts/install-asterisk.sh`.
5. Optionally put your logo into `config/Desktops/95x34x1/` (monochrome PNG, 95x34).

## Running

Four processes (each separately, for example in their own windows):

```powershell
wsl -d Ubuntu -u root bash scripts/start-asterisk.sh        # PBX
python scripts\tftp_server.py config 0.0.0.0                # serves the phone config (port 69)
cd bridge; .\.tts-venv\Scripts\python silero_server.py      # speech synthesis (port 8091)
cd bridge; .\.venv\Scripts\python bridge.py                 # bridge + web panel
```

On the phone: Settings -> Network Configuration -> TFTP Server 1 = your PC IP, then power-cycle. The number to call the agent is **200**, bound sessions are **300-399**, latest answers are **210**.

## Separate server (opencode on another PC)

The bridge, Asterisk, speech synthesis and the panel can run on a Linux server on the same network as the phone and control opencode on your PC over the network. If the PC is off, the caller hears "the computer is unavailable, please call back later".

> **Debian 12/13:** there is no `asterisk` package in the repository, so use the "Running in Docker" section below (images based on Ubuntu 22.04). The script `scripts/debian/install.sh` targets Ubuntu 22.04 and installs everything without Docker.

1. **On the PC with opencode** (this stops the service and interrupts running sessions, do it when nothing is running):
   ```powershell
   opencode service set hostname 0.0.0.0
   opencode service set password "a-long-secret-password"
   opencode service start
   ```
   Open TCP port 28894 in the Windows firewall **for the server IP only**. Do not expose it to the internet: API access means the ability to run the agent on your PC.
2. **Copy the project to the server** into `/opt/opencode-voip` and run as root (you need the phone MAC, the server IP and the phone IP):
   ```bash
   sudo MAC=AABBCCDDEEFF SERVER_IP=192.168.1.20 PHONE_IP=192.168.1.50 OPENCODE_URL=http://192.168.1.10:28894 \
        bash /opt/opencode-voip/scripts/debian/install.sh
   ```
   The script (Ubuntu 22.04) installs Asterisk and ffmpeg, Python 3.12 (through uv), the environments, models, configs with random passwords and systemd services (`opencode-voice-bridge`, `-tts`, `-tftp`). Without a GPU, RVC is off and speech uses the Silero voice on the CPU; `WITH_RVC=1` enables RVC when a GPU is present.
3. **Panel:** without a password it listens on `127.0.0.1:8090` of the server only (use an SSH tunnel: `ssh -L 8090:127.0.0.1:8090 user@server`). If a panel password is set (`web_password` in `data/settings.json` or the "Integrations" tab) it listens on the whole network: sign in through the form at `http://server:8090/login`, a cookie lasts 12 hours, and Basic authentication works for scripts. On the "Integrations" tab enter the opencode password and press "Test opencode".
4. **Phone:** TFTP Server 1 = server IP, power-cycle. Stop Asterisk on the PC.

Sound "to PC speakers" is not available on a server; the result arrives as a call to the phone. Project working folders remain paths on the PC with opencode.

## Running in Docker

The whole project (Asterisk, bridge with panel, speech synthesis, TFTP) starts with one command. It is meant for a Linux server: all containers use the `host` network mode because SIP/RTP behind Docker NAT works badly. This mode does not work on Docker Desktop (Windows/macOS).

Step-by-step guide with ports, updates, backups and troubleshooting: [docs/docker.md](docs/docker.md).

```bash
# 1. Once: configs and passwords from templates (phone MAC without separators)
docker compose run --rm init --mac AABBCCDDEEFF --pc-ip 192.168.1.20 --phone-ip 192.168.1.50 \
    --opencode-url http://192.168.1.10:28894
# 2. Build and start
docker compose up -d --build
docker compose ps          # every service must become healthy (the first start is long: models download themselves)
docker compose logs -f bridge
```

- The init step prints a random panel password once (it is also in `./data/settings.json`); add `--panel-lan` to the init command to open the panel to the local network. `scripts/debian/install.sh` does this automatically.
- `--pc-ip` here is the IP of the **Docker server** (the phone connects to it); `--opencode-url` is needed if opencode runs on another machine (see the section above for the password and firewall).
- Settings, bindings, history and the opencode password live in `./data`, models and speech in Docker volumes. PBX configs come from `./config`.
- Without a password the panel listens on `127.0.0.1:8090` only. With a password (`web_password`) it is reachable from the local network: `http://server:8090/login`.
- If the phone and the server are on different subnets (traffic goes through the gateway NAT), the phone line in `config/pjsip.conf` needs `force_rport=yes` and `rewrite_contact=yes`; the TFTP server answers from port 69, so it passes through NAT.
- If the phone is on another subnet, its requests reach the server from the gateway address (NAT). Set `phone_gateway` to that address (panel settings or `data/settings.json`) so the phone can read the phone book (`/xml/*` on port 8092); other hosts stay blocked.
- Asterisk copies the configs from `./config` when the container starts: after editing `extensions.conf` or `pjsip.conf` run `docker compose restart asterisk` (when there are no calls).
- The speech image is built for the CPU: Silero voice, RVC is not supported in the container. Speech recognition (Whisper `small`) also runs on the CPU.
- Containers run as root; Asterisk and the bridge share the speech directory and the control socket through volumes.
- Phone: TFTP Server 1 = server IP, power-cycle.
- Stop: `docker compose down` (data and models are kept, `docker compose down -v` deletes the volumes).

## Session numbers and the phone book

- **Session codes** tab: in "Add a number", pick a project and press **Get a number** next to a session (or next to "New session on every call"). The number (300–399) is assigned automatically; you do not type a code. **Remove number** frees it.
- **My numbers** lists every assigned number with its session, project and settings. **Edit** sets the mode, model and effort for calls to that number; an empty value means default.
- **Phone book** tab lists every number you can dial from phone 1001: the service numbers (200, 210, 220, 230, 240, 0, 500), the session numbers and the phone line. Search works by number and name. The same list is available at `GET /api/phonebook` (requires the panel password).
- **On the phone:** press **Contacts** (Directories) on the Cisco 7911 to see the same list: service numbers and session numbers, without the phone line 1001. The phone fetches it on each press, so no reboot is needed. The list is also in the phone's Services menu as "Phone book"; it is not pushed to the screen.

## Phone features (Cisco 7911)

These use the phone's own screen and call signalling. They are tested with stubs; on a real phone, the **answer-from-the-screen flow, the idle screen, quick dial and distinct rings are experimental** and may behave differently on your firmware.

- **Answer from the screen.** Services → **Needs your answer** lists permission requests, agent questions with options and simple forms (every field a single choice or yes/no). Pick an item, then an option. Forms with typed text, numbers or multi-select, and agent questions without options, stay voice-only (number 500). When the bridge cannot reach you (no answer, do not disturb) it pushes this menu to the screen (`screen_push`, on by default). Every entry carries a random one-time token, but the XML port still trusts the phone and gateway addresses, so keep it on a trusted network.
- **Stop a task from the screen.** Services → **Tasks** → pick a task → **Stop the task** (the same as number 240).
- **Idle screen.** The phone configuration points `idleURL` at `/xml/idle`, a short summary: tasks, unheard answers, agent messages, items waiting for you, do-not-disturb. Reboot the phone after the first install or update (`idleTimeout` is 60 seconds; whether your firmware refreshes the idle page is not verified).
- **Quick dial.** Services → **Quick dial** dials 200, 220, 230, 240 or 500 with a `Dial:` link (experimental). Speed dials from the configuration file are not supported here: that feature belongs to Cisco Call Manager. The **Contacts** button already gives you the full phone book.
- **Caller ID by call type.** Answers call as number 210, agent questions as 500, everything else as 200. From the phone's missed-calls list, **Dial** takes you straight to the matching menu.
- **Different rings (experimental, off by default).** Turn on "Different ring per call type" on the **Agent calls** tab (`ring_by_type`). The bridge adds an `Alert-Info` header, `ring_alert_template` with `{n}` replaced by 1 (answer), 2 (agent question) or 3 (permission, form); the default `Bellcore-dr{n}` is the value Cisco documents for the internal rings. The phone rings only when auto-answer is off, so you will hear nothing with the default `auto_answer`.
- **Keys while an answer plays.** `1` repeats it, `5` speaks the status, any other digit skips.
- **Audio quality.** The **Overview** tab shows packets, losses and jitter of the last call, read from the phone's web page (`/api/phone-stats`; needs `webAccess` 0 in the phone config).
- **Do not disturb on the phone itself cannot be detected.** We tested it: with DND on, the Cisco 7911 does not refuse the call but rings silently, and Asterisk ends the attempt after the originate timeout with cause 0 ("Unknown"), the same as an unanswered call. Synchronising the DND key would need a patched `chan_sip`, not the stock PJSIP used here. Only a real refusal (busy or rejected, causes 17 and 21) is shown as `phone_refused` in `/api/status`. Use number 230 or the panel switch for the bridge's own do-not-disturb.

## Subagents

When the agent starts subagents (opencode's task tool), each one runs in its own child session.

- **Menus show only real sessions.** The voice menu, the operator and the panel list only top-level sessions; subagent sessions are hidden.
- **Questions from subagents reach you.** The bridge watches permission requests and forms in the whole tree (the session, its subagents and their subagents, up to 20 sessions) and replies to the session that asked. The voice prompt and the phone screen name the subagent.
- **Usage includes subagents.** The cost of a parent session in opencode does not include its subagents, so the bridge adds up the whole tree.
- **Stopping a task stops its subagents** (number 240 and the phone screen).

Tested with stubs and against the session list of a real opencode server. A live permission request raised by a subagent has not been tested yet.

## Usage and cost

- Every voice request stores its token usage and cost in the history. The bridge reads the session counters (`cost` and `tokens`) before and after the request; the difference is the cost of that request.
- The **Overview** tab shows totals for 24 hours, 7 days, 30 days and all time, a breakdown by project, and the usage of all opencode (the app included) for 30 days with the top models. Each answer in the **History** tab shows its own usage. The same data is at `GET /api/usage`.
- Usage covers the whole session tree, subagents included.
- Tokens are input + output + reasoning. Cache tokens are stored with the request but are not in the headline numbers, because they are counted in hundreds of millions.
- Limits: requests made before this feature have no usage; if the same session is used in the app at the same time, the number also includes that work; a model without a price shows `$0`; the usage of all opencode comes from an experimental opencode endpoint and may be missing (the panel then shows "No data").

## Phone screens

Real screenshots of a Cisco 7911 (192×64 monochrome display), taken from the phone with `/CGI/Screenshot` and scaled up 3×. The content is the bridge's own XML pages with sample data. The soft key labels come from the phone's firmware language.

<table>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/01-idle.png" width="384" alt="Idle screen"><br><sub>Idle screen</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/02-services.png" width="384" alt="Services menu"><br><sub>Services menu</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/03-status.png" width="384" alt="Status"><br><sub>Status</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/04-needs-answer.png" width="384" alt="Needs your answer"><br><sub>Needs your answer</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/05-permission.png" width="384" alt="Permission request"><br><sub>Permission request</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/06-question.png" width="384" alt="Agent question"><br><sub>Agent question</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/07-form.png" width="384" alt="Form question"><br><sub>Form question</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/08-answer-sent.png" width="384" alt="Answer sent"><br><sub>Answer sent</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/09-tasks.png" width="384" alt="Tasks"><br><sub>Tasks</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/10-stop-task.png" width="384" alt="Stop a task"><br><sub>Stop a task</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/11-quick-dial.png" width="384" alt="Quick dial"><br><sub>Quick dial</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/12-answers.png" width="384" alt="Agent answers"><br><sub>Agent answers</sub></td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/phone/en/13-answer.png" width="384" alt="Answer text"><br><sub>Answer text</sub></td>
<td align="center"><img src="docs/screenshots/phone/en/14-phone-book.png" width="384" alt="Phone book"><br><sub>Phone book</sub></td>
</tr>
</table>

## Languages

- **Panel language:** English by default; RU/EN buttons at the bottom left, the choice is stored in the browser. Server messages (settings validation errors, test results) arrive in the panel language.
- **Voice and phone language:** the "Voice" tab, the "Voice and phone language" field (setting `lang`: `ru` or `en`, `en` by default). It changes the voice menu, questions, status, phone screens, the hint sent to the agent ("answer in Russian" / "answer in English"), recognition (Whisper `language`) and speech synthesis. Menu phrases are rebuilt in about 30 seconds; English files are stored with the `_en` suffix.
- **English speech:** the Silero `v3_en` model (voices `en_0`...`en_117`, `en_0` by default; set with `speaker_en` in `data/voice.json` or by choosing on the "Voice" tab). The model (about 60 MB) is downloaded on first use into the speech server's model directory, which needs access to `models.silero.ai`; `scripts/download_models.py` downloads it in advance. The Piper English voice (`en_US-ryan-medium`) is a fallback when the speech server is unavailable.
- **English limits:** the pronunciation dictionary, numbers in words and Latin transliteration work for the Russian voice only; RVC and Yandex SpeechKit (cloud) work with Russian only. The agent hint is the `voice_hint` setting: if you did not change it, it is inserted automatically in the voice language.
- Phrase texts live in `bridge/i18n.py` (Russian and English side by side), panel texts in `bridge/static/i18n-en.js`.

## Agent calls

An opencode agent can call you by itself: ask a question with options and get the answer, or briefly report a result.

```
python scripts/phone_call.py ask "Deploy to prod?" --options "Yes" "No" --wait 300
python scripts/phone_call.py notify "The build is finished"
python scripts/phone_call.py get <id>
```

- The answer comes back as JSON (`answer`, `status`). If you do not answer within `--wait`, the question stays in voicemail (number 500, the phone lamp is lit); `get` returns the answer later.
- Options are read out with numbers; you press a digit, say the option or give your own answer. Without options the answer is dictated freely.
- Panel address and password: the variables `PHONE_PANEL_URL`, `PHONE_PANEL_PASSWORD`, or the file `~/.config/opencode-voip/phone.json` (`{"url": "http://server:8090", "password": "..."}`).
- HTTP API: `POST /api/agent/call` (`kind`: `ask`/`notify`, `text`, `options`, `project`, `wait`), `GET /api/agent/call/{id}`, `GET /api/agent/calls`.
- Agent skill: `skills/phone-call/SKILL.md`. Put it together with `scripts/phone_call.py` into `~/.config/opencode/skills/phone-call/` and the agent learns when to call.
- Limits: text up to 800 characters, up to 6 options, up to 20 unanswered questions, entries older than a day expire.
- Do not disturb (panel tab "Agent calls", or number 230): agent questions go to voicemail, answers do not ring the phone and stay in the history. The ntfy topic address is on the same tab: a push arrives on your mobile when an answer or question was missed.

## Cell phone gateway

An Android phone running [android-voice-sip-agent](https://github.com/sparkcyf/android-voice-sip-agent) can join Asterisk as a SIP trunk. The bridge then calls your cell phone instead of the desk phone (panel: Phone, Mobile gateway), you can call the agent menu from your cell phone (answers come back to the channel the request came from), and the SIP phone can dial any number by `9` + number once outgoing calls are switched on in the panel. Incoming cell calls are refused unless the number is on the allowed list, and an optional PIN is asked before the menu. Voice only, one call at a time, billed by your carrier. Setup, security notes and limits: [docs/cellular-gateway.md](docs/cellular-gateway.md).

## Security

- The files `config/pjsip.conf`, `config/ari.conf`, `config/SEP*.cnf.xml` and `bridge/settings.json` contain passwords and are not committed (`.gitignore`). The repository holds only `*.example` templates.
- Without a password the web panel listens on `127.0.0.1` only. A panel password (at least 8 characters) enables network access but is sent over HTTP unencrypted: keep the panel on a trusted LAN or behind a TLS proxy. Use a unique password.
- Anyone who knows the panel password can make the phone ring through `/api/agent/call`. The password in `~/.config/opencode-voip/phone.json` is stored in plain text, restrict the file permissions.
- The phone XML server (port 8092) admits only the phone and PC addresses.
- The TFTP server serves only phone files (`.xml`, `.png`, `.jar`...) and never serves PBX configs with passwords (`*.conf`).
- Cell gateway: incoming calls from a cell phone are refused unless the caller is on the allowed list, and caller numbers can be spoofed, so set a PIN (see [docs/cellular-gateway.md](docs/cellular-gateway.md)).
- The agent can run commands in your projects. Voice permissions go to the phone that controls the session, but speech recognition makes mistakes: do not answer "always" to just anything.

## Limitations

- Dialing on the Cisco 7911 follows the phone's own defaults: the bridge ships no dial template (`config/dialplan.xml` is empty). Press `#` after a number to dial it at once; without `#` the phone waits about 10 seconds, so `200` and other numbers are no longer immediate.
- The Cisco 7911 carries audio in a narrow band (G.711), so the voice sounds poorer on the phone than on PC speakers.
- The phone web interface is enabled by `<webAccess>0</webAccess>` in `SEP<MAC>.cnf.xml` (0 is on, 1 is off); the phone must be rebooted.
- Busy status cannot be shown on the phone display without HTTP access to the phone: use number 220.
- Speech synthesis is not streamed: a long answer is synthesized in full before playback.
- Voice answer to a form: if an option is not recognized and the field allows a custom option, the recognized text is accepted as is.
- An opencode form may not be shown in the desktop client although it is available over the API; answering it by phone through the bridge works.
- Speech recognition runs on the CPU (the `small` model); quality depends on the handset microphone. English recognition with Whisper `small` works but is weaker with a strong accent.
- The pronunciation dictionary, Yandex and RVC are for Russian only.
- The project was tested on one configuration (7911G, SIP firmware 9.2, Windows 10 LTSC).

## Acknowledgments

- [opencode](https://opencode.ai): the coding agent this project controls.
- [Asterisk](https://www.asterisk.org) and its ARI interface: the phone exchange and call control.
- [Silero TTS](https://github.com/snakers4/silero-models): the speech synthesis voices (Russian and English).
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [OpenAI Whisper](https://github.com/openai/whisper): speech recognition.
- [Piper](https://github.com/rhasspy/piper): the fallback voices.
- [RVC](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI): voice conversion.
- [ntfy](https://ntfy.sh): push notifications.
- [Impeccable](https://github.com/pbakaus/impeccable) by Paul Bakaus: the design vocabulary behind the redesigned control panel (Apache 2.0).
- [android-voice-sip-agent](https://github.com/sparkcyf/android-voice-sip-agent) by sparkcyf: the Android app that turns a cell phone into a SIP gateway. It is a separate project (GPL-2.0); its code is not used here.
- [claude-call](https://github.com/caiovicentino/claude-call) and [claude-phone](https://github.com/risingpower/claude-phone): the ideas for voicemail, the operator line, and staying on the line during long tasks. Their code is not used here.
- Cisco 7911 phones and the Asterisk PJSIP stack that make the phone side work.
