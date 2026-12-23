from logging import Formatter


class Resumo(Formatter):
    """O Formatter padrão anexa o traceback mesmo quando o formato omite a mensagem."""

    def format(self, record):
        return f"{record.levelname} {record.name} HTTP {getattr(record, 'status_code', '-')}"
