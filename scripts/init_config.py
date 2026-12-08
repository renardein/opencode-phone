"""Создаёт рабочие конфиги из шаблонов config/*.example со случайными паролями.

Запуск:  python scripts/init_config.py --mac AABBCCDDEEFF --pc-ip 192.168.1.10 --phone-ip 192.168.1.50
Существующие файлы не перезаписываются (используйте --force).
"""
import argparse
import json
import os
import re
import secrets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mac", required=True, help="MAC телефона без разделителей, например AABBCCDDEEFF")
    ap.add_argument("--pc-ip", required=True, help="IPv4 этого ПК в сети телефона")
    ap.add_argument("--phone-ip", required=True, help="IPv4 телефона")
    ap.add_argument("--opencode-url", default="", help="адрес opencode на другой машине, например http://192.168.1.10:28894")
    ap.add_argument("--panel-lan", action="store_true", help="панель управления слушает всю сеть (иначе только 127.0.0.1); пароль панели создаётся в любом случае")
    ap.add_argument("--force", action="store_true", help="перезаписать существующие файлы")
    a = ap.parse_args()

    mac = re.sub(r"[^0-9A-Fa-f]", "", a.mac).upper()
    if len(mac) != 12:
        raise SystemExit("MAC должен содержать 12 шестнадцатеричных символов")

    secrets_map = {
        "__PASSWORD_1001__": secrets.token_hex(7),
        "__PASSWORD_1002__": secrets.token_hex(7),
        "__PASSWORD_GW__": secrets.token_hex(10),
        "__ARI_PASSWORD__": secrets.token_hex(7),
        "__PC_IP__": a.pc_ip,
    }
    targets = {
        "pjsip.conf.example": "pjsip.conf",
        "ari.conf.example": "ari.conf",
        "pjsip_notify_mwi.conf.example": "pjsip_notify_mwi.conf",
        "SEP__MAC__.cnf.xml.example": f"SEP{mac}.cnf.xml",
    }
    for src, dst in targets.items():
        dst_path = os.path.join(CONFIG, dst)
        if os.path.exists(dst_path) and not a.force:
            print("пропущено (уже есть):", dst)
            continue
        with open(os.path.join(CONFIG, src), encoding="utf-8-sig") as f:
            text = f.read()
        for k, v in secrets_map.items():
            text = text.replace(k, v)
        with open(dst_path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print("создано:", dst)

    data_dir = os.environ.get("DATA_DIR") or os.path.join(ROOT, "bridge")
    os.makedirs(data_dir, exist_ok=True)
    st_path = os.path.join(data_dir, "settings.json")
    st = {}
    if os.path.exists(st_path):
        with open(st_path, encoding="utf-8") as f:
            st = json.load(f)
    st.update({"pc_ip": a.pc_ip, "phone_ip": a.phone_ip})
    new_password = ""
    if not st.get("web_password"):
        alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        new_password = "".join(secrets.choice(alphabet) for _ in range(14))
        st["web_password"] = new_password
    if a.panel_lan:
        st["web_host"] = "0.0.0.0"
    if a.opencode_url:
        st["opencode_url"] = a.opencode_url.rstrip("/")
    with open(st_path, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    print("записано: bridge/settings.json (адреса ПК и телефона)")
    if new_password:
        print("\nПароль панели управления (логин любой, смените на вкладке «Интеграции»):", new_password)
        print("Он сохранён в settings.json; показывается только сейчас.")
    else:
        print("\nПароль панели уже задан, не изменён.")
    print("\nПароли линий 1001 (телефон), 1002 (MicroSIP) и транка android-gw (сотовый шлюз) лежат в config/pjsip.conf.")


if __name__ == "__main__":
    main()
