"""The public error envelope: {code, message, title?}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

log = logging.getLogger("askora.errors")


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        title: str | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.title = title
        self.headers = headers

    def body(self) -> dict[str, str]:
        body = {"code": self.code, "message": self.message}
        if self.title:
            body["title"] = self.title
        return body


def bad_request(message: str = "The request is not valid.") -> ApiError:
    return ApiError(400, "bad_request", message)


def not_found(message: str = "Not found.") -> ApiError:
    return ApiError(404, "not_found", message)


def unauthorized(message: str = "Please sign in.", **kwargs) -> ApiError:
    return ApiError(401, "unauthorized", message, **kwargs)


def too_large() -> ApiError:
    return ApiError(413, "too_large", "The request is too large.")


def internal() -> ApiError:
    return ApiError(500, "internal", "Something went wrong. Please try again.")


def error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(error.body(), status_code=error.status, headers=error.headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return error_response(bad_request())

    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        if exc.status_code == 404:
            return error_response(not_found())
        code = "method_not_allowed" if exc.status_code == 405 else "http_error"
        return error_response(ApiError(exc.status_code, code, str(exc.detail), headers=exc.headers))
