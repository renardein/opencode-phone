# Deploying with Docker

[Русская версия](docker.ru.md)

This guide deploys the whole project on one Linux server: Asterisk (PBX), the bridge with the control panel, the speech server (Silero, CPU) and the TFTP server for the phone. It was tested on Debian 13 with `docker.io` 26.1 and the `docker compose` plugin.

The phone and opencode can be elsewhere: opencode runs on your PC (or another server) and the bridge talks to it over the network.

## 1. Requirements

- **Linux host** on the same network as the phone. Docker Desktop on Windows or macOS does not work: all containers use the `host` network mode, which Docker Desktop does not provide for SIP and RTP.
- **Docker Engine** with the **Compose v2** plugin (`docker compose version` must work).
- **Access to the internet on the first build and the first start.** The build pulls `ubuntu:22.04` and `python:3.12-slim`, the CPU wheels of PyTorch from `download.pytorch.org`, and at the first start the bridge and the speech server download the Silero, Whisper and Piper models.
- **Disk space** for the images and the models in Docker volumes (the models are the largest part; check free space before the first start).
- **Free ports** on the host (see section 6).
- **opencode** on the machine where your projects are. See the section "Separate server" in the README for the password and the firewall rule for port 28894.

> If the image pull fails with `TLS handshake timeout` or `failed to resolve source metadata`, the Docker Hub connection is unstable. Retry later, or pre-pull the base images: `docker pull ubuntu:22.04` and `docker pull python:3.12-slim`, then run the build again.

## 2. Prepare the phone data

You need:

- the **MAC address** of the phone without separators (for example `AABBCCDDEEFF`), printed on the back of the phone or in its web page;
- the **IP of this server** (`--pc-ip`): the phone connects to it;
- the **IP of the phone** (`--phone-ip`);
- if opencode is on another machine: its address, for example `http://192.168.1.10:28894` (`--opencode-url`).

## 3. First-time setup (once)

Run the setup service from the project directory:

```bash
docker compose run --rm init --mac AABBCCDDEEFF --pc-ip 192.168.1.20 --phone-ip 192.168.1.50 \
    --opencode-url http://192.168.1.10:28894
```

What it does:

- creates `config/pjsip.conf`, `config/ari.conf`, `config/pjsip_notify_mwi.conf` and `config/SEPAABBCCDDEEFF.cnf.xml` from the templates, with random passwords;
- writes `data/settings.json` with the addresses of the server and the phone;
- prints the **panel password** once (14 characters). Copy it now: it is also stored in `data/settings.json` (`web_password`), but it is not printed again.

Existing files are not overwritten. To regenerate them, add `--force`, but this changes the passwords and you must update the phone afterwards.

Add `--panel-lan` if the panel must be reachable from the local network (see section 5).

## 4. Build and start

```bash
docker compose up -d --build
docker compose ps
```

The services are `asterisk`, `tts`, `bridge` and `tftp`. Wait until they are all `healthy`:

- `asterisk` is healthy within about 30 seconds;
- `tts` can take up to about 3 minutes on the first start (it downloads the Silero model);
- `bridge` can take up to about 4 minutes (Whisper and the first-run warm-up).

Follow the bridge log while it starts:

```bash
docker compose logs -f bridge
```

Good signs: `connected to ARI` and `web UI: http://0.0.0.0:8090 (password protected)` or `web UI: http://127.0.0.1:8090`.

## 5. Open the control panel

- **Without a password** the panel listens on `127.0.0.1:8090` on the server only. Reach it through an SSH tunnel: `ssh -L 8090:127.0.0.1:8090 user@server`, then open `http://127.0.0.1:8090`.
- **With `--panel-lan`** (or after setting `web_host` to `0.0.0.0` and a password in the panel) it listens on the local network: `http://server:8090/login`. Sign in with the panel password; the login name can be anything.

Change the panel password on the **Integrations** tab after the first sign-in.

## 6. Ports and what needs them

| Port | Protocol | Who uses it | Expose to |
|---|---|---|---|
| 5060 | UDP | SIP registration and calls from the phone | the phone |
| RTP range used by Asterisk | UDP | audio to and from the phone | the phone |
| 69 | UDP | TFTP, the phone downloads its configuration | the phone (only at boot) |
| 8092 | TCP | XML pages for the Cisco phone (menus, directory) | the phone |
| 8090 | TCP | control panel | your admin network only |
| 8088 | TCP | ARI, Asterisk control API | nothing: it listens on 127.0.0.1 |
| 8091 | TCP | speech synthesis server | nothing: it listens on 127.0.0.1 |
| 28894 | TCP | opencode API on your PC | the server only (firewall on the PC) |

The phone must reach the server on 5060, 69, 8092 and the audio ports. The server must reach opencode on 28894.

## 7. Configure the phone

**Cisco 7911 (or another phone that reads TFTP):**

1. In the phone's network settings set **TFTP Server 1** to the server IP.
2. Power-cycle the phone. It downloads its configuration from the server and registers as `1001`.
3. Check the panel's overview: **Phone 1001** must show `Avail`.

**Phone on another subnet** (its traffic reaches the server through a gateway, NAT): the server sees the gateway address, not the phone's. Set `phone_gateway` to that address (panel settings or `data/settings.json`), otherwise the phone's XML pages (menus, phone book) are refused with HTTP 403. Other hosts remain blocked.

**Other SIP phones:** see [sip-phones.md](sip-phones.md). They are configured by hand.

## 8. Updating

```bash
git pull
docker compose up -d --build          # rebuilds what changed and restarts it
docker compose ps
```

- Changes to `config/extensions.conf` or `config/pjsip.conf` are copied into the Asterisk container only at its start: run `docker compose restart asterisk` after them (when no calls are active).
- To rebuild one service only: `docker compose up -d --build bridge`.
- Check that the build finished: the command must end with no error; if it fails on an image pull, see section 1.
- Before updating, check that no calls are running: `docker compose exec asterisk asterisk -rx 'core show channels count'` must show `0 active channels`. Restarting the bridge during a call drops it.

## 9. Data, backups, stopping

- **`./data`** holds your settings, session bindings (`bindings.json`), answer history (`history.jsonl`), voice settings, the panel password and the generated configs. **Back up this directory.**
- **Docker volumes** `models` (speech models) and `audio` (generated phrases and answers) can be rebuilt; `audio` is a cache.
- `./config` holds the generated PBX configs with passwords (`pjsip.conf`, `ari.conf`, `SEP*.cnf.xml`). Back them up too. These generated files are in `.gitignore`, so they are not committed.

Stop everything and keep the data:

```bash
docker compose down
```

Remove the volumes as well (the models will be downloaded again at the next start):

```bash
docker compose down -v
```

## 10. Logs and checks

```bash
docker compose ps                                  # health of every service
docker compose logs -f bridge                      # the bridge: calls, prompts, errors
docker compose logs --tail 100 asterisk
docker compose exec asterisk asterisk -rx 'pjsip show endpoints'     # the phone line must be Avail
docker compose exec asterisk asterisk -rx 'core show channels count'
```

## 11. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Build fails on `failed to resolve source metadata` or `TLS handshake timeout` | Docker Hub is unreachable. Retry, or `docker pull` the base images first (section 1). |
| `tts` stays `starting` for several minutes | It is downloading the speech model on the first start. Wait; the healthcheck allows about 3 minutes, then check `docker compose logs tts`. |
| `bridge` is `unhealthy` | The panel has not started. Check `docker compose logs bridge`; a common cause is a missing `data/settings.json` (run the `init` step). |
| Phone does not register | Check that UDP 5060 is open from the phone to the server, and that the MAC in the init step is the phone's. `pjsip show endpoints` on the server must list `1001`. |
| Phone registers, but there is no audio | The audio (RTP) UDP ports must be open both ways. Behind NAT the line needs `force_rport` and `rewrite_contact` (already set in the template). |
| Phone's menu, status or phone book shows HTTP 403 | The phone is on another subnet: set `phone_gateway` (section 7). |
| Phone gets no configuration at boot | TFTP 69/UDP is blocked, or TFTP Server 1 is not this server. |
| Calls connect, but digits are ignored | The phone sends DTMF in-band or through SIP INFO. It must use RFC 4733 (RFC 2833). |
| Agent answers never come back | opencode is unreachable: check the address and password on the Integrations tab, and the firewall on the PC (port 28894). |
| After editing `extensions.conf`, new numbers do not work | `docker compose restart asterisk` (the config is copied at start). |

## 12. Security checklist

- Change the panel password and the opencode password if they were ever shared in plain text.
- Keep 8088 and 8091 internal (they are, in the default configuration).
- Expose 8090 (panel) only to your admin network, and only with a password. The panel uses HTTP, so do not put it on the internet without a TLS proxy.
- Do not expose 28894 (opencode) beyond the server.
- The XML port 8092 accepts only the phone and the gateway addresses; it serves read-only pages plus the `/auth` endpoint.
