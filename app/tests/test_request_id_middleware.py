from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from app.core.ctx import CTX_REQUEST_ID
from app.core.exceptions import exception_handlers
from app.core.middlewares import RequestIdMiddleware


def _make_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/probe")
    def probe():
        return {"request_id": CTX_REQUEST_ID.get()}

    return app


class TestRequestIdMiddleware:
    def test_generates_id_and_echoes_header(self) -> None:
        client = TestClient(_make_app())
        response = client.get("/probe")
        assert response.status_code == 200
        echoed = response.headers["X-Request-Id"]
        assert len(echoed) == 16 and int(echoed, 16) >= 0
        assert response.json()["request_id"] == echoed

    def test_incoming_header_is_passed_through(self) -> None:
        client = TestClient(_make_app())
        response = client.get("/probe", headers={"X-Request-Id": "abc123def4567890"})
        assert response.headers["X-Request-Id"] == "abc123def4567890"
        assert response.json()["request_id"] == "abc123def4567890"

    def test_invalid_incoming_header_is_replaced(self) -> None:
        client = TestClient(_make_app())
        response = client.get("/probe", headers={"X-Request-Id": "bad id with spaces"})
        echoed = response.headers["X-Request-Id"]
        assert echoed != "bad id with spaces"
        assert len(echoed) == 16 and int(echoed, 16) >= 0
        assert response.json()["request_id"] == echoed

    def test_oversized_incoming_header_is_replaced(self) -> None:
        client = TestClient(_make_app())
        oversized = "a" * 100
        response = client.get("/probe", headers={"X-Request-Id": oversized})
        echoed = response.headers["X-Request-Id"]
        assert echoed != oversized
        assert len(echoed) == 16


def test_validation_error_returns_chinese_message() -> None:
    app = FastAPI()
    for exc_type, handler in exception_handlers.items():
        app.add_exception_handler(exc_type, handler)

    @app.get("/need")
    def need(keyword: str = Query(...)):
        return {"keyword": keyword}

    response = TestClient(app).get("/need")
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == 422
    assert "请求参数有误" in payload["msg"]
    assert "keyword" in payload["msg"]


def test_validation_error_preserves_custom_value_error_message() -> None:
    app = FastAPI()
    for exc_type, handler in exception_handlers.items():
        app.add_exception_handler(exc_type, handler)

    class PasswordBody(BaseModel):
        password: str

        @field_validator("password")
        @classmethod
        def check_length(cls, value: str) -> str:
            if len(value) < 8:
                raise ValueError("密码长度不能少于8位")
            return value

    @app.post("/pw")
    def submit_pw(body: PasswordBody):
        return {"ok": True}

    response = TestClient(app).post("/pw", json={"password": "123"})
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == 422
    assert "密码长度不能少于8位" in payload["msg"]
