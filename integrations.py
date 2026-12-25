"""Optional GitHub, Trello and IMAP/SMTP integration clients.

Credentials are read from the operating-system keyring. This module never
persists credentials in config.yaml or logs them. Network writes are explicit
methods and must be guarded by the caller's approval flow.
"""
from __future__ import annotations

import imaplib
import json
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import default
from typing import Any
from urllib.parse import quote

import keyring
import requests

log = logging.getLogger("buddy.integrations")
KEYRING_SERVICE = "JARVIS integrations"
TIMEOUT = (8, 20)


class IntegrationError(RuntimeError):
    """A provider is unavailable, unauthenticated, or returned an error."""


def save_credential(provider: str, account: str, secret: str) -> None:
    provider, account, secret = str(provider).strip(), str(account).strip(), str(secret)
    if provider not in {"github", "trello", "email", "gmail"} or not account or not secret:
        raise ValueError("Укажи поддерживаемый сервис, аккаунт и непустой секрет.")
    keyring.set_password(KEYRING_SERVICE, f"{provider}:{account}", secret)


def delete_credential(provider: str, account: str) -> bool:
    try:
        keyring.delete_password(KEYRING_SERVICE, f"{provider}:{account}")
        return True
    except keyring.errors.PasswordDeleteError:
        return False


def _credential(provider: str, account: str) -> str:
    value = keyring.get_password(KEYRING_SERVICE, f"{provider}:{account}")
    if not value:
        raise IntegrationError(f"Для {provider} ({account}) не настроены учётные данные в системном хранилище.")
    return value


def status() -> list[dict[str, Any]]:
    """Return configured accounts without exposing secret values."""
    rows = []
    for provider, accounts in (("github", _accounts("github")),
                               ("trello", _accounts("trello")),
                               ("email", _accounts("email")),
                               ("gmail", _accounts("gmail"))):
        rows.extend({"provider": provider, "account": account, "configured": True}
                    for account in accounts)
    return rows


def _accounts(provider: str) -> list[str]:
    # Keyring deliberately has no portable account enumeration API.
    # Accounts are declared in the non-secret integration_accounts setting.
    try:
        from pathlib import Path
        import yaml
        config = Path.home() / "JarvisWorkspace" / "integrations.yaml"
        if not config.is_file():
            return []
        data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        values = data.get(provider, [])
        return [str(item).strip() for item in values if str(item).strip()]
    except (OSError, ValueError, TypeError):
        log.warning("Could not read integration account metadata")
        return []


def _request(method: str, url: str, token: str, *, service: str,
             json_body: dict | None = None, params: dict | None = None) -> Any:
    headers = {"Accept": "application/json", "User-Agent": "JARVIS-Desktop-Agent"}
    if service == "github":
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    elif service == "trello":
        params = dict(params or {})
        params.update({"key": token.split(":", 1)[0], "token": token.split(":", 1)[1]})
    try:
        response = requests.request(method, url, headers=headers, json=json_body,
                                    params=params, timeout=TIMEOUT)
        response.raise_for_status()
        return response.json() if response.content else {}
    except requests.RequestException as exc:
        # Do not include request headers or credential-bearing URLs in errors.
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        raise IntegrationError(f"{service}: запрос не выполнен" +
                               (f" (HTTP {status_code})" if status_code else "") + ".") from exc


def github_repositories(account: str) -> list[dict]:
    token = _credential("github", account)
    data = _request("GET", "https://api.github.com/user/repos", token,
                    service="github", params={"per_page": 50, "sort": "updated"})
    return [{"name": item.get("full_name"), "private": item.get("private"),
             "url": item.get("html_url")} for item in data]


def github_issues(account: str, repository: str, query: str = "is:open") -> list[dict]:
    token = _credential("github", account)
    if not repository or "/" not in repository or len(repository) > 200:
        raise ValueError("Репозиторий должен иметь формат owner/name.")
    data = _request("GET", "https://api.github.com/search/issues", token,
                    service="github", params={"q": f"repo:{repository} {query}", "per_page": 30})
    return [{"number": item.get("number"), "title": item.get("title"),
             "state": item.get("state"), "url": item.get("html_url")}
            for item in data.get("items", [])]


def trello_boards(account: str) -> list[dict]:
    token = _credential("trello", account)
    key, secret = token.split(":", 1)
    data = _request("GET", "https://api.trello.com/1/members/me/boards", key + ":" + secret,
                    service="trello", params={"fields": "name,url,closed"})
    return [{"id": item.get("id"), "name": item.get("name"), "url": item.get("url")}
            for item in data if not item.get("closed")]


def trello_lists(account: str, board_id: str) -> list[dict]:
    token = _credential("trello", account)
    key, secret = token.split(":", 1)
    data = _request("GET", f"https://api.trello.com/1/boards/{quote(board_id, safe='')}/lists",
                    key + ":" + secret, service="trello", params={"filter": "open"})
    return [{"id": item.get("id"), "name": item.get("name")} for item in data]


def trello_create_card(account: str, list_id: str, name: str, description: str = "") -> dict:
    if not name.strip():
        raise ValueError("Название карточки не должно быть пустым.")
    token = _credential("trello", account)
    key, secret = token.split(":", 1)
    data = _request("POST", "https://api.trello.com/1/cards", key + ":" + secret,
                    service="trello", params={"idList": list_id, "name": name.strip(),
                                              "desc": description[:10000]})
    return {"id": data.get("id"), "name": data.get("name"), "url": data.get("url")}



def _gmail_token(account: str) -> str:
    """Exchange a refresh token for a short-lived Gmail API access token."""
    try:
        config = json.loads(_credential("gmail", account))
        required = ("client_id", "client_secret", "refresh_token")
        if any(not config.get(key) for key in required):
            raise ValueError
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise IntegrationError("Для Gmail сохраните JSON с client_id, client_secret и refresh_token в системное хранилище.") from exc
    try:
        response = requests.post("https://oauth2.googleapis.com/token",
                                 data={"client_id": config["client_id"],
                                       "client_secret": config["client_secret"],
                                       "refresh_token": config["refresh_token"],
                                       "grant_type": "refresh_token"}, timeout=TIMEOUT)
        response.raise_for_status()
        return str(response.json()["access_token"])
    except (requests.RequestException, KeyError) as exc:
        raise IntegrationError("Не удалось обновить OAuth-токен Gmail. Требуется повторная авторизация.") from exc


def gmail_search(account: str, query: str = "is:unread", limit: int = 20) -> list[dict]:
    token = _gmail_token(account)
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        response = requests.get("https://gmail.googleapis.com/gmail/v1/users/me/messages",
                                headers=headers, params={"q": query, "maxResults": max(1, min(int(limit), 50))},
                                timeout=TIMEOUT)
        response.raise_for_status()
        ids = [item["id"] for item in response.json().get("messages", [])]
        messages = []
        for message_id in ids:
            item = requests.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{quote(message_id, safe='')}",
                                headers=headers, params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
                                timeout=TIMEOUT)
            item.raise_for_status()
            payload = item.json()
            headers_map = {h["name"].lower(): h["value"] for h in payload.get("payload", {}).get("headers", [])}
            messages.append({"id": message_id, "subject": headers_map.get("subject", ""),
                             "from": headers_map.get("from", ""), "date": headers_map.get("date", ""),
                             "snippet": payload.get("snippet", "")})
        return messages
    except requests.RequestException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        raise IntegrationError("Ошибка Gmail API" + (f" (HTTP {status_code})" if status_code else "") + ".") from exc


def gmail_send(account: str, recipient: str, subject: str, body: str) -> None:
    """Send through Gmail API; caller must obtain explicit approval."""
    import base64
    from email.message import EmailMessage
    token = _gmail_token(account)
    message = EmailMessage()
    message["To"], message["Subject"] = recipient, subject
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    try:
        response = requests.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                                 headers={"Authorization": f"Bearer {token}"},
                                 json={"raw": raw}, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        raise IntegrationError("Не удалось отправить письмо через Gmail API" +
                               (f" (HTTP {status_code})" if status_code else "") + ".") from exc

def email_search(account: str, host: str, username: str, mailbox: str = "INBOX",
                 search_criteria: str = "UNSEEN", limit: int = 20) -> list[dict]:
    """Search an IMAP mailbox; credentials are app passwords stored in keyring."""
    password = _credential("email", account)
    if not host or not username or any(c in host for c in ("\r", "\n")):
        raise ValueError("Укажи корректный IMAP host и username.")
    client = None
    try:
        client = imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context())
        client.login(username, password)
        typ, _ = client.select(mailbox, readonly=True)
        if typ != "OK":
            raise IntegrationError("Не удалось открыть почтовую папку.")
        criteria = search_criteria if search_criteria in {"ALL", "UNSEEN", "SEEN", "FLAGGED"} else "UNSEEN"
        typ, data = client.search(None, criteria)
        if typ != "OK":
            raise IntegrationError("Поиск писем завершился ошибкой.")
        ids = (data[0].split() if data and data[0] else [])[-max(1, min(int(limit), 50)):]
        messages = []
        for message_id in reversed(ids):
            typ, parts = client.fetch(message_id, "(BODY.PEEK[])")
            if typ != "OK":
                continue
            raw = next((tuple(part)[1] for part in parts if isinstance(part, tuple) and len(part) > 1), None)
            if not raw:
                continue
            message = BytesParser(policy=default).parsebytes(raw)
            body = ""
            if message.is_multipart():
                for part in message.walk():
                    if part.get_content_type() == "text/plain" and not part.get_filename():
                        body = str(part.get_content())
                        break
            elif message.get_content_type() == "text/plain":
                body = str(message.get_content())
            messages.append({"subject": str(message.get("subject", "")),
                             "from": str(message.get("from", "")),
                             "date": str(message.get("date", "")),
                             "body": body[:5000]})
        return messages
    except (OSError, imaplib.IMAP4.error) as exc:
        raise IntegrationError("Не удалось подключиться к почтовому серверу. Проверь host, логин и пароль приложения.") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except (OSError, imaplib.IMAP4.error):
                pass


def email_send(account: str, host: str, port: int, username: str,
               recipient: str, subject: str, body: str) -> None:
    """Send mail over authenticated SMTP. Caller must obtain explicit approval."""
    password = _credential("email", account)
    if not all((host, username, recipient, subject)):
        raise ValueError("Для отправки нужны host, username, recipient и subject.")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = username, recipient, subject
    message.set_content(body)
    context = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL(host, int(port), context=context, timeout=20) as client:
            client.login(username, password)
            client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise IntegrationError("Не удалось отправить письмо через SMTP.") from exc
