"""Documented one-byte scale settings."""

from enum import StrEnum


class ScaleSetting(StrEnum):
    """Values are the documented parameter codes, not physical units.

    Most settings use 0/1. Exceptions: print offset and contrast use 0–15,
    and PLU reset timeout uses 0–7. On ШТРИХ-ПРИНТ С, use
    LEGACY_PRINT_ON_SELECTION for the model-specific meaning of 78h/79h.
    """

    PLU_ACCESS = "plu_access"
    ROTATE_PRINT = "rotate_print"
    PRINT_OFFSET = "print_offset"
    PRINT_CONTRAST = "print_contrast"
    PRINT_ON_ADD = "print_on_add"
    LEGACY_PRINT_ON_SELECTION = "legacy_print_on_selection"
    CHANGE_PLU_PRICE = "change_plu_price"
    SAVE_PLU_PRICE = "save_plu_price"
    RESET_PLU_AFTER_PRINT = "reset_plu_after_print"
    RECORD_PLU_SALES = "record_plu_sales"
    FORBID_FREE_PRICE = "forbid_free_price"
    PRINT_ON_PLU_SELECTION = "print_on_plu_selection"
    GROUP_CODE_AS_MANUFACTURE_DATE = "group_code_as_manufacture_date"
    RESET_PLU_TIMEOUT = "reset_plu_timeout"
