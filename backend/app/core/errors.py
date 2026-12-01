"""Loi nghiep vu va handler tra ve chuan RFC 9457 (application/problem+json)."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    status = 400
    title = "Yêu cầu không hợp lệ"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class Unauthorized(AppError):
    status, title = 401, "Chưa đăng nhập"


class Forbidden(AppError):
    status, title = 403, "Không có quyền"


class NotFound(AppError):
    status, title = 404, "Không tìm thấy"


class Conflict(AppError):
    status, title = 409, "Xung đột dữ liệu"


def problem(status: int, title: str, detail: str, instance: str) -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "detail": detail, "instance": instance},
        status_code=status,
        media_type="application/problem+json",
    )


def describe_llm_error(exc: BaseException) -> tuple[str, str] | None:
    """Loi tu nha cung cap LLM (OpenRouter qua openai SDK / httpx) -> (tieu de, mo ta) tieng Viet cho nguoi dung.
    KHONG dua nguyen van loi nha cung cap ra ngoai (lo ngan sach, thong tin noi bo); ban goc chi ghi log."""
    import httpx
    status = getattr(exc, "status_code", None)
    if status is None and isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
    text = str(exc).lower()
    if status in (402, 403) and any(k in text for k in ("budget", "limit", "credit", "quota")) or status == 402:
        return ("Trợ lý AI tạm hết hạn mức", "Hệ thống đã dùng hết hạn mức AI trong ngày. Bạn thử lại sau, "
                "hoặc báo quản trị viên tăng hạn mức. Dữ liệu sổ sách và tờ khai không bị ảnh hưởng.")
    if status == 401 or status == 403:
        return ("Lỗi kết nối dịch vụ AI", "Khóa kết nối dịch vụ AI không hợp lệ. Hãy báo quản trị viên.")
    if status == 429:
        return ("Dịch vụ AI đang quá tải", "Có quá nhiều yêu cầu cùng lúc. Bạn thử lại sau ít phút.")
    network = isinstance(exc, httpx.TimeoutException | httpx.ConnectError) or type(exc).__name__ in (
        "APITimeoutError", "APIConnectionError")
    if (status and status >= 500) or network:
        return ("Dịch vụ AI tạm gián đoạn", "Không kết nối được dịch vụ AI. Bạn thử lại sau ít phút.")
    return None


def register_error_handlers(app: FastAPI) -> None:
    import logging

    import httpx
    import openai

    @app.exception_handler(openai.APIError)
    @app.exception_handler(httpx.HTTPError)
    async def _llm_error(request: Request, exc: Exception):
        logging.getLogger(__name__).error("Lỗi dịch vụ AI tại %s: %s", request.url.path, str(exc)[:500])
        title, detail = describe_llm_error(exc) or ("Lỗi dịch vụ AI", "Dịch vụ AI trả lỗi. Bạn thử lại sau.")
        return problem(503, title, detail, request.url.path)

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        return problem(exc.status, exc.title, exc.detail, request.url.path)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        fields = ", ".join(".".join(str(p) for p in e["loc"][1:]) for e in exc.errors())
        return problem(422, "Dữ liệu không hợp lệ", f"Kiểm tra lại trường: {fields}", request.url.path)
