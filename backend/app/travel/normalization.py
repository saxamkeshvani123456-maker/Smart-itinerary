def trim_text(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def blank_to_none(value: object) -> object:
    trimmed = trim_text(value)
    return None if trimmed == "" else trimmed


def unique_nonempty(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
