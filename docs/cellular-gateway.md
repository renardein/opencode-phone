# Cell phone as a gateway (android-voice-sip-agent)

[Русская версия](cellular-gateway.ru.md)

An Android phone running [android-voice-sip-agent](https://github.com/sparkcyf/android-voice-sip-agent) registers on Asterisk as a SIP trunk and turns cellular calls into SIP calls and back. With it the voice assistant works in both directions over the cell network:

- **The bridge calls your cell phone** (answers, questions, permissions) instead of, or besides, the desk phone.
- **You call from your cell phone** and land in the same menu as on the desk phone: 200 for the agent, then dictate. The bridge calls back the number you called from.
- **You call any number from the SIP phone** through the cell network: dial `9` and the number.

The desk phone stays the default. The cell phone is an additional channel: an answer comes back to the channel the request came from (a request from the cell phone is answered on the cell phone, one from the desk phone on the desk phone).

> Status: the integration is covered by simulated tests (call routing, allowed list, PIN, originate parameters, settings). It has not been verified with a physical Android phone yet. Please check the first calls yourself.

## Before you start

- The gateway app is a separate project (GPL-2.0), not part of this repository. Follow its README for the installation, Shizuku and the permissions the phone needs.
- Only one call at a time goes through the gateway.
- No auto-answer, screen pages or message lamp on the cell phone: only voice. You pick up the incoming call from the bridge yourself.
- Calls through the phone use your carrier's minutes and rates. Check your carrier's terms and the local law before connecting a cellular line to a PBX.
- Not for emergency calls.

## 1. Asterisk side

New installs get this automatically: `scripts/init_config.py` creates the trunk `android-gw` with a random password in `config/pjsip.conf`, and `config/extensions.conf` contains the context `from-gateway`.

For an existing install, append the block at the end of `config/pjsip.conf.example` (from the comment lines `; Сотовый шлюз` / `; Cell gateway` on) to your `config/pjsip.conf`, replace `__PASSWORD_GW__` with a long random password, make sure `config/extensions.conf` has the contexts below, and restart Asterisk:

```ini
[from-gateway]
exten => _.,1,NoOp(call from the cell gateway)
 same => n,Stasis(opencode,gateway,${CALLERID(num)})
 same => n,Hangup()

[vsa-gw-hdr]
exten => s,1,Set(PJSIP_HEADER(add,X-VSA-Dial)=${ARG1})
 same => n,Return()
```

and, in `[from-phone]` before the line `exten => _X.,1,...`, the route for outgoing calls:

```ini
exten => _9XX.,1,NoOp(dial out through the cell gateway)
 same => n,Stasis(opencode,dialcheck,${EXTEN:1})
 same => n,GotoIf($["${DIALOK}" = "1"]?go)
 same => n,Hangup()
 same => n(go),Dial(PJSIP/android-gw,60,b(vsa-gw-hdr^s^1(${EXTEN:1})))
 same => n,Hangup()
```

```bash
docker compose restart asterisk
docker compose exec asterisk asterisk -rx 'pjsip show endpoint android-gw'
```

The context `from-gateway` leads only to the bridge: a call from the cell phone cannot dial the internal lines. The call is not answered until the caller is checked.

## 2. The app on the phone

In the app settings:

| Setting | Value |
|---|---|
| PBX host / port | the server address, port 5060 |
| Transport | UDP (on a LAN) |
| SRTP | off |
| User / password | `android-gw` and the password from `config/pjsip.conf` |
| Cellular inbound -> SIP target | empty (the call arrives for the user name) |
| Allowed dial-out prefixes | your own number, so the gateway cannot dial anything else |

When the phone has registered, `pjsip show endpoint android-gw` shows the state `Available`.

## 3. The panel

Open the **Phone** tab, block **Mobile gateway**:

- **Where the bridge calls by default**: the desk phone (default) or the cell phone. It applies to calls that are not an answer to your request (agent questions, the test call). Answers, permission and form questions go back to the channel the request came from. Calling the cell phone by default needs the cell number.
- **Outgoing calls from the phone**: off by default. When on, dialing `9` and a number on the SIP phone calls that number through the gateway (see below).
- **Your cell number** and **trunk name** (`android-gw` unless you renamed it).
- **Allowed numbers**: who may call in from a cell phone. Matching uses the last 10 digits, so `+7...`, `8...` and the plain number are the same. An empty list means no incoming cell calls are accepted.
- **PIN**: 4 to 8 digits, asked as digits followed by pound. Three attempts per call. After 5 wrong PINs the incoming calls are refused for 10 minutes.

## Outgoing calls from the SIP phone

Turn on **Outgoing calls from the phone** in the panel, then on the SIP phone dial `9` followed by the number (for example `9` and `89001234567`) and press `#` (or wait about 10 seconds: the bridge ships no dial template). The bridge checks that the setting is on and that the number is 3 to 20 digits, then Asterisk dials it through the trunk. Digits you press during the call are passed on (RFC 4733).

- Every such call is billed by your carrier. Anyone who can use the SIP phone, or knows the line password, can place paid calls while this is on.
- Only one call goes through the gateway, so a bridge call to the cell phone or a second outgoing call fails while one is active.
- Calls from the cell phone to the outside are not offered: a spoofed number would turn the PBX into a free dialer.
- The route uses the trunk name `android-gw` written in `config/extensions.conf`; change it there if you renamed the trunk.
- To also limit the numbers, use the app's **Allowed dial-out prefixes**.

## How it works

- **Outgoing.** The bridge starts a call to `PJSIP/android-gw` (the trunk's registration) and puts the number into the `X-VSA-Dial` header. The app dials it on the SIM. Call-Info and Alert-Info are not sent: the cell phone ignores them.
- **Incoming.** A call arrives in `from-gateway`. The bridge checks the caller against the allowed list; a stranger is refused with a busy signal before the call is answered. An allowed caller is answered, asked for the PIN (if set), then lands in the normal menu: continue the last session, pick a project, dictate. When the answer is ready, the bridge calls back the number the request came from (written the way it is in your cell number setting if it is the same number).

## Security notes

- A caller number can be spoofed. The allowed list alone does not protect an agent that can run commands in your projects, so set a PIN.
- Keep the trunk password out of the repository and the chat: `config/pjsip.conf` is ignored by git.
- Leave **Outgoing calls from the phone** off unless you need it, and keep the app's allowed dial-out prefixes narrow. A leaked trunk password could otherwise place paid calls.
- Do not expose SIP port 5060 to the internet. Use a VPN or a TLS proxy (the app's README describes Flexisip) if the phone is outside your network.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `android-gw` is `Unavailable` | The app is not registered: the password, the host, the readiness of Shizuku and call access in the app. |
| The bridge never rings the cell phone | `call_via` is `cell`, the number is set, the endpoint is `Available`, no other call is in progress (one call at a time). |
| An incoming call is cut off at once | Your number is not in the allowed list (the bridge log says `gateway: call refused`), or too many wrong PINs. |
| Dialing `9...` plays "switched off" | **Outgoing calls from the phone** is off in the panel. |
| Dialing `9...` rings busy | The trunk is `Unavailable`, or another call is using the gateway. |
| No sound or one-way sound | The codec is `ulaw`/`alaw`, SRTP is off, the phone's audio method in the app. |
