"""Список моделей, доступных для ключа в переменной GIGACHAT_AUTH_KEY."""

import httpx

from app.llm import _GIGACHAT_API_BASE, _gigachat_access_token, _gigachat_verify


def main():
    response = httpx.get(
        f"{_GIGACHAT_API_BASE}/models",
        headers={"Authorization": f"Bearer {_gigachat_access_token()}"},
        verify=_gigachat_verify(),
        timeout=30,
    )
    response.raise_for_status()
    for model in response.json()["data"]:
        print(model["id"])


if __name__ == "__main__":
    main()
