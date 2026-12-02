"""Минимальный TFTP-сервер (только чтение) для телефона Cisco.

Все ответы уходят с порта 69, а не с отдельного порта на каждую передачу, как в RFC 1350.
Так проще пройти через NAT/межсетевой экран, который пропускает ответы только с порта,
на который был отправлен запрос (телефон в другой подсети).
"""
import os
import queue
import socket
import struct
import sys
import threading
import time

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "config")
BIND = sys.argv[2] if len(sys.argv) > 2 else "0.0.0.0"
BLOCK = 512
# Телефону нужны только XML, картинки и локаль; конфиги АТС с паролями (*.conf) не отдаются никогда.
ALLOWED_EXT = {".xml", ".png", ".jar", ".tlv", ".sbn", ".bin", ".loads"}

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sessions = {}
lock = threading.Lock()


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def send_error(addr, code, text):
    sock.sendto(struct.pack("!HH", 5, code) + text.encode() + b"\0", addr)


def transfer(addr, name, acks):
    try:
        path = os.path.abspath(os.path.join(ROOT, name.lstrip("/\\")))
        allowed = os.path.splitext(path)[1].lower() in ALLOWED_EXT and not path.lower().endswith(".example")
        if not path.startswith(ROOT + os.sep) or not allowed or not os.path.isfile(path):
            log(f"{addr[0]} GET {name} -> not found")
            send_error(addr, 1, "File not found")
            return
        log(f"{addr[0]} GET {name} -> ok")
        with open(path, "rb") as f:
            n = 1
            while True:
                chunk = f.read(BLOCK)
                pkt = struct.pack("!HH", 3, n) + chunk
                for _ in range(5):
                    sock.sendto(pkt, addr)
                    try:
                        if acks.get(timeout=3) == n:
                            break
                    except queue.Empty:
                        continue
                else:
                    log(f"{addr[0]} {name}: no ACK for block {n}, giving up")
                    return
                if len(chunk) < BLOCK:
                    return
                n = (n + 1) & 0xFFFF
    except Exception as e:
        log(f"{addr[0]} {name}: error {e!r}")
    finally:
        with lock:
            sessions.pop(addr, None)


def main():
    sock.bind((BIND, 69))
    log(f"TFTP serving {ROOT} on {BIND}:69 (replies from port 69)")
    while True:
        try:
            data, addr = sock.recvfrom(1024)
        except ConnectionResetError:
            continue
        if len(data) < 4:
            continue
        op = struct.unpack("!H", data[:2])[0]
        if op == 1:
            name = data[2:].split(b"\0")[0].decode(errors="replace")
            with lock:
                if addr in sessions:
                    continue  # повтор того же запроса: передача уже идёт
                q = queue.Queue()
                sessions[addr] = q
            threading.Thread(target=transfer, args=(addr, name, q), daemon=True).start()
        elif op == 4:
            blk = struct.unpack("!H", data[2:4])[0]
            with lock:
                q = sessions.get(addr)
            if q:
                q.put(blk)
        elif op == 5:
            with lock:
                sessions.pop(addr, None)
        else:
            send_error(addr, 4, "Only RRQ")


main()
