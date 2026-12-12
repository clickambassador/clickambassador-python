"""Base class of every generated response model."""

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """Attributes are snake_case; the API's camelCase names are aliases.

    Fields the API adds later are kept (``model_extra``) instead of failing validation.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow", protected_namespaces=())
