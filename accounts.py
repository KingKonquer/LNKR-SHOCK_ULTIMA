"""Supabase account sign-in for the launcher (email + password).

Talks to Supabase's auth REST API with the standard library only, so nothing extra
needs installing. Only the project URL and the *publishable* key are used here; that
key is designed to ship inside apps. Passwords are sent to Supabase and never stored.

Override the project with the LNKR_SUPABASE_URL / LNKR_SUPABASE_KEY environment
variables if you ever move to another Supabase project.
"""

import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

SUPABASE_URL = os.environ.get(
    "LNKR_SUPABASE_URL", "https://pysqazhicbqasrclcfzl.supabase.co"
).rstrip("/")
SUPABASE_KEY = os.environ.get(
    "LNKR_SUPABASE_KEY", "sb_publishable_q5Sr3DTVh4XFuQZ_uX2lzw_vQR0AoPo"
)

MIN_PASSWORD_LENGTH = 6
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_FRIENDLY = {
    "invalid_credentials": "Wrong email or password.",
    "email_not_confirmed": "Confirm your email first. Check your inbox for the link.",
    "user_already_exists": "An account with this email already exists. Try signing in.",
    "email_exists": "An account with this email already exists. Try signing in.",
    "weak_password": "That password is too weak. Try a longer one.",
    "signup_disabled": "Creating accounts is turned off for this project.",
    "email_address_invalid": "That email address isn't accepted.",
    "over_request_rate_limit": "Too many attempts. Wait a minute and try again.",
    "over_email_send_rate_limit": "Too many emails sent. Wait a bit and try again.",
    "validation_failed": "Check the email and password and try again.",
    "otp_expired": "That code or link is wrong, already used, or has expired. Request a new one.",
    "same_password": "Pick a password different from your old one.",
}


class AuthError(Exception):
    """kind: "network" (no connection), "session" (token rejected) or "other"."""

    def __init__(self, message: str, kind: str = "other", code: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.code = code


@dataclass
class AuthSession:
    user_id: str
    email: str
    username: str
    access_token: str
    refresh_token: str
    expires_at: int  # unix seconds


def display_name(username: str, email: str) -> str:
    return username.strip() or email.split("@")[0]


def validate_credentials(email: str, password: str, username: str | None = None) -> None:
    if not _EMAIL.match(email.strip()):
        raise AuthError("Enter a valid email address.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if username is not None and len(username.strip()) > 32:
        raise AuthError("Username can be at most 32 characters.")


class SupabaseAuth:
    def __init__(
        self, url: str = SUPABASE_URL, key: str = SUPABASE_KEY, timeout: float = 12.0
    ) -> None:
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = timeout

    # -- public API ----------------------------------------------------------

    def sign_in(self, email: str, password: str) -> AuthSession:
        validate_credentials(email, password)
        body = self._post(
            "/auth/v1/token?grant_type=password",
            {"email": email.strip(), "password": password},
        )
        return self._session(body)

    def sign_up(self, email: str, password: str, username: str = "") -> AuthSession | None:
        """Create an account. Returns a session, or None when the project requires the
        email to be confirmed before the first sign-in."""
        validate_credentials(email, password, username)
        payload: dict = {"email": email.strip(), "password": password}
        if username.strip():
            payload["data"] = {"username": username.strip()}
        body = self._post("/auth/v1/signup", payload)
        if body.get("access_token"):
            return self._session(body)
        user = body.get("user") or (body if body.get("id") else None)
        if user is not None and user.get("identities") == []:
            # Supabase hides "already registered" behind a user with no identities
            raise AuthError(_FRIENDLY["user_already_exists"], code="user_already_exists")
        return None

    def refresh(self, refresh_token: str) -> AuthSession:
        try:
            body = self._post(
                "/auth/v1/token?grant_type=refresh_token", {"refresh_token": refresh_token}
            )
        except AuthError as error:
            if error.kind == "other":
                error.kind = "session"
            raise
        return self._session(body)

    def request_password_reset(self, email: str) -> None:
        """Email a one-time recovery code. Supabase answers the same whether or not the
        address has an account, so this never reveals who is registered."""
        validate_credentials(email, "x" * MIN_PASSWORD_LENGTH)
        self._post("/auth/v1/recover", {"email": email.strip()})

    def reset_password(self, email: str, code_or_link: str, new_password: str) -> AuthSession:
        """Set a new password using what the recovery email contained, and stay signed in.

        ``code_or_link`` is either the numeric code (when the project's reset email
        template includes it) or the full link from the email, pasted in. The link works
        whether it was copied from the email or from the browser after opening it.
        """
        text = code_or_link.strip()
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise AuthError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        if "://" in text or "token=" in text or "access_token=" in text:
            session = self._session_from_link(text)
        else:
            validate_credentials(email, new_password)
            code = text.replace(" ", "")
            if not re.fullmatch(r"\d{6,10}", code):
                raise AuthError(
                    "Enter the code from the email, or paste the whole link from it."
                )
            session = self._session(
                self._post(
                    "/auth/v1/verify",
                    {"type": "recovery", "email": email.strip(), "token": code},
                )
            )
        self._request(
            "PUT", "/auth/v1/user", {"password": new_password}, token=session.access_token
        )
        return session

    def _session_from_link(self, link: str) -> AuthSession:
        parsed = urllib.parse.urlparse(link)
        query = urllib.parse.parse_qs(parsed.query)
        fragment = urllib.parse.parse_qs(parsed.fragment)
        if fragment.get("access_token") and fragment.get("refresh_token"):
            # the link was already opened: the browser address holds a ready session
            access = fragment["access_token"][0]
            user = self._request("GET", "/auth/v1/user", None, token=access)
            return self._session(
                {
                    "access_token": access,
                    "refresh_token": fragment["refresh_token"][0],
                    "expires_in": int((fragment.get("expires_in") or ["3600"])[0]),
                    "user": user,
                }
            )
        token = (query.get("token") or query.get("token_hash") or [""])[0]
        if not token or token.startswith("pkce_"):
            raise AuthError(
                "That link can't be used here. Request a new one and paste the link "
                "from the email."
            )
        return self._session(
            self._post("/auth/v1/verify", {"type": "recovery", "token_hash": token})
        )

    def sign_out(self, access_token: str) -> None:
        """Best effort: ends this device's session on the server."""
        try:
            self._post("/auth/v1/logout?scope=local", None, token=access_token)
        except AuthError:
            pass

    # -- internals -----------------------------------------------------------

    def _post(self, path: str, payload: dict | None, token: str | None = None) -> dict:
        return self._request("POST", path, payload, token)

    def _request(
        self, method: str, path: str, payload: dict | None, token: str | None = None
    ) -> dict:
        headers = {"apikey": self.key, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(
            self.url + path,
            data=None if method == "GET" else json.dumps(payload or {}).encode(),
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            raise self._http_error(error) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as error:
            raise AuthError(
                "Couldn't reach the account server. Check your internet connection.",
                kind="network",
            ) from error
        try:
            return json.loads(raw) if raw else {}
        except ValueError as error:
            raise AuthError("The account server sent an unreadable response.") from error

    @staticmethod
    def _http_error(error: urllib.error.HTTPError) -> AuthError:
        try:
            data = json.loads(error.read() or b"{}")
        except ValueError:
            data = {}
        code = str(data.get("error_code") or data.get("error") or "")
        message = (
            data.get("msg") or data.get("error_description") or data.get("message") or ""
        )
        if code in _FRIENDLY:
            return AuthError(_FRIENDLY[code], code=code)
        if error.code == 429:
            return AuthError(_FRIENDLY["over_request_rate_limit"], code="rate_limit")
        if error.code >= 500:
            return AuthError("The account server had a problem. Try again shortly.", code=code)
        return AuthError(message or f"Request failed ({error.code}).", code=code)

    @staticmethod
    def _session(body: dict) -> AuthSession:
        user = body.get("user") or {}
        access = body.get("access_token")
        refresh = body.get("refresh_token")
        if not (access and refresh and user.get("id")):
            raise AuthError("The account server returned an incomplete session.")
        expires_at = int(body.get("expires_at") or time.time() + int(body.get("expires_in", 3600)))
        metadata = user.get("user_metadata") or {}
        return AuthSession(
            user_id=str(user["id"]),
            email=str(user.get("email") or ""),
            username=str(metadata.get("username") or ""),
            access_token=str(access),
            refresh_token=str(refresh),
            expires_at=expires_at,
        )
