"""Local account authorization via the platform's own consent screen."""
import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlparse

from fastapi import HTTPException
from fastapi.responses import JSONResponse
import requests

PROVIDERS={
    "youtube":("https://accounts.google.com/o/oauth2/v2/auth","https://oauth2.googleapis.com/token",
               "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"),
    "instagram":("https://www.instagram.com/oauth/authorize","https://api.instagram.com/oauth/access_token",
                 "instagram_business_basic,instagram_business_content_publish,instagram_business_manage_insights"),
    "tiktok":("https://www.tiktok.com/v2/auth/authorize/","https://open.tiktokapis.com/v2/oauth/token/",
              "user.info.basic,video.upload"),          # video.upload: send to the TikTok inbox (drafts)
}
pending={}
lock=threading.RLock()
DATA=None          # the app's data folder (set by attach): where youtube_channels.json lives


def config(platform,app=None):
    """(client id, client secret, redirect URI) of the developer app. `app`: the credential-store key of a YouTube channel's own
    Google app ("youtube:<channel id>", or "youtube:new" while a channel is being added); None = the main app."""
    if platform not in PROVIDERS:raise ValueError("Unknown platform.")
    prefix="NEONCLIPPING_"+platform.upper()+"_"
    own=bool(app) and app!=platform
    saved=app_credentials(app if own else platform)          # entered once in Settings > Accounts (OS credential store)
    client=saved.get("client_id") if own else os.getenv(prefix+"CLIENT_ID") or saved.get("client_id")
    redirect=os.getenv(prefix+"REDIRECT_URI","http://127.0.0.1:"+os.getenv("NEONCLIPPING_PORT","8770")+"/social-callback")
    if own and not client:raise ValueError("This channel's own Google app is not saved any more. Enter it again in Settings > Accounts, or use the main app.")
    if not client:raise ValueError("Set "+prefix+"CLIENT_ID for your developer app.")
    uri=urlparse(redirect)
    if uri.scheme!="https" and not (uri.scheme=="http" and uri.hostname in ("127.0.0.1","localhost")):
        raise ValueError("Register an HTTPS or loopback callback URL.")
    return client,(saved.get("client_secret","") if own else os.getenv(prefix+"CLIENT_SECRET") or saved.get("client_secret","")),redirect


def app_credentials(platform,value=None):
    """Your developer app's client ID/secret for `platform`, kept in the OS credential store; {} when none is saved."""
    try:
        import keyring
        if value is None:return json.loads(keyring.get_password("Clipynator Social App",platform) or "{}")
        keyring.set_password("Clipynator Social App",platform,json.dumps(value))
    except Exception:
        if value is not None:raise ValueError("Could not save to the Windows credential store.") from None
        return {}


def vault(platform,value=None):
    try:
        import keyring
        if value is None:return json.loads(keyring.get_password("NeonClipping Social",platform) or "{}")
        keyring.set_password("NeonClipping Social",platform,json.dumps(value))
    except Exception:
        raise ValueError("Install keyring and unlock the OS credential store, or configure a platform token in the environment.") from None


def forget_app(key):
    """Delete a developer app's client ID/secret saved under `key` (e.g. a removed channel's own Google app)."""
    try:
        import keyring
        try:keyring.delete_password("Clipynator Social App",key)
        except keyring.errors.PasswordDeleteError:pass
    except Exception:
        raise ValueError("Could not remove the Google app from the Windows credential store.") from None


class Reconnect(ValueError):
    """The saved sign-in is dead (revoked, or no refresh token): only a new sign-in brings the account back."""


def forget(key):
    """Delete the tokens saved under `key` from the credential store. Holds the token lock, so a refresh running at the same
    moment cannot write the deleted tokens back."""
    with lock:
        try:
            import keyring
            try:keyring.delete_password("NeonClipping Social",key)
            except keyring.errors.PasswordDeleteError:pass
        except Exception:
            raise ValueError("Could not remove the account from the Windows credential store.") from None


def _key(platform):
    """(provider, credential-store key) for "youtube" (the default channel), "youtube:<channel id>" or another platform."""
    base=str(platform).split(":",1)[0]
    if base not in PROVIDERS or (base!="youtube" and base!=platform):raise ValueError("Unknown platform.")
    if base!="youtube":return base,base
    import youtube_channels
    return base,youtube_channels.vault_key(DATA,platform)


def begin(platform,app=None,target=None):
    """Start the platform's consent screen. `app`: sign in with a YouTube channel's own Google app (see config). `target`: the
    YouTube channel this sign-in is for (Sign in again); finish refuses a sign-in to another channel."""
    client,_,redirect=config(platform,app)
    if os.getenv("NEONCLIPPING_"+platform.upper()+"_TOKEN"):
        raise ValueError("An environment token supplies this account. Remove it before connecting a different account.")
    vault(platform)
    state=secrets.token_urlsafe(32)
    verifier=secrets.token_urlsafe(60)
    with lock:
        for old,entry in list(pending.items()):
            if entry[0]<time.monotonic():pending.pop(old,None)
        pending[state]=(time.monotonic()+600,platform,verifier,redirect,app,target)
    args={"client_key" if platform=="tiktok" else "client_id":client,"redirect_uri":redirect,"scope":PROVIDERS[platform][2],
          "response_type":"code","state":state}
    if platform!="instagram":
        digest=hashlib.sha256(verifier.encode())
        challenge=digest.hexdigest() if platform=="tiktok" else base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=")
        args.update(code_challenge=challenge,code_challenge_method="S256")      # TikTok desktop login wants the hex SHA256
    if platform=="youtube":args.update(access_type="offline",prompt="select_account consent")     # pick any Google account / brand channel
    return {"url":PROVIDERS[platform][0]+"?"+urlencode(args)}


def exchange(url,fields,method="POST"):
    try:
        response=requests.request(method,url,**({"params":fields} if method=="GET" else {"data":fields}),
                                  timeout=30,allow_redirects=False)
        if not response.ok:
            # 4xx (invalid_grant, invalid_client, unauthorized_client, deleted_client...): this sign-in will never work again,
            # only a new one helps. 429 and 5xx are passing problems.
            dead=400<=response.status_code<500 and response.status_code!=429
            raise (Reconnect if dead else ValueError)("The platform declined authorization. Check the redirect URI, app settings and account permissions.")
        result=response.json()
    except requests.RequestException:
        raise ValueError("The token service could not be reached.") from None
    if not result.get("access_token"):raise ValueError("The platform did not return an access token.")
    result["expires_at"]=time.time()+float(result.get("expires_in",3600))
    return result


def finish(raw):
    uri=urlparse(raw)
    fields=parse_qs(uri.query)
    with lock:entry=pending.pop((fields.get("state") or [""])[0],None)
    if not entry or entry[0]<time.monotonic():raise ValueError("Authorization expired. Start Connect again.")
    _,platform,verifier,redirect,app,target=entry
    registered=urlparse(redirect)
    if (uri.scheme,uri.netloc,uri.path)!=(registered.scheme,registered.netloc,registered.path):
        raise ValueError("The callback URL differs from the registered redirect.")
    code=(fields.get("code") or [""])[0]
    if not code:raise ValueError("Authorization was canceled.")
    client,secret,_=config(platform,app)          # the code is exchanged with the app that asked for it
    payload={"client_key" if platform=="tiktok" else "client_id":client,"code":code,
             "redirect_uri":redirect,"grant_type":"authorization_code"}
    if secret:payload["client_secret"]=secret
    if platform!="instagram":payload["code_verifier"]=verifier
    result=exchange(PROVIDERS[platform][1],payload)
    if platform=="instagram":
        result=exchange("https://graph.instagram.com/access_token",{"grant_type":"ig_exchange_token","client_secret":secret,
                        "access_token":result["access_token"]},"GET")
    if platform=="youtube" and DATA is not None:          # one of several channels: stored under that channel's own key
        import youtube_channels
        return {"platform":platform,"channel":youtube_channels.connected(DATA,result,app,target)["name"]}
    vault(platform,result)
    return {"platform":platform}


def access_token(platform):
    """A valid access token for "youtube" (the default channel), "youtube:<channel id>", "instagram" or "tiktok"."""
    platform,key=_key(platform)
    env=os.getenv("NEONCLIPPING_"+platform.upper()+"_TOKEN")
    if env:return env
    try:
        return _renewed(platform,key)
    except Reconnect:
        if platform=="youtube":                  # Settings shows that channel as "Sign in again" (outside the token lock)
            import youtube_channels
            youtube_channels.mark_dead(DATA,key)
        raise


def _renewed(platform,key):
    with lock:
        record=vault(key)
        if not record.get("access_token"):raise ValueError("Connect your account first.")
        if record.get("expires_at",0)>time.time()+(86400 if platform=="instagram" else 120):return record["access_token"]
        if platform=="instagram":
            result=exchange("https://graph.instagram.com/refresh_access_token",{"grant_type":"ig_refresh_token","access_token":record["access_token"]},"GET")
        else:
            app=record.get("app")                 # the Google app that issued this refresh token (none saved = the main app)
            client,secret,_=config(platform) if not app or app==platform else config(platform,app)
            if not record.get("refresh_token"):raise Reconnect("Reconnect this account to renew access.")
            payload={"client_key" if platform=="tiktok" else "client_id":client,"refresh_token":record["refresh_token"],"grant_type":"refresh_token"}
            if secret:payload["client_secret"]=secret
            result=exchange(PROVIDERS[platform][1],payload)
        vault(key,{**record,**result})
        return result["access_token"]


def attach(app,data=None):
    global DATA
    if data is not None:DATA=data
    from fastapi.responses import HTMLResponse
    class RedactCallback(logging.Filter):
        def filter(self,record):
            args=record.args
            if isinstance(args,tuple) and len(args)==5 and str(args[2]).startswith("/social-callback?"):
                record.args=(*args[:2],"/social-callback",*args[3:])
            return True
    logging.getLogger("uvicorn.access").addFilter(RedactCallback())
    @app.middleware("http")
    async def local_social(request,call_next):
        if request.url.path.startswith("/social/") or request.url.path=="/social-callback":
            host=request.url.hostname
            origin=request.headers.get("origin")
            if host not in ("127.0.0.1","localhost","::1") or (origin and origin!=str(request.base_url).rstrip("/")):
                return JSONResponse({"detail":"Open publishing on the local app."},status_code=403)
        return await call_next(request)

    @app.post("/social/connect/{platform}")
    def connect(platform:str):
        try:return begin(platform)
        except ValueError as error:raise HTTPException(400,str(error)) from error

    @app.post("/social/authorize")
    def authorize(body:dict):
        try:return finish(str(body.get("redirect","")))
        except ValueError as error:raise HTTPException(400,str(error)) from error

    @app.post("/social/disconnect/{platform}")
    def disconnect(platform:str):
        if platform not in PROVIDERS:raise HTTPException(400,"Unknown platform.")
        if platform=="youtube":          # several channels: Settings > Accounts removes one (and tidies its waiting reviews)
            raise HTTPException(400,"Remove YouTube channels in Settings > Accounts.")
        try:vault(platform,{})
        except ValueError as error:raise HTTPException(400,str(error)) from error
        return {"ok":True}

    @app.get("/social-callback")
    def callback():
        return HTMLResponse("""<!doctype html><meta name="referrer" content="no-referrer"><title>Clipynator account</title>
        <p id="message">Connecting your account…</p><script>
        const redirect=location.href;history.replaceState(null,'',location.pathname);
        fetch('/social/authorize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({redirect})})
        .then(async r=>{const v=await r.json();document.getElementById('message').textContent=r.ok?(v.channel?'Connected '+v.channel+'. ':'Account connected. ')+'Return to Clipynator and check the account.':v.detail;})
        .catch(()=>document.getElementById('message').textContent='The local app could not finish authorization.');
        </script>""",headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})
