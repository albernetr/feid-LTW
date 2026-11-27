"""Which value shape each capture widget accepts (text, list, checklist, table, image/attachment, radio): shared by
the document engine and the template Designer, so a value counts or not the same way in both."""


def validate_custom_value(value, field_type):
    """A custom value only counts when its shape matches the widget; otherwise it is empty (never an error)."""
    if field_type in ('text', 'textarea', 'radio'):
        return value if isinstance(value, str) and value else None
    if field_type in ('list', 'checklist', 'bullet_list'):
        return value if isinstance(value, list) and value else None
    if field_type == 'table':
        return value if isinstance(value, dict) and isinstance(value.get('headers'), list) and value['headers'] else None
    if field_type in ('image', 'attachment'):
        return value if isinstance(value, dict) and value.get('id') and value.get('filename') else None
    return None
