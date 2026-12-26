def xmltodict_ensure_list(value, key):
    """Make sure response is a list

    xmltodict doesn't know schema's so doesn't know
    something should be a list or not.
    """
    if value is None:
        return []

    value = value.get(key)

    if not isinstance(value, list):
        value = [value]

    # xmltodict parses an empty element as None
    return [item for item in value if item is not None]


def create_command(command, extra_data={}):
    """Create a basic command string

    This is used to create a command string that can be used
    to send to the device.
    """
    return dicttoxml(
        {
            "Command": {
                "Name": command,
                **extra_data,
            },
        },
    )


def dicttoxml(value):
    if isinstance(value, dict):
        return "".join(f"<{key}>{dicttoxml(val)}</{key}>" for key, val in value.items())

    if isinstance(value, list):
        return "".join(dicttoxml(val) for val in value)

    return value
