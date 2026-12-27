"""Lỗi nghiệp vụ: mang mã HTTP và thông báo, được api/ đổi thành phản hồi."""


class ExtError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail
