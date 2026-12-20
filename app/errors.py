ERROR_STATUS = {
    "UNAUTHORIZED": 401,
    "INVALID_URL": 400,
    "UNSUPPORTED_URL": 400,
    "POST_NOT_FOUND": 404,
    "LOGIN_REQUIRED": 401,
    "PARSE_FAILED": 502,
    "UPSTREAM_ERROR": 502,
    "POST_MISMATCH": 200,
    "JOB_NOT_FOUND": 200,
    "IDEMPOTENCY_CONFLICT": 200,
}


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = ERROR_STATUS[code]
