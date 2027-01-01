"""SYS-361 (#742): no question, query string or error message in the web log.

An error message can quote what a visitor typed (a database message quotes the statement, a provider message quotes
the prompt). Inside the web server, and inside any web request, a log line names the error's type and SQLSTATE, not
its message. The crawler and the other jobs keep the full message.
"""
import contextvars
import traceback

web_process = False                                                     # set by the web app's lifespan
in_web_request = contextvars.ContextVar("in_web_request", default=False)  # set by the request-log middleware


def withholding() -> bool:
    return web_process or in_web_request.get()


def error_type(e: BaseException) -> str:
    """The class name, with the database's SQLSTATE when there is one."""
    code = getattr(getattr(e, "orig", e), "pgcode", None)
    return "%s SQLSTATE %s" % (type(e).__name__, code) if code else type(e).__name__


def describe(e: BaseException) -> str:
    return error_type(e) if withholding() else "%s: %s" % (type(e).__name__, e)


def value(text) -> str:
    """A value a visitor may have typed, for a log line."""
    return "(withheld)" if withholding() and text is not None else repr(text)


def frames(e: BaseException) -> str:
    """Where it failed: file, line and function only (no source text, no locals, no message)."""
    return "\n".join("  %s:%d in %s" % (f.filename, f.lineno, f.name) for f in traceback.extract_tb(e.__traceback__))
