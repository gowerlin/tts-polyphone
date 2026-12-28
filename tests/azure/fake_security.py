#!/usr/bin/env python3
"""模擬 macOS 的 security 指令（測試用；只實作 tts-polyphone 用到的 generic-password 子指令）

存在 $FAKE_SECURITY_STORE（JSON 檔）；每次呼叫的命令列參數記到 $FAKE_SECURITY_ARGV（一行一個 JSON 陣列），測試用來確認金鑰沒有出現在命令列。
  security -i                                        從 stdin 讀指令（一行一個，例 add-generic-password -U -a "x" -s "y" -w KEY）
  security add-generic-password [-U] -a A -s S [-l L] -w W
  security find-generic-password -a A -s S [-w]      找不到 exit 44；-w 印密碼
  security delete-generic-password -a A -s S         找不到 exit 44
"""
import json, os, shlex, sys

STORE = os.environ.get("FAKE_SECURITY_STORE", "")
ARGV_LOG = os.environ.get("FAKE_SECURITY_ARGV", "")


def load():
    try:
        return json.load(open(STORE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(d):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(d, f)


def opts(args):
    o, i = {}, 0
    while i < len(args):
        a = args[i]
        if a in ("-a", "-s", "-l", "-w") and i + 1 < len(args):
            o[a] = args[i + 1]; i += 2
        else:
            o[a] = True; i += 1
    return o


def one(args):
    if not args:
        return 2
    cmd, o = args[0], opts(args[1:])
    d = load()
    k = "%s|%s" % (o.get("-a"), o.get("-s"))
    if cmd == "add-generic-password":
        if k in d and "-U" not in o:
            print("security: The specified item already exists in the keychain.", file=sys.stderr)
            return 45
        d[k] = o.get("-w") or ""
        save(d)
        return 0
    if cmd == "find-generic-password":
        if k not in d:
            print("security: The specified item could not be found in the keychain.", file=sys.stderr)
            return 44
        if o.get("-w") is True:
            print(d[k])
        else:
            print('keychain: "login.keychain-db"\nclass: "genp"\nattributes:\n    "svce"<blob>="%s"' % o.get("-s"))
        return 0
    if cmd == "delete-generic-password":
        if k not in d:
            return 44
        del d[k]
        save(d)
        return 0
    return 2


def main():
    args = sys.argv[1:]
    if ARGV_LOG:
        with open(ARGV_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(args, ensure_ascii=False) + "\n")
    if args == ["-i"]:
        rc = 0
        for ln in sys.stdin.read().splitlines():
            if ln.strip():
                rc = one(shlex.split(ln)) or rc
        return rc
    return one(args)


if __name__ == "__main__":
    sys.exit(main())
