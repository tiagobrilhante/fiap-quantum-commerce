"""Cliente HTTP unico das tools: timeout, retry com backoff e erro estruturado."""
import time
import uuid

import httpx

from config import settings

BACKOFF = (1.0, 2.0)
_client: httpx.Client | None = None


def erro(error_code: str, message: str, retryable: bool = False, **extra) -> dict:
    """Formato fixo de erro das tools. Nunca devolve stack trace."""
    return {"ok": False, "error_code": error_code, "message": message, "retryable": retryable, **extra}


def set_transport(transport: httpx.BaseTransport | None) -> None:
    """Permite trocar o transporte nos testes (httpx.MockTransport)."""
    global _client
    if _client is not None:
        _client.close()
    _client = httpx.Client(base_url=settings.api_base_url.rstrip("/") + "/api/v1", transport=transport)


def _get_client() -> httpx.Client:
    if _client is None:
        set_transport(None)
    return _client


def _traduz(resp: httpx.Response) -> dict:
    """Traduz o {"detail": "..."} da API para ok / error_code / retryable."""
    try:
        detail = resp.json().get("detail")
    except Exception:
        detail = None
    if isinstance(detail, list):
        detail = "; ".join(f"{'.'.join(str(p) for p in d.get('loc', []))}: {d.get('msg', '')}" for d in detail)
    detail = str(detail or f"HTTP {resp.status_code}")
    code = resp.status_code
    if code == 404:
        return erro("not_found", detail)
    if code == 409:
        return erro("conflict", detail)
    if code in (400, 422):
        return erro("invalid_input", detail)
    if code == 429:
        return erro("rate_limited", detail, retryable=True)
    if code >= 500:
        return erro("upstream_unavailable", "Sistema de logistica fora do ar", retryable=True, upstream_status=code)
    return erro("upstream_unavailable", detail, retryable=False, upstream_status=code)


def request(method: str, path: str, *, json: dict | None = None, params: dict | None = None,
            idem: str | None = None, sleep=time.sleep) -> dict:
    """Chama a API. Devolve {"ok": True, "status", "data"} ou um erro estruturado."""
    headers = {"X-Lab-Group": settings.lab_group, "X-Request-ID": str(uuid.uuid4())}
    if idem:
        headers["Idempotency-Key"] = idem
    tentativas = 1 + max(0, settings.api_retries)
    err: dict = {}
    for i in range(tentativas):
        try:
            resp = _get_client().request(method, path, json=json, params=params, headers=headers,
                                         timeout=settings.api_timeout)
        except httpx.TimeoutException:
            err = erro("timeout", f"A API nao respondeu em {settings.api_timeout:g} s", retryable=True)
        except httpx.HTTPError:
            err = erro("upstream_unavailable", "Falha de rede ao chamar a API", retryable=True)
        else:
            if resp.status_code < 400:
                return {"ok": True, "status": resp.status_code, "data": resp.json()}
            err = _traduz(resp)
        if not err["retryable"] or i == tentativas - 1:
            break
        sleep(BACKOFF[min(i, len(BACKOFF) - 1)])
    err["tentativas"] = i + 1
    return err
