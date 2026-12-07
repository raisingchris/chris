import base64

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from agent.google_auth import GoogleAuthError, GoogleWIF, SelfSignedOIDC

PROVIDER = "projects/1/locations/global/workloadIdentityPools/p/providers/brain"


def keypair():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption())
    return pem, k.public_key()


def test_token_is_signed_for_the_provider_audience():
    pem, pub = keypair()
    signer = SelfSignedOIDC(pem, kid="k1")
    aud = GoogleWIF(PROVIDER, "sa@x").oidc_audience
    tok = signer(aud)
    assert jwt.get_unverified_header(tok)["kid"] == "k1"
    claims = jwt.decode(tok, pub, algorithms=["RS256"], audience=aud)
    assert claims["sub"] == "chris-brain" and claims["exp"] - claims["iat"] <= 600


def test_wif_uses_self_signed_token_end_to_end():
    pem, pub = keypair()
    seen = {}

    def handler(req):
        if "sts.googleapis.com" in str(req.url):
            form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
            seen["subject"] = form["subject_token"]
            return httpx.Response(200, json={"access_token": "fed"})
        assert req.headers["Authorization"] == "Bearer fed"
        return httpx.Response(200, json={"accessToken": "ya29.final"})

    g = GoogleWIF(PROVIDER, "sa@x", http=httpx.Client(transport=httpx.MockTransport(handler)),
                  fly_token_fn=SelfSignedOIDC(pem))
    assert g.access_token(["s"]) == "ya29.final"
    jwt.decode(seen["subject"], pub, algorithms=["RS256"], audience=g.oidc_audience)


def test_bad_key_never_echoes_material():
    with pytest.raises(GoogleAuthError) as e:
        SelfSignedOIDC(b"-----BEGIN PRIVATE KEY-----\nnotakey\n-----END PRIVATE KEY-----\n")("aud")
    assert "notakey" not in str(e.value)


def test_wiring_prefers_self_signed_when_signing_key_set(tmp_path, monkeypatch):
    from agent import wiring
    from agent.google_auth import SelfSignedOIDC as S

    pem, _ = keypair()
    env = {"GOOGLE_WIF_PROVIDER": PROVIDER, "GOOGLE_METRICS_SA": "sa@x",
           "GOOGLE_WIF_SIGNING_KEY_B64": base64.b64encode(pem).decode(), "GOOGLE_WIF_KID": "k1"}
    s = wiring.Secrets.from_env(env)
    assert s.google_wif_signing_key_b64 and s.google_wif_kid == "k1"
    made = {}
    monkeypatch.setattr(wiring, "GoogleWIF", lambda p, sa, fly_token_fn=None: made.setdefault("fn", fly_token_fn) or object())
    try:
        wiring.build(wiring.Config.from_env({"DATA_DIR": str(tmp_path)}) if hasattr(wiring, "Config") else None, s)
    except Exception:
        pass
    assert isinstance(made.get("fn"), S)
