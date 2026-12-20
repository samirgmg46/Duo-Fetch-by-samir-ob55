import os
import time
import requests
import urllib3
import SpecialFriend_pb2
from flask import Flask, request, jsonify
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

urllib3.disable_warnings()
app = Flask(__name__)

# --- Config ---
GUEST_UID = os.environ.get("GUEST_UID", "8470822628")
GUEST_PASSWORD = os.environ.get("GUEST_PASSWORD", "2906B383478AA1F8A8CCA20AB2EF20030E5965271AECC1616D64209DEB95676B")
AeSkEy = b'4>!?DMF*4U+:T$.4'
AeSiV = b'tru1*eN!tIC.b}j~'

# BD / OB56 clientbp hosts (ggpolarbear DNS dead → ppmainecoonghj primary)
CLIENT_HOSTS = [
    "https://clientbp.ppmainecoonghj.com"
]

JWT_URL = (
    "https://jwt-gen-ob55-lilac.vercel.app/token"
)


# Samir Info API: used to resolve player nicknames from their UID.
SAMIR_INFO_API = "https://samir-info-freefire.vercel.app/info"


def fetch_player_nickname(uid):
    """Return a player's nickname from the Samir Info API.

    The API response stores the nickname at basic_info.nickname.
    Return None when the API is unavailable or the profile has no nickname.
    """
    try:
        response = requests.get(
            SAMIR_INFO_API,
            params={"uid": str(uid)},
            timeout=12,
        )
        if response.status_code != 200:
            return None
        body = response.json()
        basic_info = body.get("basic_info") or {}
        nickname = basic_info.get("nickname")
        if nickname is None:
            return None
        nickname = str(nickname).strip()
        return nickname or None
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return None


def resolve_nickname(uid):
    nickname = fetch_player_nickname(uid)
    return nickname if nickname else "N/A"


def dec(d):
    try:
        return unpad(AES.new(AeSkEy, AES.MODE_CBC, AeSiV).decrypt(d), 16)
    except Exception:
        return d


def build_uid_protobuf(uid):
    def to_varint(n):
        res = bytearray()
        while n >= 0x80:
            res.append((n & 0x7F) | 0x80)
            n >>= 7
        res.append(n)
        return bytes(res)

    raw_data = b"\x08" + to_varint(int(uid))
    return AES.new(AeSkEy, AES.MODE_CBC, AeSiV).encrypt(pad(raw_data, 16))


def format_timestamp(ts):
    try:
        return time.strftime("%B %d, %Y at %I:%M %p", time.localtime(ts))
    except Exception:
        return "Unknown Date"


def format_uid_with_fire(uid):
    """Format UID with 🔥 between every 2 digits.
    Example: 3180550250 -> 31🔥80🔥55🔥02🔥50
    """
    s = str(uid)
    parts = [s[i:i + 2] for i in range(0, len(s), 2)]
    return "🔥".join(parts)


def fetch_jwt_token():
    url = f"{JWT_URL}?uid={GUEST_UID}&password={GUEST_PASSWORD}"
    try:
        r = requests.get(url, timeout=20)
        if r.status_code != 200:
            return None
        try:
            data = r.json()
            return data.get("token") or data.get("jwt") or data.get("access_token")
        except Exception:
            text = (r.text or "").strip()
            return text if text and " " not in text[:20] else None
    except Exception:
        return None


def post_special_friend(jwt, payload):
    """POST GetSpecialFriendList with multi-host fallback (BD first)."""
    headers = {
        "Authorization": f"Bearer {jwt}",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; SM-G998B Build/SP1A.210812.016)",
        "X-Unity-Version": "2018.4.12f1",
        "X-GA": "v1 1",
        "ReleaseVersion": "OB66",
        "Accept-Encoding": "gzip",
        "Connection": "Keep-Alive",
    }
    last_err = None
    for base in CLIENT_HOSTS:
        url = f"{base.rstrip('/')}/GetSpecialFriendList"
        try:
            resp = requests.post(
                url, headers=headers, data=payload, timeout=15, verify=False
            )
            if resp.status_code == 200 and resp.content:
                return resp, base
            last_err = f"{base} HTTP {resp.status_code}"
        except Exception as e:
            last_err = f"{base}: {e}"
            continue
    raise RuntimeError(last_err or "all clientbp hosts failed")


@app.route("/")
def home():
    return jsonify(
        {
            "status": "Online",
            "version": "OB56",
            "region": "BD",
            "endpoint": "GetSpecialFriendList",
            "developer": "SAMIR",
        }
    )


@app.route("/duo", methods=["GET"])
def get_duo():
    uid = request.args.get("uid")
    if not uid or not str(uid).isdigit():
        return jsonify({"error": "Invalid UID"}), 400

    # Resolve the requested player's nickname even when no duo is found.
    player_nickname = resolve_nickname(uid)

    jwt = fetch_jwt_token()
    if not jwt:
        return jsonify({"error": "Token generation failed"}), 500

    try:
        payload = build_uid_protobuf(uid)
        resp, used_host = post_special_friend(jwt, payload)

        decrypted = dec(resp.content)
        response_pb = SpecialFriend_pb2.SpecialFriendResponse()
        response_pb.ParseFromString(decrypted)

        if not response_pb.HasField("duo_info"):
            return jsonify(
                {
                    "success": False,
                    "message": f"This {player_nickname} doesn't contains any duo.",
                    "data": {
                        "uid": str(uid),
                        "nickname": player_nickname,
                        "duo": None,
                    },
                    "host": used_host,
                    "developer": "Samir",
                }
            ), 404

        duo = response_pb.duo_info
        partner_uid = str(duo.partner_uid)
        partner_nickname = resolve_nickname(partner_uid)

        score = duo.score
        if score < 101:
            lvl = 1
        elif score < 301:
            lvl = 2
        elif score < 501:
            lvl = 3
        elif score < 801:
            lvl = 4
        elif score < 1201:
            lvl = 5
        else:
            lvl = 6

        return jsonify(
            {
                "success": True,
                "data": {
                    "uid": str(uid),
                    "nickname": player_nickname,
                    "partner_uid": format_uid_with_fire(partner_uid),
                    "partner_uid_raw": partner_uid,
                    "partner_nickname": partner_nickname,
                    "intimacy_score": score,
                    "duo_level": f"Level {lvl}",
                    "days_active": f"{duo.days_active} Days",
                    "created_on": format_timestamp(duo.creation_timestamp),
                    "status": "Active" if getattr(duo, "status", 0) == 2 else "Inactive",
                },
                "host": used_host,
                "developer": "Samir",
                "youtube": "@samirgmg46",
                "tiktok": "@samirgmg46",
            }
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)