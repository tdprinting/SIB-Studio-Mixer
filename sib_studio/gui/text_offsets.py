"""QTextCursor addresses UTF-16 code units. The writing tools index Python strings."""


def qt_length(text):
    return len(text) if text.isascii() else len(text.encode("utf-16-le")) // 2


def column(cursor):
    text = cursor.block().text()
    pos = cursor.positionInBlock()
    if text.isascii():
        return pos
    return len(text.encode("utf-16-le")[:2*pos].decode("utf-16-le", errors="ignore"))
